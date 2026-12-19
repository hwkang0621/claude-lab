/* Fake library source written for dev-docs tests. */
#include <nlx/link.h>

/**
 * @defgroup link Links
 * Functions that read and change links of the made-up nlx family. A link is
 * addressed by its interface index; names are resolved by the caller.
 * @{
 */

static int send_simple(struct nlx_sock *sk, int cmd)
{
	return 0;
}

/**
 * Change the MTU of a link.
 * @arg sk		nlx socket from nlx_sock_alloc()
 * @arg ifindex		interface index of the link
 * @arg mtu		new MTU, at most NLX_MTU_MAX
 *
 * The link must be down. The request is sent as NLX_CMD_SETMTU and the
 * function waits for the acknowledgement.
 *
 * @return 0 on success, -NLX_EBUSY if the link is up, -NLX_ERANGE if mtu
 *         is larger than NLX_MTU_MAX.
 */
int nlx_link_set_mtu(struct nlx_sock *sk, int ifindex,
		     unsigned int mtu)
{
	return send_simple(sk, 0);
}

/**
 * Read the feature mask of a link.
 * @arg sk		nlx socket
 * @arg ifindex		interface index
 * @arg mask		where to store the NLX_FEAT_* bits
 *
 * @return 0 on success or a negative nlx error code.
 */
int nlx_link_get_features(struct nlx_sock *sk, int ifindex, uint32_t *mask)
{
	*mask = 0;
	return 0;
}

int nlx_link_flush_stats(struct nlx_sock *sk, int ifindex,
			 unsigned int flags)
{
	if (flags & ~NLX_FLUSH_ALL)
		return -NLX_EINVAL;
	return send_simple(sk, NLX_CMD_FLUSHSTATS);
}

int
nlx_link_down(struct nlx_sock *sk, int ifindex)
{
	return send_simple(sk, 0);
}

/** @} */
