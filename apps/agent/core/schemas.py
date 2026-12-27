"""Web UI ↔ Agent 표준 입출력 모델.

⚠️ 계약(contract) 파일: 이 파일을 바꾸면 반드시 `apps/web/src/lib/types.ts` 도 같이 수정하고
`tests/test_api_contract.py` 를 통과시킬 것. (CLAUDE.md '계약 동기화 규칙' 참고)
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

StyleId = Literal["info", "story", "review", "promo", "empathy"]
Channel = Literal["instagram", "youtube", "threads", "naver_blog"]
PublishStatus = Literal["ok", "failed", "dry_run", "skipped"]
VideoStatus = Literal["none", "pending", "ready", "failed"]
NaverPublishMode = Literal["draft", "private", "public", "scheduled"]
NaverConnectionState = Literal["connected", "expired", "not_connected"]
SeoCheckStatus = Literal["pass", "warn", "fail"]


# ---------- 입력 ----------
class GenerateRequest(BaseModel):
    business_type: str = Field(..., description="업종 (예: 카페, 미용실)")
    topic: str = Field(..., min_length=2, description="마케팅 주제")
    style: StyleId = "info"
    brand_name: str = ""
    extra_context: str = Field("", description="사장님이 덧붙이는 정보 (가격, 위치, 이벤트 등)")
    render_video: bool = Field(True, description="False면 영상 렌더링을 건너뜀 (테스트/데모)")


# ---------- 콘텐츠 ----------
class Scene(BaseModel):
    narration: str = Field(..., description="TTS로 읽을 문장")
    on_screen_text: str = Field("", description="화면 상단 큰 텍스트")
    image_prompt: str = Field("", description="배경 이미지 프롬프트 (없으면 그라데이션)")
    # Flow 영상용 (하위호환 추가, 비어 있으면 narration 으로 대체)
    video_prompt: str = Field("", description="Flow 영상 샷 설명 (영어, 한 컷)")
    dialogue: str = Field("", description="Flow 영상 속 음성 대사 (한국어, 20~25자)")


class ShortsContent(BaseModel):
    title: str
    scenes: list[Scene]
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)
    video_path: str | None = None
    duration_sec: float | None = None


class ThreadsContent(BaseModel):
    posts: list[str] = Field(..., min_length=1, description="체인(첫 글 + 이어쓰기), 각 500자 이내")


class BlogImageItem(BaseModel):
    id: str
    local_path: str
    preview_url: str = ""
    filename: str = ""
    caption: str = ""
    slot_index: int | None = None
    is_thumbnail: bool = False
    anti_duplicate: bool = True


class NaverPublishOptions(BaseModel):
    mode: NaverPublishMode = "draft"
    category_name: str = ""
    scheduled_at: str | None = None
    allow_comment: bool = True
    allow_search: bool = True
    append_store_signature: bool = True


class BlogContent(BaseModel):
    title: str
    body_markdown: str
    tags: list[str] = Field(default_factory=list)
    meta_description: str = ""
    images: list[BlogImageItem] = Field(default_factory=list)
    naver_options: NaverPublishOptions = Field(default_factory=NaverPublishOptions)


class GeneratedContent(BaseModel):
    shorts: ShortsContent
    threads: ThreadsContent
    blog: BlogContent


class GenerateResponse(BaseModel):
    job_id: str
    content: GeneratedContent
    video_url: str | None = Field(None, description="Agent 기준 상대 경로 (/api/video/{job_id})")
    warnings: list[str] = Field(default_factory=list)
    mock: bool = Field(False, description="AI 키 없이 Mock 으로 생성됐는지")
    video_status: VideoStatus = Field("none", description="영상 진행 상태. none=요청 안 함")


class VideoStatusResponse(BaseModel):
    status: VideoStatus
    message: str = Field("", description="한국어 사유 (failed 일 때 원인)")
    video_url: str | None = Field(None, description="ready 일 때 /api/video/{job_id}")


# ---------- 발행 ----------
class PublishRequest(BaseModel):
    job_id: str
    channels: list[Channel] = Field(..., min_length=1)
    content: GeneratedContent = Field(..., description="사용자가 3분할 에디터에서 수정한 최종본")
    dry_run: bool = True


class PublishResult(BaseModel):
    channel: Channel
    status: PublishStatus
    url: str | None = None
    message: str = ""
    error_code: str | None = None
    action_hint: str | None = None


class PublishResponse(BaseModel):
    job_id: str
    results: list[PublishResult]


# ---------- 상태 ----------
class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    app_mode: str
    version: str
    ffmpeg: bool
    ai_configured: bool
    license: Literal["valid", "invalid", "not_required"]
    license_message: str = ""
    configured_channels: dict[str, bool] = Field(default_factory=dict)


# ---------- 네이버 블로그 · 매장 프로필 · SEO 진단 ----------
class StoreProfile(BaseModel):
    profile_id: str = "default"
    store_name: str = ""
    business_type: str = ""
    region: str = ""
    address: str = ""
    hours: str = ""
    parking: str = ""
    place_url: str = ""
    contact: str = ""
    tone: str = "친근한 사장님체"
    core_keywords: list[str] = Field(default_factory=list)
    signature_text: str = ""


class NaverStatusResponse(BaseModel):
    state: NaverConnectionState
    blog_id: str = ""
    chrome_available: bool = False
    profile_exists: bool = False
    categories: list[str] = Field(default_factory=list)
    selector_version: str = "builtin-v2"
    today_publish_count: int = 0
    last_checked_at: str | None = None
    message: str = ""


class NaverLoginResponse(BaseModel):
    ok: bool
    blog_id: str = ""
    categories: list[str] = Field(default_factory=list)
    message: str = ""


class SelectorCheckItem(BaseModel):
    key: str
    matched_selector: str | None = None
    count: int = 0
    ok: bool = False
    required: bool = True


class NaverSelectorCheckResponse(BaseModel):
    ok: bool
    selector_version: str
    items: list[SelectorCheckItem] = Field(default_factory=list)
    message: str = ""


class BlogLintRequest(BaseModel):
    title: str
    body_markdown: str
    tags: list[str] = Field(default_factory=list)
    images: list[BlogImageItem] = Field(default_factory=list)
    target_keyword: str = ""


class CopyViolationItem(BaseModel):
    category: str
    matched: str
    hint: str
    line: int


class SeoCheckItem(BaseModel):
    id: str
    label: str
    status: SeoCheckStatus
    detail: str


class BlogLintResponse(BaseModel):
    score: int
    char_count_no_space: int
    heading_count: int
    image_count: int
    unfilled_image_slots: int
    violations: list[CopyViolationItem] = Field(default_factory=list)
    seo_checks: list[SeoCheckItem] = Field(default_factory=list)
    html_preview: str = ""


class NaverPublishHistoryItem(BaseModel):
    id: int
    profile_id: str
    job_id: str
    title: str
    mode: NaverPublishMode
    status: PublishStatus
    url: str | None = None
    message: str = ""
    created_at: str = ""


class NaverHistoryResponse(BaseModel):
    today_count: int = 0
    daily_limit_warning: bool = False
    items: list[NaverPublishHistoryItem] = Field(default_factory=list)


# ---------- 사업 요약 .md 맞춤 자동화 ----------
class BusinessContextResponse(BaseModel):
    exists: bool
    path: str
    brand_name: str = ""
    business_type: str = ""
    one_liner: str = ""
    region: str = ""
    place_url: str = ""
    contact: str = ""
    tone: str = "친근한 사장님체"
    core_keywords: list[str] = Field(default_factory=list)
    recommended_topics: list[str] = Field(default_factory=list)
    markdown: str = ""


class BusinessContextUpdateRequest(BaseModel):
    markdown: str
    sync_store_profile: bool = True
