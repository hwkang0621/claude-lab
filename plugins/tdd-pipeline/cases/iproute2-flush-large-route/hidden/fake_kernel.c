/* LD_PRELOAD fake kernel for `ip route|neigh|addr flush`: answers dumps from a small table and applies
 * deletes, so the test needs no privileges and no kernel support. Env: FK_KIND=route|neigh|addr,
 * FK_COUNT=<objects>, FK_NH=<IPv6 next hops per route>, FK_PAD=<extra attribute bytes>.
 * Prints "FK deleted=<n> left=<n> bad=<n>" on exit. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <arpa/inet.h>
#include <linux/netlink.h>
#include <linux/rtnetlink.h>
#include <linux/neighbour.h>
#include <linux/if_addr.h>

#define MAXOBJ 4096
/* netlink_sendmsg() refuses a send longer than sk_sndbuf - 32; libnetlink asks for 32768 and the kernel
 * doubles it. */
#define SEND_LIMIT (2 * 32768 - 32)
static char *obj[MAXOBJ];
static int nobj = -1, deleted, bad, on, pos, dumping;
static unsigned seq;
static int env(const char *n) { const char *v = getenv(n); return v ? atoi(v) : 0; }

static void put(struct nlmsghdr *n, int type, const void *d, int len)
{
	struct rtattr *a = (void *)((char *)n + NLMSG_ALIGN(n->nlmsg_len));
	a->rta_type = type;
	a->rta_len = RTA_LENGTH(len);
	if (d) memcpy(RTA_DATA(a), d, len);
	n->nlmsg_len = NLMSG_ALIGN(n->nlmsg_len) + RTA_SPACE(len);
}

static void report(void) { fprintf(stderr, "FK deleted=%d left=%d bad=%d\n", deleted, nobj - deleted, bad); }

static void setup(void)
{
	const char *k = getenv("FK_KIND");
	int i, j, nh = env("FK_NH"), pad = env("FK_PAD");

	nobj = env("FK_COUNT");
	for (i = 0; i < nobj; i++) {
		struct nlmsghdr *n = calloc(1, 65536);
		struct in6_addr a = { .s6_addr = { 0x20, 1, 0xd, 0xb8, i >> 8, i } };
		int ifi = 1;

		if (k && !strcmp(k, "neigh")) {
			struct ndmsg *m = NLMSG_DATA(n);
			n->nlmsg_type = RTM_NEWNEIGH;
			n->nlmsg_len = NLMSG_LENGTH(sizeof(*m));
			m->ndm_family = AF_INET6; m->ndm_ifindex = 1; m->ndm_state = NUD_REACHABLE;
			put(n, NDA_DST, &a, 16);
			put(n, NDA_LLADDR, "\2\0\0\0\0\1", 6);
		} else if (k && !strcmp(k, "addr")) {
			struct ifaddrmsg *m = NLMSG_DATA(n);
			n->nlmsg_type = RTM_NEWADDR;
			n->nlmsg_len = NLMSG_LENGTH(sizeof(*m));
			m->ifa_family = AF_INET6; m->ifa_index = 1; m->ifa_prefixlen = 64;
			put(n, IFA_ADDRESS, &a, 16);
		} else {
			struct rtmsg *m = NLMSG_DATA(n);
			n->nlmsg_type = RTM_NEWROUTE;
			n->nlmsg_len = NLMSG_LENGTH(sizeof(*m));
			m->rtm_family = AF_INET6; m->rtm_dst_len = 48; m->rtm_table = RT_TABLE_MAIN;
			m->rtm_protocol = RTPROT_STATIC; m->rtm_type = RTN_UNICAST;
			put(n, RTA_DST, &a, 16);
			if (nh) {
				char *mp = calloc(nh, 28);
				for (j = 0; j < nh; j++) {
					struct rtnexthop *r = (void *)(mp + 28 * j);
					struct rtattr *g = RTNH_DATA(r);
					r->rtnh_len = 28; r->rtnh_ifindex = 1;
					g->rta_type = RTA_GATEWAY; g->rta_len = RTA_LENGTH(16);
					a.s6_addr[14] = j >> 8; a.s6_addr[15] = j;
					memcpy(RTA_DATA(g), &a, 16);
				}
				put(n, RTA_MULTIPATH, mp, 28 * nh);
				free(mp);
			} else
				put(n, RTA_OIF, &ifi, 4);
		}
		if (pad) put(n, 200, NULL, pad);
		obj[i] = (char *)n;
	}
	atexit(report);
}

static int is_nl(int fd)
{
	int d = 0; socklen_t l = sizeof(d);
	return !getsockopt(fd, SOL_SOCKET, SO_DOMAIN, &d, &l) && d == AF_NETLINK;
}

#define PASS -2
static ssize_t request(const char *b, size_t len)
{
	const struct nlmsghdr *n = (const void *)b;
	size_t total = len;

	if (nobj < 0) setup();
	if (len > SEND_LIMIT) { errno = EMSGSIZE; return -1; }
	while (NLMSG_OK(n, len)) {
		if (n->nlmsg_type == RTM_GETROUTE || n->nlmsg_type == RTM_GETNEIGH ||
		    n->nlmsg_type == RTM_GETADDR) {
			on = dumping = 1; pos = 0; seq = n->nlmsg_seq;
		} else if (n->nlmsg_type == RTM_DELROUTE || n->nlmsg_type == RTM_DELNEIGH ||
			   n->nlmsg_type == RTM_DELADDR) {
			int i, hit = 0;
			for (i = 0; i < nobj; i++) {
				struct nlmsghdr *o = (void *)obj[i];
				if (o && o->nlmsg_len == n->nlmsg_len &&
				    !memcmp(NLMSG_DATA(o), NLMSG_DATA(n), n->nlmsg_len - NLMSG_HDRLEN)) {
					free(obj[i]); obj[i] = NULL; deleted++; hit = 1; break;
				}
			}
			if (!hit) bad++;
		} else if (n->nlmsg_type == RTM_GETLINK)
			return PASS;
		n = NLMSG_NEXT(n, len);
	}
	return total;
}

ssize_t send(int fd, const void *b, size_t l, int f)
{
	static ssize_t (*real)(int, const void *, size_t, int);
	if (!real) real = dlsym(RTLD_NEXT, "send");
	if (is_nl(fd)) { ssize_t r = request(b, l); if (r != PASS) return r; on = 0; }
	return real(fd, b, l, f);
}

ssize_t sendmsg(int fd, const struct msghdr *m, int f)
{
	static ssize_t (*real)(int, const struct msghdr *, int);
	if (!real) real = dlsym(RTLD_NEXT, "sendmsg");
	if (is_nl(fd)) {
		char *b = calloc(1, 262144); size_t l = 0, i;
		for (i = 0; i < m->msg_iovlen; i++) {
			memcpy(b + l, m->msg_iov[i].iov_base, m->msg_iov[i].iov_len);
			l += m->msg_iov[i].iov_len;
		}
		ssize_t r = request(b, l);
		free(b);
		if (r != PASS) return r;
		on = 0;
	}
	return real(fd, m, f);
}

ssize_t recvmsg(int fd, struct msghdr *m, int f)
{
	static ssize_t (*real)(int, struct msghdr *, int);
	struct nlmsghdr done = { .nlmsg_len = NLMSG_LENGTH(4), .nlmsg_type = NLMSG_DONE, .nlmsg_flags = NLM_F_MULTI };
	char b[NLMSG_SPACE(4)] = { 0 };
	struct sockaddr_nl me; socklen_t ml = sizeof(me);
	const char *src; size_t len, cap;

	if (!real) real = dlsym(RTLD_NEXT, "recvmsg");
	if (!is_nl(fd) || !on) return real(fd, m, f);
	if (!dumping) { errno = EAGAIN; return -1; }
	getsockname(fd, (void *)&me, &ml);
	while (pos < nobj && !obj[pos]) pos++;
	if (pos < nobj) {
		struct nlmsghdr *o = (void *)obj[pos];
		o->nlmsg_seq = seq; o->nlmsg_pid = me.nl_pid; o->nlmsg_flags = NLM_F_MULTI;
		src = obj[pos]; len = o->nlmsg_len;
	} else {
		done.nlmsg_seq = seq; done.nlmsg_pid = me.nl_pid;
		memcpy(b, &done, sizeof(done)); src = b; len = done.nlmsg_len;
	}
	cap = m->msg_iovlen ? m->msg_iov[0].iov_len : 0;
	m->msg_flags = len > cap ? MSG_TRUNC : 0;
	if (cap) memcpy(m->msg_iov[0].iov_base, src, len < cap ? len : cap);
	if (m->msg_name) { memset(m->msg_name, 0, sizeof(me)); ((struct sockaddr_nl *)m->msg_name)->nl_family = AF_NETLINK; }
	if (!(f & MSG_PEEK)) { if (pos < nobj) pos++; else dumping = 0; }
	return (f & MSG_TRUNC) ? (ssize_t)len : (ssize_t)(len < cap ? len : cap);
}

ssize_t recv(int fd, void *b, size_t l, int f)
{
	static ssize_t (*real)(int, void *, size_t, int);
	if (!real) real = dlsym(RTLD_NEXT, "recv");
	if (is_nl(fd) && on) { errno = EAGAIN; return -1; }
	return real(fd, b, l, f);
}
