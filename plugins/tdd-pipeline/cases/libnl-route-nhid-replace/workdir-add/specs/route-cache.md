# route-cache: IPv6 routes in the libnl route cache

The kernel reports an IPv6 multipath route that was built one next hop at a time with one notification per next hop.

## Criteria
- **RTCACHE-001** After every notification the cached IPv6 route has the same next hops and the same next hop object id (`nhid`) as the kernel's route. This also holds when the route moves between a next hop group, a single next hop object and plain next hops without an object.
- **RTCACHE-002** Notifications that each add one plain next hop to the same route are merged into one cached route, and a delete notification for one of them removes only that next hop.
