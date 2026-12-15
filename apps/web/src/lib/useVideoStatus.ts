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
const MAX_POLLS = 400; // 약 20분. 넘으면 포기하고 failed 로 안내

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
    let count = 0;
    const tick = async () => {
      count += 1;
      try {
        const r = await getVideoStatus(gen.job_id);
        if (cancelled) return;
        setState({ status: r.status, message: r.message, videoUrl: r.video_url });
        if (r.status !== "pending") return;
      } catch (e) {
        if (cancelled) return;
        // 일시적 네트워크 오류는 몇 번 더 시도, 계속되면 실패 안내
        if (count >= 5 && count % 5 === 0) {
          setState({ status: "pending", message: "상태를 확인하지 못하고 있어요. 에이전트가 켜져 있는지 확인해 주세요.", videoUrl: null });
        }
      }
      if (count >= MAX_POLLS) {
        setState({ status: "failed", message: "영상이 너무 오래 걸려 확인을 멈췄어요. 다시 만들어 주세요.", videoUrl: null });
        return;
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
