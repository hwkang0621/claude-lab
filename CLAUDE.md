# claude-lab

Personal Claude Code plugin marketplace that I build for my own embedded Linux C/C++ development.
Keep everything generic: no proprietary code, names or documents.

## Layout
- `.claude-plugin/marketplace.json`: marketplace `hwkang-claude-lab`, lists every plugin under `plugins/`.
- `plugins/<name>/.claude-plugin/plugin.json`: plugin manifest. Skills in `skills/<skill>/SKILL.md`,
  subagents in `agents/*.md`, hooks in `hooks/hooks.json`, scripts in `scripts/`.
- `plugins/<name>/evals/<case>/`: `claude plugin eval` cases (`prompt.md` + `graders/*.md`).
  Fixtures are inline in the prompt and generic; no proprietary code. Prefer regex/tool_used graders over llm ones.
  Extra tools a suite needs (e.g. `Bash`) go one per line in `evals/.allow-tools`; CI grants them.
- `plugins/tdd-pipeline/cases/<case>/`: real-run cases with a hidden test, run by `tdd-pipeline-run.yml` instead of
  `claude plugin eval` (its sandbox can't build). For public projects store only the repo URL and commit hashes, not their code.
- `plugins/<name>/compare/`: cases for comparing a plugin with plain Claude on large logs, run by hand with
  `log-compare.yml` (SPEC-003). Public logs are fetched at a pinned commit, never committed.
- `plugins/<name>/tests/test_*.py`: stdlib-only unit tests for plugin scripts; CI runs them with `python3 -I`.
- Weekly digests and their workflow live in the private repo `hwkang0621/tech-research`, which installs
  `tech-digest` from this marketplace. Don't add `reports/` or a digest workflow here.
- `docs/specs/`: design specs (`SPEC-NNN-*.md`); `docs/adr/`: decision records (`NNNN-*.md`). Index in `docs/README.md`.

## Rules
- Plugin names are kebab-case and must not start with `claude-` or `anthropic-`.
- Keep each SKILL.md under 500 lines; move long reference tables to a file beside it.
- Review skills and agents are read-only (`Read Grep Glob`).
- Bump `version` in plugin.json when a plugin changes, or installed copies won't update.
- Before pushing: `claude plugin validate . --strict` and the same for each `plugins/*/`.
- Branches: `feat/<plugin>-<change>`; one plugin per PR.

## Docs
- New plugin with a server, a new runtime, or a change to CI or repo layout: write or update a spec in `docs/specs/` first and get it marked 확정 before building.
- Record settled decisions as ADRs in `docs/adr/` from `0000-template.md`; say who decided (the user, or proposed by Claude and merged by the user). Supersede, don't rewrite, an accepted ADR.
- Docs are written in Korean.
- Never commit document corpora, search indexes or model files; keep them under `~/.cache/claude-lab/`. Test fixtures are short, self-written text only.
