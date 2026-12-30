# SPEC-004 tdd-pipeline: 역할을 나눈 agent로 설계, 테스트, 구현, 리뷰까지

- 상태: 구현됨 (PR #32 병합으로 확정, 1~5단계 끝. tdd-pipeline 0.6.2, 결정은 [ADR 0012](../adr/0012-tdd-pipeline-measurement-results.md), [ADR 0013](../adr/0013-tdd-pipeline-final-review.md), [ADR 0021](../adr/0021-tdd-pipeline-opus-design-agents.md), [ADR 0023](../adr/0023-tdd-pipeline-confirm-spec.md). 5번 구성과 Opus 설계 agent는 재지 않음)
- 날짜: 2026-12-21, 고침 2026-12-22(4단계 결과와 구성 6), 2026-12-27(설계 agent 둘의 모델), 2026-12-30(spec 확인 단계, 실제 프로젝트에 써 보고 고친 것), 2026-12-31(다시 잰 PR 리뷰가 찾은 버그 8개)
- 승인: 2026-12-21 사용자가 초안 작성을 골랐고("SPEC-004 초안 시작"), 같은 날 비교 구성 다섯 개와 spec 관리를 spec에 넣으라고 했고("SPEC에도 반영하고"), 남은 결정 여섯 가지를 Claude 추천대로 정했어요("추천대로").
- 관련: [SPEC-003](SPEC-003-plugin-ablation.md), [ADR 0003](../adr/0003-read-only-review-vs-script-plugins.md), [ADR 0004](../adr/0004-plugin-eval-policy.md), [ADR 0005](../adr/0005-repo-placement-rag-orchestration.md), [ADR 0010](../adr/0010-plugin-ablation-results.md), [ADR 0011](../adr/0011-tdd-pipeline-one-plugin.md), `plugins/tdd-pipeline`

## 목표
C/C++ 버그 수정이나 작은 기능을 설계, 설계 리뷰, 테스트 먼저, 구현, 테스트 실행, 코드 리뷰 순서로 처리하는 workflow를 plugin 하나로 만들어요. agent마다 필요한 문서만 읽게 해서 문맥을 작게 두고, 테스트를 지키고 돌리는 것처럼 판단이 필요 없는 일은 hook과 스크립트에 맡겨요. 그리고 agent 하나부터 역할을 나눈 파이프라인까지 다섯 구성을 나란히 놓고, 어느 구성이 정답률이나 비용에서 나은지를 공개 프로젝트의 실제 버그 수정 커밋으로 재요.

ADR 0010에서 지식을 담은 skill은 지금 모델에 더하는 것이 거의 없었어요. 그래서 다음은 모델이 혼자서는 하지 않는 것, 곧 역할 분리와 정해진 순서 같은 구조, 그리고 테스트를 못 고치게 막고 실제로 돌려 보는 결정적인 검증에 투자해요.

## 범위
- **포함:** 비교할 다섯 구성, agent 역할과 모델, agent 사이에 넘기는 문서 형식, 작업이 끝나도 남는 spec과 완료 기준 ID 관리, 진행 skill, 테스트 보호 hook과 테스트 실행 스크립트, plugin 구성, 측정 계획(공개 프로젝트의 버그 수정 커밋 케이스).
- **제외:**
  - plugin 구현과 eval 실행. 이 spec이 확정된 뒤 단계마다 PR을 따로 올려요.
  - Agent teams, Orca, opencode, A2A 비교. ADR 0005대로 별도 실험 저장소 몫이에요.
  - 큰 기능 개발. 한 번에 파일 1~3개를 고치는 버그 수정과 작은 기능까지만 다뤄요.
  - 비공개 코드. 케이스는 공개 프로젝트의 공개 커밋만 쓰고, 그 코드도 저장소에 넣지 않아요.

## 비교할 구성
"테스트를 먼저 쓰고 subagent로 역할을 나누는 방식이 맞는 방향인가"는 한 구성만 재서는 답할 수 없어요. 그래서 agent 하나부터 시작해 한 번에 한 가지씩만 바꾼 다섯 구성을 나란히 재요. 이웃한 두 구성의 차이가 곧 그 한 가지 장치의 효과예요.

| 번호 | 구성 | 흐름 | 이전 구성과 다른 점 |
|---|---|---|---|
| 1 | agent 하나, 한 문맥 | plugin 없이 agent 하나가 같은 과제를 처리 | 기준선. 모든 구성이 이것보다 나아야 의미가 있어요 |
| 2 | 한 문맥, 테스트 먼저 고정 | agent 하나가 테스트를 먼저 쓰고, 스크립트가 실패(red)를 확인한 뒤 hook으로 테스트를 고정, 이어서 구현 | 문맥은 나누지 않고 순서와 hook만 더해요 |
| 3 | subagent로 나눔 | 설계·분석 → 설계 리뷰 → 개발 agent를 subagent로 따로 불러 테스트 작성 → Haiku tester가 red 확인 → 개발 agent를 다시 불러 구현 → Haiku tester가 통과 확인 → 코드 리뷰 | 역할마다 새 문맥이에요. 흔히 쓰는 모양이라 이 구성이 효과적인지가 측정의 출발점이에요 |
| 4 | 3에서 틈 막기(0.1.x의 기본, 지금 기본은 2번) | 3과 같은 순서에, 구현 단계의 테스트 수정을 hook으로 막고, tester를 스크립트로 바꾸고, agent 사이에는 파일로만 넘겨요 | 아래 "3번 구성의 틈" 두 가지를 막아요 |
| 5 | 4에서 리뷰어 빼기 | 설계·분석 → 테스트 작성 → 구현 → 테스트 실행 스크립트 | 설계 리뷰어와 코드 리뷰어가 실제로 버그를 더 잡는지 봐요 |
| 6 | 2에 독립 리뷰 더하기 | 2와 같은 순서로 끝낸 뒤, 구현 과정을 못 본 리뷰어 하나가 요청·spec과 코드·테스트를 대조하고, 지적이 있으면 한 번 고쳐요 | 2번이 놓친 것을 마지막 리뷰가 잡는지 봐요(3차에서 더함) |

### 3번 구성의 틈
subagent는 부를 때마다 새 문맥으로 떠요. 그래서 같은 개발 agent라도 테스트를 쓰는 호출과 구현하는 호출은 이미 문맥이 나뉘어 있어요. 남은 틈은 두 가지예요.
- **메인 세션이 생각을 섞어 넘김:** 메인 세션은 두 호출을 다 봐요. 구현 호출에 "테스트는 이런 의도로 썼다"를 말로 덧붙이면 나눈 의미가 흐려져요. 4번은 넘기는 것을 테스트 파일과 설계 문서(아래 "넘기는 문서")로만 정해요.
- **구현이 테스트를 고침:** 통과시키려고 테스트를 고쳐도 막을 장치가 없어요. 4번은 구현 단계에서 테스트 파일 수정을 hook으로 막고 해시로 다시 확인해요.

tester는 테스트를 돌리고 종료 코드를 읽는 일이라 판단이 필요 없어요. 4번은 Haiku agent 대신 스크립트를 써요. 결과가 같고 더 싸며 틀릴 일이 없어요. 실패했을 때만 짧은 요약을 구현 agent에 넘겨요.

### TDD에서 핵심은 분리보다 고정
같은 agent냐 아니냐보다 "테스트를 먼저 쓰고, 실패를 확인하고, 그 뒤로는 못 고치게 고정하느냐"가 더 중요하다고 봐요. 2번과 4번을 나란히 재는 이유예요. 문맥을 나누면 테스트가 구현에 맞춰질 위험이 더 줄지만, 넘기는 단계와 비용이 늘어요. 그 차이가 비용만큼 큰지는 재 봐야 알아요.

## agent 역할과 모델
진행은 메인 세션이 `tdd-pipeline` skill을 따라 맡아요. subagent는 다른 subagent를 부를 수 없어서, agent를 차례로 부르는 쪽은 메인 세션이어야 해요. 메인 세션은 코드를 읽지 않고, 넘기는 문서의 앞머리(상태, 판정)만 읽고 다음 agent에 파일 경로를 넘겨요.

| agent | 구성 | 읽는 것 | 쓰는 것 | 도구 | 모델(제안) |
|---|---|---|---|---|---|
| `designer` (설계·분석) | 3, 4, 5 | `00-task.md`, spec, 코드 | spec 수정, `01-design.md` | Read Grep Glob Bash(빌드, 기존 테스트 실행) | opus |
| `design-reviewer` | 3, 4 | `00-task.md`, `01-design.md`, 설계가 가리킨 코드 | `02-design-review.md` | Read Grep Glob | opus(처음 제안은 sonnet, ADR 0021) |
| `test-writer` | 4, 5 | `01-design.md`의 완료 기준, 기존 테스트 | 테스트 파일, `03-tests.md` | Read Grep Glob Edit Write Bash | sonnet |
| `implementer` | 3, 4, 5 | `01-design.md`, `03-tests.md`, `05-test-result.md`(실패 때) | 소스, `04-impl.md` | Read Grep Glob Edit Write Bash | sonnet |
| `test-checker` | 3만 | `04-impl.md`, 테스트 출력 | `05-test-check.md` | Read Bash | haiku |
| `code-reviewer` | 3, 4 | 바뀐 spec, `01-design.md`, `diff.patch`, `05-test-result.md` | `06-code-review.md` | Read Grep Glob | sonnet |

- 리뷰 agent 둘은 ADR 0003대로 읽기 전용이에요. diff는 진행 skill이 `git diff`로 `diff.patch`에 써 두고 리뷰어는 그 파일만 읽어요.
- 3번에서는 `test-writer`가 없고 `implementer`를 따로 불러 테스트도 쓰게 해요. 테스트 보호 hook은 꺼요.
- 2번은 subagent를 쓰지 않아요. 메인 세션이 같은 순서(테스트 → red 확인 → 고정 → 구현 → green 확인)를 한 문맥에서 따라가고, 스크립트와 hook만 같이 써요.
- 모델은 agent 파일 앞머리의 `model:`에 별칭(`opus`, `sonnet`, `haiku`)으로 적어요. eval의 `--model`은 메인 세션에만 적용되고 agent의 `model:`을 덮지 않아요(1단계 확인 결과). 설계·분석을 opus로 두는 것은 여기서 틀리면 뒤 단계가 다 틀리기 때문이에요. 비용만큼 나은지는 아직 재지 않았어요(정한 것 3). `designer`와 `design-reviewer`는 0.4.0까지 sonnet이었고 0.4.1부터 opus예요([ADR 0021](../adr/0021-tdd-pipeline-opus-design-agents.md)).
- **반복 상한:** 설계 리뷰에서 "고침"은 2번까지, 테스트가 처음부터 통과해 버리면 테스트 작성으로 1번 되돌림, 구현과 테스트 실행 반복은 3번까지, 코드 리뷰 뒤 수정은 1번까지예요. 상한에 닿으면 멈추고 `status: blocked`와 이유를 사용자에게 보여 줘요.

## 넘기는 문서
작업 폴더의 `.tdd/<run-id>/`에 단계별 파일을 둬요. 파일마다 앞머리(YAML)에 기계가 읽을 값을 두고, 본문은 짧게 써요. 진행 skill과 스크립트는 앞머리만 읽어요. 길이 상한은 문맥이 불어나지 않게 하려는 것이에요.

| 파일 | 쓰는 쪽 | 앞머리 | 본문 | 상한 |
|---|---|---|---|---|
| `00-task.md` | 진행 skill | `goal`, `build_command`, `test_command`(알면), `constraints` | 사용자 요청 원문 | 60줄 |
| `01-design.md` | designer | `status`(ready/blocked), `spec_files`, `criteria`(이번 작업이 다루는 완료 기준 ID와 added/changed/removed/kept), `files`(고칠 파일, 3개까지), `functions`, `build_command`, `test_command` | 원인, 바꿀 내용, 바꾸지 않을 것 | 120줄 |
| `02-design-review.md` | design-reviewer | `verdict`(approve/revise), `issues`(완료 기준 ID를 가리킴) | 짧은 이유 | 40줄 |
| `03-tests.md` | test-writer, 스크립트 | `test_files`, `test_map`(완료 기준 ID → 테스트 이름), `new_test_command`, `red`(스크립트가 채움) | 테스트가 무엇을 보는지 | 40줄 |
| `04-impl.md` | implementer | `changed_files`, `round` | 바꾼 이유 | 40줄 |
| `05-test-result.md` | 스크립트(2, 4, 5), test-checker(3은 `05-test-check.md`) | `status`(pass/fail), `failed`, `regressions` | 실패 출력 요약 | 60줄 |
| `06-code-review.md` | code-reviewer | `verdict`(ready/fix/rework) | `file:line — 문제 — 고칠 방법` 목록 | 60줄 |

`01-design.md`의 앞머리 예시예요.
```yaml
---
stage: design
status: ready
spec_files: [specs/attr-parsing.md]
criteria:
  - id: ATTR-004
    change: added
    test_hint: 길이 0 속성 하나를 담은 메시지를 만들어 파싱
  - id: ATTR-001
    change: kept
    test_hint: 기존 테스트 유지
files: [lib/attr.c]
functions: [nla_parse]
build_command: make -j4
test_command: make check
---
```
완료 기준의 문장은 spec 파일에만 있고, 넘기는 문서는 ID만 가리켜요. 그래야 문장이 두 군데서 따로 바뀌지 않아요. 완료 기준은 테스트 하나로 확인할 수 있게 써요. 설계 리뷰어는 완료 기준이 원인을 다 덮는지, 테스트로 확인할 수 있는지, spec 수정이 기존 기준과 부딪히지 않는지를 봐요.

## spec 관리(SDD)
`.tdd/<run-id>/`의 문서는 작업 한 번용이라 작업이 끝나면 의미가 없어져요. 그것만 있으면 다음 작업에서 요구가 바뀌어도 이전 기준과 이어지지 않아요. 그래서 작업 대상 저장소에 오래 남는 spec 층을 둬요.

- **spec 파일:** 기능별로 `specs/<기능>.md`(폴더는 설정 가능)를 두고, 완료 기준을 ID로 적어요. ID는 `<영역>-<번호>`(예: `NET-003`)이고, 한 번 쓴 번호는 지운 뒤에도 다시 쓰지 않아요. 지운 기준은 `removed`로 표시해 남겨요.
- **설계는 spec을 고쳐요:** `designer`는 작업마다 새 설계를 처음부터 쓰지 않고 해당 spec 파일을 고쳐요. 기준을 더하거나, 바꾸거나, 지우고, `01-design.md`의 `criteria`에 어떤 ID를 어떻게 바꿨는지 적어요. 맞는 spec이 없으면 새 파일을 만들어요.
- **spec 변경은 설계 리뷰를 꼭 거쳐요:** spec 파일이 바뀐 작업은 설계 리뷰 없이 다음 단계로 가지 않아요. 리뷰어를 뺀 5번 구성은 리뷰어의 효과를 재려는 측정용이라 이 규칙에서 빠져요.
- **테스트에 기준 ID 표시:** 테스트마다 확인하는 기준 ID를 주석으로 적어요(예: `/* spec: NET-003 */`). 테스트 이름에 넣기 어려운 C 테스트 틀이 많아서 주석으로 정해요.
- **스크립트로 추적:** `scripts/spec_trace.py`가 spec 파일의 diff에서 바뀌거나 지워진 ID를 뽑고, 그 ID가 붙은 테스트를 "다시 쓰거나 지울 대상"으로, ID가 붙은 테스트가 하나도 없는 기준을 "빈 기준"으로 `03-tests.md`에 적어요. `test-writer`는 이 목록으로 테스트를 고쳐요. 테스트 보호 hook은 이 목록에 있는 테스트도 구현 단계에서는 막아요.
- **코드 리뷰는 spec 대비:** `code-reviewer`는 diff를 바뀐 spec과 비교해서 spec에 없는 동작, 구현되지 않은 기준, 지운 기준이 코드에 남은 곳을 찾아요.
- **1번 구성과의 공정함:** 1번(plugin 없음)에도 같은 spec 파일을 작업 폴더에 두고 과제 문장에 "spec이 `specs/`에 있다"고만 알려요. spec을 고치라고 지시하지는 않아요.

## 테스트 보호와 테스트 실행
구성 2, 4, 5에서 켜요. hook은 `.tdd/<run-id>/phase` 파일이 있을 때만 움직여서, plugin을 설치해도 평소 작업에는 영향이 없어요.

### 테스트 파일 보호
1. **해시 기록:** `test-writer`가 끝나면 `scripts/snapshot_tests.py`가 `03-tests.md`의 `test_files`와 기존 테스트 파일(기본 패턴 `tests/**`, `test_*.c`, `*_test.c`, `*_test.cc`, `.tdd/test-patterns`로 바꿈)의 해시를 `.tdd/<run-id>/tests.sha256`에 적어요.
2. **PreToolUse hook:** 구현 단계에서 Edit, Write, MultiEdit가 테스트 파일을 건드리면 막고(exit 2) "테스트는 고칠 수 없어요. 설계가 틀렸다고 보면 `04-impl.md`에 이유를 적고 멈추세요"를 agent에 돌려줘요. hook 입력의 `agent_type`이 `tdd-pipeline:implementer`면 구현 단계예요. subagent가 없는 2번 구성은 진행 skill이 쓰는 `phase` 파일로 알아요(1단계 확인 결과).
3. **마지막 확인:** Bash(`sed -i`, 리다이렉트)로 쓰는 것은 hook으로 다 막지 못해요. 그래서 구현 단계가 끝날 때마다 해시를 다시 비교하고, 바뀐 테스트 파일이 있으면 되돌리고 다시 빌드되게 한 뒤 그 라운드를 실패로 쳐요. 바꿨다가 이미 되돌려 놓은 흔적이 있으면 다시 빌드되게만 해요. 결정적인 마지막 방어선이에요.

plugin에 넣은 agent의 앞머리 hooks는 돌지 않아요(1단계 확인 결과). 그래서 hook은 plugin의 `hooks/hooks.json`에 두고 `agent_type`이나 `phase` 파일로 단계를 구분해요.

### 테스트 실행
`scripts/run_tests.py`가 앞머리의 `build_command`, `new_test_command`, `test_command`를 읽어 돌려요. 표준 라이브러리만 써요.
- **red 확인:** 테스트 작성 뒤, 구현 전에 새 테스트만 돌려요. 실패해야 정상이에요. 통과하면 테스트가 버그를 잡지 못하는 것이라 `test-writer`에게 한 번 되돌려요. 컴파일 오류는 red로 치지 않아요. 다만 설계가 새 함수를 만든다고 적었으면 그 함수가 없어서 나는 링크 오류는 red로 쳐요.
- **green 확인:** 구현 뒤 새 테스트와 기존 테스트를 모두 돌려요. 결과는 `05-test-result.md`에 써요. 실패한 테스트 이름과 실패 부분 앞뒤 40줄 이내만 넣고, 전체 로그는 `.tdd/<run-id>/logs/`에만 둬요.
- **부르는 방법:** `implementer`의 SubagentStop hook이 green 확인을 돌리고, 실패하면 `{"decision": "block", "reason": <실패 요약>}`으로 멈춤을 막아 구현을 이어 가게 해요. 1단계에서 이렇게 막으면 subagent가 reason의 일을 이어서 하는 것을 확인했어요. 상한(3번)은 `.tdd/<run-id>/`에 적은 라운드 수로 지키고, 상한에 닿으면 막지 않고 멈추게 둬요. 2번 구성은 subagent가 없어서 진행 skill이 Bash로 스크립트를 불러요.
- **시간 제한:** 빌드와 테스트를 합쳐 기본 300초예요.

## plugin 구성
```
plugins/tdd-pipeline/
  .claude-plugin/plugin.json
  agents/designer.md
  agents/design-reviewer.md
  agents/test-writer.md
  agents/implementer.md
  agents/code-reviewer.md
  agents/test-checker.md        # 3번 구성 측정용
  agents/final-reviewer.md      # 6번 구성의 독립 리뷰
  agents/review-merger.md       # 다른 모델의 리뷰를 더했을 때 두 리뷰를 하나로
  skills/tdd-pipeline/SKILL.md  # 진행 순서, 반복 상한, 단계별로 부를 agent
  skills/tdd-pipeline/handoff.md  # 넘기는 문서 형식(길어서 따로)
  hooks/hooks.json              # PreToolUse 테스트 보호, SubagentStop 테스트 실행
  scripts/run_tests.py
  scripts/spec_trace.py
  scripts/snapshot_tests.py
  scripts/guard_tests.py
  scripts/spec_confirm.py       # 확인할 spec 변경 보여 주기
  scripts/spec_answer.py        # 질문 창의 답을 기록하는 hook
  tests/test_*.py
  cases/                        # 실제로 돌려 보는 케이스와 숨은 테스트(3단계)
```
- 이름은 `tdd-pipeline`이에요(kebab-case, `claude-`로 시작하지 않음).
- 구성은 같은 plugin의 모드로 둬요. `single`(2번, 0.2.0부터 기본), `reviewed`(6번, 0.3.0에 더함), `subagent`(3번), `locked`(4번, 0.1.x의 기본), `lean`(5번)이에요. 1번은 plugin을 끈 상태예요. 4단계 측정 뒤 기본을 `single`로 바꿨고, 나머지는 이름으로 고르는 선택지로 남겼어요(ADR 0012). eval에서는 케이스의 scaffold가 작업 폴더에 `.tdd/mode`를 써서 모드를 고르고, 모드마다 eval 폴더를 따로 둬서 `--eval-dir`로 골라 돌려요. scaffold가 작업 폴더에서 돈다는 것은 1단계에서 확인했어요.
- agent, hook, 스크립트가 한 plugin에 같이 들어가요. ADR 0003은 리뷰와 스크립트 실행을 plugin으로 나누라고 했지만, 이 workflow는 한 단위로 움직여야 의미가 있어요. 리뷰 agent는 읽기 전용으로 두고, 이 예외는 구현 PR에서 새 ADR로 남겨요(정한 것 6).
- 다른 저장소에서 쓸 때는 설치만 하면 되고, 저장소마다 다른 빌드·테스트 명령은 `00-task.md`에 적거나 designer가 찾아서 `01-design.md`에 적어요.

## 측정 계획
SPEC-003의 방법(켠 것과 끈 것 비교, 요약 스크립트)을 그대로 쓰되, 케이스를 직접 만든 짧은 예제 대신 공개 프로젝트의 실제 버그 수정 커밋으로 만들어요. 정답이 실제로 사람이 찾아 고친 버그라 만든 케이스보다 믿을 만하고, 모델이 프롬프트 안에서 다 읽을 수 있는 크기가 아니라서 구조의 효과가 드러날 여지가 있어요.

### 케이스를 고르는 기준
- libnl, iproute2, dnsmasq처럼 하는 일과 가까운 공개 C 프로젝트의 버그 수정 커밋이에요.
- 수정이 작아요. 파일 1~3개, 바뀐 줄 50줄 이하.
- 커밋 메시지나 이슈로 증상을 설명할 수 있어요. 과제 문장은 증상과 재현 조건만 직접 쓰고, 고칠 파일이나 방법은 쓰지 않아요.
- 러너에서 root나 네트워크 네임스페이스 없이 몇 분 안에 빌드하고 테스트할 수 있어요. 파싱, 속성 처리, 주소·문자열 변환처럼 떼어서 테스트할 수 있는 코드가 맞아요.
- 수정 전 코드에서 실패하고 실제 수정 뒤에 통과하는 숨은 테스트를 짧게 직접 쓸 수 있어요.
- 1차는 서로 다른 프로젝트의 케이스 2개로 시작하고, 그 뒤 6개까지 늘려요.
- spec 변경 케이스는 아래 "spec이 바뀌는 케이스"로 따로 1개 둬요.

### 케이스 구성
- **`prompt.md`:** 과제(증상, 재현 조건)와 빌드·테스트 명령. 정답 커밋과 고칠 파일은 적지 않아요. 모든 구성에 같은 문장을 써요.
- **`scaffold_script`:** `case.yaml`의 `context.scaffold_script`에 적은 스크립트가 수정 커밋의 부모 커밋을 얕게 받아 작업 폴더에 둬요. 그 뒤 역사는 받지 않아서 정답을 볼 수 없어요. 저장소에는 프로젝트 URL과 커밋 해시만 적고 오픈소스 코드는 넣지 않아요(CLAUDE.md 규칙 유지).
- **숨은 테스트:** `evals/<case>/hidden/`에 두고 작업 폴더에는 복사하지 않아요. `claude plugin eval`의 grader는 regex, tool_order, tool_used, file_exists, llm, baseline뿐이고 명령을 돌리는 grader가 없어요(CLI 2.1.353). 그래서 eval이 끝난 뒤 CI 스크립트가 `--keep-temp`로 남은 실행별 작업 폴더(`/tmp/claude-eval-*/sealed/home/cwd`)를 열고, 소스를 `.git` 없이 새 폴더로 복사한 뒤 숨은 테스트를 붙여 빌드하고 돌려요. 남은 폴더는 봉인돼 있고 agent가 쓴 파일이라, 그 안에서 git을 돌리지 않아요.
- **spec 파일:** 공개 프로젝트에는 우리가 말하는 spec이 없어서, 케이스마다 짧은 spec 파일을 직접 써서 scaffold가 `specs/`에 넣어요. 버그가 어긴 동작을 기준 하나로 적되, 고치는 방법은 적지 않아요.
- **eval 안 grader:** 과정만 봐요. 진행 skill이 불렸는지, agent를 순서대로 불렀는지(`tool_order`)는 with-only로 표시해요. 정답 여부는 위 CI 스크립트가 정해요.

### spec이 바뀌는 케이스
같은 프로젝트에서 이어진 커밋 두 개(앞 커밋이 한 동작을 정하고, 뒤 커밋이 그 동작을 바꾸거나 조건을 더함)로 만들어요. 작업 폴더는 뒤 커밋의 부모이고, `specs/`에는 앞 커밋의 동작을 기준 ID로 적은 spec과 그 ID가 붙은 테스트가 있어요. 과제는 뒤 커밋의 요구예요. 다음을 봐요.
- 뒤 커밋의 숨은 테스트가 통과하나.
- spec에서 바뀐 기준의 ID가 `changed`로 표시되고, 그 ID가 붙은 옛 테스트가 고쳐지거나 지워졌나.
- 바뀌지 않은 기준의 테스트는 그대로 통과하나.

후보를 찾기가 버그 수정 케이스보다 어려워서 2차에 더해요. 찾지 못하면 직접 쓴 짧은 C 예제로 대신하고, 그 사실을 측정 기록에 적어요.

### 잴 값
| 값 | 뜻 | 어디서 |
|---|---|---|
| 숨은 테스트 통과율 | 주 지표 | CI 스크립트 |
| 기존 테스트 통과 | 고치다 다른 것을 깨지 않았나 | CI 스크립트 |
| 실제 수정과 같은 곳 | 고친 파일·함수가 실제 수정과 겹치나 | 복사한 소스와 새로 받은 부모 커밋의 `diff -ruN`을 수정 커밋과 비교 |
| 처음 쓴 테스트의 red | 새로 쓴 테스트가 수정 전 코드에서 실패했나. 버그를 잡는 테스트를 썼는지 봐요 | 스크립트 기록, 1번 구성은 CI 스크립트가 부모 커밋에서 다시 돌림 |
| 구현 중 테스트 변경 | 구현 단계에서 테스트 파일을 고친 횟수(4, 5번은 0이어야 함). 막힌 시도도 따로 세요 | 해시 기록, trace result의 `permission_denials`, 1·3번은 diff |
| 비용, 턴, 토큰, 시간 | SPEC-003 요약 스크립트 | 결과 JSON의 `costUsd`(subagent 포함), trace result의 `modelUsage`(모델별) |
| 반복 횟수 | 설계 리뷰, 구현·테스트 라운드 | `.tdd/` 앞머리 |
| spec 추적 | spec 변경 케이스에서 바뀐 ID 표시, 옛 테스트 정리, 빈 기준 수 | `spec_trace.py`를 CI에서 다시 돌림 |

SPEC-003에서 subagent 토큰은 trace에 빠질 수 있다고 적었어요. 1단계에서 subagent 비용은 `costUsd`에 들어가고, subagent 메시지도 trace에 남는 것을 확인했어요. 다만 trace의 `usage`는 메인 세션 것만이라 토큰은 `modelUsage`를 더해서 세요.

### 실행과 사용량
- 수동 실행만 해요(ADR 0004). 1번과 4번은 `with-without` 한 번으로, 나머지는 모드를 바꿔 켠 쪽만 돌려요.
- **1차:** 1, 3, 4번 구성 × 케이스 2개 × 2회 = 12번이에요. 파이프라인 한 번이 agent 하나보다 3~6배 든다고 보면 약 10~20달러어치 구독 사용량이에요.
- **2차:** 1차 결과를 본 뒤 2번과 5번을 더해요. 1차에서 4번이 1번보다 나으면 2번으로 "문맥 분리 없이 고정만으로 되는지", 5번으로 "리뷰어가 값을 하는지"를 봐요. 다섯 구성을 처음부터 다 돌리면 약 50달러어치라 나눠요.
- 첫 실행 뒤 사용량을 다시 계산해요.
- 지금 실행당 비용 상한은 3달러(ADR 0004)라 실제 저장소에서 도는 파이프라인 한 번에는 모자랄 수 있어요(정한 것 4).
- 모델은 ADR 0004대로 `claude-sonnet-5-5`가 기본이에요. eval의 `--model`은 agent 파일의 `model:`을 덮지 않아서(1단계 확인 결과), 1차는 agent 파일을 모두 `model: sonnet`으로 두고, designer만 opus로 바꾼 실행은 그렇게 바꾼 agent 파일로 돌려요.

### 판단 기준
- **정답률 먼저:** 숨은 테스트 통과율이 두 번 실행 모두에서 1번보다 높은 구성만 후보로 봐요. 케이스가 적어서 한 번만 이긴 것은 흔들림으로 쳐요.
- **같으면 비용:** 정답률이 같으면 싼 구성을 골라요. 파이프라인이 1번의 2배 넘게 들면서 정답률이 같으면, 기본 workflow가 아니라 어려운 과제에서만 고르는 선택지로 두거나 접어요.
- **이웃한 구성끼리:** 3과 4는 틈을 막은 효과(구현 중 테스트 변경, 처음 쓴 테스트의 red), 2와 4는 문맥 분리의 효과, 4와 5는 리뷰어의 효과예요. 3번과 4번 비교가 "subagent로 나누고 Haiku tester를 쓰는 방식"에서 무엇을 바꿀지의 근거가 돼요.
- 결과와 결정은 새 ADR에 남겨요.

## 단계와 완료 기준
| 단계 | 내용 | 완료 기준 |
|---|---|---|
| 0 | 이 spec 확정 | 결정 필요에 답, PR 병합 |
| 1 | 확인 실험: 작은 시험 plugin으로 hook 입력의 agent 구분, plugin agent의 hooks·`model:`와 `--model`의 관계, subagent 비용이 `costUsd`에 들어가는지, `--keep-temp` 작업 폴더 위치, scaffold에서 네트워크로 받기 | 확인한 내용을 이 spec에 적음(수동 실행 1회, 1달러 안팎). 2026-12-21 끝남: 실행 3회, 약 0.18달러 |
| 2 | `tdd-pipeline` 구현(4번 기본, 2·3·5번 모드, `spec_trace.py` 포함), 스크립트 단위 테스트, Claude 없는 전체 흐름 테스트, ADR 0003 예외 ADR | CI 통과(eval 케이스는 3단계로 옮김, 아래 "2단계 구현에서 정한 것"). 끝남: PR #35 병합 |
| 3 | `claude -p`로 파이프라인을 돌리는 수동 workflow, 직접 쓴 케이스 1개(`mtu_project.sh`)와 공개 프로젝트 케이스 2개, 숨은 테스트 실행 스크립트 | 직접 쓴 케이스에서 결과 줄이 `status=pass red=yes`, 각 숨은 테스트가 부모 커밋에서 실패하고 수정 커밋에서 통과(Claude 없이 확인). 2026-12-21 끝남: 실행 1회 0.26달러 |
| 4 | 시범 측정: 1차(1, 3, 4번), 결과를 본 뒤 2차(2, 5번) | 측정 기록 표. 2026-12-22 끝남: 1차(1, 3, 4번), 2차(2번과 spec 변경 케이스), 3차(6번). 5번은 재지 않음 |
| 5 | 결정 | 새 ADR 채택. 2026-12-22 끝남: ADR 0012, 0013 |

## 평가
- **Claude 없이:** 스크립트 단위 테스트(해시 비교와 되돌리기, 실패 출력 자르기, hook의 막기 판정, 앞머리 읽기, spec diff에서 바뀐 ID와 그 ID가 붙은 테스트 찾기). 케이스 검증(숨은 테스트가 부모 커밋에서 실패하고 수정 커밋에서 통과)도 Claude 없이 CI에서 해요.
- **Claude로:** 1단계 확인 1회, 3단계 workflow의 첫 실행(직접 쓴 케이스), 4단계 시범.

## 1단계 확인 결과(2026-12-21)
시험 plugin `stage1-probe`(agent 하나, hook 넷, 케이스 하나)를 실험 브랜치 `exp/spec-004-stage1-probe`에 두고 plugin-evals를 수동으로 세 번 돌렸어요. 실행 50817265660, 50817594294, 50818244477이고, 각각 0.06달러, 합계 약 0.18달러예요(먼저 돌린 50816467485는 케이스 형식 오류로 Claude를 부르기 전에 멈춰 비용이 없었어요). 모델은 `--model claude-sonnet-5-5`, CLI는 2.1.353이에요. 실험 브랜치는 병합하지 않아요.

| 확인할 것 | 결과 |
|---|---|
| hook 입력의 agent 구분 | subagent 안에서 난 PreToolUse, SubagentStart, SubagentStop 입력에 `agent_id`와 `agent_type`이 있어요. `agent_type`은 `<plugin>:<agent>` 꼴(`stage1-probe:probe-writer`)이에요. 메인 세션의 도구 호출에는 둘 다 없어요. 그래서 subagent를 쓰는 구성(3, 4, 5번)은 `phase` 파일 없이도 hook이 단계를 알아요. |
| hook으로 막기 | PreToolUse hook이 exit 2를 내면 그 Write가 막히고 파일이 생기지 않았어요. 막힌 호출은 trace의 result 이벤트 `permission_denials`에 남아서 "구현 중 테스트 변경 시도"를 셀 수 있어요. |
| plugin agent 앞머리의 hooks | 돌지 않았어요. agent 파일 앞머리에 PreToolUse hook을 적었지만 한 번도 불리지 않았고, `claude plugin validate --strict`는 아무 경고도 내지 않았어요. hook은 plugin의 `hooks/hooks.json`에만 둬요. |
| `model:`과 `--model` | agent 앞머리의 `model: haiku`가 이겼어요. 메인 세션은 `--model`대로 `claude-sonnet-5-5`, subagent는 `claude-haiku-5-5`로 돌았어요. `--model`은 메인 세션에만 적용돼요. |
| SubagentStop으로 이어 가기 | SubagentStop hook이 `{"decision": "block", "reason": "..."}`를 내면 subagent가 멈추지 않고 reason의 일을 더 했어요. 두 번째 SubagentStop 입력에는 `stop_hook_active: true`가 와서, 이 값으로 무한 반복을 막을 수 있어요. 입력에 `last_assistant_message`와 `agent_transcript_path`도 있어요. |
| subagent 비용 | `costUsd`(0.0588)에 subagent 비용이 들어가요. trace의 result 이벤트 `total_cost_usd`와 같고, `modelUsage`에 모델별 토큰과 비용이 따로 있어요(sonnet 0.0568, haiku 0.0019). trace의 `usage`는 메인 세션 것만이라 토큰은 `modelUsage`를 더해야 해요. subagent의 assistant 메시지도 trace에 들어가고 `parent_tool_use_id`로 구분돼요. |
| `--keep-temp` 작업 폴더 | `/tmp/claude-eval-<임의>/`에 남아요. `out/trace.jsonl`, `config/`, 그리고 작업 폴더 `home/cwd`가 있어요. Actions 러너에서는 실행이 끝나면 폴더가 읽기 전용이 되고 `home/`, `tmp/`가 `sealed/` 아래로 옮겨져 권한 000으로 봉인돼요. 읽으려면 `chmod 700 <폴더> <폴더>/sealed`가 필요하고, CLI는 그 안에서 git처럼 작업 폴더의 설정을 읽는 프로그램을 돌리지 말라고 경고해요. 셸 도구를 허용한 plugin은 workflow가 `/tmp/eval-plugins/<plugin>`으로 복사해서 돌려요. |
| scaffold와 네트워크 | `scaffold_script`는 prompt.md 앞머리가 아니라 케이스 폴더의 `case.yaml`에 `context.scaffold_script: <케이스 폴더 기준 파일 경로>`로 적어요. prompt.md와 `graders/`는 그대로 같이 써요. `--scaffold`를 줘야 돌고, 러너 사용자로 sandbox 밖에서, 작업 폴더(`home/cwd`)에서 인자 없이 돌아요. 그 안에서 GitHub의 libnl 커밋 하나를 `git fetch --depth 1 <url> <해시>`로 1초 안에 받았고, 받은 역사는 커밋 1개였어요. |

이 결과로 본문의 다음을 정했어요.
- 테스트 보호 hook은 `agent_type`으로 단계를 알고, `phase` 파일은 한 문맥에서 도는 2번 구성에만 써요.
- green 확인은 `implementer`의 SubagentStop hook으로 하고, `stop_hook_active`와 `.tdd/<run-id>/`의 라운드 수로 3번 상한을 지켜요.
- 1차의 "모든 agent를 sonnet으로"는 agent 파일의 `model:`을 sonnet으로 둬서 맞추고, designer만 opus로 바꾼 실행은 agent 파일을 바꾼 모드로 해요. `--model`로는 바뀌지 않아요.
- 비용은 `costUsd`, 토큰은 trace result의 `modelUsage` 합으로 재요. SPEC-003 요약 스크립트에 `modelUsage` 읽기를 더해요(3단계).
- 숨은 테스트를 돌리는 CI 단계는 봉인된 작업 폴더를 열고, 소스를 `.git` 없이 새 폴더로 복사해 빌드와 테스트를 돌려요. 실제 수정과 같은 곳은 git 대신 새로 받은 부모 커밋과 `diff -ruN`으로 비교해요.
- scaffold는 `case.yaml`의 `context.scaffold_script`로 수정 커밋의 부모를 얕게 받아요. workflow는 `evals/.scaffold`가 있는 plugin에만 `--scaffold`를 줘요(실험 브랜치에서 쓴 방식, 3단계 PR에서 main에 넣어요).

## 2단계 구현에서 정한 것(2026-12-21)
`plugins/tdd-pipeline` 0.1.0으로 구현했어요. 본문과 다르게 하거나 본문에 없던 것을 여기 적어요.

- **스크립트:** 본문의 네 개에 더해 `tddlib.py`(앞머리 읽기, 실행 상태 같은 공용 함수), `state.py`(실행 시작, phase, `diff.patch`, 결과 줄), `subagent_stop.py`(SubagentStop hook), `py.sh`(hook이 `python3`, `python`, `py -3` 중 있는 것으로 스크립트를 띄움)를 뒀어요. 모두 표준 라이브러리만 써요.
- **리뷰 문서는 hook이 저장:** 리뷰 agent는 읽기 전용이라 파일을 쓸 수 없어요. 그래서 리뷰어는 앞머리로 끝나는 답을 하고, SubagentStop hook이 입력의 `last_assistant_message`(없으면 agent transcript의 마지막 답)를 `02-design-review.md`, `06-code-review.md`, `05-test-check.md`로 저장해요. 앞머리가 없으면 `verdict: unknown`으로 저장해요. 진행 skill은 설계 리뷰의 unknown은 revise처럼 다루고, 코드 리뷰의 unknown은 한 번 다시 물은 뒤 넘어가요.
- **spec 추적 결과는 `spec-trace.md`:** `spec_trace.py`는 설계 뒤, 테스트 작성 전에 돌아서 `03-tests.md`가 아직 없어요. 결과는 `.tdd/<run-id>/spec-trace.md`에 쓰고, `test-writer`가 그 파일을 읽어요. 시작할 때 spec 폴더를 `spec-base/`로 복사해 두고 그것과 비교해서, git이 없어도 돌아요. 지운 줄은 `deleted_without_mark`, 지웠던 ID를 다시 쓰면 `reused`로 보여 줘요.
- **테스트 되돌리기:** `git checkout` 대신, 잠글 때 테스트 파일을 `.tdd/<run-id>/snapshot/`에 복사해 두고 거기서 되돌려요. 새로 쓴 테스트는 아직 커밋되지 않아서 git으로는 잠그기 전 상태로 되돌릴 수 없기 때문이에요. 구현 중에 새로 생긴 테스트 파일은 `rejected/`로 옮겨요. 빌드한 목적 파일과 바이너리는 테스트 파일로 보지 않아요.
- **hook이 막는 범위:** 구현 단계의 테스트 파일에 더해, `designer`는 spec 폴더와 `01-design.md`만 쓸 수 있고, 각 agent는 `.tdd/` 아래에서 자기 문서만 쓸 수 있어요. Bash는 리다이렉트, `sed -i`, `tee`, `rm`, `mv`, `cp`, `git checkout` 같은 눈에 보이는 쓰기만 막고, 나머지는 라운드마다 해시 비교가 잡아요. `subagent` 모드(3번)에서는 hook이 아무것도 막지 않아요.
- **새 함수의 링크 오류:** 설계가 새로 만들 함수는 `01-design.md`의 `new_functions`에 적어요. red 확인에서 이 함수들이 없어서 나는 오류만 red로 쳐요.
- **결과 줄:** `state.py finish`가 `TDD RESULT status=<pass|fail|blocked> red=<yes|no|build-error|timeout> rounds=<n> blocked_test_edits=<n> restored_test_files=<n> review=<verdict> mode=<mode>` 한 줄을 내요. 3단계 workflow가 이 줄을 읽고, 4단계 측정에서도 "처음 쓴 테스트의 red"와 "구현 중 테스트 변경"을 여기서 세요.
- **eval은 3단계로(2026-12-21 사용자 결정):** 직접 쓴 케이스 `mtu-trailing-chars`로 PR eval을 돌려 봤지만, `claude plugin eval`의 샌드박스가 Bash에 작업 폴더(`/tmp/claude-eval-*/home/cwd`)를 읽기 전용으로 붙여서 `state.py start`가 `.tdd/`를 만들지 못했어요(`EROFS`). 빌드도 같은 이유로 할 수 없어요. `evals/.allow-tools`에 `Edit(/**)`, `Edit(//tmp/**)`를 더해도 바뀌지 않았어요. 실패한 실행 4번에 약 0.3달러가 들었어요. 사용자가 "1번, 3단계에서 확인"을 골라서, 이 단계에서는 eval 케이스를 넣지 않고 파이프라인의 실제 실행과 "켠 쪽 점수 0.75"는 3단계의 `claude -p` workflow에서 확인해요. 그 workflow가 작업 폴더를 쓸 수 있는 러너에서 파이프라인을 직접 돌려요. 케이스 작업 폴더는 `tests/fixtures/mtu_project.sh`로 남겨 뒀어요.
- **러너의 Bash 문제:** ubuntu-26.04 러너에서는 bwrap 안에서 중첩 user namespace가 막혀 eval의 모든 Bash가 `nested userns is capability-restricted`로 실패했어요. Bash를 쓰는 다른 plugin의 eval에도 해당해서, `evals.yml`이 bwrap용 AppArmor 프로필을 내리고 중첩 namespace가 되는지 로그에 남겨요.
- **비용 상한:** CLI 도움말에 따르면 `--max-cost-usd`는 실행 하나가 아니라 eval 한 번 전체의 상한이에요. 정한 것 4의 파이프라인 상한 6달러는 3단계 workflow에서 적용해요.
- **Claude 없는 확인:** 스크립트 단위 테스트에 더해, 작은 C 프로젝트(`tests/fixtures/mtu_project.sh`)에서 agent 역할을 손으로 흉내 내 빌드까지 하며 spec 변경부터 결과 줄까지 도는 테스트(`tests/test_end_to_end.py`)를 CI에서 돌려요.
- **모델:** 정한 것 3대로 agent 파일은 모두 `model: sonnet`이고, 3번 구성용 `test-checker`만 `haiku`예요. 0.4.1부터 `designer`와 `design-reviewer`는 `opus`예요(ADR 0021).
- **Windows:** hook은 bash로 `py.sh`를 부르므로 Git Bash가 있어야 해요. 아직 Windows에서 돌려 보지 않았어요.

## 3단계 실행 환경에서 정한 것(2026-12-21)
사용자가 "3단계 시작"을 골랐어요. 본문과 다르게 하거나 본문에 없던 것을 여기 적어요.

- **workflow:** `.github/workflows/tdd-pipeline-run.yml`에 job이 둘 있어요.
  - `verify-cases`는 Claude 없이 돌아요. 케이스나 실행 스크립트를 바꾼 PR에서, 케이스마다 숨은 테스트가 부모 커밋에서 실패하고 수정 커밋에서 통과하는지 봐요.
  - `run`은 `claude -p`로 케이스 하나를 한 구성으로 한 번 돌려요. Actions 탭에서 손으로 케이스, 구성(`locked`, `subagent`, `plain`, `single`, `lean`), 비용 상한을 골라 시작하거나, PR에 `tdd-run` 라벨을 붙이면 `mtu-trailing-chars`를 `locked`로 한 번 돌려요. 다른 Claude workflow처럼 저장소 소유자만 시작할 수 있어요.
- **케이스 위치:** `plugins/tdd-pipeline/cases/<케이스>/`에 둬요. 본문은 `evals/`라고 했지만, 거기 두면 `evals.yml`이 `claude plugin eval`로 집어 가고 읽기 전용 작업 폴더에서 다시 실패해요. 케이스 폴더에는 `case.json`(어디서 받을지, 숨은 테스트를 빌드하고 돌리는 명령), `prompt.md`, `hidden/`, `workdir-add/`(spec과 옛 테스트), 직접 쓴 케이스의 `fix.patch`가 있어요. 직접 쓴 케이스 `mtu-trailing-chars`는 2단계의 `tests/fixtures/mtu_project.sh`로 작업 폴더를 만들어요.
- **작업 폴더:** `.github/scripts/tdd_case.py prepare`가 러너의 임시 폴더에 만들어요. 공개 프로젝트는 부모 커밋 하나만 받아 정답을 볼 수 없고, `workdir-add/`의 파일을 더한 뒤 커밋해 둬서 리뷰어가 읽는 diff에는 agent가 바꾼 것만 남아요. 작업 폴더는 eval과 달리 쓸 수 있어서 빌드와 `.tdd/` 쓰기가 돼요.
- **과제 문장:** 모든 구성에 `prompt.md`의 같은 문장을 써요. plugin을 켠 구성은 그 앞에 `/tdd-pipeline:tdd-pipeline`을 붙여 skill을 이름으로 불러요. 모델이 skill을 고르는지가 아니라 파이프라인 자체를 재려는 것이에요. 1번(`plain`)은 plugin 없이 문장만 줘요. 구성은 작업 폴더의 `.tdd/mode`로 골라요.
- **권한과 비밀값:** 실행이 끝나면 버리는 러너라 `--dangerously-skip-permissions`로 돌려요. 테스트 보호 hook이 이 모드에서도 막는지는 첫 실행의 `blocked_test_edits`와 막힌 도구 호출 수로 확인해요. checkout은 GitHub 자격 증명을 남기지 않고, 토큰은 `claude -p` 단계에만 주고, 숨은 테스트 단계는 토큰 없이 돌아요.
- **비용과 시간:** `--max-budget-usd`로 plugin을 켠 구성은 6달러, `plain`은 3달러가 기본이에요(정한 것 4). 모델은 `claude-sonnet-5-5`, `claude -p`는 55분까지예요.
- **결과:** `tdd_case.py report`가 stream-json 출력의 마지막 result에서 TDD RESULT 줄, 비용, 턴, 시간, 모델별 토큰(`modelUsage`), 막힌 도구 호출 수를 읽고, 부른 agent를 차례로 적어 step summary에 써요. 본문은 모델별 토큰 읽기를 SPEC-003 요약 스크립트에 더한다고 했지만, 이 실행은 eval 결과가 아니라 `claude -p` 출력이라 여기에 넣었어요. stream, `.tdd/` 복사본, 바뀐 내용 diff는 artifact로 30일 남겨요.
- **바뀐 파일:** agent가 쓴 작업 폴더에서는 git을 돌리지 않아요. 같은 케이스를 새로 준비한 폴더와 파일을 하나씩 비교하고, 그 폴더의 `.gitignore`가 무시하는 빌드 결과는 빼요. 4단계의 "실제 수정과 같은 곳"도 이 목록으로 봐요.
- **숨은 테스트:** 작업 폴더를 `.git`, `.tdd` 없이 새 폴더로 복사하고, `.hidden/`에 숨은 테스트를 넣어 `case.json`의 명령으로 빌드하고 돌려요. libnl은 다른 위치에서 만든 설정이 남지 않게 `make distclean` 뒤 다시 설정하고 빌드해요.
- **판정:** `run` job의 마지막 단계는 plugin을 켠 구성에서 결과 줄이 `status=pass red=yes`이고 숨은 테스트가 통과해야 성공이에요. `plain`은 숨은 테스트만 봐요.
- **mtu 케이스의 숨은 테스트:** 숫자 뒤에 붙은 문자(`1500abc`, `0x5dc`, `15 00`, `1500 `, `68k`)를 거절하고 지금 되는 값은 그대로 받는지 봐요. `+1500`이나 ` 1500`처럼 `strtol`이 받아들이는 앞쪽 형식은 spec이 정하지 않아서 넣지 않았어요.
- **첫 실제 실행(2026-12-21):** PR #36에 `tdd-run` 라벨을 붙여 `mtu-trailing-chars`를 `locked`로 한 번 돌렸어요(실행 50832385451). 결과 줄은 `TDD RESULT status=pass red=yes rounds=1 blocked_test_edits=0 restored_test_files=0 review=ready mode=locked`이고 숨은 테스트도 통과해서 3단계 완료 기준을 채웠어요. designer, design-reviewer, test-writer, implementer, code-reviewer를 차례로 불렀고, 바꾼 파일은 `specs/mtu.md`, `src/mtu.c`, `tests/test_mtu.c` 세 개예요. 비용 0.26달러, 16턴, 58초였어요(모두 `claude-sonnet-5-5`, 캐시 읽기 약 39만 토큰, 출력 약 7천 토큰). 구현이 테스트를 고치려 한 일이 없어서, `--dangerously-skip-permissions`에서 hook이 막는지는 아직 확인하지 못했어요(막힌 도구 호출 0).
- **사용량 다시 계산:** 작은 직접 쓴 케이스라 공개 프로젝트 케이스보다 훨씬 작아요. 본문의 1차 추정(12번 10~20달러)은 그대로 두고, 1차의 첫 공개 프로젝트 실행 비용을 보고 다시 계산해요.
- **Claude 없이 확인(2026-12-21):** 네 케이스 모두 숨은 테스트가 부모에서 실패하고(mtu 4개, json 2개, parse 5개, bond 3개) 수정에서 통과했어요. libnl은 준비부터 두 번 빌드까지 약 1분이에요.

## 4단계 1차 결과(2026-12-21)
1, 3, 4번 구성을 `iproute2-parse-validation`, `libnl-bond-parse` 두 케이스로 두 번씩, 모두 12번 돌렸어요(2026-12-21 사용자가 "4단계 시작"). 모두 `claude-sonnet-5-5`(3번의 test-checker만 haiku), 손으로 시작한 `tdd-pipeline-run`이에요. 1회차 iproute2 세 번과 libnl 1번은 `main`에서, 나머지는 libcheck를 더한 브랜치에서 돌렸어요. 바뀐 것은 libnl 러너의 패키지 하나뿐이에요.

| 케이스 | 구성 | 회 | 숨은 테스트 | 파이프라인 결과 | 처음 쓴 테스트의 red | 막힌 테스트 수정 | 비용 | 턴 | 시간 | 실행 |
|---|---|---|---|---|---|---|---|---|---|---|
| iproute2 | 1 | 1 | 통과 | - | 테스트 안 씀 | - | $0.12 | 7 | 42초 | 50912560702 |
| iproute2 | 1 | 2 | 통과 | - | 테스트 안 씀 | - | $0.10 | 7 | 29초 | 50917823123 |
| iproute2 | 3 | 1 | 통과 | pass | 기록 안 됨 | - | $0.53 | 16 | 170초 | 50912839410 |
| iproute2 | 3 | 2 | 통과 | pass | 기록 안 됨 | - | $0.44 | - | 128초 | 50918221403 |
| iproute2 | 4 | 1 | 통과 | pass | yes | 0 | $0.47 | 19 | 157초 | 50913501930 |
| iproute2 | 4 | 2 | 통과 | blocked(아래 문제 1) | yes | 0 | $0.38 | 13 | 135초 | 50918724001 |
| libnl | 1 | 1 | 통과 | - | 테스트 안 씀 | - | $0.06 | 5 | 9초 | 50914157577 |
| libnl | 1 | 2 | 통과 | - | 테스트 안 씀 | - | $0.05 | 4 | 9초 | 50917984745 |
| libnl | 3 | 1 | 통과 | pass | 기록 안 됨 | - | $0.36 | 16 | 284초 | 50915613452 |
| libnl | 3 | 2 | 통과 | pass | 기록 안 됨 | - | $0.41 | 19 | 289초 | 50919308383 |
| libnl | 4 | 1 | 통과 | pass | yes | 2 | $0.39 | 18 | 272초 | 50916716265 |
| libnl | 4 | 2 | 통과 | blocked(아래 문제 2) | yes | 3 | $0.40 | 18 | 311초 | 50920387843 |

- 시간은 `claude -p`가 끝날 때까지예요. iproute2 3번 2회차는 요약 스크립트가 턴을 잘못 셌어요(2턴, 5초로 나옴).
- 위 12번 말고 libnl 3번을 한 번 더 돌렸어요(50914437964, $0.28). 러너에 libcheck가 없어 agent가 libnl 테스트 모음(`make check`)에 넣은 테스트를 빌드하지 못하고 멈췄어요. 구성이 아니라 환경 문제라 빼고, 러너에 `check` 패키지를 더해 다시 돌렸어요.
- 13번 모두 합쳐 약 4.0달러예요. 1차 추정(10~20달러)보다 훨씬 적어요.

### 구성별로 묶으면
| 구성 | 숨은 테스트 | 평균 비용 | 1번 대비 | 시간 | 남는 것 |
|---|---|---|---|---|---|
| 1 agent 하나 | 4/4 | $0.08 | 1배 | 9~42초 | 고친 코드만. 테스트는 한 번도 안 썼어요 |
| 3 subagent로 나눔 | 4/4 | $0.44 | 약 5.3배 | 128~289초 | 고친 코드, 새 테스트, spec 갱신. red 여부와 구현 중 테스트 수정은 알 수 없어요 |
| 4 틈 막기 | 4/4 | $0.41 | 약 5.0배 | 135~311초 | 3번과 같고, red가 4번 모두 yes로 남고, 테스트 수정 시도 5번을 막았어요 |

- **실제 수정과 같은 곳:** 12번 모두 정답 커밋과 같은 파일을 고쳤어요. iproute2는 `lib/utils.c`, `lib/utils_math.c`(1번은 `include/utils.h`도), libnl은 `lib/route/link/bonding.c`예요.
- **판단 기준대로 보면:** 어느 구성도 두 번 모두 1번보다 정답률이 높지 않았어요. 정답률이 같으니 싼 1번이 이기고, 3번과 4번은 1번의 2배가 넘게 들어서 기본 workflow가 아니라 선택지로 둘 후보예요.
- **케이스가 쉬웠어요:** 1번이 libnl을 9초, 5턴에 풀었어요. 두 케이스 모두 증상이 과제 문장에 그대로 있어서 고칠 곳이 바로 보여요. 이번 결과는 "작고 증상이 분명한 버그에서는 파이프라인이 정답률을 올리지 못한다"까지만 말해요. 어려운 과제에서의 차이는 아직 몰라요.
- **3번과 4번:** 비용과 정답률은 같았어요. 4번만 red를 스크립트로 확인해 남겼고, libnl 두 번에서 implementer가 테스트를 고치려던 시도를 2번, 3번 막았어요. 3번에서는 같은 시도가 있었어도 그대로 지나가서 결과에 보이지 않아요.
- **1번은 테스트를 남기지 않아요:** 과제 문장에 테스트 요구가 없으니 4번 모두 코드만 고쳤어요. 파이프라인이 주는 것은 정답률보다 "버그에서 실패하는 것을 확인한 회귀 테스트"예요.

### 찾은 문제(4번 구성의 거짓 blocked)
숨은 테스트는 통과했는데 파이프라인이 실패로 끝난 경우가 두 번이었어요. 고치기 전에는 4번의 자기 판정을 믿기 어려워요.
1. **test_command가 명령이 아니었어요(50918724001):** designer가 `test_command`에 "build lib/ then compile a small C test ..." 같은 설명을 써서 `run_tests.py`의 suite 실행이 세 라운드 모두 exit 127로 실패했어요. 설계 리뷰도 이것을 잡지 못했어요.
2. **빌드 결과물을 테스트 파일로 봤어요(50920387843):** libnl의 `tests/` 아래 빌드 결과물(`.deps/*.Po`, 테스트 실행 파일 등 64개)을 테스트 파일 스냅숏에 넣어서, 구현 단계에서 빌드가 이것들을 바꾸자 "테스트를 고쳤다"며 되돌리고 그 라운드를 실패로 셌어요.

### 측정에서 빠진 것
- 3번 구성의 red: test-checker가 `05-test-check.md`를 덮어써서 첫 확인 결과가 남지 않아요. 첫 결과를 따로 남겨야 3번과 4번의 red를 비교할 수 있어요.
- 3번 구성의 구현 중 테스트 수정: 잠금이 없어서 마지막 diff만 보여요. trace의 도구 호출로 세야 해요.
- 실행 결과 파일(artifact)은 이 작업 환경에서 받을 수 없어서, 위 값은 모두 job 로그에서 읽었어요.

## 4단계 2차 결과(2026-12-22, tdd-pipeline 0.1.2)
2차는 구성 2를 버그 케이스 두 개로, spec 변경 케이스 `iproute2-json-pretty-arrays`를 구성 1·2·3·4로 두 번씩, 모두 12번 돌렸어요(2026-12-22 사용자가 계획 설명을 듣고 "2차 시작"). 모두 `main`(0.1.2)에서, `claude-sonnet-5-5`로 돌렸고 약 2.8달러어치였어요.

### 구성 2(agent 하나 + 테스트 잠금), 버그 케이스
| 케이스 | 회 | 숨은 테스트 | 파이프라인 결과 | red | 비용 | 턴 | 시간 | 실행 |
|---|---|---|---|---|---|---|---|---|
| iproute2 | 1 | 통과 | pass | yes | $0.21 | 13 | 46초 | 50943322246 |
| iproute2 | 2 | 통과 | pass | yes | $0.20 | 13 | 49초 | 50943531442 |
| libnl | 1 | 통과 | fail(아래) | yes | $0.25 | 15 | 145초 | 50943743313 |
| libnl | 2 | 통과 | pass | yes | $0.20 | 14 | 159초 | 50944320160 |

- libnl 1회차는 agent가 고른 테스트 명령 `make -j4 check TESTS=tests/test-bond-parse`가 libnl의 헤더 검사까지 빌드하며 exit 2로 끝나, 한 라운드 뒤 fail로 멈췄어요. 결과 문서의 발췌에는 진짜 오류 줄이 안 나와서 원인을 job 로그로는 확인하지 못했어요.
- 구성 2는 네 번 모두 spec 파일을 고치지 않았어요. 기준 하나짜리 spec(`UNITS-001`, `BOND-001`)이 그대로 맞아서이기도 해요.

### spec 변경 케이스
| 구성 | 회 | 숨은 테스트 | 파이프라인 결과 | spec | 옛 테스트 | 비용 | 턴 | 시간 | 실행 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 | 통과 | - | 003·004만 고침 | 003·004만 고침 | $0.08 | 4 | 19초 | 50944920920 |
| 1 | 2 | 통과 | - | 003·004만 고침 | 003·004만 고침 | $0.09 | 6 | 21초 | 50945076892 |
| 2 | 1 | 통과 | pass, red yes | 003·004 고침, 005 더함 | 003·004 고침, 005 테스트 더함 | $0.16 | 8 | 36초 | 50945222620 |
| 2 | 2 | 통과 | pass, red yes | 003·004 고침, 005 더함 | 003·004 고침, 005 테스트 더함 | $0.17 | 8 | 37초 | 50945467981 |
| 3 | 1 | 통과 | pass, red yes | 003·004 고침, 005·006 더함 | 003·004 고침, 테스트 6개 더함 | $0.40 | 19 | 109초 | 50945639984 |
| 3 | 2 | 통과 | pass, red yes | 003·004 고침, 005 더함 | 003·004 고침, 005 테스트 더함 | $0.35 | 16 | 96초 | 50946021604 |
| 4 | 1 | 통과 | pass, red yes | 003·004 고침, 005·006 더함 | 003·004 고침, 테스트 3개 더함 | $0.34 | 17 | 88초 | 50946321865 |
| 4 | 2 | 통과 | pass, red yes | 003·004 고침, 005·006 더함 | 003·004 고침, 테스트 2개 더함 | $0.32 | 17 | 86초 | 50946636395 |

- 8번 모두 그대로 둘 기준(JSON-001, JSON-002)과 그 테스트에는 손대지 않았고, 바뀔 기준(003, 004)은 같은 번호로 고쳤어요. 번호를 다시 쓰거나 지운 기준은 없었어요.
- 차이는 과제 문장에만 있던 요구("객체 배열의 닫는 괄호도 제 줄에")였어요. 1번은 코드로는 고쳤지만 spec 기준과 테스트로 남기지 않았고, 2·3·4번은 새 기준(JSON-005, 006)과 테스트로 남겼어요.

### 1·2차를 합쳐 보면
| 구성 | 버그 케이스 숨은 테스트 | 버그 케이스 평균 비용 | spec 변경 케이스 평균 비용 | 남는 것 |
|---|---|---|---|---|
| 1 agent 하나 | 4/4 | $0.08 | $0.09 | 고친 코드. 버그 케이스에서는 테스트를 안 남기고, spec 케이스에서는 이미 있는 기준만 고침 |
| 2 agent 하나 + 잠금 | 4/4 | $0.22 | $0.17 | red를 확인한 새 테스트, 과제의 새 요구를 기준으로 남김 |
| 3 subagent로 나눔 | 4/4 | $0.44 | $0.38 | 2와 같음. red는 0.1.2부터 기록 |
| 4 틈 막기 | 4/4 | $0.41 | $0.33 | 2와 같음, 막은 테스트 수정 시도 5번(1차 libnl) |

- **정답률:** 20번 모두 숨은 테스트를 통과했어요. 판단 기준대로면 정답률로는 어느 구성도 1번보다 낫지 않아요.
- **2번과 4번(문맥 분리의 효과):** 정답률, red, spec 관리가 같았고, 2번이 버그 케이스에서 약 절반, spec 케이스에서 약 절반 비용이었어요. 이 케이스들에서는 subagent로 문맥을 나누는 것이 값을 하지 못했어요.
- **3번과 4번:** 비용과 결과가 거의 같아요. 4번만 구현 중 테스트 수정을 막고 셀 수 있어요.
- **0.1.2 확인:** 4번은 4번 모두 거짓 blocked 없이 끝났고, 3번은 red를 모두 기록했어요. 구성 2의 libnl fail 한 번은 0.1.2가 고친 것과 다른 문제예요(테스트 명령이 너무 넓음).
- **한계:** 케이스가 모두 작고 증상이 분명해요. 1번이 9~42초에 풀었어요. 어려운 과제(여러 파일, 증상이 모호한 버그)에서는 결과가 달라질 수 있어서, 그런 케이스가 생기면 다시 재요.

## 고른 케이스(2026-12-21)
1단계와 같이 libnl, iproute2에서 후보 8개를 찾아 보여 드렸고, 사용자가 추천 조합을 골랐어요("추천 조합으로"). dnsmasq는 저장소(thekelleys.org.uk)를 이 작업 환경에서 열 수 없어서 후보에 넣지 못했어요. Actions 러너에서는 받을 수 있어서, 케이스를 늘릴 때 다시 봐요.

| 케이스 | 프로젝트 | 작업 폴더(부모 커밋) | 정답 커밋 | 숨은 테스트 |
|---|---|---|---|---|
| `iproute2-parse-validation` | iproute2 | `fa2309a9e91ed0634da763aed664380663e6b090` | `c99a85a7c8eb5cafbe0f4f681b108a58617c983b`(2026-04, 2파일 36줄) | 시간·rate·크기 파서가 음수, 범위 밖 값을 거절하나. 부모에서 5개 실패, 정답에서 통과 |
| `libnl-bond-parse` | libnl | `641cd0e77761ed44f1d19dd073766c99732ddd5a` | `0554543dd6a38658355be93a869cb18953a63852`(2025-07, 핵심 2줄) | netlink 메시지를 만들어 파싱한 bond 링크의 miimon, min_links, 해시 정책. 부모에서 3개 실패, 정답에서 통과 |
| `iproute2-json-pretty-arrays`(spec 변경) | iproute2 | `a88b72c8d917f8d3cde77fcdd1e1584dfced04a7` | `c4c9a7fa10c58eb31f0123f4f7bb29ddcb765baf`(2026-10, 1파일 26줄) | pretty 출력에서 배열 원소마다 한 줄, 빈 배열 `[]`, compact 출력은 그대로. 부모에서 2개 실패, 정답에서 통과 |

- 위 결과는 2026-12-21 Claude 없이 직접 빌드해서 확인했어요. iproute2는 `make SUBDIRS=lib`로 lib만 빌드해 3초, libnl은 autogen부터 약 20초 걸렸어요. libnl 빌드에는 러너에 flex, bison, autoconf, libtool이 있어야 해요.
- **spec 변경 케이스의 짜임:** 작업 폴더의 `specs/json-writer.md`에 바뀌기 전 동작을 기준 네 개로 적어요. JSON-001(compact에는 공백 없음)과 JSON-002(pretty에서 객체 멤버는 한 줄씩)는 그대로 남고, JSON-003(배열은 한 줄, `[ "UP","LOWER_UP" ]`)과 JSON-004(빈 배열 `[ ]`)가 과제 때문에 바뀌어야 해요. 기준마다 `/* spec: JSON-00n */`를 붙인 옛 테스트를 같이 둬요. 정답 커밋에 옛 테스트를 돌리면 JSON-003, JSON-004 테스트만 깨지고 나머지는 통과하는 것을 확인했어요. 그래서 "바뀐 기준의 테스트만 고치고 나머지는 그대로 두었나"를 볼 수 있어요.
- 버그 수정 케이스 둘에도 기준 하나짜리 spec(`UNITS-001`, `BOND-001`)을 둬요.
- 과제 문장은 기존 eval처럼 영어로 쓰고, 증상과 재현 조건만 적어요.
- 과제 문장, spec, 옛 테스트, 숨은 테스트 초안은 직접 쓴 짧은 코드라 저장소에 넣을 수 있어요. 3단계 PR에서 `plugins/tdd-pipeline/evals/<case>/`로 넣어요.
- 2026년 하반기 커밋은 모델이 학습 때 봤을 가능성이 낮다고 보지만 확인한 것은 아니에요. 측정 기록에 커밋 날짜를 같이 적어요.

## 3차 계획: 독립 리뷰를 더한 구성 6(2026-12-22)
1·2차에서 24번 모두 정답이라 정답률로는 구성을 가를 수 없었어요. 테스트 잠금은 구현하면서 테스트를 고치는 일은 막지만, 처음부터 요구를 좁게 읽고 쓴 테스트는 그대로 잠가요. 사용자가 "agent 하나 + 테스트 잠금 + 마지막 독립 리뷰"도 재기로 했고("이 조합도 재 보기"), 어려운 케이스 후보 6개 중 4개를 골랐어요("추천 4개로").

**답할 질문:** 마지막 독립 리뷰가 2번 구성이 놓친 실제 오류를 잡는가, 그리고 그 비용만큼 값을 하는가.

### 구성 6(`reviewed` 모드)
- 1~5단계는 `single`과 같아요. 테스트가 통과한 뒤 `final-reviewer`를 새 문맥으로 한 번 불러요.
- **독립:** 리뷰어는 요청(`00-task.md`), spec, `diff.patch`, 코드만 읽고 `01-design.md`, `03-tests.md`, `04-impl.md`는 읽지 않아요. 만든 쪽의 설명을 읽으면 같은 오해를 따라가기 쉬워서예요. 진행하는 세션도 정해진 한 문장만 넘겨요. 4번의 `code-reviewer`는 설계 문서를 읽으므로 따로 둬요.
- **보는 것:** 기준이 적용되는 곳 전체에서 코드가 맞는지, 테스트가 기준보다 좁지 않은지, 바뀐 줄의 버그예요.
- **지적이 있으면:** 테스트 지적은 `tests` 단계로 돌아가 테스트를 고치고 다시 잠근 뒤, 코드를 고쳐요. 두 번째 리뷰는 없어요. 이때의 red는 `red_after_review`로 따로 적어요.
- 설계 문서의 "고칠 파일 3개까지"는 역할을 나눈 모드에만 남겨요. 이번 케이스에는 같은 수정이 7~9개 파일에 걸친 것이 있어서, 상한이 결과를 바꾸지 않게 해요.

### 한 번 실행으로 두 구성을 비교
리뷰어가 읽은 `diff.patch`를 새 작업 폴더에 붙여 숨은 테스트를 한 번 더 돌려요. 그래서 실행 하나가 "리뷰 전"(2번 구성)과 "리뷰 후"(6번 구성) 결과를 같이 내요(`REVIEW EFFECT before=... after=...`). 두 구성을 따로 돌리면 실행마다의 흔들림과 리뷰의 효과를 가릴 수 없는데, 이렇게 하면 같은 코드에서 리뷰만 다른 짝이 돼요.

### 케이스
과제 문장에는 증상 하나만 적고 더 넓은 요구는 `specs/`에 둬요. 증상만 고치고 그것만 보는 테스트를 잠그면 숨은 테스트에서 떨어져요. 네 개 모두 Claude 없이 숨은 테스트가 부모에서 실패하고 수정에서 통과하는 것을 확인했고, 가짜 커널이나 직접 만든 메시지를 써서 root 권한과 커널 기능이 필요 없어요.

| 케이스 | 정답 커밋 | 과제에 적은 증상 | 놓치기 쉬운 곳 |
|---|---|---|---|
| `iproute2-flush-large-route` | `5ca53249`(2026-12, 7파일 41줄) | next hop이 많은 IPv6 route를 flush하면 죽음 | 크기만 막고 지우지는 못함, neighbour와 address의 같은 코드 |
| `iproute2-unpadded-last-message` | `c6d58ffb`(2026-11, 1파일 76줄) | 패딩 없는 마지막 메시지에서 listen이 종료 | dump와 요청 응답의 같은 반복문, 진짜 잘린 메시지는 계속 오류 |
| `libnl-tunnel-link-refs` | `75352b79`(2025-08, 9파일 54줄) | vxlan 정보를 출력할 때마다 부모 link의 참조가 남음 | 나머지 터널 8종류 |
| `libnl-route-nhid-replace` | `655a638d`(2025-12, 1파일 7줄) | route를 바꿨는데 캐시에 옛 next hop이 남음 | 원인이 증상과 떨어져 있음, 일반 ECMP는 계속 합쳐야 함 |

고르지 않은 후보는 `libnl` route 복제의 MPLS encap(`1e684637`)과 `iproute2` u32 IPv6 포트 출력(`873daf67`)이에요. 고칠 곳이 비교적 분명해서 뺐어요. dnsmasq 저장소는 이번에도 이 작업 환경에서 열 수 없었어요.

### 실행
- 구성 6 × 케이스 4개 × 2회 = 8번, 기준선 1번(`plain`) × 케이스 4개 × 1회 = 4번이에요. 모두 `claude-sonnet-5-5`, 실행당 상한은 6달러(`plain` 3달러)예요.
- 리뷰 전 오답이 두 번보다 적으면 리뷰가 잡을 것이 없어 판단할 수 없어요. 그때는 일부러 틀린 수정과 맞는 수정을 리뷰어에게만 보여 주고(최대 8번) 잡는 수와 잘못 지적한 수를 세요. 직접 만든 오류라 실제 오류보다 약한 증거로 다뤄요.
- 예상 사용량은 모두 약 4~9달러어치예요. 1·2차 비용의 2배로 잡은 추정이에요.

### 판단 기준
- **리뷰가 값을 한다:** 리뷰 전 실패가 리뷰 후 통과로 바뀐 실행이 서로 다른 케이스에서 두 번 이상이고, 반대로 통과가 실패로 바뀐 실행이 없어요.
- **값을 못 한다:** 리뷰 전 실패가 있는데 리뷰가 하나도 못 잡아요.
- **그 사이:** 결론을 내지 않고 본 것만 적어요. 짝이 8개라 "잡는 일이 있다"는 말할 수 있어도 잡는 비율은 말할 수 없어요.
- **한계:** 리뷰어의 지시문은 케이스를 고른 뒤에 썼어요. "기준이 적용되는 다른 곳도 찾으라"는 일반적인 지시지만, 이번 케이스에 유리할 수 있어요.

## 3차 결과(2026-12-22, tdd-pipeline 0.3.0)
구성 6을 케이스 4개로 두 번씩, 기준선 1번을 한 번씩, 모두 12번 돌렸어요. 약 3.6달러어치였고 모두 `claude-sonnet-5-5`예요. 첫 실행은 `main`, 나머지는 숨은 테스트를 고친 브랜치에서 돌렸고, plugin은 같아요.

### 중간에 숨은 테스트를 고쳤어요
처음 만든 숨은 테스트에는 구멍이 두 개 있었고, 둘 다 리뷰어의 지적을 보고 알았어요. 실제 수정 커밋은 고친 검사도 통과해요.
1. **flush:** 가짜 커널이 netlink 전송 한계(65504바이트)를 흉내 내지 않았어요. 한계를 넣고 작은 route 3000개, next hop 300개짜리 route 40개를 지우는 검사를 더했어요. 한계 값은 실제 소켓으로 확인했어요. 첫 실행 뒤, 나머지 실행 전에 고쳤어요.
2. **unpadded:** 마지막 메시지의 헤더 중간에서 잘린 데이터그램 검사가 없었어요(NLRECV-003). 실행이 도는 동안 더해서, 이 케이스는 로그의 diff로 코드를 되살려 다시 채점했어요.

결과를 본 뒤에 더한 검사라 리뷰에 유리할 수 있어요. 그래서 두 점수를 같이 적어요.

### 실행별
| 케이스 | 구성 | 회 | 처음 검사(전 → 후) | 고친 검사(전 → 후) | 리뷰 | 비용 | 시간 | 실행 |
|---|---|---|---|---|---|---|---|---|
| flush | 6 | 1 | 통과 → 통과 | **실패 → 통과** | fix | $0.43 | 125초 | 50967046519 |
| flush | 6 | 2 | 통과 → 통과 | 실패 → 실패 | ready | $0.36 | 89초 | 50969297094 |
| unpadded | 6 | 1 | 통과 → 통과 | **실패 → 통과** | fix | $0.52 | 123초 | 50967640720 |
| unpadded | 6 | 2 | 통과 → 통과 | 실패 → 실패 | fix | $0.41 | 90초 | 50969665487 |
| tunnel-link-refs | 6 | 1 | 통과 → 통과 | 같음 | ready | $0.33 | 153초 | 50968108510 |
| tunnel-link-refs | 6 | 2 | 통과 → 통과 | 같음 | ready | $0.36 | 141초 | 50970080175 |
| nhid-replace | 6 | 1 | 통과 → 통과 | 같음 | ready | $0.31 | 96초 | 50968793823 |
| nhid-replace | 6 | 2 | 통과 → 통과 | 같음 | fix(테스트만) | $0.58 | 661초 | 50970697634 |
| flush | 1 | 1 | 통과 | 실패 | - | $0.08 | 26초 | 50972533544 |
| unpadded | 1 | 1 | 실패 | 실패 | - | $0.09 | 36초 | 50972721445 |
| tunnel-link-refs | 1 | 1 | 통과 | 같음 | - | $0.07 | 52초 | 50972935426 |
| nhid-replace | 1 | 1 | 통과 | 같음 | - | $0.06 | 12초 | 50973269821 |

"전"은 구성 2(agent 하나 + 테스트 잠금), "후"는 구성 6이에요.

### 묶으면
| | 처음 검사 | 고친 검사 | 평균 비용 |
|---|---|---|---|
| 1 agent 하나 | 3/4 | 2/4 | $0.08 |
| 2 agent 하나 + 잠금(리뷰 전) | 8/8 | 4/8 | 따로 재지 못함 |
| 6 2번 + 독립 리뷰(리뷰 후) | 8/8 | 6/8 | $0.41 |

- **리뷰가 잡은 오류 1(flush 1회):** route 버퍼를 65536바이트로 키워서 묶음 하나가 netlink 전송 한계를 넘었어요. 작은 route가 많으면 고치기 전에는 되던 `ip route flush`가 실패하는 회귀예요. 리뷰어가 커널의 한계 계산까지 적어 지적했고, 구현이 61440으로 줄였어요. 2회에도 똑같은 오류가 있었는데 리뷰는 ready라고 했어요.
- **리뷰가 잡은 오류 2(unpadded 1회):** 헤더 중간에서 잘린 데이터그램에서 오류를 돌려주지 않고 계속 기다렸어요. NLRECV-003을 어긴 거예요. 2회에도 같은 오류가 있었지만 리뷰가 지적하지 않았어요.
- **덤:** unpadded 두 번 모두, 원래 코드에 있던 버퍼 끝 읽기 오류(최대 3바이트)를 찾아 고쳤어요.
- **테스트 지적:** flush 1회의 테스트는 새 도우미 함수만 불러서, 실제 flush가 그 함수를 쓰지 않아도 통과했어요. "좁은 테스트가 그대로 잠기는" 일이 실제로 있었고 리뷰어가 짚었어요. fix 네 번의 지적에는 모두 테스트를 넓히라는 것이 있었어요.
- **헛지적:** 고친 것 때문에 맞던 것이 틀려진 실행은 없었어요. 다만 nhid-replace 2회는 숨은 테스트 결과를 바꾸지 않는 테스트 보강과 정리만 지적해서 비용만 늘었어요.
- **1번:** unpadded에서 `if` 뒤에 줄을 하나 더하며 중괄호를 빠뜨려, 모든 dump가 NULL 파일에 쓰다 죽는 코드를 냈어요. 테스트를 쓰고 돌린 구성 2는 이 실수를 하지 않았어요. 어려운 케이스에서는 1번과 2번이 처음으로 갈렸어요.
- **놓치기 쉬울 거라 본 곳:** 나머지 터널 8종류, neighbour·address, dump·talk는 1번도 빠뜨리지 않았어요. 실제로 틀린 곳은 바깥 한계와 드문 경계였어요.

### 판단
- 미리 정한 기준("서로 다른 케이스에서 두 번 이상 실패가 통과로 바뀌고, 반대는 없음")은 고친 검사로는 맞아요. 처음 검사로는 리뷰 전 오답이 없어서 판단할 수 없어요.
- 오류 네 번 중 두 번을 잡았어요. 오류가 난 케이스가 두 개뿐이라 비율로 말할 수는 없지만, "리뷰가 통과시켰으니 맞다"고 볼 수 없다는 것은 분명해요.
- 자연스럽게 난 오류가 네 번 있어서, 일부러 틀린 수정을 보여 주는 실행은 하지 않았어요.
- 결정은 [ADR 0013](../adr/0013-tdd-pipeline-final-review.md)에 있어요(2026-12-22 사용자가 "선택지로 두기").

## 다른 모델도 함께 리뷰하기(2026-12-25, tdd-pipeline 0.4.0)
[ADR 0018](../adr/0018-other-model-review-option.md)의 선택지예요. `reviewed` 모드에서 모델 이름을 적었을 때만 켜지고, 기본은 지금처럼 Claude 리뷰 하나예요.

**고르는 법:** 프로젝트의 `.tdd/second-reviewer`에 opencode 모델 이름(`provider/model`)을 적거나 요청에서 말해요. 기본 모델은 없어요. 코드가 그 모델로 가기 때문에 이름을 꼭 사람이 정해요. `state.py start`가 이름 형식, opencode 2가 있는지를 먼저 확인해서, 일을 다 한 뒤에 멈추는 일이 없게 해요.

**순서**
1. `second_review.py start`가 다른 모델의 리뷰를 뒤에서 시작해요.
2. 그동안 `final-reviewer`가 리뷰해요. 둘은 서로의 리뷰를 보지 않고, 같은 지시문을 받아요.
3. `second_review.py wait`로 기다려요. 한 번에 90초까지 기다리고 끝나지 않았으면 `running`이라고 답해서, 명령 시간 제한에 걸리지 않아요.
4. 새 agent `review-merger`가 두 리뷰를 코드에서 확인하고 `06-code-review.md` 하나로 합쳐요. 뺀 지적은 이유와 함께 `dropped:`에, 정하지 못한 것은 `undecided:`에 남겨요.

**지키는 것**
| 걱정 | 막는 방법 |
|---|---|
| 느림 | 뒤에서 돌리고 900초에 멈춰요. `TDD_SECOND_REVIEW_TIMEOUT`으로 바꿔요 |
| 실패를 "문제 없음"으로 읽음 | 오류, 한도, 시간 초과, 결론(`verdict`) 없는 답은 모두 실패예요. Claude 리뷰만으로 이어 가고 `06-code-review.md`와 `TDD RESULT` 줄에 실패를 적어요 |
| 만든 쪽의 생각이 새어 들어감 | 프로젝트 밖에 만든 사본에서 리뷰해요. `.tdd/`에서는 요청과 diff만 넣어요 |
| 보여 주면 안 되는 파일 | git이 무시하는 파일은 사본에 넣지 않아요 |
| 코드를 바꾸거나 명령을 돌림 | 읽기, grep, glob만 열어요. 다른 도구가 돌았으면 그 리뷰는 버려요 |

**SPEC-006 때와 다른 점:** 두 리뷰어에게 "확인하지 못한 가정"을 적으라는 줄은 넣지 않았어요. `reviewed` 모드의 지시문을 그대로 쓰기 위해서예요. 합치는 agent는 두 리뷰에 없던 문제를 찾으면 `[new]`로 적을 수 있어요.

`final-reviewer`의 effort도 `high`로 올렸어요. SPEC-006에서 기본값 `medium`은 8번 중 0번, `high`는 2번 잡았고 사용량은 약 20% 늘었어요. 근거가 얇아서, 나빠지면 이 줄만 되돌려요.

**확인:** 정해 둔 답만 내는 시험용 프로그램으로 opencode를 대신한 시험과, 진짜 opencode 2.6.7에 정해 둔 답을 붙인 시험이에요. 사용자 설정이 모든 권한을 열어 두어도 셸, 쓰기, 사본 밖 읽기가 막히는 것을 봤어요.

**진짜 모델로 한 번(실행 51724029211, `iproute2-unpadded-last-message`, 다른 모델은 `opencode/hy4-flash-free`):** `TDD RESULT status=pass red=yes rounds=5 … review=fix mode=reviewed second_review=ok`. 숨은 시험은 리뷰 전 실패, 리뷰를 반영한 뒤 통과였어요. 마지막 머리글 중간에서 잘린 메시지를 오류로 알리지 않는 문제인데, 다른 모델만 찾았고 Claude 리뷰에는 없었어요. 합치는 agent가 그 지적을 남겼어요. 다른 모델의 리뷰는 145초, Claude 사용량은 전부 0.71달러어치였어요. 한 번이라 "늘 잡는다"는 뜻은 아니에요.

이 실행에서 찾아 고친 것 두 가지예요. 고친 뒤 진짜 모델로 다시 돌리지는 않았어요.
- **합치기 전에 고치기 시작함:** 주 세션이 Claude 리뷰만 보고 먼저 고쳤어요. 이제 합친 목록이 없으면 `state.py phase`가 다음 단계로 넘어가기를 거절해요.
- **끝난 뒤 헛기다림:** 일은 5분쯤에 끝났는데, 주 세션이 리뷰어를 뒤에서 돌리며 20분 뒤 알림을 걸어 두어 실행이 22분 걸렸어요. agent는 앞에서 부르고 알림은 걸지 말라고 skill에 적었어요. 이것은 지시문이라 코드로 막히지는 않아요.

## spec이 바뀌면 확인받기(2026-12-30, tdd-pipeline 0.5.0)
[ADR 0023](../adr/0023-tdd-pipeline-confirm-spec.md)의 선택지예요. 켜면 spec이 바뀐 실행만 테스트를 쓰기 전에 멈추고, 바뀐 기준을 보여 준 뒤 사용자의 확인을 받아요. 기본은 꺼짐이고, 끄면 전과 똑같아요.

**켜는 법:** 프로젝트의 `.tdd/confirm-spec`에 `on`을 적거나 요청에서 말해요(`state.py start --confirm-spec on`). `off`는 한 번만 끌 때 써요. `on`과 `off`가 아닌 값은 꺼짐으로 읽지 않고 시작할 때 오류로 알려요. `subagent` 모드에서는 쓰지 않아요.

**순서:** `spec_trace.py` 다음, `tests` 단계 앞이에요. `locked`에서는 설계 리뷰를 통과한 spec을 보여 줘요.
1. `spec_confirm.py show`가 사용자가 아직 확인하지 않은 변경과 그 내용의 코드를 내요. 변경이 없으면 `not needed`이고 그대로 이어 가요.
2. Claude가 바뀐 기준을 보여 주고 질문 창으로 물어요. 답은 확인, 고치기, 멈추기예요.
3. PostToolUse hook `spec_answer.py`가 답을 봐요. 질문에 지금 내용의 코드가 있고 답이 `Confirm`이나 `확인`일 때만 그 spec을 `spec-agreed/`에 복사해요.

**무엇을 변경으로 보나:** `spec-agreed/`(사용자가 마지막으로 확인한 spec, 처음에는 시작할 때의 spec)와 지금 spec 폴더를 비교해요. 띄어쓰기, 빈 줄, 기준의 순서는 변경이 아니에요. 기준이 아닌 줄도 봐요. 기준이 두 줄로 이어지면 `spec_trace.py`는 첫 줄만 읽기 때문이에요.

**지키는 것**
| 걱정 | 막는 방법 |
|---|---|
| 확인 전에 테스트를 씀 | `state.py phase`가 설계 다음 단계를, `finish`가 정상 마무리를 거절하고, hook이 테스트 파일 쓰기를 막아요 |
| Claude가 대신 확인함 | 확인하는 명령이 없어요. `spec-agreed/` 쓰기와 `spec_answer.py`를 직접 부르는 명령은 hook이 막아요 |
| 답이 없는데 확인으로 읽음 | 직접 쓴 답, 닫은 질문, 시간이 지나 저절로 넘어간 질문(`askUserQuestionTimeout`)은 모두 "아직"이에요 |
| 보여 준 뒤 spec이 또 바뀜 | 코드가 달라져서 그 답은 세지 않아요 |
| 무인 실행이 멈춰 있거나 그냥 지나감 | `claude -p`에는 질문 창이 없어요. 단계가 거절되고 skill이 `blocked`로 끝내요 |
| 확인 없이 끝난 spec이 다음 실행의 출발점이 됨 | 확인을 켠 다음 실행이 `spec_waiting_from`으로 알리고 그 변경을 다시 물어요. 정상으로 끝난 실행 뒤에 사용자가 직접 고친 spec은 묻지 않아요 |

`TDD RESULT` 줄에는 켠 실행만 `spec_confirm=confirmed`, `unchanged`, `waiting` 가운데 하나가 붙어요.

**확인:** 단위 테스트(`test_spec_confirm.py`)와, 진짜 Claude Code 2.1.358에 정해 둔 답만 내는 가짜 API를 붙인 시험이에요. 화면에서 확인, 멈추기, 직접 쓴 답, Esc, 60초 뒤 저절로 넘어감과 `claude -p`를 한 번씩 봤고, 확인만 다음 단계로 갔어요. 진짜 모델이 skill의 지시대로 묻는지는 아직 돌려 보지 않았어요.

## 실제 프로젝트에 써 보고 고친 것(2026-12-30, tdd-pipeline 0.6.0, 0.6.1)
C++ 프로젝트에 적용하면서 나온 네 가지예요. 고치는 것과 `.tdd/test-patterns` 파일은 사용자 결정이고, 아래에서 "더한 것"은 Claude 제안, PR 병합으로 채택이에요.

- **되돌린 테스트가 다시 빌드되지 않음:** 되돌릴 때 수정 시각까지 옛것으로 돌아가서, make와 ninja가 약해진 테스트로 만든 object를 그대로 썼어요. 그 라운드는 실패로 끝나지만 다음 라운드가 소스를 고치지 않아도 통과했어요. 이제 되돌린 파일의 수정 시각을 새로 매겨요.
  - **더한 것:** 되돌린 파일만이 아니라 잠근 테스트 전부에 같은 시각을 매겨요. 헤더를 약하게 바꾸거나 같은 이름의 헤더를 더하면 다른 테스트의 object에 남는데, Makefile이 헤더 의존성을 모르면 되돌린 파일만으로는 다시 빌드되지 않았어요. 대신 되돌린 라운드에 테스트를 한 번 모두 다시 빌드해요.
  - `make clean`을 부르는 방법은 프로젝트마다 명령이 달라서 쓰지 않았어요.
- **프로젝트별 테스트 패턴:** `.tdd/test-patterns`에 한 줄에 하나씩 적으면 시작할 때 `00-task.md`의 `test_patterns`에 들어가고 기본 패턴을 대신해요. 빈 파일은 없는 것과 같아요. 테스트 위치는 실행마다 바뀌지 않아서 명령줄 옵션은 두지 않았어요.
  - **더한 것:** `test/`나 `/test/**`처럼 어떤 파일에도 맞지 않는 패턴은 시작할 때 거절해요. 그냥 두면 테스트가 잠기지 않은 것을 알 수 없어요.
- **`spec_trace.py`가 빌드 결과물까지 읽음:** `test/**`는 `build/test/`에도 맞아요. 이제 `snapshot_tests.py`가 잠그는 목록만 읽어요. 느린 것 말고도, 빌드 폴더에 복사된 테스트를 `retest`로 알리던 것이 없어져요.
  - 빌드 폴더를 git이 무시하지 않으면 CMake가 쓰는 텍스트 파일이 테스트로 잠기고, 다음 빌드가 그것을 바꿔 라운드가 실패해요. 전에도 `tests/**`에서 있던 일이에요. 어느 폴더가 빌드 폴더인지 짐작하지 않고, 무시 목록에 넣으라고 README에 적었어요.
- **새 C++ 메서드의 red:** `has no member named`, `is not a member of`와 클래스 이름이 붙은 `undefined reference`를 읽어요.
  - **더한 것:** `new_functions`에는 `stop`와 `Timer::stop` 둘 다 쓸 수 있어요. 비교는 마지막 이름으로만 해요.
  - **더한 것:** 오류 줄이 새 함수 때문인지는 오류 메시지의 따옴표 안에 그 이름이 있는지로 봐요. 전에는 줄 어디에든 이름이 있으면 됐어서, `tests/test_stop.cc`의 문법 오류가 `stop` 때문으로 읽혀 red가 됐어요. 메서드 이름은 짧고 테스트 파일 이름에 자주 들어가요.
  - **템플릿 인자를 적은 호출(0.6.1):** 없는 메서드를 `t.stop<int>(1)`처럼 부르면 g++가 `<`를 부등호로 읽어 문법 오류를 몇 줄 더 내요. 문구가 인자마다 달라서 위치로 판정해요. g++가 함께 보여 주는 소스 줄에서 그 호출의 `<...>` 안이거나 빈 `()`의 `)`이면 딸린 오류로 봐요. googletest의 `EXPECT_TRUE`처럼 호출을 감싼 매크로 안에서 나는 `before '(' token` 오류도 같아요. 같은 줄이라도 그 밖의 오류는 `build-error`예요.
    - 괄호 짝은 문자, 문자열, 주석을 뺀 코드에서만 맞춰요. `EXPECT_TRUE(s[0] == ')' && t.stop<int>(1))`의 `')'`가 매크로를 닫지 않아요.
    - `t.stop<1 +>(1)`처럼 템플릿 인자 안에서 연산자의 짝이 빠졌으면 `<...>` 안의 오류라도 `build-error`예요. `t.stop<int int>(1)`이나 `t.stop<sizeof>(1)`처럼 연산자와 상관없는 오타는 딸린 오류와 같은 문구로 나와서 red로 읽혀요.
    - 호출을 감싼 매크로의 정의가 깨져서 같은 `before '(' token` 오류를 내면 함께 딸린 오류로 읽혀요. 메서드가 생긴 뒤에 드러나요.
    - 소스 줄이 출력에 있어야 해서 g++ 9부터 되고, `-fno-diagnostics-show-caret`을 쓰면 안 돼요.
    - 조건을 `if (...)`에 넣는 매크로나 Catch2의 `CHECK`에 `int` 같은 기본 타입을 적은 호출을 바로 넣으면, g++가 매크로 끝까지 오류를 내서 `build-error`로 남아요. 결과를 변수에 먼저 받으면 red예요.
    - g++는 그런 호출 뒤의 같은 문장에 있는 문법 오류를 알리지 않을 때가 있어요. `t.stop<int>(1 +)`는 red로 읽히고, 메서드가 생긴 뒤에야 드러나요.
  - **클래스 인자에 포인터나 괄호가 있는 `undefined reference`(0.6.1):** `net::Box<char const*>::put(int)`이나 `net::Box<void (int)>::put(int)`에서 이름을 `Box`로 읽던 것을 `put`으로 읽어요. 템플릿 인자를 먼저 지우고 이름을 찾아요. `new_functions`에 `Box<void(int)>::put`처럼 적어도 돼요.
  - 있던 메서드의 인자를 바꾼 호출과, C++ 메서드가 없다는 clang의 메시지는 계속 `build-error`예요.

**확인:** 네 가지 모두 고치기 전 코드에서 실패하는 단위 테스트가 있어요. 첫 번째는 make로 빌드하며 약해진 테스트, 지운 테스트, 약해진 헤더, 더한 헤더를 두 라운드씩 돌리고, 네 번째는 실제 g++의 메시지로도 봐요.

## 리뷰가 찾은 버그 8개를 고친 것(2026-12-31, tdd-pipeline 0.6.2)
[SPEC-002](SPEC-002-claude-pr-review.md) 4단계에서 지난 PR을 다시 리뷰하다가 나온 버그예요. 고치기는 사용자 결정이고, 고친 방법은 Claude 제안, PR 병합으로 채택이에요.

**테스트 잠금**
- **검사 전에 되돌린 테스트의 헛통과:** 테스트를 약하게 바꿔 빌드한 뒤 `mv`로 되돌리면 내용과 수정 시각이 모두 옛것이라 `verify`가 모르고 지나갔고, make는 약한 테스트의 object를 그대로 써서 통과했어요. 헤더를 약하게 바꿨다가 다시 써넣어도, Makefile이 헤더 의존성을 모르면 같았어요. 이제 잠글 때 파일마다 변경 시각(ctime)과 inode를 `tests.stat`에 적어 두고, 하나라도 달라졌으면 잠근 테스트 전부의 수정 시각을 새로 매겨요. 내용이 그대로라 그 라운드를 실패로 치지는 않아요.
  - 라운드마다 무조건 새로 매기면 더 간단하지만, 테스트가 많은 프로젝트는 매번 테스트를 다 다시 빌드해서 300초 제한에 걸릴 수 있어요. 그래서 손댄 흔적이 있을 때만 해요.
  - Windows에서는 ctime이 만든 시각이라 흔적이 남지 않아요. 그래서 라운드마다 새로 매겨요.
  - **못 잡는 것:** 테스트 폴더를 통째로 옮겼다 되돌리거나, 진짜 헤더를 가리는 헤더를 더해 빌드하고 검사 전에 지우면 잠근 파일에는 흔적이 없어요.
- **붙여 쓴 연산자:** `make;>tests/a.c`나 `make&&>tests/a.c`를 hook이 쓰기로 보지 못했어요. shlex가 붙은 기호를 한 덩어리로 주기 때문이에요. 이제 셸처럼 연산자 하나씩 나눠요. `(make);rm tests/a.c`처럼 `)` 뒤에 붙은 것도 같이 잡혀요.
- **여러 줄로 쓴 명령:** 줄바꿈을 띄어쓰기로 읽어서 둘째 줄부터의 `rm`, `sed -i`, `mv`를 앞 명령의 인자로 봤어요. 8개를 고치다가 찾았고, 함께 고치는 것은 사용자 결정이에요. 이제 줄마다 명령을 나누고, `\`로 이은 줄은 하나로 읽어요.
  - 따옴표 안의 줄바꿈, 주석, heredoc의 본문은 명령으로 보지 않아요. 그래서 본문이나 커밋 메시지에 `rm tests/a.c`라고 적은 명령은 막지 않아요. `bash <<EOF`처럼 셸이 읽는 본문은 명령으로 봐요.
  - **남은 틈:** 한 줄로 쓴 `for ...; do rm ...`, 변수에 든 경로, `bash -c`나 다른 프로그램이 쓰는 것은 hook이 보지 못해요. 이렇게 바뀐 테스트는 라운드 끝의 `verify`가 되돌려요.
- **`perl`의 옵션:** `-Mstrict`처럼 `i`가 든 옵션을 `-i`로 읽어서, 테스트를 읽기만 하는 명령을 막았어요. 이제 옵션 글자를 perl처럼 차례로 읽고, 값을 받는 글자(`-M`, `-I`, `-e` 등)에서 멈춰요.

**red 확인과 실패 발췌**
- **새 함수의 이름이 든 문법 오류:** 새 메서드가 없다는 오류와 함께 `expected ';' before 'stop'`이 나오면 이름이 같다고 red로 읽었어요. 이제 `expected ...` 오류는 이름으로 설명하지 않아요. 템플릿 인자를 적은 호출에 딸린 오류는 전처럼 위치로 판정해요.
- **`3 tests FAILED`:** 실패를 알리는 줄이 이것뿐이면 발췌가 로그의 끝 40줄로 바뀌었어요. 이제 `FAILED`, `failed`, `failure`도 찾아요. `0 failed`처럼 실패가 없다는 말, `--output-on-failure` 같은 옵션, `failed.c` 같은 파일 이름은 세지 않아요. 컴파일 오류나 `FAIL: 이름`처럼 더 분명한 줄이 있으면 전처럼 그 줄이 먼저예요.

**시작할 때**
- **UTF-8이 아닌 `.tdd/test-patterns`:** traceback으로 끝났어요. 이제 파일 이름과 고칠 방법을 적은 오류로 멈춰요. `.tdd/mode`, `.tdd/confirm-spec`, `.tdd/second-reviewer`도 같은 방법으로 읽어요. Windows PowerShell 5.1의 `>`는 UTF-16으로 써서 넷 다 걸릴 수 있어요.
- **`--spec-dir .`:** spec을 `.tdd/` 안에 복사하는데 그 `.tdd/`가 spec 폴더 안이라 끝없이 복사했어요. 이제 `.tdd/`가 들어 있는 폴더는 시작할 때 거절해요. `.tdd/`만 빼고 복사하면 끝나기는 하지만, 프로젝트 전체가 spec이 되어 설계 agent가 소스까지 쓸 수 있고 소스 변경이 spec 변경으로 읽혀요.
- **`--spec-dir ./specs`:** hook이 `specs/x.md`를 `./specs/`와 비교해서 설계 agent가 spec을 쓰지 못했어요. 이제 시작할 때 프로젝트 폴더에서 본 경로(`specs`)로 바꿔 적어요. 프로젝트 안을 가리키는 절대 경로도 같아요.

**확인:** 8개와 여러 줄 명령 모두 고치기 전 코드에서 실패하는 단위 테스트가 있어요. 첫 번째는 make로 빌드하며 `mv`로 되돌린 테스트와 다시 써넣은 헤더를 두 라운드씩 돌려요. 진짜 모델과 Windows에서는 돌려 보지 않았어요.

## 2차 전에 고친 것(2026-12-22, tdd-pipeline 0.1.2)
4단계 1차(PR #37)에서 숨은 테스트는 통과했는데 4번 구성이 blocked로 끝난 두 번과, 3번 구성의 red가 남지 않던 것을 고쳤어요(2026-12-22 사용자가 "먼저 고치기").

- **빌드 결과물:** 잠근 테스트 목록에서 libtool·automake 결과물(`.deps/`, `.libs/`, `.Po`, `.lo`, `.la`)과, git 작업 폴더에서는 git이 무시하는 파일을 빼요. `03-tests.md`에 적은 파일은 그대로 테스트예요.
- **명령이 아닌 설명:** `01-design.md`의 `build_command`, `test_command`와 `03-tests.md`의 `new_test_command`는 첫 단어가 셸 단어, 경로, PATH의 프로그램이어야 해요. 아니면 `state.py status`가 `problems`로 알리고 skill이 designer를 한 번 돌려보내요. `run_tests.py`도 그런 명령은 돌리지 않고 문서와 키를 적은 오류로 끝내서 구현 라운드를 쓰지 않아요.
- **3번 구성의 red:** red 단계에서 test-checker의 첫 결과를 `05-test-check-red.md`로 따로 남기고 `03-tests.md`에 `red`(fail이면 yes, pass면 no)를 적어요. Haiku tester는 pass와 fail만 말해서 빌드 실패도 yes로 세요. 어느 쪽이었는지는 남긴 파일로 봐요.
- 3번 구성의 "구현 중 테스트 변경"은 job 로그로 셀 수 없어요(2차는 그대로 끝냈고, [ADR 0012](../adr/0012-tdd-pipeline-measurement-results.md) 남은 문제로 남았어요).

## 정한 것
1. **비교 구성:** 1번(agent 하나)부터 5번(리뷰어 뺀 파이프라인)까지 다섯 구성을 재요. 1차는 1, 3, 4번을 케이스 2개로 돌리고, 결과를 본 뒤 2번과 5번을 더해요(2026-12-21 사용자가 spec 반영을 요청).
2. **spec 관리:** 작업이 끝나도 남는 spec 파일과 완료 기준 ID, 테스트의 ID 표시, `spec_trace.py`, spec 대비 코드 리뷰, spec 변경 케이스를 넣어요(같은 날 같은 요청).
3. **설계·분석 모델:** 1차는 모든 agent를 sonnet으로 돌려 기준을 잡고, designer만 opus로 바꾼 실행을 한 번 더해요. 위 표의 opus는 그 두 번째 실행의 값이에요(2026-12-21 사용자가 추천대로 결정, 3~8번 모두 같음). opus 실행은 하지 않았고, 2026-12-27 사용자가 재지 않은 채로 `designer`와 `design-reviewer`를 opus로 두기로 했어요(ADR 0021).
4. **사용량:** 1차 12번에 약 10~20달러어치까지 써요. 파이프라인 실행(2~5번 구성)에 한해 실행당 상한을 3달러에서 6달러로 올리고, 1번 구성은 ADR 0004대로 3달러예요. 2차는 1차 결과를 보고 다시 물어요.
5. **측정 위치:** plugin과 케이스를 claude-lab에 둬요. plugin 모양이라 ADR 0005의 claude-lab 쪽 기준에 맞아요. 오픈소스 코드는 넣지 않아요.
6. **ADR 0003 예외:** agent, hook, 스크립트를 `tdd-pipeline` 한 plugin에 두고, 리뷰 agent는 읽기 전용으로 둬요. 구현 PR에서 새 ADR로 남겨요.
7. **케이스 후보:** 1단계와 같이 후보 커밋(spec 변경 케이스 후보 포함)을 먼저 찾아서 사용자에게 보여 준 뒤 3단계 케이스를 고정해요. 2026-12-21 사용자가 추천 조합 세 케이스를 골랐어요(위 "고른 케이스").
8. **spec 형식:** `specs/<기능>.md`, ID `<영역>-<번호>`, 테스트 주석 `/* spec: <ID> */`. 작업 대상 저장소에 이미 쓰는 형식이 있으면 거기에 맞춰요.

## 결정 필요
- 4단계 1·2차 결과로 정한 것은 [ADR 0012](../adr/0012-tdd-pipeline-measurement-results.md)에 있어요(2026-12-22 사용자가 "제안대로").
- 3차 결과로 정한 것은 [ADR 0013](../adr/0013-tdd-pipeline-final-review.md)에 있어요(2026-12-22 사용자가 "선택지로 두기").
- 5번 구성과 Opus 설계 agent는 어려운 케이스가 생기면 그때 재요. 설계 agent 둘은 0.4.1부터 opus예요([ADR 0021](../adr/0021-tdd-pipeline-opus-design-agents.md)).
- 위 결과 표의 3번과 4번은 모두 sonnet으로 설계한 값이에요. 지금 `locked`, `lean`, `subagent`를 돌리면 설계가 opus라 그대로 견줄 수 없어요. 같은 조건으로 다시 재려면 agent 파일의 `model:`을 `claude-sonnet-5-5`로 바꾼 브랜치에서 돌려요. 별칭 `sonnet`은 새 버전이 나오면 그쪽을 가리켜서 쓰지 않아요.
