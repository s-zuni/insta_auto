"""기획의 장면 → Flow 프롬프트. 대사는 생성 전에 금지어 검사를 한다."""
from __future__ import annotations

from ..core.copy_rules import find_violations
from ..core.schemas import Scene
from .video_provider import ClipRequest

# 장면마다 목소리가 바뀌지 않도록 설명을 고정한다
VOICE = "a calm, friendly Korean shop owner in their 30s, natural conversational Korean"
DEFAULT_SHOT = "A small shop owner working at a counter with a laptop, gentle slow push-in"
NO_TEXT = "No on-screen text, subtitles, captions, signs, logos or brand names. No face close-ups."


def pick_scenes(scenes: list[Scene], count: int) -> list[Scene]:
    """장면 수 상한(크레딧). 첫 장면(훅)과 마지막 장면(CTA)은 남긴다."""
    if len(scenes) <= count:
        return list(scenes)
    return [*scenes[: count - 1], scenes[-1]]


def dialogue_of(scene: Scene) -> str:
    return (scene.dialogue or scene.narration).strip()


def check_dialogues(scenes: list[Scene]) -> str:
    """금지 표현이 있으면 한국어 사유, 없으면 빈 문자열. (생성 후엔 못 고치므로 먼저 검사)"""
    bad = [
        f"장면 {i}: '{v.matched}' → {v.hint}"
        for i, s in enumerate(scenes, 1)
        for v in find_violations(dialogue_of(s))
    ]
    return "; ".join(bad)


def build_clip_request(scene: Scene) -> ClipRequest:
    shot = scene.video_prompt.strip() or DEFAULT_SHOT
    line = dialogue_of(scene).replace('"', "'")
    return ClipRequest(
        prompt=(
            f"Vertical 9:16 video. {shot}. "
            f'Voice: {VOICE}, saying in Korean: "{line}" {NO_TEXT}'
        )
    )
