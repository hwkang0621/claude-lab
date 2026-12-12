---
name: netlink-review
description: Review C/C++ code that uses libnl or raw netlink (rtnetlink, genetlink) for leaks, error handling and callback mistakes. Use when a diff or file touches nl_socket_*, nl_msg, nlmsg_*, rtnl_*, genl_*, nl_cache_* or NETLINK_ROUTE sockets.
allowed-tools: Read Grep Glob
---

# Netlink review

Review the netlink code in scope (the files or diff the user names; otherwise `git diff HEAD`).
Report findings as `file:line — problem — fix`, most severe first. Say "no findings" when there are none.

## Checklist

### Ownership and leaks
- Every `nl_socket_alloc()` has a matching `nl_socket_free()` on every exit path, including error paths.
- Every `nlmsg_alloc*()` is freed with `nlmsg_free()` unless it was handed to a call that takes ownership.
  `nl_send_auto()` does NOT free the message; `nl_send_sync()` DOES.
- Objects from `rtnl_link_get_kernel()`, `rtnl_link_alloc()`, `rtnl_addr_alloc()`, `rtnl_route_alloc()`
  are released with the matching `*_put()`.
- Caches: `nl_cache_free()` (or `nl_cache_mngr_free()`); objects taken out of a cache with `nl_cache_get_first()`
  are borrowed, objects from `*_get()` lookups hold a reference that needs `*_put()`.
- `nl_addr_parse()` / `nl_addr_build()` results are released with `nl_addr_put()`.

### Error handling
- libnl calls return negative `NLE_*` codes: check `< 0`, and log with `nl_geterror(err)`, not `strerror(errno)`.
- Raw netlink: check `nlmsg_type == NLMSG_ERROR` and read `struct nlmsgerr`'s `error` (negative errno; 0 is an ACK).
- `NLM_F_ACK` is set when the code waits for an ACK, and the ACK is actually received and checked.
- `NLE_DUMP_INTR` / `NLM_F_DUMP_INTR` on dumps is handled by retrying the dump, not ignored.

### Callbacks
- Valid-message callbacks return `NL_OK`, `NL_SKIP` or `NL_STOP` deliberately; `NL_STOP` ends the receive loop.
- `nla_parse()` / `genlmsg_parse()` results are checked before any `nla_get_*()`; every attribute pointer is
  checked for NULL before use, and lengths are validated with an `nla_policy` table.
- Callback `arg` pointers outlive the receive loop that uses them.

### Sockets and threads
- A socket is not shared across threads without a lock; event sockets (multicast groups) are separate from
  request sockets.
- Sequence checking (`nl_socket_disable_seq_check`) is disabled only on notification sockets.
- Receive buffer size (`nl_socket_set_buffer_size`) is set for sockets that receive large dumps or bursts,
  and `ENOBUFS`/`NLE_NOMEM` on receive triggers a resync.

## Output
End with a one-line verdict: "ready", "ready after fixes" or "needs rework".
