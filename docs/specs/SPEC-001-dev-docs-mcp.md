# SPEC-001 dev-docs: 로컬 개발 문서 검색 MCP 서버

- 상태: 보류 (1단계는 dev-docs 0.1.4까지 만들었고, 2026-12-22 grep과 비교한 뒤 plugin을 내렸어요. 2·3단계는 만들지 않아요. [ADR 0014](../adr/0014-dev-docs-vs-grep.md). 아래는 만들 때의 기록이고 코드는 커밋 `ea27996`에 있어요)
- 날짜: 2026-12-14, 고침 2026-12-15, 2026-12-19(주석 없는 함수), 2026-12-22(긴 절 나누기)
- 승인: 방향은 사용자 동의(RAG를 MCP 서버로, BM25부터 단계적으로). 2026-12-15 사용자가 "uv로 시작해"로 1단계 착수와 결정 1(가)를 골랐어요. 아래 고친 내용은 1단계 PR 병합으로 확정해요.
- 관련: [ADR 0005](../adr/0005-repo-placement-rag-orchestration.md), [ADR 0003](../adr/0003-read-only-review-vs-script-plugins.md), [ADR 0004](../adr/0004-plugin-eval-policy.md), [ADR 0007](../adr/0007-mcp-server-uv-script.md)

## 목표
Claude Code가 libnl, netlink, GLib/GIO, 커널 networking 문서, man 페이지를 기억에 기대지 않고 원문에서 찾게 해요. 검색은 RAG로 만들고, Claude Code에는 MCP 도구로 내놓아요. 단계를 나눠 BM25, 임베딩, hybrid를 직접 비교하며 RAG를 배워요.

## 범위
- **포함:** 로컬 문서 색인 만들기, 검색, 문서 조각 읽기, MCP stdio 서버, plugin 배포(`.mcp.json`), 검색 품질 평가. 기존 리뷰 skill과의 연결은 c-daemon-review를 내려서 빠졌어요([ADR 0010](../adr/0010-plugin-ablation-results.md)).
- **제외:** 웹 검색, 공개되지 않은 문서, 코드베이스 색인(codegraph류는 나중 후보), 원격 서버 배포, 문서 내용의 요약·생성(도구는 원문 조각만 돌려줘요).

## 코퍼스(1단계)
코퍼스와 색인은 git에 넣지 않아요. 각 머신에서 설정 파일에 적은 경로를 읽어 색인을 만들어요.

| 소스 | 읽는 곳(예) | 나누는 단위 |
|---|---|---|
| man 페이지 2·3·7·8절 | `/usr/share/man` (netlink(7), rtnetlink(7), socket(7), fork(2), execve(2), waitpid(2), signal(7), ip(8) 등) | 페이지의 절(NAME, SYNOPSIS, DESCRIPTION, ERRORS, NOTES) |
| 커널 Documentation | 로컬 커널 트리의 `Documentation/networking/`, `Documentation/userspace-api/netlink/` | rst 제목 단위 |
| libnl | 로컬 libnl 소스의 `/** */` 주석(헤더와 `.c`), `@defgroup` 설명, 주석 없는 함수의 `.c` 정의(0.1.3) | 함수·매크로 하나 |
| GLib/GIO | GObject Introspection의 `.gir` XML (`GLib-2.0.gir`, `Gio-2.0.gir`) | 함수·타입 하나 |

- 설정: `${XDG_CONFIG_HOME:-~/.config}/claude-lab/dev-docs.toml`에 소스 이름, 종류(`man` / `rst` / `cdoc` / `gir`), 경로. 설정이 없으면 man 페이지(2·3·7·8절)만 색인해요. 소스는 설정만 바꿔 더할 수 있어서 libnl 위치가 정해지지 않아도 시작할 수 있어요.
- 색인: `${XDG_CACHE_HOME:-~/.cache}/claude-lab/dev-docs/index.sqlite`(표준 라이브러리 SQLite, 임시 파일에 만든 뒤 바꿔치기). 서버는 파일이 바뀌면 다시 읽어요. 환경 변수 `DEV_DOCS_INDEX`로 폴더를 바꿀 수 있어요(테스트·CI용).
- man 페이지의 `.so` 별칭과 심볼릭 링크는 건너뛰고(같은 페이지가 여러 번 잡히지 않게), COLOPHON처럼 검색에 도움이 안 되는 절도 뺐어요.
- 문서 id: `<소스>:<경로>#<앵커>` (예: `man:rtnetlink.7#DESCRIPTION`, `gir:Gio-2.0#g_dbus_proxy_call`).
- **주석 없는 함수(0.1.3):** `cdoc` 소스는 `/** */` 주석이 없는 함수도 `.c` 파일의 정의에서 조각을 만들어요. 조각은 시그니처와 본문 앞 60줄이고, 종류(`kind`)는 `source`예요(주석에서 만든 조각은 `doc`). libnl 3.9.0에서는 `lib/`의 함수 1,089개(`src/lib`의 CLI 도우미까지 1,248개)가 주석이 없어서 `rtnl_route_add`, `rtnl_route_set_iif` 같은 함수를 찾지 못했어요. 색인은 1,444조각에서 2,692조각이 돼요.
  - `static` 함수는 빼요(라이브러리 밖에서 부를 수 없음). 같은 소스 안 어디든 같은 이름의 주석 조각이 있으면 만들지 않아요(헤더에 주석이 있고 `.c`에 정의만 있는 경우).
  - 점수: `source` 조각은 BM25 점수에 0.8을 곱해요. 본문에 다른 함수 이름이 많이 나와서 결과가 흐려지지 않게 해요.
  - 끄기: 소스 설정에 `undocumented = false`.
  - 색인 형식이 2로 바뀌어서 0.1.2 이전 색인은 `no_index`(다시 만들라는 안내)를 돌려줘요.
- **긴 절 나누기(0.1.4):** man 페이지의 절과 커널 문서의 제목 하나가 3,000자를 넘으면 빈 줄에서 나눠 여러 조각으로 색인해요. 첫 조각은 원래 id를 그대로 쓰고 다음 조각은 `#DESCRIPTION~2`, `#DESCRIPTION~3`처럼 붙어요.
  - 이유: `get_doc`은 한 번에 20,000자까지만 돌려주고 이어 읽을 방법이 없어요. 공개 문서로 만든 색인(19,617조각)에서 28개 조각이 이보다 길었고, 예를 들어 prctl(2)의 `PR_SET_PDEATHSIG`가 풀리는 조건은 25,837번째 글자에 있어서 읽을 수 없었어요.
  - 목록 항목(옵션이나 sysctl 이름과 그 설명)은 한 조각에 들어가면 떼어 놓지 않아요. 한 문단이 3,000자를 넘으면 줄 끝에서 잘라요.
  - `gir`과 `cdoc`은 함수나 타입 하나가 조각 하나라서 나누지 않아요. 가장 긴 것도 20,000자를 넘지 않았어요.
  - 검색 평가에서는 정답 절의 어느 조각이 나와도 맞은 것으로 쳐요. 질문 30개의 recall@5는 23개에서 24개가 됐어요.
  - 색인 형식이 3으로 바뀌어서 0.1.3 이전 색인은 다시 만들라는 안내를 돌려줘요.
- 저장소의 테스트 픽스처는 직접 쓴 짧은 가짜 문서만 써요. 실제 man 페이지나 커널 문서를 복사하지 않아요.

## MCP 도구
| 도구 | 입력 | 출력 |
|---|---|---|
| `search_docs` | `query`(문자열), `source`(선택), `k`(기본 5, 최대 20), `mode`(2단계부터: `bm25` / `embedding` / `hybrid`) | 결과 목록: `doc_id`, 제목, 소스, 종류(`doc` / `source`), 점수, 앞부분 300자 |
| `get_doc` | `doc_id`, `max_chars`(기본 4000) | 그 조각의 원문, 종류, 이웃 조각 id |
| `list_sources` | 없음 | 색인된 소스, 문서 수, 색인 만든 시각 |

- 도구는 읽기만 해요(`readOnlyHint`). 색인 만들기는 도구가 아니라 명령(`dev-docs index`)으로 사람이 돌려요.
- plugin으로 설치하면 도구 이름은 `mcp__plugin_dev-docs_devdocs__search_docs`처럼 붙어요.
- `get_doc`이 `max_chars`에서 자르면 `truncated`와 전체 길이를 함께 돌려줘요. 없는 id면 비슷한 id를 몇 개 알려줘요.
- 색인이 없으면 도구는 오류 대신 "색인이 없음, `dev-docs index`를 먼저 실행"이라고 돌려줘요.
  alias가 없는 곳(Windows 등)을 위해 이 기계에서 바로 붙여 넣을 수 있는 `index_command`도 함께 돌려줘요(0.1.2).

## 구조
```
plugins/dev-docs/
├── .claude-plugin/plugin.json
├── .mcp.json                 # devdocs 서버 실행 설정
├── server/
│   ├── devdocs_server.py     # MCP stdio 서버 (얇은 층, PEP 723로 SDK 선언)
│   ├── devdocs_cli.py        # dev-docs 명령: index, search, get, sources, eval, init-config
│   └── devdocs/              # 표준 라이브러리만 쓰는 코어
│       ├── config.py         # 설정 파일, 색인 위치
│       ├── sources.py        # man, rst, cdoc, gir 읽기와 나누기
│       ├── bm25.py           # 토큰화, 점수
│       ├── store.py          # SQLite 색인 저장·읽기, 정확한 이름 가산
│       ├── service.py        # 세 도구의 동작(서버와 CLI가 같이 씀)
│       └── evaluate.py       # recall@5, MRR@10
├── skills/dev-docs-lookup/SKILL.md   # 언제 어떻게 검색하는지
├── tests/                    # 코어 단위 테스트 + 가짜 문서 픽스처
└── evals/
    ├── setup.sh                      # CI: 픽스처 색인 만들기, uv 캐시 데우기
    ├── retrieval/queries.jsonl       # 실제 코퍼스용 질문 30개와 정답 doc_id
    ├── retrieval/fixture-queries.jsonl  # 픽스처용 질문 15개(CI 단위 테스트)
    └── <case>/                       # claude plugin eval 케이스
```
- 토큰화: 식별자는 통째로도, `_`로 나눠서도 색인해요(`rtnl_link_get_kernel` → `rtnl_link_get_kernel`, `rtnl`, `link`, `get`, `kernel`). 영어는 소문자화, 한국어 질문은 1단계에서는 식별자만 걸리고 2단계에서 다뤄요.
- BM25: k1=1.2, b=0.75로 시작해 평가로 조정. 제목 토큰은 3배로 세고, 상위 50개 안에서 질의 단어와 이름이 정확히 같은 조각(함수명, man 페이지명)에 1.5배를 줘요.

## 단계와 완료 기준
| 단계 | 내용 | 완료 기준 |
|---|---|---|
| 0. 준비 | 이 spec 확정, 정답 질문 세트 30개 작성(식별자 질문 15, 자연어 질문 15, 한국어 5개 포함) | 사용자가 spec 승인, `queries.jsonl` 병합 |
| 1. BM25 | 코어(표준 라이브러리), 색인 명령, MCP 서버 3개 도구, `dev-docs-lookup` skill | 단위 테스트 통과, 픽스처에서 식별자 질문 recall@5 ≥ 0.9, 개발 PC의 실제 색인에서 손으로 10개 확인, plugin eval에서 API 질문에 `search_docs`를 부름 |
| 2. 임베딩 | 로컬 임베딩 모델(다국어 소형 모델 후보), 벡터 저장, `mode=embedding` | 자연어·한국어 질문에서 BM25보다 recall@5가 높음, 모델 파일은 git 밖, CI는 이 단계 없이도 통과 |
| 3. hybrid | 두 결과를 RRF(k=60)로 합침, 기본 모드 결정 | 세 모드 비교표(recall@5, MRR@10, 질의 시간)를 이 spec에 기록, 기본값을 ADR로 남김 |
| ~~4. 연결~~ | ~~`c-daemon-review` skill에 "dev-docs 도구가 있으면 API 시그니처를 원문으로 확인" 한 줄 추가~~ c-daemon-review를 내려서 빠짐([ADR 0010](../adr/0010-plugin-ablation-results.md)) | — |

## 평가
- **무료(Claude 없이):** `evals/retrieval/`의 질문으로 recall@5, MRR@10을 스크립트가 계산해요. CI에서는 픽스처 색인으로, 실제 코퍼스는 개발 PC에서 돌려요.
- **`claude plugin eval`:** Claude가 API 질문을 받았을 때 `mcp__plugin_dev-docs_devdocs__search_docs`를 부르는지(`tool_used` grader), 답에 원문의 함수 시그니처가 들어가는지(정규식). 질문은 픽스처에만 있는 가짜 API(`nlx_*`, `Frob*`)라서 기억으로는 맞힐 수 없어요. 트리거되면 안 되는 일반 질문 케이스 하나. [ADR 0004](../adr/0004-plugin-eval-policy.md)의 비용 상한을 따라요.
- **CI에서 실제 서버 띄우기:** `claude plugin eval`은 기본(`--mocks record`)으로 mock이 없는 plugin MCP 서버를 띄우지 않아요. `evals/.real-servers` 파일이 있는 plugin만 CI가 `--allow-real-servers`를 붙이고, 그 전에 uv를 설치하고 `evals/setup.sh`로 픽스처 색인을 만들어요. 1단계 PR에서 확인한 것: 실제 서버가 뜨고 `search_docs`가 불려요. 다만 eval은 실행마다 HOME을 따로 만들고 환경 변수도 서버까지 넘기지 않아서, `~/.cache`의 색인도 `DEV_DOCS_INDEX`도 안 보여요. 그래서 CI는 평가용 복사본의 `.mcp.json`에 서버 인자 `--index <폴더>`를 붙여요(`setup.sh`, `EVAL_PATCH_MCP=1`). 이 방식으로 dev-docs eval 3개 케이스가 모두 1.00으로 통과했어요(2026-12-16).

## 결정 필요
1. ~~**MCP 서버 구현 방식**~~ **정함(사용자 결정, 2026-12-15):** (가) 공식 MCP Python SDK를 PEP 723 인라인 의존성으로 적고 `.mcp.json`에서 `uv run --script`로 실행. [ADR 0007](../adr/0007-mcp-server-uv-script.md).
2. **plugin 이름:** `dev-docs`로 만들었어요(1단계 PR 병합으로 확정).
3. **2단계 임베딩 모델과 런타임:** 다국어 소형 모델(ONNX) 후보를 1단계가 끝난 뒤 비교해서 정해요. 의존성이 무거우면 [ADR 0005](../adr/0005-repo-placement-rag-orchestration.md)의 조건대로 서버를 별도 저장소로 옮길지 다시 봐요.
4. ~~**libnl 문서 형태**~~ **정함(2026-12-15, Claude 제안, 사용자가 README 반영 요청):** 웹 Doxygen 문서는 버전별로 어긋나는 경우가 있어서 넣지 않아요. 제품이 빌드하는 버전의 libnl 소스를 태그로 받아 `cdoc` 소스로 색인하고, 소스 이름과 폴더 이름에 버전을 넣어 결과에서 어느 버전인지 보이게 해요(plugin README).

## 1단계 결과(2026-12-15, 클라우드에서 측정)
- 픽스처(가짜 문서 27조각): 질문 15개 recall@5 1.0, MRR@10 1.0. 단위 테스트 25개, 서버 stdio 테스트 4개 통과.
- 실제 문서로 시험: Debian `manpages`·`manpages-dev` 패키지, `gir1.2-glib-2.0-dev`(Gio·GObject만 있고 `GLib-2.0.gir`은 없음), libnl git 소스, 커널 `Documentation/networking`·`userspace-api/netlink`. 15,725조각, 색인 약 40MB, 질의 평균 약 1.3ms.
- `queries.jsonl` 30개: 전체 recall@5 0.70 / MRR@10 0.64, 식별자 0.87 / 0.79(놓친 2개는 이 시험에 없던 `GLib-2.0.gir`), 자연어 0.53 / 0.48, 한국어 0.33 / 0.27. 자연어·한국어가 낮은 것이 2단계(임베딩)를 하는 이유예요. 2026-12-22에 Claude가 실제로 쓰는 상태로 재 보니 Claude가 질문을 이름으로 바꿔 검색해서 문장 질문도 첫 검색에 모두 나왔어요(SPEC-003).
- 남은 완료 기준: 개발 PC의 실제 색인에서 손으로 10개 확인.

## 확인하지 못한 것
- 인터넷이 막힌 서버에서 첫 `uv run`이 SDK를 받을 수 있는지. 미리 `--selftest`로 캐시를 채워 두는 방법을 README에 적었어요.
