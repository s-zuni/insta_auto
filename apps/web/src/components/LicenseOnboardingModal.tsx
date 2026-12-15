"use client";

import { useEffect, useRef, useState } from "react";
import {
  DEMO_KEY_HINT, LICENSE_MOCK, normalizeKey, verifyLicense, type LicenseInfo,
} from "@/lib/licenseClient";

interface Props {
  onActivated: (key: string, info: LicenseInfo) => void;
}

const STEPS = [
  { emoji: "🔑", title: "라이선스 키 입력", text: "구매 후 받은 키를 붙여넣어 주세요." },
  { emoji: "✨", title: "주제·스타일 선택", text: "업종과 주제, 스타일만 고르면 돼요." },
  { emoji: "🚀", title: "검수 후 발행", text: "숏폼·쓰레드·블로그를 확인하고 한 번에 발행해요." },
];

/** 최초 접속 시 라이선스 키를 받는 온보딩 모달. 닫기 불가 — 활성화돼야 앱을 쓸 수 있다. */
export default function LicenseOnboardingModal({ onActivated }: Props) {
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => { inputRef.current?.focus(); }, []);

  async function submit() {
    if (busy) return;
    setBusy(true); setError(null);
    try {
      const res = await verifyLicense(key);
      if (res.ok) onActivated(normalizeKey(key), res.info);
      else setError(res.message);
    } catch {
      setError("확인 중 오류가 발생했어요. 잠시 후 다시 시도해 주세요.");
    } finally { setBusy(false); }
  }

  return (
    <div
      role="dialog" aria-modal="true" aria-labelledby="license-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4"
    >
      <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-xl">
        <h2 id="license-title" className="text-xl font-extrabold">환영합니다! 시작하기 전에 🎉</h2>
        <p className="mt-1 text-sm text-slate-500">라이선스 키를 입력하면 바로 사용할 수 있어요.</p>

        <ol className="my-4 grid gap-2 sm:grid-cols-3">
          {STEPS.map((s, i) => (
            <li key={s.title} className={`rounded-xl border p-3 text-xs ${i === 0 ? "border-brand bg-brand-soft" : "border-slate-200"}`}>
              <div className="text-lg">{s.emoji}</div>
              <div className="font-bold">{s.title}</div>
              <div className="text-slate-500">{s.text}</div>
            </li>
          ))}
        </ol>

        <label htmlFor="license-key" className="mb-1 block text-sm font-semibold text-slate-600">라이선스 키</label>
        <textarea
          id="license-key" ref={inputRef} value={key} rows={3} spellCheck={false} autoComplete="off"
          onChange={(e) => { setKey(e.target.value); setError(null); }}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void submit(); } }}
          placeholder="판매자에게 받은 키를 붙여넣기"
          aria-invalid={error ? true : undefined} aria-describedby={error ? "license-error" : undefined}
          className="w-full resize-none rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs focus:border-brand focus:outline-none"
        />
        {error && <p id="license-error" role="alert" className="mt-2 text-sm text-red-600">{error}</p>}

        {LICENSE_MOCK && (
          <p className="mt-2 rounded-lg bg-amber-50 p-2 text-xs text-amber-800">
            🧪 시연 모드: 서버 연결 전이라 <code className="font-mono">{DEMO_KEY_HINT}</code> 같은 <b>DEMO-</b> 키로 체험할 수 있어요.
          </p>
        )}

        <button
          onClick={() => void submit()} disabled={busy || key.trim().length === 0}
          className="mt-4 w-full rounded-xl bg-brand py-3 font-bold text-white transition hover:bg-brand-dark disabled:opacity-50"
        >
          {busy ? "확인 중…" : "시작하기"}
        </button>
        <p className="mt-3 text-center text-xs text-slate-400">키가 없으신가요? 구매처 안내 메일 또는 판매자에게 문의해 주세요.</p>
      </div>
    </div>
  );
}
