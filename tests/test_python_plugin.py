from pathlib import Path

import pytest
from repos import commit, init
from sample import SAMPLE

from tare.detect import detect
from tare.plugins import active, python
from tare.plugins.python import PythonPlugin, ruff_cap


def test_python_metrics(tmp_path: Path) -> None:
    root = init(tmp_path / "repo")
    commit(root, "2026-01-01T10:00:00", SAMPLE)
    layout = detect(root)

    found = PythonPlugin().collect(layout)

    assert [plugin.name for plugin in active(layout)] == ["python", "typescript"]
    assert found["files"] == 3  # the generated module and the migration are left out
    # the suppression written inside a string is no comment
    assert found["suppressions"] == {"noqa": 1, "type_ignore": 1, "ty_ignore": 1}
    # grade: two branches, complexity 3, at the repository's cap of 3
    assert found["complexity_cap"] == {"cap": 3, "source": "pyproject.toml", "functions": 4, "at_cap": 1, "over_cap": 0}
    # over the app alone: what only tests call is dead too
    assert found["dead_code"]["by_type"] == {"function": 3}  # grade, size, never_called
    cognitive = found["cognitive_complexity"]
    assert cognitive["functions"] == 4
    assert cognitive["max"] == 2


WORST = """\
import json


def small(a):
    if a:
        return 1


class Big:
    def deep(self, a):
        for b in a:
            if b:
                return b
        return None
        print(a)
"""


def test_the_worst_functions_and_dead_code_are_named(tmp_path: Path) -> None:
    root = init(tmp_path / "répo sitory")
    commit(root, "2026-01-01T10:00:00", {"core/b.py": WORST, "core/a.py": WORST, "tests/test_a.py": WORST})

    found = PythonPlugin().collect(detect(root))

    named = found["cognitive_complexity"]["most_complex"]
    assert [(entry["file"], entry["line"], entry["name"], entry["value"]) for entry in named["app"]] == [
        ("core/a.py", 10, "Big::deep", 3),
        ("core/b.py", 10, "Big::deep", 3),
        ("core/a.py", 4, "small", 1),
        ("core/b.py", 4, "small", 1),
    ]
    assert [entry["file"] for entry in named["test"]] == ["tests/test_a.py"] * 2
    unused = found["dead_code"]["unused"]
    assert set(unused) == {"app"}  # vulture reads no test
    in_a = [entry for entry in unused["app"] if entry["file"] == "core/a.py"]
    # the most certain first, then the largest
    assert [(entry["type"], entry["confidence"], entry["lines"]) for entry in in_a] == [
        ("unreachable_code", 100, 1),
        ("import", 90, 1),
        ("class", 60, 7),
        ("method", 60, 6),
        ("function", 60, 3),
    ]
    assert found["dead_code"]["items"] == len(unused["app"]) == 10


def test_the_cap_is_ruffs_default_without_a_config(tmp_path: Path) -> None:
    assert ruff_cap(tmp_path) == (10, "ruff's default")
    (tmp_path / "ruff.toml").write_text("[mccabe]\nmax-complexity = 12\n", encoding="utf-8")
    assert ruff_cap(tmp_path) == (12, "ruff.toml")


TYPED = """\
from typing import Any, cast
import typing

import notinstalled_pkg


class Store:
    def get(self, key: str) -> Any:
        return cast("Any", key)

    def put(self, key, value: typing.Any) -> None:
        pass


def loose(items):
    return typing.cast(list, items)


async def fetch(url: str, *args: int, **kwargs: str) -> str:
    return url
"""


def test_type_looseness_and_dependencies(tmp_path: Path) -> None:
    root = init(tmp_path / "repo")
    files = {
        "pyproject.toml": '[project]\nname = "typed"\nversion = "1"\ndependencies = ["unused-pkg"]\n',
        "typed/__init__.py": "",
        "typed/store.py": TYPED,
        "tools/pyproject.toml": '[project]\nname = "tools"\nversion = "1"\ndependencies = []\n',
        "tools/run.py": "import yaml_free_pkg\n",
    }
    commit(root, "2026-01-01T10:00:00", files)

    found = PythonPlugin().collect(detect(root))

    # get and fetch are complete; put misses `key`, loose everything; `cast("Any", ...)` names it in a string
    assert found["type_looseness"] == {"functions": 4, "annotated": 2, "annotated_share": 0.5, "any": 2, "casts": 2}
    projects = found["dependencies"]["projects"]
    assert projects["."]["missing"] == ["notinstalled_pkg"]  # tools/ is its own project, left to its own run
    assert projects["."]["unused"] == ["unused-pkg"]
    assert projects["tools"]["missing"] == ["yaml_free_pkg"]


@pytest.mark.parametrize(
    ("core", "api", "module"),
    [("core/src/acme/core", "api/src/acme/api", "acme.core"), ("core/acme_core", "api/acme_api", "acme_core")],
    ids=["shared namespace", "no namespace"],
)
def test_a_workspaces_own_packages_are_no_dependency_finding(tmp_path: Path, core: str, api: str, module: str) -> None:
    root = init(tmp_path / "répo sitory")
    files = {
        "pyproject.toml": '[project]\nname = "acme"\nversion = "1"\ndependencies = ["acme-api"]\n',
        "core/pyproject.toml": '[project]\nname = "Acme.Core"\nversion = "1"\ndependencies = []\n',
        f"{core}/__init__.py": "",
        f"{core}/base.py": f"import {module}\nimport notinstalled_pkg\n",
        "worker/pyproject.toml": '[tool.poetry]\nname = "acme-worker"\nversion = "1"\n',
        "api/pyproject.toml": (
            '[project]\nname = "acme-api"\nversion = "1"\n'
            'dependencies = ["acme_core", "acme-worker", "unused-pkg"]\n'
            '[dependency-groups]\ndev = ["acme"]\n'  # the namespace itself, as a dev dependency the app imports
        ),
        f"{api}/__init__.py": f"import {module}.base\nimport notinstalled_pkg\n",
    }
    commit(root, "2026-01-01T10:00:00", files)

    projects = PythonPlugin().collect(detect(root))["dependencies"]["projects"]

    none = {"missing": [], "unused": [], "transitive": [], "misplaced_dev": [], "standard_library": []}
    assert projects == {
        ".": none,
        "api": {**none, "missing": ["notinstalled_pkg"], "unused": ["unused-pkg"]},
        "core": {**none, "missing": ["notinstalled_pkg"]},
        "worker": none,
    }


def test_a_dependency_check_that_cannot_run_is_recorded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = init(tmp_path / "repo")
    commit(root, "2026-01-01T10:00:00", {"pyproject.toml": "[project]\nname = 'x'\n", "x.py": "X = 1\n"})
    monkeypatch.setattr(python, "DEPTRY_MODULE", "tare_no_such_module")

    found = PythonPlugin().collect(detect(root))

    assert "error" in found["dependencies"]["projects"]["."]
    assert found["type_looseness"]["functions"] == 0


def test_each_top_level_package_has_its_import_graph_and_cycle_breakers(tmp_path: Path) -> None:
    root = init(tmp_path / "repo")
    files = {
        # a namespace package under src/: `acme.shop`, the folders up to src/ make its name
        "shop/pyproject.toml": '[project]\nname = "acme-shop"\n',
        "shop/src/acme/shop/__init__.py": "",
        "shop/src/acme/shop/orders.py": "from acme.shop import billing\n",
        "shop/src/acme/shop/billing/__init__.py": "",
        "shop/src/acme/shop/billing/invoice.py": "from acme.shop.orders import Order\nfrom . import tax\n",
        "shop/src/acme/shop/billing/tax.py": "import json\n",
        "shop/src/acme/shop/cli.py": "from acme.shop import orders\nfrom acme.shop.billing import invoice\n",
        # a package at the root, and one named as the standard library's: grimp would read that one instead
        "tool/__init__.py": "",
        "tool/run.py": "from tool import __name__ as NAME\n",
        "email/__init__.py": "",
        "shop/tests/test_orders.py": "from acme.shop import orders\n",
    }
    commit(root, "2026-01-01T10:00:00", files)
    layout = detect(root)

    assert python.packages(layout) == {
        "acme.shop": ("acme.shop", "shop/src/acme/shop", "shop/src"),
        "email": ("email", "email", "."),
        "tool": ("tool", "tool", "."),
    }
    graphs = PythonPlugin().collect(layout)["import_graph"]["packages"]

    shop = graphs["acme.shop"]
    assert shop["imports"] == {
        "acme.shop.billing.invoice": ["acme.shop.billing.tax", "acme.shop.orders"],
        "acme.shop.cli": ["acme.shop.billing.invoice", "acme.shop.orders"],
        "acme.shop.orders": ["acme.shop.billing"],
    }
    assert (shop["modules"], shop["edges"]) == (6, 5)
    assert shop["fan_in"] == {"max": 2, "module": "acme.shop.orders"}
    assert shop["fan_out"] == {"max": 2, "module": "acme.shop.billing.invoice"}
    # orders and billing import each other: one of the two real imports is the breaker
    assert shop["cycles"] == [["acme.shop.billing", "acme.shop.orders"]]
    assert len(shop["cycle_breakers"]) == 1
    assert shop["cycle_breakers"][0] in (
        ["acme.shop.orders", "acme.shop.billing"],
        ["acme.shop.billing.invoice", "acme.shop.orders"],
    )
    # every import runs: the runtime figures are the full ones
    assert shop["runtime_cycles"] == shop["cycles"]
    assert shop["runtime_cycle_breakers"] == shop["cycle_breakers"]
    assert shop["type_only_imports"] == {}
    assert graphs["tool"]["imports"] == {"tool.run": ["tool"]}
    assert "shadows it" in graphs["email"]["error"]


def test_a_loop_closed_under_type_checking_is_not_a_runtime_cycle(tmp_path: Path) -> None:
    root = init(tmp_path / "repo")
    guarded = "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from app import {}\n"
    files = {
        "app/__init__.py": "",
        "app/model.py": guarded.format("view"),
        "app/view.py": "from app import model\n",
        # both ways, the runtime one inside a function: it counts as a runtime import
        "app/job.py": guarded.format("queue") + "def run():\n    from app import queue\n",
        "app/queue.py": "from app import job\n",
    }
    commit(root, "2026-01-01T10:00:00", files)

    graph = PythonPlugin().collect(detect(root))["import_graph"]["packages"]["app"]

    assert graph["cycles"] == [["app.job", "app.queue"], ["app.model", "app.view"]]
    assert len(graph["cycle_breakers"]) == 2
    assert graph["runtime_cycles"] == [["app.job", "app.queue"]]
    assert len(graph["runtime_cycle_breakers"]) == 1
    assert graph["type_only_imports"] == {"app.model": ["app.view"]}
