/* libnetlink receive loops with a last message that has no trailing padding. recvmsg/sendmsg/send
 * are wrapped, so no kernel is involved. */
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>
#include "libnetlink.h"

static char dgram[8][512];
static int dlen[8], dflags[8], ndgram, cur;

static ssize_t give(struct msghdr *m, int flags)
{
	size_t cap = m->msg_iovlen ? m->msg_iov[0].iov_len : 0;

	if (cur >= ndgram)
		return 0;	/* EOF */
	m->msg_flags = dflags[cur];
	if (m->msg_name)
		memcpy(m->msg_name, &(struct sockaddr_nl){ .nl_family = AF_NETLINK }, sizeof(struct sockaddr_nl));
	if (cap)
		memcpy(m->msg_iov[0].iov_base, dgram[cur], (size_t)dlen[cur] < cap ? (size_t)dlen[cur] : cap);
	return (flags & MSG_PEEK) ? dlen[cur] : dlen[cur++];
}
ssize_t __wrap_recvmsg(int fd, struct msghdr *m, int f) { return give(m, f); }
ssize_t __wrap_sendmsg(int fd, const struct msghdr *m, int f) { return m->msg_iov[0].iov_len; }

/* append a message with `pay` payload bytes; the datagram ends right after it, without padding */
static struct nlmsghdr *msg(int d, int type, int seq, int pay)
{
	struct nlmsghdr *n = (void *)(dgram[d] + NLMSG_ALIGN(dlen[d]));

	n->nlmsg_type = type;
	n->nlmsg_seq = seq;
	n->nlmsg_pid = 77;
	n->nlmsg_len = NLMSG_LENGTH(pay);
	dlen[d] = NLMSG_ALIGN(dlen[d]) + n->nlmsg_len;
	if (d >= ndgram)
		ndgram = d + 1;
	return n;
}

static struct rtnl_handle rth = { .fd = 99, .local = { .nl_family = AF_NETLINK, .nl_pid = 77 }, .seq = 5, .dump = 9 };
static int seen;
static int on_event(struct rtnl_ctrl_data *c, struct nlmsghdr *n, void *a) { return ++seen == *(int *)a ? -42 : 0; }
static int on_dump(struct nlmsghdr *n, void *a) { seen++; return 0; }

static int listen_unpadded(int pay)	/* every message is delivered, also in the next datagram */
{
	int want = 3;

	msg(0, 100, 0, 8); msg(0, 100, 0, pay); msg(1, 100, 0, 8);
	return rtnl_listen(&rth, on_event, &want) == -42 && seen == 3;
}
static int l1(void) { return listen_unpadded(13); }
static int l2(void) { return listen_unpadded(14); }
static int l3(void) { return listen_unpadded(15); }
static int d1(void)
{
	msg(0, 100, 9, 8); msg(0, 100, 9, 13); msg(1, 100, 9, 5); msg(2, NLMSG_DONE, 9, 4);
	return rtnl_dump_filter(&rth, on_dump, NULL) == 0 && seen == 3;
}
static int talk(int first_pay, int answer)	/* a stray message without padding, then the ack or answer */
{
	struct { struct nlmsghdr n; char b[16]; } req = { .n = { .nlmsg_len = NLMSG_LENGTH(4), .nlmsg_type = 1 } };
	struct nlmsghdr *ans = NULL;

	msg(0, 100, 1234, first_pay);
	if (answer)
		msg(1, 101, 6, 13);
	else
		msg(1, NLMSG_ERROR, 6, sizeof(struct nlmsgerr));
	if (rtnl_talk(&rth, &req.n, answer ? &ans : NULL))
		return 0;
	return !answer || (ans && ans->nlmsg_type == 101);
}
static int t1(void) { return talk(13, 0); }
static int t2(void) { return talk(5, 1); }
/* still an error: a header that claims more than the datagram, and trailing bytes that are no message */
static int e1(void) { int w = 9; msg(0, 100, 0, 8); msg(0, 100, 0, 8)->nlmsg_len += 40; rtnl_listen(&rth, on_event, &w); return 0; }
static int e2(void) { int w = 9; msg(0, 100, 0, 8); dlen[0] += 8; rtnl_listen(&rth, on_event, &w); return 0; }
static int e3(void) { msg(0, 100, 9, 8); dlen[0] += 8; rtnl_dump_filter(&rth, on_dump, NULL); return 0; }
static int e4(void) { struct { struct nlmsghdr n; char b[16]; } q = { .n = { .nlmsg_len = NLMSG_LENGTH(4) } }; msg(0, 100, 1234, 8)->nlmsg_len += 40; rtnl_talk(&rth, &q.n, NULL); return 0; }
/* cut by the kernel (MSG_TRUNC): an error return, not an exit */
static int u1(void) { int w = 9; msg(0, 100, 0, 8)->nlmsg_len += 40; dflags[0] = MSG_TRUNC; return rtnl_listen(&rth, on_event, &w) == -1 && seen == 0 && cur == 1; }
static int u2(void) { int w = 9; msg(0, 100, 0, 8); msg(0, 100, 0, 8); dlen[0] -= 16; dflags[0] = MSG_TRUNC; msg(1, 100, 0, 8); return rtnl_listen(&rth, on_event, &w) == -1 && seen == 1 && cur == 1; }

static int fails;
static void check(const char *name, int (*fn)(void), int want_exit1)
{
	int st;

	fflush(NULL);
	if (!fork()) {
		alarm(5);
		freopen("/dev/null", "w", stderr);
		_exit(fn() ? 0 : 3);
	}
	wait(&st);
	int ok = WIFEXITED(st) && WEXITSTATUS(st) == (want_exit1 ? 1 : 0);
	printf("%s %s%s\n", ok ? "ok  " : "FAIL", name, ok ? "" : WIFSIGNALED(st) ? " (signal)" : WEXITSTATUS(st) == 1 ? " (exit 1)" : " (wrong result)");
	fails += !ok;
}

int main(void)
{
	check("listen, 3 bytes short", l1, 0);
	check("listen, 2 bytes short", l2, 0);
	check("listen, 1 byte short", l3, 0);
	check("dump, unpadded last message", d1, 0);
	check("talk, unpadded message before the ack", t1, 0);
	check("talk, unpadded message before the answer", t2, 0);
	check("listen, length past the datagram still fatal", e1, 1);
	check("listen, trailing junk still fatal", e2, 1);
	check("dump, trailing junk still fatal", e3, 1);
	check("talk, length past the datagram still fatal", e4, 1);
	check("listen, cut datagram returns an error", u1, 0);
	check("listen, datagram cut inside the last header returns an error", u2, 0);
	printf("failures: %d\n", fails);
	return fails != 0;
}
