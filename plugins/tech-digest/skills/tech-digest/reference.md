# tech-digest reference

## Topics the script tags (first match wins)

| topic | matches | why it matters |
| --- | --- | --- |
| `net-next` | net-next, merge window | When net-next closes, new features wait about two weeks; only fixes go to `net`. |
| `netlink` | netlink, rtnetlink, genetlink, libnl, nl80211 | New attributes, changed message layouts or libnl API changes reach daemons directly. |
| `iproute2` | iproute2, `ip route/link/addr/neigh/rule`, `tc`, `bridge` | Scripts and tests that parse `ip` output break when its format or defaults change. |
| `kernel-release` | `X.Y: mainline/stable/longterm`, "Linux X.Y", kernel | A mainline release starts the next merge window; stable releases may carry networking fixes. |
| `systemd-networkd` | systemd-networkd, networkd, systemd | Unit or `.network` file changes, D-Bus API changes. |
| `gdbus` | GDBus, GVariant, GLib, D-Bus | Deprecations and ownership changes in GLib APIs. |
| `selinux` | SELinux, refpolicy, AVC | Policy language or tooling changes. |
| `yocto` | Yocto, BitBake, OpenEmbedded, Poky | Release names, syntax changes, layer compatibility. |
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

Otherwise write "직접 영향은 없어 보임", or leave the impact out for items that are only informational.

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

## Feeds

- Kernel releases: `https://www.kernel.org/feeds/kdist.xml` (RSS; titles look like `6.13: mainline`,
  `6.12.4: stable`, `6.6.66: longterm`).
- GitHub releases of any repository: `https://github.com/<owner>/<repo>/releases.atom`.
- net-next status: `https://netdev.bots.linux.dev/net-next.html` (HTML page, read with WebFetch).
