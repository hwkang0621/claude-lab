# 0006 주간 기술 요약은 tech-research 저장소에서 만든다

- 상태: 채택
- 날짜: 2026-12-14
- 결정한 사람: 사용자 결정 (Claude 제안에 "그렇게 옮기기")
- 관련: [0005](0005-repo-placement-rag-orchestration.md), [0001](0001-subscription-token-for-actions.md), `hwkang0621/tech-research` PR #1

## 배경
`tech-digest` plugin과 함께 금요일마다 `reports/<ISO 주차>.md`를 쓰고 PR을 여는 `weekly-digest.yml`이 이 저장소에 있었어요. 보고서는 plugin이 아니라 리서치 결과물이라, 여기에 두면 매주 결과물 PR이 plugin 개발 이력에 섞이고 공개 전 점검할 파일도 계속 늘어나요.

## 결정
- `tech-digest` plugin(skill, 정리 스크립트, 테스트, eval)은 claude-lab에 남겨요.
- 주간 workflow와 `reports/`는 비공개 저장소 `hwkang0621/tech-research`로 옮겨요. 그 workflow는 claude-lab을 읽기 전용 토큰(`CLAUDE_LAB_READ_TOKEN`)으로 받아 marketplace로 등록하고 plugin을 설치해요.
- 0005와 같은 기준이에요: 설치해서 쓰는 것은 claude-lab, 실행 결과와 실험은 따로.

## 고려한 대안
- **claude-lab에 그대로 두기:** 관리할 곳은 하나지만 위의 이력·공개 점검 문제가 남아요.
- **plugin째 옮기기:** 다른 plugin과 같은 검증·eval CI를 못 쓰고, 로컬에서 설치하는 경로도 둘로 갈라져요.
- **tech-research에 skill 복사:** 두 벌을 맞춰야 해서 제외했어요.

## 결과
- claude-lab에는 `weekly-digest.yml`과 `reports/`가 없어요. skill을 고치면 다음 금요일 실행부터 tech-research가 main의 새 버전을 써요.
- tech-research에 secret 두 개(`CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_LAB_READ_TOKEN`)와 variable `ENABLE_WEEKLY_DIGEST`, Actions의 PR 생성 허용을 따로 넣어야 해요. 읽기 토큰은 만료되면 다시 만들어야 해요.
- claude-lab을 공개로 바꾸면 읽기 토큰 없이 받을 수 있어요.
