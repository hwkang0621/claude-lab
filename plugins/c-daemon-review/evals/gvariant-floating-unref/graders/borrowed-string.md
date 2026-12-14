---
type: regex
pattern: 'g_strdup|dangl|borrow|"\(s\)"'
flags: i
# The reply says the "&s" string is borrowed from ret and must be copied (g_strdup or "(s)") before ret goes away.
---
