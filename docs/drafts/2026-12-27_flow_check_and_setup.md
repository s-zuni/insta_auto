# Flow 약관 확인 · 테스트 계정 준비 (2026-12-27)

## 1. 약관 확인 — 결론: **아직 판정 못 함** (`VIDEO_PROVIDER=fake` 유지)

| 확인한 것 | 결과 |
|---|---|
| [Google 서비스 약관](https://policies.google.com/terms?hl=en) (2026-07-30 시행) | 기계가 읽는 지시(robots.txt 등)를 어기는 자동 접근을 금지 |
| [labs.google/robots.txt](https://labs.google/robots.txt) | Flow 경로를 막지 않음 (`/404` 만 차단) |
| Flow(Google Labs) 추가 약관 · 생성형 AI 금지 정책 | **확인 못 함** |

- 위 두 가지만으로 "허용"이라고 볼 수 없다. Flow 추가 약관을 사람이 직접 읽고, 애매하면 Google 에 서면 문의한다.
- 판단 담당: 이승준. 불허면 `flow_web.py` 는 쓰지 않고 "Flow 에서 직접 만들어 올리기" 방식으로 바꾼다.

## 2. 약관 확인 후 — 수동 스모크 (크레딧 소모, 사람이 직접)
```bash
apps/agent/.venv/Scripts/python -m apps.agent.media.flow_web login    # 창에서 직접 로그인
apps/agent/.venv/Scripts/python -m apps.agent.media.flow_web check    # 셀렉터 점검
apps/agent/.venv/Scripts/python -m apps.agent.media.flow_web smoke "Vertical 9:16 video. A shop owner at a counter. Voice says in Korean: \"오늘도 문 열었어요\""
```
- `flow_web.FLOW_SELECTORS` 는 **추정값**이라 처음엔 `MISSING` 이 나올 수 있다. 그 한 곳만 고친다.
- 기록할 것: 한국어 음성 품질(go/no-go), 클립 길이·해상도, 크레딧 소모, Extend 기능, 다운로드 단계.

## 3. `.env.example` 에 추가할 변수 이름 (직접 추가 필요)
`VIDEO_PROVIDER`(기본 fake), `FLOW_PROFILE_DIR`, `FLOW_CLIP_TIMEOUT_SEC`(300), `FLOW_SCENE_COUNT`(4, 3~5)

## 4. 테스트 계정·API 준비 (이승준 — 값은 직접 전달, 메신저 금지)
- [ ] Flow: 각자 본인 Google 계정, 위 `login` 으로 직접 로그인
- [ ] 쓰레드: `THREADS_USER_ID`, `THREADS_ACCESS_TOKEN`
- [ ] 인스타: `IG_USER_ID`, `IG_ACCESS_TOKEN`
- [ ] 유튜브: `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` (`YT_PRIVACY=private` 유지)
- [ ] 네이버: 웹의 [네이버 로그인 연결]로 직접 로그인
- [ ] 글 생성: `ANTHROPIC_API_KEY`
