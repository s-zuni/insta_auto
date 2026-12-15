import presetData from "@/data/presets.json";
import type { Channel, StyleId } from "./types";

export interface StylePreset { id: StyleId; label: string; desc: string; emoji: string }
export interface IndustryPreset { id: string; label: string; topics: string[] }

/**
 * 주제×스타일 프리셋 데이터는 `src/data/presets.json` 에서 관리한다 (코드 수정 없이 문구만 편집 가능).
 * ⚠️ 스타일 id 는 apps/agent/generators/matrix_prompt.py STYLE_MATRIX 와 동일해야 함.
 */
export const STYLES: StylePreset[] = presetData.styles as StylePreset[];
export const INDUSTRIES: IndustryPreset[] = presetData.industries;

export const CHANNELS: { id: Channel; label: string; needs: string }[] = [
  { id: "instagram", label: "인스타그램 릴스", needs: "영상" },
  { id: "youtube", label: "유튜브 쇼츠", needs: "영상" },
  { id: "threads", label: "쓰레드", needs: "텍스트" },
  { id: "naver_blog", label: "네이버 블로그", needs: "원고" },
];
