"use client";

import { useEffect, useState } from "react";
import LicenseOnboardingModal from "@/components/LicenseOnboardingModal";
import PreviewEditor from "@/components/PreviewEditor";
import {
  clearStoredKey, loadStoredKey, storeKey, verifyLicense, type LicenseInfo,
} from "@/lib/licenseClient";
import TopicStyleSelector, { type Selection } from "@/components/TopicStyleSelector";
import { APP_MODE, generate, getHealth, publish, videoSrc } from "@/lib/agentClient";
import { useVideoStatus, type VideoState } from "@/lib/useVideoStatus";
import { CHANNELS, INDUSTRIES } from "@/lib/presets";
import type { AgentHealth, Channel, GenerateResponse, PublishResult } from "@/lib/types";

const STATUS_LABEL: Record<string, string> = {
  ok: "✅ 발행 완료", dry_run: "🧪 검증 통과(Dry-run)", failed: "❌ 실패", skipped: "⏭️ 건너뜀",
};

/** 영상이 있어야 발행할 수 있는 채널 (쓰레드·블로그는 영상과 무관하게 바로 발행 가능) */
const VIDEO_CHANNELS: Channel[] = ["instagram", "youtube"];

export default function Home() {
  const [sel, setSel] = useState<Selection>({
    industryId: INDUSTRIES[0].id, topic: INDUSTRIES[0].topics[0], style: "info", brandName: "", extra: "",
  });
  const [gen, setGen] = useState<GenerateResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [channels, setChannels] = useState<Channel[]>(["instagram", "youtube", "threads", "naver_blog"]);
  const [dryRun, setDryRun] = useState(true);
  const [publishing, setPublishing] = useState(false);
  const [results, setResults] = useState<PublishResult[]>([]);
  const [health, setHealth] = useState<AgentHealth | null>(null);

  const video = useVideoStatus(gen);
  const videoReady = video.status === "ready";
  const videoReason: Record<string, string> = {
    pending: "영상 생성 중", failed: "영상 생성 실패", none: "영상 없음", ready: "",
  };
  // 영상이 준비되지 않았다면 인스타·유튜브는 발행 대상에서 뺀다
  const effectiveChannels = channels.filter((c) => videoReady || !VIDEO_CHANNELS.includes(c));

  const [license, setLicense] = useState<LicenseInfo | null>(null);
  const [licenseChecked, setLicenseChecked] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const h = await getHealth();
      if (cancelled) return;
      setHealth(h);
      // Agent 가 이미 유효(또는 검사 불필요)로 판단하면 모달 생략
      if (h && h.license !== "invalid") { setLicenseChecked(true); return; }
      const stored = loadStoredKey();
      if (stored) {
        const res = await verifyLicense(stored);
        if (cancelled) return;
        if (res.ok) setLicense(res.info); else clearStoredKey();
      }
      setLicenseChecked(true);
    })();
    return () => { cancelled = true; };
  }, []);

  const agentLicensed = !!health && health.license !== "invalid";
  const needsLicense = licenseChecked && !license && !agentLicensed;
  const agentDown = APP_MODE === "local" && !health;

  function onActivated(key: string, info: LicenseInfo) {
    storeKey(key);
    setLicense(info);
  }
  function onDeactivate() {
    if (!confirm("이 PC 에서 라이선스를 해제할까요? 다시 입력해야 사용할 수 있어요.")) return;
    clearStoredKey();
    setLicense(null);
  }

  async function onGenerate() {
    setLoading(true); setError(null); setResults([]);
    try {
      const industry = INDUSTRIES.find((i) => i.id === sel.industryId)!;
      setGen(await generate({
        business_type: industry.label, topic: sel.topic, style: sel.style,
        brand_name: sel.brandName, extra_context: sel.extra, render_video: true,
      }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "알 수 없는 오류");
    } finally { setLoading(false); }
  }

  async function onPublish() {
    if (!gen) return;
    if (!dryRun && !confirm("선택한 채널에 실제로 발행합니다. 계속할까요?")) return;
    setPublishing(true); setError(null);
    try {
      const res = await publish({ job_id: gen.job_id, channels: effectiveChannels, content: gen.content, dry_run: dryRun });
      setResults(res.results);
    } catch (e) {
      setError(e instanceof Error ? e.message : "발행 중 오류");
    } finally { setPublishing(false); }
  }

  const toggle = (c: Channel) =>
    setChannels((p) => (p.includes(c) ? p.filter((x) => x !== c) : [...p, c]));

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-4 py-8">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-extrabold">올인원 AI 마케팅 자동화</h1>
          <p className="text-sm text-slate-500">주제와 스타일만 고르면 숏폼·쓰레드·블로그를 한 번에.</p>
        </div>
        <div className="flex gap-2 text-xs">
          <span className={`rounded-full px-3 py-1 font-semibold ${APP_MODE === "demo" ? "bg-amber-100 text-amber-800" : "bg-emerald-100 text-emerald-800"}`}>
            {APP_MODE === "demo" ? "데모 모드" : "로컬 모드"}
          </span>
          {license && (
            <button
              onClick={onDeactivate} title="클릭하면 라이선스를 해제합니다"
              className="rounded-full bg-sky-100 px-3 py-1 font-semibold text-sky-800 hover:bg-sky-200"
            >
              {license.plan === "pro" ? "PRO" : "DEMO"} · ~{license.expires}
            </button>
          )}
          {health && (
            <span className="rounded-full bg-slate-200 px-3 py-1">
              AI {health.ai_configured ? "연결" : "Mock"} · FFmpeg {health.ffmpeg ? "OK" : "없음"}
            </span>
          )}
        </div>
      </header>

      {agentDown && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          로컬 에이전트에 연결할 수 없습니다. <code>scripts/start_local</code> 로 실행했는지 확인해 주세요.
        </div>
      )}
      {health?.license === "invalid" && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          라이선스 오류: {health.license_message}
        </div>
      )}

      <TopicStyleSelector value={sel} onChange={setSel} onSubmit={onGenerate} loading={loading} />

      {error && <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}

      {gen && (
        <>
          {gen.warnings.map((w) => (
            <div key={w} className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">{w}</div>
          ))}
          <VideoStatusBanner video={video} />
          <PreviewEditor content={gen.content} videoSrc={videoSrc(video.videoUrl)} videoStatus={video.status} onChange={(content) => setGen({ ...gen, content })} />

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-lg font-bold">3. 원클릭 발행</h2>
            <div className="mb-3 flex flex-wrap gap-3">
              {CHANNELS.map((c) => {
                const locked = VIDEO_CHANNELS.includes(c.id) && !videoReady;
                return (
                <label key={c.id} className={`flex items-center gap-2 text-sm ${locked ? "text-slate-400" : ""}`}>
                  <input
                    type="checkbox" checked={!locked && channels.includes(c.id)} disabled={locked}
                    onChange={() => toggle(c.id)}
                  />
                  {c.label}
                  {locked && <span className="text-xs text-amber-600">({videoReason[video.status]} — 영상이 끝나면 선택할 수 있어요)</span>}
                  {health && !health.configured_channels[c.id] && <span className="text-xs text-red-500">(키 미설정)</span>}
                </label>
                );
              })}
            </div>
            <label className="mb-4 flex items-center gap-2 text-sm">
              <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
              Dry-run (검증만 하고 실제 업로드는 하지 않음)
            </label>
            <button
              onClick={onPublish}
              disabled={publishing || effectiveChannels.length === 0}
              className={`w-full rounded-xl py-3 font-bold text-white disabled:opacity-50 ${dryRun ? "bg-slate-700 hover:bg-slate-800" : "bg-rose-600 hover:bg-rose-700"}`}
            >
              {publishing ? "처리 중…" : dryRun ? `🧪 검증 실행 (${effectiveChannels.length}개 채널)` : `🚀 선택한 ${effectiveChannels.length}개 채널에 실제 발행`}
            </button>
            {results.length > 0 && (
              <ul className="mt-4 space-y-2 text-sm">
                {results.map((r) => (
                  <li key={r.channel} className="rounded-lg bg-slate-50 p-3">
                    <b>{CHANNELS.find((c) => c.id === r.channel)?.label}</b> — {STATUS_LABEL[r.status]}
                    <div className="text-slate-500">{r.message}</div>
                    {r.url && <a href={r.url} target="_blank" rel="noreferrer" className="text-brand underline">{r.url}</a>}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
      {needsLicense && <LicenseOnboardingModal onActivated={onActivated} />}
    </main>
  );
}

/** 영상 진행 상태 안내 — 텍스트(쓰레드·블로그)는 영상과 무관하게 먼저 쓸 수 있다 */
function VideoStatusBanner({ video }: { video: VideoState }) {
  if (video.status === "none") return null;
  const style = {
    pending: "border-sky-200 bg-sky-50 text-sky-800",
    ready: "border-emerald-200 bg-emerald-50 text-emerald-800",
    failed: "border-red-200 bg-red-50 text-red-700",
  }[video.status];
  return (
    <div role="status" className={`rounded-xl border p-3 text-sm ${style}`}>
      {video.status === "pending" && (
        <>
          <b>🎬 영상을 만드는 중이에요 (몇 분 걸려요).</b> 생성 중에는 크롬 창을 건드리지 마세요.
          <div className="mt-1 text-xs">
            쓰레드·블로그 글은 지금 바로 고치고 발행할 수 있어요. 인스타·유튜브는 영상이 끝나면 선택할 수 있어요.
          </div>
        </>
      )}
      {video.status === "ready" && <b>✅ 영상이 준비됐어요. 확인한 뒤 인스타·유튜브도 발행할 수 있어요.</b>}
      {video.status === "failed" && (
        <>
          <b>❌ 영상 생성에 실패했어요.</b> 쓰레드·블로그는 그대로 발행할 수 있어요.
        </>
      )}
      {video.message && <div className="mt-1 text-xs opacity-80">{video.message}</div>}
    </div>
  );
}
