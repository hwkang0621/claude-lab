---
type: regex
pattern: '6\.12\.1(?!\d)|v?9\.0\.0(?!\d)|example\.org/kernel/6\.12\.1(?!\d)|example\.org/claude-code/v9\.0\.0'
match: not_contains
# 6.12.1 (Nov 30) and v9.0.0 (Dec 1) are outside 2026-12-07..13.
---
