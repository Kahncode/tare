"""`tare build-site`: the page's series of days, and a site that is the same from the same data."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from tare import store
from tare.cli import main
from tare.site.build import STATIC, SiteError, build, publish
from tare.site.series import graphs, point


def record(day: str, *, app: int, test: int) -> dict[str, Any]:
    """A day's record with what the page reads; the Python plugin's metrics present."""
    category = {"app": {"code": app, "comment": 10}, "test": {"code": test, "comment": 0}, "docs": {"code": 5}}
    summary = {"avg": 2.5, "p95": 6, "max": 9, "distribution": {"1-5": 3, ">50": 1}}
    return {
        "schema": 1,
        "date": day,
        "commit": {"sha": "a" * 40, "date": f"{day}T10:00:00+00:00"},
        "tare": "0.1.0",
        "tools": {"scc": "4.1.0"},
        "layout": {"languages": {"Python": {"files": 3}}, "modules": {".": {"files": 3}}, "tests": {"files": 1}},
        "lines": {"by_category": category, "by_module": {".": {"code": app + test}}, "file_size": summary},
        "functions": {"functions": 4, "length": summary, "cyclomatic": summary},
        "duplication": {"percentage": 1.5, "duplicated_lines": 3},
        "markdown": {"lines": 40, "agent_instructions": {"tokens": 120}},
        "plugins": {
            "python": {
                "cognitive_complexity": {**summary, "functions": 4},
                "suppressions": {"noqa": 2, "type_ignore": 1},
            }
        },
        "git": {"commits": 2, "added": 30, "removed": 10, "net": 20},
    }


def test_a_day_holds_the_numbers_of_each_section() -> None:
    found = point(record("2026-01-01", app=90, test=45))

    assert found["growth"] == {
        "app": 90,
        "test": 45,
        "docs": 5,
        "generated": 0,
        "test_ratio": 0.5,
        "modules": {".": 135},
    }
    assert found["slop"]["comment_share"] == 6.9  # 10 comment lines of 145
    assert (found["slop"]["added"], found["slop"]["removed"]) == (30, 10)
    assert found["slop"]["suppressions"] == {"noqa": 2, "type_ignore": 1}
    python = {"label": "Python", "functions": 4, "avg": 2.5, "p95": 6, "max": 9}
    assert found["structure"]["cognitive"] == {"python": python}
    assert found["structure"]["file_size_distribution"] == {"1-5": 3, ">50": 1}
    assert found["layout"]["languages"] == {"Python": 3}


def test_a_day_holds_its_matured_rework_windows_for_the_series_and_tables() -> None:
    fate = {"added": 10, "survived": 6, "moved": 1, "reworked": 3}
    window = {"end": "b" * 40, **fate, "modules": {"api": fate}, "files": {"api/app.py": fate}}

    found = point({"date": "2026-01-01", "rework": {"30": window, "14": window}})

    assert list(found["rework"]) == ["14", "30"]
    assert found["rework"]["14"] == {
        **fate,
        "modules": {"api": {"added": 10, "reworked": 3}},
        "files": {"api/app.py": 3},
    }
    assert point({"date": "2026-01-02"})["rework"] == {}


def test_a_metric_a_day_does_not_hold_is_none_not_zero() -> None:
    found = point({"date": "2026-01-01", "lines": {"by_category": {"app": {"code": 0}}}})

    assert found["growth"]["test_ratio"] is None
    assert found["slop"]["suppressions"] is None
    assert (found["slop"]["added"], found["slop"]["removed"]) == (None, None)
    assert found["structure"]["cognitive"] == {}
    assert found["structure"]["file_size_distribution"] is None


def web_project(maximum: int, **suppressions: int) -> dict[str, Any]:
    return {
        "cognitive_complexity": {"avg": 1.5, "p95": 4, "max": maximum, "functions": 10},
        "suppressions": {"eslint_disable": 0, "ts_ignore": 0, **suppressions},
    }


def test_a_day_holds_the_web_projects_beside_python() -> None:
    day = record("2026-01-01", app=90, test=45)
    day["plugins"]["typescript"] = {
        "projects": {"web": web_project(12, eslint_disable=3), ".": web_project(7, eslint_disable=2, ts_ignore=1)}
    }

    found = point(day)

    assert found["slop"]["suppressions"] == {"noqa": 2, "type_ignore": 1, "eslint_disable": 5, "ts_ignore": 1}
    cognitive = found["structure"]["cognitive"]
    assert list(cognitive) == ["python", "typescript:.", "typescript:web"]
    assert cognitive["typescript:web"] == {
        "label": "web (TypeScript)",
        "functions": 10,
        "avg": 1.5,
        "p95": 4,
        "max": 12,
    }


def test_a_web_project_that_failed_or_holds_no_function_is_never_zero() -> None:
    nothing = {"avg": 0, "p95": 0, "max": 0, "functions": 0}
    failed = {"tool": "eslint", "error": "not installed"}
    projects = {
        "config": {**web_project(0, eslint_disable=1), "cognitive_complexity": nothing},
        "old": {},
        "web": {**web_project(0, eslint_disable=1), "cognitive_complexity": failed},
    }

    found = point({"date": "2026-01-01", "plugins": {"typescript": {"projects": projects}}})

    assert found["structure"]["cognitive"] == {"typescript:web": None}
    assert found["slop"]["suppressions"] is None  # `old` holds no count: a sum of the others would understate it


def test_the_site_holds_every_day_in_order_and_is_the_same_when_built_again(tmp_path: Path) -> None:
    data = tmp_path / "data"
    store.write(data, date(2026, 1, 2), record("2026-01-02", app=100, test=50))
    store.write(data, date(2026, 1, 1), record("2026-01-01", app=90, test=45))

    first = _files(build(data, tmp_path / "site", "owner/<repo>"))
    again = _files(build(data, tmp_path / "again", "owner/<repo>"))

    assert set(first) == {*STATIC, "data.json"}
    assert first == again
    payload = json.loads(first["data.json"])
    assert [day["date"] for day in payload["days"]] == ["2026-01-01", "2026-01-02"]
    assert payload["graphs"] == []  # the last day measured no module graph
    assert b"<h1>owner/&lt;repo&gt;</h1>" in first["index.html"]
    assert b'id="rework-tables"' in first["index.html"]
    assert b'id="graph"' in first["index.html"]


def test_the_command_titles_the_page_and_refuses_a_missing_data_folder(tmp_path: Path) -> None:
    data = tmp_path / "data"
    store.write(data, date(2026, 1, 1), record("2026-01-01", app=1, test=1))
    out = tmp_path / "site"

    assert main(["build-site", "--data", str(data), "--out", str(out), "--title", "acme/app"]) == 0
    assert json.loads((out / "data.json").read_text(encoding="utf-8"))["title"] == "acme/app"
    assert main(["build-site", "--data", str(tmp_path / "absent"), "--out", str(out)]) == 1


# A package's graph as the Python plugin recorded it before the runtime figures: `run` and `steps` import each other through two modules
PACKAGE_GRAPH = {
    "package": "acme.sdk",
    "path": "sdk/src/acme/sdk",
    "modules": 5,
    "edges": 4,
    "fan_in": {"max": 2, "module": "acme.sdk.run"},
    "fan_out": {"max": 2, "module": "acme.sdk.steps.agent"},
    "cycle_breakers": [["acme.sdk.run", "acme.sdk.steps.agent"]],
    "cycles": [["acme.sdk.run", "acme.sdk.steps"]],
    "imports": {
        "acme.sdk": ["acme.sdk.run"],
        "acme.sdk.run": ["acme.sdk.steps.agent"],
        "acme.sdk.steps.agent": ["acme.sdk.run", "acme.sdk.steps.base"],
    },
}
PROJECT_GRAPH = {**PACKAGE_GRAPH, "package": None, "imports": {"src/a.ts": ["src/b.ts"]}, "cycle_breakers": []}


def graph_record(day: str) -> dict[str, Any]:
    return {
        "date": day,
        "lines": {"by_module": {name: {"code": 1} for name in (".", "sd", "sdk", "web")}},
        "plugins": {
            "python": {"import_graph": {"packages": {"acme.sdk": PACKAGE_GRAPH, "broken": {"error": "grimp failed"}}}},
            "typescript": {"projects": {"web": {"import_graph": {"tool": "dependency-cruiser", **PROJECT_GRAPH}}}},
        },
    }


def test_a_day_holds_the_counts_of_each_module_graph() -> None:
    found = point(graph_record("2026-01-01"))["dependencies"]

    assert found == {
        "python:acme.sdk": {
            "label": "acme.sdk",
            "module": "sdk",
            "modules": 5,
            "edges": 4,
            "cycle_breakers": 1,
            "runtime_cycle_breakers": None,  # an older record: a gap
            "type_only_cycle_breakers": None,
            "fan_in": 2,
            "fan_out": 2,
        },
        "typescript:web": {
            "label": "web (TypeScript)",
            "module": "web",
            "modules": 5,
            "edges": 4,
            "cycle_breakers": 0,
            "runtime_cycle_breakers": None,
            "type_only_cycle_breakers": None,
            "fan_in": 2,
            "fan_out": 2,
        },
    }
    assert point({"date": "2026-01-02"})["dependencies"] == {}


def test_a_python_graph_is_drawn_between_the_packages_children_and_marks_its_breakers() -> None:
    python, typescript = graphs(graph_record("2026-01-01"))

    assert python["nodes"] == [
        {"id": "acme.sdk", "modules": 1, "label": "__init__"},
        {"id": "acme.sdk.run", "modules": 1, "label": "run"},
        {"id": "acme.sdk.steps", "modules": 2, "label": "steps"},
    ]
    # steps.agent -> steps.base stays inside `steps`; the breaker run -> steps.agent marks run -> steps
    assert python["links"] == [
        {"source": "acme.sdk", "target": "acme.sdk.run", "imports": 1, "breaker": None},
        {"source": "acme.sdk.run", "target": "acme.sdk.steps", "imports": 1, "breaker": "unknown"},
        {"source": "acme.sdk.steps", "target": "acme.sdk.run", "imports": 1, "breaker": None},
    ]
    assert python["cycle_breakers"] == [["acme.sdk.run", "acme.sdk.steps.agent"]]
    assert python["cycles"] == [2]
    assert typescript["nodes"] == [
        {"id": "src/a.ts", "modules": 1, "label": "a.ts"},
        {"id": "src/b.ts", "modules": 1, "label": "b.ts"},
    ]


def test_the_breakers_of_runtime_loops_and_of_type_only_ones_are_told_apart() -> None:
    graph = {
        **PACKAGE_GRAPH,
        "package": "app",
        "imports": {
            "app.a": ["app.b"],
            "app.b": ["app.a", "app.c"],
            "app.c": ["app.b", "app.d.x"],
            "app.d.y": ["app.c"],
        },
        "type_only_imports": {"app.b": ["app.c"], "app.d.y": ["app.c"]},
        # b -> c is type-only; c -> d.x runs, but only the type import d.y -> c closes its loop; b -> a and a -> b break
        # the same runtime loop, each nominated on its own graph
        "cycle_breakers": [["app.b", "app.a"], ["app.b", "app.c"], ["app.c", "app.d.x"]],
        "cycles": [["app.a", "app.b", "app.c", "app.d"]],
        "runtime_cycle_breakers": [["app.a", "app.b"]],
        "runtime_cycles": [["app.a", "app.b"]],
    }
    record = {"date": "2026-01-01", "plugins": {"python": {"import_graph": {"packages": {"app": graph}}}}}

    counts = point(record)["dependencies"]["python:app"]
    drawn = graphs(record)[0]

    assert (counts["runtime_cycle_breakers"], counts["type_only_cycle_breakers"]) == (1, 2)
    assert drawn["type_only_cycle_breakers"] == [["app.b", "app.c"], ["app.c", "app.d.x"]]
    assert {(link["source"], link["target"]): link["breaker"] for link in drawn["links"] if link["breaker"]} == {
        ("app.a", "app.b"): "runtime",
        ("app.b", "app.c"): "type-only",
        ("app.c", "app.d"): "type-only",
    }


def test_the_site_holds_the_module_graphs_of_the_last_day_alone(tmp_path: Path) -> None:
    data = tmp_path / "data"
    store.write(data, date(2026, 1, 1), graph_record("2026-01-01"))
    last = graph_record("2026-01-02")
    del last["plugins"]["typescript"]
    store.write(data, date(2026, 1, 2), last)

    payload = json.loads((build(data, tmp_path / "site", "acme") / "data.json").read_text(encoding="utf-8"))

    assert [graph["key"] for graph in payload["graphs"]] == ["python:acme.sdk"]
    assert list(payload["days"][0]["dependencies"]) == ["python:acme.sdk", "typescript:web"]


def _files(folder: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(folder.iterdir())}


def test_the_dashboard_goes_in_a_folder_of_the_site_with_a_root_that_leads_to_it(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()

    publish(tmp_path / "data", tmp_path / "out", "t", path="tare")

    assert (tmp_path / "out" / "tare" / "data.json").is_file()
    assert 'url=tare/"' in (tmp_path / "out" / "index.html").read_text(encoding="utf-8")


def test_your_own_files_take_the_root_of_the_site(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / "index.html").write_text("mine", encoding="utf-8")

    publish(tmp_path / "data", tmp_path / "out", "t", path="tare", site=tmp_path / "pages")

    assert (tmp_path / "out" / "index.html").read_text(encoding="utf-8") == "mine"
    assert (tmp_path / "out" / "tare" / "index.html").is_file()


@pytest.mark.parametrize(("path", "site"), [("../up", None), ("/abs", None), ("tare", "."), ("tare", "absent")])
def test_folders_that_cannot_make_a_site_are_refused(tmp_path: Path, path: str, site: str | None) -> None:
    (tmp_path / "data").mkdir()

    with pytest.raises(SiteError):
        publish(tmp_path / "data", tmp_path / "out", "t", path=path, site=site and tmp_path / site)
