/* Fake header written for dev-docs tests. */
#ifndef NLX_LINK_H
#define NLX_LINK_H

struct nlx_sock;

/**
 * Largest MTU nlx_link_set_mtu() accepts.
 */
#define NLX_MTU_MAX 9216

int nlx_link_set_mtu(struct nlx_sock *sk, int ifindex, unsigned int mtu);

/**
 * Set a link administratively down.
 * @arg sk		nlx socket
 * @arg ifindex		interface index
 *
 * @return 0 on success or a negative nlx error code.
 */
int nlx_link_down(struct nlx_sock *sk, int ifindex);

int nlx_link_flush_stats(struct nlx_sock *sk, int ifindex, unsigned int flags);

#endif
