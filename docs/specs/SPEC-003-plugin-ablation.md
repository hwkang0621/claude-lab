# SPEC-003 plugin 효과 측정: 켠 것과 끈 것 비교

- 상태: 구현됨 (PR #27 병합으로 확정, 측정과 결정은 [ADR 0010](../adr/0010-plugin-ablation-results.md). dev-docs와 grep 비교는 실제로 써 본 뒤에 하기로 해서 남음)
- 날짜: 2026-12-21
- 승인: 2026-12-21 사용자가 초안 작성을 골랐고("SPEC-003 올리기"), 원문 주는 방법(스크립트)과 실행 방법을 정했어요. 판단 기준 수치는 Claude 추천값이고, 1단계 결과를 본 뒤 한 번 다시 맞춰요.
- 관련: [ADR 0004](../adr/0004-plugin-eval-policy.md), `.github/workflows/evals.yml`, `.github/scripts/eval_failed_answers.py`, 계획 문서 "다음 계획 (2026-12-20)"

## 목표
모델이 좋아지면서 skill이나 문서 검색 없이도 비슷한 답이 나올 수 있어요. plugin마다 같은 과제를 plugin을 켠 채로, 끈 채로 돌려 점수, 토큰, 턴을 비교하고, 그 결과로 plugin을 유지할지, 줄일지, 뺄지 정해요.

## 범위
- **포함:** 잴 값과 계산법, 비교용 케이스의 기준, dev-docs와 grep의 비교 방법, 결과 요약 스크립트, 수동 실행 방법과 사용량 상한, 판단 기준, 결과 기록(ADR 0010).
- **제외:**
  - PR마다 도는 eval. 지금처럼 바뀐 plugin만, 켠 쪽만 돌려요(ADR 0004).
  - c-tooling. hook은 결과가 매번 같고 모델 문맥을 쓰지 않아서 잴 것이 없어요.
  - tech-digest. 주간 보고서 workflow의 한 부분이라 형식 eval만 유지해요.
  - 여러 에이전트 비교 실험. 나중에 이 spec의 방법을 별도 저장소에서 그대로 써요(ADR 0005).

## 배경 수치
세션마다 붙는 고정 비용은 작아요. 2026-12-20에 `claude plugin details`(Claude Code 2.1.353)로 잰 상시 토큰은 c-daemon-review 약 240, selinux-tools 약 120, yocto-tools 약 140, tech-digest 약 140, dev-docs 약 130이에요. dev-docs의 MCP 도구 정의는 서버에 `tools/list`를 직접 물어 약 470 토큰(1,876자)이었어요. 여섯 개를 다 켜도 약 1,200 토큰이라, 이 spec은 고정 비용이 아니라 과제 한 번에 드는 비용과 정답률을 재요.

## 인터페이스

### 잴 값
| 값 | 뜻 | 어디서 읽나 |
|---|---|---|
| 점수 | 케이스의 grader 평균. 아래 "형식 grader"는 빼요 | 실행의 `score`, `graders[]`(`name`, `passed`, `weight`, `withOnly`) |
| 토큰 | 실행 한 번의 입력·출력 토큰 합(캐시 읽기 포함) | 결과 JSON에는 없어요. `tracePath`의 trace.jsonl에서 세요 |
| 턴 | 실행 한 번의 assistant 턴 수 | 실행의 `turns` |
| 도구 호출 | 도구별 호출 수 | 실행 기록 |
| 비용 | 실행 한 번의 달러 | 실행의 `costUsd` |

결과 JSON의 구조는 문서에 없어서 2026-12-21 실행(50735047646)의 로그로 확인했어요. 실행 하나는 `cases[i].arms.<with|without>[j]`이고 필드는 `costUsd`, `durationSeconds`, `error`, `graders`, `judgeCostUsd`, `passed`, `score`, `skippedPaidGraders`, `startedAt`, `tracePath`, `turns`예요. 토큰은 trace에서 세서 캐시 읽기가 들어가므로, 실제 사용량은 비용으로 같이 봐요. subagent가 쓴 토큰은 trace에 빠질 수 있어요.

### 형식 grader
skill이 정한 출력 형식을 보는 grader(예: c-daemon-review의 verdict 줄)와 skill이 불렸는지 보는 grader(`tool_used: Skill`)는 끈 쪽이 맞힐 수 없어서 차이를 부풀려요. 이런 grader는 비교 점수에서 빼고 "plugin이 불렸나"만 따로 보여 줘요. `claude plugin eval --help`에 따르면 `with-without`에서는 with-only로 표시된 grader가 점수 대신 "plugin이 불렸나" 지표가 되고, `tool_used: Skill`은 따로 표시하지 않아도 여기에 들어가요. verdict 줄 같은 형식 grader를 with-only로 표시하는 방법은 1단계에서 확인해요.

### 비교용 케이스
- 기존 케이스는 회귀 확인용으로 그대로 두고 비교에도 같이 돌려요.
- plugin마다 끈 쪽이 일반 지식만으로는 맞히기 어려운 케이스를 1~2개 더해요. tag는 `ablation`이에요.
  - **c-daemon-review:** 한 함수에 해제 누락 둘과 정상 경로 하나가 섞여 있어, 체크리스트를 따라가야 빠짐없이 찾는 코드.
  - **selinux-tools:** 여러 거부가 섞인 긴 audit 로그. 파서 스크립트로 묶어야 원인이 하나로 모여요.
  - **yocto-tools:** 수백 줄 bitbake 로그 속 진짜 원인 한 줄. 로그 스캔 스크립트가 있어야 빨리 찾아요.
  - **dev-docs:** 아래 "dev-docs와 grep".
- 픽스처는 지금처럼 직접 쓴 짧은 일반 예제만 써요(CLAUDE.md).

### dev-docs와 grep
지금 dev-docs 케이스는 색인에만 있는 가상의 라이브러리를 물어서, 끈 쪽은 원문을 볼 방법이 없어요. 도구를 부르는지 보기에는 맞지만 비교로는 공정하지 않아요. 비교용 케이스는 두 쪽 모두 같은 원문을 작업 폴더에 두고, 켠 쪽은 devdocs 도구를, 끈 쪽은 Read와 Grep을 써요. 같은 답에 이르는 토큰과 턴을 비교해요.

픽스처는 작아서 grep에 유리해요. 실제 규모는 libnl 3.9.0 색인으로 사용자 머신에서 한 번 손으로 봐요(10개 질문, 켠 것과 끈 것 각 1회).

### 실행
- `evals.yml` 수동 실행에 입력 세 개를 더해요. `case_tag`(예: `ablation`, 비우면 전부), `runs`(비우면 케이스에 적힌 횟수, 1~6), `exclude_graders`(비교 점수에서 뺄 형식 grader 이름, 공백으로 구분, 예: `verdict`). `ablation`은 `with-without`을 골라요.
- 요약 스크립트 `.github/scripts/eval_ablation_summary.py`가 결과 JSON과 실행 기록을 읽어 케이스·arm별 표를 Actions 요약과 로그에 Markdown으로 써요. 표 아래에 판단 기준에 따른 참고 판단(유지 후보, 경계, 축소 후보, 차이 없음)을 한 줄 붙이고, 결정은 ADR에서 해요(이번 결과는 ADR 0010). 표준 라이브러리만 쓰고 `python3 -I`로 돌려요.
- 결과 JSON의 구조는 문서에 없어서, 스크립트는 알려진 이름(camelCase와 snake_case)을 차례로 찾고, 토큰·턴·도구 호출이 없으면 실행 기록(trace.jsonl)에서 세요. `--fields`로 첫 실행의 필드 목록을 로그에 남겨서, 다음 실제 실행에서 구조를 확인해요.
- 단위 테스트는 `.github/scripts/tests/`에 두고 `validate.yml`이 PR마다 돌려요.
- 사용량: 수동 실행만, 하루에 plugin 하나, 케이스당 2회, 실행당 상한 3달러, 모델 `claude-sonnet-5-5`(ADR 0004와 같아요).

### 결과 표 모양
| 케이스 | arm | 점수 | 토큰 | 턴 | 도구 호출 | 비용 |
|---|---|---|---|---|---|---|
| netlink-leak-on-error | 켬 | 1.00 | … | … | … | … |
| netlink-leak-on-error | 끔 | 0.67 | … | … | … | … |

표 아래에 plugin 전체의 점수 차이와 토큰·턴 변화율을 한 줄로 적어요.

## 단계와 완료 기준
| 단계 | 내용 | 완료 기준 |
|---|---|---|
| 0 | 이 spec 확정 | PR #27 병합 |
| 1 | 결과 JSON 확인: c-daemon-review를 `with-without`, 케이스당 1회로 수동 실행 | 토큰·턴 필드와 with-only 표시 방법을 이 spec에 적음 |
| 2 | 요약 스크립트, workflow 입력, 테스트(PR 하나, 작업마다 commit) | CI 통과, 병합 뒤 수동 실행 한 번에서 표가 나오고 토큰·턴 칸이 채워짐 |
| 3 | plugin별 비교용 케이스(plugin 하나에 PR 하나, `version` 올림) | 각 케이스가 켠 쪽에서 0.75 이상. selinux-tools의 `boot-log-mixed`만 만들고 멈춤(ADR 0010) |
| 4 | c-daemon-review, selinux-tools, yocto-tools 측정(dev-docs는 실제로 써 본 뒤) | 측정 기록 표(2026-12-21) |
| 5 | plugin별 결정 | [ADR 0010](../adr/0010-plugin-ablation-results.md) 채택 |

## 판단 기준
점수를 먼저 보고, 토큰과 턴은 그다음에 봐요. 맞는 답이 더 중요하고, 토큰은 점수가 같을 때만 의미가 있어요.

- **흔들림 먼저:** 같은 arm의 두 실행 사이 차이를 흔들림으로 같이 적어요. 켠 것과 끈 것의 차이가 흔들림보다 작으면 수치와 상관없이 "차이 없음"이에요.
- **유지:** 점수가 0.10 이상 오르거나, 같은 점수에서 토큰이나 턴이 15% 이상 줄어요. 케이스마다 grader가 보통 4~5개라 0.10은 grader 하나쯤을 더 맞히는 차이예요.
- **축소:** 위에 못 미치지만 나만의 체크리스트 항목이나 출력 형식이 있어요. 그 부분만 남기고 일반 설명은 빼요. 점수 이득 없이 토큰이 20% 넘게 늘어도 축소해요.
- **삭제:** 차이도 없고 나만의 내용도 없어요.
- **경계:** 점수 차이 0.05~0.10, 또는 토큰·턴 변화 10~15%면 그 plugin만 케이스당 4회로 다시 돌린 뒤 정해요.
- 이 수치는 추천값이에요. 1단계에서 실제 흔들림을 본 뒤 한 번 다시 맞춰요.

## 평가
- **Claude 없이:** 요약 스크립트를 줄인 결과 JSON 픽스처로 단위 테스트해요.
- **Claude로:** 1단계 한 번, 4단계 네 번, 경계에 걸린 plugin 재실행. 실행마다 비용 상한 3달러라 전체 상한은 약 15달러예요.

## 1단계 결과(2026-12-21)
GitHub Actions 실행 50720664848, c-daemon-review, `with-without`, 4케이스 × 2회 × 2 arm, 223초, 0.77달러.

| 케이스 | 켬 | 끔 | 차이 | 실행당 비용(켬 / 끔) |
|---|---|---|---|---|
| child-process-dnsmasq | 1.00 | 1.00 | 0.00 | 0.10·0.09 / 0.06·0.06달러 |
| gvariant-floating-unref | 1.00 | 1.00 | 0.00 | 0.05·0.04 / 0.05·0.04달러 |
| netlink-leak-on-error | 1.00 | 0.75 | +0.25 | 0.05·0.04 / 0.04·0.05달러 |
| no-trigger-shell-question | 1.00 | 1.00 | 0.00 | 0.02·0.02 / 0.03·0.02달러 |

- netlink-leak-on-error에서 끈 쪽이 놓친 것은 skill의 verdict 줄을 보는 형식 grader 하나뿐이에요. 실제 버그 세 개는 끈 쪽도 두 번 다 찾았어요. 형식 grader를 빼면 네 케이스 모두 차이가 0이에요.
- subagent를 쓰는 child-process-dnsmasq는 켠 쪽 비용이 약 60% 더 들었어요.
- `tool_used` grader(Skill, Agent)는 따로 표시하지 않아도 `[with-only, not scored]`로 빠졌어요.
- 실행 로그에는 점수와 비용만 나오고 토큰·턴은 없어요. 결과 JSON(artifact)은 이 작업 환경에서 내려받지 못해서 필드 이름은 아직 몰라요. 2단계 요약 스크립트가 Actions 안에서 JSON을 읽어 토큰·턴을 표로 쓰게 해서 확인해요.
- 형식 grader를 with-only로 표시하는 앞머리 키는 `arm: with-only`예요(다른 값은 `both`). 2026-12-21 잘못된 값을 넣어 보니 CLI가 "Expected 'with-only' | 'both'"로 거절해서 확인했어요. 스크립트 실행을 보는 grader(selinux-tools의 parser-ran 등)와 출력 형식 grader에 붙여요. 붙이기 전까지는 요약 스크립트의 `exclude_graders`로 빼요.
- 해석: 지금 케이스는 교과서적인 버그라 모델 혼자서도 다 찾아요. c-daemon-review의 결론은 3단계 비교용 케이스를 더한 뒤 내려요.

## 측정 기록
지금 케이스(짧은 로그·코드가 프롬프트 안에 있음)로 잰 결과예요. 스크립트 실행 grader와 형식 grader는 비교 점수에서 뺐어요.

| 날짜 | plugin | 실행 | 점수(켬 / 끔) | 토큰 | 턴 | 비용(켬 / 끔, 케이스 평균) | 참고 판단 |
|---|---|---|---|---|---|---|---|
| 2026-12-21 | c-daemon-review | 50735047646 | 1.00 / 1.00 | +134% | +100% | $0.06 / $0.04 | 축소 후보 |
| 2026-12-21 | selinux-tools | 50736339850 | 1.00 / 1.00 | +182% | +225% | $0.07 / $0.05 | 축소 후보 |
| 2026-12-21 | yocto-tools | 50736789934 | 1.00 / 1.00 | +171% | +245% | $0.07 / $0.05 | 축소 후보 |
| 2026-12-21 | selinux-tools (`boot-log-mixed`, 어려운 케이스) | 50750481831 | 1.00 / 1.00 | +230% | +300% | $0.14 / $0.10 | 축소 후보 |
| 2026-12-21 | selinux-tools 0.2.0 (`boot-log-mixed`) | 50756057015 | 1.00 / 1.00 | +275% | +300% | $0.15 / $0.11 | 축소 후보 |

세 plugin 모두 끈 쪽도 같은 답을 냈고, selinux-tools의 어려운 케이스에서도 끈 쪽이 세 문제를 모두 찾았어요. selinux-tools는 설명을 줄이고 컴파일 검증을 더했지만([ADR 0009](../adr/0009-selinux-tools-verify-not-explain.md)) 토큰 차이는 그대로였어요. 비용은 skill 길이보다 턴 수에서 나와요. plugin별 결정은 [ADR 0010](../adr/0010-plugin-ablation-results.md)에 있어요. 만든 케이스로 하는 측정은 여기서 멈추고, 다음은 실제 큰 로그가 생겼을 때 재요.

## 정한 것
1. **끈 쪽에 원문 주기:** 케이스의 `scaffold_script`로 작업 폴더에 원문을 복사해요. `--scaffold`는 직접 쓴 케이스가 있는 plugin에만 켜요(2026-12-21 사용자 결정).
2. **실행:** workflow는 소유자만 시작할 수 있어요(ADR 0002). Actions 탭의 plugin-evals에서 Run workflow로 plugin과 `with-without`을 골라 시작하거나, 소유자 권한으로 API를 불러 시작해요.
3. **1단계 실행:** 2026-12-21 c-daemon-review를 `with-without`으로 한 번 돌려 결과 JSON의 토큰·턴 필드와 with-only 표시 방법을 확인해요(사용자가 맡김).

## 결정 필요
- 판단 기준 수치를 1단계 흔들림을 본 뒤 그대로 둘지 고칠지.
