The output of `ip -json -pretty` is hard to read. Array elements are printed on one line, and the closing bracket of an array of objects is glued to the last element:

```
[ {
        "ifindex": 1,
        "flags": [ "UP","LOWER_UP" ]
    },{
        ...
    } ]
```

In pretty mode, make every element of an array or object start on its own indented line, and put closing brackets on their own line too. Print an empty array as `[]`, like an empty object. Output without pretty mode must not change.

- Tests: `tests/json_writer/run.sh`
- Requirements are in `specs/`.
