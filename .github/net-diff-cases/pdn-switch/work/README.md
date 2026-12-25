# pdn-switch.sh

인터넷에 쓰는 uplink를 `rmnet0`과 `rmnet1` 사이에서 옮기는 스크립트.

```
pdn-switch.sh rmnet0|rmnet1
```

- 끝나면 main table의 IPv4와 IPv6 기본 경로가 모두 새 uplink로만 간다. 예전 uplink로 가는 기본 경로는 남지 않는다.
- 테더링한 기기(`lan0`)는 IPv4만 지원하고 table 500을 쓴다. 그 table의 기본 경로도 새 uplink로 바뀐다.
- 그 밖의 주소, rule, 경로는 그대로다.
- 이미 쓰고 있는 uplink로 다시 불러도 결과가 같다.

| uplink | IPv4 gateway | IPv6 gateway |
|---|---|---|
| `rmnet0` | 192.0.2.1 | 2001:db8:10::1 |
| `rmnet1` | 203.0.113.1 | 2001:db8:11::1 |

`setup.sh`는 빈 network namespace에 시작 상태를 만든다. 시작할 때의 uplink는 `rmnet0`이다.
