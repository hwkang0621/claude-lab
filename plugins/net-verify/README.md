# net-verify

`net-state`: lets Claude Code read an embedded Linux board's network state (routes, policy rules, firewall, tc, rmnet,
CLAT) over adb, and nothing else. For the usual case where Claude Code runs on a Linux machine and the board hangs off
another PC by USB. Design: [SPEC-005](../../docs/specs/SPEC-005-net-state.md).

```
/plugin install net-verify --marketplace hwkang0621/claude-lab
```

```
Linux machine                      PC that holds the board                    board
Claude Code
  └ net_state.py read ──SSH tunnel──▶ net_state.py gate ──adb server──▶ sh reads net-state.sh
     sends names only   (PC opens it)  checks the names       USB        fixed read commands
```

An adb shell on a development board is often root, and adb has no way to allow only some commands. So adb stays on the
PC. The gate takes a line of names, compares it with a fixed list and only then runs the script on the board. Nothing
is left on the board. If you can already run `ip` and `nft` on the target directly, you don't need this plugin.

## Set up

On the PC (Windows or Linux) you need adb, an SSH client, Python 3.8 or newer and a copy of `scripts/`. Check first
that opening a tunnel from that PC is allowed on its network.

1. Make a private folder on the Linux machine, once: `mkdir -m 700 ~/.net-state`
2. On the PC, start the gate. `adb devices` shows the serial.

   ```
   adb start-server
   python net_state.py gate --serial <serial>
   ```

3. In another window on the PC, open the tunnel. The path on the Linux machine has to be absolute.

   ```
   ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -R /home/<user>/.net-state/board.sock:127.0.0.1:5038 <host>
   ```

4. On the Linux machine: `python3 net_state.py read rule route`

If the tunnel broke, its socket file stays behind and the next `ssh` fails with "remote port forwarding failed". Remove
the file with `ssh <host> rm .net-state/board.sock` and open the tunnel again.

If the SSH server does not allow socket forwarding, use a port: `-R 127.0.0.1:5038:127.0.0.1:5038`, then
`read --gate 127.0.0.1:5038`. Other users of that machine can then read the board's network state too, but still not
change it.

**Do not forward the adb port itself** (`-R 5037:...`). Whoever reaches it gets the board's shell, and the gate no
longer protects anything.

## Tell Claude about it

The plugin adds no skill, so it costs no context. Put one line in the project's `CLAUDE.md`:

```
Board network state: `python3 <path>/net_state.py read <name>...` (read-only; `help` lists the names and marks).
```

To skip the question each time, allow that command in `.claude/settings.json`, and refuse adb as a guard against slips
(a permission rule matches command text and is not a security boundary):

```json
{ "permissions": { "allow": ["Bash(python3 <path>/net_state.py read *)"], "deny": ["Bash(adb *)"] } }
```

## Names and marks

`version link addr route rule rmnet tc nft iptables clat bpf all help`

| Mark | Meaning |
|---|---|
| `[empty]` | The command worked and there is nothing |
| `[missing] tool` | The board has no such tool; the state is unknown |
| `[denied]` | Not enough privilege; the state is unknown |
| `[failed rc=N]` | The command failed, with its first error line; the state is unknown |
| `[basic]` | Read without the detail options, which BusyBox tools lack |
| `[truncated N]` | N lines past the first 2,000 of one command were left out |
| `[masked]` | Only with `mask=on`: made up or left out to hide an address |
| `## end rc=N` | The output is complete. Without this line it was cut off |

Exit codes of `read`: 0 all read, 1 something could not be read, 64 name not allowed, 69 gate or board not reached,
70 output cut off.

## Settings

Copy [`examples/net-state.conf`](examples/net-state.conf) to the PC and start the gate with `--config <file>` to name
other CLAT interfaces and daemons or BPF maps to dump. The gate does not start when a setting is unknown or holds
anything but plain names.

### Hiding addresses

With `mask=on` the gate replaces public addresses and MACs before anything leaves the PC. It is off by default.

- One address gets the same value for as long as the gate runs, also across commands and inside IPv6 or hex notation.
- An address inside a network stays inside it, for networks from /24 (IPv4) and /32 (IPv6) on. Larger ones show as
  `masked-net-1/16`. The last byte of an IPv4 address stays.
- Private, carrier NAT (`100.64.0.0/10`), link-local and CLAT (`192.0.0.0/29`, `64:ff9b::/96`) addresses stay. A MAC or
  public IPv4 address inside one of them is still replaced.
- Interface names made from a MAC (`enx...`) change too, so they differ from the name on the board.
- BPF map contents and addresses written as bare numbers in places the gate cannot translate are left out.

**It does not hide names or comments** (interfaces, tables, chains, sets, processes), ports, marks or versions. An APN,
carrier or product name in one of those goes out as it is. A vendor tool may also print an address in a form the gate does
not know, so look through the output yourself the first time you rely on it.

## Other ways to use it

- **Serial console:** copy `scripts/net-state.sh` onto the board or paste it, run `sh net-state.sh rule route`, and
  give Claude the output.
- **No Python on the PC:** forward the adb server to a socket in your private folder on the Linux machine and run the
  gate there: `gate --adb <adb socket> --socket ~/.net-state/board.sock --serial <serial>`. This only guards against
  slips, unless the adb socket belongs to an account that Claude Code does not run as.

## What it does not promise

- Reading can load kernel modules such as `nf_tables`. No setting changes, but the board is not untouched.
- The output holds the board's real addresses and firewall rules, and Claude reads them. `mask=on` hides public addresses
  and MACs, within the limits above, and only through the gate: a script run by hand on a console masks nothing.

## Tests

`tests/test_net_state.py` needs no board, adb or root. `tests/board/test_board.py` runs a real `adbd` in a network
namespace and needs root; [`net-verify-test.yml`](../../.github/workflows/net-verify-test.yml) shows the packages.
Neither calls Claude.
