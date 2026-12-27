from pathlib import Path

import pytest
from repos import commit, init

from tare import gaps
from tare.cli import main

NO_KNIP = {"tool": "knip", "error": "knip is not on PATH"}
NO_ESLINT = {"tool": "eslint", "error": "eslint is not installed globally"}
WHOLE = {
    "packages": {"status": "installed", "command": "pnpm install"},
    "cognitive_complexity": {"average": 1},
    "complexity_cap": {"cap": None, "source": None},
    "dead_code": {"files": []},
    "type_looseness": {"type_coverage": {"skipped": "no tsconfig.json"}, "as_casts": 0},
    "import_graph": {"tool": "dependency-cruiser", "imports": {"error": ["tool"]}},
}


def typescript(**projects: dict) -> dict:
    return {"plugins": {"typescript": {"projects": projects}}}


def test_a_gap_is_a_tools_errors_in_a_project_once_for_every_day() -> None:
    broken = {
        **WHOLE,
        "packages": {"status": "failed", "command": "pnpm install", "tool": "pnpm", "error": "no network"},
        "cognitive_complexity": NO_ESLINT,
        "complexity_cap": NO_ESLINT,
        "dead_code": NO_KNIP,
        "import_graph": {"tool": "dependency-cruiser", "error": "bad tsconfig"},
    }
    python = {
        "dependencies": {"tool": "deptry", "projects": {".": {"error": "deptry crashed"}, "core": {"missing": []}}},
        "import_graph": {
            "tool": "grimp",
            "packages": {"acme": {"path": "acme", "error": "shadowed"}, "status": {"modules": 1}},
        },
    }
    later = {**WHOLE, "dead_code": {"tool": "knip", "error": "knip exited with 2"}}

    found = gaps.find([typescript(web=broken, api=WHOLE), {"plugins": {"python": python}}, typescript(web=later)])

    assert [(gap.tool, gap.project, gap.measures, gap.error) for gap in found] == [
        ("deptry", ".", ["dependencies"], "deptry crashed"),
        ("grimp", "acme", ["import_graph"], "shadowed"),
        ("dependency-cruiser", "web", ["import_graph"], "bad tsconfig"),
        (
            "eslint",
            "web",
            [
                "cognitive_complexity",
                "type_looseness.as_casts",
                "type_looseness.non_null_assertions",
                "complexity_cap",
            ],
            "eslint is not installed globally",
        ),
        ("knip", "web", ["dead_code"], "knip exited with 2"),
        ("pnpm", "web", ["packages"], "no network"),
    ]
    assert gaps.find([typescript(web=WHOLE), {}]) == []


def test_an_error_cannot_break_out_of_its_warning_or_its_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    gaps.announce([gaps.Gap("knip", "web", ["dead_code"], "50%\n::error::a | `b`\n" + "x" * 5000)])

    (warning,) = capsys.readouterr().out.splitlines()
    assert warning.startswith("::warning ")
    assert "50%25 ::error::a" in warning
    row = summary.read_text(encoding="utf-8").splitlines()[-1]
    assert "a \\| 'b'" in row
    assert max(len(warning), len(row)) < 600


@pytest.mark.usefixtures("requires_tools", "requires_ts_tools")
def test_collect_announces_the_gaps_of_the_days_it_measured_and_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = init(tmp_path / "repo é")
    commit(root, "2026-01-01T10:00:00", {"web/package.json": "{}", "web/a.ts": "export const a = 1;\n"})
    commit(root, "2026-01-02T10:00:00", {"web/a.ts": "export const a = 2;\n"})
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    argv = ["collect", "--repo", str(root), "--data", str(tmp_path / "data"), "--until", "2026-01-02", "--github"]

    assert main(argv) == 0
    assert "::warning" not in capsys.readouterr().out
    assert not summary.exists()

    monkeypatch.setenv("TARE_NODE_MODULES", str(tmp_path / "empty"))  # no ESLint
    assert main([*argv, "--force"]) == 0
    assert capsys.readouterr().out.count("::warning") == 1  # of two days
    assert "`eslint` | `web`" in summary.read_text(encoding="utf-8")
