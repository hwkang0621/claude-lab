# 0011 tdd-pipeline은 agent, hook, 스크립트를 한 plugin에 둔다 (ADR 0003 예외)

- 상태: 채택
- 날짜: 2026-12-21
- 결정한 사람: 사용자 결정(2026-12-21 SPEC-004 남은 결정을 "추천대로" 정함, 정한 것 6), 2단계 구현 PR에서 기록
- 관련: [SPEC-004](../specs/SPEC-004-tdd-pipeline.md), [ADR 0003](0003-read-only-review-vs-script-plugins.md), `plugins/tdd-pipeline`

## 배경
[ADR 0003](0003-read-only-review-vs-script-plugins.md)은 읽기만 하는 리뷰 skill·agent와 셸을 실행하는 hook·스크립트를 plugin으로 나누라고 정했어요. 리뷰만 쓰고 싶을 때 실행 권한이 따라오지 않게 하려는 것이에요.

SPEC-004의 `tdd-pipeline`은 설계, 설계 리뷰, 테스트 작성, 구현, 코드 리뷰 agent와, 테스트를 잠그는 PreToolUse hook, 구현이 멈출 때 테스트를 돌리는 SubagentStop hook, 상태·테스트 실행 스크립트가 한 순서로 맞물려요. 리뷰 agent만 떼어 내면 쓸 데가 없고, hook만 따로 설치하면 무엇을 잠글지 알 수 없어요.

## 결정
- agent 여섯, 진행 skill, hook 둘, 스크립트를 `tdd-pipeline` 한 plugin에 둬요.
- 리뷰 agent(`design-reviewer`, `code-reviewer`)는 그대로 `Read Grep Glob`만 써요. 리뷰 문서는 agent가 쓰지 않고, SubagentStop hook이 agent의 마지막 메시지를 `02-design-review.md`, `06-code-review.md`로 저장해요.
- hook은 작업 폴더에 진행 중인 실행(`.tdd/current`, phase가 done이나 blocked가 아님)이 있을 때만 움직여요. plugin을 설치해도 평소 작업에는 아무 일도 하지 않아요.
- 이 예외는 `tdd-pipeline`에만 적용해요. 다른 plugin은 ADR 0003을 따라요.

## 고려한 대안
- **리뷰 agent는 별도 plugin, 나머지는 `tdd-pipeline`:** 진행 skill이 다른 plugin의 agent 이름에 기대게 되고, 둘 중 하나만 설치하면 workflow가 깨져서 제외.
- **hook과 스크립트를 `c-tooling`에 더하기:** `c-tooling`을 설치한 모든 작업에 테스트 잠금 hook이 붙고, workflow와 버전을 같이 올릴 수 없어서 제외.

## 결과
- 설치 하나로 workflow 전체가 들어오고, 리뷰 agent는 여전히 읽기 전용이에요.
- plugin 하나가 셸을 쓰는 hook을 가지므로, 설치할 때 hook 두 개(PreToolUse, SubagentStop)가 붙는다는 것을 README에 적었어요.
- SPEC-004 측정이 끝나 쓸 모드만 남길 때, agent 수가 줄면 이 결정을 다시 봐요.
