# shape.sh

uplink의 내보내는 속도를 제한하고, 들어오는 GTP-U(UDP 2152)를 따로 분류하는 스크립트.

```
shape.sh <속도> [인터페이스]
```

- 인터페이스를 적으면 그 인터페이스에, 적지 않으면 `shape.conf`의 `IFACE`에 넣는다. 다른 인터페이스의 tc 설정은 바뀌지 않는다.
- 내보내는 쪽(root)에는 `tbf`를, ingress에는 pref 10 filter를 하나 둔다. 이미 있으면 새 값으로 바꾼다.
- ingress에는 다른 프로그램(qos-agent)의 filter(pref 100)가 이미 있고, 그대로 남는다.

`setup.sh`는 빈 network namespace에 시작 상태를 만든다. uplink는 `rmnet0`과 `rmnet1`이다.
