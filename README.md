# claude-lab

임베디드 Linux C/C++ 개발에 두루 쓰려고 직접 만들어 쓰는 Claude Code 플러그인 모음(marketplace)입니다.

> **English:** A personal Claude Code plugin marketplace I build and use for embedded Linux C/C++ development:
> C/C++ formatting hooks, a test-first fix workflow, a tech news digest, and read-only network state from a board over adb.
> Install with `claude plugin marketplace add hwkang0621/claude-lab`. The docs are mostly in Korean.

## 플러그인
| 이름 | 내용 |
|---|---|
| c-tooling | c-format-guard hook: C/C++ 파일을 고치면 바뀐 줄만 clang-format(`.clang-format`이 있는 프로젝트만), `git commit` 전 cppcheck. 끄는 법은 [plugins/c-tooling/README.md](plugins/c-tooling/README.md) |
| tech-digest | 커널, netdev, iproute2·tc, nftables, eBPF, 셀룰러 데이터 경로, Claude Code·AI 에이전트 소식을 짧게 요약하는 스킬 |
| tdd-pipeline | C/C++ 버그 수정과 작은 기능을 테스트부터 쓰고 고치는 스킬. 새 테스트가 고치기 전 코드에서 실패하는지 스크립트로 확인하고, 고치는 동안 hook으로 테스트를 잠금. 기본은 agent 하나(`single`)이고 마지막 독립 리뷰(`reviewed`)나 역할을 나눈 agent는 골라서 씀. `reviewed`에는 opencode의 다른 모델을 더해 두 리뷰를 하나로 합칠 수 있음. spec이 바뀌면 테스트를 쓰기 전에 확인받는 단계도 켤 수 있음. 언제 무엇을 쓰는지는 [plugins/tdd-pipeline/README.md](plugins/tdd-pipeline/README.md) |
| net-verify | net-state: adb로 붙은 임베디드 보드의 라우팅, 정책 규칙, 방화벽, tc, rmnet, clat 상태를 Claude가 읽기만 하게 하는 도구. 보드가 붙은 PC의 작은 프로그램(gate)이 정해진 이름만 통과시킴. 켜는 법은 [plugins/net-verify/README.md](plugins/net-verify/README.md) |

네트워크 데몬 리뷰 plugin `c-daemon-review`는 plugin 없이도 같은 결과가 나와서 2026-12-21에 내렸습니다([ADR 0010](docs/adr/0010-plugin-ablation-results.md)). 개발 문서 검색 plugin `dev-docs`는 grep이 같은 답을 더 싸게 찾아서 2026-12-22에 내렸습니다([ADR 0014](docs/adr/0014-dev-docs-vs-grep.md)). 문서는 원문을 받아 두고 `CLAUDE.md`에 위치를 한 줄 적어 grep으로 확인합니다. 로그를 정리하는 plugin `selinux-tools`와 `yocto-tools`는 11만 줄까지 되는 큰 로그에서도 plugin 없이 같은 답이 나와서 2026-12-22에 내렸습니다([ADR 0015](docs/adr/0015-large-log-parsers.md)).

## 문서
설계와 결정 기록은 [docs/](docs/README.md)에 있습니다. 새 플러그인이나 서버는 [docs/specs/](docs/specs/)에 spec을 먼저 쓰고, 굳어진 결정은 [docs/adr/](docs/adr/)에 남깁니다.

## 설치
```
claude plugin marketplace add hwkang0621/claude-lab
claude plugin install tdd-pipeline@hwkang-claude-lab
```

## 검증
```
claude plugin validate . --strict
for p in plugins/*/; do claude plugin validate "$p" --strict; done
```

## 평가(eval)
`tech-digest`에는 `evals/` 폴더가 있습니다. 케이스 하나는 `evals/<case>/prompt.md`(Claude에게 보낼 요청과 턴 제한)와 `graders/*.md`(정규식이나 도구 호출로 채점)로 되어 있고, `claude plugin eval`로 돌립니다.
```
cd plugins/tech-digest
claude plugin eval . --ablation none --runs 1   # 빠르게 한 번
claude plugin eval .                            # 플러그인 없이 돌린 결과와 비교(Δ)
```
실행마다 실제 Claude 호출이라 구독 사용량이 듭니다. 셸이 필요한 플러그인은 `evals/.allow-tools`에 도구를 적어 두면 CI가 `--allow-tools`로 넘기고 샌드박스(bubblewrap, socat)를 준비합니다. MCP 서버가 있는 플러그인은 `evals/.real-servers`가 있으면 CI가 `--allow-real-servers`로 실제 서버를 띄우고, 그 전에 `evals/setup.sh`를 실행합니다. 결과는 `evals/results/`에 생기고 git에는 올라가지 않습니다.

`tdd-pipeline`은 eval 샌드박스에서 빌드를 할 수 없어 `evals/` 대신 `cases/`를 둡니다. 케이스마다 실행에는 보여 주지 않는 숨은 테스트가 있고, 아래 `tdd-pipeline-run.yml`로 돌립니다.

## GitHub Actions
- `validate.yml`: PR마다 매니페스트 검증, `plugins/*/tests/test_*.py`와 `.github/scripts/tests/test_*.py` 단위 테스트 실행
- `evals.yml`: PR에서 바뀐 플러그인의 eval만 실행(워크플로만 바뀐 PR은 아무것도 돌리지 않으니 수동 실행으로 확인, 플러그인을 켠 쪽만, 케이스당 2회, 점수 0.75 미만이면 실패). Actions 탭에서 수동 실행하면 플러그인을 고르고 플러그인 없는 비교도 돌릴 수 있음. `CLAUDE_CODE_OAUTH_TOKEN` secret을 쓰고 소유자 PR에서만 돌아감
- `tdd-pipeline-run.yml`: `tdd-pipeline`이나 이 실행 스크립트가 바뀐 PR에서 숨은 테스트가 수정 전 커밋에서 실패하고 수정 뒤 통과하는지 확인(Claude 없이). Actions 탭에서 케이스와 구성을 골라 수동 실행하면 `claude -p`로 실제로 한 번 돌림. 실제 실행은 `CLAUDE_CODE_OAUTH_TOKEN` secret을 쓰고 소유자만 시작할 수 있음
- `net-verify-test.yml`: `net-verify`가 바뀐 PR에서 network namespace 안에 진짜 `adbd`를 띄워 보드 대신 시험하고, Windows에서도 gate를 시험(Claude 없이)
- `claude-review.yml`: Claude 구독 토큰으로, PR에 `@claude 리뷰`라고 댓글을 달면 PR 전체를 리뷰하고 다른 `@claude` 댓글에는 답함. `CLAUDE_CODE_OAUTH_TOKEN` secret 필요(`claude setup-token`으로 생성)
- `review-talk.yml`: SPEC-006 측정용(다른 모델 리뷰 비교·합치기). 수동 실행(`workflow_dispatch`)이나 PR 라벨로 시작하고 소유자만 돌릴 수 있으며 `CLAUDE_CODE_OAUTH_TOKEN` secret을 씀. 재료 artifact가 없어지는 2027-03-24까지 재측정용으로 유지([ADR 0018](docs/adr/0018-other-model-review-option.md))
- `design-talk.yml`: SPEC-007 측정용(설계 단계 두 모델 비교·대화). 수동 실행이나 PR 라벨로 시작하고 소유자만 돌릴 수 있으며 `CLAUDE_CODE_OAUTH_TOKEN` secret을 씀. 재료 artifact가 없어지는 2027-03-24까지 재측정용으로 유지([ADR 0019](docs/adr/0019-no-agent-talk-in-design.md))

주간 기술 요약 보고서와 그 workflow는 비공개 저장소 `tech-research`로 옮겼습니다([ADR 0006](docs/adr/0006-weekly-digest-in-tech-research.md)). 그 저장소가 이 marketplace의 `tech-digest` plugin을 설치해서 씁니다.
