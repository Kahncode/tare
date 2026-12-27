import sys
from pathlib import Path
from typing import Any

import pytest
from repos import commit, init, write

from tare.detect import detect
from tare.plugins import active
from tare.plugins.typescript import TypeScriptPlugin, eslint_cap, install, projects

UTIL = """\
export function grade(score: number): string {
  if (score > 90) {
    return "a";
  }
  return score > 50 ? "b" : "c";
}

export const unusedExport = 1;

export function first(items: string[] | undefined): string {
  return items![0] as string;
}
"""

INDEX = """\
import { first, grade } from "./util";

const loose: any = JSON.parse("{}");
const label = { name: "x" } as const;
// eslint-disable-next-line no-console
console.log(grade(loose.score as number), first(undefined), label.name);
"""

PROJECT = {
    "app/package.json": '{"name": "app", "private": true, "dependencies": {"left-pad": "1.3.0"}}\n',
    "app/tsconfig.json": """{
  // strict, as most projects
  "compilerOptions": {"strict": true, "noEmit": true, "target": "es2022", "module": "esnext",
                      "moduleResolution": "bundler",},
  "include": ["src"],
}
""",
    "app/src/index.ts": INDEX,
    "app/src/util.ts": UTIL,
    "app/src/orphan.ts": "// @ts-ignore\nexport const orphan = 1;\n",
}

# Configs ESLint would find from the project (it looks up to the root): tare reads only the `complexity` cap.
# This one throws, and imports packages the repository does not have.
BROKEN_CONFIG = 'import nope from "eslint-plugin-nope";\nthrow new Error("broken");\n'
STRICT_CONFIG = 'export default [{ rules: { "sonarjs/cognitive-complexity": "off", complexity: ["error", 2] } }];\n'


def project(tmp_path: Path, name: str, extra: dict[str, str] | None = None) -> Path:
    root = init(tmp_path / name)
    commit(root, "2026-01-01T10:00:00", {**PROJECT, **(extra or {})})
    (root / "app" / "node_modules").mkdir()  # its packages count as installed: no download in a test
    return root


def measure(root: Path) -> dict[str, Any]:
    return TypeScriptPlugin().collect(detect(root))["projects"]["app"]


@pytest.mark.usefixtures("requires_ts_tools")
def test_typescript_metrics_whatever_the_repositorys_eslint_config(tmp_path: Path) -> None:
    bare = measure(project(tmp_path, "bare"))
    broken = measure(project(tmp_path, "broken", {"eslint.config.js": BROKEN_CONFIG}))
    strict = measure(project(tmp_path, "strict", {"eslint.config.mjs": STRICT_CONFIG}))

    assert bare["files"] == 3
    assert bare["packages"] == {"status": "present"}
    assert bare["suppressions"] == {"eslint_disable": 1, "ts_ignore": 1, "ts_expect_error": 0, "ts_nocheck": 0}
    cognitive = bare["cognitive_complexity"]
    assert (cognitive["functions"], cognitive["max"], cognitive["unparsed"]) == (2, 2, [])  # grade: if, ternary
    assert bare["dead_code"]["files"] == ["app/src/orphan.ts"]
    assert bare["dead_code"]["exports"] == 1
    assert bare["dead_code"]["dependencies"] == ["left-pad"]
    looseness = bare["type_looseness"]
    assert (looseness["as_casts"], looseness["non_null_assertions"]) == (2, 1)  # `as const` is no cast
    assert looseness["type_coverage"]["any"] >= 1
    assert looseness["type_coverage"]["share"] < 1
    assert bare["complexity_cap"] == {"cap": None, "source": None, "functions": 2}
    # tare's own config, never the repository's: only the cap it sets is read from it
    assert strict["complexity_cap"] == {
        "cap": 2,
        "source": "eslint.config.mjs",
        "functions": 2,
        "at_cap": 0,
        "over_cap": 1,
    }
    for other in (broken, strict):
        assert {key: value for key, value in other.items() if key != "complexity_cap"} == {
            key: value for key, value in bare.items() if key != "complexity_cap"
        }
    assert broken["complexity_cap"] == bare["complexity_cap"]


SHAPES = """\
export const typed: (a: number) => number = (a) => (a ? 1 : 2);
export class Shape {
  @dec((x) => x)
  area(a = () => 1) {
    if (a) { return [1].map((v) => { if (v) { if (a) { return 1; } } return 2; }); }
  }
  field = function () { return this ? 1 : 2; };
}
export default function (a: number) { return a ? 1 : 2; }
export enum Color { Red, Blue }
export type Unused = string;
"""


@pytest.mark.usefixtures("requires_ts_tools")
def test_the_worst_functions_and_dead_code_are_named(tmp_path: Path) -> None:
    main = 'import { Color, Shape } from "./shapes";\nconsole.log(Color.Red, Shape);\n'
    many = "".join(f"export const unused{index:02} = {index};\n" for index in range(25))
    extra = {"app/src/shapes.ts": SHAPES, "app/src/index.ts": INDEX + main, "app/src/many.ts": many}
    extra["app/src/index.ts"] += 'import "./many";\n'
    extra["app/src/shapes.test.ts"] = SHAPES
    root = project(tmp_path, "répo sitory", extra)

    found = measure(root)

    named = found["cognitive_complexity"]["most_complex"]
    app = [(entry["line"], entry["name"], entry["value"]) for entry in named["app"] if "shapes" in entry["file"]]
    assert app == [
        (5, "(anonymous)", 3),
        (1, "typed", 1),
        (3, "area", 1),
        (7, "field", 1),
        (9, "(anonymous)", 1),
    ]
    assert {entry["file"] for entry in named["test"]} == {"app/src/shapes.test.ts"}
    dead = found["dead_code"]
    unused = dead["unused"]["app"]
    assert unused[0] == {"file": "app/src/many.ts", "line": 1, "name": "unused00", "type": "export"}
    assert len(unused) == 20 < dead["exports"]
    assert (dead["types"], dead["enum_members"]) == (1, 1)

    (root / "app/src/many.ts").write_text("export {};\n", encoding="utf-8")
    entries = [(entry["name"], entry["type"]) for entry in measure(root)["dead_code"]["unused"]["app"]]
    assert entries == [
        ("typed", "export"),
        ("default", "export"),
        ("Color.Blue", "enum_member"),
        ("Unused", "type"),
        ("unusedExport", "export"),
    ]


def test_a_tool_that_cannot_run_is_recorded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = init(tmp_path / "repo")
    commit(root, "2026-01-01T10:00:00", PROJECT)
    layout = detect(root)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))  # no node, npm, pnpm, knip or type-coverage
    monkeypatch.delenv("TARE_NODE_MODULES", raising=False)

    found = TypeScriptPlugin().collect(layout)["projects"]["app"]

    assert [plugin.name for plugin in active(layout)] == ["typescript"]
    assert found["packages"]["status"] == "failed"
    assert "npm is not on PATH" in found["packages"]["error"]
    sections = (found["cognitive_complexity"], found["dead_code"], found["type_looseness"]["type_coverage"])
    for section in (*sections, found["import_graph"]):
        assert "error" in section
    assert found["suppressions"]["ts_ignore"] == 1  # read by tare itself
    assert TypeScriptPlugin().versions()["knip"] == "missing"


@pytest.mark.parametrize(
    ("version", "lockfile", "command"),
    [
        ("1.22.22", "# yarn lockfile v1\n", "yarn install --frozen-lockfile --ignore-scripts"),
        ("2.4.3", "# generated\n\n__metadata:\n  version: 4\n", "yarn install --skip-builds"),
        ("3.0.2", "# generated\n\n__metadata:\n  version: 4\n", "yarn install --mode=skip-build"),
    ],
)
@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in for yarn is a shell script")
def test_yarn_installs_with_the_flags_its_version_takes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str, lockfile: str, command: str
) -> None:
    write(tmp_path, {"web/package.json": '{"dependencies": {"left-pad": "1.3.0"}}', "web/yarn.lock": lockfile})
    write(tmp_path / "bin", {"yarn": f"#!/bin/sh\necho {version}\n"})  # stands for the download
    (tmp_path / "bin" / "yarn").chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))

    assert install(tmp_path, tmp_path / "web") == {"status": "installed", "command": command}


@pytest.mark.usefixtures("requires_ts_tools")
def test_the_module_graph_holds_the_app_files_imports_and_cycle_breakers(tmp_path: Path) -> None:
    root = init(tmp_path / "repo")
    files = {
        "app/package.json": '{"name": "app", "private": true}\n',
        "app/tsconfig.json": '{"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["src/*"]}}, "include": ["src"]}\n',
        "app/src/a.ts": 'import { b } from "./b";\nexport const a = () => b;\n',
        "app/src/b.ts": 'import type { A } from "@/types";\nimport { a } from "./a";\nexport const b = (x: A) => a;\n',
        "app/src/types.ts": "export type A = string;\n",
        "app/src/main.ts": 'import { a } from "./a";\nimport left from "left-pad";\nexport default [a, left];\n',
        "app/src/a.test.ts": 'import { a } from "./a";\nexport const check = a;\n',  # tests are left out
    }
    commit(root, "2026-01-01T10:00:00", files)
    (root / "app" / "node_modules").mkdir()

    graph = measure(root)["import_graph"]

    assert graph["tool"] == "dependency-cruiser"
    # the alias resolves through the tsconfig's paths, the type-only import counts, the package does not
    assert graph["imports"] == {
        "src/a.ts": ["src/b.ts"],
        "src/b.ts": ["src/a.ts", "src/types.ts"],
        "src/main.ts": ["src/a.ts"],
    }
    assert (graph["modules"], graph["edges"]) == (4, 4)
    assert graph["fan_in"] == {"max": 2, "module": "src/a.ts"}
    assert graph["cycles"] == [["src/a.ts", "src/b.ts"]]
    assert len(graph["cycle_breakers"]) == 1
    assert graph["cycle_breakers"][0] in (["src/a.ts", "src/b.ts"], ["src/b.ts", "src/a.ts"])
    # the loop is of plain imports: it is there at run time too
    assert graph["runtime_cycles"] == graph["cycles"]
    assert graph["runtime_cycle_breakers"] == graph["cycle_breakers"]
    assert graph["type_only_imports"] == {"src/b.ts": ["src/types.ts"]}


@pytest.mark.usefixtures("requires_ts_tools")
def test_a_loop_closed_by_a_type_import_is_not_a_runtime_cycle(tmp_path: Path) -> None:
    root = init(tmp_path / "repo")
    # each file imports hub.ts its own way, and hub.ts imports each of them for its value
    ways = {
        "braces": 'import { type H } from "./hub";\nexport const v = (h: H) => h;\n',
        "statement": 'import type { H } from "./hub";\nexport const v = (h: H) => h;\n',
        "inline": 'export const v = (h: import("./hub").H) => h;\n',
        "both": 'import type { H } from "./hub";\nimport { h } from "./hub";\nexport const v = (x: H) => [x, h];\n',
        # dependency-cruiser marks this one type-only, though the default export is a value
        "default": 'import hub, {\n  type H,\n} from "./hub";\nexport const v = (h: H) => [h, hub];\n',
        # dependency-cruiser lists only the type of these two imports
        "lazy": 'let hub: typeof import("./hub") | undefined;\n'
        'export const v = async () => (hub ??= await import("./hub"));\n',
        "comment": 'export const v = (h: import("./hub").H) => h; // not `await import("./hub")`\n',
    }
    hub = "".join(f'import {{ v as {name}_ }} from "./{name}";\n' for name in ways)
    used = ", ".join(f"{name}_" for name in ways)
    files = {
        "app/package.json": '{"name": "app", "private": true}\n',
        "app/hub.ts": f"{hub}export type H = string;\nexport const h = () => [{used}];\nexport default h;\n",
        **{f"app/{name}.ts": source for name, source in ways.items()},
    }
    commit(root, "2026-01-01T10:00:00", files)

    graph = measure(root)["import_graph"]

    assert graph["cycles"] == [sorted(["hub.ts", *(f"{name}.ts" for name in ways)])]
    assert graph["runtime_cycles"] == [["both.ts", "default.ts", "hub.ts", "lazy.ts"]]
    assert len(graph["runtime_cycle_breakers"]) == 3
    type_only = ("braces.ts", "comment.ts", "inline.ts", "statement.ts")
    assert graph["type_only_imports"] == {name: ["hub.ts"] for name in type_only}


def test_projects_are_package_folders_and_tsconfig_folders_outside_them(tmp_path: Path) -> None:
    root = init(tmp_path / "repo")
    files = {
        "web/package.json": "{}",
        "web/src/a.ts": "",
        "web/tools/tsconfig.json": "{}",  # inside a package: no project of its own
        "web/tools/b.ts": "",
        "web/packages/ui/package.json": "{}",
        "web/packages/ui/c.tsx": "",
        "scripts/tsconfig.json": "{}",
        "scripts/d.js": "",
        "loose.ts": "",  # in no project
        "web/src/schema.ts": "// @generated\n",
    }
    commit(root, "2026-01-01T10:00:00", files)

    assert projects(detect(root)) == {
        "scripts": ["scripts/d.js"],
        "web": ["web/src/a.ts", "web/tools/b.ts"],
        "web/packages/ui": ["web/packages/ui/c.tsx"],
    }


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ('export default [{ rules: { complexity: ["error", 12] } }];', 12),
        ("export default [{ rules: { complexity: ['warn', { max: 8 }] } }];", 8),
        ('export default [{ rules: { "complexity": "error" } }];', 20),  # the rule's default
        ('export default [{ rules: { complexity: "off" } }];', None),
        ('export default [{ rules: { "sonarjs/cognitive-complexity": ["error", 5] } }];', None),
    ],
)
def test_the_cap_is_the_eslint_complexity_rules_max(tmp_path: Path, config: str, expected: int | None) -> None:
    (tmp_path / "web").mkdir()
    (tmp_path / "eslint.config.js").write_text(config, encoding="utf-8")

    found = eslint_cap(tmp_path, tmp_path / "web")

    assert (found[0] if found else None) == expected
