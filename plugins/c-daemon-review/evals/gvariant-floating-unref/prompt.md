---
description: gvariant-lifecycle should catch an unref of a floating GVariant that the call already sank, a leaked reply and GError, and a borrowed string kept past its variant.
tags: [gvariant, smoke]
runs: 2
max_turns: 6
timeout_seconds: 240
allowed_tools: [Read, Glob, Grep, Skill]
---

Please check this GDBus client code for memory problems. It asks a service for an interface state.

```c
#include <gio/gio.h>

struct client {
	GDBusConnection *conn;
	const gchar *state;
};

static void on_reply(GObject *src, GAsyncResult *res, gpointer user_data)
{
	struct client *c = user_data;
	GError *error = NULL;
	const gchar *state;
	GVariant *ret;

	ret = g_dbus_connection_call_finish(G_DBUS_CONNECTION(src), res, &error);
	if (!ret) {
		g_warning("GetState failed: %s", error->message);
		return;
	}

	g_variant_get(ret, "(&s)", &state);
	c->state = state;
}

void client_request_state(struct client *c, const char *iface)
{
	GVariant *params = g_variant_new("(s)", iface);

	g_dbus_connection_call(c->conn, "org.example.Netd", "/org/example/Netd",
			       "org.example.Netd", "GetState", params,
			       G_VARIANT_TYPE("(s)"), G_DBUS_CALL_FLAGS_NONE, -1,
			       NULL, on_reply, c);
	g_variant_unref(params);
}
```
