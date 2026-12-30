# claude-lab 문서

이 폴더는 무엇을 왜 만드는지 남기는 곳이에요. 코드보다 먼저 쓰고, 결정이 바뀌면 같이 고쳐요.

| 폴더 | 담는 것 | 언제 쓰나 |
|---|---|---|
| [`specs/`](specs/) | 만들 것의 범위, 인터페이스, 완료 기준 | 새 plugin이나 MCP 서버처럼 설계가 필요한 일을 시작하기 전 |
| [`adr/`](adr/) | 한 번 내린 결정과 그 이유(Architecture Decision Record) | 되돌리기 번거로운 선택을 했을 때 |

## 상태 값
- **spec:** `초안` → `확정`(사용자가 승인) → `구현됨` / `보류`
- **ADR:** `제안` → `채택` / `기각` / `대체됨(ADR-NNNN)`

결정한 사람을 적어 둬요. "사용자 결정"은 사용자가 직접 고른 것이고, "Claude 제안, PR 병합으로 채택"은 Claude가 제안하고 사용자가 해당 PR을 병합해 받아들인 것이에요. 아직 아무도 승인하지 않은 것은 `제안`이나 `초안`으로 둬요.

## 목록
### Specs
- [SPEC-001 dev-docs: 로컬 개발 문서 검색 MCP 서버](specs/SPEC-001-dev-docs-mcp.md) (보류, 1단계까지 만들었다가 내림, ADR 0014)
- [SPEC-002 claude-review: 부를 때 하는 PR 리뷰](specs/SPEC-002-claude-pr-review.md) (구현됨, 결정은 ADR 0008·0024·0025)
- [SPEC-003 plugin 효과 측정: 켠 것과 끈 것 비교](specs/SPEC-003-plugin-ablation.md) (구현됨, 결정은 ADR 0010, dev-docs와 grep 비교는 ADR 0014, 큰 로그 비교는 ADR 0015)
- [SPEC-004 tdd-pipeline: 역할을 나눈 agent로 설계, 테스트, 구현, 리뷰까지](specs/SPEC-004-tdd-pipeline.md) (구현됨, 결정은 ADR 0012·0013·0021·0023)
- [SPEC-005 net-state: 보드의 네트워크 상태를 읽기만 하는 도구](specs/SPEC-005-net-state.md) (확정, 4단계까지 구현)
- [SPEC-006 review-talk: 다른 모델과 묻고 답하는 리뷰가 오류를 더 잡는지 재기](specs/SPEC-006-review-talk.md) (구현됨, 결정은 ADR 0018)
- [SPEC-007 design-talk: 설계에서 다른 모델과 대화하면 빠진 조건을 더 채우는지 재기](specs/SPEC-007-design-talk.md) (구현됨, 결정은 ADR 0019)
- [SPEC-008 net-diff: 빈 network namespace에서 네트워크 설정의 전후를 비교하는 도구](specs/SPEC-008-net-diff.md) (보류, 1단계에서 재고 만들지 않기로 함, ADR 0020)

### ADR
- [0001 GitHub Actions는 Claude 구독 토큰으로 돌린다](adr/0001-subscription-token-for-actions.md) (채택)
- [0002 Claude 워크플로는 저장소 소유자만 시작한다](adr/0002-owner-only-claude-workflows.md) (채택)
- [0003 리뷰 plugin은 읽기 전용, 스크립트를 돌리는 도구는 별도 plugin](adr/0003-read-only-review-vs-script-plugins.md) (채택)
- [0004 plugin eval 정책](adr/0004-plugin-eval-policy.md) (채택)
- [0005 RAG·MCP와 오케스트레이션 작업을 어디에 둘지](adr/0005-repo-placement-rag-orchestration.md) (채택)
- [0006 주간 기술 요약은 tech-research 저장소에서 만든다](adr/0006-weekly-digest-in-tech-research.md) (채택)
- [0007 MCP 서버는 공식 Python SDK를 PEP 723으로 선언하고 `uv run --script`로 띄운다](adr/0007-mcp-server-uv-script.md) (채택)
- [0008 자동 PR 리뷰는 git으로 diff 전체를 읽고, 무엇을 읽었는지 매번 남긴다](adr/0008-review-reads-whole-diff.md) (채택)
- [0009 selinux-tools는 설명을 줄이고, 제안한 정책을 컴파일로 검증한다](adr/0009-selinux-tools-verify-not-explain.md) (대체됨, ADR 0015)
- [0010 켠 것과 끈 것 비교 결과에 따라 c-daemon-review를 내리고 나머지는 유지한다](adr/0010-plugin-ablation-results.md) (채택)
- [0011 tdd-pipeline은 agent, hook, 스크립트를 한 plugin에 둔다 (ADR 0003 예외)](adr/0011-tdd-pipeline-one-plugin.md) (채택)
- [0012 tdd-pipeline 측정 결과: 작은 버그는 agent 하나, TDD가 필요하면 agent 하나에 테스트 잠금](adr/0012-tdd-pipeline-measurement-results.md) (채택)
- [0013 마지막 독립 리뷰는 기본이 아니라 틀리면 비싼 변경에 고르는 선택지로 둔다](adr/0013-tdd-pipeline-final-review.md) (채택)
- [0014 dev-docs를 내리고 개발 문서는 grep으로 확인한다](adr/0014-dev-docs-vs-grep.md) (채택)
- [0015 selinux-tools와 yocto-tools를 내리고 로그는 기본 도구로 본다](adr/0015-large-log-parsers.md) (채택)
- [0016 net-verify의 보드 스크립트는 `sh`로 쓰고, 나머지는 Python으로 쓴다 (ADR 0003 예외)](adr/0016-net-verify-board-script-in-sh.md) (채택)
- [0017 여러 모델 협업의 첫 실험은 claude-lab에서 한다 (ADR 0005 예외)](adr/0017-review-talk-in-claude-lab.md) (채택)
- [0018 마지막 리뷰에 다른 모델을 더하는 선택지를 두고, 두 리뷰는 대화 없이 하나로 합친다](adr/0018-other-model-review-option.md) (채택)
- [0019 설계 단계에도 두 모델의 대화는 넣지 않는다](adr/0019-no-agent-talk-in-design.md) (채택)
- [0020 네트워크 설정의 전후를 비교하는 도구는 만들지 않고, `CLAUDE.md` 한 줄로 직접 확인하게 한다](adr/0020-no-net-diff-tool.md) (채택)
- [0021 tdd-pipeline의 설계 agent와 설계 리뷰 agent는 opus로 돌린다](adr/0021-tdd-pipeline-opus-design-agents.md) (채택)
- [0022 c-tooling은 방금 고친 줄만 clang-format으로 정리한다](adr/0022-c-tooling-format-changed-lines.md) (채택)
- [0023 tdd-pipeline은 spec이 바뀌었을 때 사용자 확인을 받는 단계를 선택 사항으로 둔다](adr/0023-tdd-pipeline-confirm-spec.md) (채택)
- [0024 자동 PR 리뷰는 더 깊게 읽고 의심도 적으며, 리뷰를 남기지 못하면 실패한다](adr/0024-review-effort-and-visible-failure.md) (채택)
- [0025 PR 리뷰는 자동으로 돌리지 않고, 부를 때만 한다](adr/0025-review-on-request.md) (채택)

새 ADR은 [`adr/0000-template.md`](adr/0000-template.md)를, 새 spec은 [`specs/0000-template.md`](specs/0000-template.md)를 복사해서 번호를 이어 붙여요.
