# tech-digest

A skill that writes a short Korean digest of technical news for a network daemon developer: Linux kernel releases, net-next status, netlink and iproute2 changes, systemd-networkd, GDBus, SELinux, Yocto and Claude Code releases.

Run it as `/tech-digest:tech-digest daily` or `weekly` and give it feed items, release notes or Slack messages. It picks the few items that matter, puts breaking changes first, and gives every item its source link.

## Evals
`evals/` holds `claude plugin eval` cases. From this folder, `claude plugin eval . --ablation none --runs 1` runs each case once (real Claude calls, so it uses your plan's usage).
