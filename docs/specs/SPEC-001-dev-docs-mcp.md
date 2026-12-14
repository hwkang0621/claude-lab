# SPEC-001 dev-docs: 로컬 개발 문서 검색 MCP 서버

- 상태: 초안
- 날짜: 2026-12-14
- 승인: 방향은 사용자 동의(RAG를 MCP 서버로, BM25부터 단계적으로), 이 spec 내용은 검토 대기
- 관련: [ADR 0005](../adr/0005-repo-placement-rag-orchestration.md), [ADR 0003](../adr/0003-read-only-review-vs-script-plugins.md), [ADR 0004](../adr/0004-plugin-eval-policy.md)

## 목표
Claude Code가 libnl, netlink, GLib/GIO, 커널 networking 문서, man 페이지를 기억에 기대지 않고 원문에서 찾게 해요. 검색은 RAG로 만들고, Claude Code에는 MCP 도구로 내놓아요. 단계를 나눠 BM25, 임베딩, hybrid를 직접 비교하며 RAG를 배워요.

## 범위
- **포함:** 로컬 문서 색인 만들기, 검색, 문서 조각 읽기, MCP stdio 서버, plugin 배포(`.mcp.json`), 검색 품질 평가, 기존 리뷰 skill에서 선택적으로 쓰기.
- **제외:** 웹 검색, 회사 문서, 코드베이스 색인(codegraph류는 나중 후보), 원격 서버 배포, 문서 내용의 요약·생성(도구는 원문 조각만 돌려줘요).

## 코퍼스(1단계)
코퍼스와 색인은 git에 넣지 않아요. 각 머신에서 설정 파일에 적은 경로를 읽어 색인을 만들어요.

| 소스 | 읽는 곳(예) | 나누는 단위 |
|---|---|---|
| man 페이지 2·3·7·8절 | `/usr/share/man` (netlink(7), rtnetlink(7), socket(7), fork(2), execve(2), waitpid(2), signal(7), ip(8) 등) | 페이지의 절(NAME, SYNOPSIS, DESCRIPTION, ERRORS, NOTES) |
| 커널 Documentation | 로컬 커널 트리의 `Documentation/networking/`, `Documentation/userspace-api/netlink/` | rst 제목 단위 |
| libnl | 로컬 libnl 소스의 헤더 주석과 문서 | 함수·매크로 하나 |
| GLib/GIO | GObject Introspection의 `.gir` XML (`GLib-2.0.gir`, `Gio-2.0.gir`) | 함수·타입 하나 |

- 설정: `${XDG_CONFIG_HOME:-~/.config}/claude-lab/dev-docs.toml`에 소스 이름과 경로.
- 색인: `${XDG_CACHE_HOME:-~/.cache}/claude-lab/dev-docs/`. 환경 변수 `DEV_DOCS_INDEX`로 바꿀 수 있어요(테스트용).
- 문서 id: `<소스>:<경로>#<앵커>` (예: `man:rtnetlink.7#DESCRIPTION`, `gir:Gio-2.0#g_dbus_proxy_call`).
- 저장소의 테스트 픽스처는 직접 쓴 짧은 가짜 문서만 써요. 실제 man 페이지나 커널 문서를 복사하지 않아요.

## MCP 도구
| 도구 | 입력 | 출력 |
|---|---|---|
| `search_docs` | `query`(문자열), `source`(선택), `k`(기본 5, 최대 20), `mode`(2단계부터: `bm25` / `embedding` / `hybrid`) | 결과 목록: `doc_id`, 제목, 소스, 점수, 앞부분 300자 |
| `get_doc` | `doc_id`, `max_chars`(기본 4000) | 그 조각의 원문과 이웃 조각 id |
| `list_sources` | 없음 | 색인된 소스, 문서 수, 색인 만든 시각 |

- 도구는 읽기만 해요. 색인 만들기는 도구가 아니라 명령(`dev-docs index`)으로 사람이 돌려요.
- 색인이 없으면 도구는 오류 대신 "색인이 없음, `dev-docs index`를 먼저 실행"이라고 돌려줘요.

## 구조
```
plugins/dev-docs/
├── .claude-plugin/plugin.json
├── .mcp.json                 # devdocs 서버 실행 설정
├── server/
│   ├── devdocs_server.py     # MCP stdio 서버 (얇은 층)
│   └── devdocs/              # 표준 라이브러리만 쓰는 코어
│       ├── sources.py        # man, rst, gir 읽기와 나누기
│       ├── bm25.py           # 토큰화, 역색인, 점수
│       └── store.py          # 색인 저장·읽기
├── skills/dev-docs-lookup/SKILL.md   # 언제 어떻게 검색하는지
├── tests/                    # 코어 단위 테스트 + 가짜 문서 픽스처
└── evals/
    ├── retrieval/queries.jsonl       # 검색 정확도용 질문과 정답 doc_id
    └── <case>/                       # claude plugin eval 케이스
```
- 토큰화: 식별자는 통째로도, `_`로 나눠서도 색인해요(`rtnl_link_get_kernel` → `rtnl_link_get_kernel`, `rtnl`, `link`, `get`, `kernel`). 영어는 소문자화, 한국어 질문은 1단계에서는 식별자만 걸리고 2단계에서 다뤄요.
- BM25: k1=1.2, b=0.75로 시작해 평가로 조정.

## 단계와 완료 기준
| 단계 | 내용 | 완료 기준 |
|---|---|---|
| 0. 준비 | 이 spec 확정, 정답 질문 세트 30개 작성(식별자 질문 15, 자연어 질문 15, 한국어 5개 포함) | 사용자가 spec 승인, `queries.jsonl` 병합 |
| 1. BM25 | 코어(표준 라이브러리), 색인 명령, MCP 서버 3개 도구, `dev-docs-lookup` skill | 단위 테스트 통과, 픽스처에서 식별자 질문 recall@5 ≥ 0.9, 집 PC 실제 색인에서 손으로 10개 확인, plugin eval에서 API 질문에 `search_docs`를 부름 |
| 2. 임베딩 | 로컬 임베딩 모델(다국어 소형 모델 후보), 벡터 저장, `mode=embedding` | 자연어·한국어 질문에서 BM25보다 recall@5가 높음, 모델 파일은 git 밖, CI는 이 단계 없이도 통과 |
| 3. hybrid | 두 결과를 RRF(k=60)로 합침, 기본 모드 결정 | 세 모드 비교표(recall@5, MRR@10, 질의 시간)를 이 spec에 기록, 기본값을 ADR로 남김 |
| 4. 연결 | `c-daemon-review` skill에 "dev-docs 도구가 있으면 API 시그니처를 원문으로 확인" 한 줄 추가(없으면 그대로 동작) | 기존 eval 점수 유지, 새 케이스에서 리뷰 중 `search_docs` 호출 |

## 평가
- **무료(Claude 없이):** `evals/retrieval/`의 질문으로 recall@5, MRR@10을 스크립트가 계산해요. CI에서는 픽스처 색인으로, 실제 코퍼스는 집 PC에서 돌려요.
- **`claude plugin eval`:** Claude가 API 질문을 받았을 때 `mcp__devdocs__search_docs`를 부르는지(`tool_used` grader), 답에 원문의 함수 시그니처가 들어가는지(정규식). 트리거되면 안 되는 일반 질문 케이스 하나. [ADR 0004](../adr/0004-plugin-eval-policy.md)의 비용 상한을 따라요.

## 결정 필요
1. **MCP 서버 구현 방식:** (가) 공식 MCP Python SDK를 PEP 723 인라인 의존성으로 적고 `.mcp.json`에서 `uv run --script`로 실행, (나) 표준 라이브러리로 JSON-RPC stdio를 직접 구현. 추천은 (가)예요. 프로토콜 세부를 SDK가 맡고, 검색 코어는 표준 라이브러리라 테스트가 가벼워요. 대신 각 머신에 `uv`가 있어야 해요.
2. **plugin 이름:** `dev-docs`(제안). `claude-`, `anthropic-`로 시작하면 안 돼요.
3. **2단계 임베딩 모델과 런타임:** 다국어 소형 모델(ONNX) 후보를 1단계가 끝난 뒤 비교해서 정해요. 의존성이 무거우면 [ADR 0005](../adr/0005-repo-placement-rag-orchestration.md)의 조건대로 서버를 별도 저장소로 옮길지 다시 봐요.
4. **libnl 문서 형태:** 배포판 패키지의 HTML이 없으면 소스의 헤더 주석만 써요. 집 PC에서 확인 필요.

## 확인하지 못한 것
- plugin의 `.mcp.json`에서 `${CLAUDE_PLUGIN_ROOT}`로 서버 경로를 적는 방식은 문서에 나오지만, 이 저장소의 CI(`claude plugin eval`)에서 MCP 서버가 뜨는지는 1단계에서 처음 확인해요.
