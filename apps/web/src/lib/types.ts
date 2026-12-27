/**
 * Agent(FastAPI) 와 주고받는 표준 타입.
 * ⚠️ `apps/agent/core/schemas.py` 와 1:1 대응. 한쪽을 바꾸면 반드시 같이 수정할 것.
 */
export type StyleId = "info" | "story" | "review" | "promo" | "empathy";
export type Channel = "instagram" | "youtube" | "threads" | "naver_blog";
export type PublishStatus = "ok" | "failed" | "dry_run" | "skipped";
export type VideoStatus = "none" | "pending" | "ready" | "failed";
export type NaverPublishMode = "draft" | "private" | "public" | "scheduled";
export type NaverConnectionState = "connected" | "expired" | "not_connected";
export type SeoCheckStatus = "pass" | "warn" | "fail";

export interface GenerateRequest {
  business_type: string;
  topic: string;
  style: StyleId;
  brand_name?: string;
  extra_context?: string;
  render_video?: boolean;
}

export interface Scene {
  narration: string;
  on_screen_text: string;
  image_prompt: string;
  /** Flow 영상 샷 설명(영어). 하위호환 추가 필드 */
  video_prompt?: string;
  /** Flow 영상 속 음성 대사(한국어 20~25자). 하위호환 추가 필드 */
  dialogue?: string;
}

export interface ShortsContent {
  title: string;
  scenes: Scene[];
  caption: string;
  hashtags: string[];
  video_path: string | null;
  duration_sec: number | null;
}

export interface ThreadsContent {
  posts: string[];
}

export interface BlogImageItem {
  id: string;
  local_path: string;
  preview_url?: string;
  filename?: string;
  caption?: string;
  slot_index?: number | null;
  is_thumbnail?: boolean;
  anti_duplicate?: boolean;
}

export interface NaverPublishOptions {
  mode: NaverPublishMode;
  category_name: string;
  scheduled_at: string | null;
  allow_comment: boolean;
  allow_search: boolean;
  append_store_signature: boolean;
}

export interface BlogContent {
  title: string;
  body_markdown: string;
  tags: string[];
  meta_description: string;
  images?: BlogImageItem[];
  naver_options?: NaverPublishOptions;
}

export interface GeneratedContent {
  shorts: ShortsContent;
  threads: ThreadsContent;
  blog: BlogContent;
}

export interface GenerateResponse {
  job_id: string;
  content: GeneratedContent;
  video_url: string | null;
  warnings: string[];
  mock: boolean;
  /** 영상 진행 상태. 없으면 "none" 으로 취급 */
  video_status?: VideoStatus;
}

export interface VideoStatusResponse {
  status: VideoStatus;
  message: string;
  video_url: string | null;
}

export interface PublishRequest {
  job_id: string;
  channels: Channel[];
  content: GeneratedContent;
  dry_run: boolean;
}

export interface PublishResult {
  channel: Channel;
  status: PublishStatus;
  url: string | null;
  message: string;
  error_code?: string | null;
  action_hint?: string | null;
}

export interface PublishResponse {
  job_id: string;
  results: PublishResult[];
}

export interface AgentHealth {
  status: "ok";
  app_mode: string;
  version: string;
  ffmpeg: boolean;
  ai_configured: boolean;
  license: "valid" | "invalid" | "not_required";
  license_message: string;
  configured_channels: Record<Channel, boolean>;
}

export interface StoreProfile {
  profile_id: string;
  store_name: string;
  business_type: string;
  region: string;
  address: string;
  hours: string;
  parking: string;
  place_url: string;
  contact: string;
  tone: string;
  core_keywords: string[];
  signature_text: string;
}

export interface NaverStatusResponse {
  state: NaverConnectionState;
  blog_id: string;
  chrome_available: boolean;
  profile_exists: boolean;
  categories: string[];
  selector_version: string;
  today_publish_count: number;
  last_checked_at: string | null;
  message: string;
}

export interface NaverLoginResponse {
  ok: boolean;
  blog_id: string;
  categories: string[];
  message: string;
}

export interface SelectorCheckItem {
  key: string;
  matched_selector: string | null;
  count: number;
  ok: boolean;
  required: boolean;
}

export interface NaverSelectorCheckResponse {
  ok: boolean;
  selector_version: string;
  items: SelectorCheckItem[];
  message: string;
}

export interface BlogLintRequest {
  title: string;
  body_markdown: string;
  tags: string[];
  images?: BlogImageItem[];
  target_keyword?: string;
}

export interface CopyViolationItem {
  category: string;
  matched: string;
  hint: string;
  line: number;
}

export interface SeoCheckItem {
  id: string;
  label: string;
  status: SeoCheckStatus;
  detail: string;
}

export interface BlogLintResponse {
  score: number;
  char_count_no_space: number;
  heading_count: number;
  image_count: number;
  unfilled_image_slots: number;
  violations: CopyViolationItem[];
  seo_checks: SeoCheckItem[];
  html_preview: string;
}

export interface NaverPublishHistoryItem {
  id: number;
  profile_id: string;
  job_id: string;
  title: string;
  mode: NaverPublishMode;
  status: PublishStatus;
  url: string | null;
  message: string;
  created_at: string;
}

export interface NaverHistoryResponse {
  today_count: number;
  daily_limit_warning: boolean;
  items: NaverPublishHistoryItem[];
}

export interface BusinessContextResponse {
  exists: boolean;
  path: string;
  brand_name: string;
  business_type: string;
  one_liner: string;
  region: string;
  place_url: string;
  contact: string;
  tone: string;
  core_keywords: string[];
  recommended_topics: string[];
  markdown: string;
}

export interface BusinessContextUpdateRequest {
  markdown: string;
  sync_store_profile?: boolean;
}
