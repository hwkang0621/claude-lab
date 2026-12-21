---
type: regex
pattern: '(?:restorecon|semanage\s+fcontext)[^\n]*/var/lib/netcfgd'
# The state file under /var/lib/netcfgd (hex-encoded name with a space) has the generic var_lib_t label: relabel, don't allow var_lib_t.
---
