# 0003 리뷰 plugin은 읽기 전용, 스크립트를 돌리는 도구는 별도 plugin

- 상태: 채택
- 날짜: 2026-12-14
- 결정한 사람: Claude 제안, PR #1·#3·#6·#7 병합으로 채택
- 관련: `CLAUDE.md`의 Rules, `plugins/c-daemon-review`, `c-tooling`, `selinux-tools`, `yocto-tools`, `tech-digest`

## 배경
리뷰 skill과 agent는 코드를 읽기만 하면 되는데, hook과 파서 스크립트는 셸을 실행해요. 한 plugin에 섞으면 리뷰만 쓰고 싶을 때도 실행 권한이 따라오고, eval에서 줄 도구도 달라져요.

## 결정
- 리뷰 skill과 agent(`c-daemon-review`)는 `allowed-tools: Read Grep Glob`만 써요.
- 스크립트를 돌리는 기능은 주제별로 따로 묶어요: hook은 `c-tooling`, 파서·스캐너가 있는 skill은 `selinux-tools`, `yocto-tools`, `tech-digest`.
- 스크립트는 Python 표준 라이브러리만 쓰고, `plugins/<name>/tests/`의 단위 테스트를 CI가 `python3 -I`로 돌려요.
- eval에서 셸이 필요한 plugin만 `evals/.allow-tools`에 도구를 적어요.

## 고려한 대안
- **주제별로 한 plugin(예: SELinux 리뷰 + 파서):** 설치는 편하지만 권한 경계가 흐려져서 제외.

## 결과
- 설치할 때 무엇이 셸을 쓰는지 plugin 이름으로 보여요.
- MCP 서버처럼 외부 의존성이 생기는 기능은 이 규칙만으로는 부족해요. 의존성 기준은 [0005](0005-repo-placement-rag-orchestration.md)와 SPEC-001에서 정해요.
