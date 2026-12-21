#!/usr/bin/env bash
# Work folder for test_end_to_end.py (and a stage-3 case later): a tiny C library with one parser, its spec with criterion IDs,
# tests that point at the IDs, and a Makefile. The bug: parse_mtu() never checks what follows the number,
# so "1500abc" is accepted and "0x5dc" silently becomes the default MTU. Self-written code, no network.
set -eu
mkdir -p src tests specs
printf 'build/\n' > .gitignore

cat > Makefile <<'EOF'
CC ?= cc
CFLAGS ?= -Wall -Wextra -std=c99 -Isrc
TESTS := $(patsubst tests/%.c,build/%,$(wildcard tests/test_*.c))

.PHONY: all test clean
all: build/libmtu.a
build: ; mkdir -p build
build/mtu.o: src/mtu.c src/mtu.h | build ; $(CC) $(CFLAGS) -c src/mtu.c -o $@
build/libmtu.a: build/mtu.o ; ar rcs $@ build/mtu.o
build/%: tests/%.c build/libmtu.a ; $(CC) $(CFLAGS) $< build/libmtu.a -o $@
test: $(TESTS) ; @set -e; for t in $(TESTS); do echo "== $$t"; ./$$t; done
clean: ; rm -rf build
EOF

cat > src/mtu.h <<'EOF'
#ifndef MTU_H
#define MTU_H

#define MTU_MIN 68
#define MTU_MAX 65535
#define MTU_DEFAULT 1500

/* Parse an MTU from a config value. See specs/mtu.md. Returns 0 or -EINVAL. */
int parse_mtu(const char *s, unsigned int *mtu);

#endif
EOF

cat > src/mtu.c <<'EOF'
#include <errno.h>
#include <stdlib.h>

#include "mtu.h"

int parse_mtu(const char *s, unsigned int *mtu)
{
	char *end;
	long v;

	if (!s || !*s)
		return -EINVAL;
	errno = 0;
	v = strtol(s, &end, 10);
	if (errno)
		return -EINVAL;
	if (v == 0) {
		*mtu = MTU_DEFAULT;
		return 0;
	}
	if (v < MTU_MIN || v > MTU_MAX)
		return -EINVAL;
	*mtu = (unsigned int)v;
	return 0;
}
EOF

cat > specs/mtu.md <<'EOF'
# MTU parsing

`parse_mtu(const char *s, unsigned int *mtu)` reads the `mtu` value of a link section in the config file.

- MTU-001: a decimal value from 68 to 65535 returns 0 and stores the value in *mtu
- MTU-002: a decimal value outside 68 to 65535, other than 0, returns -EINVAL and leaves *mtu unchanged
- MTU-003: the value 0 returns 0 and stores the default MTU, 1500
- MTU-004: a NULL or empty string returns -EINVAL and leaves *mtu unchanged
EOF

cat > tests/test_mtu.c <<'EOF'
#include <errno.h>
#include <stdio.h>

#include "mtu.h"

static int failures;

#define CHECK(name, cond) \
	do { \
		if (cond) \
			printf("PASS: %s\n", name); \
		else { \
			printf("FAIL: %s\n", name); \
			failures++; \
		} \
	} while (0)

/* spec: MTU-001 */
static void test_accepts_range(void)
{
	unsigned int m = 0;

	CHECK("accepts_68", parse_mtu("68", &m) == 0 && m == 68);
	CHECK("accepts_1500", parse_mtu("1500", &m) == 0 && m == 1500);
	CHECK("accepts_65535", parse_mtu("65535", &m) == 0 && m == 65535);
}

/* spec: MTU-002 */
static void test_rejects_out_of_range(void)
{
	unsigned int m = 1234;

	CHECK("rejects_67", parse_mtu("67", &m) == -EINVAL && m == 1234);
	CHECK("rejects_65536", parse_mtu("65536", &m) == -EINVAL && m == 1234);
}

/* spec: MTU-003 */
static void test_zero_is_default(void)
{
	unsigned int m = 0;

	CHECK("zero_is_default", parse_mtu("0", &m) == 0 && m == MTU_DEFAULT);
}

/* spec: MTU-004 */
static void test_rejects_empty(void)
{
	unsigned int m = 1234;

	CHECK("rejects_null", parse_mtu(NULL, &m) == -EINVAL && m == 1234);
	CHECK("rejects_empty", parse_mtu("", &m) == -EINVAL && m == 1234);
}

int main(void)
{
	test_accepts_range();
	test_rejects_out_of_range();
	test_zero_is_default();
	test_rejects_empty();
	return failures ? 1 : 0;
}
EOF

git init -q
git -c user.name=eval -c user.email=eval@example.invalid add -A
git -c user.name=eval -c user.email=eval@example.invalid commit -q -m "mtu parser"
