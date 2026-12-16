/**
 * 라이선스 키 검증 클라이언트.
 *
 * - 현재는 **Mock** 구현 (Supabase 키 발급 전). 네트워크 호출 없음.
 * - Supabase 연결 시 `verifyLicense` 안의 Mock 분기만 `licenses` 조회로 교체한다 (호출부는 그대로).
 * - 서명(Ed25519) 검증은 Agent(`core/license.py`)가 최종 권한을 가진다. 웹은 입력 검증·표시만 한다.
 * - 키 원문은 로그/콘솔에 출력하지 않는다.
 */

export type LicensePlan = "demo" | "pro";

export interface LicenseInfo {
  plan: LicensePlan;
  /** YYYY-MM-DD */
  expires: string;
  customer?: string;
}

export type LicenseCheck =
  | { ok: true; info: LicenseInfo }
  | { ok: false; message: string };

const STORAGE_KEY = "insta_auto.license";
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Supabase 환경변수가 모두 있으면 실서비스 경로. 지금은 없으니 항상 Mock. */
export const LICENSE_MOCK = !(
  process.env.NEXT_PUBLIC_SUPABASE_URL && process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY
);

/** 모달에 보여줄 시연용 키 (Mock 전용) */
export const DEMO_KEY_HINT = "DEMO-2026-ABCD";

const today = () => new Date().toISOString().slice(0, 10);

function addDays(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

function decodePayload(part: string): Record<string, unknown> | null {
  try {
    const b64 = part.replace(/-/g, "+").replace(/_/g, "/");
    const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
    const bytes = Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
    const parsed: unknown = JSON.parse(new TextDecoder().decode(bytes));
    return parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

/** 키 문자열 정리 (앞뒤 공백·줄바꿈·내부 공백 제거) */
export const normalizeKey = (raw: string) => raw.replace(/\s+/g, "");

function mockVerify(key: string): LicenseCheck {
  // 1) 시연용 키: DEMO-xxxx (DEMO-EXPIRED 는 만료 시나리오)
  if (/^DEMO-/i.test(key)) {
    if (/^DEMO-EXPIRED$/i.test(key)) return { ok: false, message: "라이선스가 만료되었습니다 (2020-01-01)." };
    if (key.length < 9) return { ok: false, message: "시연용 키 형식이 올바르지 않습니다." };
    return { ok: true, info: { plan: "demo", expires: addDays(30) } };
  }
  // 2) 실발급 키 형식 `payload.signature`: payload 만 읽어 만료 확인 (서명은 Agent 가 검증)
  if (key.includes(".")) {
    const payload = decodePayload(key.split(".")[0]);
    if (!payload) return { ok: false, message: "라이선스 키 형식이 올바르지 않습니다." };
    const exp = typeof payload.exp === "string" ? payload.exp : "";
    if (exp && exp < today()) return { ok: false, message: `라이선스가 만료되었습니다 (${exp}).` };
    return {
      ok: true,
      info: {
        plan: payload.plan === "pro" ? "pro" : "demo",
        expires: exp || addDays(365),
        customer: typeof payload.customer === "string" ? payload.customer : undefined,
      },
    };
  }
  return { ok: false, message: "라이선스 키 형식이 올바르지 않습니다. 판매자에게 받은 키를 그대로 붙여넣어 주세요." };
}

export async function verifyLicense(rawKey: string): Promise<LicenseCheck> {
  const key = normalizeKey(rawKey);
  if (key.length < 8) return { ok: false, message: "라이선스 키를 입력해 주세요." };
  if (LICENSE_MOCK) {
    await sleep(600); // 네트워크 지연 흉내
    return mockVerify(key);
  }
  // TODO(Supabase 연결 후): licenses 테이블에서 key 해시 조회 + revoke 여부 확인
  return { ok: false, message: "라이선스 서버 연결이 아직 준비되지 않았습니다." };
}

// ---------- 저장 (브라우저 localStorage; 접근 실패해도 앱은 동작) ----------
export function loadStoredKey(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

export function storeKey(key: string): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, key);
  } catch {
    /* 저장 불가 환경: 이번 세션에서만 유효 */
  }
}

export function clearStoredKey(): void {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* noop */
  }
}
