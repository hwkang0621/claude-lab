# 0017 여러 모델 협업의 첫 실험은 claude-lab에서 한다 (ADR 0005 예외)

- 상태: 제안
- 날짜: 2026-12-25
- 결정한 사람: Claude 제안. 이 PR을 병합하면 채택이에요.
- 관련: [SPEC-006](../specs/SPEC-006-review-talk.md), [ADR 0005](0005-repo-placement-rag-orchestration.md), [ADR 0013](0013-tdd-pipeline-final-review.md)

## 배경
[ADR 0005](0005-repo-placement-rag-orchestration.md)는 opencode를 함께 쓰는 비교 실험과 A2A 시제품을 새 비공개 저장소 `agent-orchestration-lab`에서 하기로 했어요. 이유는 한 번에 수십 달러가 드는 CI, 무거운 의존성, 공개하기 어려운 실행 기록이었어요.

SPEC-006은 opencode를 쓰는 비교라 그 결정대로면 새 저장소로 가야 해요. 그런데 세 이유가 모두 이번에는 맞지 않아요.
- 전체 상한이 8달러어치이고, 손으로 시작할 때만 돌아요.
- 더하는 것은 표준 라이브러리 스크립트 하나와 러너에 설치하는 opencode CLI뿐이에요.
- 재료는 공개 프로젝트의 코드뿐이에요.

케이스, 숨은 테스트, 채점 스크립트, Claude 토큰은 이미 claude-lab에 있어요.

## 결정
SPEC-006의 실험은 claude-lab에서 해요. ADR 0005의 나머지 결정은 그대로예요.

다음 중 하나가 되면 그때 `agent-orchestration-lab`을 만들어 옮겨요.
- agent가 서로 다른 컴퓨터에 있거나, 다른 사람이 운영하는 agent에게 물어야 해서 A2A 서버가 필요할 때
- Orca나 Agent teams처럼 여러 인스턴스를 오래 띄워 비교할 때
- 실행 기록에 공개할 수 없는 내용이 들어갈 때

## 고려한 대안
- **ADR 0005대로 새 저장소:** 경계는 깔끔하지만, 저장소와 토큰을 새로 준비하고 케이스와 채점 스크립트를 가져와야 해요. 대화가 도움이 되는지 모르는 때에 하기에는 커요.
- **`tdd-pipeline`에 바로 새 모드로 넣기:** 효과가 없을 수도 있는 기능이 설치하는 plugin에 들어가요. 측정이 먼저예요.

## 결과
- 측정 스크립트와 workflow가 하나씩 늘어요. 실험이 끝나고 쓰지 않으면 지워요.
- 실행 기록이 공개 저장소의 artifact로 남아요.
