# 0015 selinux-tools와 yocto-tools를 내리고 로그는 기본 도구로 본다

- 상태: 채택
- 날짜: 2026-12-22
- 결정한 사람: Claude 제안, 2026-12-22 사용자가 "둘 다 내리기"로 결정, PR #47 병합으로 채택
- 관련: [SPEC-003](../specs/SPEC-003-plugin-ablation.md) "큰 로그 결과", [0009](0009-selinux-tools-verify-not-explain.md), [0010](0010-plugin-ablation-results.md), PR #46

## 배경
ADR 0010은 짧은 로그에서 이득이 없던 두 plugin을 남기면서, parser가 필요할 만큼 큰 로그로 다시 재기로 했어요. 공개된 진짜 로그 6개와 만든 로그 2개(3천~11만 줄)로 쟀어요. 재기 전에 두 parser가 큰 로그에서 답을 빠뜨리는 결함을 고쳤고, 판단 기준은 결과를 보기 전에 SPEC-003에 적었어요.

| plugin | 점수(켬 / 끔) | 비용(켬 / 끔) | 기준 |
|---|---|---|---|
| selinux-tools 0.3.0 | 1.00 / 1.00 | $0.092 / $0.071 (+29%) | 내린다 |
| yocto-tools 0.2.0 | 1.00 / 1.00 | $0.102 / $0.103 (-1%) | 내린다 |

끈 쪽은 grep으로 거르고 짧은 스크립트를 그 자리에서 써서 32회 중 자기 몫 16회를 모두 맞혔어요. ADR 0010이 selinux-tools를 남긴 두 번째 이유인 `te_check.py`도, 끈 쪽이 쓴 module 두 개가 모두 컴파일돼서 필요한 경우가 나오지 않았어요.

## 결정
- **두 plugin을 모두 내려요.** marketplace에서 빼고 `plugins/selinux-tools/`, `plugins/yocto-tools/`와 비교 workflow를 지워요. 코드는 git 기록에 남아요(커밋 `06e28ee`).
- **로그는 기본 도구로 봐요.** Claude가 grep, awk와 그 자리에서 쓴 짧은 스크립트로 찾게 둬요.
- **skill에 있던 규칙은 `CLAUDE.md`에 한두 줄로 적어요.** SELinux 정책을 다루는 프로젝트에 이렇게 적으면 돼요. "제안한 SELinux 규칙은 `checkmodule -M -m`으로 컴파일해 보고 답한다. `setenforce 0`이나 permissive 도메인은 해결책으로 내지 않는다."

## 고려한 대안
- **yocto-tools만 남기기:** 11만 줄에 recipe 네 개가 실패한 로그에서는 42% 쌌어요. 하지만 케이스 하나의 결과이고, 오류가 하나뿐인 로그에서는 두 배 비쌌어요.
- **둘 다 그대로 두기:** 상시 토큰은 작지만, 답이 같은데 관리할 코드와 eval 사용량만 남아요.
- **skill 없이 스크립트만 남기기:** 끈 쪽이 필요한 만큼만 그때그때 스크립트를 써서 맞혔어요. 관리할 코드만 남아요.
- **더 어려운 케이스를 찾아 다시 재기:** 지금 케이스에서 끈 쪽이 하나도 틀리지 않아서, 틀릴 만한 로그가 실제로 나온 뒤에 재는 편이 나아요.

## 결과
- marketplace의 plugin이 c-tooling, tech-digest, tdd-pipeline 세 개로 줄어요. 이미 설치한 PC에서는 `claude plugin uninstall selinux-tools`와 `claude plugin uninstall yocto-tools`로 지워요.
- ADR 0009는 이 결정으로 대체되고, ADR 0010의 "selinux-tools는 유지해요", "yocto-tools도 유지해요"도 바뀌어요.
- 근거의 범위: plugin마다 케이스 4개, 모델 하나(Sonnet)예요. parser가 있어야 맞히는 경우를 찾지 못했다는 데까지 말할 수 있어요.
- 다시 볼 조건: 끈 쪽이 실제 로그에서 원인을 놓치는 일이 생기거나, `Bash`를 쓸 수 없는 환경이나 더 작은 모델로 로그를 봐야 할 때예요.
