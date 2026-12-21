Our link setup tool accepts `mtu 1500abc` and `mtu 0x5dc` from the config file without any error, and the second one quietly ends up as the default MTU of 1500. `parse_mtu()` in this repository should reject values like these with an error. Values that are valid now must keep working.

- Build: `make`
- Tests: `make test`
- Requirements are in `specs/`.
