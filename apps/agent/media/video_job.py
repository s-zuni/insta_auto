"""영상 잡: 대사 검사 → 장면 순차 생성(실패 시 1회 재시도) → 이어붙이기.

예외를 밖으로 던지지 않고 결과(`ready|failed` + 한국어 사유)로 돌려준다.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path

from ..core.config import settings
from ..core.schemas import ShortsContent, VideoStatus
from . import video_assemble
from .flow_prompt import build_clip_request, check_dialogues, pick_scenes
from .video_provider import FakeProvider, VideoProvider, VideoProviderError, get_provider

log = logging.getLogger(__name__)

# Flow 세션은 하나 → PC당 영상 잡은 동시에 1개
_lock = asyncio.Lock()


@dataclass(frozen=True)
class VideoResult:
    status: VideoStatus
    message: str = ""
    path: Path | None = None
    duration: float | None = None


async def _generate(shorts: ShortsContent, job_dir: Path, provider: VideoProvider) -> VideoResult:
    scenes = pick_scenes(shorts.scenes, settings.flow_scene_count)
    if not scenes:
        return VideoResult("failed", "영상으로 만들 장면이 없어요.")
    if bad := check_dialogues(scenes):
        return VideoResult("failed", f"대사에 쓰면 안 되는 표현이 있어 영상을 만들지 않았어요. {bad}")

    if not video_assemble.ffmpeg_available():  # 크레딧을 쓰기 전에 확인
        return VideoResult("failed", "FFmpeg 를 찾을 수 없어요. 설치한 뒤 PATH 에 추가해 주세요.")
    ok, reason = await provider.check()
    if not ok:
        return VideoResult("failed", reason)

    clips: list[Path] = []
    errors: list[str] = []
    for i, scene in enumerate(scenes):
        request = build_clip_request(scene)
        for attempt in (1, 2):
            try:
                clips.append(await provider.generate_clip(request, job_dir / f"clip{i}.mp4"))
                break
            except VideoProviderError as e:
                if attempt == 2 or e.spent:
                    errors.append(f"장면 {i + 1}: {e}")
                    break
            except Exception as e:  # noqa: BLE001
                log.warning("영상 장면 %d 생성 오류: %s", i + 1, type(e).__name__)
                if attempt == 2:
                    errors.append(f"장면 {i + 1}: 생성 중 오류가 났어요 ({type(e).__name__})")

    if not clips:
        return VideoResult("failed", "영상 생성에 실패했어요. " + "; ".join(errors))

    out = job_dir / "shorts.mp4"
    duration = await video_assemble.assemble(clips, out)
    if isinstance(provider, FakeProvider):
        out.with_suffix(".fake").touch()  # 시험용 영상 표시 (실제 업로드 제외용)
    message = f"일부 장면을 빼고 만들었어요. {'; '.join(errors)}" if errors else ""
    return VideoResult("ready", message, out, duration)


async def run(shorts: ShortsContent, job_dir: Path, provider: VideoProvider | None = None) -> VideoResult:
    async with _lock:
        try:
            job_dir.mkdir(parents=True, exist_ok=True)
            provider = provider or get_provider(job_dir)
            try:
                return await _generate(shorts, job_dir, provider)
            finally:
                await provider.close()
        except VideoProviderError as e:
            return VideoResult("failed", f"영상 생성 실패: {e}")
        except Exception as e:  # noqa: BLE001  (영상 실패가 다른 결과를 막으면 안 된다)
            log.warning("영상 잡 오류: %s", type(e).__name__)
            return VideoResult("failed", f"영상 생성 실패 ({type(e).__name__})")
