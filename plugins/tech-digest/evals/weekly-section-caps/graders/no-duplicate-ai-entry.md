---
type: regex
pattern: '## AI 동향과 업무 활용[^#]*\*\*[^*\n]*(?:v9\.4\.0|allowed-tools)'
match: not_contains
# The release under 중요 gets no second entry (a bold title) under the AI section; a passing mention is fine.
---
