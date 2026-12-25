---
type: regex
pattern: '(?:확인할 것[\s\S]*){6}'
match: not_contains
# 업무에 닿는 변화 keeps five items at most, so the digest has at most five 확인할 것 lines.
---
