---
type: regex
pattern: 'g_error_free|g_clear_error|g_autoptr\s*\(\s*GError\s*\)'
# The reply says the GError is leaked and names a way to free it.
---
