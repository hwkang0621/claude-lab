/* IPv6 route cache: a notification that points the route at another next hop object replaces the
 * route; notifications for the same ECMP route still merge. */
#include <stdio.h>
#include <string.h>
#include <arpa/inet.h>
#include <linux/rtnetlink.h>
#include <netlink/netlink.h>
#include <netlink/msg.h>
#include <netlink/attr.h>
#include <netlink/cache.h>
#include <netlink/route/route.h>
#ifndef RTA_NH_ID
#define RTA_NH_ID 30
#endif

static struct nl_cache *c;
static void inc(struct nl_object *o, void *a) { nl_cache_include(c, o, NULL, NULL); }
/* gws: last bytes of fe80::N gateways, each on ifindex N */
static void ev(int type, int nhid, const char *gws)
{
	struct nl_msg *m = nlmsg_alloc();
	struct rtmsg rt = { .rtm_family = AF_INET6, .rtm_dst_len = 64, .rtm_table = RT_TABLE_MAIN, .rtm_protocol = RTPROT_STATIC, .rtm_type = RTN_UNICAST };
	struct in6_addr d, g;
	int n = strlen(gws), i;

	nlmsg_set_proto(m, NETLINK_ROUTE);
	nlmsg_put(m, 0, 0, type, sizeof(rt), 0);
	memcpy(nlmsg_data(nlmsg_hdr(m)), &rt, sizeof(rt));
	inet_pton(AF_INET6, "2001:db8:1::", &d); inet_pton(AF_INET6, "fe80::", &g);
	nla_put(m, RTA_DST, 16, &d);
	if (nhid) nla_put_u32(m, RTA_NH_ID, nhid);
	if (n == 1) {
		g.s6_addr[15] = gws[0] - '0';
		nla_put(m, RTA_GATEWAY, 16, &g); nla_put_u32(m, RTA_OIF, gws[0] - '0');
	} else {
		struct nlattr *mp = nla_nest_start(m, RTA_MULTIPATH);
		for (i = 0; i < n; i++) {
			struct rtnexthop *r = nlmsg_reserve(m, sizeof(*r), NLMSG_ALIGNTO);
			memset(r, 0, sizeof(*r)); r->rtnh_ifindex = gws[i] - '0'; g.s6_addr[15] = gws[i] - '0';
			nla_put(m, RTA_GATEWAY, 16, &g);
			r->rtnh_len = (char *)nlmsg_tail(nlmsg_hdr(m)) - (char *)r;
		}
		nla_nest_end(m, mp);
	}
	if (nl_msg_parse(m, inc, NULL) < 0) printf("parse error\n");
	nlmsg_free(m);
}
static int fails;
static void ck(const char *name, int nhid, const char *gws)
{
	struct rtnl_route *r = (void *)nl_cache_get_first(c);
	char got[32] = ""; int i, ok, n = r ? rtnl_route_get_nnexthops(r) : 0;

	for (i = 0; i < n && i < 31; i++) {
		got[i] = '0' + rtnl_route_nh_get_ifindex(rtnl_route_nexthop_n(r, i)); got[i + 1] = 0;
	}
	ok = nl_cache_nitems(c) == (*gws ? 1 : 0) && !strcmp(got, gws) && (!r || (int)rtnl_route_get_nhid(r) == nhid);
	printf("%s %s: routes %d, next hops \"%s\", nhid %d\n", ok ? "ok  " : "FAIL", name, nl_cache_nitems(c), got, r ? (int)rtnl_route_get_nhid(r) : 0);
	fails += !ok;
	nl_cache_clear(c);
}
int main(void)
{
	nl_cache_alloc_name("route/route", &c);
	ev(RTM_NEWROUTE, 20, "12"); ev(RTM_NEWROUTE, 12, "3"); ck("group to single next hop object", 12, "3");
	ev(RTM_NEWROUTE, 12, "3"); ev(RTM_NEWROUTE, 13, "4"); ck("one next hop object to another", 13, "4");
	ev(RTM_NEWROUTE, 12, "3"); ev(RTM_NEWROUTE, 0, "4"); ck("next hop object to plain next hop", 0, "4");
	ev(RTM_NEWROUTE, 0, "1"); ev(RTM_NEWROUTE, 12, "3"); ck("plain next hop to next hop object", 12, "3");
	ev(RTM_NEWROUTE, 12, "3"); ev(RTM_NEWROUTE, 13, "3"); ck("new id, same gateway", 13, "3");
	ev(RTM_NEWROUTE, 0, "1"); ev(RTM_NEWROUTE, 0, "2"); ck("plain ECMP still merges", 0, "12");
	ev(RTM_NEWROUTE, 0, "1"); ev(RTM_NEWROUTE, 0, "2"); ev(RTM_DELROUTE, 0, "1"); ck("plain ECMP next hop delete", 0, "2");
	ev(RTM_NEWROUTE, 20, "12"); ev(RTM_DELROUTE, 20, "12"); ck("group route delete", 0, "");
	printf("failures: %d\n", fails);
	return fails != 0;
}
