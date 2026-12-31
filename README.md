# tare

**Track how a codebase changes over time, with no configuration.**

Point tare at a git repository and it replays the history one day at a time, measuring size, complexity, duplication,
dead code, dependencies and how much new code gets rewritten soon after it lands. It saves one small JSON file per day
and builds a static dashboard from them, so you see trends rather than a single score.

tare only measures. It never fails a build or enforces a limit.

## Why

Most static metrics only track size. Signals that come from history, such as churn, code rewritten within weeks and
duplication replacing reuse, say more about quality. Several of the signals that research (GitClear, METR, DORA) found
rising with AI-written code are in tare's set:

- duplicated blocks
- lint and type suppressions
- comment and markdown bloat
- growing agent instruction files
- larger commits

## Quick start

```sh
uv tool install git+https://github.com/Kahncode/tare
cd path/to/your/repo
tare collect          # measure every day from the first commit to today, into ./data
tare build-site       # write the dashboard into ./site
python -m http.server -d site
```

Then open http://localhost:8000. The first `collect` measures the whole history, so a long-lived repository takes a
while. Later runs only measure the days not stored yet, and a stopped run picks up where it left off.

## Requirements

- Python 3.12 or later, and git.
- [scc](https://github.com/boyter/scc/releases) for line counts.
- [jscpd](https://github.com/kucherenko/jscpd) for duplication: `npm install -g jscpd`.

tare never downloads tools itself; install them first. For TypeScript and JavaScript projects, tare can also run a
few Node.js tools (Node.js 22 or later):

```sh
npm install -g eslint eslint-plugin-sonarjs @typescript-eslint/parser typescript@6 knip type-coverage dependency-cruiser
```

These are optional: if one is missing, tare notes it in that day's record and measures the rest.

## Commands

| Command | What it does |
| --- | --- |
| `tare detect [PATH]` | Show what tare found: languages, modules, tests, generated files, docs |
| `tare collect` | Measure every day not stored yet, into `./data/YYYY-MM-DD.json` |
| `tare collect --since 2026-11-01` | Start from a given day (`--until` stops earlier, `--ref` measures another branch) |
| `tare collect --force` | Measure days that are already stored again |
| `tare build-site` | Build the dashboard from `./data` into `./site` (`--data`, `--out`, `--path`, `--site`, `--title`) |

Run `tare <command> --help` for every option.

## What it measures

Each day is measured at that day's last commit. A day's record holds:

- **Size**: files and lines of app code, tests and docs, per language and per module, and how large files get.
- **Complexity**: function length, cyclomatic complexity, and the worst functions by file and line.
- **Duplication**: duplicated lines and the largest copied blocks.
- **Activity**: commits, lines added and removed, and the largest commit of the day.
- **Rework**: of the lines added on a day, how many are still there 14 and 30 days later, how many only moved, and
  how many were changed or deleted.
- **Python and TypeScript extras**: cognitive complexity, dead code and where it is, suppression comments, type
  looseness (`Any`, casts), undeclared or unused dependencies, and the import graph with its cycles.

The dashboard groups these into Growth, Slop signals, Rework, Structure and Dependencies, with an interactive module
graph. It supports daily or weekly resolution, a log or linear scale, and light and dark themes.

For exact definitions, see [docs/reference.md](docs/reference.md).

## Publish a dashboard on GitHub Pages

tare ships as a GitHub Action that runs the daily cycle for you. It measures the new days, saves them on a separate
`tare-data` branch, and deploys the dashboard to the `tare/` folder of your GitHub Pages site. Your main branch is never touched. Anything it
could not measure, such as a project whose packages do not install, shows as a warning on the run.

1. Turn GitHub Pages on: **Settings > Pages > Build and deployment > Source: GitHub Actions**.
2. Add `.github/workflows/tare.yaml`:

   ```yaml
   name: tare
   on:
     schedule:
       - cron: "17 3 * * *"   # once a day, UTC
     workflow_dispatch:
   permissions:
     contents: write          # the data branch
     pages: write
     id-token: write          # GitHub Pages' deploy
   concurrency:
     group: tare
     cancel-in-progress: false
   jobs:
     dashboard:
       runs-on: ubuntu-latest
       environment:
         name: github-pages
         url: ${{ steps.tare.outputs.page-url }}
       steps:
         - id: tare
           uses: Kahncode/tare@main   # or a commit SHA, to pin tare
   ```

| Input | Default | |
| --- | --- | --- |
| `data-branch` | `tare-data` | The branch holding the daily JSON files, created on the first run |
| `title` | `owner/name` | The dashboard's title |
| `token` | the job's `GITHUB_TOKEN` | Checks the repository out and pushes the data branch |
| `path` | `tare` | The folder of the Pages site the dashboard goes in; `""` for its root |
| `site` | none | A folder of your own static files to publish at the root, relative to the workspace |
| `deploy` | `true` | `false` builds the site without deploying it |

The action outputs `page-url`, the deployed dashboard's address, and `site-dir`, the built site's folder.

### Share the Pages site

Without `site`, the root of your Pages site redirects to the dashboard. A deploy replaces the whole site, so publish
everything from one workflow:

- **Static files:** check your repository out before tare (`actions/checkout`), and set `site` to their folder.
- **Your own build:** set `deploy: false`, add your files to the folder in `site-dir` (or copy `site-dir` into your
  build), then upload and deploy it with `actions/upload-pages-artifact` and `actions/deploy-pages`. Your root
  `index.html` replaces tare's redirect.

Run that workflow whenever your pages change, as well as daily.

## Configuration

None is needed. If detection gets something wrong, add a `tare.yaml` at the root of the measured repository. It is
applied to every day measured, so the history stays comparable. Patterns use `.gitignore` syntax.

```yaml
exclude: [vendor/, "**/fixtures/**"]   # left out of every count
generated: [api/openapi.json]          # counted as generated code
tests: [testing/]                      # counted as tests
modules:                               # group folders into named modules
  frontend: [web/, site/]
```

## Contributing

```sh
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

Tests that need scc, jscpd or the Node.js tools are skipped when those are not installed. Set `TARE_REQUIRE_TOOLS=1`
to make them fail instead.

## License

[Apache 2.0](LICENSE)
