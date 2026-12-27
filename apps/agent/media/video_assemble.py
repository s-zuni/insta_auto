"""장면 클립을 9:16(1080x1920)으로 맞춰 이어붙인다. 자막·TTS 합성은 하지 않는다."""
from __future__ import annotations

import asyncio
from pathlib import Path

from .video_provider import VideoProviderError, ffmpeg_available, run_ffmpeg

__all__ = ["assemble", "ffmpeg_available"]

_VF = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30"


def _probe(path: Path, *args: str) -> str:
    return run_ffmpeg(["ffprobe", "-v", "error", *args, "-of", "csv=p=0", str(path)]).strip()


def _normalize(src: Path, dst: Path) -> None:
    """해상도·프레임·오디오 형식을 통일한다. 오디오가 없는 클립엔 무음을 채워 concat 이 깨지지 않게 한다."""
    has_audio = bool(_probe(src, "-select_streams", "a", "-show_entries", "stream=index"))
    seconds = _probe(src, "-select_streams", "v:0", "-show_entries", "stream=duration")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src)]
    if not has_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
    cmd += [
        "-map", "0:v:0", "-map", "0:a:0" if has_audio else "1:a:0",
        "-vf", _VF, "-af", "apad", "-t", seconds,  # 오디오 길이를 영상에 맞춘다
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100", "-ac", "2",
        str(dst),
    ]
    run_ffmpeg(cmd)


def _assemble_sync(clips: list[Path], out: Path) -> float:
    work = out.parent
    work.mkdir(parents=True, exist_ok=True)
    names: list[str] = []
    for i, clip in enumerate(clips):
        seg = work / f"seg{i}.mp4"
        _normalize(clip, seg)
        names.append(seg.name)
    (work / "concat.txt").write_text("".join(f"file '{n}'\n" for n in names), encoding="utf-8")
    run_ffmpeg(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "concat.txt",
         "-c", "copy", out.name],
        cwd=work,
    )
    return float(_probe(out, "-show_entries", "format=duration"))


async def assemble(clips: list[Path], out: Path) -> float:
    """반환: 총 길이(초)."""
    if not clips:
        raise VideoProviderError("이어붙일 영상 클립이 없어요.")
    if not ffmpeg_available():
        raise VideoProviderError("FFmpeg 를 찾을 수 없어요. 설치한 뒤 PATH 에 추가해 주세요.")
    return await asyncio.to_thread(_assemble_sync, clips, out.resolve())
