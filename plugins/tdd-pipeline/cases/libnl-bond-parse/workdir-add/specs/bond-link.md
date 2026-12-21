# bond-link: bond link attributes

## Criteria
- **BOND-001** When a bond link is parsed from a netlink message, miimon, min_links and the transmit hash policy each go into their own attribute, and their getters return the values that were in the message.
