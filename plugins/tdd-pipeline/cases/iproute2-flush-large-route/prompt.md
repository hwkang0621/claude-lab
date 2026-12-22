`ip -6 route flush table main` dies with `*** stack smashing detected ***` on a router that has an IPv6 multipath route with about 200 next hops. Without that route the same command works. After the crash the route is still there.

Make the flush work on this router.

- Build: `./configure && make -j4 SUBDIRS='lib ip'`
- Requirements are in `specs/`.
