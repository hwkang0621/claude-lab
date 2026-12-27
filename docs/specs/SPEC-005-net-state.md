# SPEC-005 net-state: 보드의 네트워크 상태를 읽기만 하는 도구

- 상태: 확정
- 날짜: 2026-12-23
- 승인: 2026-12-23 사용자가 초안 작성을 골랐어요("SPEC-005 PR 올리기"). 같은 날 PR #48을 병합해 확정했고, "결정"의 세 가지는 추천대로 정했어요. 4단계(`mask`)도 같은 날 만들기로 골랐어요("가리기도 만들기").
- 관련: [SPEC-003](SPEC-003-plugin-ablation.md), [ADR 0003](../adr/0003-read-only-review-vs-script-plugins.md), [ADR 0014](../adr/0014-dev-docs-vs-grep.md), [ADR 0015](../adr/0015-large-log-parsers.md), [ADR 0016](../adr/0016-net-verify-board-script-in-sh.md)

## 목표
Claude Code가 임베디드 Linux 보드의 라우팅, 정책 규칙, 방화벽, tc, rmnet, clat 상태를 adb로 직접 읽게 해요. Claude Code는 Linux 서버에서 돌고, 보드는 다른 PC에 USB로 붙어 있는 경우를 기본으로 봐요.

어려운 점은 읽는 것이 아니라 **읽기만 되게 하는 것**이에요. adb에는 SSH 키의 `command=`처럼 정해진 명령만 받는 장치가 없고, 개발용 보드의 adb 셸은 root인 경우가 많아요. 그래서 adb를 Claude에게 넘기지 않고, 정해진 이름만 받는 작은 프로그램(gate)을 사이에 둬요.

ADR 0014와 0015에서 배운 대로, Claude가 이미 할 수 있는 일은 다시 만들지 않아요. 이 도구가 더하는 것은 세 가지예요.
- **정해진 읽기 명령만 돎:** Claude가 무엇을 보내도 목록에 없는 것은 보드에 닿지 않아요.
- **"없음"과 "비어 있음"을 구분:** 도구가 없어서 안 나온 것을 규칙이 없는 것으로 잘못 읽지 않게 해요.
- **작은 이미지에서도 같은 모양:** BusyBox만 있는 보드에서도 같은 이름으로 읽어요.

## 범위
- **포함:** 보드에서 도는 셸 스크립트, 보드가 붙은 PC에서 도는 gate, Claude가 부르는 명령, 보드 없이 하는 시험과 그 workflow.
- **제외:**
  - 값을 바꾸는 모든 명령.
  - 시리얼과 SSH로 자동 접속. 시리얼 콘솔에서는 사람이 스크립트를 직접 돌리고 출력을 넘기면 돼요.
  - 전후 비교와 통과·실패 판정. network namespace에서 스크립트를 돌려 비교하는 도구는 재 보고 만들지 않기로 했어요([ADR 0020](../adr/0020-no-net-diff-tool.md)). 보드에서 읽은 두 상태를 비교하는 것은 이 도구를 써 본 뒤에 정해요.
  - MCP 서버. 셸을 쓸 수 없는 곳에서 필요해지거나, 재 보니 더 나을 때 다시 봐요.
  - `ip xfrm`(IPsec 키가 나옴), `ss`·`conntrack`·`tcpdump`(통신 상대가 나옴), 임의의 BPF map 덤프.
  - 인자가 필요한 조회(`ip route get <주소>`). 첫 판은 인자를 아예 받지 않아요.
  - 실제 보드의 설정, 주소, 출력. 이 저장소에는 빈 예제와 꾸민 출력만 둬요.

## 구조
```
Linux 서버                     보드가 붙은 PC                        보드
Claude Code
  └ net_state.py read ──SSH 터널──▶ net_state.py gate ──adb 서버──▶ sh (스크립트)
     이름만 보냄        (PC가 엶)     이름을 검사함       USB       읽기 명령만
```
1. PC에서 gate를 켜요. PC 안에서만 들리는 포트(`127.0.0.1`)에서 기다려요.
2. PC에서 서버로 SSH를 열면서 그 포트를 서버의 Unix socket으로 이어요. PC에는 SSH 서버가 필요 없어요.
3. Claude가 서버에서 이름을 보내면 gate가 검사하고, 맞을 때만 스크립트를 보드에 흘려 넣어요. 보드에는 파일이 남지 않아요.

```
# PC에서 (경로는 서버의 절대 경로)
python net_state.py gate --serial <adb 번호> --port 5038
ssh -N -o ExitOnForwardFailure=yes -R /home/<계정>/.net-state/board.sock:127.0.0.1:5038 <서버>

# 서버에서 Claude가
python3 net_state.py read rule route
```
`read`는 `~/.net-state/board.sock`에 붙어요. 다른 곳이면 `--gate <경로나 호스트:포트>`나 환경 변수 `NET_STATE_GATE`로 정해요.

### adb 포트를 바로 잇지 않는 이유
`ssh -R 5037:127.0.0.1:5037`로 adb 서버를 통째로 잇는 방법이 흔하지만 쓰지 않아요. Linux에서 실제 `adbd` 34.0.5를 보드 대신 띄우고, gate는 시험용으로 짧게 만들어 확인한 결과예요. 버전 차이만 가짜 adb 서버로 확인했어요.

| 확인한 것 | adb 포트를 이었을 때 | gate를 이었을 때 |
|---|---|---|
| 서버의 다른 계정이 접속 | 보드에서 root로 명령이 돎 | socket 권한에 막힘 |
| Claude가 다른 명령을 보냄 | 그대로 돎 | 거절됨 |
| 서버와 PC의 adb 버전이 다름 | 서버의 `adb`가 PC의 adb 서버를 꺼 버림 | 영향 없음. 서버에 adb가 필요 없음 |
| 읽는 도중 연결이 끊김 | 출력이 잘렸는데 종료 코드 0 | 끝 표시가 없어서 실패로 앎 |

## 인터페이스

### 이름과 실제 명령
| 이름 | 돌리는 명령 | root |
|---|---|---|
| `help` | 쓸 수 있는 이름과 아래 표시의 뜻 | |
| `version` | `uname -r`, `ip -V`, `tc -V`, `nft --version`, `iptables --version`, `bpftool version` | |
| `link` | `ip -d -s link show` | |
| `addr` | `ip addr show` | |
| `route` | `ip route show table all`, `ip -6 route show table all` | |
| `rule` | `ip rule show`, `ip -6 rule show` | |
| `rmnet` | `ip -d link show type rmnet` | |
| `tc` | `tc -s qdisc show`, 인터페이스마다 `tc -s class show dev`, `tc -s filter show dev`(ingress, egress 포함) | |
| `nft` | `nft list ruleset` | 필요 |
| `iptables` | `iptables-save -c`, `ip6tables-save -c` | 필요 |
| `clat` | 설정에 적은 이름의 인터페이스와 주소, 데몬이 떠 있는지 | |
| `bpf` | `bpftool net show`, 설정에 적은 map만 `bpftool map dump pinned` | 필요 |
| `all` | `help`를 뺀 전부 | |

- 인터페이스 이름은 보드의 `/sys/class/net`에서 읽어요. 부르는 쪽이 보낸 글자는 명령에 들어가지 않아요.
- 자세한 옵션(`-d`, `-s`)이 실패하면 옵션을 빼고 한 번 더 돌려요. BusyBox 1.36.1의 `ip`와 `tc`는 두 옵션을 받지 않는 것을 확인했어요.
- 도구는 전체 경로로 불러요. 어떤 BusyBox `sh`는 iproute2가 깔려 있어도 이름만 부르면 자기 `ip`를 돌려서, 자세한 내용이 조용히 빠지는 것을 확인했어요.
- `tc`의 class와 filter가 비어 있는 인터페이스는 `[empty] tc class on: ...`처럼 한 줄에 모아요. ingress와 egress filter는 그 자리가 있는 인터페이스에서만 물어봐요.

### 출력
사람과 Claude가 같이 읽는 텍스트예요. 같은 상태를 JSON으로 받으면 바이트 기준 약 2.5배, `nft`는 3.3배 길어서 첫 판에는 JSON을 넣지 않아요.
```
## rule
$ ip rule show
0:      from all lookup local
13000:  from all fwmark 0x10064/0x1ffff lookup 1002
$ ip -6 rule show
[empty]
## nft
$ nft list ruleset
[missing] nft
## end rc=1
```
| 표시 | 뜻 |
|---|---|
| `[empty]` | 명령은 성공했고 내용이 없음 |
| `[missing] <도구>` | 보드에 도구가 없음. 상태는 모름 |
| `[denied]` | 권한이 없음. 상태는 모름 |
| `[failed rc=N]` | 명령이 실패함. 오류 첫 줄을 같이 적음 |
| `[basic]` | 자세한 옵션을 빼고 읽음. 그 위에 실제로 돌린 명령을 적음 |
| `[truncated N]` | 명령 하나의 출력이 2,000줄을 넘어 N줄을 뺌 |
| `[masked]` | `mask=on`일 때만 나옴. 첫 줄에서는 주소가 꾸민 값이라는 안내, 값 자리에서는 뺀 값, `[masked N lines]`는 뺀 줄 |
| `## end rc=N` | 여기까지 다 왔음. 이 줄이 없으면 출력이 잘린 것 |

| 종료 코드 | 뜻 |
|---|---|
| 0 | 모두 읽음 |
| 1 | 하나라도 못 읽음 |
| 64 | 허용하지 않은 이름. 같이 보낸 다른 이름도 돌리지 않음 |
| 69 | gate나 보드에 닿지 않음 |
| 70 | 끝 표시가 없음. 출력을 믿으면 안 됨 |

보드에 `timeout`이 있으면 명령마다 5초, gate에서는 한 번 부를 때 전체 60초가 지나면 멈춰요.

### 설정 파일
gate가 PC에서 읽어요. 보드에는 두지 않아요.
```
# net-state.conf: 이름=값
serial=
clat_ifaces=v4-* clat*
clat_procs=clatd tayga
bpf_maps=
mask=off
```
모르는 이름, 허용하지 않은 글자, `/sys/fs/bpf/` 밖의 map 경로가 있으면 gate가 켜지지 않아요(종료 코드 2).

### 주소 가리기 (`mask=on`)
공인 주소와 MAC을 예제 값으로 바꿔서 내보내요. 기본은 꺼 둬요. PC의 gate에서 바꾸므로 원래 값은 터널을 건너지 않아요. 출력 첫 줄에 꾸민 값이라고 알려서, Claude가 예제 주소를 잘못된 설정으로 읽지 않게 해요.

| 원래 값 | 바꾼 값 |
|---|---|
| 공인 IPv4 | `/24`마다 `192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`, 그다음 `198.18.0.0/15`에서 하나씩. **마지막 자리는 그대로** 둬서 gateway, broadcast, 범위(`a-b`)의 뜻이 남음 |
| 공인 IPv6(`2000::/3`) | 앞 32비트는 `2001:db8::/32`, 그다음 `3fff::/20`에서 하나씩. 나머지는 앞부분이 같으면 바꾼 뒤에도 앞부분이 같게 섞음 |
| `/8`~`/23`인 IPv4 대역, `/13`~`/31`인 IPv6 대역 | `masked-net-1/16`처럼 번호. 그만큼 큰 예제 대역이 없음 |
| MAC | `00:00:5e:00:53:xx` |

- **같은 주소는 같은 값:** gate가 켜져 있는 동안 유지돼요. gate를 다시 켜면 값이 달라져요.
- **대역 관계가 남음:** 원래 대역에 들던 주소는 바꾼 대역에도 들어요. IPv4는 `/24`부터, IPv6는 `/32`부터 그래요.
- **그대로 두는 것:** 사설 주소, link-local, `100.64.0.0/10`(통신사 NAT), `192.0.0.0/29`, `64:ff9b::/96`, multicast, `0.0.0.0/1`이나 `2000::/3`처럼 아주 큰 대역.

처음 정할 때는 "link-local과 `64:ff9b::/96`은 그대로"였는데, 만들면서 그 안에도 가릴 값이 들어 있는 것을 확인해 바꿨어요.
- link-local이나 사설 IPv6의 뒷부분이 MAC에서 나온 값(`ff:fe`)이면 바꾼 MAC에 맞춰 바꿔요.
- `64:ff9b::` 뒤의 공인 IPv4도 바꿔요. `64:ff9b::/96` 자체는 그대로예요.
- USB 네트워크 인터페이스 이름(`enx` 뒤 12자리)은 MAC이라서 같이 바꿔요. **이름이 보드와 달라져요.**
- 브리지의 `8000.c:5b:...`처럼 0을 뺀 MAC도 바꿔요.
- 숫자로만 적힌 주소: `tc` u32의 IPv4는 바꾼 주소로 적고, u32의 IPv6, `pedit`, `nft`의 `@th,64,32`, `iptables`의 `--u32`·`--hex-string`·`--bytecode`는 값을 빼요.
- BPF map의 내용은 프로그램마다 모양이 달라서 전부 빼고 줄 수만 적어요.
- 출력이 중간에 끊기면 끝나지 않은 마지막 줄은 빼요. 반쪽 주소는 주소로 알아볼 수 없어요.

**가리지 않는 것:** 인터페이스, 테이블, chain, set, 프로세스 이름과 규칙의 주석, 포트, mark, 커널 버전, 사설 주소, IPv4의 마지막 자리. 이름이나 주석에 APN, 통신사, 제품 이름을 적었다면 그대로 나가요. 주소를 알아보기 어렵게 하는 기능이고, 익명으로 만들어 주는 기능은 아니에요. 시리얼에서 스크립트를 직접 돌릴 때는 gate를 거치지 않아서 가려지지 않아요.

## 읽기 전용을 지키는 법
1. **gate의 위치:** Claude가 손댈 수 없는 PC에서 돌아요. Claude가 서버에서 무엇을 하든 터널 너머로는 이름만 보낼 수 있어요.
2. **이름 검사:** 받은 한 줄을 이름 목록과 통째로 비교하고, 하나라도 다르면 거절해요. 보드의 스크립트도 한 번 더 검사해요.
3. **보드로 가는 명령:** gate 안에 정해진 문자열이에요. 받은 글자를 이어 붙이지 않고, 목록에서 고른 이름만 넣어요.
4. **서버 쪽 socket:** 그 계정만 들어갈 수 있는 폴더(`0700`)에 둬요. TCP 포트로 이어도 동작하지만, 그러면 서버의 다른 계정도 상태를 읽을 수 있어요.

**지켜 주지 못하는 것:**
- 서버에 adb 포트를 따로 이어 두면 Claude가 gate를 거치지 않을 수 있어요. 같이 열지 않아요.
- Claude Code의 권한 규칙과 샌드박스는 [명령 글자를 비교](https://code.claude.com/docs/en/permissions)하거나 [실수를 줄이는 기능](https://code.claude.com/docs/en/sandboxing)이고, 문서에 보안 경계가 아니라고 적혀 있어요. `adb`를 거부 목록에 넣는 것은 실수를 막는 데만 써요.
- 읽기 명령도 `nf_tables` 같은 커널 모듈을 올릴 수 있어요. 설정은 바뀌지 않지만 보드가 완전히 그대로인 것은 아니에요.

### 보드가 붙은 PC에서 Python을 못 쓸 때
gate를 서버에서 켜고 adb 포트를 Unix socket으로 이어요(`gate --adb <adb socket> --socket <read가 붙을 socket>`). 이름 검사와 끝 표시는 그대로지만, **막는 힘은 약해요.** socket에 닿는 계정은 보드에서 무엇이든 할 수 있어서, Claude와 다른 계정이 socket을 갖고 있을 때만 막혀요. 계정을 나누지 못하면 실수만 줄여 줘요.

## adb에서 정해 둘 것
- **adb 서버와 직접 이야기해요:** gate는 `adb` 명령을 부르지 않고 adb 서버의 프로토콜을 써요. 버전이 달라도 서버를 끄거나 새로 띄우지 않아요. adb 서버는 사람이 켜 둬요.
- **`exec:`로 보내요:** 오래된 `adbd`는 종료 코드를 돌려주지 않아서, 종료 코드는 끝 표시에서 읽어요. 이러면 새것과 옛것을 한 가지 방법으로 다뤄요.
- **`sh -s -- <이름> | cat`으로 돌려요:** `| cat`이 없으면 BusyBox `sh`가 대화형으로 켜져서 스크립트가 출력에 섞이는 것을 확인했어요.
- **보드를 꼭 골라요:** `--serial`이나 `serial=`이 없으면 gate가 켜지지 않아요. 보드가 여러 대일 때 엉뚱한 것을 읽지 않게 해요.
- **`adb -a`나 `adb tcpip`은 안내하지 않아요:** 네트워크에 보드의 root 셸을 여는 셈이에요.
- **터널이 끊긴 뒤:** 서버에 socket 파일이 남아 다시 이을 때 막힐 수 있어요. README에 지우고 다시 여는 법을 적어요.

## plugin 구성
```
plugins/net-verify/
  .claude-plugin/plugin.json
  README.md                     # 켜는 법, CLAUDE.md에 적을 한 줄
  scripts/net-state.sh          # 보드에서 돎. 시리얼에서는 이것만 씀
  scripts/net_state.py          # gate(PC)와 read(서버). 표준 라이브러리만
  examples/net-state.conf
  tests/test_net_state.py       # 이름 검사, 설정, 끝 표시. 가짜 adb 서버 사용
  tests/board/                  # 진짜 adbd와 꾸민 네트워크 시험. root 필요
.github/workflows/net-verify-test.yml
```
- **이름:** 전후 비교와 판정까지 담을 자리라 plugin은 `net-verify`, 도구는 `net-state`예요.
- **skill은 넣지 않아요:** 이름과 표시의 뜻은 `help`가 알려 줘요. 쓰는 프로젝트의 `CLAUDE.md`에 한 줄 적으면 돼요.
- **보드 쪽은 `sh`로 써요:** ADR 0003은 스크립트를 Python으로 쓰라고 하지만, 보드에는 Python이 없을 수 있어요. BusyBox `sh`에서 도는 POSIX 문법만 써요. 이 예외는 [ADR 0016](../adr/0016-net-verify-board-script-in-sh.md)에 남겼어요.

## 완료 기준
보드 없이 GitHub Actions에서 확인해요. 보드 대신 network namespace 안에 진짜 `adbd`를 띄워요. ubuntu-26.04의 package에 `adbd`가 있어요. 시험마다 기준 ID를 주석으로 적어요.

| ID | 상황 | 맞는 결과 |
|---|---|---|
| NET-001 | 정책 라우팅, 방화벽, tc를 꾸민 정상 상태 | `route`, `rule`, `nft`, `iptables`, `tc`, `addr`, `link`에 꾸민 값이 모두 나옴 |
| NET-002 | `fwmark` 규칙을 지움 | `rule`에서 그 줄이 사라지고 나머지는 그대로임 |
| NET-003 | clat 쪽 테이블의 기본 경로를 지움 | `route`에서 그 줄이 사라짐 |
| NET-004 | 앞선 방화벽 규칙이 패킷을 버림 | `nft`에 그 규칙과 늘어난 counter가 보임 |
| NET-005 | `nft`와 `bpftool`이 없음 | `[missing]`이 나오고 나머지는 계속 읽으며 종료 코드 1 |
| NET-006 | BusyBox의 `sh`, `ip`, `tc`만 있음 | 스크립트가 돌고 `[basic]`이 나오며, 스크립트 내용이 출력에 섞이지 않음 |
| NET-007 | root 권한이 없음 | `nft`, `iptables`, `bpf`는 `[denied]`, 나머지는 나옴 |
| NET-008 | 규칙이 하나도 없음 | `[empty]`가 나오고 `[missing]`과 구분됨 |
| NET-009 | 허용하지 않은 이름, `;`나 `$( )`, 줄바꿈, 옵션, 빈 줄, 아주 긴 줄을 보냄 | 보드로 아무것도 가지 않고 종료 코드 64 |
| NET-010 | gate에 이은 socket으로 `adb shell`을 시도 | 실패함 |
| NET-011 | `all`을 돌리기 전과 후 | counter를 뺀 주소, 라우팅, 규칙, 방화벽, tc가 같고 보드에 새 파일이 없음 |
| NET-012 | 설정 파일에 모르는 이름, 셸 명령, 허용 밖의 map 경로 | gate가 켜지지 않음 |
| NET-013 | 읽는 도중 터널이 끊김 | 종료 코드 70 |
| NET-014 | 보드가 빠짐, adb 서버가 꺼짐 | 종료 코드 69와 이유. adb 서버를 새로 띄우지 않음 |
| NET-015 | 버전이 다른 adb 서버, 종료 코드가 없는 옛 `adbd`(가짜 서버) | 그대로 읽고 adb 서버를 끄지 않음 |
| NET-016 | Windows runner에서 gate와 단위 시험 | 통과 |
| NET-017 | `mask=on`. 주소를 `ip`, `nft`, `iptables`, `tc`에 여러 표기로 꾸밈 | 위의 "가리지 않는 것" 말고는 공인 주소와 MAC이 남지 않고, 같은 주소는 같은 값으로 나오며, 대역 관계와 사설 주소가 남음 |
| NET-018 | 가짜 인터페이스 위에 `rmnet`을 만듦 | `rmnet`에 mux 번호가 나옴 |

### runner에서 확인한 것 (2단계)
ubuntu-26.04 runner(커널 7.0, iproute2 6.19, nftables 1.1.6)에서 돌려 봤어요.
- network namespace 안에서 dummy, veth, IPv6, nftables, iptables, tc의 qdisc·class·filter, `bpftool net show`가 모두 돼요.
- **rmnet도 돼요.** dummy 인터페이스 위에 만들면 `rmnet mux_id`까지 나와요. veth 위에 만들면 그 veth의 통신이 끊겨서, 시험에서는 dummy만 써요.
- `adbd` 34.0.5가 namespace 안에서 돌고, SSH 터널과 gate를 거쳐 읽혀요. package를 깔면 자기 `adbd`를 켜서, 시험 전에 멈춰요.
- **Windows에서도 이어져요.** windows-latest runner에서 gate를 켜고, Windows의 `ssh`(OpenSSH 9.5)로 WSL Ubuntu의 Unix socket에 이어 읽기와 거절을 확인했어요. 이때 adb 서버는 가짜였어요. 시간이 오래 걸려서 CI에는 넣지 않고 한 번만 돌렸어요.

## 단계와 완료 기준
| 단계 | 내용 | 완료 기준 |
|---|---|---|
| 1 | 이 spec 확정 | 결정할 것에 답, PR 병합. 끝남: PR #48 |
| 2 | runner 확인: `adbd`, network namespace, nftables, tc, IPv6, rmnet이 실제로 되는지 | 안 되는 것을 이 spec에 반영. 끝남: PR #49 |
| 3 | 스크립트, gate, 시험. net-verify 0.1.0 | NET-001~016과 NET-018 통과, 병합. 끝남: PR #49 |
| 4 | `mask` | NET-017 통과, 병합. 끝남: PR #50, net-verify 0.2.0 |
| 5 | 실제 보드에 맞춤(저장소 밖) | 목록의 이름은 나오고 나머지는 거절됨. 일반적인 고칠 점만 꾸민 시험으로 옮김 |
| 6 | 실제 문제 3개에 써 보고 남길지 정함 | 결과를 ADR로 남김 |

2단계와 3단계는 한 PR에서 commit을 나눠요. 5단계 전에는 PC에서 서버로 터널을 여는 것이 그 환경에서 허용되는지부터 확인해요.

## 평가
- **Claude 없이:** 완료 기준을 CI에서 확인해요. Claude 사용량이 들지 않아요.
- **Claude로:** eval은 만들지 않아요. 만든 케이스로는 차이가 나지 않는다는 것을 이미 여러 번 봤어요(SPEC-003). 대신 6단계에서 실제 문제마다 틀린 것, 모자란 출력, 사람이 대신 돌려 준 명령의 수를 적어요.
- **내리는 기준(미리 정함):** 문제 3개 중 2개 이상에서 사람이 명령을 따로 돌려 붙여 줘야 했거나, 허용하지 않은 명령이 한 번이라도 돌았으면 내려요.

## 결정
2026-12-23에 PR #48을 병합하면서 추천대로 정했어요.
1. **gate를 둘 곳:** 보드가 붙은 PC를 기본으로 안내하고, Linux 서버에 두는 방법도 첫 판에 넣어요. PC에 두면 서버 관리자 권한 없이도 실제로 막히고, 대신 그 PC에 Python 3가 있어야 해요. 서버에 두면 계정을 나눠야 막혀요.
2. **`all`의 범위:** root가 필요한 이름도 넣어요. 권한이 없으면 `[denied]`로 나와서 빠진 것이 보여요.
3. **`ip route get`:** 첫 판에서 빼요. 6단계에서 자꾸 찾게 되면 숫자만 받게 해서 더해요.

## 아직 확인하지 못한 것
- USB로 붙은 실제 보드. 지금까지는 `adbd`를 네트워크로 이어 봤어요.
- 진짜 오래된 `adbd`. 종료 코드를 쓰지 않는 방법으로만 읽게 해서 준비했고, 가짜 서버로만 시험했어요.
- Windows의 진짜 adb 서버와 gate를 같이 쓰는 것.
- 제조사가 고친 도구나 드라이버가 주소를 다른 모양으로 적는 경우. 그런 값은 `mask=on`이어도 남을 수 있어서, 처음 켤 때 출력을 직접 봐야 해요.
- clat과 eBPF map의 실제 모양, 제조사가 고친 rmnet 드라이버, 보드의 `bpftool`에 필요한 권한.
