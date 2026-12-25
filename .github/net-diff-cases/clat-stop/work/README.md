# clat.sh

IPv6만 되는 망에서 IPv4 앱이 쓸 CLAT 인터페이스를 켜고 끄는 스크립트.

```
clat.sh start <uplink>
clat.sh stop
```

- `start`는 `clat4` 인터페이스(192.0.0.4/32, MTU 1472)를 만들고, mark `0x464`가 붙은 패킷을 IPv4와 IPv6 모두 table 464로 보낸다. table 464에는 `clat4`로 가는 IPv4 기본 경로와, uplink로 가는 `64:ff9b::/96` 경로가 있다. `inet clat` table은 `clat4`로 나가는 TCP의 MSS를 줄인다.
- `stop`은 `start`가 넣은 것을 모두 없앤다. 끝나면 네트워크 상태가 `start` 전과 같다.
- uplink에 global IPv6 주소가 없으면 `start`는 오류를 내고 0이 아닌 값으로 끝난다. 이때도 네트워크 상태는 `start` 전과 같다.
- 이미 켜져 있으면 `start`는 아무것도 바꾸지 않고 오류를 낸다.

`setup.sh`는 빈 network namespace에 시작 상태를 만든다. 거기 있는 다른 프로그램의 설정은 이 스크립트가 건드리지 않는다.
