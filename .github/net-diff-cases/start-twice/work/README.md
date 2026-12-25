# policyd

PDN마다 mark가 붙은 패킷을 정해진 table로 보내는 데몬. 설정은 `pdns.json`에 있다.

- 시작하면 PDN마다 rule 하나, table 안에 그 인터페이스로 가는 기본 경로 하나, 인터페이스가 없어졌을 때 다른 table로 새지 않게 막는 `unreachable` 기본 경로(metric 4096) 하나를 넣고 `ready`를 찍는다.
- 이미 떠 있을 때 다시 시작하면 옛 프로세스를 `SIGKILL`로 끝내고 이어받는다. 비정상 종료된 뒤에 다시 시작해도 된다. 어느 쪽이든 rule과 경로는 처음 한 번 시작했을 때와 같다. rule의 pref는 커널이 정하므로 달라져도 된다.
- `SIGTERM`을 받으면 넣은 것을 모두 없애고 끝난다. 네트워크 상태는 시작하기 전과 같다.

`setup.sh`는 빈 network namespace에 시작 상태를 만든다. 거기 있는 다른 프로그램의 설정은 이 데몬이 건드리지 않는다.
