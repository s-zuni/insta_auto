"""사업 요약 `.md` 파일(BUSINESS.md) 로더 · 파서 · 프롬프트/매장프로필 동기화 엔진."""
from __future__ import annotations

import re
from pathlib import Path

from .config import settings
from .schemas import BusinessContextResponse, StoreProfile

_KV_LINE_RE = re.compile(r"^\s*[-*]\s*(?:\*\*([^*:]+)\*\*|([^:\n]+))\s*:\s*(.+?)\s*$")
_SECTION_RE = re.compile(r"^##\s+(.+?)\s*$")

_KEY_MAP = {
    "브랜드명": "brand_name",
    "상호명": "brand_name",
    "서비스명": "brand_name",
    "업종": "business_type",
    "한줄소개": "one_liner",
    "소개": "one_liner",
    "지역": "region",
    "상권": "region",
    "주소": "address",
    "영업시간": "hours",
    "운영시간": "hours",
    "주차": "parking",
    "공식링크": "place_url",
    "플레이스링크": "place_url",
    "웹사이트": "place_url",
    "url": "place_url",
    "문의연락처": "contact",
    "연락처": "contact",
    "기본말투": "tone",
    "말투": "tone",
    "핵심키워드": "core_keywords",
    "키워드": "core_keywords",
    "추천주제": "recommended_topics",
}


def _split_list(raw: str, *, allow_pipe: bool = False) -> list[str]:
    sep = r"[|,]" if allow_pipe else r"[,]"
    parts = [p.strip().lstrip("#") for p in re.split(sep, raw) if p.strip()]
    seen: list[str] = []
    for p in parts:
        if p and p not in seen:
            seen.append(p)
    return seen


def _extract_sections(markdown: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current = "_root"
    sections[current] = []
    for line in markdown.splitlines():
        m = _SECTION_RE.match(line.strip())
        if m:
            current = m.group(1).strip()
            sections.setdefault(current, [])
        else:
            sections.setdefault(current, []).append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def _parse_fields(markdown: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in markdown.splitlines():
        m = _KV_LINE_RE.match(line)
        if not m:
            continue
        raw_key = (m.group(1) or m.group(2) or "").strip()
        val = m.group(3).strip()
        norm_key = re.sub(r"\s+", "", raw_key).lower()
        canonical = _KEY_MAP.get(norm_key)
        if canonical and val and canonical not in fields:
            fields[canonical] = val
    return fields


def _extract_signature_text(sections: dict[str, str]) -> str:
    for heading, body in sections.items():
        if "서명" in heading or "하단 고정" in heading or "하단 안내" in heading:
            lines = [ln.strip() for ln in body.splitlines() if ln.strip() and not ln.strip().startswith(">")]
            return "\n".join(lines)
    return ""


def parse_business_markdown(markdown: str, *, path: str = "", exists: bool = True) -> BusinessContextResponse:
    """마크다운 텍스트에서 구조화된 사업 요약 필드를 추출한다."""
    fields = _parse_fields(markdown)
    keywords = _split_list(fields.get("core_keywords", ""))
    topics = _split_list(fields.get("recommended_topics", ""), allow_pipe=True)
    return BusinessContextResponse(
        exists=exists,
        path=path,
        brand_name=fields.get("brand_name", ""),
        business_type=fields.get("business_type", ""),
        one_liner=fields.get("one_liner", ""),
        region=fields.get("region", ""),
        place_url=fields.get("place_url", ""),
        contact=fields.get("contact", ""),
        tone=fields.get("tone", "친근한 사장님체") or "친근한 사장님체",
        core_keywords=keywords,
        recommended_topics=topics,
        markdown=markdown,
    )


def extract_store_profile_from_md(markdown: str, profile_id: str = "default") -> StoreProfile:
    """사업 요약 `.md` 에서 네이버 블로그용 StoreProfile 을 생성한다."""
    fields = _parse_fields(markdown)
    sections = _extract_sections(markdown)
    return StoreProfile(
        profile_id=profile_id,
        store_name=fields.get("brand_name", ""),
        business_type=fields.get("business_type", ""),
        region=fields.get("region", ""),
        address=fields.get("address", ""),
        hours=fields.get("hours", ""),
        parking=fields.get("parking", ""),
        place_url=fields.get("place_url", ""),
        contact=fields.get("contact", ""),
        tone=fields.get("tone", "친근한 사장님체") or "친근한 사장님체",
        core_keywords=_split_list(fields.get("core_keywords", "")),
        signature_text=_extract_signature_text(sections),
    )


def get_business_context() -> BusinessContextResponse:
    """현재 설정된 사업 요약 `.md` 파일을 읽어 파싱된 컨텍스트를 반환한다."""
    md_path: Path = settings.business_md_path
    if not md_path.is_file():
        return BusinessContextResponse(exists=False, path=str(md_path))
    raw = md_path.read_text(encoding="utf-8")
    return parse_business_markdown(raw, path=str(md_path), exists=True)


def matches_business(
    biz: BusinessContextResponse,
    req_business_type: str = "",
    req_brand_name: str = "",
) -> bool:
    """요청의 업종/브랜드가 현재 BUSINESS.md 사업과 일치하는지 판정한다."""
    if not biz.exists or not biz.markdown.strip():
        return False
    b_name = req_brand_name.strip().lower()
    b_type = req_business_type.strip()
    biz_name = biz.brand_name.strip().lower()

    if b_name:
        if biz_name and (b_name in biz_name or biz_name in b_name):
            return True
        if biz.business_type and b_type and b_type == biz.business_type:
            return False
        return False

    if b_type and biz.business_type:
        return b_type == biz.business_type
    return True


def build_prompt_context(
    req_business_type: str = "",
    req_brand_name: str = "",
    *,
    max_chars: int = 2200,
) -> str:
    """AI 프롬프트에 주입할 사업 요약 컨텍스트 블록을 만든다."""
    biz = get_business_context()
    if not matches_business(biz, req_business_type, req_brand_name):
        return ""
    body = biz.markdown.strip()
    if len(body) > max_chars:
        body = body[:max_chars].rstrip() + "\n...(이하 생략)"
    return f"[우리 사업 요약 (.md 기준 — 가격·URL·가드레일 반드시 준수)]\n{body}"


def save_business_context(markdown: str, *, sync_store_profile: bool = True) -> BusinessContextResponse:
    """사업 요약 `.md` 파일을 저장하고 필요 시 로컬 StoreProfile 도 동기화한다."""
    md_path: Path = settings.business_md_path
    md_path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = markdown.rstrip() + "\n"
    md_path.write_text(cleaned, encoding="utf-8")

    if sync_store_profile:
        from ..publishers import naver_store

        naver_store.save_store_profile(extract_store_profile_from_md(cleaned))

    return get_business_context()
