"""영상 클립 생성기(provider) 인터페이스와 Fake 구현.

- `VIDEO_PROVIDER=fake`(기본): FFmpeg 단색 클립. 계정·크레딧·네트워크 없이 파이프라인을 검증한다.
- `VIDEO_PROVIDER=flow_web`: Google Flow 웹 UI 자동화 (`flow_web.py`).
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ..core.config import settings


@dataclass(frozen=True)
class ClipRequest:
    prompt: str  # 샷 설명 + 음성 대사
    aspect: str = "9:16"


class VideoProviderError(RuntimeError):
    """사용자에게 그대로 보여줄 수 있는 한국어 사유를 담는다.

    spent=True 는 이미 생성을 시작해 크레딧이 나갔을 수 있다는 뜻 → 다시 생성하지 않는다.
    """

    def __init__(self, message: str, *, spent: bool = False) -> None:
        super().__init__(message)
        self.spent = spent


class VideoProvider(Protocol):
    async def check(self) -> tuple[bool, str]:
        """(사용 가능 여부, 한국어 사유)"""
        ...

    async def generate_clip(self, req: ClipRequest, out: Path) -> Path: ...

    async def close(self) -> None: ...


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def run_ffmpeg(cmd: list[str], cwd: Path | None = None) -> str:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise VideoProviderError(f"FFmpeg 처리에 실패했어요: {r.stderr[-400:]}")
    return r.stdout


class FakeProvider:
    """단색 화면 + 무음 클립을 만든다."""

    COLORS = ("0x1f2a44", "0x3a1f44", "0x14463a", "0x44301f", "0x1f3f44")

    def __init__(self, seconds: float = 2.0) -> None:
        self.seconds = seconds
        self._count = 0

    async def check(self) -> tuple[bool, str]:
        if not ffmpeg_available():
            return False, "FFmpeg 를 찾을 수 없어요. 설치한 뒤 PATH 에 추가해 주세요."
        return True, ""

    async def generate_clip(self, req: ClipRequest, out: Path) -> Path:
        color = self.COLORS[self._count % len(self.COLORS)]
        self._count += 1
        out.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(run_ffmpeg, [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c={color}:s=720x1280:r=30",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-t", f"{self.seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(out),
        ])
        return out

    async def close(self) -> None:
        return None


def get_provider(job_dir: Path) -> VideoProvider:
    if settings.video_provider == "flow_web":
        from .flow_web import FlowWebProvider

        return FlowWebProvider(debug_dir=job_dir / "debug")
    return FakeProvider()
