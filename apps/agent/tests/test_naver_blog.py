"""네이버 블로그 상용 로컬 서비스 오프라인 단위/통합 테스트.

외부 네트워크·실계정 로그인 없이 동작하며 절대 `dry_run=False` 실발행을 호출하지 않는다.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
from PIL import Image, ImageDraw

from apps.agent.core import business_context, copy_rules
from apps.agent.core.config import REPO_ROOT, settings
from apps.agent.core.schemas import (
    BlogContent,
    BlogImageItem,
    BlogLintRequest,
    NaverPublishOptions,
    StoreProfile,
)
from apps.agent.publishers import naver_blog, naver_formatter, naver_image, naver_store


@pytest.fixture(autouse=True)
def _isolate_naver(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(settings, "naver_state_db", str(tmp_path / "naver.db"))
    monkeypatch.setattr(settings, "agent_output_dir", str(tmp_path / "output"))
    monkeypatch.setattr(settings, "naver_profile_dir", str(tmp_path / "profile"))
    monkeypatch.setattr(settings, "naver_blog_id", "")
    monkeypatch.setattr(settings, "naver_selectors_url", "")
    monkeypatch.setattr(settings, "business_context_path", str(tmp_path / "BUSINESS.md"))
    naver_blog._remote_cache.update(
        {"url": "", "fetched_at": 0.0, "version": naver_blog.SELECTOR_VERSION, "selectors": None}
    )


def _make_sample_image(path: Path, size: tuple[int, int] = (1600, 1200), *, with_exif: bool = False) -> Path:
    img = Image.new("RGB", size, (240, 220, 200))
    draw = ImageDraw.Draw(img)
    draw.rectangle((40, 40, size[0] - 40, size[1] - 40), fill=(90, 140, 200))
    draw.ellipse((120, 120, size[0] // 2, size[1] // 2), fill=(220, 110, 90))
    if with_exif:
        exif = img.getexif()
        exif[0x010F] = "Canon TestCamera"
        exif[0x0110] = "EOS-Test"
        img.save(path, format="JPEG", exif=exif.tobytes())
    else:
        img.save(path, format="JPEG")
    return path


def test_markdown_to_blocks_rich_and_slot_handling(tmp_path: Path):
    img1_path = _make_sample_image(tmp_path / "a.jpg", (800, 600))
    img2_path = _make_sample_image(tmp_path / "b.jpg", (800, 600))
    images = [
        BlogImageItem(id="img1", local_path=str(img1_path), slot_index=1, caption="외관"),
        BlogImageItem(id="img2", local_path=str(img2_path), slot_index=None, caption="추가 사진"),
    ]
    md = "\n".join([
        "# 중복 제목",
        "",
        "## 첫 번째 소제목",
        "여기는 **중요한 포인트** 설명입니다.",
        "> 사장님의 핵심 요약 한 줄",
        "- [ ] 방문 전 예약하기",
        "- [x] 주차 가능 여부 확인",
        "---",
        "[IMAGE:1 | 매장 외관]",
        "(사진: 미치환 레거시 슬롯)",
        "[IMAGE:3 | 미치환 신규 슬롯]",
    ])
    profile = StoreProfile(
        store_name="성수 로스터리",
        address="서울 성동구 123",
        hours="10:00~20:00",
        place_url="https://naver.me/testplace",
        signature_text="방문 전 연락 주세요.",
    )

    blocks = naver_formatter.markdown_to_blocks(
        md,
        images=images,
        store_profile=profile,
        append_signature=True,
        title="중복 제목",
    )

    kinds = [b.kind for b in blocks]
    assert "heading" in kinds
    assert "quote" in kinds
    assert "checklist" in kinds
    assert "divider" in kinds
    assert "link_card" in kinds

    # 미치환 슬롯 텍스트는 절대 본문에 남지 않아야 하며, unassigned img2 는 슬롯에 매칭됨
    joined_texts = " ".join(b.text for b in blocks)
    assert "미치환" not in joined_texts
    assert "성수 로스터리" in joined_texts

    img_blocks = [b for b in blocks if b.kind == "image"]
    assert [b.image.id for b in img_blocks if b.image] == ["img1", "img2"]

    para_bold = [b for b in blocks if b.kind == "paragraph" and "중요한 포인트" in b.text][0]
    assert ("중요한 포인트", True) in para_bold.segments


def test_rich_html_escapes_and_renders():
    blocks = naver_formatter.markdown_to_blocks("## 안내\n<script>alert(1)</script> **강조**")
    html_out = naver_formatter.blocks_to_rich_html("제목 <테스트>", blocks, ["카페", "#성수동"])
    assert "<script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "<strong>강조</strong>" in html_out
    assert "#카페 #성수동" in html_out


def test_lint_blog_clean_vs_problematic(tmp_path: Path):
    img_path = _make_sample_image(tmp_path / "p1.jpg", (600, 600))
    long_clean = (
        "## 첫째 기준\n"
        + ("매일 직접 로스팅한 신선한 원두를 소량씩 포장해 드립니다. " * 14)
        + "\n## 둘째 기준\n"
        + ("습기와 직사광선을 피해 서늘한 곳에 보관하면 향이 오래 유지됩니다. " * 14)
        + "\n## 셋째 기준\n"
        + ("분쇄하지 않은 홀빈 상태로 두고 필요할 때 바로 갈아 마시면 좋아요. " * 12)
        + "\n[IMAGE:1 | 원두 밀폐 보관]\n"
    )
    clean_res = naver_formatter.lint_blog(
        BlogLintRequest(
            title="성수동 카페 원두 보관법 핵심 3가지",
            body_markdown=long_clean,
            tags=["성수동카페", "원두보관법", "핸드드립", "홈카페", "원두추천"],
            images=[BlogImageItem(id="a1", local_path=str(img_path), slot_index=1)],
            target_keyword="성수동 카페",
        )
    )
    assert clean_res.violations == []
    assert clean_res.unfilled_image_slots == 0
    assert clean_res.score >= 85

    bad_res = naver_formatter.lint_blog(
        BlogLintRequest(
            title="짧음",
            body_markdown="원두 보관에 대해 알려드릴게요. 업계 1위 완벽 보장!\n[IMAGE:1 | 빈 슬롯]",
            tags=[],
            images=[],
            target_keyword="성수동",
        )
    )
    assert len(bad_res.violations) >= 2
    assert bad_res.unfilled_image_slots == 1
    assert bad_res.score < 50


def test_image_upload_and_prepare_for_naver(tmp_path: Path):
    src = _make_sample_image(tmp_path / "big_exif.jpg", (1800, 1200), with_exif=True)
    raw_bytes = src.read_bytes()

    saved = naver_image.save_uploaded_image("big_exif.jpg", raw_bytes)
    assert naver_image.find_image_path_by_id(saved.id) == Path(saved.local_path)
    assert naver_image.find_image_path_by_id("../etc/passwd") is None

    with pytest.raises(ValueError):
        naver_image.save_uploaded_image("fake.jpg", b"not-an-image")

    prep1 = naver_image.prepare_for_naver(saved, keyword_slug="seongsu cafe", index=1)
    prep2 = naver_image.prepare_for_naver(saved, keyword_slug="seongsu cafe", index=2)
    assert prep1.is_file() and prep2.is_file()
    assert "seongsu-cafe_01_" in prep1.name

    with Image.open(prep1) as out_img:
        assert out_img.width <= 1200
        assert len(out_img.getexif()) == 0

    h1 = hashlib.sha256(prep1.read_bytes()).hexdigest()
    h2 = hashlib.sha256(prep2.read_bytes()).hexdigest()
    assert h1 != h2

    missing = BlogImageItem(id="missing1", local_path=str(tmp_path / "gone.jpg"))
    with pytest.raises(FileNotFoundError):
        naver_image.prepare_for_naver(missing)


def test_sqlite_store_crud_and_daily_publish_count():
    prof = StoreProfile(store_name="테스트 카페", region="연남동", core_keywords=["연남동카페"])
    naver_store.save_store_profile(prof)
    assert naver_store.get_store_profile().store_name == "테스트 카페"

    naver_store.save_naver_account(blog_id="my_cafe_blog", categories=["소식", "일상"], session_state="connected")
    assert naver_store.resolve_blog_id() == "my_cafe_blog"
    assert naver_store.get_naver_account()["categories"] == ["소식", "일상"]

    # 임시저장(draft)과 실패(failed)는 일일 발행 경고 건수에 포함되지 않아야 함
    naver_store.record_publish("default", "j1", "초안", "draft", "ok", "https://blog.naver.com/my_cafe_blog", "임시저장")
    naver_store.record_publish("default", "j2", "실패글", "public", "failed", None, "오류")
    naver_store.record_publish("default", "j3", "비공개글", "private", "ok", "https://blog.naver.com/my_cafe_blog/1", "완료")
    naver_store.record_publish("default", "j4", "공개글", "public", "ok", "https://blog.naver.com/my_cafe_blog/2", "완료")

    assert naver_store.count_today_publishes() == 2
    hist = naver_store.get_publish_history()
    assert len(hist) == 4
    assert hist[0].job_id == "j4"


@pytest.mark.asyncio
async def test_naver_validate_and_dry_run_modes(tmp_path: Path):
    long_body = "매장 소식 안내 문장입니다. " * 25  # 300자 이상
    img_path = _make_sample_image(tmp_path / "ok.jpg", (500, 500))
    img_item = BlogImageItem(id="ok1", local_path=str(img_path), slot_index=1)

    draft_post = BlogContent(
        title="연남동 카페 신메뉴 소식",
        body_markdown=f"## 소개\n{long_body}\n[IMAGE:1 | 메뉴 사진]",
        tags=["연남동카페", "신메뉴"],
        images=[img_item],
        naver_options=NaverPublishOptions(mode="draft"),
    )
    res_draft = await naver_blog.publish(draft_post, dry_run=True)
    assert res_draft.status == "dry_run"
    assert "임시저장" in res_draft.message

    future_dt = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    sched_ok = draft_post.model_copy(
        update={"naver_options": NaverPublishOptions(mode="scheduled", scheduled_at=future_dt)}
    )
    assert (await naver_blog.publish(sched_ok, dry_run=True)).status == "dry_run"

    past_dt = (datetime.now() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
    sched_past = draft_post.model_copy(
        update={"naver_options": NaverPublishOptions(mode="scheduled", scheduled_at=past_dt)}
    )
    res_past = await naver_blog.publish(sched_past, dry_run=True)
    assert res_past.status == "failed"

    missing_img = draft_post.model_copy(
        update={"images": [BlogImageItem(id="nofile", local_path=str(tmp_path / "nope.jpg"))]}
    )
    res_missing = await naver_blog.publish(missing_img, dry_run=True)
    assert res_missing.status == "failed"
    assert res_missing.error_code == "IMAGE_NOT_FOUND"

    # 마커만 길고 실제 본문이 300자 미만이면 실패해야 함
    short_with_markers = BlogContent(
        title="짧은 글",
        body_markdown="[IMAGE:1 | " + ("설명 " * 120) + "]\n짧아요",
    )
    assert (await naver_blog.publish(short_with_markers, dry_run=True)).status == "failed"


@pytest.mark.asyncio
async def test_remote_selectors_hotfix_and_fallback(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "naver_selectors_url", "https://example.com/selectors.json")

    class _FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"version": "remote-v99", "selectors": {"publish_open": ["button.hotfix-btn"]}}

    async def _fake_get(self, url: str, **kwargs):  # noqa: ARG001
        return _FakeResp()

    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)
    sel, ver = await naver_blog.get_effective_selectors(force_refresh=True)
    assert ver == "remote-v99"
    assert sel["publish_open"] == ["button.hotfix-btn"]
    assert sel["editor_frame"] == naver_blog.SELECTORS["editor_frame"]

    # 네트워크 오류 시 내장 SELECTORS 로 안전 폴백
    async def _fail_get(self, url: str, **kwargs):  # noqa: ARG001
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx.AsyncClient, "get", _fail_get)
    sel_fb, ver_fb = await naver_blog.get_effective_selectors(force_refresh=True)
    assert ver_fb == naver_blog.SELECTOR_VERSION
    assert sel_fb["publish_open"] == naver_blog.SELECTORS["publish_open"]


def test_map_error_covers_all_six_codes():
    cases = [
        (RuntimeError("redirected to nidlogin"), "NAVER_NOT_LOGGED_IN"),
        (RuntimeError("Chrome executable not found"), "CHROME_NOT_FOUND"),
        (RuntimeError("SingletonLock already running"), "PROFILE_LOCKED"),
        (TimeoutError("Locator timeout"), "SELECTOR_BROKEN"),
        (RuntimeError("captcha detected on page"), "CAPTCHA_DETECTED"),
        (FileNotFoundError("no photo"), "IMAGE_NOT_FOUND"),
    ]
    for exc, expected_code in cases:
        code, hint, msg = naver_blog._map_error(exc)
        assert code == expected_code
        assert hint
        assert msg


def test_repo_business_md_valid_and_clean():
    repo_md = REPO_ROOT / "BUSINESS.md"
    assert repo_md.is_file()
    raw = repo_md.read_text(encoding="utf-8")
    parsed = business_context.parse_business_markdown(raw, path=str(repo_md), exists=True)
    assert parsed.brand_name == "MBTIJU (엠비티아이주)"
    assert parsed.business_type == "운세·사주"
    assert parsed.place_url == "https://www.mbtiju.com"
    assert len(parsed.core_keywords) >= 5
    assert len(parsed.recommended_topics) >= 3
    assert copy_rules.find_violations(raw) == []

    profile = business_context.extract_store_profile_from_md(raw)
    assert profile.store_name == "MBTIJU (엠비티아이주)"
    assert profile.place_url == "https://www.mbtiju.com"
    assert "3년 심층 사주 리포트" in profile.signature_text


class _EmptyFrame:
    """어떤 셀렉터도 매칭되지 않는 화면."""

    def locator(self, _selector: str):
        class _Loc:
            first = None

            async def count(self) -> int:
                return 0

            async def wait_for(self, **_kw) -> None:
                raise TimeoutError

        loc = _Loc()
        loc.first = loc
        return loc


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["private", "public", "scheduled"])
async def test_publish_stops_when_option_control_is_missing(mode: str):
    post = BlogContent(
        title="t", body_markdown="b",
        naver_options=NaverPublishOptions(mode=mode, scheduled_at="2999-01-01T10:00"),
    )
    with pytest.raises(naver_blog.NaverPublishError):
        await naver_blog._apply_publish_options(None, _EmptyFrame(), naver_blog.SELECTORS, post)


def test_blog_id_is_taken_only_from_blog_host():
    assert naver_blog._extract_blog_id_from_url("https://nid.naver.com/nidlogin.login") == ""
    assert naver_blog._extract_blog_id_from_url("https://blog.naver.com/myshop") == "myshop"


def test_duplicate_slot_numbers_keep_every_photo():
    images = [BlogImageItem(id=i, local_path=i) for i in ("a", "b")]
    blocks = naver_formatter.markdown_to_blocks("[IMAGE:1 | x]\n[IMAGE:1 | y]", images=images)
    assert [b.image.id for b in blocks if b.kind == "image" and b.image] == ["a", "b"]
