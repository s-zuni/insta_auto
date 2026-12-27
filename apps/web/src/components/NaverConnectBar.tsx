"use client";

import { useRef, useState } from "react";
import {
  checkNaverSelectors,
  getNaverHistory,
  loginNaver,
  saveBusinessContext,
  saveStoreProfile,
} from "@/lib/agentClient";
import type {
  BusinessContextResponse,
  NaverHistoryResponse,
  NaverSelectorCheckResponse,
  NaverStatusResponse,
  StoreProfile,
} from "@/lib/types";

interface Props {
  status: NaverStatusResponse | null;
  profile: StoreProfile | null;
  businessContext: BusinessContextResponse | null;
  onStatusRefresh: () => Promise<void> | void;
  onProfileSaved: (profile: StoreProfile) => void;
  onBusinessContextSaved: (ctx: BusinessContextResponse) => void;
}

const EMPTY_PROFILE: StoreProfile = {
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

const STATE_BADGE: Record<string, { text: string; cls: string }> = {
  connected: { text: "네이버 연결됨", cls: "bg-emerald-100 text-emerald-800" },
  expired: { text: "세션 만료", cls: "bg-amber-100 text-amber-800" },
  not_connected: { text: "미연결", cls: "bg-slate-200 text-slate-700" },
};

const MODE_LABEL: Record<string, string> = {
  draft: "임시저장",
  private: "비공개",
  scheduled: "예약발행",
  public: "전체공개",
};

export default function NaverConnectBar({
  status,
  profile,
  businessContext,
  onStatusRefresh,
  onProfileSaved,
  onBusinessContextSaved,
}: Props) {
  const mdFileRef = useRef<HTMLInputElement | null>(null);
  const [busyAction, setBusyAction] = useState<"login" | "check" | "history" | "save" | "biz" | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [profileOpen, setProfileOpen] = useState(false);
  const [draftProfile, setDraftProfile] = useState<StoreProfile>(profile ?? EMPTY_PROFILE);
  const [keywordsInput, setKeywordsInput] = useState((profile?.core_keywords ?? []).join(", "));

  const [bizOpen, setBizOpen] = useState(false);
  const [draftMd, setDraftMd] = useState(businessContext?.markdown ?? "");
  const [syncProfileOnMd, setSyncProfileOnMd] = useState(true);

  const [checkResult, setCheckResult] = useState<NaverSelectorCheckResponse | null>(null);
  const [historyData, setHistoryData] = useState<NaverHistoryResponse | null>(null);

  const badge = STATE_BADGE[status?.state ?? "not_connected"];

  async function handleLogin() {
    setBusyAction("login");
    setNotice("크롬 창이 열리면 네이버 로그인을 완료해 주세요 (최대 3분 대기)...");
    try {
      const res = await loginNaver();
      setNotice(res.message);
      await onStatusRefresh();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "네이버 로그인 연결 중 오류가 발생했습니다.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleCheckSelectors() {
    setBusyAction("check");
    setNotice(null);
    try {
      const res = await checkNaverSelectors();
      setCheckResult(res);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "에디터 점검 실패");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleOpenHistory() {
    setBusyAction("history");
    setNotice(null);
    try {
      const res = await getNaverHistory();
      setHistoryData(res);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "발행 이력 조회 실패");
    } finally {
      setBusyAction(null);
    }
  }

  function openProfileModal() {
    const base = profile ?? EMPTY_PROFILE;
    setDraftProfile(base);
    setKeywordsInput((base.core_keywords ?? []).join(", "));
    setProfileOpen(true);
  }

  async function handleSaveProfile() {
    setBusyAction("save");
    try {
      const next: StoreProfile = {
        ...draftProfile,
        core_keywords: keywordsInput
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      };
      const saved = await saveStoreProfile(next);
      onProfileSaved(saved);
      setProfileOpen(false);
      setNotice("매장 프로필을 저장했습니다. 다음 글 생성과 하단 서명에 자동 반영됩니다.");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "매장 프로필 저장 실패");
    } finally {
      setBusyAction(null);
    }
  }

  function openBizModal() {
    setDraftMd(businessContext?.markdown ?? "");
    setSyncProfileOnMd(true);
    setBizOpen(true);
  }

  async function handleMdFilePicked(files: FileList | null) {
    const file = files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      setDraftMd(text);
    } catch {
      setNotice(".md 파일을 읽는 중 오류가 발생했습니다.");
    }
  }

  async function handleSaveBusinessMd() {
    setBusyAction("biz");
    try {
      const saved = await saveBusinessContext({
        markdown: draftMd,
        sync_store_profile: syncProfileOnMd,
      });
      onBusinessContextSaved(saved);
      setBizOpen(false);
      setNotice(
        `사업 요약 .md (${saved.brand_name || saved.path})를 저장하고 맞춤 생성 설정에 반영했습니다.`
      );
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "사업 요약 .md 저장 실패");
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-bold text-slate-800">네이버 블로그 연동</span>
          <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${badge.cls}`}>
            {badge.text}
            {status?.blog_id ? ` (@${status.blog_id})` : ""}
          </span>
          {status && (
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                status.today_publish_count >= 2
                  ? "bg-amber-100 text-amber-800"
                  : "bg-slate-100 text-slate-600"
              }`}
              title="하루 2회 이상 연속 공개 발행은 네이버 노출에 불리할 수 있어요"
            >
              오늘 발행 {status.today_publish_count}건
              {status.today_publish_count >= 2 ? " (예약발행 권장)" : ""}
            </span>
          )}
          {status && !status.chrome_available && (
            <span className="rounded-full bg-red-100 px-2.5 py-0.5 text-xs font-semibold text-red-700">
              Chrome 미감지
            </span>
          )}
        </div>

        <div className="flex flex-wrap gap-2 text-xs">
          <button
            type="button"
            onClick={handleLogin}
            disabled={busyAction !== null}
            className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            {busyAction === "login"
              ? "로그인 대기 중..."
              : status?.state === "expired"
                ? "다시 로그인"
                : status?.state === "connected"
                  ? "계정 재연결"
                  : "네이버 로그인 연결"}
          </button>
          <button
            type="button"
            onClick={openBizModal}
            disabled={busyAction !== null}
            className="rounded-lg border border-brand/40 bg-brand-soft px-3 py-1.5 font-semibold text-brand-dark hover:border-brand disabled:opacity-50"
          >
            📄 사업 요약 .md {businessContext?.brand_name ? `(${businessContext.brand_name})` : ""}
          </button>
          <button
            type="button"
            onClick={openProfileModal}
            disabled={busyAction !== null}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:border-brand hover:text-brand disabled:opacity-50"
          >
            매장 프로필 {profile?.store_name ? `(${profile.store_name})` : ""}
          </button>
          <button
            type="button"
            onClick={handleCheckSelectors}
            disabled={busyAction !== null}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:border-brand hover:text-brand disabled:opacity-50"
          >
            {busyAction === "check" ? "점검 중..." : "에디터 점검"}
          </button>
          <button
            type="button"
            onClick={handleOpenHistory}
            disabled={busyAction !== null}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:border-brand hover:text-brand disabled:opacity-50"
          >
            발행 이력
          </button>
        </div>
      </div>

      {notice && (
        <div className="mt-2 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-700">{notice}</div>
      )}

      {/* 매장 프로필 모달 */}
      {profileOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-5 shadow-xl">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-base font-bold">매장 프로필 (1회 저장 · 자동 서명)</h3>
              <button
                type="button"
                onClick={() => setProfileOpen(false)}
                className="text-sm text-slate-500 hover:text-slate-800"
              >
                닫기
              </button>
            </div>
            <div className="space-y-2.5 text-sm">
              <div className="grid gap-2 sm:grid-cols-2">
                <label className="block">
                  <span className="text-xs font-semibold text-slate-600">상호명</span>
                  <input
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5"
                    value={draftProfile.store_name}
                    onChange={(e) => setDraftProfile({ ...draftProfile, store_name: e.target.value })}
                    placeholder="예: 모어던 커피 성수점"
                  />
                </label>
                <label className="block">
                  <span className="text-xs font-semibold text-slate-600">지역/상권</span>
                  <input
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5"
                    value={draftProfile.region}
                    onChange={(e) => setDraftProfile({ ...draftProfile, region: e.target.value })}
                    placeholder="예: 성수동 뚝섬역 5분"
                  />
                </label>
              </div>
              <label className="block">
                <span className="text-xs font-semibold text-slate-600">주소</span>
                <input
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5"
                  value={draftProfile.address}
                  onChange={(e) => setDraftProfile({ ...draftProfile, address: e.target.value })}
                  placeholder="서울시 성동구 ..."
                />
              </label>
              <div className="grid gap-2 sm:grid-cols-2">
                <label className="block">
                  <span className="text-xs font-semibold text-slate-600">영업시간</span>
                  <input
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5"
                    value={draftProfile.hours}
                    onChange={(e) => setDraftProfile({ ...draftProfile, hours: e.target.value })}
                    placeholder="매일 10:00~21:00"
                  />
                </label>
                <label className="block">
                  <span className="text-xs font-semibold text-slate-600">주차 안내</span>
                  <input
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5"
                    value={draftProfile.parking}
                    onChange={(e) => setDraftProfile({ ...draftProfile, parking: e.target.value })}
                    placeholder="매장 앞 2대 가능"
                  />
                </label>
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                <label className="block">
                  <span className="text-xs font-semibold text-slate-600">문의 연락처</span>
                  <input
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5"
                    value={draftProfile.contact}
                    onChange={(e) => setDraftProfile({ ...draftProfile, contact: e.target.value })}
                    placeholder="010-0000-0000 / 카카오채널"
                  />
                </label>
                <label className="block">
                  <span className="text-xs font-semibold text-slate-600">블로그 기본 말투</span>
                  <select
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5"
                    value={draftProfile.tone}
                    onChange={(e) => setDraftProfile({ ...draftProfile, tone: e.target.value })}
                  >
                    <option value="친근한 사장님체">친근한 사장님체 (~했어요)</option>
                    <option value="전문 원장님체">전문 원장님체 (~합니다)</option>
                    <option value="담백한 정보체">담백한 정보체</option>
                  </select>
                </label>
              </div>
              <label className="block">
                <span className="text-xs font-semibold text-slate-600">네이버 플레이스 / 예약 URL (링크 카드 자동 첨부)</span>
                <input
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5"
                  value={draftProfile.place_url}
                  onChange={(e) => setDraftProfile({ ...draftProfile, place_url: e.target.value })}
                  placeholder="https://naver.me/..."
                />
              </label>
              <label className="block">
                <span className="text-xs font-semibold text-slate-600">핵심 지역 키워드 (쉼표 구분)</span>
                <input
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5"
                  value={keywordsInput}
                  onChange={(e) => setKeywordsInput(e.target.value)}
                  placeholder="성수동 카페, 스페셜티 원두, 핸드드립"
                />
              </label>
              <label className="block">
                <span className="text-xs font-semibold text-slate-600">하단 고정 안내 문구</span>
                <textarea
                  rows={2}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5"
                  value={draftProfile.signature_text}
                  onChange={(e) => setDraftProfile({ ...draftProfile, signature_text: e.target.value })}
                  placeholder="방문 전 네이버 예약 주시면 대기 없이 안내해 드립니다."
                />
              </label>
            </div>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setProfileOpen(false)}
                className="rounded-lg border border-slate-300 px-4 py-2 text-sm text-slate-600"
              >
                취소
              </button>
              <button
                type="button"
                onClick={handleSaveProfile}
                disabled={busyAction === "save"}
                className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white hover:bg-brand-dark disabled:opacity-50"
              >
                {busyAction === "save" ? "저장 중..." : "저장"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 에디터 셀렉터 점검 모달 */}
      {checkResult && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="max-h-[85vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-5 shadow-xl">
            <div className="mb-2 flex items-center justify-between">
              <h3 className="text-base font-bold">네이버 에디터 DOM 점검 ({checkResult.selector_version})</h3>
              <button
                type="button"
                onClick={() => setCheckResult(null)}
                className="text-sm text-slate-500 hover:text-slate-800"
              >
                닫기
              </button>
            </div>
            <p
              className={`mb-3 rounded-lg px-3 py-2 text-xs font-semibold ${
                checkResult.ok ? "bg-emerald-50 text-emerald-800" : "bg-amber-50 text-amber-800"
              }`}
            >
              {checkResult.message}
            </p>
            {checkResult.items.length > 0 && (
              <div className="overflow-x-auto rounded-lg border border-slate-200">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-2.5 py-1.5">요소</th>
                      <th className="px-2.5 py-1.5">상태</th>
                      <th className="px-2.5 py-1.5">매칭 수</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {checkResult.items.map((item) => (
                      <tr key={item.key}>
                        <td className="px-2.5 py-1.5 font-mono">
                          {item.key}
                          {item.required ? " *" : ""}
                        </td>
                        <td className="px-2.5 py-1.5">
                          <span className={item.ok ? "text-emerald-700 font-semibold" : "text-red-600 font-semibold"}>
                            {item.ok ? "OK" : "MISSING"}
                          </span>
                        </td>
                        <td className="px-2.5 py-1.5 text-slate-500">{item.count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* 발행 이력 모달 */}
      {historyData && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="max-h-[85vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-5 shadow-xl">
            <div className="mb-2 flex items-center justify-between">
              <h3 className="text-base font-bold">네이버 블로그 발행 이력</h3>
              <button
                type="button"
                onClick={() => setHistoryData(null)}
                className="text-sm text-slate-500 hover:text-slate-800"
              >
                닫기
              </button>
            </div>
            <p className="mb-3 text-xs text-slate-600">
              오늘 실제 발행: <b>{historyData.today_count}건</b>
              {historyData.daily_limit_warning && (
                <span className="ml-2 text-amber-700 font-semibold">
                  (하루 2건 이상 발행 시 예약발행을 권장해요)
                </span>
              )}
            </p>
            {historyData.items.length === 0 ? (
              <p className="py-6 text-center text-xs text-slate-500">아직 기록된 발행 이력이 없습니다.</p>
            ) : (
              <ul className="space-y-2 text-xs">
                {historyData.items.map((it) => (
                  <li key={it.id} className="rounded-lg border border-slate-200 p-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-800">{it.title || "(제목 없음)"}</span>
                      <span
                        className={`rounded px-1.5 py-0.5 font-semibold ${
                          it.status === "ok" ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-700"
                        }`}
                      >
                        {MODE_LABEL[it.mode] ?? it.mode} · {it.status === "ok" ? "성공" : "실패"}
                      </span>
                    </div>
                    <div className="mt-1 text-slate-500">{it.message}</div>
                    <div className="mt-1 flex items-center justify-between text-slate-400">
                      <span>{it.created_at}</span>
                      {it.url && (
                        <a href={it.url} target="_blank" rel="noreferrer" className="text-brand underline">
                          열기
                        </a>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}

      {/* 사업 요약 .md 모달 */}
      {bizOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-5 shadow-xl">
            <div className="mb-2 flex items-center justify-between gap-2">
              <h3 className="text-base font-bold">📄 사업 요약 .md 맞춤 자동화 (BUSINESS.md)</h3>
              <button
                type="button"
                onClick={() => setBizOpen(false)}
                className="text-sm text-slate-500 hover:text-slate-800"
              >
                닫기
              </button>
            </div>
            <p className="mb-3 text-xs text-slate-600">
              여기에 정리된 브랜드명·업종·가격·링크·채널 가드레일·추천 주제를 AI 생성기와 네이버 블로그 서명에 자동으로 반영합니다.
            </p>
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-mono text-slate-500">{businessContext?.path || "BUSINESS.md"}</span>
              <div>
                <button
                  type="button"
                  onClick={() => mdFileRef.current?.click()}
                  className="rounded border border-slate-300 px-2.5 py-1 font-semibold text-slate-700 hover:border-brand"
                >
                  로컬 .md 파일 불러오기
                </button>
                <input
                  ref={mdFileRef}
                  type="file"
                  accept=".md,.txt"
                  className="hidden"
                  onChange={(e) => {
                    handleMdFilePicked(e.target.files);
                    e.target.value = "";
                  }}
                />
              </div>
            </div>
            <textarea
              rows={15}
              className="w-full rounded-lg border border-slate-300 p-3 font-mono text-xs leading-relaxed focus:border-brand focus:outline-none"
              value={draftMd}
              onChange={(e) => setDraftMd(e.target.value)}
              placeholder="# 사업 요약&#10;- **브랜드명**: ...&#10;- **업종**: 운세·사주"
            />
            <label className="mt-2 flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={syncProfileOnMd}
                onChange={(e) => setSyncProfileOnMd(e.target.checked)}
              />
              매장 프로필(상호·공식링크·키워드·하단 서명)도 함께 자동 동기화
            </label>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setBizOpen(false)}
                className="rounded-lg border border-slate-300 px-4 py-2 text-sm text-slate-600"
              >
                취소
              </button>
              <button
                type="button"
                onClick={handleSaveBusinessMd}
                disabled={busyAction === "biz"}
                className="rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-white hover:bg-brand-dark disabled:opacity-50"
              >
                {busyAction === "biz" ? "반영 중..." : "저장 & 맞춤 설정 동기화"}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
