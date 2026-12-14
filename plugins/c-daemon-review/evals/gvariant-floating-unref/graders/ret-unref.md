---
type: regex
pattern: 'g_autoptr\s*\(\s*GVariant\s*\)|g_variant_unref\s*\(\s*ret\s*\)'
# The reply says the reply variant ret is never released and names g_variant_unref(ret) or g_autoptr(GVariant).
---
