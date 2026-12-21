# json-writer: JSON output of lib/json_writer.c

The writer prints JSON for `-json` output. Pretty mode (`-pretty`) adds line breaks and indentation for people to read.

## Criteria
- **JSON-001** With pretty off, the output has no spaces or line breaks: `[{"a":1,"b":["x","y"]}]`.
- **JSON-002** With pretty on, each member of an object starts on its own line, indented 4 spaces per nesting level, as `"name": value`.
- **JSON-003** With pretty on, the elements of an array stay on the line where the array starts, separated by a comma with no space, with one space after `[` and before `]`: `"flags": [ "UP","LOWER_UP" ]`.
- **JSON-004** With pretty on, an empty array prints as `[ ]` and an empty object as `{}`.
