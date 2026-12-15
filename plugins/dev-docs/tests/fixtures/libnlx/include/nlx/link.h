/* Fake header written for dev-docs tests. */
#ifndef NLX_LINK_H
#define NLX_LINK_H

struct nlx_sock;

/**
 * Largest MTU nlx_link_set_mtu() accepts.
 */
#define NLX_MTU_MAX 9216

int nlx_link_set_mtu(struct nlx_sock *sk, int ifindex, unsigned int mtu);

#endif
