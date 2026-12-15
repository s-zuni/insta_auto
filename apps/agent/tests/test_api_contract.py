"""API 입출력 스키마 및 Mock 파이프라인 테스트. (외부 네트워크·실계정·API 키 없이 통과해야 함)"""
import base64
import json
from datetime import date

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from apps.agent import main as main_module
from apps.agent.core import license as lic
from apps.agent.core.config import settings
from apps.agent.core.schemas import GeneratedContent, Scene
from apps.agent.main import app


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings, "license_enforce", False)


client = TestClient(app)
REQ = {"business_type": "카페", "topic": "원두 보관법", "style": "info", "render_video": False}


def test_health_shape():
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert set(body["configured_channels"]) == {"instagram", "youtube", "threads", "naver_blog"}


def test_cors_allows_local_web():
    """Web(localhost:3000) 브라우저가 Agent 를 호출할 수 있어야 한다."""
    r = client.options("/api/generate", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST",
    })
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_generate_returns_three_contents_in_mock():
    r = client.post("/api/generate", json=REQ)
    assert r.status_code == 200
    body = r.json()
    assert body["mock"] is True
    GeneratedContent.model_validate(body["content"])  # 스키마 계약
    assert len(body["content"]["shorts"]["scenes"]) >= 3
    assert all(len(p) <= 500 for p in body["content"]["threads"]["posts"])
    assert body["content"]["blog"]["body_markdown"]


def test_scene_new_fields_are_backward_compatible():
    """video_prompt/dialogue 가 없는 기존 페이로드도 그대로 통과해야 한다 (하위호환)."""
    s = Scene.model_validate({"narration": "안녕하세요"})
    assert s.video_prompt == "" and s.dialogue == ""


def test_generate_without_video_reports_none():
    body = client.post("/api/generate", json=REQ).json()
    assert body["video_status"] == "none"
    assert body["video_url"] is None
    # 영상 요청이 없던 job 은 상태 조회 시 404
    assert client.get(f"/api/video/{body['job_id']}/status").status_code == 404


def test_video_status_ready(monkeypatch, tmp_path):
    mp4 = tmp_path / "shorts.mp4"
    mp4.write_bytes(b"x")

    async def fake_render(shorts, job_dir):
        return mp4, 30.0

    monkeypatch.setattr(main_module.shorts_composer, "render", fake_render)
    body = client.post("/api/generate", json={**REQ, "render_video": True}).json()
    assert body["video_status"] == "ready" and body["video_url"]
    st = client.get(f"/api/video/{body['job_id']}/status").json()
    assert st == {"status": "ready", "message": "", "video_url": body["video_url"]}


def test_video_status_failed_keeps_text(monkeypatch):
    async def boom(shorts, job_dir):
        raise RuntimeError("Flow 로그인이 필요해요")

    monkeypatch.setattr(main_module.shorts_composer, "render", boom)
    r = client.post("/api/generate", json={**REQ, "render_video": True})
    assert r.status_code == 200  # 영상 실패해도 텍스트는 200
    body = r.json()
    assert body["video_status"] == "failed" and body["content"]["threads"]["posts"]
    st = client.get(f"/api/video/{body['job_id']}/status").json()
    assert st["status"] == "failed" and "Flow 로그인" in st["message"] and st["video_url"] is None


def test_generate_rejects_bad_style():
    assert client.post("/api/generate", json={**REQ, "style": "nope"}).status_code == 422


def test_publish_dry_run_all_channels():
    gen = client.post("/api/generate", json=REQ).json()
    r = client.post("/api/publish", json={
        "job_id": gen["job_id"], "channels": ["threads", "naver_blog", "instagram", "youtube"],
        "content": gen["content"], "dry_run": True,
    })
    assert r.status_code == 200
    by_ch = {x["channel"]: x for x in r.json()["results"]}
    assert by_ch["threads"]["status"] == "dry_run"
    assert by_ch["naver_blog"]["status"] == "dry_run"
    # 영상 없이 렌더링을 건너뛰었으므로 영상 채널은 실패가 아니라 "건너뜀" + 한국어 사유
    assert by_ch["instagram"]["status"] == "skipped" and "영상" in by_ch["instagram"]["message"]
    assert by_ch["youtube"]["status"] == "skipped"


def test_license_enforced_blocks_without_key(monkeypatch):
    monkeypatch.setattr(settings, "license_enforce", True)
    monkeypatch.setattr(settings, "license_key", "")
    assert client.post("/api/generate", json=REQ).status_code == 403
    assert client.get("/health").json()["license"] == "invalid"  # health 는 항상 열려 있어야 함


def test_license_roundtrip_and_hwid_binding():
    sk = Ed25519PrivateKey.generate()
    pub = base64.b64encode(sk.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()

    def issue(hwid: str, exp: str) -> str:
        payload = json.dumps({"hwid": hwid, "exp": exp}).encode()
        def enc(b: bytes) -> str:
            return base64.urlsafe_b64encode(b).rstrip(b"=").decode()

        return f"{enc(payload)}.{enc(sk.sign(payload))}"

    today = date(2026, 6, 1)
    assert lic.verify_license_key(issue("H1", "2026-12-31"), pub, "H1", today).state == "valid"
    assert lic.verify_license_key(issue("H1", "2026-12-31"), pub, "H2", today).state == "invalid"
    assert lic.verify_license_key(issue("H1", "2026-01-01"), pub, "H1", today).state == "invalid"
    assert lic.verify_license_key("garbage.sig", pub, "H1", today).state == "invalid"
