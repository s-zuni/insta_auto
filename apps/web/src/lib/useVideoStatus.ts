"use client";

import { useEffect, useRef, useState } from "react";
import { getVideoStatus } from "./agentClient";
import type { GenerateResponse, VideoStatus } from "./types";

export interface VideoState {
  status: VideoStatus;
  message: string;
  videoUrl: string | null;
}

const POLL_MS = 3000;
const MAX_ERRORS = 100; // 상태 조회가 연속 5분쯤 실패하면 포기

/**
 * 영상이 늦게 오는 흐름: 텍스트는 먼저 보여주고, `pending` 이면 `/status` 를 폴링해 ready|failed 로 바꾼다.
 * - 새 생성 결과(gen.job_id 가 바뀜)나 언마운트 때 폴링을 멈춘다.
 * - 쓰레드·블로그는 이 상태와 무관하다.
 */
export function useVideoStatus(gen: GenerateResponse | null): VideoState {
  const initial: VideoState = {
    status: gen?.video_status ?? "none",
    message: "",
    videoUrl: gen?.video_url ?? null,
  };
  const [state, setState] = useState<VideoState>(initial);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const jobId = gen?.job_id;

  useEffect(() => {
    if (!gen) {
      setState({ status: "none", message: "", videoUrl: null });
      return;
    }
    const first: VideoState = { status: gen.video_status ?? "none", message: "", videoUrl: gen.video_url };
    setState(first);
    if (first.status !== "pending") return;

    let cancelled = false;
    let errors = 0;
    const tick = async () => {
      try {
        const r = await getVideoStatus(gen.job_id);
        if (cancelled) return;
        errors = 0; // 서버가 pending 이라고 하는 동안은 계속 기다린다
        setState({ status: r.status, message: r.message, videoUrl: r.video_url });
        if (r.status !== "pending") return;
      } catch (e) {
        if (cancelled) return;
        if ((e as { status?: number }).status === 404) {
          setState({ status: "failed", message: "영상 작업이 사라졌어요. 에이전트가 다시 켜졌다면 새로 만들어 주세요.", videoUrl: null });
          return;
        }
        errors += 1;
        if (errors >= MAX_ERRORS) {
          setState({ status: "failed", message: "영상 상태를 확인하지 못했어요. 에이전트가 켜져 있는지 확인해 주세요.", videoUrl: null });
          return;
        }
        if (errors >= 5) {
          setState({ status: "pending", message: "상태를 확인하지 못하고 있어요. 에이전트가 켜져 있는지 확인해 주세요.", videoUrl: null });
        }
      }
      timer.current = setTimeout(tick, POLL_MS);
    };
    timer.current = setTimeout(tick, POLL_MS);
    return () => {
      cancelled = true;
      if (timer.current) clearTimeout(timer.current);
    };
    // gen 전체가 아니라 job 이 바뀔 때만 폴링을 새로 시작 (에디터 수정으로 gen 이 바뀌어도 유지)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId]);

  return state;
}
