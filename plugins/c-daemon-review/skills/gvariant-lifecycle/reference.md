# GVariant ownership reference

| Call | What you get | What you must do |
| --- | --- | --- |
| `g_variant_new(...)` | floating ref | pass to a sinking call, or `g_variant_ref_sink()` to keep |
| `g_variant_ref_sink(v)` | full ref (sinks floating) | `g_variant_unref()` |
| `g_dbus_connection_call_sync/finish()` | full ref | `g_variant_unref()` |
| `g_dbus_proxy_get_cached_property()` | full ref or NULL | `g_variant_unref()` if non-NULL |
| `g_variant_get_child_value()` | full ref | `g_variant_unref()` |
| `g_variant_lookup_value()` | full ref or NULL | `g_variant_unref()` if non-NULL |
| `g_variant_get(v, "&s", ...)` | borrowed pointer | nothing; valid while `v` lives |
| `g_variant_get(v, "s", ...)` | new string | `g_free()` |
| `g_variant_iter_next(iter, "{sv}", &k, &val)` | new key + full ref | `g_free(k)`, `g_variant_unref(val)` each round |
| `g_variant_iter_loop(iter, ...)` | managed by the loop | free only if you `break` out early |

Add your own rules here as you learn them.
