"""
The gaps of the days a run measured: the measures a tool that is missing or failed left empty, found in the records
and announced on a GitHub Actions run (`tare collect --github`) as warnings and in its summary.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ERROR_LENGTH = 300
# Keys whose value holds one entry per project or package, by its name
CONTAINERS = ("projects", "packages")
# Measures a failed tool leaves null, beside the one that holds its error: by that one's tool and name
ALSO_EMPTY = {
    ("eslint", "cognitive_complexity"): ("type_looseness.as_casts", "type_looseness.non_null_assertions"),
}


@dataclass
class Gap:
    tool: str
    project: str | None
    measures: list[str] = field(default_factory=list)
    error: str = ""

    @property
    def where(self) -> str:
        return "the root project" if self.project == "." else self.project or ""


def _errors(
    node: dict[str, Any], tool: str, project: str | None, path: tuple[str, ...]
) -> Iterator[tuple[str, str | None, str, str]]:
    """Each error at or under `node`: its tool (the nearest named at or above it), project, measure and text."""
    if isinstance(node.get("tool"), str):
        tool = node["tool"]
    if isinstance(node.get("error"), str):
        yield tool, project, ".".join(path), node["error"]
        return
    for key, value in node.items():
        if not isinstance(value, dict):
            continue
        # a TypeScript project's own `packages` is the state of its install, not a container
        if key in CONTAINERS and not isinstance(value.get("status"), str):
            for name, item in value.items():
                if isinstance(item, dict):
                    yield from _errors(item, tool, name, path)
        else:
            yield from _errors(value, tool, project, (*path, key))


def find(records: Iterable[dict[str, Any]]) -> list[Gap]:
    """The gaps of the records, oldest first: one per tool and project, with the last error it gave."""
    found: dict[tuple[str, str | None], Gap] = {}
    for record in records:
        for name, plugin in record.get("plugins", {}).items():
            for tool, project, measure, error in _errors(plugin, name, None, ()):
                gap = found.setdefault((tool, project), Gap(tool, project))
                gap.error = error
                for left in (measure, *ALSO_EMPTY.get((tool, measure), ())):
                    if left not in gap.measures:
                        gap.measures.append(left)
    return sorted(found.values(), key=lambda gap: (gap.project or "", gap.tool))


def _line(text: str) -> str:
    """The text on one line: a line break would end the workflow command or the table's row."""
    return " ".join(text.split())


def _shortened(error: str) -> str:
    line = _line(error)
    return line if len(line) <= ERROR_LENGTH else f"{line[: ERROR_LENGTH - 1]}…"


def _warning(gap: Gap) -> str:
    """The gap as a workflow command, `::warning title=<title>::<text>`, where `%` is an escape."""
    where = f" in {gap.where}" if gap.project else ""
    text = f"{gap.tool}{where} left {', '.join(gap.measures)} empty: {_shortened(gap.error)}"
    return f"::warning title=tare could not measure everything::{_line(text).replace('%', '%25')}"


def _code(text: str) -> str:
    """A code span in a table's cell: the text comes from the measured repository, and none of it is markup."""
    return f"`{_line(text).replace('`', "'").replace('|', '\\|')}`"


def _summary(gaps: list[Gap]) -> str:
    rows = [
        f"| {_code(gap.tool)} | {_code(gap.project) if gap.project else ''} "
        f"| {', '.join(_code(measure) for measure in gap.measures)} | {_code(_shortened(gap.error))} |"
        for gap in gaps
    ]
    header = [
        "## What tare could not measure",
        "",
        "| Tool | Project | Left empty | Error |",
        "| --- | --- | --- | --- |",
    ]
    return "\n".join([*header, *rows, ""])


def announce(gaps: list[Gap]) -> None:
    """Print a warning per gap, and list them in the run's summary (the file `GITHUB_STEP_SUMMARY` names)."""
    if not gaps:
        return
    for gap in gaps:
        print(_warning(gap))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8", newline="\n") as file:
            file.write(_summary(gaps))
