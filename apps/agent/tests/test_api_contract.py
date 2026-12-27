"""API 입출력 스키마 및 Mock 파이프라인 테스트. (외부 네트워크·실계정·API 키 없이 통과해야 함)"""
import base64
import io
import json
from datetime import date

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from PIL import Image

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

    async def fake_run(shorts, job_dir):
        return main_module.video_job.VideoResult("ready", "", mp4)

    monkeypatch.setattr(main_module.video_job, "run", fake_run)
    body = client.post("/api/generate", json={**REQ, "render_video": True}).json()
    # 텍스트를 먼저 돌려주고 영상은 뒤에서 만든다
    assert body["video_status"] == "pending" and body["video_url"] is None
    st = client.get(f"/api/video/{body['job_id']}/status").json()
    assert st == {"status": "ready", "message": "", "video_url": f"/api/video/{body['job_id']}"}


def test_video_status_failed_keeps_text(monkeypatch):
    async def fake_run(shorts, job_dir):
        return main_module.video_job.VideoResult("failed", "Flow 로그인이 필요해요")

    monkeypatch.setattr(main_module.video_job, "run", fake_run)
    r = client.post("/api/generate", json={**REQ, "render_video": True})
    assert r.status_code == 200  # 영상 실패해도 텍스트는 200
    body = r.json()
    assert body["content"]["threads"]["posts"]
    st = client.get(f"/api/video/{body['job_id']}/status").json()
    assert st["status"] == "failed" and "Flow 로그인" in st["message"] and st["video_url"] is None


def test_video_channels_wait_while_rendering(monkeypatch):
    content = client.post("/api/generate", json=REQ).json()["content"]
    monkeypatch.setitem(main_module._video_status, "busy", ("pending", ""))
    r = client.post("/api/publish", json={"job_id": "busy", "channels": ["instagram"], "content": content})
    result = r.json()["results"][0]
    assert result["status"] == "skipped" and "만들고" in result["message"]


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


@pytest.fixture
def _isolated_naver_storage(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "naver_state_db", str(tmp_path / "naver.db"))
    monkeypatch.setattr(settings, "agent_output_dir", str(tmp_path / "out"))
    monkeypatch.setattr(settings, "naver_profile_dir", str(tmp_path / "profile"))
    monkeypatch.setattr(settings, "naver_blog_id", "")
    monkeypatch.setattr(settings, "business_context_path", str(tmp_path / "BUSINESS.md"))


def test_naver_status_and_history_contract(_isolated_naver_storage):
    r = client.get("/api/naver/status")
    assert r.status_code == 200
    body = r.json()
    assert body["state"] in ("connected", "expired", "not_connected")
    assert "selector_version" in body
    assert body["today_publish_count"] == 0

    h = client.get("/api/naver/history")
    assert h.status_code == 200
    assert h.json()["today_count"] == 0
    assert h.json()["daily_limit_warning"] is False
    assert h.json()["items"] == []


def test_store_profile_roundtrip(_isolated_naver_storage):
    payload = {
        "profile_id": "default",
        "store_name": "모어던 커피",
        "business_type": "카페",
        "region": "성수동",
        "address": "서울시 성동구 성수일로 1",
        "hours": "10:00~21:00",
        "parking": "매장 앞 2대",
        "place_url": "https://naver.me/example",
        "contact": "010-1234-5678",
        "tone": "친근한 사장님체",
        "core_keywords": ["성수동카페", "핸드드립"],
        "signature_text": "방문 전 예약 주세요.",
    }
    put_res = client.put("/api/store-profile", json=payload)
    assert put_res.status_code == 200
    assert put_res.json()["store_name"] == "모어던 커피"

    get_res = client.get("/api/store-profile")
    assert get_res.status_code == 200
    assert get_res.json() == payload


def test_blog_lint_and_image_upload_roundtrip(_isolated_naver_storage):
    lint_res = client.post(
        "/api/blog/lint",
        json={
            "title": "성수동 카페 원두 보관법에 대해 정리",
            "body_markdown": "## 요약\n최고의 맛!\n[IMAGE:1 | 매장 사진]",
            "tags": ["성수동카페"],
            "target_keyword": "성수동 카페",
        },
    )
    assert lint_res.status_code == 200
    lint_body = lint_res.json()
    assert 0 <= lint_body["score"] <= 100
    assert lint_body["unfilled_image_slots"] == 1
    assert any(v["category"] == "번역투" for v in lint_body["violations"])
    assert "<article>" in lint_body["html_preview"]

    buf = io.BytesIO()
    Image.new("RGB", (240, 180), (120, 180, 220)).save(buf, format="PNG")
    up_res = client.post(
        "/api/blog/images",
        files={"file": ("cafe.png", buf.getvalue(), "image/png")},
        data={"job_id": "job123"},
    )
    assert up_res.status_code == 200
    item = up_res.json()
    assert item["preview_url"].startswith("/api/blog/images/")

    get_img = client.get(item["preview_url"])
    assert get_img.status_code == 200
    assert len(get_img.content) > 0

    bad_img = client.get("/api/blog/images/..secret")
    assert bad_img.status_code == 404


def test_business_context_api_and_tailored_generation(_isolated_naver_storage):
    from apps.agent.core.copy_rules import find_violations

    init_res = client.get("/api/business-context")
    assert init_res.status_code == 200
    assert init_res.json()["exists"] is False

    sample_md = "\n".join([
        "# 사업 요약",
        "## 1. 기본 사업 정보",
        "- **브랜드명**: MBTIJU (엠비티아이주)",
        "- **업종**: 운세·사주",
        "- **한줄소개**: 사주명리학과 MBTI 성격 유형을 결합한 맞춤 운세 리포트 플랫폼",
        "- **공식링크**: https://www.mbtiju.com",
        "- **문의연락처**: https://pf.kakao.com/_xcdXJX/chat",
        "- **핵심키워드**: MBTI사주, 사주MBTI, 3년심층사주리포트",
        "- **추천주제**: 내 사주 일간과 MBTI 연애 패턴 | 향후 3년 대운 흐름 보는 법",
        "## 5. 블로그 하단 고정 안내 (서명)",
        "오늘의 운세와 3년 심층 사주 리포트는 공식 웹에서 바로 확인해 보세요.",
    ])
    put_res = client.put(
        "/api/business-context",
        json={"markdown": sample_md, "sync_store_profile": True},
    )
    assert put_res.status_code == 200
    put_body = put_res.json()
    assert put_body["exists"] is True
    assert put_body["brand_name"] == "MBTIJU (엠비티아이주)"
    assert put_body["business_type"] == "운세·사주"
    assert len(put_body["recommended_topics"]) == 2

    # 매장 프로필 자동 동기화 확인
    prof = client.get("/api/store-profile").json()
    assert prof["store_name"] == "MBTIJU (엠비티아이주)"
    assert prof["place_url"] == "https://www.mbtiju.com"

    # 맞춤 생성 반영 및 금지어 0건 검증
    gen = client.post(
        "/api/generate",
        json={
            "business_type": "운세·사주",
            "topic": "내 사주 일간과 MBTI 연애 패턴",
            "style": "info",
            "render_video": False,
        },
    )
    assert gen.status_code == 200
    c = gen.json()["content"]
    assert "MBTIJU" in c["blog"]["title"]
    assert "https://www.mbtiju.com" in c["blog"]["body_markdown"]
    all_texts = [
        c["blog"]["title"],
        c["blog"]["body_markdown"],
        *c["threads"]["posts"],
        *(s["narration"] for s in c["shorts"]["scenes"]),
        c["shorts"]["caption"],
    ]
    assert [v for t in all_texts for v in find_violations(t)] == []


def test_foreign_origin_and_host_are_rejected():
    r = client.post("/api/generate", json=REQ, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert client.get("/health", headers={"Host": "evil.example"}).status_code == 400


def test_fake_or_unfinished_video_is_blocked():
    reason = main_module.video_block_reason
    assert "만들고" in reason(True, False, True)
    assert "시험용" in reason(False, True, False)
    assert reason(False, True, True) == "" and reason(False, False, True) == ""
