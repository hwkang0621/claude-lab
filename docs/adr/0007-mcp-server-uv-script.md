# 0007 MCP 서버는 공식 Python SDK를 PEP 723으로 선언하고 `uv run --script`로 띄운다

- 상태: 채택
- 날짜: 2026-12-15
- 결정한 사람: 사용자 결정("uv로 시작해", 2026-12-15). 세부 방식은 Claude 제안, 1단계 PR 병합으로 채택
- 관련: [SPEC-001](../specs/SPEC-001-dev-docs-mcp.md) 결정 1, `plugins/dev-docs/.mcp.json`

## 배경
dev-docs는 이 저장소의 첫 MCP 서버예요. 개발 PC와, 관리자 권한 없이 사용자 계정만 쓸 수 있는 서버 양쪽에서 돌아야 해요. 서버 프로토콜(MCP stdio, JSON-RPC)을 직접 구현할지, 공식 SDK를 쓸지 정해야 했어요. SDK를 쓰면 의존성을 어떻게 설치할지도 함께 정해야 했어요.

## 결정
- 서버 파일(`server/devdocs_server.py`) 맨 위에 PEP 723 블록으로 `mcp>=1.20,<2`를 적고, `.mcp.json`은 `uv run --quiet --script ${CLAUDE_PLUGIN_ROOT}/server/devdocs_server.py`로 띄워요. uv가 사용자 캐시(`~/.cache/uv`)에 격리된 환경을 만들어서 시스템 Python이나 관리자 권한이 필요 없어요.
- 검색 코어(`server/devdocs/`)와 색인 명령(`devdocs_cli.py`)은 표준 라이브러리만 써요. 서버 파일은 SDK 위에 도구 세 개를 얹는 얇은 층이에요.
- 다른 plugin에 MCP 서버가 생기면 같은 방식을 기본으로 해요.

## 고려한 대안
- **표준 라이브러리로 JSON-RPC stdio 직접 구현:** uv 없이 돌지만, 프로토콜 버전·스키마·오류 처리를 직접 따라가야 해요. 배우려는 것은 RAG이지 프로토콜이 아니라서 고르지 않았어요.
- **pip/venv로 설치:** 머신마다 환경을 만들고 경로를 `.mcp.json`에 적어야 해서 plugin 하나로 배포하기 어려워요.

## 결과
- 각 머신에 uv가 있어야 해요(`~/.local/bin`에 사용자 설치). CI의 `validate.yml`·`evals.yml`도 uv를 설치해요.
- 첫 실행은 SDK를 내려받아요. 인터넷이 막힌 곳에서는 미리 `--selftest`로 캐시를 채워야 해요.
- SDK 2.x가 나오면 `<2` 상한을 풀지 다시 봐요.
