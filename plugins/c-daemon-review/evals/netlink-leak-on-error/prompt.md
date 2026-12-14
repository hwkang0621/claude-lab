---
description: netlink-review should catch a socket leak on an error path, a leaked nl_addr and strerror(errno) used for libnl errors.
tags: [netlink, smoke]
runs: 2
max_turns: 6
timeout_seconds: 240
allowed_tools: [Read, Glob, Grep, Skill]
---

Can you review this function before I merge it? It adds an IPv4 address to an interface with libnl.

```c
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <netlink/netlink.h>
#include <netlink/route/addr.h>

int add_ipv4(int ifindex, const char *cidr)
{
	struct nl_sock *sk = nl_socket_alloc();
	struct rtnl_addr *addr;
	struct nl_addr *local;
	int err;

	if (!sk)
		return -NLE_NOMEM;

	err = nl_connect(sk, NETLINK_ROUTE);
	if (err < 0) {
		fprintf(stderr, "connect failed: %s\n", strerror(errno));
		return err;
	}

	addr = rtnl_addr_alloc();
	err = nl_addr_parse(cidr, AF_INET, &local);
	if (err < 0)
		goto out;

	rtnl_addr_set_ifindex(addr, ifindex);
	rtnl_addr_set_local(addr, local);
	err = rtnl_addr_add(sk, addr, 0);

out:
	rtnl_addr_put(addr);
	nl_socket_free(sk);
	return err;
}
```
