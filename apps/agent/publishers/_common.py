"""업로더 공통 헬퍼 — 실패 사유를 한국어로, 토큰은 가려서."""
from __future__ import annotations

import re

import httpx

from ..core.schemas import Channel, PublishResult

_SECRET_QS = re.compile(r"(access_token|client_secret|refresh_token|token)=[^&\s'\"]+", re.I)


def redact(text: str) -> str:
    """URL 쿼리에 섞인 토큰류 값을 가린다 (httpx 오류 문구에 요청 URL 이 그대로 들어온다)."""
    return _SECRET_QS.sub(lambda m: f"{m.group(1)}=***", text)


def explain_error(e: BaseException) -> str:
    """예외 → 사용자에게 보여줄 한국어 사유 (토큰·URL 쿼리 비노출)."""
    if isinstance(e, httpx.HTTPStatusError):
        return f"플랫폼이 요청을 거절했어요 (HTTP {e.response.status_code}). 토큰 권한·만료를 확인해 주세요."
    if isinstance(e, httpx.TimeoutException):
        return "플랫폼 응답이 늦어 중단했어요. 잠시 뒤 다시 시도해 주세요."
    if isinstance(e, httpx.TransportError):
        return "플랫폼에 연결하지 못했어요. 네트워크를 확인해 주세요."
    return redact(f"{type(e).__name__}: {e}")


def skipped(channel: Channel, reason: str) -> PublishResult:
    """전제 조건(영상 등)이 없어 이번엔 건너뛴 채널."""
    return PublishResult(channel=channel, status="skipped", message=reason)


def video_precondition(channel: Channel, video_path) -> PublishResult | None:
    """영상 필요 채널(인스타·유튜브) 공통 검사. 통과하면 None."""
    from pathlib import Path

    if not video_path:
        return skipped(channel, "영상이 아직 없어서 건너뛰었어요. 영상 생성이 끝난 뒤 다시 발행해 주세요.")
    if not Path(video_path).exists():
        return skipped(channel, "영상 파일을 찾지 못해 건너뛰었어요. 영상 생성에 실패했다면 다시 만들어 주세요.")
    return None
