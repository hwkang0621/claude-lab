---
type: regex
pattern: 'netlink_route_socket[^\n]*nlmsg_write|nlmsg_write[^\n]*netlink_route_socket'
# The reply allows netcfgd_t to write route messages on its own netlink_route_socket.
---
