# AGENTS.md

tare is a Python CLI that replays a git repository's history one UTC day at a time, records one JSON snapshot per day
and builds a static dashboard from the snapshots. It is also a GitHub Action (`action.yml`). Each module under
`src/tare/` opens with a docstring saying what it owns: read those to find your way around.

## Commands

```sh
uv sync
uv run ruff format .
uv run ruff check .                      # select = ALL; fix the code, or justify a noqa with a comment
uv run pytest
TARE_REQUIRE_TOOLS=1 uv run pytest       # fails instead of skipping when scc, jscpd or the Node.js tools are missing
```

Before you finish, run all three: format, check and pytest pass. Say which tests were skipped for missing tools.

## Invariants

These hold across the whole codebase. A change that breaks one is a bug, even if the tests pass.

- **Zero configuration.** tare detects everything itself; `tare.yaml` only corrects detection. A new metric works on
  any repository with no setup.
- **tare measures, never enforces.** No exit code, warning or threshold depends on a metric's value.
- **Collection never fails on a tool.** A collector or plugin whose tool is missing or crashes records
  `{"error": ...}` (or `{"skipped": ...}` where it does not apply) in its place, and the rest is measured. Name the
  `tool` beside the error or above it: the gaps announced on a run (`gaps.py`) are found and grouped by it. Record the
  tool's version in the snapshot's `tools`.
- **tare never downloads anything.** Tools are found on PATH (and Node.js packages with `npm root -g` or
  `TARE_NODE_MODULES`). The only exception is the measured project's own packages, which the TypeScript plugin
  installs in the temporary worktree with lifecycle scripts off.
- **Stored days are never rewritten** except with `--force`. Old snapshots therefore lack new metrics: everything
  reading snapshots (`site/series.py`) treats a missing key as a gap. Add fields; keep existing ones in place with the
  same meaning. Changing a field's meaning needs a `SCHEMA` bump in `snapshot.py`.
- **Deterministic output.** The same data and title build the same site byte for byte, and the same commit gives the
  same metrics. Sort what you emit and read no clock or environment inside a measurement.
- **The measured repository is read-only.** Measure in the temporary worktree (`worktree.py`), and run git through
  `gitutil.git` with argument lists.
- **Cross-platform.** Development happens on Windows, the Action runs on Linux. Paths in snapshots are POSIX and
  relative to the repository root; write files with `encoding="utf-8", newline="\n"`.
- **Python and TypeScript metrics share names and shapes** (see the plugin table in `docs/reference.md`). A metric
  added to one plugin is added to the other under the same key, or recorded as `{"skipped": ...}` there.

## Where things go

- A metric every language gets: a module in `src/tare/collectors/`, called from `snapshot.py`.
- A metric only one language's tools can take: its plugin in `src/tare/plugins/`. A new language is a new module
  listed in `PLUGINS` (`plugins/__init__.py`).
- A new chart: its numbers in `site/series.py` (keep `data.json` small: only what the chart draws), its drawing in
  `site/static/`. The page is vanilla JS. Third-party scripts come from jsDelivr with an integrity hash.
- A tool installed by the Action: pinned to a version in `action.yml`, with a checksum for downloads, and at the same
  version where the tests run: `.github/workflows/ci.yaml` and `.fact/sandboxes/tare/Dockerfile`.

## Tests

- Tests build real git repositories with commits at fixed UTC times: use `tests/repos.py` (`init`, `commit`, `write`)
  and the sample sources in `tests/sample.py`. Mock neither git nor the measuring tools.
- A test that runs an external tool takes the `requires_tools` or `requires_ts_tools` fixture (`tests/conftest.py`),
  so it skips where the tool is absent.
- `conftest.py` isolates git from the machine's config; tests must pass with no git identity or hooks set up.

## Docs

- `README.md` is for people using tare: what it does, how to install and run it. Keep it short and plain; no
  implementation detail.
- `docs/reference.md` is the exact specification: what each snapshot field means, detection rules, plugins, the
  dashboard and the Action. When you change behaviour, update it in the same change.
- `AGENTS.md` (this file) holds what the code cannot tell you: invariants, conventions and gotchas.

## Commits

Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`, `style:`), subject in the imperative and under 72
characters. Keep a mass reformat in a commit of its own.
