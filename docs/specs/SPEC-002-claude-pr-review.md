# SPEC-002 claude-review: 자동 PR 리뷰

- 상태: 구현됨 (2026-12-16 PR #13 병합으로 확정, 2단계 확인 끝)
- 날짜: 2026-12-16
- 승인: 2026-12-16 사용자가 "spec 추가"를 골랐어요. 내용은 PR #13 병합으로 승인해요.
- 관련: [ADR 0008](../adr/0008-review-reads-whole-diff.md), [ADR 0001](../adr/0001-subscription-token-for-actions.md), [ADR 0002](../adr/0002-owner-only-claude-workflows.md), `.github/workflows/claude-review.yml`, PR #12(시험), PR #13

## 목표
PR이 열리거나 커밋이 push될 때 Claude가 바뀐 코드를 실제로 다 읽고, 확실한 문제만 줄 단위로 짚어요. 리뷰가 무엇을 읽었는지 PR에서 바로 확인할 수 있게 해요.

## 범위
- **포함:** `claude-review.yml`의 `review` job(실행 조건, 리뷰 범위 계산, 프롬프트, 허용 도구, 댓글 형식).
- **제외:** `@claude` 응답 job(그대로 둬요), plugin eval, 주간 보고서, 리뷰 결과로 merge를 막는 필수 체크.

## 인터페이스
- **실행 조건:** ADR 0002 그대로. 이 저장소 안 브랜치, 소유자가 연 PR, 실행한 사람도 소유자, draft가 아닐 때. secret `CLAUDE_CODE_OAUTH_TOKEN`이 없으면 건너뛰어요.
- **리뷰 범위:**
  - PR 열기, ready로 바꾸기: `base.sha...head.sha`(PR 전체).
  - push(`synchronize`): `before..head`(새 커밋만). `before`가 없거나 head의 조상이 아니면(force-push) PR 전체.
- **읽는 법:** checkout된 저장소에서 `git diff --stat`, `git diff`, 파일별 `git diff -- <path>`. head·tail로 자르지 않아요. CLAUDE.md와 주변 코드는 Read·Grep으로 봐요.
- **찾는 것:** 실행·파싱 실패, 확실히 틀린 결과, 새 코드의 보안 문제, CLAUDE.md 규칙 위반(규칙 인용). 스타일, 이름, 테스트 부족, linter가 잡는 것은 빼요.
- **출력(한국어):**
  - 문제마다 줄 단위 댓글 하나: 무엇이 왜 틀렸고 어떻게 고치는지. 그대로 커밋해 완전히 고쳐질 때만 suggestion 블록.
  - 실행마다 요약 댓글 하나(`## 자동 리뷰`): 범위와 종류, 읽은 파일 수·줄 수, 찾은 문제 수와 파일(없으면 "문제 없음"), 확인하지 못한 것, 마지막 줄 생성 표시.
- **도구:** Read, Grep, Glob, `git diff/log/show`, `gh pr view`, `gh pr comment`, 줄 단위 댓글 도구. 파일 쓰기와 push는 없어요. `--max-turns 60`.

## 단계와 완료 기준
| 단계 | 내용 | 완료 기준 |
|---|---|---|
| 1 | 위 인터페이스로 `review` job 교체(PR #13) | PR #13에서 요약 댓글이 범위와 읽은 파일 3개를 모두 적음(2026-12-16 확인) |
| 2 | 병합 후 실제 PR에서 확인 | 다음 PR 두 개에서 열 때 전체 리뷰, push 때 새 커밋만 리뷰하고 요약 댓글이 매번 남음. PR #17과 #21에서 확인(2026-12-18, 12-19). #15~#42 가운데 #26만 실행은 성공했는데 요약 댓글이 없음 |

## 평가
- **Claude 없이:** 요약 댓글의 파일·줄 수가 Actions 로그의 `git diff --stat` 줄과 같은지 봐요.
- **Claude로:** 일부러 버그를 넣은 시험 PR로 잡는지 봐요(PR #12: 버그 2개 모두 줄 단위 댓글). 구독 사용량을 아끼려고 필요할 때만 한 번 돌려요.

## 결정 필요
- 큰 PR에서 리뷰 사용량이 부담되면 줄 수 상한이나 Sonnet 고정을 검토해요.
- 오탐이 많아지면 공식 code-review plugin처럼 지적마다 검증하는 단계를 다시 넣을지 정해요.
