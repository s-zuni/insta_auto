"""쓰레드 업로더 오프라인 테스트 — 외부 네트워크·실계정 없이 통과해야 한다.

실발행(dry_run=False) 경로는 httpx 를 가짜로 바꿔서만 검증한다.
"""
from __future__ import annotations

import httpx
import pytest

from apps.agent.core.config import settings
from apps.agent.core.schemas import ThreadsContent
from apps.agent.publishers import threads


def _content(*posts: str) -> ThreadsContent:
    return ThreadsContent(posts=list(posts))


def test_validate_길이_통과와_초과():
    assert threads.validate(_content("가" * 500)) == []
    errs = threads.validate(_content("짧은 글", "가" * 501))
    assert len(errs) == 1 and "2번째" in errs[0] and "501" in errs[0]


@pytest.mark.asyncio
async def test_dry_run_기본_통과():
    r = await threads.publish(_content("첫 글", "이어쓰기", "마무리"))
    assert r.channel == "threads"
    assert r.status == "dry_run"
    assert "3개" in r.message


@pytest.mark.asyncio
async def test_초과하면_dry_run_이어도_failed_한국어_사유():
    r = await threads.publish(_content("가" * 600), dry_run=True)
    assert r.status == "failed"
    assert "500자를 초과" in r.message


@pytest.mark.asyncio
async def test_키_없으면_실발행_failed(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "threads_user_id", "")
    monkeypatch.setattr(settings, "threads_access_token", "")
    r = await threads.publish(_content("글"), dry_run=False)
    assert r.status == "failed"
    assert "THREADS_USER_ID" in r.message


@pytest.mark.asyncio
async def test_체인_발행은_reply_to_id_로_이어진다(monkeypatch: pytest.MonkeyPatch):
    """가짜 서버로 체인 호출 순서·reply_to_id 를 검증 (실계정 호출 없음)."""
    monkeypatch.setattr(settings, "threads_user_id", "u1")
    monkeypatch.setattr(settings, "threads_access_token", "tok")

    async def _no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr(threads.asyncio, "sleep", _no_sleep)

    calls: list[tuple[str, dict[str, str]]] = []
    counter = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        calls.append((request.url.path, params))
        if request.url.path.endswith("/threads"):
            counter["n"] += 1
            return httpx.Response(200, json={"id": f"c{counter['n']}"})
        if request.url.path.endswith("/threads_publish"):
            return httpx.Response(200, json={"id": f"p{params['creation_id'][1:]}"})
        return httpx.Response(200, json={"permalink": "https://threads.net/@x/post/p1"})

    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        threads.httpx, "AsyncClient", lambda **kw: real_client(transport=transport, **kw)
    )

    r = await threads.publish(_content("첫 글", "둘째 글"), dry_run=False)
    assert r.status == "ok"
    assert r.url == "https://threads.net/@x/post/p1"

    creates = [p for path, p in calls if path.endswith("/threads")]
    assert "reply_to_id" not in creates[0]
    assert creates[1]["reply_to_id"] == "p1"


@pytest.mark.asyncio
async def test_http_오류도_예외_없이_failed(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "threads_user_id", "u1")
    monkeypatch.setattr(settings, "threads_access_token", "tok")
    transport = httpx.MockTransport(lambda req: httpx.Response(400, json={"error": "bad"}))
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        threads.httpx, "AsyncClient", lambda **kw: real_client(transport=transport, **kw)
    )
    r = await threads.publish(_content("글"), dry_run=False)
    assert r.status == "failed"
