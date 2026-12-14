# claude-lab

집에서 쓰는 Claude Code 플러그인 모음(marketplace)입니다.

## 플러그인
| 이름 | 내용 |
|---|---|
| c-daemon-review | libnl/netlink, GVariant/GDBus 수명, fork/exec 자식 프로세스 리뷰 스킬과 에이전트 |
| c-tooling | c-format-guard hook: C/C++ 파일 수정 뒤 clang-format(`.clang-format`이 있는 프로젝트만), `git commit` 전 cppcheck. 끄는 법은 [plugins/c-tooling/README.md](plugins/c-tooling/README.md) |
| tech-digest | 커널, netdev, iproute2, Claude Code 소식을 짧게 요약하는 스킬 |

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

## GitHub Actions
- `validate.yml`: PR마다 매니페스트 검증
- `claude-review.yml`: Claude 구독 토큰으로 PR 리뷰, 코멘트의 `@claude` 응답. `CLAUDE_CODE_OAUTH_TOKEN` secret 필요(`claude setup-token`으로 생성)
- `weekly-digest.yml`: 금요일 주간 요약(선택). 같은 secret을 쓰고, `ENABLE_WEEKLY_DIGEST` variable을 `true`로 두면 켜짐
