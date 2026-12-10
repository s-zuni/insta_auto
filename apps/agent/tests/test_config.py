"""영상(Flow) 설정 기본값 — 약관 확인 전 실호출이 켜지지 않게 지킨다."""
import pytest
from pydantic import ValidationError

from apps.agent.core.config import Settings


@pytest.fixture(autouse=True)
def _clear_video_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for k in ("VIDEO_PROVIDER", "FLOW_PROFILE_DIR", "FLOW_CLIP_TIMEOUT_SEC", "FLOW_SCENE_COUNT"):
        monkeypatch.delenv(k, raising=False)


def test_video_defaults_are_safe() -> None:
    s = Settings(_env_file=None)
    assert s.video_provider == "fake"
    assert s.flow_scene_count == 4
    assert s.flow_clip_timeout_sec == 300
    assert s.flow_profile.parts[-1] == ".flow_profile"


@pytest.mark.parametrize("n", [2, 6])
def test_scene_count_is_bounded(monkeypatch: pytest.MonkeyPatch, n: int) -> None:
    monkeypatch.setenv("FLOW_SCENE_COUNT", str(n))
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_unknown_provider_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIDEO_PROVIDER", "veo_api")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
