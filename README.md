# claude-lab

집에서 쓰는 Claude Code 플러그인 모음(marketplace)입니다.

## 플러그인
| 이름 | 내용 |
|---|---|
| c-daemon-review | libnl/netlink, GVariant/GDBus 수명, fork/exec 자식 프로세스 리뷰 스킬과 에이전트 |
| c-tooling | C/C++ 파일 수정 뒤 clang-format 자동 실행 hook (`.clang-format`이 있는 프로젝트만) |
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
- `claude-review.yml`: 개인 AWS Bedrock(OIDC)으로 PR 리뷰. `AWS_ROLE_TO_ASSUME` secret, `AWS_REGION`·`BEDROCK_MODEL` variable 필요
- `weekly-digest.yml`: 금요일 주간 요약(선택)
