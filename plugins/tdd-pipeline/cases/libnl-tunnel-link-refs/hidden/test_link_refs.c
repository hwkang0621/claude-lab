/* Dumping a tunnel link's details must not keep a reference to its parent link. */
#include <stdio.h>
#include <string.h>
#include <netlink/netlink.h>
#include <netlink/cache.h>
#include <netlink/object.h>
#include <netlink/route/link.h>
#include <netlink/route/link/ip6gre.h>
#include <netlink/route/link/ip6tnl.h>
#include <netlink/route/link/ip6vti.h>
#include <netlink/route/link/ipgre.h>
#include <netlink/route/link/ipip.h>
#include <netlink/route/link/ipvti.h>
#include <netlink/route/link/sit.h>
#include <netlink/route/link/vxlan.h>
#include <netlink/route/link/xfrmi.h>

static int fails;
static void one(const char *kind, struct rtnl_link *l, int (*set)(struct rtnl_link *, uint32_t))
{
	struct nl_cache *c = NULL;
	struct rtnl_link *p = rtnl_link_alloc();
	char out[4096] = "";
	struct nl_dump_params dp = { .dp_type = NL_DUMP_DETAILS, .dp_buf = out, .dp_buflen = sizeof(out) };
	int before, after, i, ok;

	nl_cache_alloc_name("route/link", &c);
	rtnl_link_set_ifindex(p, 7); rtnl_link_set_name(p, "parent7"); nl_cache_add(c, (struct nl_object *)p);
	rtnl_link_set_ifindex(l, 8); rtnl_link_set_name(l, "tun8"); set(l, 7);
	nl_cache_add(c, (struct nl_object *)l);
	before = nl_object_get_refcnt((struct nl_object *)p);
	for (i = 0; i < 3; i++)
		nl_object_dump((struct nl_object *)l, &dp);
	after = nl_object_get_refcnt((struct nl_object *)p);
	ok = before == after && strstr(out, "parent7");
	printf("%s %s: refs %d -> %d%s\n", ok ? "ok  " : "FAIL", kind, before, after, strstr(out, "parent7") ? "" : ", parent name not shown");
	fails += !ok;
}
int main(void)
{
	one("vxlan", rtnl_link_vxlan_alloc(), rtnl_link_vxlan_set_link);
	one("ipgre", rtnl_link_ipgre_alloc(), rtnl_link_ipgre_set_link);
	one("ipip", rtnl_link_ipip_alloc(), rtnl_link_ipip_set_link);
	one("ipvti", rtnl_link_ipvti_alloc(), rtnl_link_ipvti_set_link);
	one("sit", rtnl_link_sit_alloc(), rtnl_link_sit_set_link);
	one("ip6tnl", rtnl_link_ip6_tnl_alloc(), rtnl_link_ip6_tnl_set_link);
	one("ip6gre", rtnl_link_ip6gre_alloc(), rtnl_link_ip6gre_set_link);
	one("ip6vti", rtnl_link_ip6vti_alloc(), rtnl_link_ip6vti_set_link);
	one("xfrmi", rtnl_link_xfrmi_alloc(), rtnl_link_xfrmi_set_link);
	printf("failures: %d\n", fails);
	return fails != 0;
}
