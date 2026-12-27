# 0021 tdd-pipeline의 설계 agent와 설계 리뷰 agent는 opus로 돌린다

- 상태: 채택
- 날짜: 2026-12-27
- 결정한 사람: 사용자 결정("설계나 설계 리뷰는 opus가 나을거 같은데?"), 이 PR 병합으로 채택
- 관련: [SPEC-004](../specs/SPEC-004-tdd-pipeline.md)의 정한 것 3, [ADR 0012](0012-tdd-pipeline-measurement-results.md), [SPEC-007](../specs/SPEC-007-design-talk.md), `plugins/tdd-pipeline` 0.4.1

## 배경
SPEC-004의 처음 제안은 `designer`는 opus, `design-reviewer`는 sonnet이었어요. 구성을 비교하려고 agent를 모두 sonnet으로 맞춰 쟀고(3번 구성의 `test-checker`만 haiku), `designer`만 opus로 바꾼 실행은 케이스가 쉬워서 하지 않았어요. 그래서 배포한 agent 파일도 측정 때 값인 sonnet으로 남아 있었어요.

## 결정
- **`designer`와 `design-reviewer`를 `model: opus`로 바꿔요.** 설계가 틀리면 테스트와 구현이 다 틀리기 때문이에요. 나머지 agent는 그대로예요.
- **기본 모드는 `single` 그대로예요.** ADR 0012의 결정은 바뀌지 않아요.

| 모드 | 설계하는 쪽 | 이 결정의 영향 |
|---|---|---|
| `single`(기본), `reviewed` | 세션이 직접 | 없음. 세션의 모델을 써요. 어려운 설계는 `/model opus`로 시작해요 |
| `locked`, `subagent` | `designer`와 `design-reviewer` | 둘 다 opus |
| `lean` | `designer` | opus |

## 고려한 대안
- **재고 나서 바꾸기:** 지금 있는 케이스로 차이가 보일지 알 수 없고 사용량이 들어요. 되돌리기는 두 줄이라 먼저 바꿔요.
- **`designer`만 opus로:** 처음 제안이에요. 설계의 잘못을 테스트 전에 거르는 마지막 단계가 설계 리뷰라, 사용자가 둘 다 고르기로 했어요.
- **모든 agent를 opus로:** 테스트와 구현은 설계 문서를 따라가고 스크립트가 확인해서, 비용을 더 들일 이유를 찾지 못했어요.

## 결과
- **나아지는지는 재지 않았어요.** SPEC-007에서 코드 오류 네 번이 모두 설계에서 시작됐지만, 그 설계는 `designer`가 아니라 agent 하나가 처음부터 끝까지 맡은 실행에서 나왔어요. opus라면 막았을지는 몰라요.
- **비용:** opus는 토큰당 sonnet의 2배예요(2026-12 Anthropic API 가격). 다섯 agent 중 둘만 바뀌니, 토큰 수가 같다면 `locked` 한 번은 지난 평균(버그 케이스 0.41달러어치)의 2배보다는 적게 들어요. 실제 값은 아직 몰라요.
- **지난 측정과 견줄 수 없어요.** `locked`, `lean`, `subagent`의 새 실행은 SPEC-004의 표와 조건이 달라요. 같은 조건이 필요하면 agent 파일의 `model:`을 그때 쓴 `claude-sonnet-5-5`로 바꾼 브랜치에서 돌려요(별칭 `sonnet`은 새 버전으로 옮겨 가요). `tdd-pipeline-run.yml`의 `RUN_MODEL`은 메인 세션에만 적용돼요.
- 다시 볼 조건: 여러 파일에 걸치거나 증상이 모호한 케이스로 설계를 sonnet과 opus로 나눠 쟀을 때, 또는 비용이 부담될 때예요.
