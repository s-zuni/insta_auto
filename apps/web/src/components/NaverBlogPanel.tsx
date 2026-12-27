"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  blogImageSrc,
  DEFAULT_NAVER_OPTIONS,
  lintBlog,
  uploadBlogImage,
} from "@/lib/agentClient";
import type {
  BlogContent,
  BlogImageItem,
  BlogLintResponse,
  NaverPublishMode,
  NaverPublishOptions,
  NaverStatusResponse,
  StoreProfile,
} from "@/lib/types";

interface Props {
  jobId?: string;
  blog: BlogContent;
  naverStatus?: NaverStatusResponse | null;
  storeProfile?: StoreProfile | null;
  onChange: (next: BlogContent) => void;
}

interface ParsedSlot {
  slotIndex: number;
  description: string;
}

const MODE_OPTIONS: { id: NaverPublishMode; label: string; hint: string }[] = [
  { id: "draft", label: "임시저장(권장)", hint: "에디터에 임시저장만 해두어 안전" },
  { id: "private", label: "비공개", hint: "내 블로그에 비공개로 올려 확인" },
  { id: "scheduled", label: "예약발행", hint: "원하는 날짜·시간에 자동 공개" },
  { id: "public", label: "전체공개", hint: "즉시 전체공개 발행" },
];

const area =
  "w-full rounded-lg border border-slate-200 p-2 text-sm leading-relaxed focus:border-brand focus:outline-none";

function parseImageSlots(bodyMarkdown: string): ParsedSlot[] {
  const slots: ParsedSlot[] = [];
  const used = new Set<number>();
  let nextAuto = 1;
  const rx = /^\s*(?:\[IMAGE:(\d+)(?:\s*\|\s*([^\]]*))?\]|\(사진\s*:\s*([^)]*)\))\s*$/;
  for (const line of bodyMarkdown.split("\n")) {
    const m = line.match(rx);
    if (!m) continue;
    let idx: number;
    let desc: string;
    if (m[1]) {
      idx = Number(m[1]);
      desc = (m[2] ?? "").trim();
    } else {
      while (used.has(nextAuto)) nextAuto += 1;
      idx = nextAuto;
      nextAuto += 1;
      desc = (m[3] ?? "").trim();
    }
    used.add(idx);
    slots.push({ slotIndex: idx, description: desc || `사진 ${idx}` });
  }
  return slots;
}

export default function NaverBlogPanel({
  jobId = "manual",
  blog,
  naverStatus,
  storeProfile,
  onChange,
}: Props) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [targetKeyword, setTargetKeyword] = useState(
    () => storeProfile?.core_keywords?.[0] ?? ""
  );
  const [lint, setLint] = useState<BlogLintResponse | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [copiedNotice, setCopiedNotice] = useState<string | null>(null);

  const blogRef = useRef(blog);
  blogRef.current = blog;
  // 쉼표를 입력하는 도중에 지워지지 않게 입력값을 따로 들고 있는다
  const [tagDraft, setTagDraft] = useState<string | null>(null);

  const images = useMemo(() => blog.images ?? [], [blog.images]);
  const options: NaverPublishOptions = useMemo(
    () => ({ ...DEFAULT_NAVER_OPTIONS, ...(blog.naver_options ?? {}) }),
    [blog.naver_options]
  );
  const slots = useMemo(() => parseImageSlots(blog.body_markdown), [blog.body_markdown]);

  // 디바운스된 실시간 SEO · 금지어 진단
  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(() => {
      lintBlog({
        title: blog.title,
        body_markdown: blog.body_markdown,
        tags: blog.tags,
        images,
        target_keyword: targetKeyword,
      })
        .then((res) => {
          if (!cancelled) setLint(res);
        })
        .catch(() => {
          // 진단 실패 시 에디터 입력 방해하지 않음
        });
    }, 350);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [blog.title, blog.body_markdown, blog.tags, images, targetKeyword]);

  function updateOptions(patch: Partial<NaverPublishOptions>) {
    onChange({
      ...blog,
      naver_options: { ...options, ...patch },
    });
  }

  function updateImages(nextImages: BlogImageItem[]) {
    onChange({ ...blog, images: nextImages });
  }

  async function handleFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;
    setUploading(true);
    setUploadError(null);
    try {
      const takenSlots = new Set(
        images.map((im) => im.slot_index).filter((v): v is number => v !== null && v !== undefined)
      );
      const openSlots = slots.map((s) => s.slotIndex).filter((idx) => !takenSlots.has(idx));
      const added: BlogImageItem[] = [];
      for (const file of Array.from(fileList)) {
        const uploaded = await uploadBlogImage(file, jobId);
        const nextSlot = openSlots.shift() ?? null;
        added.push({
          ...uploaded,
          slot_index: nextSlot,
          is_thumbnail: images.length === 0 && added.length === 0,
          anti_duplicate: true,
        });
      }
      const latest = blogRef.current;
      onChange({ ...latest, images: [...(latest.images ?? []), ...added] });
    } catch (e) {
      setUploadError(e instanceof Error ? e.message : "사진 업로드 실패");
    } finally {
      setUploading(false);
    }
  }

  function insertSnippet(snippet: string) {
    const base = blog.body_markdown.trimEnd();
    onChange({ ...blog, body_markdown: `${base}\n\n${snippet}` });
  }

  async function handleCopyRichHtml() {
    const htmlStr =
      lint?.html_preview ||
      `<article><h1>${blog.title}</h1><p>${blog.body_markdown}</p></article>`;
    try {
      if (typeof ClipboardItem !== "undefined" && navigator.clipboard?.write) {
        const item = new ClipboardItem({
          "text/html": new Blob([htmlStr], { type: "text/html" }),
          "text/plain": new Blob([`${blog.title}\n\n${blog.body_markdown}`], {
            type: "text/plain",
          }),
        });
        await navigator.clipboard.write([item]);
      } else {
        await navigator.clipboard.writeText(`${blog.title}\n\n${blog.body_markdown}`);
      }
      setCopiedNotice("서식 포함 원고를 복사했어요. 네이버 글쓰기 창에 붙여넣기(Ctrl+V) 하세요!");
      setTimeout(() => setCopiedNotice(null), 4000);
    } catch {
      setCopiedNotice("클립보드 권한이 거부되어 복사에 실패했습니다.");
    }
  }

  const writeUrl = naverStatus?.blog_id
    ? `https://blog.naver.com/${naverStatus.blog_id}?Redirect=Write`
    : "https://section.blog.naver.com";

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-bold">📝 네이버 블로그</h3>
        {lint && (
          <span
            className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
              lint.score >= 80
                ? "bg-emerald-100 text-emerald-800"
                : lint.score >= 55
                  ? "bg-amber-100 text-amber-800"
                  : "bg-red-100 text-red-700"
            }`}
          >
            SEO 점수 {lint.score}점
          </span>
        )}
      </div>

      {/* 제목 & 키워드 */}
      <div>
        <div className="mb-1 flex items-center justify-between text-xs text-slate-500">
          <span className="font-semibold">제목 (15~35자 권장)</span>
          <span
            className={
              blog.title.trim().length >= 15 && blog.title.trim().length <= 35
                ? "text-emerald-600"
                : "text-amber-600"
            }
          >
            {blog.title.trim().length}자
          </span>
        </div>
        <input
          className={`${area} font-semibold`}
          value={blog.title}
          onChange={(e) => onChange({ ...blog, title: e.target.value })}
          placeholder="핵심 키워드를 앞쪽에 배치한 제목"
        />
        <input
          className="mt-1.5 w-full rounded-lg border border-slate-200 px-2.5 py-1 text-xs focus:border-brand focus:outline-none"
          value={targetKeyword}
          onChange={(e) => setTargetKeyword(e.target.value)}
          placeholder="핵심 검색 키워드 입력 (선택 · 예: 성수동 카페)"
        />
      </div>

      {/* 마크다운 본문 + 빠른 삽입 */}
      <div>
        <div className="mb-1 flex flex-wrap items-center justify-between gap-1">
          <span className="text-xs font-semibold text-slate-500">본문</span>
          <div className="flex gap-1 text-[11px]">
            <button
              type="button"
              onClick={() => insertSnippet("## 소제목")}
              className="rounded border border-slate-200 px-1.5 py-0.5 text-slate-600 hover:border-brand"
            >
              + 소제목
            </button>
            <button
              type="button"
              onClick={() =>
                insertSnippet(`[IMAGE:${Math.max(0, ...slots.map((s) => s.slotIndex)) + 1} | 사진 설명을 적으세요]`)
              }
              className="rounded border border-slate-200 px-1.5 py-0.5 text-slate-600 hover:border-brand"
            >
              + 사진슬롯
            </button>
            <button
              type="button"
              onClick={() => insertSnippet("---")}
              className="rounded border border-slate-200 px-1.5 py-0.5 text-slate-600 hover:border-brand"
            >
              + 구분선
            </button>
          </div>
        </div>
        <textarea
          rows={13}
          className={area}
          value={blog.body_markdown}
          onChange={(e) => onChange({ ...blog, body_markdown: e.target.value })}
        />
        <div className="mt-0.5 flex justify-between text-xs text-slate-400">
          <span>
            {lint ? `공백 제외 ${lint.char_count_no_space}자 · 소제목 ${lint.heading_count}개` : ""}
          </span>
          <span>전체 {blog.body_markdown.length}자</span>
        </div>
      </div>

      {/* 로컬 사진 업로드 & 슬롯 매핑 */}
      <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 space-y-2">
        <div className="flex items-center justify-between text-xs">
          <span className="font-bold text-slate-700">
            📷 매장 사진 첨부 ({images.length}장 / 추천 슬롯 {slots.length}개)
          </span>
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            className="rounded-md bg-brand px-2.5 py-1 font-semibold text-white hover:bg-brand-dark disabled:opacity-50"
          >
            {uploading ? "업로드 중..." : "사진 추가"}
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            multiple
            className="hidden"
            onChange={(e) => {
              handleFiles(e.target.files);
              e.target.value = "";
            }}
          />
        </div>

        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            handleFiles(e.dataTransfer.files);
          }}
          className={`rounded-lg border border-dashed p-2.5 text-center text-xs transition ${
            dragActive
              ? "border-brand bg-brand-soft text-brand-dark"
              : "border-slate-300 bg-white text-slate-500"
          }`}
        >
          여기에 매장 사진을 끌어다 놓으세요 (자동 EXIF 제거 · 리사이즈 · 중복 방지 적용)
        </div>

        {slots.length > 0 && (
          <ul className="space-y-1 text-[11px] text-slate-600">
            {slots.map((s) => {
              const matched = images.find((im) => im.slot_index === s.slotIndex);
              return (
                <li key={s.slotIndex} className="flex items-center gap-1.5">
                  <span
                    className={`inline-block h-2 w-2 rounded-full ${
                      matched ? "bg-emerald-500" : "bg-amber-400"
                    }`}
                  />
                  <span className="font-semibold">슬롯 {s.slotIndex}:</span>
                  <span className="truncate">{s.description}</span>
                </li>
              );
            })}
          </ul>
        )}

        {uploadError && <div className="text-xs text-red-600">{uploadError}</div>}

        {images.length > 0 && (
          <div className="space-y-2 pt-1">
            {images.map((img, idx) => (
              <div
                key={img.id}
                className="flex gap-2 rounded-lg border border-slate-200 bg-white p-2 text-xs"
              >
                {img.preview_url ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={blogImageSrc(img.preview_url)}
                    alt={img.filename ?? "업로드 이미지"}
                    className="h-14 w-14 shrink-0 rounded object-cover"
                  />
                ) : (
                  <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded bg-slate-100 text-[10px] text-slate-500">
                    사진
                  </div>
                )}
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center justify-between gap-1">
                    <span className="truncate font-semibold text-slate-700">
                      {img.filename || `사진 ${idx + 1}`}
                    </span>
                    <button
                      type="button"
                      onClick={() => updateImages(images.filter((x) => x.id !== img.id))}
                      className="text-red-500 hover:underline"
                    >
                      삭제
                    </button>
                  </div>
                  <input
                    className="w-full rounded border border-slate-200 px-2 py-0.5 text-xs"
                    placeholder="사진 하단 캡션 (선택)"
                    value={img.caption ?? ""}
                    onChange={(e) =>
                      updateImages(
                        images.map((x) =>
                          x.id === img.id ? { ...x, caption: e.target.value } : x
                        )
                      )
                    }
                  />
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-600">
                    <select
                      className="rounded border border-slate-200 px-1 py-0.5"
                      value={img.slot_index ?? ""}
                      onChange={(e) => {
                        const val = e.target.value ? Number(e.target.value) : null;
                        updateImages(
                          images.map((x) =>
                            x.id === img.id ? { ...x, slot_index: val } : x
                          )
                        );
                      }}
                    >
                      <option value="">순서대로 배치</option>
                      {slots.map((s) => (
                        <option key={s.slotIndex} value={s.slotIndex}>
                          슬롯 {s.slotIndex}
                        </option>
                      ))}
                    </select>
                    <label className="flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={Boolean(img.is_thumbnail)}
                        onChange={(e) =>
                          updateImages(
                            images.map((x) => ({
                              ...x,
                              is_thumbnail: x.id === img.id ? e.target.checked : false,
                            }))
                          )
                        }
                      />
                      대표사진
                    </label>
                    <label className="flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={img.anti_duplicate !== false}
                        onChange={(e) =>
                          updateImages(
                            images.map((x) =>
                              x.id === img.id
                                ? { ...x, anti_duplicate: e.target.checked }
                                : x
                            )
                          )
                        }
                      />
                      중복방지
                    </label>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 태그 */}
      <div>
        <div className="mb-1 flex justify-between text-xs text-slate-500">
          <span className="font-semibold">태그 (쉼표 구분, 5~10개 권장)</span>
          <span>{blog.tags.length}/10</span>
        </div>
        <input
          className={area}
          value={tagDraft ?? blog.tags.join(", ")}
          onBlur={() => setTagDraft(null)}
          onChange={(e) => {
            setTagDraft(e.target.value);
            onChange({
              ...blog,
              tags: e.target.value
                .split(",")
                .map((t) => t.trim().replace(/^#/, ""))
                .filter(Boolean)
                .slice(0, 10),
            });
          }}
          placeholder="예: 성수동카페, 원두보관법, 핸드드립"
        />
      </div>

      {/* 네이버 발행 옵션 */}
      <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 space-y-2.5 text-xs">
        <div className="font-bold text-slate-700">⚙️ 네이버 발행 옵션</div>
        <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
          {MODE_OPTIONS.map((m) => (
            <button
              key={m.id}
              type="button"
              onClick={() => updateOptions({ mode: m.id })}
              title={m.hint}
              className={`rounded-lg border px-2 py-1.5 text-center font-semibold transition ${
                options.mode === m.id
                  ? "border-brand bg-brand text-white"
                  : "border-slate-200 bg-white text-slate-700 hover:border-brand"
              }`}
            >
              {m.label}
            </button>
          ))}
        </div>

        {options.mode === "scheduled" && (
          <label className="block">
            <span className="font-semibold text-slate-600">예약 날짜 · 시간</span>
            <input
              type="datetime-local"
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
              value={options.scheduled_at ?? ""}
              onChange={(e) =>
                updateOptions({ scheduled_at: e.target.value || null })
              }
            />
          </label>
        )}

        <div className="grid gap-2 sm:grid-cols-2">
          <label className="block">
            <span className="font-semibold text-slate-600">카테고리 (선택)</span>
            {naverStatus?.categories && naverStatus.categories.length > 0 ? (
              <select
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                value={options.category_name}
                onChange={(e) => updateOptions({ category_name: e.target.value })}
              >
                <option value="">기본 카테고리</option>
                {naverStatus.categories.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            ) : (
              <input
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                value={options.category_name}
                onChange={(e) => updateOptions({ category_name: e.target.value })}
                placeholder="카테고리명 (비우면 기본)"
              />
            )}
          </label>
          <div className="flex flex-col justify-end gap-1 pt-2">
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={options.append_store_signature}
                onChange={(e) =>
                  updateOptions({ append_store_signature: e.target.checked })
                }
              />
              매장 하단 서명·플레이스 링크 자동 첨부
            </label>
            <div className="flex gap-3">
              <label className="flex items-center gap-1">
                <input
                  type="checkbox"
                  checked={options.allow_comment}
                  onChange={(e) => updateOptions({ allow_comment: e.target.checked })}
                />
                댓글 허용
              </label>
              <label className="flex items-center gap-1">
                <input
                  type="checkbox"
                  checked={options.allow_search}
                  onChange={(e) => updateOptions({ allow_search: e.target.checked })}
                />
                검색 허용
              </label>
            </div>
          </div>
        </div>
      </div>

      {/* 실시간 SEO & 금지어 진단 + 서식 포함 복사 폴백 */}
      {lint && (
        <div className="rounded-xl border border-slate-200 p-3 text-xs space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-bold text-slate-700">🔍 SEO · 법규 점검</span>
            <div className="flex gap-1.5">
              <button
                type="button"
                onClick={handleCopyRichHtml}
                className="rounded border border-slate-300 px-2 py-1 font-semibold text-slate-700 hover:border-brand"
              >
                서식 포함 복사
              </button>
              <a
                href={writeUrl}
                target="_blank"
                rel="noreferrer"
                className="rounded border border-slate-300 px-2 py-1 font-semibold text-slate-700 hover:border-brand"
              >
                네이버 글쓰기 열기
              </a>
            </div>
          </div>

          {copiedNotice && (
            <div className="rounded bg-emerald-50 px-2.5 py-1.5 text-emerald-800">
              {copiedNotice}
            </div>
          )}

          <div className="grid gap-1 sm:grid-cols-2">
            {lint.seo_checks.map((chk) => (
              <div
                key={chk.id}
                className="flex items-start gap-1.5 rounded bg-slate-50 px-2 py-1"
              >
                <span>
                  {chk.status === "pass" ? "🟢" : chk.status === "warn" ? "🟡" : "🔴"}
                </span>
                <div>
                  <span className="font-semibold">{chk.label}:</span>{" "}
                  <span className="text-slate-600">{chk.detail}</span>
                </div>
              </div>
            ))}
          </div>

          {lint.violations.length > 0 && (
            <div className="rounded-lg border border-red-200 bg-red-50 p-2 text-red-800 space-y-1">
              <div className="font-bold">⚠️ 금지·주의 표현 발견 (수정 권장)</div>
              {lint.violations.map((v, idx) => (
                <div key={`${v.line}-${idx}`}>
                  {v.line}줄 [{v.category}] &apos;{v.matched}&apos; → {v.hint}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
