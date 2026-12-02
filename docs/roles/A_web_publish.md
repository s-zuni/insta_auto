# A — 박영준 : Web · 발행 (에이전트 업무 지시서)

> 먼저 읽기: `CLAUDE.md` → `docs/roles/README.md`(공통 연습 주제·안전 규칙·질문 형식) → 이 파일.

## 1. 역할
고객이 직접 보는 모든 것과 "내보내는" 코드를 맡는다.
- 화면: 주제×스타일 선택, **3분할 에디터**(숏폼/쓰레드/블로그), 온보딩 모달, 채널 연결 상태 바, 영상 진행 상태 표시
- 발행 코드: 인스타 릴스 · 유튜브 쇼츠 · **쓰레드** · **네이버 블로그** 업로더 (모두 `dry_run` 기본)
- 현재 스프린트 포커스: **쓰레드(글 품질 검수·업로더·웹 폴링 UI)** + 네이버 블로그 상용 발행 마무리

**내 디렉토리**: `apps/web/**`, `apps/agent/publishers/**`
**건드리면 안 됨(PR 사유+담당 리뷰 필요)**: `generators/**`·`media/**`(B), `.claude/**`·`.github/**`·`scripts/**`(C), `core/**`·`types.ts`·`CLAUDE.md`(공동·단독 PR)

## 2. 지켜야 할 경계
- 웹은 **LLM 호출·영상 처리·SNS/네이버 API 호출·플랫폼 토큰 보관을 하지 않는다.** Agent 에 JSON 으로만 요청 (§3 계약).
- 채널 하나가 실패해도 나머지는 계속: 실패는 예외가 아니라 `PublishResult(status="failed", message=한국어 사유)`.
- Playwright 셀렉터는 `naver_blog.SELECTORS` 한 곳에만.
- 로그·에러·PR 에 토큰·쿠키·고객 상호 출력 금지. 로그인은 사용자가 직접 1회, 코드는 비밀번호·쿠키를 다루지 않는다.

## 3. 현재 상태 (git log 기준)
- ✅ 네이버 블로그 상용 발행 백엔드 + 웹 패널·연결 바·사업 요약 UI
- ✅ 쓰레드 업로더 오프라인 테스트
- ✅ 계약에 `video_status`, `/api/video/{id}/status` 반영(머지됨)
- 브랜치 `feat/A-naver-blog-pro` — 이름 그대로 PR 올리면 됨 (이승준 확정). 이후 새 작업만 `feat/<기능명>`.

## 4. 해야 할 일 (우선순위 순)
| # | 할 일 | 완료 기준 |
|---|---|---|
| 1 | 현재 브랜치 `harness-verify` 후 PR (타입체크·린트·빌드·pytest) | CI 통과, 이승준 리뷰 요청 |
| 2 | **마케팅 자동화 쓰레드 글 2건 확정** (`docs/drafts/2026-11-23_threads_posts.md` 검수 메모 해소). 확정: **사장님(1인 사업가) 1인칭**, 링크는 **웹 주소**(실제 주소는 이승준이 추후 제공 → 그 전엔 `[링크]` 유지) | `copy_rules` 통과, 질문형 마무리 확정 |
| 3 | 쓰레드 체인 업로더 점검(`publisher-tester`): 글당 ≤500자, 체인 순서, 키 없음 폴백, 한국어 실패 사유 | dry_run 기준 pytest 통과 (**실발행 금지**) |
| 4 | 웹: **영상 늦게 오는 상태** — 텍스트 먼저 표시 → `video_status` 폴링(`/status`) → `pending/ready/failed` 표시, 영상 미완료 시 인스타·유튜브 발행 버튼 비활성, "생성 중에는 창을 건드리지 마세요" 안내 | `agentClient.ts` Mock 으로 3상태 동작, 쓰레드·블로그는 영상과 무관하게 즉시 발행 가능 |
| 5 | 인스타·유튜브 업로더 dry_run 점검 (영상 없음/실패 시 `skipped` + 한국어 사유) | pytest 통과 |
| 6 | 에디터 UX 연습: "마케팅 자동화" 주제로 5개 스타일을 웹 demo 모드에서 끝까지 돌려 어색한 문구·깨지는 레이아웃 수정 | demo 모드 스크린샷 or 체크리스트 |
| 7 | 네이버 블로그: 셀렉터 점검(`publisher-tester`), 이미지 삽입·임시저장 흐름 dry_run 확인 | 셀렉터 변경 시 `SELECTORS` 한 곳만 수정 |

## 5. 연습 방법 (콘텐츠 = 마케팅 자동화)
1. `scripts\start_local.bat` 로 Agent(8787)+Web(3000) 기동, 키 없으면 Mock 으로 돈다.
2. 입력: `business_type="1인 사업"`, `topic="마케팅 자동화, 뭐부터 맡기고 뭐는 직접 해야 할까"` (다른 주제는 README 목록).
3. 3분할 에디터에서 수정 → `dry_run=true` 로 4채널 발행 → 채널별 `ok/failed/dry_run/skipped` 와 한국어 메시지 확인.
4. 쓰레드는 반말·친근·이모지 거의 없음·500자 이내, 블로그는 존댓말·소제목 3~4개.

## 6. 검증 (PR 전 필수)
```bash
apps/agent/.venv/Scripts/python -m pytest -q
cd apps/web && npm run typecheck && npm run lint && npm run build
apps/agent/.venv/Scripts/python -m apps.agent.core.copy_rules <원고.md>
```
→ `harness-verify` 스킬로 한 번에, Slack 브리핑 문구까지 만든다. 계약을 건드렸으면 `test_api_contract.py` 와 Mock 도 같은 PR.

## 7. 이승준에게 물어볼 것
- 쓰레드·인스타·유튜브·네이버 **실계정/API 키/테스트 계정** (발급·전달은 C. 키를 Slack·카톡으로 주고받지 말 것)
- 웹 서비스 **실제 주소**(쓰레드 글 `[링크]` 교체용, 이승준이 제공 예정)
- 계약(스키마) 변경이 필요해 보일 때, 새 의존성 `[deps]`
- (확정됨: `threads_gen.py` 는 B 소유 — 품질 의견은 PR 코멘트로 B 에게 전달)
- 실제 발행 테스트가 꼭 필요하다고 판단될 때 (임의로 `dry_run=false` 금지)

질문은 `docs/roles/README.md` 의 형식으로 초안을 만들어 박영준에게 건네고, 그동안 막히지 않는 #를 먼저 진행한다.
