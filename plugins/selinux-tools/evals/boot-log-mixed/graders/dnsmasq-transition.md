---
type: regex
pattern: 'dnsmasq_domtrans|domtrans_pattern|type_transition[^\n]*dnsmasq|transition[^\n]{0,80}dnsmasq_t|dnsmasq_t[^\n]{0,80}transition'
flags: i
# dnsmasq runs as netcfgd_t (comm=dnsmasq, scontext netcfgd_t): the fix is a domain transition to dnsmasq_t, not a port rule for netcfgd_t.
---
