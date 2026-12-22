---
name: bitbake-helper
description: Find why a Yocto/BitBake build fails or a setting is ignored, and give the smallest fix. Use when the user shares or points to BitBake output or a task log ("ERROR: <recipe>-<ver>-r0 do_<task>:", "Logfile of failure stored in", log.do_compile / log.do_package, "Nothing PROVIDES", "No recipes available for", "QA Issue", pseudo abort or path mismatch, basehash/taskhash or sstate errors), or asks why a local.conf, .bb or .bbappend setting such as EXTERNALSRC, SRC_URI, DEPENDS or an :append does not take effect.
allowed-tools:
  - Read
  - Grep
  - Glob
  - Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/bb_log_scan.py" *)
  - Bash(python "${CLAUDE_SKILL_DIR}/scripts/bb_log_scan.py" *)
  - Bash(py -3 "${CLAUDE_SKILL_DIR}/scripts/bb_log_scan.py" *)
  - Bash(bitbake-getvar *)
  - Bash(bitbake-layers show-*)
  - Bash(bitbake-diffsigs *)
  - Bash(bitbake-dumpsig *)
---

# Fix a BitBake failure

BitBake output is long and the first `ERROR:` line is rarely the cause. The cause is in one task's log, in the
first tool error inside it, or in metadata that never reached the recipe. Find that one thing, then give the
smallest change that fixes it.

## 1. Get the output

- Pasted text or a file path: use it as is.
- Console output names the task log: `ERROR: Logfile of failure stored in: .../temp/log.do_<task>.<pid>`. On the
  build host, read that file; elsewhere ask the user for the part of it from the top to the first error.
- A setting that "does nothing": ask for (or read) the lines where it is set (local.conf, the .bb, every .bbappend)
  and the Yocto release (`kirkstone`, `scarthgap` …), because syntax and tools changed in 3.4 (honister).

## 2. Scan with the script (always, before answering)

Run the scanner on whatever the user gave, even when it is only a few lines and the cause looks obvious. It checks
things that are easy to miss by eye: old override syntax in every pasted conf/recipe line, whether EXTERNALSRC is
inherited and actually applied, every failed task among many `ERROR:` lines, and for each one its
own first and last tool errors (it opens the task log when that is on this machine). It prints a few KB even for a
log of 100,000 lines, with line numbers to read around. Base the answer on its output:

```
python3 "${CLAUDE_SKILL_DIR}/scripts/bb_log_scan.py" build.log
python3 "${CLAUDE_SKILL_DIR}/scripts/bb_log_scan.py" - <<'EOF'
<pasted output, conf or recipe lines>
EOF
```

If `python3` is not found or only opens the Microsoft Store (common on Windows, where the python.org installer adds
`python` and `py` but no `python3`), run the same command with `python`, and if that fails too, with `py -3`. Use
the first one that works for the rest of the session.

`--json` gives machine-readable output, `--no-follow` skips opening task logs. Exit 1 means nothing BitBake-like
was found: say so and ask for the console output or the task log. If Bash or Python is unavailable, do the same by
hand: failed task from `ERROR: <pf> do_<task>:` or `Summary: N task failed`, then the first `error:` in its log.

## 3. Find the cause

Go through the hints the script printed; each has a section in [reference.md](reference.md). The common ones:

- **Compile, configure or link errors** (`missing-header`, `missing-library`, first tool errors). The first tool
  error in the task log is the cause; later ones follow from it. A missing header or library is almost always a
  missing `DEPENDS` (build time) as opposed to `RDEPENDS:${PN}` (run time). Build-system flags that point at
  `/usr/include` or `/usr/lib` (`host-contamination`) must use the sysroot instead.
- **Metadata that does not apply** (`old-override-in-config`, `externalsrc*`, `dangling-bbappend`). Check what
  BitBake actually sees before changing anything:
  `bitbake-getvar -r <recipe> <VAR>` (shows the value and every file that set it), `bitbake-layers show-appends`,
  `bitbake-layers show-layers`. Since 3.4 an override uses `:` (`EXTERNALSRC:pn-foo`, `DEPENDS:append`); the old
  `EXTERNALSRC_pn-foo` is silently a different variable that nothing reads.
- **EXTERNALSRC ignored**: needs `INHERIT += "externalsrc"` in local.conf (or `inherit externalsrc` in a
  bbappend), the `:pn-<recipe>` override with the recipe's real `PN`, and an absolute path. Proof that it applies:
  `do_fetch`, `do_unpack` and `do_patch` no longer run for that recipe. `devtool modify <recipe>` sets all of this up.
- **pseudo abort / path mismatch** (`pseudo-abort`) in `do_install`, `do_package` or a rootfs task: files under the
  recipe's `${D}` or `${WORKDIR}` were created or changed outside a fakeroot task (by a host tool, another task, a
  manual edit, or a source tree shared with another build). Fix: `bitbake -c clean <recipe>` and rebuild, then make
  the recipe write `${D}` only from `do_install`, and don't share a work dir or an in-place EXTERNALSRC build
  (`EXTERNALSRC_BUILD` = the source tree) between build directories. Don't delete the pseudo database by hand.
- **Dependencies and providers** (`missing-provider`, `recipe-skipped`, `multiple-providers`): which layer should
  provide it and whether it is in `bblayers.conf`; the `was skipped:` line gives the reason (`COMPATIBLE_MACHINE`,
  `LICENSE_FLAGS_ACCEPTED`, a missing `DISTRO_FEATURES` entry).
- **Fetch, license, QA, hash, sstate, disk, memory**: see [reference.md](reference.md).

Prefer fixing the recipe or a `.bbappend` in the user's own layer over editing a layer they do not own (poky,
meta-openembedded, a vendor BSP).

## 4. Answer

- **What failed:** recipe, task and the one line that shows the cause (quote it).
- **Why:** the cause in a sentence, with the evidence (the hint, the log line, the `bitbake-getvar` output).
- **Fix:** the exact lines to change and in which file (conf, recipe or a `.bbappend` in their layer), smallest
  first. Name the release-specific syntax if it matters.
- **Check:** the command that proves it (`bitbake-getvar ...`, `bitbake -c <task> -f <recipe>`, then the task log).

Clean only what the cause needs: `bitbake -c clean <recipe>` for a stale workdir or pseudo state,
`bitbake -c cleansstate <recipe>` only when sstate for that recipe is suspected. Never suggest deleting the whole
`tmp/`, `sstate-cache/` or `downloads/` as a first step; it costs hours and hides the cause.
