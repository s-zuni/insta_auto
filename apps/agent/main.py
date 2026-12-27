"""FastAPI 로컬 실행 에이전트 엔트리포인트.

실행(저장소 루트에서):  python -m uvicorn apps.agent.main:app --port 8787
"""
from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .core import business_context, llm
from .core.config import settings
from .core.license import check_license, require_license
from .core.schemas import (
    BlogImageItem,
    BlogLintRequest,
    BlogLintResponse,
    BusinessContextResponse,
    BusinessContextUpdateRequest,
    GeneratedContent,
    GenerateRequest,
    GenerateResponse,
    HealthResponse,
    NaverHistoryResponse,
    NaverLoginResponse,
    NaverSelectorCheckResponse,
    NaverStatusResponse,
    PublishRequest,
    PublishResponse,
    PublishResult,
    StoreProfile,
    VideoStatus,
    VideoStatusResponse,
)
from .generators.matrix_prompt import generate_all
from .media import shorts_composer
from .publishers import instagram, naver_blog, naver_formatter, naver_image, naver_store, threads, youtube

VERSION = "0.1.0"

app = FastAPI(title="insta_auto local agent", version=VERSION)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"],
)

# DNS rebinding 방지: 로컬 이름으로 온 요청만 받는다 ("testserver" 는 테스트 클라이언트)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def block_foreign_origin(request: Request, call_next):
    """다른 웹사이트가 로컬 에이전트를 몰래 조작하지 못하게 한다 (preflight 없는 POST 포함)."""
    origin = request.headers.get("origin")
    if origin and request.method not in ("GET", "HEAD", "OPTIONS") and origin not in settings.cors_origins:
        return JSONResponse({"detail": "허용되지 않은 출처예요"}, status_code=403)
    return await call_next(request)


# job_id → 최근 영상 경로 (프로세스 메모리; 로컬 단일 사용자 전제)
_videos: dict[str, Path] = {}
# job_id → (영상 상태, 한국어 메시지)
_video_status: dict[str, tuple[VideoStatus, str]] = {}


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    lic = check_license()
    return HealthResponse(
        app_mode=settings.app_mode, version=VERSION, ffmpeg=shorts_composer.ffmpeg_available(),
        ai_configured=llm.is_configured(), license=lic.state, license_message=lic.message,  # type: ignore[arg-type]
        configured_channels={
            "instagram": bool(settings.ig_user_id and settings.ig_access_token),
            "youtube": bool(settings.yt_refresh_token and settings.yt_client_id),
            "threads": bool(settings.threads_user_id and settings.threads_access_token),
            "naver_blog": bool(naver_store.resolve_blog_id()),
        },
    )


@app.post("/api/generate", response_model=GenerateResponse, dependencies=[Depends(require_license)])
async def generate(req: GenerateRequest) -> GenerateResponse:
    job_id = uuid.uuid4().hex[:12]
    content, mock = await generate_all(req)
    warnings: list[str] = []
    video_url = None
    video_status: VideoStatus = "none"
    if mock:
        warnings.append("ANTHROPIC_API_KEY 가 없어 Mock 콘텐츠로 생성했습니다.")
    if req.render_video:
        try:
            path, dur = await shorts_composer.render(content.shorts, settings.output_dir / job_id)
            content.shorts.video_path = str(path)
            content.shorts.duration_sec = dur
            _videos[job_id] = path
            video_url = f"/api/video/{job_id}"
            video_status = "ready"
            _video_status[job_id] = ("ready", "")
        except Exception as e:  # noqa: BLE001  (영상 실패해도 텍스트 콘텐츠는 돌려준다)
            warnings.append(f"영상 생성 실패: {e}")
            video_status = "failed"
            _video_status[job_id] = ("failed", f"영상 생성 실패: {e}")
    return GenerateResponse(
        job_id=job_id, content=content, video_url=video_url, warnings=warnings, mock=mock,
        video_status=video_status,
    )


@app.get("/api/video/{job_id}/status", response_model=VideoStatusResponse)
def video_status(job_id: str) -> VideoStatusResponse:
    """영상 진행 상태 (웹이 폴링). 아직 영상 요청이 없던 job 은 none 이 아니라 404."""
    if job_id in _video_status:
        status, message = _video_status[job_id]
    elif (settings.output_dir / job_id / "shorts.mp4").exists():
        status, message = "ready", ""
    else:
        raise HTTPException(404, "해당 작업의 영상 정보가 없습니다")
    return VideoStatusResponse(
        status=status, message=message, video_url=f"/api/video/{job_id}" if status == "ready" else None,
    )


@app.get("/api/video/{job_id}")
def video(job_id: str) -> FileResponse:
    path = _videos.get(job_id) or (settings.output_dir / job_id / "shorts.mp4")
    if not path.exists():
        raise HTTPException(404, "영상이 없습니다")
    return FileResponse(path, media_type="video/mp4")


@app.post("/api/publish", response_model=PublishResponse, dependencies=[Depends(require_license)])
async def publish(req: PublishRequest) -> PublishResponse:
    c: GeneratedContent = req.content
    # 클라이언트가 보낸 파일 경로는 믿지 않고, 업로드된 이미지 id 로만 찾는다
    for img in c.blog.images:
        img.local_path = str(naver_image.find_image_path_by_id(img.id) or "")
    video_path = Path(c.shorts.video_path) if c.shorts.video_path else _videos.get(req.job_id)
    jobs = {
        "instagram": lambda: instagram.publish(c.shorts, video_path, req.dry_run),
        "youtube": lambda: youtube.publish(c.shorts, video_path, req.dry_run),
        "threads": lambda: threads.publish(c.threads, req.dry_run),
        "naver_blog": lambda: naver_blog.publish(c.blog, req.dry_run, job_id=req.job_id),
    }
    # 채널은 독립 실행 — 하나가 실패해도 나머지는 계속
    results = await asyncio.gather(*(jobs[ch]() for ch in req.channels), return_exceptions=True)
    out: list[PublishResult] = []
    for ch, r in zip(req.channels, results):
        out.append(r if isinstance(r, PublishResult)
                   else PublishResult(channel=ch, status="failed", message=f"{type(r).__name__}: {r}"))
    return PublishResponse(job_id=req.job_id, results=out)


# ---------- 네이버 블로그 전용 보조 엔드포인트 ----------
@app.get("/api/naver/status", response_model=NaverStatusResponse)
def naver_status() -> NaverStatusResponse:
    return naver_blog.get_status()


@app.post("/api/naver/login", response_model=NaverLoginResponse)
async def naver_login() -> NaverLoginResponse:
    return await naver_blog.login_interactive()


@app.post("/api/naver/check-selectors", response_model=NaverSelectorCheckResponse, dependencies=[Depends(require_license)])
async def naver_check_selectors() -> NaverSelectorCheckResponse:
    return await naver_blog.check_selectors()


@app.get("/api/naver/history", response_model=NaverHistoryResponse, dependencies=[Depends(require_license)])
def naver_history() -> NaverHistoryResponse:
    today_cnt = naver_store.count_today_publishes()
    return NaverHistoryResponse(
        today_count=today_cnt,
        daily_limit_warning=today_cnt >= 2,
        items=naver_store.get_publish_history(),
    )


@app.post("/api/blog/lint", response_model=BlogLintResponse)
def blog_lint(req: BlogLintRequest) -> BlogLintResponse:
    return naver_formatter.lint_blog(req)


@app.post("/api/blog/images", response_model=BlogImageItem, dependencies=[Depends(require_license)])
async def upload_blog_image(
    file: UploadFile = File(...),
    job_id: str = Form("manual"),
) -> BlogImageItem:
    data = await file.read()
    try:
        return naver_image.save_uploaded_image(file.filename or "photo.jpg", data, job_id=job_id)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/blog/images/{image_id}")
def get_blog_image(image_id: str) -> FileResponse:
    path = naver_image.find_image_path_by_id(image_id)
    if path is None:
        raise HTTPException(404, "이미지를 찾을 수 없습니다")
    return FileResponse(path)


@app.get("/api/store-profile", response_model=StoreProfile)
def get_store_profile() -> StoreProfile:
    return naver_store.get_store_profile()


@app.put("/api/store-profile", response_model=StoreProfile)
def put_store_profile(profile: StoreProfile) -> StoreProfile:
    return naver_store.save_store_profile(profile)


@app.get("/api/business-context", response_model=BusinessContextResponse)
def get_business_context() -> BusinessContextResponse:
    return business_context.get_business_context()


@app.put("/api/business-context", response_model=BusinessContextResponse)
def put_business_context(req: BusinessContextUpdateRequest) -> BusinessContextResponse:
    return business_context.save_business_context(
        req.markdown,
        sync_store_profile=req.sync_store_profile,
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("apps.agent.main:app", host=settings.agent_host, port=settings.agent_port)
