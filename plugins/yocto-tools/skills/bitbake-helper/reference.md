# bitbake-helper reference

Sections match the scanner's hint ids. Paths assume poky defaults (`TMPDIR = ${TOPDIR}/tmp`). Recipe and layer
names here (`netcfgd`, `meta-example`) are examples.

## Where things are

| What | Where |
|---|---|
| Task log / script | `tmp/work/<arch>/<pn>/<pv>-<pr>/temp/log.do_<task>` (symlink to the newest `.<pid>`), `run.do_<task>` |
| Source, build, install dirs | `S`, `B`, `D` (`image/`) under the same work dir; `bitbake-getvar -r <pn> S` |
| Recipe sysroot | `recipe-sysroot/` and `recipe-sysroot-native/` in the work dir |
| Final value of a variable | `bitbake-getvar -r <pn> VAR` (3.4+); older: `bitbake -e <pn> \| grep -E '^VAR='` |
| Which layers / appends apply | `bitbake-layers show-layers`, `show-appends`, `show-overlayed`, `show-recipes <pn>` |
| Interactive shell in the task env | `bitbake -c devshell <pn>` |
| Rerun one task | `bitbake -c <task> -f <pn>` (then rebuild normally: `-f` marks later tasks stale) |

## Override syntax (Yocto 3.4 honister and later)

| Old (≤ 3.3) | New |
|---|---|
| `FOO_append = " x"` | `FOO:append = " x"` |
| `FOO_remove = "x"` | `FOO:remove = "x"` |
| `FOO_pn-netcfgd = "..."` | `FOO:pn-netcfgd = "..."` |
| `RDEPENDS_${PN} = "..."` | `RDEPENDS:${PN} = "..."` |
| `FILES_${PN}-dev` | `FILES:${PN}-dev` |
| `do_install_append() {` | `do_install:append() {` |

`_append`/`_prepend`/`_remove` with the old syntax stop the parse with "contains an operation using the old override
syntax". Plain overrides (`_pn-foo`, `_${PN}`, `_<machine>`) do **not** fail: they define another variable that
nothing reads, which is why a setting "does nothing". poky ships `scripts/contrib/convert-overrides.py` to convert a
layer; review its output, it can over-convert names that contain an underscore.

## externalsrc (EXTERNALSRC ignored or misbehaving)

Checklist, in order:

1. The class is inherited: `INHERIT += "externalsrc"` in `local.conf`, or `inherit externalsrc` in the recipe or a
   `.bbappend`. Setting `EXTERNALSRC` alone does nothing.
2. The override names the recipe's real `PN` and uses `:` on 3.4+: `EXTERNALSRC:pn-netcfgd = "/home/dev/src/netcfgd"`.
   A `-native` or `nativesdk-` variant has its own `PN`.
3. The path is absolute and exists on the build host.
4. If set in a `.bbappend`, the append matches the recipe version (`netcfgd_%.bbappend`) and its layer is in
   `bblayers.conf` (`bitbake-layers show-appends | grep -A3 netcfgd`).
5. Verify: `bitbake-getvar -r netcfgd EXTERNALSRC` prints the path, and `bitbake -n netcfgd` (dry run) shows no
   `do_fetch`/`do_unpack`/`do_patch` for it.

Notes: the source tree is used as is, so `SRC_URI` patches are not applied. By default externalsrc puts `B` in a
separate directory under the work dir; set `EXTERNALSRC_BUILD` to the source tree only when the build must happen
in place. A
build directory inside the source tree from another build (an in-tree `cmake` run) confuses cmake/autotools: remove
it. `devtool modify <pn>` creates a workspace layer with all of this correctly set, and `devtool reset <pn>` undoes it.

## pseudo-abort / pseudo-other

pseudo is BitBake's fakeroot: it records owner, mode and inode of files created in fakeroot tasks (`do_install`,
`do_package`, `do_rootfs` …) in a database under the work dir. An abort with "path mismatch" or "inode mismatch"
means the files changed behind pseudo's back:

- the recipe or a class writes into `${D}` from a non-fakeroot task (`do_compile:append`, a `python` task without
  `fakeroot`), or copies/hard-links files between `${D}` and another dir with host tools;
- someone edited the work dir by hand, or a host tool (an IDE indexer, `rsync`, a backup) touched it;
- an `EXTERNALSRC` tree or a work dir is shared by two build directories.

Fix: `bitbake -c clean <pn>` and rebuild; then remove the cause (do `${D}` work in `do_install`, mark custom tasks
that touch `${D}` with `do_mytask[fakeroot] = "1"`). Paths that legitimately change outside pseudo can be listed in
`PSEUDO_IGNORE_PATHS`; that is for directories outside the work dir, not for silencing `${D}`.

Other pseudo failures (unknown or unsupported calls, the server failing to start) usually mean the build host is
newer than the release's pseudo supports: check the host distro against the release's supported list, update to the
latest point release of the same branch, or build in a container of a supported distro (for example the Yocto CROPS
containers).

## dangling-bbappend

"No recipes available for: .../netcfgd_1.4.bbappend": the append's version no longer matches the recipe
(`netcfgd_2.0.bb`). Rename it `netcfgd_%.bbappend` (matches any version) or to the exact version. If the recipe
moved to a layer that is not in `bblayers.conf`, add that layer. `BB_DANGLINGAPPENDS_WARNONLY = "1"` only hides
the problem.

## missing-provider / recipe-skipped / multiple-providers

- `Nothing PROVIDES 'libfoo' (but .../netcfgd_1.0.bb DEPENDS on ...)`: find the recipe (`bitbake-layers
  show-recipes '*foo*'`, the OpenEmbedded layer index) and add its layer, or fix the name (`libnl` provides
  `libnl`, the package names differ: `libnl-3`, `libnl-genl-3` …). `Nothing RPROVIDES` is the same for run time.
- `was skipped: incompatible with machine ...` → `COMPATIBLE_MACHINE`; `has a restricted license` →
  `LICENSE_FLAGS_ACCEPTED` (older: `LICENSE_FLAGS_WHITELIST`); `missing required distro feature` → `DISTRO_FEATURES`.
- Two providers: `PREFERRED_PROVIDER_virtual/kernel = "linux-example"`, or `PREFERRED_VERSION_<pn>`.

## missing-header / missing-library / host-contamination

- `fatal error: netlink/netlink.h: No such file or directory`: add the providing recipe to `DEPENDS`
  (`DEPENDS += "libnl"`), and use `pkg-config` (`inherit pkgconfig`) instead of hard-coded `-I/usr/include/...`.
  Check the header reached the sysroot: `ls tmp/work/.../recipe-sysroot/usr/include/libnl3`.
- `cannot find -lnl-3`: `DEPENDS` again; `undefined reference to` with the library present: link order or a
  missing `-l` in the build system.
- `No GNU_HASH in the ELF binary ... [ldflags]`: the build system drops `LDFLAGS`; pass it through rather than
  setting `INSANE_SKIP`.
- Hard-coded `/usr/include`, `/usr/lib`, `gcc` or `CC=` in a Makefile bypass the cross toolchain; use `${CC}`,
  `${CFLAGS}`, `${LDFLAGS}` and `EXTRA_OEMAKE`.

## qa

The tag at the end names the check. Common ones:

| Tag | Usual fix |
|---|---|
| `installed-vs-shipped` | add the paths to `FILES:${PN}` (or a sub-package), or stop installing them |
| `file-rdeps` | add the runtime dependency (`RDEPENDS:${PN} += "bash"`) or drop the script interpreter |
| `ldflags` | pass `LDFLAGS` to the linker |
| `already-stripped` | stop the build system stripping (`INSTALL_STRIP` / `-s`); BitBake strips and keeps debug info |
| `dev-so` / `dev-elf` | put the `.so` symlink in `${PN}-dev`, real libraries in `${PN}` |
| `host-user-contaminated` | `chown -R root:root ${D}` in `do_install`, or install with `install -o root` |
| `buildpaths` | the build path leaked into a file; fix the build flags (`-fdebug-prefix-map` is set by default) |

`INSANE_SKIP:${PN} += "<tag>"` is a last resort and should come with a comment saying why.

## fetch / license-checksum

- Git: `SRCREV` must exist on the branch named in `SRC_URI` (`;branch=main`, or `;nobranch=1`); `protocol=https`
  for public hosts. Behind a proxy, `export http_proxy https_proxy` in the shell that runs BitBake.
- Checksum mismatch: the upstream tarball changed or the URL now returns an HTML page. Verify before updating
  `SRC_URI[sha256sum]`.
- `LIC_FILES_CHKSUM` changed: read the license diff, then update `md5=` (and `beginline=`/`endline=`). Don't copy
  the new checksum without reading what changed.

## hash-mismatch / setscene

- "basehash value changed ... metadata is not deterministic": a variable used by the task changes between parses
  (`${DATE}`, `${TIME}`, an absolute path, a Python function returning random or time values). Exclude it from the
  hash: `do_compile[vardepsexclude] += "DATETIME"`, or compute it inside the task.
- What changed between two builds: `bitbake-diffsigs -t <pn> <task>`; one signature: `bitbake-dumpsig`.
- Setscene (sstate restore) failures are retried by building from source. Repeated failures from a shared mirror:
  check `SSTATE_MIRRORS`; `bitbake -c cleansstate <pn>` clears only that recipe's local sstate.

## oom / disk-full / lock

- Out of memory: lower `BB_NUMBER_THREADS` and `PARALLEL_MAKE` in `local.conf` (`PARALLEL_MAKE = "-j 4"`), or
  limit a single heavy recipe with `PARALLEL_MAKE:pn-<pn>`.
- Disk: `INHERIT += "rm_work"` (with `RM_WORK_EXCLUDE += "<pn>"` for the recipe being debugged), and keep
  `DL_DIR` / `SSTATE_DIR` on a disk with room. `BB_DISKMON_DIRS` stops the build before the disk fills.
- Lock or server errors: another `bitbake` is running in the same build dir (`ps aux | grep bitbake`); a stale
  `bitbake.lock` / `bitbake.sock` remains only after a crash and can be removed when no bitbake process is running.
