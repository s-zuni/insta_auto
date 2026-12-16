"""네이버 블로그 마크다운 → SmartEditor 블록 변환, SEO/금지어 진단, Rich HTML 폴백 생성기."""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Literal

from ..core.copy_rules import find_violations
from ..core.schemas import (
    BlogImageItem,
    BlogLintRequest,
    BlogLintResponse,
    CopyViolationItem,
    SeoCheckItem,
    SeoCheckStatus,
    StoreProfile,
)

IMAGE_SLOT_LINE_RE = re.compile(
    r"^\s*(?:\[IMAGE:(\d+)(?:\s*\|\s*([^\]]*))?\]|\(사진\s*:\s*([^)]*)\))\s*$"
)
INLINE_IMAGE_MARKER_RE = re.compile(r"\[IMAGE:\d+(?:\s*\|\s*[^\]]*)?\]|\(사진\s*:\s*[^)]*\)")
BOLD_SPLIT_RE = re.compile(r"(\*\*[^*\n]+\*\*)")
HEADING_RE = re.compile(r"^(#{2,6})\s+(.+)$")
H1_RE = re.compile(r"^#\s+(.+)$")
DIVIDER_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
QUOTE_RE = re.compile(r"^>\s*(.+)$")
CHECKBOX_OPEN_RE = re.compile(r"^[-*]\s+\[\s\]\s+(.+)$")
CHECKBOX_DONE_RE = re.compile(r"^[-*]\s+\[[xX]\]\s+(.+)$")
BULLET_RE = re.compile(r"^[-*]\s+(.+)$")

BlockKind = Literal["heading", "paragraph", "quote", "checklist", "divider", "image", "link_card"]


@dataclass(frozen=True)
class ImageSlot:
    slot_index: int
    description: str
    raw_marker: str


@dataclass
class EditorBlock:
    kind: BlockKind
    text: str = ""
    segments: list[tuple[str, bool]] = field(default_factory=list)
    image: BlogImageItem | None = None
    url: str = ""


def parse_inline_bold(text: str) -> list[tuple[str, bool]]:
    """`**강조**` 마크다운을 `(텍스트, is_bold)` 세그먼트 리스트로 분해한다."""
    if not text:
        return []
    segments: list[tuple[str, bool]] = []
    for part in BOLD_SPLIT_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            segments.append((part[2:-2], True))
        else:
            segments.append((part, False))
    return segments


def _plain_from_segments(segments: list[tuple[str, bool]]) -> str:
    return "".join(seg for seg, _ in segments)


def extract_image_slots(body_markdown: str) -> list[ImageSlot]:
    """본문에서 `[IMAGE:n | 설명]` 및 레거시 `(사진: 설명)` 슬롯을 추출한다."""
    slots: list[ImageSlot] = []
    used_indices: set[int] = set()
    next_auto = 1
    for raw_line in body_markdown.splitlines():
        m = IMAGE_SLOT_LINE_RE.match(raw_line)
        if not m:
            continue
        if m.group(1) is not None:
            idx = int(m.group(1))
            desc = (m.group(2) or "").strip()
        else:
            while next_auto in used_indices:
                next_auto += 1
            idx = next_auto
            next_auto += 1
            desc = (m.group(3) or "").strip()
        used_indices.add(idx)
        slots.append(ImageSlot(slot_index=idx, description=desc, raw_marker=raw_line.strip()))
    return slots


def strip_image_markers(body_markdown: str) -> str:
    """글자수 검증·발행 시 미치환 사진 마커가 남지 않도록 마커를 제거한다."""
    kept_lines: list[str] = []
    for line in body_markdown.splitlines():
        if IMAGE_SLOT_LINE_RE.match(line):
            continue
        cleaned = INLINE_IMAGE_MARKER_RE.sub("", line).rstrip()
        kept_lines.append(cleaned)
    return "\n".join(kept_lines).strip()


def _match_slot_images(
    body_markdown: str, images: list[BlogImageItem]
) -> tuple[dict[int, BlogImageItem], list[BlogImageItem], int]:
    """슬롯 번호 기준으로 이미지를 매칭하고, 남는 이미지 목록과 미치환 슬롯 수를 계산한다."""
    slots = extract_image_slots(body_markdown)
    by_slot: dict[int, BlogImageItem] = {}
    unassigned: list[BlogImageItem] = []

    for img in images:
        if img.slot_index is not None and img.slot_index not in by_slot:
            by_slot[img.slot_index] = img
        else:
            unassigned.append(img)

    matched_by_line_slot: dict[int, BlogImageItem] = {}
    used_ids: set[str] = set()
    unfilled = 0

    for slot in slots:
        chosen = by_slot.get(slot.slot_index)
        if chosen is not None and chosen.id not in used_ids:
            matched_by_line_slot[slot.slot_index] = chosen
            used_ids.add(chosen.id)
        elif unassigned:
            chosen = unassigned.pop(0)
            matched_by_line_slot[slot.slot_index] = chosen
            used_ids.add(chosen.id)
        else:
            unfilled += 1

    leftover = [img for img in images if img.id not in used_ids]
    return matched_by_line_slot, leftover, unfilled


def _has_store_info(profile: StoreProfile | None) -> bool:
    if profile is None:
        return False
    return any(
        bool(v.strip())
        for v in (
            profile.store_name,
            profile.address,
            profile.hours,
            profile.parking,
            profile.contact,
            profile.place_url,
            profile.signature_text,
        )
    )


def markdown_to_blocks(
    body_markdown: str,
    images: list[BlogImageItem] | None = None,
    store_profile: StoreProfile | None = None,
    append_signature: bool = False,
    title: str = "",
) -> list[EditorBlock]:
    """블로그 마크다운을 SmartEditor ONE 블록 리스트로 변환한다."""
    img_list = list(images or [])
    matched_slots, leftover_images, _ = _match_slot_images(body_markdown, img_list)

    slots = extract_image_slots(body_markdown)
    slot_iter = iter(slots)
    blocks: list[EditorBlock] = []
    seen_first_content = False

    for raw_line in body_markdown.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue

        # 첫 줄 H1 제목(# 제목)은 에디터 제목란과 중복되므로 건너뜀
        if not seen_first_content and H1_RE.match(stripped):
            h1_text = H1_RE.match(stripped).group(1).strip()  # type: ignore[union-attr]
            if not title or h1_text == title.strip() or len(h1_text) > 0:
                seen_first_content = True
                continue
        seen_first_content = True

        if IMAGE_SLOT_LINE_RE.match(stripped):
            slot = next(slot_iter, None)
            if slot is not None and slot.slot_index in matched_slots:
                blocks.append(EditorBlock(kind="image", image=matched_slots[slot.slot_index]))
            # 사진이 매칭되지 않은 슬롯은 생략해 마커 문구가 발행되지 않도록 함
            continue

        if DIVIDER_RE.match(stripped):
            blocks.append(EditorBlock(kind="divider"))
            continue

        hm = HEADING_RE.match(stripped)
        if hm:
            heading_txt = hm.group(2).strip()
            if heading_txt.startswith("**") and heading_txt.endswith("**") and len(heading_txt) > 4:
                heading_txt = heading_txt[2:-2].strip()
            blocks.append(EditorBlock(kind="heading", text=heading_txt, segments=[(heading_txt, True)]))
            continue

        qm = QUOTE_RE.match(stripped)
        if qm:
            q_raw = qm.group(1).strip()
            segs = parse_inline_bold(q_raw)
            blocks.append(EditorBlock(kind="quote", text=_plain_from_segments(segs), segments=segs))
            continue

        cb_open = CHECKBOX_OPEN_RE.match(stripped)
        if cb_open:
            item_raw = f"☑️ {cb_open.group(1).strip()}"
            segs = parse_inline_bold(item_raw)
            blocks.append(EditorBlock(kind="checklist", text=_plain_from_segments(segs), segments=segs))
            continue

        cb_done = CHECKBOX_DONE_RE.match(stripped)
        if cb_done:
            item_raw = f"✅ {cb_done.group(1).strip()}"
            segs = parse_inline_bold(item_raw)
            blocks.append(EditorBlock(kind="checklist", text=_plain_from_segments(segs), segments=segs))
            continue

        bm = BULLET_RE.match(stripped)
        if bm:
            item_raw = f"• {bm.group(1).strip()}"
            segs = parse_inline_bold(item_raw)
            blocks.append(EditorBlock(kind="checklist", text=_plain_from_segments(segs), segments=segs))
            continue

        cleaned_line = INLINE_IMAGE_MARKER_RE.sub("", stripped).strip()
        if not cleaned_line:
            continue
        segs = parse_inline_bold(cleaned_line)
        blocks.append(EditorBlock(kind="paragraph", text=_plain_from_segments(segs), segments=segs))

    # 슬롯에 매칭되지 않고 남은 첨부 사진은 서명 앞에 순차 추가
    for extra_img in leftover_images:
        blocks.append(EditorBlock(kind="image", image=extra_img))

    # 매장 하단 고정 서명 및 플레이스 링크 카드
    if append_signature and _has_store_info(store_profile):
        assert store_profile is not None
        blocks.append(EditorBlock(kind="divider"))
        heading_label = f"📍 {store_profile.store_name.strip()}" if store_profile.store_name.strip() else "📍 매장 안내"
        blocks.append(EditorBlock(kind="heading", text=heading_label, segments=[(heading_label, True)]))

        info_pairs = [
            ("주소", store_profile.address),
            ("영업시간", store_profile.hours),
            ("주차", store_profile.parking),
            ("문의", store_profile.contact),
        ]
        for label, val in info_pairs:
            v = val.strip()
            if v:
                line = f"• {label}: {v}"
                blocks.append(EditorBlock(kind="paragraph", text=line, segments=[(f"• {label}: ", True), (v, False)]))

        for sig_line in store_profile.signature_text.splitlines():
            s = sig_line.strip()
            if s:
                segs = parse_inline_bold(s)
                blocks.append(EditorBlock(kind="paragraph", text=_plain_from_segments(segs), segments=segs))

        place_url = store_profile.place_url.strip()
        if place_url.startswith(("http://", "https://")):
            blocks.append(EditorBlock(kind="link_card", text=place_url, url=place_url))

    return blocks


def _segments_to_html(segments: list[tuple[str, bool]], fallback_text: str) -> str:
    if not segments:
        return html.escape(fallback_text)
    parts: list[str] = []
    for seg, is_bold in segments:
        escaped = html.escape(seg)
        parts.append(f"<strong>{escaped}</strong>" if is_bold else escaped)
    return "".join(parts)


def blocks_to_rich_html(title: str, blocks: list[EditorBlock], tags: list[str]) -> str:
    """장애 시 네이버 에디터에 그대로 붙여넣을 수 있는 서식 포함 HTML 폴백을 생성한다."""
    out: list[str] = ["<article>"]
    if title.strip():
        out.append(f"<h1>{html.escape(title.strip())}</h1>")

    for b in blocks:
        if b.kind == "heading":
            out.append(f"<h2>{html.escape(b.text)}</h2>")
        elif b.kind == "divider":
            out.append("<hr />")
        elif b.kind == "quote":
            out.append(f"<blockquote>{_segments_to_html(b.segments, b.text)}</blockquote>")
        elif b.kind == "checklist":
            out.append(f"<p>{_segments_to_html(b.segments, b.text)}</p>")
        elif b.kind == "image":
            if b.image:
                cap = html.escape(b.image.caption or b.image.filename or "첨부 사진")
                out.append(f"<figure><p>[사진: {cap}]</p></figure>")
        elif b.kind == "link_card":
            safe_url = html.escape(b.url or b.text, quote=True)
            out.append(f'<p><a href="{safe_url}" target="_blank" rel="noreferrer">{safe_url}</a></p>')
        else:
            out.append(f"<p>{_segments_to_html(b.segments, b.text)}</p>")

    clean_tags = [t.strip().lstrip("#") for t in tags if t.strip()]
    if clean_tags:
        tag_str = " ".join(f"#{html.escape(t)}" for t in clean_tags[:10])
        out.append(f"<p>{tag_str}</p>")
    out.append("</article>")
    return "\n".join(out)


def lint_blog(req: BlogLintRequest) -> BlogLintResponse:
    """한국어 금지어(`copy_rules`) + 네이버 블로그 SEO 체크리스트를 함께 진단한다."""
    combined = f"{req.title}\n{req.body_markdown}"
    violations = [
        CopyViolationItem(category=v.category, matched=v.matched, hint=v.hint, line=v.line)
        for v in find_violations(combined)
    ]

    stripped_body = strip_image_markers(req.body_markdown)
    char_count_no_space = len(re.sub(r"\s+", "", stripped_body))
    heading_count = sum(1 for line in req.body_markdown.splitlines() if HEADING_RE.match(line.strip()))
    _, _, unfilled_slots = _match_slot_images(req.body_markdown, req.images)
    image_count = len(req.images)
    slots_total = len(extract_image_slots(req.body_markdown))

    checks: list[SeoCheckItem] = []

    # 1. 제목 길이 (15~35자 권장)
    t_len = len(req.title.strip())
    if 15 <= t_len <= 35:
        t_status: SeoCheckStatus = "pass"
        t_detail = f"적정 길이 ({t_len}자)"
    elif 8 <= t_len <= 50:
        t_status = "warn"
        t_detail = f"권장 15~35자 (현재 {t_len}자)"
    else:
        t_status = "fail"
        t_detail = f"제목이 너무 짧거나 깁니다 ({t_len}자)"
    checks.append(SeoCheckItem(id="title_length", label="제목 길이", status=t_status, detail=t_detail))

    # 2. 핵심 키워드 앞배치
    kw = req.target_keyword.strip()
    title_clean = req.title.strip()
    if kw:
        pos = title_clean.find(kw)
        if 0 <= pos <= 12:
            k_status: SeoCheckStatus = "pass"
            k_detail = f"'{kw}' 키워드가 제목 앞쪽에 배치됨"
        elif pos > 12:
            k_status = "warn"
            k_detail = f"'{kw}' 키워드를 제목 앞 12자 안으로 옮기면 좋아요"
        else:
            k_status = "fail"
            k_detail = f"제목에 핵심 키워드 '{kw}' 가 빠져 있어요"
    else:
        k_status = "pass" if len(title_clean) >= 10 else "warn"
        k_detail = "핵심 키워드 입력 시 앞배치 여부를 자동 검사해요"
    checks.append(SeoCheckItem(id="keyword_front", label="키워드 배치", status=k_status, detail=k_detail))

    # 3. 본문 분량 (공백 제외 1,000~1,800자 권장, 최소 300자)
    if char_count_no_space >= 1000:
        b_status: SeoCheckStatus = "pass"
        b_detail = f"충분한 정보 분량 (공백 제외 {char_count_no_space}자)"
    elif len(stripped_body) >= 300:
        b_status = "warn"
        b_detail = f"발행 가능하나 1,000자 이상 권장 (공백 제외 {char_count_no_space}자)"
    else:
        b_status = "fail"
        b_detail = f"최소 300자 필요 (현재 전체 {len(stripped_body)}자)"
    checks.append(SeoCheckItem(id="body_length", label="본문 분량", status=b_status, detail=b_detail))

    # 4. 소제목 구조 (3~4개 권장)
    if 3 <= heading_count <= 5:
        h_status: SeoCheckStatus = "pass"
        h_detail = f"체류시간에 좋은 소제목 {heading_count}개"
    elif heading_count >= 1:
        h_status = "warn"
        h_detail = f"소제목 3~4개 권장 (현재 {heading_count}개)"
    else:
        h_status = "fail"
        h_detail = "소제목(##)을 추가해 가독성을 높여 주세요"
    checks.append(SeoCheckItem(id="headings", label="소제목 구성", status=h_status, detail=h_detail))

    # 5. 사진 첨부 & 미치환 슬롯
    if image_count >= 3 and unfilled_slots == 0:
        i_status: SeoCheckStatus = "pass"
        i_detail = f"사진 {image_count}장 첨부 완료"
    elif image_count >= 1:
        i_status = "warn"
        i_detail = f"사진 {image_count}장 첨부 (3장 이상 권장, 빈 슬롯 {unfilled_slots}개)"
    elif slots_total > 0:
        i_status = "warn"
        i_detail = f"추천 사진 슬롯 {slots_total}개에 매장 사진을 넣어 주세요 (빈 슬롯은 발행 시 자동 제외)"
    else:
        i_status = "fail"
        i_detail = "매장 사진을 최소 1장 이상 추가하는 것을 권장합니다"
    checks.append(SeoCheckItem(id="images", label="사진 첨부", status=i_status, detail=i_detail))

    # 6. 태그 (5~10개)
    tag_count = len([t for t in req.tags if t.strip()])
    if 5 <= tag_count <= 10:
        tag_status: SeoCheckStatus = "pass"
        tag_detail = f"태그 {tag_count}개 적정"
    elif 1 <= tag_count:
        tag_status = "warn"
        tag_detail = f"태그 5~10개 권장 (현재 {tag_count}개)"
    else:
        tag_status = "fail"
        tag_detail = "검색 유입용 태그를 추가해 주세요"
    checks.append(SeoCheckItem(id="tags", label="태그 개수", status=tag_status, detail=tag_detail))

    # 7. 금지어 / 표시광고법
    if not violations:
        c_status: SeoCheckStatus = "pass"
        c_detail = "번역투·과장광고·효능단정 위반 없음"
    else:
        c_status = "fail"
        c_detail = f"금지/주의 표현 {len(violations)}건 수정 권장"
    checks.append(SeoCheckItem(id="copy_rules", label="법규·말투", status=c_status, detail=c_detail))

    # 점수 산출 (0~100)
    weights = {
        "title_length": 15,
        "keyword_front": 10,
        "body_length": 20,
        "headings": 15,
        "images": 15,
        "tags": 10,
        "copy_rules": 15,
    }
    raw_score = 0.0
    for chk in checks:
        w = weights.get(chk.id, 10)
        if chk.status == "pass":
            raw_score += w
        elif chk.status == "warn":
            raw_score += w * 0.5
    score = max(0, min(100, round(raw_score)))

    blocks = markdown_to_blocks(req.body_markdown, images=req.images, title=req.title)
    html_preview = blocks_to_rich_html(req.title, blocks, req.tags)

    return BlogLintResponse(
        score=score,
        char_count_no_space=char_count_no_space,
        heading_count=heading_count,
        image_count=image_count,
        unfilled_image_slots=unfilled_slots,
        violations=violations,
        seo_checks=checks,
        html_preview=html_preview,
    )
