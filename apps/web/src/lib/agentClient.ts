import type {
  AgentHealth,
  BlogImageItem,
  BlogLintRequest,
  BlogLintResponse,
  BusinessContextResponse,
  BusinessContextUpdateRequest,
  GenerateRequest,
  GenerateResponse,
  NaverHistoryResponse,
  NaverLoginResponse,
  NaverPublishOptions,
  NaverSelectorCheckResponse,
  NaverStatusResponse,
  PublishRequest,
  PublishResponse,
  SeoCheckItem,
  StoreProfile,
  VideoStatusResponse,
} from "./types";

export const APP_MODE: "demo" | "local" =
  process.env.NEXT_PUBLIC_APP_MODE === "local" ? "local" : "demo";
export const AGENT_URL = process.env.NEXT_PUBLIC_AGENT_URL ?? "http://127.0.0.1:8787";

const DEMO_PROFILE_KEY = "insta_auto_demo_store_profile_v1";
const DEMO_BIZ_KEY = "insta_auto_demo_business_context_v1";

const DEFAULT_STORE_PROFILE: StoreProfile = {
  profile_id: "default",
  store_name: "",
  business_type: "",
  region: "",
  address: "",
  hours: "",
  parking: "",
  place_url: "",
  contact: "",
  tone: "친근한 사장님체",
  core_keywords: [],
  signature_text: "",
};

export const DEFAULT_NAVER_OPTIONS: NaverPublishOptions = {
  mode: "draft",
  category_name: "",
  scheduled_at: null,
  allow_comment: true,
  allow_search: true,
  append_store_signature: true,
};

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

// ---------- Demo Mock (Vercel 시연용: 실제 영상/업로드 없음) ----------
/** 스타일별 훅 — 5가지 스타일이 데모에서도 서로 다르게 보이도록 */
/** 긴 주제("A, B 해야 할까")는 훅·태그에서 앞부분만 쓴다 */
const shortTopic = (t: string) => t.split(/[,，]/)[0].trim() || t;
const MOCK_HOOKS: Record<GenerateRequest["style"], (t: string) => string> = {
  info: (t) => `${t}, 이 3가지만 알면 돼요`,
  story: (t) => `${t}, 시작은 작은 고민이었어요`,
  review: (t) => `${t}, 직접 해보고 달라진 점`,
  promo: (t) => `${t}, 이번 주만 안내드려요`,
  empathy: (t) => `${t}, 혼자 끙끙 앓고 계셨죠?`,
};

/** 데모의 영상 진행 시나리오. 주소에 `?mockVideo=failed|none` 을 붙이면 다른 상태를 볼 수 있다. */
export type MockVideoScenario = "ready" | "failed" | "none";
const POLLS_BEFORE_DONE = 3;
const mockPolls = new Map<string, { scenario: MockVideoScenario; polls: number }>();

function mockScenario(): MockVideoScenario {
  if (typeof window === "undefined") return "ready";
  const v = new URLSearchParams(window.location.search).get("mockVideo");
  return v === "failed" || v === "none" ? v : "ready";
}

function mockGenerate(req: GenerateRequest): GenerateResponse {
  const hook = MOCK_HOOKS[req.style](shortTopic(req.topic));
  const brand = req.brand_name?.trim() || `우리 ${req.business_type}`;
  const scenario = mockScenario();
  const jobId = `demo-${Date.now()}`;
  if (scenario !== "none") mockPolls.set(jobId, { scenario, polls: 0 });
  const points = [
    `${req.business_type} 사장님이 직접 알려주는 ${req.topic} 핵심`,
    "현장에서 바로 써먹을 수 있는 방법만 골랐어요",
    "저장해두고 필요할 때 꺼내 보세요",
  ];
  const blogBody = [
    `# ${req.topic} | ${req.business_type} 사장님이 알려주는 핵심 정리`,
    "",
    hook,
    `${brand} 현장에서 손님들이 자주 묻는 ${req.topic} 기준을 알기 쉽게 정리했어요.`,
    "",
    "## 먼저 결론부터",
    ...points.map((p) => `- [ ] ${p}`),
    "",
    "[IMAGE:1 | 매장 또는 대표 상품 전체 모습이 잘 보이는 첫 사진]",
    "",
    `## 1. ${points[0]}`,
    `${req.topic} 기준을 처음부터 잡아두면 불필요한 시행착오를 크게 줄일 수 있어요.`,
    "실제 현장에서 안내할 때도 이 순서를 먼저 확인하면 고객 만족도가 훨씬 높아집니다.",
    "[IMAGE:2 | 핵심 과정을 가까이서 찍은 사진]",
    "",
    `## 2. ${points[1]}`,
    "상황에 맞춰 무리하지 않고 차근차근 적용해 보는 것이 좋습니다.",
    "[IMAGE:3 | 디테일이나 비교 포인트가 보이는 사진]",
    "",
    "---",
    "## 방문 전 확인 체크리스트",
    "- [ ] 원하는 시간대와 매장 위치를 먼저 확인해 두기",
    "- [ ] 궁금한 점은 방문 전 편하게 문의해 보기",
    "",
    "## 마무리",
    `더 궁금한 점은 ${brand}으로 언제든 편하게 문의 주세요.`,
  ].join("\n");

  return {
    job_id: jobId,
    video_url: null,
    video_status: scenario === "none" ? "none" : "pending",
    mock: true,
    warnings: ["데모 모드: 샘플 콘텐츠이며 영상 생성·실제 업로드는 로컬 패키지에서 동작합니다."],
    content: {
      shorts: {
        title: hook,
        scenes: [hook, ...points, "더 궁금하면 문의 주세요"].map((n, i) => ({
          narration: n,
          on_screen_text: i === 0 ? hook : `POINT ${i}`,
          image_prompt: "",
          video_prompt: "",
          dialogue: "",
        })),
        caption: `${hook}\n저장 필수!`,
        hashtags: [req.business_type, "소상공인", "사장님꿀팁"],
        video_path: null,
        duration_sec: null,
      },
      threads: { posts: [hook, ...points.map((p, i) => `${i + 1}. ${p}`), "궁금한 건 댓글로 물어봐줘"] },
      blog: {
        title: `${req.topic} | ${req.business_type} 사장님이 알려주는 핵심 정리`,
        body_markdown: blogBody,
        tags: [req.business_type, shortTopic(req.topic).replace(/\s/g, ""), "소상공인", "사장님꿀팁", "매장안내"],
        meta_description: `${req.topic} 핵심을 ${req.business_type} 사장님이 정리했어요.`,
        images: [],
        naver_options: { ...DEFAULT_NAVER_OPTIONS },
      },
    },
  };
}

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function demoLintBlog(req: BlogLintRequest): BlogLintResponse {
  const stripped = req.body_markdown
    .replace(/^\s*\[IMAGE:\d+(?:\s*\|\s*[^\]]*)?\]\s*$/gm, "")
    .replace(/^\s*\(사진\s*:[^)]*\)\s*$/gm, "")
    .trim();
  const charCountNoSpace = stripped.replace(/\s+/g, "").length;
  const headingCount = (req.body_markdown.match(/^#{2,6}\s+.+$/gm) ?? []).length;
  const slotMatches = req.body_markdown.match(/^\s*(?:\[IMAGE:\d+[^\]]*\]|\(사진\s*:[^)]*\))\s*$/gm) ?? [];
  const imageCount = req.images?.length ?? 0;
  const unfilled = Math.max(0, slotMatches.length - imageCount);
  const titleLen = req.title.trim().length;

  const seoChecks: SeoCheckItem[] = [
    {
      id: "title_length",
      label: "제목 길이",
      status: titleLen >= 15 && titleLen <= 35 ? "pass" : titleLen >= 8 ? "warn" : "fail",
      detail: `현재 ${titleLen}자 (15~35자 권장)`,
    },
    {
      id: "body_length",
      label: "본문 분량",
      status: charCountNoSpace >= 1000 ? "pass" : stripped.length >= 300 ? "warn" : "fail",
      detail: `공백 제외 ${charCountNoSpace}자`,
    },
    {
      id: "headings",
      label: "소제목 구성",
      status: headingCount >= 3 ? "pass" : headingCount >= 1 ? "warn" : "fail",
      detail: `소제목 ${headingCount}개`,
    },
    {
      id: "images",
      label: "사진 첨부",
      status: imageCount >= 3 && unfilled === 0 ? "pass" : imageCount >= 1 || slotMatches.length > 0 ? "warn" : "fail",
      detail: `첨부 ${imageCount}장 · 빈 슬롯 ${unfilled}개`,
    },
    {
      id: "tags",
      label: "태그 개수",
      status: req.tags.length >= 5 ? "pass" : req.tags.length >= 1 ? "warn" : "fail",
      detail: `태그 ${req.tags.length}개`,
    },
  ];
  const score = Math.round(
    seoChecks.reduce((acc, s) => acc + (s.status === "pass" ? 20 : s.status === "warn" ? 10 : 0), 0)
  );
  const htmlLines = stripped
    .split("\n")
    .filter((l) => l.trim().length > 0)
    .map((l) => {
      if (l.startsWith("## ")) return `<h2>${escapeHtml(l.slice(3))}</h2>`;
      if (l.startsWith("---")) return "<hr />";
      return `<p>${escapeHtml(l)}</p>`;
    });
  return {
    score,
    char_count_no_space: charCountNoSpace,
    heading_count: headingCount,
    image_count: imageCount,
    unfilled_image_slots: unfilled,
    violations: [],
    seo_checks: seoChecks,
    html_preview: `<article><h1>${escapeHtml(req.title)}</h1>${htmlLines.join("")}</article>`,
  };
}

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${AGENT_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw Object.assign(new Error(detail.detail ?? `Agent 오류 (${res.status})`), { status: res.status });
  }
  return res.json() as Promise<T>;
}

// ---------- Public API ----------
export async function getHealth(): Promise<AgentHealth | null> {
  if (APP_MODE === "demo") return null;
  try {
    return await http<AgentHealth>("/health");
  } catch {
    return null; // Agent 미기동
  }
}

export async function generate(req: GenerateRequest): Promise<GenerateResponse> {
  if (APP_MODE === "demo") {
    await sleep(900);
    return mockGenerate(req);
  }
  return http<GenerateResponse>("/api/generate", { method: "POST", body: JSON.stringify(req) });
}

/** 영상 진행 상태 폴링용. 데모 모드는 pending → ready|failed 를 흉내 낸다(실제 영상 파일은 없음). */
export async function getVideoStatus(jobId: string): Promise<VideoStatusResponse> {
  if (APP_MODE === "demo") {
    const m = mockPolls.get(jobId);
    if (!m) return { status: "none", message: "데모 모드 — 영상을 요청하지 않았어요.", video_url: null };
    m.polls += 1;
    if (m.polls < POLLS_BEFORE_DONE) return { status: "pending", message: "데모: 영상을 만드는 중이에요…", video_url: null };
    if (m.scenario === "failed") return { status: "failed", message: "데모: 영상 생성에 실패한 상황이에요.", video_url: null };
    return { status: "ready", message: "데모: 영상이 준비됐어요 (샘플 파일은 없어요).", video_url: null };
  }
  return http<VideoStatusResponse>(`/api/video/${encodeURIComponent(jobId)}/status`);
}

export async function publish(req: PublishRequest): Promise<PublishResponse> {
  if (APP_MODE === "demo") {
    await sleep(700);
    return {
      job_id: req.job_id,
      results: req.channels.map((channel) => ({
        channel,
        status: "dry_run" as const,
        url: null,
        message: "데모 모드 — 실제 업로드는 하지 않았습니다.",
      })),
    };
  }
  return http<PublishResponse>("/api/publish", { method: "POST", body: JSON.stringify(req) });
}

export async function getNaverStatus(): Promise<NaverStatusResponse> {
  if (APP_MODE === "demo") {
    return {
      state: "not_connected",
      blog_id: "",
      chrome_available: true,
      profile_exists: false,
      categories: ["일상", "매장소식", "꿀팁"],
      selector_version: "demo",
      today_publish_count: 0,
      last_checked_at: null,
      message: "데모 모드에서는 로그인 연결 대신 기능 미리보기만 지원합니다.",
    };
  }
  return http<NaverStatusResponse>("/api/naver/status");
}

export async function loginNaver(): Promise<NaverLoginResponse> {
  if (APP_MODE === "demo") {
    return { ok: false, blog_id: "", categories: [], message: "로컬 모드에서만 네이버 로그인을 연결할 수 있습니다." };
  }
  return http<NaverLoginResponse>("/api/naver/login", { method: "POST" });
}

export async function checkNaverSelectors(): Promise<NaverSelectorCheckResponse> {
  if (APP_MODE === "demo") {
    return {
      ok: false,
      selector_version: "demo",
      items: [],
      message: "로컬 모드에서만 실제 네이버 에디터 DOM 점검을 실행할 수 있습니다.",
    };
  }
  return http<NaverSelectorCheckResponse>("/api/naver/check-selectors", { method: "POST" });
}

export async function getNaverHistory(): Promise<NaverHistoryResponse> {
  if (APP_MODE === "demo") {
    return { today_count: 0, daily_limit_warning: false, items: [] };
  }
  return http<NaverHistoryResponse>("/api/naver/history");
}

export async function lintBlog(req: BlogLintRequest): Promise<BlogLintResponse> {
  if (APP_MODE === "demo") {
    return demoLintBlog(req);
  }
  return http<BlogLintResponse>("/api/blog/lint", { method: "POST", body: JSON.stringify(req) });
}

export async function uploadBlogImage(file: File, jobId = "manual"): Promise<BlogImageItem> {
  if (APP_MODE === "demo") {
    return {
      id: `demo-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      local_path: file.name,
      preview_url: URL.createObjectURL(file),
      filename: file.name,
      caption: "",
      slot_index: null,
      is_thumbnail: false,
      anti_duplicate: true,
    };
  }
  const form = new FormData();
  form.append("file", file);
  form.append("job_id", jobId);
  const res = await fetch(`${AGENT_URL}/api/blog/images`, { method: "POST", body: form });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail ?? `이미지 업로드 실패 (${res.status})`);
  }
  return res.json() as Promise<BlogImageItem>;
}

export async function getStoreProfile(): Promise<StoreProfile> {
  if (APP_MODE === "demo") {
    if (typeof window !== "undefined") {
      try {
        const raw = window.localStorage.getItem(DEMO_PROFILE_KEY);
        if (raw) return { ...DEFAULT_STORE_PROFILE, ...JSON.parse(raw) };
      } catch {
        // ignore storage errors
      }
    }
    return { ...DEFAULT_STORE_PROFILE };
  }
  return http<StoreProfile>("/api/store-profile");
}

export async function saveStoreProfile(profile: StoreProfile): Promise<StoreProfile> {
  if (APP_MODE === "demo") {
    if (typeof window !== "undefined") {
      try {
        window.localStorage.setItem(DEMO_PROFILE_KEY, JSON.stringify(profile));
      } catch {
        // ignore storage errors
      }
    }
    return profile;
  }
  return http<StoreProfile>("/api/store-profile", { method: "PUT", body: JSON.stringify(profile) });
}

const DEFAULT_DEMO_BUSINESS_CONTEXT: BusinessContextResponse = {
  exists: true,
  path: "BUSINESS.md",
  brand_name: "MBTIJU (엠비티아이주)",
  business_type: "운세·사주",
  one_liner:
    "정통 사주명리학(만세력 8자·일간·십성·대운)과 16가지 MBTI 성격 유형을 결합한 AI 초개인화 운세·심층 리포트 플랫폼",
  region: "온라인 웹 서비스",
  place_url: "https://www.mbtiju.com",
  contact: "카카오톡 채널 1:1 상담 (https://pf.kakao.com/_xcdXJX/chat)",
  tone: "친근한 사장님체",
  core_keywords: ["MBTI사주", "사주MBTI", "엠비티아이주", "3년심층사주리포트", "카톡사주상담"],
  recommended_topics: [
    "내 사주 일간과 MBTI가 충돌할 때 나타나는 연애 패턴",
    "이직·퇴사 결정 전 확인해야 할 향후 3년 대운·세운 흐름",
    "도화살·역마살·화개살을 MBTI 성격 언어로 쉽게 풀이하는 법",
  ],
  markdown:
    "# 사업 요약\n- **브랜드명**: MBTIJU (엠비티아이주)\n- **업종**: 운세·사주\n- **공식링크**: https://www.mbtiju.com\n",
};

export async function getBusinessContext(): Promise<BusinessContextResponse> {
  if (APP_MODE === "demo") {
    if (typeof window !== "undefined") {
      try {
        const raw = window.localStorage.getItem(DEMO_BIZ_KEY);
        if (raw) return { ...DEFAULT_DEMO_BUSINESS_CONTEXT, ...JSON.parse(raw) };
      } catch {
        // ignore storage errors
      }
    }
    return { ...DEFAULT_DEMO_BUSINESS_CONTEXT };
  }
  return http<BusinessContextResponse>("/api/business-context");
}

export async function saveBusinessContext(
  req: BusinessContextUpdateRequest
): Promise<BusinessContextResponse> {
  if (APP_MODE === "demo") {
    const next: BusinessContextResponse = {
      ...DEFAULT_DEMO_BUSINESS_CONTEXT,
      markdown: req.markdown,
      exists: true,
    };
    if (typeof window !== "undefined") {
      try {
        window.localStorage.setItem(DEMO_BIZ_KEY, JSON.stringify(next));
      } catch {
        // ignore storage errors
      }
    }
    return next;
  }
  return http<BusinessContextResponse>("/api/business-context", {
    method: "PUT",
    body: JSON.stringify(req),
  });
}

export const blogImageSrc = (previewUrl?: string): string => {
  if (!previewUrl) return "";
  if (previewUrl.startsWith("blob:") || previewUrl.startsWith("http://") || previewUrl.startsWith("https://")) {
    return previewUrl;
  }
  return `${AGENT_URL}${previewUrl}`;
};

export const videoSrc = (videoUrl: string | null) => (videoUrl ? `${AGENT_URL}${videoUrl}` : null);
