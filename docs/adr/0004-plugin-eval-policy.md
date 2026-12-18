# 0004 plugin eval 정책

- 상태: 채택
- 날짜: 2026-12-14
- 결정한 사람: Claude 제안, PR #4 병합으로 채택 (eval 추가는 사용자 요청)
- 관련: PR #4, `.github/workflows/evals.yml`, `plugins/*/evals/`

## 배경
skill을 고칠 때마다 품질이 떨어지지 않는지 보고 싶었어요. `claude plugin eval`은 실행마다 실제 Claude를 불러서 구독 사용량을 써요([0001](0001-subscription-token-for-actions.md)).

## 결정
- 케이스는 `evals/<case>/prompt.md` + `graders/*.md`. 픽스처는 프롬프트 안에 직접 쓴 일반 예제만 써요(비공개 코드 없음).
- 채점은 정규식이나 `tool_used` 같은 무료 grader를 먼저 쓰고, LLM grader는 꼭 필요할 때만.
- 트리거되면 안 되는 질문(`no-trigger-*`) 케이스를 plugin마다 하나씩 둬요.
- CI: 소유자 PR에서 바뀐 plugin만, plugin을 켠 쪽만(`--ablation none`), 케이스당 2회, 모델 `claude-sonnet-5-5`, 점수 0.75 미만이면 실패, 실행당 비용 상한 3달러.
- plugin이 없을 때와 비교(`with-without`)는 Actions에서 수동으로만 돌려요.

## 결과
- PR 하나당 eval 비용이 대략 0.4~1.3달러였어요.
- MCP 서버처럼 Claude 없이 측정할 수 있는 품질(검색 정확도 등)은 무료 스크립트 평가로 먼저 보고, `claude plugin eval`은 "도구를 제대로 부르나"만 봐요(SPEC-001).
