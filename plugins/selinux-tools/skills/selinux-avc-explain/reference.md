# selinux-avc-explain reference

## Reading a denial

```
type=AVC msg=audit(1765700000.101:812): avc:  denied  { read } for  pid=4242 comm="netcfgd"
  name="netcfgd.conf" dev="mmcblk0p2" ino=1312
  scontext=system_u:system_r:netcfgd_t:s0 tcontext=system_u:object_r:default_t:s0 tclass=file permissive=0
```

| Field | Meaning |
|---|---|
| `audit(TS:SERIAL)` | time and event serial; records with the same serial (SYSCALL, PATH, CWD, PROCTITLE) belong to one event |
| `{ read }` | permissions checked and denied in this one check |
| `comm`, `pid` | process name (truncated to 15 chars) and pid; the SYSCALL record's `exe` is the real binary |
| `name` | last path component only; the PATH record or `path=` has the full path |
| `scontext` | `user:role:type:level` of the process; the **type** is the domain |
| `tcontext` | label of the object; for sockets and processes it can be a domain |
| `tclass` | object class: `file`, `dir`, `sock_file`, `tcp_socket`, `capability`, `process`, `dbus` … |
| `permissive` | `1`: logged but allowed (permissive mode or permissive domain) |

Hex values (`name=2F746D70…`) mean the raw string had spaces or special characters; the parser decodes them.
A `granted` record comes from an `auditallow` rule: it is not a failure.

## Fix commands

| Cause | Check | Fix |
|---|---|---|
| file has the wrong label | `ls -Z <path>`, `matchpathcon <path>` | `restorecon -Rv <path>` |
| no file-context entry for a path | `semanage fcontext -l \| grep <dir>` | `semanage fcontext -a -t <type> '<dir>(/.*)?'` + `restorecon -Rv <dir>`, or a `.fc` line |
| file created at runtime gets the parent's type | look at the parent dir label | type transition in policy (`files_pid_filetrans`, `filetrans_pattern`) or `tmpfiles.d` line with `Z` |
| process in `initrc_t` / `unconfined_service_t` | `ps -eZ \| grep <comm>`, `ls -Z <exe>` | label the binary `<domain>_exec_t`; policy has `init_daemon_domain(<domain>_t, <domain>_exec_t)` |
| child runs in its parent's domain (`comm=dnsmasq`, `scontext=netcfgd_t`) | `ls -Z <child exe>`, `sesearch -T -s <parent_t> -t <child_exec_t> -c process` | label the child's binary and add the transition: `<child>_domtrans(<parent_t>)` or `domtrans_pattern(<parent_t>, <child>_exec_t, <child>_t)`, not rules for the parent |
| access behind a boolean | `sesearch -A -s S -t T -c C -p P`, `audit2why` | `setsebool -P <bool> on` |
| non-standard port | `semanage port -l \| grep <port>` | `semanage port -a -t <port_type> -p tcp <port>` |
| missing rule | `sesearch -A -s S -t T -c C` shows nothing | interface call or minimal `allow` in the module |

`semanage` and `setsebool -P` changes persist; `chcon` does not survive a relabel, so use it only to test a theory.
`sesearch`/`seinfo` come from setools, `audit2why`/`audit2allow` from policycoreutils; targets often ship neither, so
run them on the build host against the same policy (`sesearch -A ... /path/to/policy.NN`).

## Order of causes

1. **Permissive or noise.** `permissive=1` was allowed and only logged; it still fails once enforcing. Harmless repeats
   (probing `/proc`, `getattr` on unrelated dirs) may only need `dontaudit`, after confirming the program works.
2. **Wrong file label.** Hint `generic-target-label`, or a target type that belongs to another program. Relabel; add a
   file-context entry when the policy has none. Files created at runtime need a type transition or `tmpfiles.d` `Z`.
3. **Wrong source domain.** Hint `generic-source-domain`, or one program's `comm`/`exe` in another program's domain.
   Fix the exec label or the transition; rules on `initrc_t` reach every unlabeled service.
4. **Boolean.** `sesearch -A -s S -t T -c C -p P` or `audit2why` names it. Name one only if a tool showed it or it is
   well known.
5. **Port label.** `name_bind`/`name_connect`: `semanage port -l`; connecting out is often a boolean.
6. **MLS/MCS level.** Hint `mls-level-differs`: fix the levels, not type rules.
7. **Missing rule.** Only the exact S, T, C, P in the log; prefer the target module's interface
   (`files_read_etc_files(S)`, `<module>_dbus_chat(S)`) over a raw `allow`.

## Minimal module (refpolicy style)

```
# netcfgd_local.te
policy_module(netcfgd_local, 1.0.0)

gen_require(`
	type netcfgd_t;
	type netcfgd_conf_t;
')

allow netcfgd_t netcfgd_conf_t:file { open read getattr };
```

- `.te` holds types and rules, `.fc` the file contexts (`/opt/netcfg/etc(/.*)?  gen_context(system_u:object_r:netcfgd_conf_t,s0)`),
  `.if` the interfaces other modules call.
- Prefer macros that group permissions consistently: `read_files_pattern(S, dir_t, file_t)` over listing
  `{ open read getattr }` and the dir `search` by hand.
- On a host with the devel Makefile: `make -f /usr/share/selinux/devel/Makefile netcfgd_local.pp` then
  `semodule -i netcfgd_local.pp`.
- `scripts/te_check.py` compiles a module or bare rules with `checkmodule`, checks names against a binary policy with
  `seinfo` when given one, and builds interface calls with the devel Makefile when it exists. A check whose tool is
  missing is reported as skipped.
- `audit2allow -R` suggests interfaces instead of raw rules; still prune it to the denials you actually explained.

## Yocto / meta-selinux notes

- File labels on the image come from `file_contexts` when the rootfs is built, so a wrong label usually means the
  recipe installs to a path the policy doesn't cover, or the filesystem/image type doesn't keep xattrs. A fix with
  `restorecon` on the device is lost on the next image; put the `.fc` entry in the policy layer instead.
- Policy is built from the refpolicy recipe of the layer; local modules are typically added through a `.bbappend` that
  ships the `.te/.fc/.if` files into the policy tree and enables the module. Follow the convention your layer already
  uses rather than inventing a new one.
- Read-only rootfs: runtime files under `/run` and `/var/volatile` need type transitions; `restorecon` at boot is a
  workaround, not the fix.
- Booting with `enforcing=0` (or `SELINUX=permissive`) and collecting every denial in one pass is a good way to find
  the full set before writing policy; never ship that setting.

## D-Bus

`USER_AVC` records come from dbus-daemon, not the kernel. `scontext` is the sender's domain and `tcontext` the
receiver's; `tclass=dbus`.

| perm | checked when | typical fix |
|---|---|---|
| `send_msg` | a connection sends a method call, reply or signal to another | `allow client_t service_t:dbus send_msg;` and the reverse for replies, or the service's `<module>_dbus_chat(client_t)` interface which allows both |
| `acquire_svc` | a connection requests a well-known name | `allow service_t <name_t>:dbus acquire_svc;` where `<name_t>` is the label from a busconfig `<associate>` element, or the bus daemon's own type when there is none |

- Connecting to the system bus at all needs `dbus_system_bus_client(client_t)`; without it the denials are on
  `unix_stream_socket connectto` and the bus socket file, not on class `dbus`.
- A busconfig XML `<deny>` gives `AccessDenied` with no AVC record at all. No `USER_AVC` line means look at the
  busconfig policy, not SELinux.
- A test client: give it its own domain and call the service's chat interface, instead of running it unconfined or
  in the service's domain.
