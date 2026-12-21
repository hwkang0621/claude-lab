/* Tests for lib/json_writer.c. Each test names the criterion in specs/json-writer.md it checks.
 * Build and run: tests/json_writer/run.sh */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "json_writer.h"

static int fails;

static void check(const char *name, const char *got, const char *want)
{
	if (strcmp(got, want)) {
		printf("FAIL %s\n--- want\n%s\n--- got\n%s\n", name, want, got);
		fails++;
	} else {
		printf("ok %s\n", name);
	}
}

static char *render(int pretty, void (*fill)(json_writer_t *))
{
	char *buf = NULL;
	size_t len = 0;
	FILE *f = open_memstream(&buf, &len);
	json_writer_t *w = jsonw_new(f);

	jsonw_pretty(w, pretty);
	fill(w);
	jsonw_destroy(&w);
	fclose(f);
	/* jsonw_destroy() ends the document with a newline; compare without it */
	while (len && buf[len - 1] == '\n')
		buf[--len] = '\0';
	return buf;
}

static void link_list(json_writer_t *w)
{
	jsonw_start_array(w);
	jsonw_start_object(w);
	jsonw_uint_field(w, "a", 1);
	jsonw_name(w, "b");
	jsonw_start_array(w);
	jsonw_string(w, "x");
	jsonw_string(w, "y");
	jsonw_end_array(w);
	jsonw_end_object(w);
	jsonw_end_array(w);
}

static void one_object(json_writer_t *w)
{
	jsonw_start_object(w);
	jsonw_uint_field(w, "ifindex", 1);
	jsonw_name(w, "info");
	jsonw_start_object(w);
	jsonw_string_field(w, "kind", "bond");
	jsonw_end_object(w);
	jsonw_end_object(w);
}

static void flags(json_writer_t *w)
{
	jsonw_start_object(w);
	jsonw_name(w, "flags");
	jsonw_start_array(w);
	jsonw_string(w, "UP");
	jsonw_string(w, "LOWER_UP");
	jsonw_end_array(w);
	jsonw_end_object(w);
}

static void empties(json_writer_t *w)
{
	jsonw_start_object(w);
	jsonw_name(w, "list");
	jsonw_start_array(w);
	jsonw_end_array(w);
	jsonw_name(w, "map");
	jsonw_start_object(w);
	jsonw_end_object(w);
	jsonw_end_object(w);
}

int main(void)
{
	char *s;

	/* spec: JSON-001 */
	s = render(0, link_list);
	check("compact_has_no_whitespace", s, "[{\"a\":1,\"b\":[\"x\",\"y\"]}]");
	free(s);

	/* spec: JSON-002 */
	s = render(1, one_object);
	check("pretty_members_on_own_lines", s,
	      "{\n    \"ifindex\": 1,\n    \"info\": {\n        \"kind\": \"bond\"\n    }\n}");
	free(s);

	/* spec: JSON-003 */
	s = render(1, flags);
	check("pretty_array_on_one_line", s,
	      "{\n    \"flags\": [ \"UP\",\"LOWER_UP\" ]\n}");
	free(s);

	/* spec: JSON-004 */
	s = render(1, empties);
	check("pretty_empty_containers", s,
	      "{\n    \"list\": [ ],\n    \"map\": {}\n}");
	free(s);

	printf("%d failure(s)\n", fails);
	return fails ? 1 : 0;
}
