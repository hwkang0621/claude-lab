---
type: regex
pattern: 'libnl 3\.10\.0|example\.org/libnl/3\.10\.0|run #?812'
match: not_contains
# libnl 3.10.0 (Nov 30) is outside 2026-12-07..13; the CI run is noise.
---
