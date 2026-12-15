import type {
  AgentHealth, GenerateRequest, GenerateResponse, PublishRequest, PublishResponse, VideoStatusResponse,
} from "./types";

export const APP_MODE: "demo" | "local" =
  process.env.NEXT_PUBLIC_APP_MODE === "local" ? "local" : "demo";
export const AGENT_URL = process.env.NEXT_PUBLIC_AGENT_URL ?? "http://127.0.0.1:8787";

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
  const scenario = mockScenario();
  const jobId = `demo-${Date.now()}`;
  if (scenario !== "none") mockPolls.set(jobId, { scenario, polls: 0 });
  const points = [
    `${req.business_type} 사장님이 직접 알려주는 ${req.topic} 핵심`,
    "현장에서 바로 써먹을 수 있는 방법만 골랐어요",
    "저장해두고 필요할 때 꺼내 보세요",
  ];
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
          narration: n, on_screen_text: i === 0 ? hook : `POINT ${i}`, image_prompt: "",
          video_prompt: "", dialogue: "",
        })),
        caption: `${hook}\n저장 필수!`,
        hashtags: [req.business_type, "소상공인", "사장님꿀팁"],
        video_path: null,
        duration_sec: null,
      },
      threads: { posts: [hook, ...points.map((p, i) => `${i + 1}. ${p}`), "궁금한 건 댓글로 물어봐줘"] },
      blog: {
        title: `${req.topic} | ${req.business_type} 사장님이 알려주는 핵심 정리`,
        body_markdown: `# ${req.topic}\n\n${hook}\n\n## 먼저 결론부터\n${points.map((p) => `- ${p}`).join("\n")}\n\n## 마무리\n문의는 언제든 편하게 주세요.`,
        tags: [req.business_type, shortTopic(req.topic).replace(/\s/g, ""), "소상공인"],
        meta_description: `${req.topic} 핵심을 ${req.business_type} 사장님이 정리했어요.`,
      },
    },
  };
}

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${AGENT_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail ?? `Agent 오류 (${res.status})`);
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
        channel, status: "dry_run" as const, url: null,
        message: "데모 모드 — 실제 업로드는 하지 않았습니다.",
      })),
    };
  }
  return http<PublishResponse>("/api/publish", { method: "POST", body: JSON.stringify(req) });
}

export const videoSrc = (videoUrl: string | null) => (videoUrl ? `${AGENT_URL}${videoUrl}` : null);
