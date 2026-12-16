"""업로더 Dry-run 점검 (A 담당). 네트워크·실계정·API 키 없이 통과해야 하며 dry_run=False 는 호출하지 않는다."""
import ast
import asyncio
import inspect
import re
from pathlib import Path

import httpx
import pytest

from apps.agent.core.config import settings
from apps.agent.core.copy_rules import find_violations
from apps.agent.core.schemas import BlogContent, ShortsContent, ThreadsContent
from apps.agent.publishers import _common, instagram, naver_blog, threads, youtube

run = asyncio.run
DRAFT = Path(__file__).resolve().parents[3] / "docs" / "drafts" / "2026-11-23_threads_posts.md"


@pytest.fixture(autouse=True)
def _no_keys(monkeypatch):
    for k in ("threads_user_id", "threads_access_token", "ig_user_id", "ig_access_token", "naver_blog_id"):
        monkeypatch.setattr(settings, k, "")


def _shorts() -> ShortsContent:
    return ShortsContent(title="마케팅 자동화", scenes=[], caption="캡션", hashtags=["마케팅", "자동화"])


# ---------- 쓰레드 ----------
def test_threads_dry_run_ok_without_keys():
    r = run(threads.publish(ThreadsContent(posts=["첫 글", "둘째 글"]), dry_run=True))
    assert r.status == "dry_run" and "2개" in r.message and "키 미설정" in r.message


def test_threads_over_500_chars_fails_with_index():
    r = run(threads.publish(ThreadsContent(posts=["가" * 500, "나" * 501]), dry_run=True))
    assert r.status == "failed" and "2번째" in r.message and "501자" in r.message


def test_threads_exactly_500_is_ok():
    assert run(threads.publish(ThreadsContent(posts=["가" * 500]), dry_run=True)).status == "dry_run"


def test_threads_blank_post_fails():
    r = run(threads.publish(ThreadsContent(posts=["첫 글", "  "]), dry_run=True))
    assert r.status == "failed" and "2번째" in r.message


def test_threads_placeholder_warns_in_dry_run():
    r = run(threads.publish(ThreadsContent(posts=["마지막 글 [링크]"]), dry_run=True))
    assert r.status == "dry_run" and "[링크]" in r.message


def test_threads_confirmed_drafts_are_publishable():
    """확정된 쓰레드 원고 2건: 글당 ≤500자, 금지 표현 없음, 마지막 글에만 [링크] 허용."""
    text = DRAFT.read_text(encoding="utf-8")
    chains = re.split(r"^## 글 \d", text, flags=re.M)[1:]
    assert len(chains) == 2
    for chain in chains:
        body = chain.split("## 검수 메모")[0]
        posts = [p.strip() for p in re.split(r"\*\*\d/\d\*\*", body)[1:]]
        posts = [re.sub(r"\n---\s*$", "", p).strip() for p in posts]
        assert len(posts) == 5 and all(0 < len(p) <= threads.MAX_LEN for p in posts)
        assert not find_violations("\n".join(posts))
        assert all(threads.PLACEHOLDER not in p for p in posts[:-1])
        assert run(threads.publish(ThreadsContent(posts=posts), dry_run=True)).status == "dry_run"


# ---------- 인스타·유튜브: 영상 없으면 skipped ----------
@pytest.mark.parametrize("mod", [instagram, youtube])
def test_video_channels_skip_without_video(mod, tmp_path):
    for path in (None, tmp_path / "없는파일.mp4"):
        r = run(mod.publish(_shorts(), path, dry_run=True))
        assert r.status == "skipped" and "영상" in r.message


def test_video_channels_dry_run_with_video(tmp_path):
    mp4 = tmp_path / "shorts.mp4"
    mp4.write_bytes(b"x" * 2048)
    assert run(instagram.publish(_shorts(), mp4, dry_run=True)).status == "dry_run"
    assert run(youtube.publish(_shorts(), mp4, dry_run=True)).status == "dry_run"


def test_youtube_rejects_over_60s(tmp_path):
    mp4 = tmp_path / "shorts.mp4"
    mp4.write_bytes(b"x")
    s = _shorts().model_copy(update={"duration_sec": 75.0})
    r = run(youtube.publish(s, mp4, dry_run=True))
    assert r.status == "failed" and "60초" in r.message


# ---------- 네이버 블로그 ----------
def test_naver_dry_run_and_validation():
    ok = BlogContent(title="제목", body_markdown="가" * 400, tags=["a"], meta_description="")
    assert run(naver_blog.publish(ok, dry_run=True)).status == "dry_run"
    short = ok.model_copy(update={"body_markdown": "짧음"})
    assert run(naver_blog.publish(short, dry_run=True)).status == "failed"
    blank = ok.model_copy(update={"title": " "})
    assert run(naver_blog.publish(blank, dry_run=True)).status == "failed"


def test_naver_markdown_to_plain():
    assert naver_blog.markdown_to_plain("## 소제목\n- 항목") == ["소제목", "• 항목"]


def test_naver_selectors_live_only_in_selectors_dict():
    """CLAUDE.md §5-5: 셀렉터 문자열은 SELECTORS 한 곳에만."""
    src = inspect.getsource(naver_blog)
    # `SELECTORS = {…}` 와 `SELECTORS: dict[...] = {…}` 둘 다 AST 로 정확히 잘라낸다
    node = next(
        n for n in ast.parse(src).body
        if isinstance(n, (ast.Assign, ast.AnnAssign))
        and "SELECTORS" in {t.id for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}
    )
    outside = src.replace(ast.get_source_segment(src, node) or "", "")
    assert not re.search(r"""["'][^"']*(\.se-|iframe#|button\[class)""", outside)


# ---------- 오류 사유: 한국어 + 토큰 비노출 ----------
def test_error_messages_hide_tokens():
    req = httpx.Request("POST", "https://graph.threads.net/v1.0/1/threads?access_token=SECRET123&text=x")
    err = httpx.HTTPStatusError("boom", request=req, response=httpx.Response(401, request=req))
    msg = _common.explain_error(err)
    assert "SECRET123" not in msg and "401" in msg and "토큰" in msg
    assert "SECRET123" not in _common.redact("failed https://x?access_token=SECRET123&a=1")
