"""영상 파이프라인 — 네트워크·계정·크레딧 없이 검증 (실제 Flow 는 호출하지 않는다)."""
import pytest

from apps.agent.core.config import settings
from apps.agent.core.schemas import Scene, ShortsContent
from apps.agent.media import video_assemble, video_job
from apps.agent.media.flow_prompt import build_clip_request, pick_scenes
from apps.agent.media.video_provider import FakeProvider, VideoProviderError, get_provider


def _shorts(*lines: str) -> ShortsContent:
    return ShortsContent(title="t", scenes=[Scene(narration=x) for x in lines])


class _Stub:
    def __init__(self, fail: set[str] = frozenset(), ok: bool = True):
        self.fail, self.ok, self.calls, self.closed = fail, ok, [], False

    async def check(self):
        return (True, "") if self.ok else (False, "로그인이 필요해요")

    async def generate_clip(self, req, out):
        self.calls.append(out.stem)
        if out.stem in self.fail:
            raise VideoProviderError("생성 실패")
        out.write_bytes(b"x")
        return out

    async def close(self):
        self.closed = True


@pytest.fixture
def _no_ffmpeg_assemble(monkeypatch):
    used: list = []
    monkeypatch.setattr(video_assemble, "ffmpeg_available", lambda: True)

    async def fake_assemble(clips, out):
        used.extend(c.stem for c in clips)
        out.write_bytes(b"x")
        return 1.0

    monkeypatch.setattr(video_assemble, "assemble", fake_assemble)
    return used


def test_default_provider_is_fake(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "video_provider", "fake")
    assert isinstance(get_provider(tmp_path), FakeProvider)


def test_scene_cap_keeps_hook_and_cta():
    picked = pick_scenes(_shorts(*"abcdef").scenes, 4)
    assert [s.narration for s in picked] == ["a", "b", "c", "f"]


def test_prompt_prefers_dialogue_and_bans_on_screen_text():
    req = build_clip_request(Scene(narration="긴 설명", dialogue="짧은 대사", video_prompt="A cafe counter"))
    assert "짧은 대사" in req.prompt and "A cafe counter" in req.prompt
    assert "긴 설명" not in req.prompt and "No on-screen text" in req.prompt


@pytest.mark.asyncio
async def test_banned_dialogue_blocks_generation(tmp_path):
    stub = _Stub()
    result = await video_job.run(_shorts("무조건 팔립니다"), tmp_path, stub)
    assert result.status == "failed" and "무조건" in result.message
    assert stub.calls == [] and stub.closed  # 크레딧을 쓰기 전에 멈춘다


@pytest.mark.asyncio
async def test_unavailable_provider_reports_reason(tmp_path, _no_ffmpeg_assemble):
    result = await video_job.run(_shorts("안녕하세요"), tmp_path, _Stub(ok=False))
    assert result.status == "failed" and "로그인" in result.message


@pytest.mark.asyncio
async def test_failed_scene_is_retried_once_then_skipped(tmp_path, _no_ffmpeg_assemble):
    stub = _Stub(fail={"clip1"})
    result = await video_job.run(_shorts("하나", "둘", "셋"), tmp_path, stub)
    assert result.status == "ready" and "장면 2" in result.message
    assert stub.calls.count("clip1") == 2
    assert _no_ffmpeg_assemble == ["clip0", "clip2"]


@pytest.mark.asyncio
async def test_all_scenes_failing_is_not_an_exception(tmp_path, _no_ffmpeg_assemble):
    result = await video_job.run(_shorts("하나"), tmp_path, _Stub(fail={"clip0"}))
    assert result.status == "failed" and result.path is None


@pytest.mark.asyncio
@pytest.mark.skipif(not video_assemble.ffmpeg_available(), reason="FFmpeg 없음")
async def test_fake_clips_become_vertical_mp4(tmp_path):
    result = await video_job.run(_shorts("하나", "둘", "셋"), tmp_path / "job", FakeProvider(seconds=1))
    assert result.status == "ready" and result.path and result.path.name == "shorts.mp4"
    probe = video_assemble._probe
    assert probe(result.path, "-select_streams", "v:0", "-show_entries", "stream=width,height") == "1080,1920"
    assert probe(result.path, "-select_streams", "a:0", "-show_entries", "stream=codec_name") == "aac"
    assert 2.5 < float(probe(result.path, "-show_entries", "format=duration")) < 3.6


@pytest.mark.asyncio
async def test_no_regeneration_after_credits_are_spent(tmp_path, _no_ffmpeg_assemble):
    class _Spent(_Stub):
        async def generate_clip(self, req, out):
            self.calls.append(out.stem)
            raise VideoProviderError("다운로드 실패", spent=True)

    stub = _Spent()
    await video_job.run(_shorts("하나"), tmp_path, stub)
    assert stub.calls == ["clip0"]
