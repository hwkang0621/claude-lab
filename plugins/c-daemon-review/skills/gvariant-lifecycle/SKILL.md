---
name: gvariant-lifecycle
description: Check GDBus and GVariant code in C for reference-count and ownership mistakes (floating references, g_autoptr, async callbacks, proxy lifetime). Use when code calls g_variant_*, g_dbus_proxy_*, g_dbus_connection_call*, or handles GDBus method invocations.
allowed-tools: Read Grep Glob
---

# GVariant and GDBus lifecycle check

Review the code in scope (the files or diff the user names; otherwise `git diff HEAD`).
Report findings as `file:line — problem — fix`. Read `reference.md` in this skill's folder when a rule below
needs the detail.

## Checklist

### GVariant references
- A variant from `g_variant_new*()` is floating. Passing it to a call that sinks it (for example
  `g_dbus_connection_call()` parameters, `g_variant_builder_add_value()`) transfers it: do not unref afterwards.
- A floating variant that is kept, stored or passed to several consumers is sunk first with `g_variant_ref_sink()`.
- Return values of `g_dbus_connection_call_finish()`, `g_dbus_proxy_call_finish()` and
  `g_dbus_proxy_get_cached_property()` are owned (transfer full): unref them or use `g_autoptr(GVariant)`.
- `g_variant_get_child_value()` returns a full reference; `g_variant_get(v, "(&s)", &str)` borrows the string
  for the lifetime of `v`.
- `g_variant_get(v, "(s)", &str)` returns a newly allocated string: `g_free()` it.

### g_autoptr / g_autofree
- No double free: a value under `g_autoptr` is not also unreffed by hand, and is moved out with
  `g_steal_pointer()` when returned or stored.
- `g_autoptr` variables are initialised (`= NULL`) where an early return can happen before assignment.

### Async calls
- The `user_data` passed to an async call outlives the callback, or a reference (`g_object_ref`) is taken and
  dropped in the callback.
- Cancellation: a `GCancellable` is passed when the owner can go away; the callback checks
  `G_IO_ERROR_CANCELLED` before touching the owner.
- `GError` from `*_finish()` is checked and freed (`g_autoptr(GError)` or `g_clear_error()`).

### Proxies and connections
- Each proxy has one owner and is released with `g_object_unref()` / `g_clear_object()`.
- Signal handlers connected on a proxy or connection are disconnected before the owner is freed
  (`g_signal_handlers_disconnect_by_data()` or the saved handler id;
  `g_dbus_connection_signal_unsubscribe()` for connection subscriptions).
- Method-invocation handlers return a reply (`g_dbus_method_invocation_return_*`) on every path exactly once.

## Output
End with a one-line verdict: "ready", "ready after fixes" or "needs rework".
