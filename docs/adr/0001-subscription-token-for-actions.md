# 0001 GitHub Actions는 Claude 구독 토큰으로 돌린다

- 상태: 채택
- 날짜: 2026-12-12
- 결정한 사람: 사용자 결정 (개인 AWS 계정이 없음)
- 관련: PR #1(커밋 b14d4f2), `.github/workflows/claude-review.yml`, `evals.yml`, `weekly-digest.yml`

## 배경
처음 뼈대는 `anthropics/claude-code-action`을 Bedrock + GitHub OIDC로 돌리게 짰어요. 개인용 저장소인데 개인 AWS 계정이 없어서 Bedrock 설정을 넣을 수 없었어요.

## 결정
Claude 워크플로는 저장소 secret `CLAUDE_CODE_OAUTH_TOKEN`(`claude setup-token`으로 만든 구독 토큰)으로 돌려요. Bedrock·AWS 단계는 뺐어요. 각 워크플로는 첫 단계에서 secret이 있는지만 확인하고, 없으면 건너뛰어요(값은 출력하지 않아요).

## 고려한 대안
- **Bedrock + OIDC:** AWS 계정과 IAM 역할이 필요해서 제외.
- **`ANTHROPIC_API_KEY`:** 쓴 만큼 따로 과금돼서, 이미 있는 구독을 쓰는 쪽을 골랐어요.
- **자동 리뷰 빼기:** 리뷰 파이프라인을 직접 써 보는 것도 목표라 유지했어요.

## 결과
- 리뷰, eval, 주간 보고서가 구독 사용량을 같이 써요. 그래서 eval은 비용 상한을 두고 바뀐 plugin만 돌려요([0004](0004-plugin-eval-policy.md)).
- 토큰이 저장소에 있으니 남이 워크플로를 시작하지 못하게 막아야 해요([0002](0002-owner-only-claude-workflows.md)).
- 로컬 Claude Code에서 쓰는 Bedrock 설정과는 완전히 분리돼요. plugin 설치는 어느 쪽 인증으로 Claude Code를 쓰든 같아요.
