# claude-lab

Personal Claude Code plugin marketplace (home use only; no work or company code here).

## Layout
- `.claude-plugin/marketplace.json`: marketplace `hwkang-claude-lab`, lists every plugin under `plugins/`.
- `plugins/<name>/.claude-plugin/plugin.json`: plugin manifest. Skills in `skills/<skill>/SKILL.md`,
  subagents in `agents/*.md`, hooks in `hooks/hooks.json`, scripts in `scripts/`.
- `plugins/<name>/evals/<case>/`: `claude plugin eval` cases (`prompt.md` + `graders/*.md`).
  Fixtures are inline in the prompt and generic; no work code. Prefer regex/tool_used graders over llm ones.
  Extra tools a suite needs (e.g. `Bash`) go one per line in `evals/.allow-tools`; CI grants them.
- `plugins/<name>/tests/test_*.py`: stdlib-only unit tests for plugin scripts; CI runs them with `python3 -I`.
- `reports/`: digests written by `tech-digest`.

## Rules
- Plugin names are kebab-case and must not start with `claude-` or `anthropic-`.
- Keep each SKILL.md under 500 lines; move long reference tables to a file beside it.
- Review skills and agents are read-only (`Read Grep Glob`).
- Bump `version` in plugin.json when a plugin changes, or installed copies won't update.
- Before pushing: `claude plugin validate . --strict` and the same for each `plugins/*/`.
- Branches: `feat/<plugin>-<change>`; one plugin per PR.
