/* Hidden test for the self-written mtu-trailing-chars case (SPEC-004).
 * Text after the number must be rejected and leave *mtu unchanged;
 * values that are valid now must keep working. */
#include <errno.h>
#include <stdio.h>

#include "mtu.h"

static int fails;

#define EXPECT(cond, what) do { \
	if (!(cond)) { printf("FAIL: %s\n", what); fails++; } \
	else printf("ok: %s\n", what); } while (0)

int main(void)
{
	const char *bad[] = { "1500abc", "0x5dc", "15 00", "1500 ", "68k" };
	unsigned int m;
	unsigned int i;

	for (i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
		char what[64];

		m = 1234;
		snprintf(what, sizeof(what), "rejects \"%s\"", bad[i]);
		EXPECT(parse_mtu(bad[i], &m) == -EINVAL && m == 1234, what);
	}
	m = 0;
	EXPECT(parse_mtu("1500", &m) == 0 && m == 1500, "accepts 1500");
	EXPECT(parse_mtu("68", &m) == 0 && m == 68, "accepts 68");
	EXPECT(parse_mtu("65535", &m) == 0 && m == 65535, "accepts 65535");
	EXPECT(parse_mtu("0", &m) == 0 && m == MTU_DEFAULT, "0 is the default");
	m = 1234;
	EXPECT(parse_mtu("65536", &m) == -EINVAL && m == 1234, "rejects 65536");
	EXPECT(parse_mtu("", &m) == -EINVAL && m == 1234, "rejects empty");

	printf("%d failure(s)\n", fails);
	return fails ? 1 : 0;
}
