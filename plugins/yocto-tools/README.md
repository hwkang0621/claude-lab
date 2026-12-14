# yocto-tools

Yocto/BitBake helpers for embedded Linux work.

```
/plugin install yocto-tools --marketplace hwkang0621/claude-lab
```

- `bitbake-helper` skill: reads BitBake console output, task logs (`log.do_<task>`) and pasted `local.conf` /
  `.bb` / `.bbappend` lines, finds the failing recipe and task and the first real error, and proposes the smallest
  fix. It covers compile/link errors (missing `DEPENDS`), metadata that never applies (old `_append`/`_pn-` override
  syntax, `EXTERNALSRC`, dangling `.bbappend`), pseudo aborts, missing providers, QA issues, fetch and license
  checksums, non-deterministic hashes, sstate, disk and memory. Long notes are in
  `skills/bitbake-helper/reference.md`.

The skill runs `scripts/bb_log_scan.py` (Python 3 standard library only). It does not need a BitBake environment;
on a build host it also opens the task log that the console output points to. You can run it yourself:

```
python3 skills/bitbake-helper/scripts/bb_log_scan.py build.log
bitbake netcfgd 2>&1 | tee build.log | python3 skills/bitbake-helper/scripts/bb_log_scan.py --json
```

In a build environment the skill may also run read-only BitBake tools: `bitbake-getvar`, `bitbake-layers show-*`,
`bitbake-diffsigs` and `bitbake-dumpsig`. It never runs a build or a clean itself; it tells you which one to run.

## Tests
- Scanner unit tests: `python3 -I tests/test_bb_log_scan.py` (CI runs them in `validate.yml`).
- Evals: `evals/` holds `claude plugin eval` cases. They need Bash for the scanner, so grant it:
  `claude plugin eval . --ablation none --runs 1 --allow-tools Bash` (needs the sandbox; on Linux install `bubblewrap` and `socat`).
