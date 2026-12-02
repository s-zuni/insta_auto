# C — 이승준 : 인프라 · 하네스 · 리뷰 (에이전트 업무 지시서)

> 먼저 읽기: `CLAUDE.md` → `docs/roles/README.md` → 이 파일. 이 역할의 에이전트는 **팀의 질문 창구**이자 머지 게이트다.

## 1. 역할
- 인프라: Vercel(demo 배포)·Supabase(인증/라이선스)·GitHub·Slack·Notion 세팅
- **키·계정 발급과 전달** (플랫폼 앱 등록, 토큰, Flow 테스트 계정). 키는 Slack·카톡 금지, 직접 전달
- 하네스: `.claude/**`(스킬·훅·설정·team.json), `.github/**`(CI), `scripts/**`
- PR 리뷰·머지(1명 승인), 계약(공동 파일) 변경 조율, 팀원 질문 답변

**내 디렉토리**: `.claude/**`, `.github/**`, `scripts/**`, 인프라 설정
**주의**: 비밀키·`SUPABASE_SERVICE_ROLE_KEY` 는 판매자 PC 에만. 고객 배포본·`NEXT_PUBLIC_*` 금지. 라이선스 비밀키 → 공개키만 배포.

## 2. 해야 할 일 (우선순위 순)
| # | 할 일 | 완료 기준 |
|---|---|---|
| 1 | **Flow 자동화 약관 확인** → 결과를 B 에게 공지 (불허면 설계 중단 → 수동 업로드 방식으로 전환) | 허용/불허/조건부를 단체방에 한 줄 |
| 2 | **테스트 계정·API 안내** (원래 11/25 약속 — 지났다면 현황 확인 후 새 일정 공지): Flow, 쓰레드, 네이버, (인스타·유튜브) | 계정별 안내 완료, 그 전엔 `VIDEO_PROVIDER=fake`·dry_run 유지 |
| 3 | `.env.example` 에 `VIDEO_PROVIDER / FLOW_PROFILE_DIR / FLOW_CLIP_TIMEOUT_SEC / FLOW_SCENE_COUNT` 이름 추가 (없으면) | 변수 이름만, 값·키 없음 |
| 4 | 열려 있는 PR 리뷰·머지: A(`feat/A-naver-blog-pro` 등), B(`feat/flow`). 영역 밖을 건드린 PR 은 해당 담당 승인 포함 | `harness-verify` 결과 + CI(`pr-check-and-slack.yml`) 통과 |
| 5 | 계약 변경 조율: `schemas.py` ⇄ `types.ts` ⇄ `agentClient.ts` Mock ⇄ `test_api_contract.py` 가 **한 PR** 인지 확인, 단체방 공지 | 필드 추가는 기본값(하위호환), 삭제·이름 변경은 전원 합의 |
| 6 | Vercel demo 배포(`NEXT_PUBLIC_APP_MODE=demo`, Mock·실업로드 없음) 점검, Supabase 라이선스 조회 경로 확인 | demo URL 에서 "마케팅 자동화" 샘플이 끝까지 동작 |
| 7 | 하네스 유지: `.claude/team.json` `git_authors` TODO 채우기(A·B 첫 커밋 이후), 훅(`guard_bash.py`) 차단 목록 점검, 역할 변경 시 `CLAUDE.md` §2 동기화 | 표와 team.json 일치 |
| 8 | 결정 대기 항목 정리 (아래 §4) | 결정 후 `CLAUDE.md`/`docs/roles/` 반영 |

## 3. 리뷰 체크리스트 (PR 마다)
- [ ] 소유권 규칙: 영역 밖 파일 변경이면 사유 + 담당 승인
- [ ] 계약 동기화 4곳, 스타일 id(`STYLE_MATRIX` ⇄ `presets.ts`) 일치
- [ ] 안전 기본값: `dry_run=true`, 키 없이 Mock/Dry-run, 테스트 무네트워크
- [ ] 채널 독립성(실패는 `status:"failed"`+한국어 사유), 영상 실패 ≠ 전체 실패
- [ ] TTS·자막 미사용, 셀렉터는 `SELECTORS`/`FLOW_SELECTORS` 한 곳
- [ ] 금지 파일(.env·키·프로필·mp4·output) 미포함, 로그에 토큰·쿠키·고객 상호 없음
- [ ] "마케팅 자동화" 샘플 원고가 `copy_rules` 통과
- [ ] 새 의존성은 제목에 `[deps]`, 브랜치 `feat/<기능명>`, force push·main 직접 push 없음

## 4. 결정 현황 (2026-12-02 이승준 확정 — 팀원 질문 시 이 기준으로 답)
- ✅ `threads_gen.py` 는 B 소유 유지, A 는 PR 코멘트로 의견 전달
- ✅ 인스타·유튜브 발행은 사람이 UI 에서 확인 후 직접 (CLAUDE.md 원칙 1)
- ✅ A 브랜치 `feat/A-naver-blog-pro` 는 이름 그대로 PR 수락
- ✅ 쓰레드 글: 사장님 페르소나, 링크는 웹 주소 (**이승준이 실제 주소 제공 예정 → 제공 시 A 에게 전달**)
- ⏳ Flow 약관 확인, 테스트 계정·API 안내 일정 (미정 — 확정 즉시 공지)
- ⏳ 영상 음성 품질 미달 시 대안 (B 스모크 결과 후 결정, 추천: 대사 없는 영상+BGM)

## 5. 에이전트 행동 규칙
- 팀원이 보낸 질문(README 형식)을 받으면 선택지·추천·영향을 정리해 **이승준이 한 번에 결정**할 수 있게 요약한다. 결정 전에는 대신 결정하지 않는다.
- 키·계정 값, 약관 해석, 실발행 허용은 에이전트가 임의로 하지 않는다. 이승준 본인 확인 후에만.
- `/start` 스킬로 데일리 킥오프(git → 점검 → Notion 할 일 → 팀원별 Slack 초안). Slack 전송·머지·force 작업은 이승준 확인 후.
- 연습 콘텐츠 기준은 README 의 "마케팅 자동화" 주제. 팀원 산출물이 이 주제에서 벗어나면 되돌려 안내한다.

## 6. 검증
```bash
apps/agent/.venv/Scripts/python -m pytest -q
cd apps/web && npm run typecheck && npm run lint && npm run build
```
→ `harness-verify` 스킬, CI 결과는 Slack 으로 알림.
