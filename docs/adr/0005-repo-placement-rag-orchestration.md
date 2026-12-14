# 0005 RAG·MCP와 오케스트레이션 작업을 어디에 둘지

- 상태: 제안
- 날짜: 2026-12-14
- 결정한 사람: 미정 (Claude 제안, 사용자 검토 대기)
- 관련: [SPEC-001](../specs/SPEC-001-dev-docs-mcp.md), 계획 문서 "claude-lab에 둘 것과 따로 할 것"

## 배경
다음 작업은 두 갈래예요.
1. 로컬 개발 문서를 검색하는 RAG를 MCP 서버로 만들어 Claude Code에 붙이기(BM25 → 임베딩 → hybrid).
2. 여러 에이전트를 나눠 돌리는 오케스트레이션: Claude Code subagent와 Agent teams, Orca(stablyai/orca, 사용자가 지목한 앱) 같은 여러 인스턴스 관리 앱, opencode와 skill 공유, 나중에 A2A.

claude-lab은 지금 "설치해서 쓰는 plugin marketplace"이고, 스크립트는 표준 라이브러리만 쓰며, CI는 PR마다 돌아요. 새 작업이 이 성격에 맞는지 정해야 해요.

## 판단 기준
| 기준 | claude-lab에 맞는 경우 | 따로 두는 게 맞는 경우 |
|---|---|---|
| 배포 형태 | plugin으로 설치해서 쓰는 것(skill, agent, hook, `.mcp.json`) | 앱, 실험 하네스, 독립 서비스 |
| 언어·의존성 | 표준 라이브러리, 또는 `uv`가 실행할 때 받는 가벼운 의존성 | ML 모델, 큰 패키지, 빌드 단계 |
| CI 비용 | PR마다 몇 분, eval 몇 달러 이하 | 실제 다중 에이전트 실행처럼 한 번에 수십 달러·수십 분 |
| 공개 안전성 | 일반 예제와 공개 문서 기준만 | 개인 문서, 실행 로그, 색인 데이터 |
| 출시 주기 | plugin `version`을 올려 배포 | 자체 릴리스, 패키지 배포 |

## 결정(제안)
- **claude-lab에 둔다:** `dev-docs` plugin(MCP 서버 1단계 BM25, 표준 라이브러리 검색 코어 + MCP SDK), 리뷰 skill과의 연결, 오케스트레이션 중 plugin 모양인 것(병렬 리뷰 오케스트레이터 skill·agent, opencode와 공유할 AGENTS.md), Orca 설정 메모(`docs/`).
- **git 밖에 둔다:** 문서 코퍼스와 색인. 각 머신의 `~/.cache/claude-lab/dev-docs/`에서 만들고 저장소에는 직접 쓴 작은 테스트 픽스처만 넣어요.
- **별도 저장소로 시작한다:** 오케스트레이션 비교 실험(subagent vs Agent teams vs Orca 다중 인스턴스 vs opencode 병행)과 A2A 시제품. 가칭 `agent-orchestration-lab`, 비공개.
- **나중에 옮길 조건:** `dev-docs`의 임베딩 단계가 무거운 의존성(모델 파일, ONNX 런타임 등)을 CI에 끌어오거나 자체 릴리스가 필요해지면, 서버를 별도 저장소로 빼고 claude-lab의 plugin은 `.mcp.json`으로 그 서버를 실행만 해요.

## 고려한 대안
- **전부 claude-lab:** 관리할 곳은 하나지만, 실험 로그와 무거운 의존성이 plugin 저장소의 CI와 공개 점검을 무겁게 만들어요.
- **전부 새 저장소:** 경계는 깔끔하지만, MCP 서버를 plugin으로 배포하고 기존 리뷰 skill과 함께 eval하는 흐름이 둘로 쪼개져요.

## 결과
- claude-lab의 성격(설치해서 쓰는 plugin)이 유지되고, 공개 전 점검 범위도 그대로예요.
- 실험 저장소는 결과만 요약해서 claude-lab 계획 문서나 ADR로 가져와요.
- 사용자가 채택하면 상태를 `채택`으로 바꿔요.
