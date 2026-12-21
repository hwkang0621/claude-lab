# SPEC-004 tdd-pipeline: 역할을 나눈 agent로 설계, 테스트, 구현, 리뷰까지

- 상태: 초안
- 날짜: 2026-12-21
- 승인: 미정. 2026-12-21 사용자가 초안 작성을 골랐어요("SPEC-004 초안 시작"). 아래 "결정 필요"에 답을 받은 뒤 확정해요.
- 관련: [SPEC-003](SPEC-003-plugin-ablation.md), [ADR 0003](../adr/0003-read-only-review-vs-script-plugins.md), [ADR 0004](../adr/0004-plugin-eval-policy.md), [ADR 0005](../adr/0005-repo-placement-rag-orchestration.md), [ADR 0010](../adr/0010-plugin-ablation-results.md)

## 목표
C/C++ 버그 수정이나 작은 기능을 설계, 설계 리뷰, 테스트 먼저, 구현, 테스트 실행, 코드 리뷰 순서로 처리하는 workflow를 plugin 하나로 만들어요. agent마다 필요한 문서만 읽게 해서 문맥을 작게 두고, 테스트를 지키고 돌리는 것처럼 판단이 필요 없는 일은 hook과 스크립트에 맡겨요. 그리고 이 구성이 agent 하나로 처리할 때보다 정답률이나 비용에서 나은지를 공개 프로젝트의 실제 버그 수정 커밋으로 재요.

ADR 0010에서 지식을 담은 skill은 지금 모델에 더하는 것이 거의 없었어요. 그래서 다음은 모델이 혼자서는 하지 않는 것, 곧 역할 분리와 정해진 순서 같은 구조, 그리고 테스트를 못 고치게 막고 실제로 돌려 보는 결정적인 검증에 투자해요.

## 범위
- **포함:** 비교할 구성, agent 역할과 모델, agent 사이에 넘기는 문서 형식, 진행 skill, 테스트 보호 hook과 테스트 실행 스크립트, plugin 구성, 측정 계획(공개 프로젝트의 버그 수정 커밋 케이스).
- **제외:**
  - plugin 구현과 eval 실행. 이 spec이 확정된 뒤 단계마다 PR을 따로 올려요.
  - Agent teams, Orca, opencode, A2A 비교. ADR 0005대로 별도 실험 저장소 몫이에요.
  - 큰 기능 개발. 한 번에 파일 1~3개를 고치는 버그 수정과 작은 기능까지만 다뤄요.
  - 비공개 코드. 케이스는 공개 프로젝트의 공개 커밋만 쓰고, 그 코드도 저장소에 넣지 않아요.

## 비교할 세 구성
| 구성 | 흐름 | 왜 재나 |
|---|---|---|
| A. agent 하나 | plugin 없이 agent 하나가 같은 과제를 처리 | 기준선 |
| B. 개발 agent가 테스트도 씀 | 설계·분석 → 설계 리뷰 → 개발(코드와 테스트) → 테스트 확인 agent(Haiku) → 코드 리뷰 | 흔히 쓰는 모양이에요. 이 모양이 효과적인지 확인하는 것이 측정 목적 중 하나예요 |
| C. 테스트 작성 분리(이 spec의 기본) | 설계·분석 → 설계 리뷰 → 테스트 작성 → 구현(테스트 파일 수정 막힘) → 테스트 실행 스크립트 → 코드 리뷰 | 추천 구성 |

C를 기본으로 두는 이유는 두 가지예요.
- **테스트와 구현을 나눠요.** 같은 agent가 둘 다 쓰면 테스트가 구현에 맞춰지기 쉽고, 실패하는 테스트를 고쳐서 통과시키는 것도 막을 장치가 없어요. 설계의 완료 기준으로 테스트를 먼저 쓰고 구현 agent가 그 파일을 못 고치게 하면, 테스트가 설계를 지키는 기준이 돼요.
- **테스트 실행은 스크립트가 해요.** 실행하고 통과했는지 보는 일은 판단이 필요 없어요. 종료 코드로 정하면 Haiku agent보다 싸고 틀릴 일이 없어요. 실패했을 때만 짧은 요약을 구현 agent에 넘겨요.

## agent 역할과 모델
진행은 메인 세션이 `tdd-pipeline` skill을 따라 맡아요. subagent는 다른 subagent를 부를 수 없어서, agent를 차례로 부르는 쪽은 메인 세션이어야 해요. 메인 세션은 코드를 읽지 않고, 넘기는 문서의 앞머리(상태, 판정)만 읽고 다음 agent에 파일 경로를 넘겨요.

| agent | 구성 | 읽는 것 | 쓰는 것 | 도구 | 모델(제안) |
|---|---|---|---|---|---|
| `designer` (설계·분석) | B, C | `00-task.md`, 코드 | `01-design.md` | Read Grep Glob Bash(빌드, 기존 테스트 실행) | opus |
| `design-reviewer` | B, C | `00-task.md`, `01-design.md`, 설계가 가리킨 코드 | `02-design-review.md` | Read Grep Glob | sonnet |
| `test-writer` | C | `01-design.md`의 완료 기준, 기존 테스트 | 테스트 파일, `03-tests.md` | Read Grep Glob Edit Write Bash | sonnet |
| `implementer` | B, C | `01-design.md`, `03-tests.md`, `05-test-result.md`(실패 때) | 소스, `04-impl.md` | Read Grep Glob Edit Write Bash | sonnet |
| `test-checker` | B만 | `04-impl.md`, 테스트 출력 | `05-test-check.md` | Read Bash | haiku |
| `code-reviewer` | B, C | `01-design.md`, `diff.patch`, `05-test-result.md` | `06-code-review.md` | Read Grep Glob | sonnet |

- 리뷰 agent 둘은 ADR 0003대로 읽기 전용이에요. diff는 진행 skill이 `git diff`로 `diff.patch`에 써 두고 리뷰어는 그 파일만 읽어요.
- B에서는 `test-writer`가 없고 `implementer`가 테스트도 써요. 테스트 보호 hook도 꺼요.
- 모델은 agent 파일 앞머리의 `model:`에 별칭(`opus`, `sonnet`, `haiku`)으로 적어요. 설계·분석을 opus로 두는 것은 여기서 틀리면 뒤 단계가 다 틀리기 때문이에요. 비용만큼 나은지는 측정에서 봐요(결정 필요 2).
- **반복 상한:** 설계 리뷰에서 "고침"은 2번까지, 테스트가 처음부터 통과해 버리면 테스트 작성으로 1번 되돌림, 구현과 테스트 실행 반복은 3번까지, 코드 리뷰 뒤 수정은 1번까지예요. 상한에 닿으면 멈추고 `status: blocked`와 이유를 사용자에게 보여 줘요.

## 넘기는 문서
작업 폴더의 `.tdd/<run-id>/`에 단계별 파일을 둬요. 파일마다 앞머리(YAML)에 기계가 읽을 값을 두고, 본문은 짧게 써요. 진행 skill과 스크립트는 앞머리만 읽어요. 길이 상한은 문맥이 불어나지 않게 하려는 것이에요.

| 파일 | 쓰는 쪽 | 앞머리 | 본문 | 상한 |
|---|---|---|---|---|
| `00-task.md` | 진행 skill | `goal`, `build_command`, `test_command`(알면), `constraints` | 사용자 요청 원문 | 60줄 |
| `01-design.md` | designer | `status`(ready/blocked), `files`(고칠 파일, 3개까지), `functions`, `build_command`, `test_command`, `acceptance`(완료 기준 목록) | 원인, 바꿀 내용, 바꾸지 않을 것 | 120줄 |
| `02-design-review.md` | design-reviewer | `verdict`(approve/revise), `issues`(완료 기준 id를 가리킴) | 짧은 이유 | 40줄 |
| `03-tests.md` | test-writer, 스크립트 | `test_files`, `test_map`(완료 기준 id → 테스트 이름), `new_test_command`, `red`(스크립트가 채움) | 테스트가 무엇을 보는지 | 40줄 |
| `04-impl.md` | implementer | `changed_files`, `round` | 바꾼 이유 | 40줄 |
| `05-test-result.md` | 스크립트(C), test-checker(B는 `05-test-check.md`) | `status`(pass/fail), `failed`, `regressions` | 실패 출력 요약 | 60줄 |
| `06-code-review.md` | code-reviewer | `verdict`(ready/fix/rework) | `file:line — 문제 — 고칠 방법` 목록 | 60줄 |

`01-design.md`의 앞머리 예시예요.
```yaml
---
stage: design
status: ready
files: [lib/attr.c]
functions: [nla_parse]
build_command: make -j4
test_command: make check
acceptance:
  - id: AC-1
    text: 길이가 0인 속성을 받아도 버퍼 밖을 읽지 않는다
    test_hint: 길이 0 속성 하나를 담은 메시지를 만들어 파싱
  - id: AC-2
    text: 정상 길이 속성은 지금처럼 파싱한다
    test_hint: 기존 테스트 유지
---
```
완료 기준은 테스트 하나로 확인할 수 있게 써요. 설계 리뷰어는 완료 기준이 원인을 다 덮는지, 테스트로 확인할 수 있는지를 봐요.

## 테스트 보호와 테스트 실행
구성 C에만 켜요. hook은 `.tdd/<run-id>/phase` 파일이 있을 때만 움직여서, plugin을 설치해도 평소 작업에는 영향이 없어요.

### 테스트 파일 보호
1. **해시 기록:** `test-writer`가 끝나면 `scripts/snapshot_tests.py`가 `03-tests.md`의 `test_files`와 기존 테스트 파일(기본 패턴 `tests/**`, `test_*.c`, `*_test.c`, `*_test.cc`, 바꿀 수 있음)의 해시를 `.tdd/<run-id>/tests.sha256`에 적어요.
2. **PreToolUse hook:** 구현 단계에서 Edit, Write, MultiEdit가 테스트 파일을 건드리면 막고(exit 2) "테스트는 고칠 수 없어요. 설계가 틀렸다고 보면 `04-impl.md`에 이유를 적고 멈추세요"를 agent에 돌려줘요. 지금이 구현 단계인지는 hook 입력에 담긴 agent 종류로 알거나, 그 값이 없으면 진행 skill이 쓰는 `phase` 파일로 알아요.
3. **마지막 확인:** Bash(`sed -i`, 리다이렉트)로 쓰는 것은 hook으로 다 막지 못해요. 그래서 구현 단계가 끝날 때마다 해시를 다시 비교하고, 바뀐 테스트 파일이 있으면 `git checkout`으로 되돌린 뒤 그 라운드를 실패로 쳐요. 결정적인 마지막 방어선이에요.

plugin에 넣은 agent는 앞머리에 자기만의 hooks를 둘 수 없는 것으로 알고 있어서, hook은 plugin의 `hooks/hooks.json`에 두고 단계로 구분해요. 1단계에서 실제로 확인해요.

### 테스트 실행
`scripts/run_tests.py`가 앞머리의 `build_command`, `new_test_command`, `test_command`를 읽어 돌려요. 표준 라이브러리만 써요.
- **red 확인:** 테스트 작성 뒤, 구현 전에 새 테스트만 돌려요. 실패해야 정상이에요. 통과하면 테스트가 버그를 잡지 못하는 것이라 `test-writer`에게 한 번 되돌려요. 컴파일 오류는 red로 치지 않아요. 다만 설계가 새 함수를 만든다고 적었으면 그 함수가 없어서 나는 링크 오류는 red로 쳐요.
- **green 확인:** 구현 뒤 새 테스트와 기존 테스트를 모두 돌려요. 결과는 `05-test-result.md`에 써요. 실패한 테스트 이름과 실패 부분 앞뒤 40줄 이내만 넣고, 전체 로그는 `.tdd/<run-id>/logs/`에만 둬요.
- **부르는 방법:** `implementer`의 SubagentStop hook이 green 확인을 돌리고, 실패하면 멈춤을 막고 실패 요약을 돌려줘서 구현을 이어 가게 하는 방식을 먼저 시도해요(3번까지). hook에서 agent를 구분하지 못하면, 진행 skill이 Bash로 스크립트를 부르고 실패 요약을 붙여 `implementer`를 다시 불러요.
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
  agents/test-checker.md        # 구성 B 측정용
  skills/tdd-pipeline/SKILL.md  # 진행 순서, 반복 상한, 단계별로 부를 agent
  skills/tdd-pipeline/handoff.md  # 넘기는 문서 형식(길어서 따로)
  hooks/hooks.json              # PreToolUse 테스트 보호, SubagentStop 테스트 실행
  scripts/run_tests.py
  scripts/snapshot_tests.py
  scripts/guard_tests.py
  tests/test_*.py
  evals/
```
- 이름은 `tdd-pipeline`이에요(kebab-case, `claude-`로 시작하지 않음).
- 구성 B는 같은 plugin의 모드(`mode: combined`)로 두고 기본은 C예요. B는 측정용이라 측정이 끝나면 결과에 따라 남기거나 지워요.
- agent, hook, 스크립트가 한 plugin에 같이 들어가요. ADR 0003은 리뷰와 스크립트 실행을 plugin으로 나누라고 했지만, 이 workflow는 한 단위로 움직여야 의미가 있어요. 리뷰 agent는 읽기 전용으로 두고, 이 예외는 구현 PR에서 새 ADR로 남겨요(결정 필요 5).
- 다른 저장소에서 쓸 때는 설치만 하면 되고, 저장소마다 다른 빌드·테스트 명령은 `00-task.md`에 적거나 designer가 찾아서 `01-design.md`에 적어요.

## 측정 계획
SPEC-003의 방법(켠 것과 끈 것 비교, 요약 스크립트)을 그대로 쓰되, 케이스를 직접 만든 짧은 예제 대신 공개 프로젝트의 실제 버그 수정 커밋으로 만들어요. 정답이 실제로 사람이 찾아 고친 버그라 만든 케이스보다 믿을 만하고, 모델이 프롬프트 안에서 다 읽을 수 있는 크기가 아니라서 구조의 효과가 드러날 여지가 있어요.

### 케이스를 고르는 기준
- libnl, iproute2, dnsmasq처럼 하는 일과 가까운 공개 C 프로젝트의 버그 수정 커밋이에요.
- 수정이 작아요. 파일 1~3개, 바뀐 줄 50줄 이하.
- 커밋 메시지나 이슈로 증상을 설명할 수 있어요. 과제 문장은 증상과 재현 조건만 직접 쓰고, 고칠 파일이나 방법은 쓰지 않아요.
- 러너에서 root나 네트워크 네임스페이스 없이 몇 분 안에 빌드하고 테스트할 수 있어요. 파싱, 속성 처리, 주소·문자열 변환처럼 떼어서 테스트할 수 있는 코드가 맞아요.
- 수정 전 코드에서 실패하고 실제 수정 뒤에 통과하는 숨은 테스트를 짧게 직접 쓸 수 있어요.
- 시범은 3개(프로젝트마다 1개를 목표), 그 뒤 6개까지 늘려요.

### 케이스 구성
- **`prompt.md`:** 과제(증상, 재현 조건)와 빌드·테스트 명령. 정답 커밋과 고칠 파일은 적지 않아요. A와 C에 같은 문장을 써요.
- **`scaffold_script`:** 수정 커밋의 부모 커밋을 얕게 받아 작업 폴더에 둬요. 그 뒤 역사는 받지 않아서 정답을 볼 수 없어요. 저장소에는 프로젝트 URL과 커밋 해시만 적고 오픈소스 코드는 넣지 않아요(CLAUDE.md 규칙 유지).
- **숨은 테스트:** `evals/<case>/hidden/`에 두고 작업 폴더에는 복사하지 않아요. `claude plugin eval`의 grader는 regex, tool_order, tool_used, file_exists, llm, baseline뿐이고 명령을 돌리는 grader가 없어요(CLI 2.1.353). 그래서 eval이 끝난 뒤 CI 스크립트가 `--keep-temp`로 남은 실행별 작업 폴더에 숨은 테스트를 붙여 빌드하고 돌려요.
- **eval 안 grader:** 과정만 봐요. 진행 skill이 불렸는지, agent를 순서대로 불렀는지(`tool_order`)는 with-only로 표시해요. 정답 여부는 위 CI 스크립트가 정해요.

### 잴 값
| 값 | 뜻 | 어디서 |
|---|---|---|
| 숨은 테스트 통과율 | 주 지표 | CI 스크립트 |
| 기존 테스트 통과 | 고치다 다른 것을 깨지 않았나 | CI 스크립트 |
| 실제 수정과 같은 곳 | 고친 파일·함수가 실제 수정과 겹치나 | 작업 폴더의 `git diff`와 수정 커밋 비교 |
| 구현 중 테스트 변경 | 구현 단계에서 테스트 파일을 고친 횟수(C는 0이어야 함) | 해시 기록, B는 diff |
| 비용, 턴, 토큰, 시간 | SPEC-003 요약 스크립트 | 결과 JSON, trace |
| 반복 횟수 | 설계 리뷰, 구현·테스트 라운드 | `.tdd/` 앞머리 |

SPEC-003에서 subagent 토큰은 trace에 빠질 수 있다고 적었어요. subagent 비용이 `costUsd`에 들어가는지 1단계에서 확인하고, 들어가지 않으면 비교에서 비용 대신 다른 값을 써요.

### 실행과 사용량
- 수동 실행만 해요(ADR 0004). A와 C는 `with-without`으로, B는 `mode: combined`로 켠 쪽만 돌려요.
- 시범은 케이스 3개 × 2회 × 구성 3개 = 18번이에요. 파이프라인 한 번이 agent 하나보다 3~6배 든다고 보면, 시범 전체가 약 15~30달러어치 구독 사용량이에요. 첫 실행 뒤 다시 계산해요.
- 지금 실행당 비용 상한은 3달러(ADR 0004)라 실제 저장소에서 도는 파이프라인 한 번에는 모자랄 수 있어요(결정 필요 3).
- 모델은 ADR 0004대로 `claude-sonnet-5-5`가 기본이에요. eval의 `--model`이 agent 파일의 `model:`까지 덮는지 1단계에서 확인해요.

### 판단 기준
- **정답률 먼저:** 숨은 테스트 통과율이 두 번 실행 모두에서 A보다 높으면 C를 쓰는 쪽으로 봐요. 케이스가 적어서 한 번만 이긴 것은 흔들림으로 쳐요.
- **같으면 비용:** 정답률이 같고 C가 A의 2배 넘게 들면, C는 기본 workflow가 아니라 어려운 과제에서만 고르는 선택지로 두거나 접어요.
- **B와 C:** 구현 중 테스트 변경, 숨은 테스트 통과율, 비용을 나란히 봐요. 이 비교가 "개발 agent가 테스트도 쓰는 구성"에서 무엇을 바꿀지의 근거가 돼요.
- 결과와 결정은 새 ADR에 남겨요.

## 단계와 완료 기준
| 단계 | 내용 | 완료 기준 |
|---|---|---|
| 0 | 이 spec 확정 | 결정 필요에 답, PR 병합 |
| 1 | 확인 실험: 작은 시험 plugin으로 hook 입력의 agent 구분, plugin agent의 hooks·`model:`와 `--model`의 관계, subagent 비용이 `costUsd`에 들어가는지, `--keep-temp` 작업 폴더 위치, scaffold에서 네트워크로 받기 | 확인한 내용을 이 spec에 적음(수동 실행 1회, 1달러 안팎) |
| 2 | `tdd-pipeline` 구현(C 기본, B 모드), 스크립트 단위 테스트, 직접 쓴 짧은 eval 케이스 1개, ADR 0003 예외 ADR | CI 통과, 켠 쪽 점수 0.75 이상 |
| 3 | 공개 프로젝트 케이스 3개, 숨은 테스트 실행 스크립트와 workflow 단계 | 각 숨은 테스트가 부모 커밋에서 실패, 수정 커밋에서 통과(Claude 없이 확인) |
| 4 | 시범 측정 A/B/C | 측정 기록 표 |
| 5 | 결정 | 새 ADR 채택 |

## 평가
- **Claude 없이:** 스크립트 단위 테스트(해시 비교와 되돌리기, 실패 출력 자르기, hook의 막기 판정, 앞머리 읽기). 케이스 검증(숨은 테스트가 부모 커밋에서 실패하고 수정 커밋에서 통과)도 Claude 없이 CI에서 해요.
- **Claude로:** 1단계 확인 1회, 2단계 PR의 eval(켠 쪽만, 직접 쓴 짧은 케이스), 4단계 시범.

## 결정 필요
1. **구성 B도 잴지:** 추천은 예예요. "개발 agent가 테스트도 쓰는 구성이 효과적인가"가 이 작업을 시작한 질문이라서요.
2. **설계·분석 모델:** opus로 둘지, 전부 sonnet으로 시작할지. 추천은 시범을 전부 sonnet으로 돌려 기준을 잡고, designer만 opus로 바꾼 실행을 한 번 더하는 거예요.
3. **사용량:** 시범 전체 약 15~30달러어치를 써도 될지, 파이프라인 실행에 한해 실행당 상한을 3달러에서 6달러로 올릴지.
4. **측정 위치:** plugin과 케이스를 claude-lab에 둘지(추천, plugin 모양이라 ADR 0005의 claude-lab 쪽 기준에 맞아요), 측정만 별도 실험 저장소에서 할지. 어느 쪽이든 오픈소스 코드는 넣지 않아요.
5. **ADR 0003 예외:** agent, hook, 스크립트를 한 plugin에 두기. 추천은 예, 리뷰 agent는 읽기 전용 유지예요.
6. **케이스 후보 찾기:** 1단계와 같이 후보 커밋을 먼저 찾아 보여 드릴지. 찾는 것은 사용량이 거의 들지 않아요.
