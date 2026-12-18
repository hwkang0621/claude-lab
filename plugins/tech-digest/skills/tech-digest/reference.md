# tech-digest reference

## Topics the script tags (first match wins, in this order)

| topic | matches | why it matters |
| --- | --- | --- |
| `net-next` | net-next, merge window | When net-next closes, new features wait about two weeks; only fixes go to `net`. |
| `mobile-datapath` | clat, clatd, 464xlat, nat46, nat64, rmnet, qmi, wwan, mhi, pdn, cellular, modem | The cellular datapath on the AP: rmnet devices per PDN, 464xlat translation (now often an eBPF program), modem control channels. |
| `netfilter` | nftables, nf_tables, nft, iptables, ip6tables, xtables, netfilter, conntrack | Rule syntax, `nft`/`iptables` output, iptables-nft behaviour and conntrack changes reach firewall and NAT setup code. |
| `ebpf` | eBPF, bpf, libbpf, bpftool, XDP, bpf-next | Program types, attach APIs (tc, XDP, cgroup), verifier limits and libbpf API changes reach BPF-based datapaths. |
| `netlink` | netlink, rtnetlink, genetlink, libnl, nl80211 | New attributes, changed message layouts or libnl API changes reach daemons directly. |
| `iproute2` | iproute2, `ip route/link/addr/neigh/rule`, `tc`, `bridge` | Scripts and tests that parse `ip` output break when its format or defaults change. |
| `kernel-release` | `X.Y: mainline/stable/longterm`, "Linux X.Y", kernel | A mainline release starts the next merge window; stable releases may carry networking fixes. |
| `systemd-networkd` | systemd-networkd, networkd, systemd | Unit or `.network` file changes, D-Bus API changes. |
| `gdbus` | GDBus, GVariant, GLib, D-Bus | Deprecations and ownership changes in GLib APIs. |
| `selinux` | SELinux, refpolicy, AVC | Policy language or tooling changes. |
| `yocto` | Yocto, BitBake, OpenEmbedded, Poky | Release names, syntax changes, layer compatibility. |
| `ai-agents` | A2A, Agent2Agent, modelcontextprotocol, agent protocol | Agent and tool protocols: new message types, transports or auth that agents and MCP servers must follow. |
| `claude-code` | Claude Code, skills, plugins, hooks, subagents, Bedrock, MCP | Changes to skill frontmatter, hook input, plugin manifests or `claude plugin eval` can break plugins in this repo. |
| `other` | none of the above | Usually left out unless the user asked for it. |

The feed's own title counts too, so every entry of a Claude Code releases feed is tagged `claude-code` even when
the entry is just `v9.0.2`.

## Breaking-change hint

The script marks `BREAKING?` when the text says: break(s/ing), incompatible, removed, deprecated, no longer,
renamed, now prints/requires/defaults/returns/fails, by default, net-next closed, merge window, `X.Y: mainline`,
security, CVE-…. Check the item: "removed a typo" is not breaking; a changed default output order is.

## What counts as touching the user's code

Say "영향 있음" only when the item names something the user's daemons or plugins use:
- netlink message parsing, libnl objects, `ip` output that scripts parse, `tc` qdisc options;
- GDBus/GVariant ownership rules, systemd-networkd D-Bus interfaces;
- SELinux policy syntax or tools used to build policy;
- Yocto release changes (override syntax, new required variables);
- Claude Code: `SKILL.md` frontmatter fields, hook input/output JSON, `plugin.json` or `marketplace.json` schema,
  `claude plugin validate` / `claude plugin eval` options.

- the cellular datapath: rmnet devices and their QMAP/checksum options, clat/464xlat setup (prefix discovery,
  tun or eBPF translation), per-PDN routing tables and policy rules;
- firewall and NAT setup: `nft` syntax and `nft -j` JSON output, iptables-nft vs legacy behaviour, conntrack
  zones and helpers;
- eBPF: tc/XDP/cgroup attach APIs, map types, libbpf API or skeleton changes, verifier limits;
- `tc` qdisc, filter and action options and output.

Otherwise write "직접 영향은 없어 보임", or leave the impact out for items that are only informational. In a weekly
digest such an item goes on one line under `그 밖에`, not under `업무에 닿는 변화`.

## Noise the script drops

- CI and bot posts: ci-bot, github-actions, buildbot, jenkins, "Build #N passed/failed", "workflow run",
  dependabot, renovate, any `[bot]` account.
- Merges whose line says nothing beyond `Merge branch 'x' (of y) (into z)` or "(no description)".
  A merge with a real description ("fix a use-after-free in rtnetlink …") is kept.
- Lines with no title.

## Doing it by hand (no Bash)

1. List the items with their dates and links.
2. Remove dated items outside the period (daily: the last day; weekly: the seven days ending on the given day).
3. Remove the noise above, then merge items with the same link or the same release version.
4. Tag topics with the table above and continue with step 3 of SKILL.md.

## AI items worth a 써 볼 방법 line

- Claude Code: new hook events or fields, subagent or skill options, plugin and marketplace features, MCP client
  features, eval or review tooling. Suggest where it fits: a hook that runs `checkpatch`/clang-format, a read-only
  review subagent for netlink or GVariant ownership, an MCP server around `ip`/`nft`/`tc` read commands.
- A2A and MCP: spec releases with new capabilities (task handling, streaming, auth). Suggest only uses that fit a
  single developer's tooling.
- Popular plugins: what the plugin does and which of its ideas could be copied into the reader's own plugins.

## Feeds

- Kernel releases: `https://www.kernel.org/feeds/kdist.xml` (RSS; titles look like `6.13: mainline`,
  `6.12.4: stable`, `6.6.66: longterm`).
- GitHub releases of any repository (libnl, libbpf, A2A, MCP spec, ...): `https://github.com/<owner>/<repo>/releases.atom`.
- net-next status: `https://netdev.bots.linux.dev/net-next.html` (HTML page, read with WebFetch).
- Commits of a GitHub branch: `https://github.com/<owner>/<repo>/commits/<branch>.atom`.
- netdev mailing list search as a feed: `https://lore.kernel.org/netdev/?q=<query>&x=A` (public-inbox Atom). The query
  must be URL-encoded, for example `?q=s%3Armnet+OR+s%3Awwan+d%3A7.days.ago..&x=A`. Each entry is one mail, so several versions of one patch
  series can appear; merge them into one item.
- cgit repositories (iproute2 on git.kernel.org, nftables and iptables on git.netfilter.org): `<repo URL>/atom/`.
