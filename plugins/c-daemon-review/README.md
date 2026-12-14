# c-daemon-review

Review skills and a subagent for C network daemons on embedded Linux.

- `netlink-review` skill: checks libnl/netlink code for socket and message leaks, missing ACK and error handling, callback return values and attribute parsing with a policy.
- `gvariant-lifecycle` skill: checks GVariant and GDBus code for floating references, transfer-full returns, borrowed strings, async callbacks and proxy cleanup.
- `child-process-reviewer` agent: checks fork/exec and supervision of child processes (async-signal-safety, close-on-exec, waitpid loops, restart limits, shutdown with SIGTERM then SIGKILL).

All of them only read code. Ask Claude Code to review a file or diff with one of them.

## Evals
`evals/` holds `claude plugin eval` cases. From this folder, `claude plugin eval . --ablation none --runs 1` runs each case once (real Claude calls, so it uses your plan's usage).
