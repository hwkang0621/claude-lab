/* Hidden test for the iproute2 parse-validation case (SPEC-004).
 * Negative, out-of-range and empty values must be rejected by the
 * time, rate and size parsers; ordinary values must still parse. */
#include <stdio.h>
#include <linux/types.h>
#include "utils.h"

static int fails;

#define EXPECT(cond, what) do { \
	if (!(cond)) { printf("FAIL: %s\n", what); fails++; } \
	else printf("ok: %s\n", what); } while (0)

int main(void)
{
	unsigned int u;
	__u64 u64;
	__s64 s64;

	EXPECT(get_rate(&u, "1mbit") == 0 && u == 125000, "get_rate 1mbit");
	EXPECT(get_rate(&u, "-1mbit") != 0, "get_rate rejects negative");
	EXPECT(get_rate(&u, "1e400mbit") != 0, "get_rate rejects overflow");
	EXPECT(get_rate64(&u64, "-8bit") != 0, "get_rate64 rejects negative");
	EXPECT(get_rate64(&u64, "1e400bit") != 0, "get_rate64 rejects overflow");
	EXPECT(get_time(&u, "1ms") == 0, "get_time 1ms");
	EXPECT(get_time(&u, "-1ms") != 0, "get_time rejects negative");
	EXPECT(get_time64(&s64, "-2s") != 0, "get_time64 rejects negative");
	EXPECT(get_time64(&s64, "1e400s") != 0, "get_time64 rejects overflow");
	EXPECT(get_size64(&u64, "1kb") == 0 && u64 == 1024, "get_size64 1kb");
	EXPECT(get_size64(&u64, "-1kb") != 0, "get_size64 rejects negative");
	EXPECT(get_size64(&u64, "1e400") != 0, "get_size64 rejects overflow");

	printf("%d failure(s)\n", fails);
	return fails ? 1 : 0;
}
