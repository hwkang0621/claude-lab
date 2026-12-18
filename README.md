# claude-lab

임베디드 Linux C/C++ 개발에 두루 쓰려고 직접 만들어 쓰는 Claude Code 플러그인 모음(marketplace)입니다.

> **English:** A personal Claude Code plugin marketplace I build and use for embedded Linux C/C++ development:
> review skills for network daemons (libnl/netlink, GDBus/GVariant, child processes), C/C++ formatting hooks,
> SELinux and Yocto/BitBake helpers, a local developer-docs search server, and a tech news digest.
> Install with `claude plugin marketplace add hwkang0621/claude-lab`. The docs are mostly in Korean.

## 플러그인
| 이름 | 내용 |
|---|---|
| c-daemon-review | libnl/netlink, GVariant/GDBus 수명, fork/exec 자식 프로세스 리뷰 스킬과 에이전트 |
| c-tooling | c-format-guard hook: C/C++ 파일 수정 뒤 clang-format(`.clang-format`이 있는 프로젝트만), `git commit` 전 cppcheck. 끄는 법은 [plugins/c-tooling/README.md](plugins/c-tooling/README.md) |
| tech-digest | 커널, netdev, iproute2·tc, nftables, eBPF, 셀룰러 데이터 경로, Claude Code·AI 에이전트 소식을 짧게 요약하는 스킬 |
| selinux-tools | `selinux-avc-explain` 스킬: AVC 거부 로그를 파싱 스크립트로 정리하고, 원인과 가장 작은 수정(재라벨, boolean, 포트, 최소 규칙)을 제안 |
| dev-docs | 로컬에 받아 둔 개발 문서(man 페이지, 커널 networking 문서, libnl, GLib/GIO)를 BM25로 검색하는 MCP 서버와 `dev-docs-lookup` 스킬. uv 필요, 설치는 [plugins/dev-docs/README.md](plugins/dev-docs/README.md) |
| yocto-tools | `bitbake-helper` 스킬: Yocto/BitBake 빌드가 실패하거나 설정이 먹지 않는 이유를 로그 스캐너로 찾고 가장 작은 수정을 제안 |

## 문서
설계와 결정 기록은 [docs/](docs/README.md)에 있습니다. 새 플러그인이나 서버는 [docs/specs/](docs/specs/)에 spec을 먼저 쓰고, 굳어진 결정은 [docs/adr/](docs/adr/)에 남깁니다.

## 설치
```
claude plugin marketplace add hwkang0621/claude-lab
claude plugin install c-daemon-review@hwkang-claude-lab
```

## 검증
```
claude plugin validate . --strict
for p in plugins/*/; do claude plugin validate "$p" --strict; done
```

## 평가(eval)
`c-daemon-review`, `dev-docs`, `selinux-tools`, `tech-digest`, `yocto-tools`에는 `evals/` 폴더가 있습니다. 케이스 하나는 `evals/<case>/prompt.md`(Claude에게 보낼 요청과 턴 제한)와 `graders/*.md`(정규식이나 도구 호출로 채점)로 되어 있고, `claude plugin eval`로 돌립니다.
```
cd plugins/c-daemon-review
claude plugin eval . --ablation none --runs 1   # 빠르게 한 번
claude plugin eval .                            # 플러그인 없이 돌린 결과와 비교(Δ)
```
실행마다 실제 Claude 호출이라 구독 사용량이 듭니다. 셸이 필요한 플러그인은 `evals/.allow-tools`에 도구를 적어 두면 CI가 `--allow-tools`로 넘기고 샌드박스(bubblewrap, socat)를 준비합니다. MCP 서버가 있는 플러그인은 `evals/.real-servers`가 있으면 CI가 `--allow-real-servers`로 실제 서버를 띄우고, 그 전에 `evals/setup.sh`를 실행합니다. 결과는 `evals/results/`에 생기고 git에는 올라가지 않습니다.

## GitHub Actions
- `validate.yml`: PR마다 매니페스트 검증, `plugins/*/tests/test_*.py` 단위 테스트 실행(MCP 서버 테스트용으로 uv 설치)
- `evals.yml`: PR에서 바뀐 플러그인의 eval만 실행(워크플로만 바뀐 PR은 아무것도 돌리지 않으니 수동 실행으로 확인, 플러그인을 켠 쪽만, 케이스당 2회, 점수 0.75 미만이면 실패). Actions 탭에서 수동 실행하면 플러그인을 고르고 플러그인 없는 비교도 돌릴 수 있음. `CLAUDE_CODE_OAUTH_TOKEN` secret을 쓰고 소유자 PR에서만 돌아감
- `claude-review.yml`: Claude 구독 토큰으로 PR 리뷰, 코멘트의 `@claude` 응답. `CLAUDE_CODE_OAUTH_TOKEN` secret 필요(`claude setup-token`으로 생성)

주간 기술 요약 보고서와 그 workflow는 비공개 저장소 `tech-research`로 옮겼습니다([ADR 0006](docs/adr/0006-weekly-digest-in-tech-research.md)). 그 저장소가 이 marketplace의 `tech-digest` plugin을 설치해서 씁니다.
