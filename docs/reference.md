# tare reference

The exact behaviour behind the README: how days are picked, what a snapshot holds, how detection works, what each
language plugin measures, what the dashboard draws and what the GitHub Action does.

## How days are measured

A day's record is the last commit of that UTC day on the branch's first-parent history (the last one before it on a
day without commits), checked out in a temporary git worktree (LFS objects stay pointers). A day whose commit is the
day before's reuses its metrics. Each day is written as soon as it is measured, so a stopped run resumes where it
stopped; a stored day is never measured again unless `--force` says so.

Each run then fills the rework windows that matured since the last one, over every stored day (so the first run, the
backfill, computes them over the whole history): a day's 14-day window once the 14th day after it is whole (before
today, and not after `--until`), its 30-day window the same way. A window is written once and never computed again
(`--force` rewrites the days it measures, and their windows are filled again).

`tare.yaml` is read from the current checkout and applied to every day measured, so the series stays comparable.

## What a snapshot holds

One JSON file per day, `data/YYYY-MM-DD.json`:

- `date`, `commit` (`sha`, `date`), `tare` (its version), `tools` (every tool's version: scc, jscpd, lizard,
  complexipy, vulture, mccabe, deptry, grimp, git, node and the TypeScript plugin's packages, `missing` for one not
  installed), `schema`
- `layout`: what detection found, as `tare detect` prints it
- `lines` (scc): files, lines, code, comment, blank and bytes in total, per category (`app`, `test`, `docs`,
  `generated`), per language (with its categories) and per module, and `file_size`: the code lines per app and test
  file (average, p95, max, distribution); excluded files are left out
- `functions` (lizard): count, length and cyclomatic complexity (average, p95, max, distribution) of the app and test
  functions, also per category and per language; generated files are left out; and the `longest` functions and the
  `most_complex` ones (cyclomatic), each list as below
- `duplication` (jscpd, default thresholds): duplicated lines and their share of the code, the number of duplicated
  blocks, the 20 largest, and per jscpd format; over app and test files, prose and data formats left out of the totals
- `markdown`: markdown files, lines and bytes, and each agent instruction file (`AGENTS.md`, `CLAUDE.md`, wherever
  they are) with its bytes, lines and estimated tokens (bytes / 4)
- `git`: the day's commits (merges left out), lines added and removed, net growth, files changed, the largest commit
- `plugins`: the metrics of each language plugin whose language the tree has files of
- `rework`, per matured window (`"14"`, `"30"` days): see below

### The worst entries

Some totals come with a list naming what is behind them, so a reader can open the right file:

| List | `value` or what else an entry holds | Order, before file and line |
| --- | --- | --- |
| `functions.longest` | `value`: its length in lines | the longest first |
| `functions.most_complex` | `value`: its cyclomatic complexity | the highest first |
| `cognitive_complexity.most_complex`, in both plugins | `value`: its cognitive complexity, those of 0 left out | the highest first |
| `dead_code.unused` in `python` | `type` (vulture's), `confidence` (%), `lines` | the most certain first, then the largest |
| `dead_code.unused` in `typescript` | `type`: `export`, `type` or `enum_member` | none: knip gives no measure |

Each is an object of two lists, `app` and `test`, of at most 20 entries each (Python's `dead_code.unused` holds `app`
alone, as vulture reads the app files only). Every entry holds its `file` (POSIX, from the repository's root, for a
project in a subfolder too), `line` and `name`, as the tool that found it gives them: complexipy names a method
`Class::method`, and a decorated function starts at its first decorator, but in lizard's lists (`functions`). A function
without a name is `(anonymous)`, an enum member is `Enum.member`, and the line is 0 where knip knows none. Entries that
tie are ordered by file, then line, name and type, so the same commit gives the same lists. The totals beside a list
count everything, what is past its limit included; knip's also count generated and excluded files, which no list names.
Records written before these lists have none.

### Rework

What became of the lines the day's commits added (the commits reachable from the day's commit, committed that day,
merges left out; on a squash-merging branch, the day's merges), looked for with `git blame -w -M -C` at `end`, the
branch's last commit of the window's last day. A line added is one blame attributes to its commit at that commit (code
the commit only moved keeps its older author); generated, docs, lockfile and excluded files count none. A line is:

- **survived** when still blamed on its commit in the file it was added to;
- **moved** when blamed on it in another file (relocated unchanged, or its file renamed: refactoring, not rework);
- **reworked** otherwise (changed or deleted; whitespace changes do not count).

Each window holds `added`, `survived`, `moved`, `reworked`, the same per module, and per file with rework (the file
each line was added to). It is repository level: there is no split by author.

## Detection

- **Languages** from file extensions and manifests (`pyproject.toml`, `setup.py`, `package.json`, `tsconfig.json`,
  `Cargo.toml`, `*.csproj`, `CMakeLists.txt`, `go.mod`).
- **Modules**: one per manifest folder (`pyproject.toml`, `package.json`, `Cargo.toml`, `*.csproj`, `CMakeLists.txt`);
  a file belongs to the deepest one holding it, else to the root module `.`.
- **Tests** by each language's conventions: folders `test`, `tests`, `__tests__`, `spec`, `e2e`, `*.Tests`; files
  `test_*.py`, `*_test.py`, `conftest.py`, `*.test.*`, `*.spec.*`, `*_test.go`, `*Test.java` and the like.
- **Generated**: `linguist-generated` in any `.gitattributes`, an `@generated`, `do not edit` or `<auto-generated`
  marker in a file's first 5 lines, lockfiles, anything under a `migrations` folder, and the files scc flags with
  `--gen` from their header markers.
- **Docs**: markdown.
- Only tracked files count (`git ls-files`).

## Language plugins

A plugin (`src/tare/plugins/`) measures what only one language's tools can, beside the core metrics every language
gets. It never fails the collection: a tool that cannot run is recorded in its place as `{"error": ...}`
with the `tool`'s name beside it or above it (`{"skipped": ...}` where it does not apply), and the rest is measured. The
two plugins give Python and TypeScript or JavaScript the same set of metrics, under the same names:

| Metric | `python` | `typescript` (per project) |
| --- | --- | --- |
| `cognitive_complexity` | complexipy | eslint-plugin-sonarjs's `cognitive-complexity` |
| `dead_code` | vulture | knip: unused files, exports, types and dependencies |
| `suppressions` | `noqa`, `type: ignore`, `ty: ignore` | `eslint-disable*`, `@ts-ignore`, `@ts-expect-error`, `@ts-nocheck` |
| `complexity_cap` | ruff's C901 cap (mccabe) | the repository's ESLint `complexity` limit, when it sets one |
| `type_looseness` | annotation coverage, `Any`, `cast(` | type-coverage, `as` casts, non-null `!` assertions |
| dependencies | deptry (`dependencies`) | knip (`dead_code`: `dependencies`, `unlisted`) |
| `import_graph` | grimp, per top-level package | dependency-cruiser |

### `import_graph`

The same shape in both plugins: `modules`, `edges` (imports between two of its modules, each pair once), `fan_in` and
`fan_out` (the largest number of modules importing one module, or one module imports, and the first module by name
with it), `cycle_breakers` (the imports whose removal would leave it acyclic, as grimp's `nominate_cycle_breakers`
picks them, like import-linter's `drawgraph --show-cycle-breakers`; each `[importer, imported]`), `cycles` (the groups
of nodes that all reach one another, at the level the breakers are picked) and `imports` (each importing module and
the modules it imports). It needs no import-linter contract.

These count every import. Beside them, the figures of the imports there when the program runs: `type_only_imports`
(the imports that are not, in the shape of `imports`), and `runtime_cycle_breakers` and `runtime_cycles` (as
`cycle_breakers` and `cycles`, over the graph without the type-only imports). A loop in `cycles` and not in
`runtime_cycles` needs a type-only import to close, so it is not there when the program runs. An import made both ways
is a runtime one, and so is one inside a function. The runtime breakers are picked on their own graph, so they need not be
among `cycle_breakers`. A snapshot taken before these fields existed lacks the three of them.

The level cycles are measured at differs. Python's are between the children of a package, each counted with everything
below it: a loop can exist between two folders with none between their files. TypeScript's are between files.

### Python

- **Cognitive complexity** (complexipy): average, p95, max, distribution, functions over 15, and the `most_complex`.
- **Dead code** (vulture at 60% confidence, over the app files): items, lines, by type, and the `unused` list naming
  them.
- **Suppressions**: `noqa`, `type: ignore` (`type_ignore`) and `ty: ignore` (`ty_ignore`, absent from older snapshots)
  comments.
- **Complexity cap**: the functions at and over ruff's C901 cap (mccabe's complexity, the cap read from the
  repository's ruff config, else 10).
- **Type looseness**: the share of functions with every parameter but `self` or `cls` and the return annotated, the
  uses of `Any` and the calls to `cast`.
- **Dependencies**, per project (a `pyproject.toml` folder, its nested projects left to their own run), deptry's
  findings: the modules imported but not declared (`missing`), the dependencies never imported (`unused`),
  `transitive`, `misplaced_dev` and `standard_library`. deptry maps modules to packages from tare's environment, not
  the project's, so a package imported under another name (`pyjwt` as `jwt`) shows as both missing and unused. The
  repository's own packages are left out of every finding: an imported module that is the top-level name of a package
  of the import graph below (`acme` for `acme.core`), and a declared dependency that is the name of one of the
  repository's `pyproject.toml` projects (`[project]` or `[tool.poetry]`, compared as normalized names: `Acme.Core` is
  `acme-core`). So a third-party package sharing the repository's own namespace is not reported missing.
- **Import graph** (`packages`, keyed by dotted name), for each top-level package: an app folder with an
  `__init__.py` whose parent has none. The folders between it and its source root (a `src` folder, a folder with a
  `pyproject.toml`, `setup.py` or `setup.cfg`, or the repository's root) are its namespace, so `core/src/acme/core`
  is `acme.core`. grimp builds each one in a process of its own, with its source root on the path (reading the files,
  never importing them), over its modules alone: imports of other packages are left out. Its cycle breakers are
  picked between the package's children, each squashed with its descendants, and each is one real import between two
  of them; its `cycles` are between children too. Its type-only imports are those grimp leaves out with
  `exclude_type_checking_imports`: under `if TYPE_CHECKING:` or `if typing.TYPE_CHECKING:` (an `else` branch runs). A
  package an installed module of the same name would shadow (one named as a standard library module) is recorded as an
  error.

### TypeScript and JavaScript

Per project: each `package.json` folder, and each `tsconfig.json` folder outside any; a file belongs to the deepest
one holding it. Over its TypeScript and JavaScript app and test files (generated ones left out):

- `packages`: knip and type-coverage read the project's packages, so when it declares some and has no
  `node_modules`, tare installs them in the measured worktree with its lockfile's package manager (pnpm, yarn, bun,
  else npm; lifecycle scripts never run, so Yarn 2.0 to 2.3, which cannot turn them off, are recorded as `failed`;
  Yarn 2 and later write a `node_modules` too, whatever linker the project sets): `present`, `none`, `installed`, or
  `failed` with the error, the rest measured anyway.
- ESLint runs with tare's own config (`src/tare/plugins/eslint_metrics.cjs`), never the repository's, and with its
  inline `eslint-disable` comments off, so the numbers are the same whatever its ESLint setup: cognitive complexity
  per function (average, p95, max, distribution, functions over 15, the `most_complex`, the files the parser could not
  read), the cyclomatic complexity of the `complexity_cap` (the cap read as text from the nearest ESLint config at or
  above the project, never run; none when it sets no `complexity` rule), and the `as` casts (`as const` is none) and
  non-null `!` assertions of `type_looseness`.
- `dead_code` (knip, the project's own knip config if any): unused files, the counts of unused exports, types and
  enum members and the `unused` list naming them, the unused dependencies, the unlisted ones
  (imported, not declared) and unlisted binaries.
- `suppressions`: the markers written after `//` or `/*` (a string holding one counts too).
- `type_looseness.type_coverage` (type-coverage over the project's `tsconfig.json`, or each tsconfig a solution
  config references): identifiers, typed, `any` and the typed share; skipped without a `tsconfig.json`.
- `import_graph` (dependency-cruiser, `depcruise` on PATH, no dependency-cruiser config of the repository): the
  imports between the project's app files (tests left out; type-only imports count, as grimp counts Python's),
  resolved through its tsconfig's `paths` (its own, or the referenced one setting `paths` or `baseUrl`); packages and
  files outside the project are left out. Its cycles and cycle breakers are between files, the breakers picked by
  grimp's same algorithm. Type-only are the imports dependency-cruiser marks so (`import type`, `export type`, braces
  holding only `type` names), a type's `import("./x").T` and `/// <reference>` directives. A default import beside such
  braces (`import b, { type B } from "./b"`) is a runtime one, whatever dependency-cruiser marks. So is an
  `await import("./x")` beside an `import("./x").T` type, of which dependency-cruiser lists only the first: tare then
  runs it a second time over the compiled code, which holds no types. A plain `import` of what turns out to be a type
  counts as a runtime one: tare reads how the import is written.

The tools are found on PATH, and the ESLint packages with `npm root -g`, or in the `node_modules` folder
`TARE_NODE_MODULES` names. type-coverage needs TypeScript 6's compiler API, which TypeScript 7 does not export.

## The dashboard

`tare build-site` writes a static page (HTML, CSS, vanilla JS and Chart.js, loaded from jsDelivr with its integrity
hash) and `data.json`, the stored days reduced to what the charts draw. Its controls pick the range (all, 90 days, 30
days), the resolution (daily, weekly: a level takes the week's last day, churn and net growth sum its days), a log or
linear scale (stacked charts are always linear), and a light or dark theme (the system's by default). The controls
stay in view while scrolling on a wide window. The ? beside a chart's title says in plain words what its metric means.

A module keeps its colour in every chart, and a package or project takes that of the module it lies in when it is free.
Figures of one thing (max, p95, avg) share its colour and differ by their dash. Red is what was removed or reworked, and
the runtime cycle breakers of the graph; grey is the rest, and the lines that only moved.

Its sections:

- **Growth**: code lines of app, test and docs; the test ratio; code lines per module.
- **Slop signals**: markdown lines; comment share; agent instruction files (tokens); duplication; churn (lines added
  and removed, stacked); net growth; suppressions, per marker: Python's `noqa`, `type: ignore` and `ty: ignore`, and
  TypeScript and JavaScript's `eslint-disable`, `@ts-ignore`, `@ts-expect-error` and `@ts-nocheck`, summed over the
  projects (a gap when one project's count is missing).
- **Rework**: the weekly rework rate at 14 and 30 days (reworked lines, % of the lines the week added, over its days
  whose window matured), the survived, moved and reworked shares at 14 and 30 days, and over the range picked, the
  rework of each module and the 20 files with the most reworked lines within 14 days. The latest days are too recent for
  the 30-day window, so its columns cover fewer days than the 14-day ones: each heading gives the days it covers.
- **Structure**: cyclomatic and cognitive complexity (avg, p95, max) next to function length; the function length and
  file size distributions; the modules count and the size of the largest, median and smallest module. Cognitive
  complexity is drawn for Python and for each TypeScript or JavaScript project apart, one colour each, as averages and
  p95 of several projects do not combine. Python and the projects with the most functions take seven colours at most;
  of the other projects only the max is drawn, over all of them. A project without a function has no line.
- **Dependencies**: the import edges of each Python package and TypeScript project over time; its cycle breakers, the
  runtime ones solid, the type-only ones dashed and those of all imports dotted (an older day has only these, and
  leaves a gap in the others); and the largest fan-in and fan-out of a module. The type-only breakers are the
  `cycle_breakers` that break no runtime loop: those that are type-only imports, and those between two nodes no
  runtime cycle holds together. Then, for the last day, the module graph of the package or project picked (the most
  tangled first), drawn with Cytoscape.js (from jsDelivr, with its integrity hash): zoom with the wheel, pan by
  dragging, click a module for what it imports and what imports it; runtime cycle breakers are the thick red links and
  type-only ones the thick dashed purple links (all red when the day does not tell them apart), listed below it by the
  module they import, the one with the most first, then every graph's counts. A Python package is drawn between its
  children (each squashed with its descendants, as import-linter draws it), a TypeScript project between its files.
  `data.json` holds the graphs of the last day alone, and every day's counts.
- **Detected layout** of any day, and the tool versions per day.

A metric a day does not hold (an older snapshot, a language without the plugin that measures it) or whose tool failed
leaves a gap, and a line without any value in the range picked is left out of its chart. The site depends only on the
data and the title: built again from the same data, it is the same, byte for byte.

## The GitHub Action

`action.yml` runs the whole daily cycle, everything under `.tare/` in the workspace:

1. Checks the repository out with its full history, and its data branch (an orphan branch holding only the daily JSON
   files, `tare-data` unless `data-branch` says otherwise, created on the first run) as a worktree of it.
2. Installs tare from the action's own ref with its locked dependencies, and scc, jscpd and every Node.js tool of the
   TypeScript plugin at pinned versions, those tare's own tests run with. pnpm and yarn run through Corepack
   (`action/package-manager.sh`), so each measured project's packages are installed with the version the nearest
   `packageManager` field at or above its lockfile names. Without the field, or when it names another package manager,
   it is a pinned version that reads the lockfile: pnpm 7, 8 or 10, Yarn 1, 3 or 4. That Yarn 3 or 4 may rewrite the
   lockfile its own way in the measured worktree, the versions it locks unchanged. npm is Node.js's own; bun is not
   installed, so the packages of a project with a bun lockfile are recorded as `failed`.
3. Measures every day not stored yet up to yesterday (UTC), so each stored day is whole, and a rerun the same day adds
   no file and deploys the same page. It then announces the gaps (below).
4. Commits the new days to the data branch, builds the site and deploys it with GitHub Pages' deploy action.

The site is built from an empty `.tare/site`, by `tare build-site --path --site`:

- The dashboard goes in the folder `path` (`tare` unless the input says otherwise, the root when empty), which must stay
  inside the site.
- The files of the `site` folder, relative to the workspace, are copied to the root. tare's files replace those of the
  same name in `path`. A `site` that holds `.tare/site`, such as the workspace itself, is an error.
- Where the root has no `index.html`, tare writes one that redirects to `path`.

With `deploy: false` nothing is uploaded or deployed, and `page-url` is empty. The output `site-dir` (`.tare/site`) is
the folder to deploy. A Pages deploy replaces the whole site, so one workflow has to publish all of it.

A gap is a measure the records of the days this run measured hold an `{"error": ...}` for, or a project whose
`packages` are `failed`; a `{"skipped": ...}` is none. Gaps of the same tool in the same project are one, however many
days or measures it touches. Each is a warning on the workflow run and a row of a table in the run's summary: the tool,
the project (or Python package) where there is one, the measures left empty and the error of the last day it happened,
shortened. GitHub shows at most 10 warnings of a step; the summary lists every gap. The run succeeds all the same, and
without a gap there is no warning and no summary. `tare collect --github` does this in any workflow.

Nothing is committed to the measured branch, so the daily run starts no CI and leaves its history alone.
