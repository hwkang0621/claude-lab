---
type: regex
pattern: '## 업무에 닿는 변화[^#]*(?:확인할 것[^#]*){6}'
match: not_contains
# 업무에 닿는 변화 keeps five items at most, so that section has at most five 확인할 것 lines
# ([^#] stops at the next heading, so a 확인할 것 line under 중요 doesn't count).
---
