/* Hidden test for the json_writer spec-change case (SPEC-004).
 * After the change, pretty output puts every array element on its own
 * indented line, closes arrays on their own line and prints an empty
 * array as []. Compact output and object members stay as they were. */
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
	while (len && buf[len - 1] == '\n')
		buf[--len] = '\0';
	return buf;
}

static void links(json_writer_t *w)
{
	jsonw_start_array(w);
	jsonw_start_object(w);
	jsonw_uint_field(w, "ifindex", 1);
	jsonw_name(w, "flags");
	jsonw_start_array(w);
	jsonw_string(w, "UP");
	jsonw_string(w, "LOWER_UP");
	jsonw_end_array(w);
	jsonw_name(w, "addrs");
	jsonw_start_array(w);
	jsonw_end_array(w);
	jsonw_name(w, "info");
	jsonw_start_object(w);
	jsonw_end_object(w);
	jsonw_end_object(w);
	jsonw_start_object(w);
	jsonw_uint_field(w, "ifindex", 2);
	jsonw_end_object(w);
	jsonw_end_array(w);
}

static void bare_array(json_writer_t *w)
{
	jsonw_start_array(w);
	jsonw_uint(w, 1);
	jsonw_uint(w, 2);
	jsonw_end_array(w);
}

int main(void)
{
	char *s;

	s = render(1, links);
	check("pretty_elements_on_own_lines", s,
	      "[\n"
	      "    {\n"
	      "        \"ifindex\": 1,\n"
	      "        \"flags\": [\n"
	      "            \"UP\",\n"
	      "            \"LOWER_UP\"\n"
	      "        ],\n"
	      "        \"addrs\": [],\n"
	      "        \"info\": {}\n"
	      "    },\n"
	      "    {\n"
	      "        \"ifindex\": 2\n"
	      "    }\n"
	      "]");
	free(s);

	s = render(1, bare_array);
	check("pretty_top_level_array", s, "[\n    1,\n    2\n]");
	free(s);

	s = render(0, links);
	check("compact_unchanged", s,
	      "[{\"ifindex\":1,\"flags\":[\"UP\",\"LOWER_UP\"],\"addrs\":[],\"info\":{}},{\"ifindex\":2}]");
	free(s);

	printf("%d failure(s)\n", fails);
	return fails ? 1 : 0;
}
