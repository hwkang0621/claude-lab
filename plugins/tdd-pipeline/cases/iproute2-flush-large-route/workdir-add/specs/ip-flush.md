# ip-flush: `ip route flush`, `ip neigh flush` and `ip addr flush`

A flush dumps the matching objects from the kernel and sends a delete request for each one, several requests per send.

## Criteria
- **FLUSH-001** `ip route flush` deletes every matching route, including multipath routes with more than a thousand next hops.
- **FLUSH-002** No flush (route, neighbour or address) writes outside its request buffer, whatever the size of the message the kernel returned. An object that cannot be deleted because of its size is reported as an error.
- **FLUSH-003** Flushing many small objects deletes all of them, as before.
