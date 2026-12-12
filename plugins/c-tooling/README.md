# c-tooling

A PostToolUse hook that runs `clang-format -i --style=file` on a C or C++ file right after Claude Code writes or edits it.

It only formats inside projects that have a `.clang-format` file in the file's folder or a parent folder, and it does nothing when `clang-format` or `jq` is not installed. Install both on the machine where you use Claude Code, then install this plugin from the hwkang-claude-lab marketplace.
