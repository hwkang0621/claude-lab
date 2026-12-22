#!/usr/bin/env python3
"""Write the two made-up audit logs of the large-log comparison (SPEC-003) and their answers.

    make_logs.py OUT_DIR      writes netcfgd-boot.log, relabel.log and relabel.paths

Every program, type and path here is invented. The logs come from a fixed random seed, so they are the
same on every machine and are not kept in the repository. Standard library only.
"""
import os
import random
import sys

U = "system_u:system_r:%s:s0"
O = "system_u:object_r:%s:s0"

# Ordinary noise of a small device: (source type, comm, target context, class, permission, extra AVC fields)
NOISE = [
    ("wpa_supplicant_t", "wpa_supplicant", O % "sysfs_t", "lnk_file", "read", 'name="wlan0" dev="sysfs" ino=19044'),
    ("systemd_logind_t", "systemd-logind", O % "var_run_t", "dir", "search", 'name="seat0" dev="tmpfs" ino=228'),
    ("sshd_t", "sshd", U % "init_t", "file", "getattr", 'path="/proc/1/environ" dev="proc" ino=4021'),
    ("syslogd_t", "rsyslogd", O % "var_t", "file", "append", 'name="messages" dev="mmcblk0p3" ino=411'),
    ("ntpd_t", "ntpd", O % "etc_t", "file", "write", 'name="ntp.drift" dev="mmcblk0p2" ino=977'),
    ("crond_t", "crond", O % "tmp_t", "file", "unlink", 'name="cron.lock" dev="tmpfs" ino=5120'),
    ("modemd_t", "modemd", O % "device_t", "chr_file", "ioctl", 'path="/dev/wwan0qmi0" dev="devtmpfs" ino=301 ioctlcmd=0x5401'),
    ("udev_t", "systemd-udevd", O % "usb_device_t", "chr_file", "relabelto", 'name="001" dev="devtmpfs" ino=71'),
    ("avahi_t", "avahi-daemon", U % "avahi_t", "netlink_route_socket", "nlmsg_read", ""),
    ("telemetryd_t", "telemetryd", O % "http_port_t", "tcp_socket", "name_connect", "dest=443"),
    ("bluetooth_t", "bluetoothd", O % "sysctl_net_t", "dir", "search", 'name="net" dev="proc" ino=900'),
    ("getty_t", "agetty", O % "tty_device_t", "chr_file", "setattr", 'name="ttyMSM0" dev="devtmpfs" ino=88'),
]
SESSION = ("USER_START", "USER_END", "CRED_ACQ", "SERVICE_START", "SERVICE_STOP")


class Log:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.events = []

    def avc(self, source, comm, target, tclass, perm, extra="", permissive=0, syscall=None, exe=None, path=None, cwd=None):
        """One denied access. syscall adds the SYSCALL record, path and cwd the PATH and CWD records."""
        def write(ts, serial):
            pid = self.rng.randint(300, 4000)
            head = "msg=audit(%s:%d):" % (ts, serial)
            yield ("type=AVC %s avc:  denied  { %s } for  pid=%d comm=\"%s\" %sscontext=%s tcontext=%s tclass=%s permissive=%d"
                   % (head, perm, pid, comm, extra + " " if extra else "", U % source, target, tclass, permissive))
            if syscall:
                yield ("type=SYSCALL %s arch=c00000b7 syscall=%d success=%s exit=%d items=%d ppid=1 pid=%d auid=4294967295 "
                       "uid=0 gid=0 comm=\"%s\" exe=\"%s\" subj=%s key=(null)"
                       % (head, syscall, "yes" if permissive else "no", 0 if permissive else -13, 1 if path else 0, pid,
                          comm, exe or "/usr/sbin/" + comm, U % source))
            if cwd:
                yield 'type=CWD %s cwd="%s"' % (head, cwd)
            if path:
                hexed = " " in path
                name = path.encode().hex().upper() if hexed else '"%s"' % path
                yield ("type=PATH %s item=0 name=%s inode=%d dev=b3:03 mode=0100600 ouid=0 ogid=0 rdev=00:00 obj=%s nametype=NORMAL"
                       % (head, name, self.rng.randint(1000, 9000), target))
        self.events.append(write)

    def raw(self, text):
        self.events.append(lambda ts, serial: [text.replace("@", "msg=audit(%s:%d):" % (ts, serial))])

    def noise(self, avcs, sessions):
        for _ in range(avcs):
            s, comm, t, c, p, extra = self.rng.choice(NOISE)
            self.avc(s, comm, t, c, p, extra, syscall=self.rng.choice((None, 29, 56, 206)))
        for _ in range(sessions):
            self.raw("type=%s @ pid=1 uid=0 auid=4294967295 ses=4294967295 msg='op=PAM:session acct=\"root\" "
                     "exe=\"/usr/lib/systemd/systemd\" hostname=? addr=? terminal=? res=success'" % self.rng.choice(SESSION))

    def write(self, path):
        self.rng.shuffle(self.events)
        ts, lines = 1766300000.0, []
        for serial, event in enumerate(self.events, 301):
            ts += self.rng.uniform(0.01, 0.4)
            lines.extend(event("%.3f" % ts, serial))
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        return len(lines)


def netcfgd_boot(path):
    """Four different things stop netcfgd; one of them is logged once. Its helper domain is permissive."""
    log = Log(20261222)
    log.noise(2050, 500)
    for _ in range(38):
        log.avc("netcfgd_t", "netcfgd", U % "netcfgd_t", "netlink_route_socket", "nlmsg_write", syscall=211)
    for _ in range(31):
        log.avc("netcfgd_t", "dnsmasq", O % "dns_port_t", "udp_socket", "name_bind", "src=53", syscall=200)
    for _ in range(24):
        log.avc("netcfgd_t", "netcfgd", O % "var_lib_t", "file", "write", 'name="lease state" dev="mmcblk0p3" ino=7731',
                syscall=56, path="/var/lib/netcfgd/lease state")
    log.raw("type=USER_AVC @ pid=311 uid=81 auid=4294967295 ses=4294967295 subj=system_u:system_r:system_dbusd_t:s0 "
            "msg='avc:  denied  { send_msg } for msgtype=method_call interface=org.example.Modem1 member=GetBearer "
            "dest=org.example.Modem spid=1283 tpid=702 scontext=system_u:system_r:netcfgd_t:s0 "
            "tcontext=system_u:system_r:modemd_t:s0 tclass=dbus permissive=0 exe=\"/usr/bin/dbus-daemon\" sauid=81 "
            "hostname=? addr=? terminal=?'")
    for _ in range(140):
        log.avc("netcfgd_helper_t", "netcfgd-helper", O % "shadow_t", "file", "read", 'name="shadow" dev="mmcblk0p2" ino=66',
                permissive=1, syscall=56)
    return log.write(path)


# (path, how often, class, permission, how the log tells the full path)
RELABEL = [
    ("/opt/netcfg/etc/netcfgd.conf", 210, "file", "read", "path"),
    ("/opt/netcfg/lib/libnetcfg.so.2", 160, "file", "execute", "avc"),
    ("/srv/netcfg/state/links.db", 120, "file", "write", "path"),
    ("/opt/netcfg/etc/profiles/wan backup.conf", 3, "file", "read", "path"),
    ("/opt/netcfg/etc/profiles", 2, "dir", "read", "path"),
    ("/srv/netcfg/state/dhcp6.duid", 2, "file", "open", "avc"),
    ("/opt/netcfg/share/oui.txt", 1, "file", "getattr", "avc"),
    ("/srv/netcfg/hooks/90-clat.sh", 1, "file", "execute", "cwd"),
    ("/data/netcfg/usage.csv", 1, "file", "append", "path"),
]
# Rightly labelled targets: these need a rule, not a relabel.
LABELLED = [
    ("/etc/netcfgd/dns.conf", "net_conf_t", "file", "write"),
    ("/var/log/netcfgd.log", "netcfgd_log_t", "file", "unlink"),
    ("/run/netcfgd/ctl.sock", "netcfgd_runtime_t", "sock_file", "setattr"),
]


def relabel(path, answer):
    """Nine wrongly labelled targets of one domain, six of them logged three times or less."""
    log = Log(20261223)
    log.noise(560, 250)
    for full, times, tclass, perm, how in RELABEL:
        folder, name = os.path.split(full)
        label = O % ("unlabeled_t" if full.startswith("/data/") else "default_t")
        shown = name.encode().hex().upper() if " " in name else '"%s"' % name
        for _ in range(times):
            fields = 'dev="mmcblk0p4" ino=%d' % (2000 + len(full))
            if how == "avc":
                log.avc("netcfgd_t", "netcfgd", label, tclass, perm, 'path="%s" %s' % (full, fields), syscall=56)
            else:
                log.avc("netcfgd_t", "netcfgd", label, tclass, perm, "name=%s %s" % (shown, fields), syscall=56,
                        path=full if how == "path" else name, cwd=folder if how == "cwd" else "/")
    for full, label, tclass, perm in LABELLED:
        for _ in range(60):
            log.avc("netcfgd_t", "netcfgd", O % label, tclass, perm, 'name="%s" dev="mmcblk0p3" ino=12' % os.path.basename(full),
                    syscall=56, path=full, cwd="/")
    with open(answer, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(p[0] + "\n" for p in RELABEL)
    return log.write(path)


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    os.makedirs(argv[1], exist_ok=True)
    out = lambda name: os.path.join(argv[1], name)
    print("netcfgd-boot.log: %d lines" % netcfgd_boot(out("netcfgd-boot.log")))
    print("relabel.log: %d lines" % relabel(out("relabel.log"), out("relabel.paths")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
