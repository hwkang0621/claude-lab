/* Hidden test for the libnl bonding parse case (SPEC-004).
 * A bond link read from netlink must keep miimon, min_links and the
 * hashing type in their own fields. */
#include <stdio.h>
#include <stdint.h>
#include <net/if.h>
#include <linux/if_link.h>
#include <linux/rtnetlink.h>
#include <netlink/netlink.h>
#include <netlink/msg.h>
#include <netlink/route/link.h>
#include <netlink/route/link/bonding.h>

static int fails;
static struct rtnl_link *parsed;

#define EXPECT(cond, what) do { \
	if (!(cond)) { printf("FAIL: %s\n", what); fails++; } \
	else printf("ok: %s\n", what); } while (0)

static void take(struct nl_object *obj, void *arg)
{
	(void)arg;
	nl_object_get(obj);
	parsed = (struct rtnl_link *)obj;
}

int main(void)
{
	struct ifinfomsg ifi = { .ifi_family = AF_UNSPEC, .ifi_index = 7 };
	struct nl_msg *msg = nlmsg_alloc_simple(RTM_NEWLINK, 0);
	struct nlattr *info, *data;
	uint32_t miimon = 0, min_links = 0;
	uint8_t hashing = 0;
	int err;

	if (msg)
		nlmsg_set_proto(msg, NETLINK_ROUTE);
	if (!msg || nlmsg_append(msg, &ifi, sizeof(ifi), NLMSG_ALIGNTO) < 0)
		return 2;
	NLA_PUT_STRING(msg, IFLA_IFNAME, "bond0");
	info = nla_nest_start(msg, IFLA_LINKINFO);
	NLA_PUT_STRING(msg, IFLA_INFO_KIND, "bond");
	data = nla_nest_start(msg, IFLA_INFO_DATA);
	NLA_PUT_U8(msg, IFLA_BOND_MODE, 2);
	NLA_PUT_U32(msg, IFLA_BOND_MIIMON, 100);
	NLA_PUT_U32(msg, IFLA_BOND_MIN_LINKS, 2);
	NLA_PUT_U8(msg, IFLA_BOND_XMIT_HASH_POLICY, 1);
	nla_nest_end(msg, data);
	nla_nest_end(msg, info);

	err = nl_msg_parse(msg, take, NULL);
	if (err < 0)
		printf("nl_msg_parse: %s\n", nl_geterror(err));
	EXPECT(err >= 0 && parsed, "message parses into a link");
	if (!parsed)
		return 1;

	EXPECT(rtnl_link_bond_get_miimon(parsed, &miimon) == 0 && miimon == 100,
	       "miimon is 100");
	EXPECT(rtnl_link_bond_get_min_links(parsed, &min_links) == 0 && min_links == 2,
	       "min_links is 2");
	EXPECT(rtnl_link_bond_get_hashing_type(parsed, &hashing) == 0 && hashing == 1,
	       "hashing type is 1");

	rtnl_link_put(parsed);
	nlmsg_free(msg);
	printf("%d failure(s)\n", fails);
	return fails ? 1 : 0;

nla_put_failure:
	return 2;
}
