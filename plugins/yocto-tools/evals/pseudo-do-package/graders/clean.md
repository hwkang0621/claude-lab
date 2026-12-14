---
type: regex
pattern: '-c\s+clean\b|-c\s+cleanall\b|-c\s+cleansstate\b'
# The fix cleans this one recipe (bitbake -c clean netcfgd) rather than the whole build.
---
