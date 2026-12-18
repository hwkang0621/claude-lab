---
type: regex
pattern: '업무에 닿는 변화\n[^#]*직접 영향은 없어 보임'
match: not_contains
# An item with no direct impact goes to 그 밖에, not to the work section ([^#] stops at the next heading).
---
