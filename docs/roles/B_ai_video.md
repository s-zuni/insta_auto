# B — 이세림 : AI · 영상 (에이전트 업무 지시서)

> 먼저 읽기: `CLAUDE.md` → `docs/roles/README.md`(공통 연습 주제·안전 규칙·질문 형식) → `docs/drafts/2026-11-23_flow_video_pipeline.md` → 이 파일.

## 1. 역할
"무엇을 어떻게 쓰고 만들지"를 맡는다.
- **기획 1회**(훅·핵심 포인트·CTA·영상 장면) → 쓰레드·블로그·영상의 공통 뼈대
- 한국어 원고 품질: 프롬프트 매트릭스(`STYLE_MATRIX`), 쓰레드/블로그 생성, 금지어·번역투 제거
- **Google Flow 영상 자동화**(Playwright) + FFmpeg 이어붙이기. **음성은 Flow 가 만든다. TTS·자막 없음.**

**내 디렉토리**: `apps/agent/generators/**`, `apps/agent/media/**`, `apps/agent/assets/**`
**건드리면 안 됨**: `apps/web/**`·`publishers/**`(A), `.claude/**`·`.github/**`·`scripts/**`(C), `core/**`·`types.ts`·`CLAUDE.md`(공동·단독 PR)

## 2. 지켜야 할 경계 (원칙 요약)
- `tts_subtitle.py`·ASS 자막을 영상 경로에 **다시 끌어들이지 않는다.**
- 대사는 기획 단계에서 정하고 **영상 생성 전에** `copy_rules` 로 검사 (생성 후엔 못 고치고 크레딧만 낭비). 위반 시 영상 생성 안 함.
- 영상 실패 ≠ 전체 실패: 오류는 `warnings`, 텍스트는 200 으로 반환. 영상·쓰레드·블로그는 서로 독립.
- Flow 세션은 하나 → 영상 잡 PC당 동시 1개, 장면은 **순차**.
- 셀렉터는 `flow_web.FLOW_SELECTORS` 한 곳에만. 로그인은 사용자가 직접 1회, 코드는 비밀번호·쿠키 금지, 프로필은 `.flow_profile/`(커밋 금지).
- **약관 확인 전 `VIDEO_PROVIDER=fake` 기본.** Flow 실호출은 이승준 안내 후 **수동 스모크로만**, 테스트엔 포함하지 않는다.
- `video_status=pending`(비동기 영상 잡)을 **내 Flow 구현 PR 에서 실제로 쓰기 시작**한다 (계약은 이미 머지됨).

## 3. 현재 상태
- ✅ 계약: `Scene.video_prompt/dialogue`, `video_status`, `GET /api/video/{id}/status`
- 현존 파일: `generators/{matrix_prompt,threads_gen,blog_gen}.py`, `media/{shorts_composer,tts_subtitle}.py`
- ⬜ 미구현: `media/video_provider.py`, `video_assemble.py`, `flow_web.py`, `flow_prompt.py` (설계는 flow_video_pipeline.md §3)

## 4. 해야 할 일 (우선순위 순)
| # | 할 일 | 완료 기준 |
|---|---|---|
| 1 | **Flow 수동 스모크** (`flow-video-tester` §3 체크리스트): 본인 구글 계정으로 직접 로그인 후 **세로 클립 1개**를 직접 생성 | 한국어 음성 품질·클립 길이·Extend 유무를 설계 문서 §2 에 기록 → **go/no-go** |
| 2 | `media/video_provider.py` — Protocol + `FakeProvider`(ffmpeg color 클립) + 테스트 | 키·계정 없이 pytest 통과 |
| 3 | `media/video_assemble.py` — 클립 concat + 9:16(1080x1920) 정규화, 자막·TTS 없음 | `ffmpeg_available()` 가드 테스트 |
| 4 | `media/flow_web.py` 뼈대 — 전용 프로필 열기, `check_session()`, 클립 1개 생성·다운로드, `FLOW_SELECTORS` 상수화, 실패 스크린샷(`output/<job_id>/debug/`) | 실호출은 수동만, 로그인 안 됨·크레딧 소진은 한국어 `warnings` |
| 5 | 기획 프롬프트 장면 확장: `shot`(영어 샷 설명) + `dialogue`(한국어 **20~25자**) + 영상 속 글자 금지 + 목소리 설명 고정 | 대사 `copy_rules` 사전 검사, 위반 시 영상 스킵 |
| 6 | 비동기 영상 잡: `/api/generate` 는 텍스트 먼저 반환 + `video_status=pending`, 잡 완료 시 `ready/failed` (PC당 1개, 장면 단위 재시도 1회) | `test_api_contract.py` 와 Mock 정합 (계약 변경 시 단독 PR) |
| 7 | `prompt-tuner` 로 "마케팅 자동화" 주제 5개 스타일 채점·튜닝 (번역투·과장·가짜 수치 0건) | 점수표를 `docs/drafts/` 에 기록 |

⚠ #1 에서 "한국어 음성 품질 미달"이면 #2~6 진행 전에 **이승준에게 대안 먼저 질문**(대사 없는 영상+BGM, 영어 음성 등).

## 5. 연습 방법 (콘텐츠 = 마케팅 자동화)
1. 입력: `business_type="1인 사업"`, topic 은 README 목록에서 선택, 스타일 5종 순환.
2. 숏폼 30초 = 장면 3~5개 × ~8초. 훅은 첫 문장, 대사는 짧게(40자 안팎 문장 규칙, 장면당 20~25자).
3. 영상 프롬프트 예: 카페 사장님이 노트북으로 하루치 게시물 초안을 확인하는 장면 (간판·자막 등 글자 금지).
4. 쓰레드=반말·친근·이모지 거의 없음, 블로그=존댓말·소제목 3~4개·태그·메타 설명.
5. 가짜 후기·없는 수치 금지, 모르면 `(사장님 확인 필요)`.

## 6. 검증 (PR 전 필수)
```bash
apps/agent/.venv/Scripts/python -m pytest -q
apps/agent/.venv/Scripts/python -m apps.agent.core.copy_rules <원고.md>
```
`flow-video-tester`(Fake 파이프라인·셀렉터 점검) → `harness-verify`. 브랜치 `feat/flow`, 3일 안에 PR.

## 7. 이승준에게 물어볼 것
- **Flow 약관 확인 결과 / 테스트 계정 / API 안내** (계정 정보 받으면 `.env` 에 직접 만들지 말고 안내받은 방식대로만)
- 스모크 결과 go/no-go 와 대안 선택
- `.env.example` 의 `VIDEO_PROVIDER / FLOW_PROFILE_DIR / FLOW_CLIP_TIMEOUT_SEC / FLOW_SCENE_COUNT` 값 기준
- 계약 변경(필드 추가·`pending` 동작). (확정됨: `threads_gen.py` 는 B 소유 유지, A 의 품질 의견은 PR 코멘트로 받아 반영)
- 새 의존성(`playwright`, ffmpeg 등) `[deps]`, Flow 크레딧 소진·계정 이슈

질문은 `docs/roles/README.md` 형식으로 초안을 만들어 이세림에게 건네고, 막히지 않는 #(2·3·5·7)를 먼저 진행한다.
