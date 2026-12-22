# netlink-receive: receiving datagrams in lib/libnetlink.c

## Criteria
- **NLRECV-001** The last message of a datagram may come without trailing padding. libnetlink handles it like any other message and goes on with the next datagram, whether the caller listens for events, dumps, or waits for the answer to a request.
- **NLRECV-002** A message whose length goes past the end of the datagram, and trailing bytes that are not a message, are still fatal: an error on stderr and exit status 1.
- **NLRECV-003** When the kernel cut the datagram (`MSG_TRUNC`) and its last message is incomplete, listening returns an error to the caller and does not exit.
