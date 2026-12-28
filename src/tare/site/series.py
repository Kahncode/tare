"""
The page's data: each stored day reduced to the numbers its charts draw, so the page loads one small file.

A metric a day's record does not hold (an older schema, a language without the plugin that measures it) is None, and
the page leaves a gap rather than drawing a zero.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from tare.plugins.import_graph import child_of

if TYPE_CHECKING:
    from collections.abc import Iterable

SUMMARY = ("avg", "p95", "max")


def _ratio(part: float, whole: float, scale: float = 1, digits: int = 3) -> float | None:
    return round(scale * part / whole, digits) if whole else None


def _summary(found: dict[str, Any] | None) -> dict[str, Any] | None:
    if not found:
        return None
    return {name: found.get(name) for name in SUMMARY}


def _growth(lines: dict[str, Any]) -> dict[str, Any]:
    categories = lines.get("by_category", {})
    code = {name: categories.get(name, {}).get("code", 0) for name in ("app", "test", "docs", "generated")}
    return {
        **code,
        "test_ratio": _ratio(code["test"], code["app"]),
        "modules": {name: counts.get("code", 0) for name, counts in lines.get("by_module", {}).items()},
    }


def _python(record: dict[str, Any]) -> dict[str, Any]:
    return record.get("plugins", {}).get("python") or {}


def _typescript_projects(record: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Each TypeScript or JavaScript project's folder and metrics, in order."""
    return sorted(((record.get("plugins", {}).get("typescript") or {}).get("projects") or {}).items())


def _project_label(project: str) -> str:
    return f"{'root' if project == '.' else project} (TypeScript)"


def _suppressions(record: dict[str, Any]) -> dict[str, int] | None:
    """Each marker's count, the TypeScript ones summed over the projects; one a project lacks is left out, not summed."""
    found = {name: count for name, count in (_python(record).get("suppressions") or {}).items() if type(count) is int}
    projects = [measured.get("suppressions") or {} for _, measured in _typescript_projects(record)]
    for name in sorted({name for counts in projects for name in counts}):
        values = [counts.get(name) for counts in projects]
        if all(type(value) is int for value in values):
            found[name] = sum(values)
    return found or None


def _cognitive(record: dict[str, Any]) -> dict[str, dict[str, Any] | None]:
    """
    The cognitive complexity of Python (`python`) and of each TypeScript project (`typescript:<project>`), never
    combined: averages and p95 do not add up. None where the tool failed; one without a function is left out.
    """
    measured = [("python", "Python", _python(record).get("cognitive_complexity"))]
    for project, metrics in _typescript_projects(record):
        measured.append((f"typescript:{project}", _project_label(project), metrics.get("cognitive_complexity")))
    return {
        key: {"label": label, "functions": found.get("functions"), **_summary(found)} if "max" in found else None
        for key, label, found in measured
        if found and found.get("functions") != 0
    }


def _slop(record: dict[str, Any]) -> dict[str, Any]:
    categories = record.get("lines", {}).get("by_category", {})
    measured = [categories.get(name, {}) for name in ("app", "test")]
    comment = sum(counts.get("comment", 0) for counts in measured)
    code = sum(counts.get("code", 0) for counts in measured)
    markdown = record.get("markdown", {})
    git = record.get("git", {})
    return {
        "markdown_lines": markdown.get("lines"),
        "comment_share": _ratio(comment, comment + code, scale=100, digits=2),
        "agent_tokens": markdown.get("agent_instructions", {}).get("tokens"),
        "duplication": record.get("duplication", {}).get("percentage"),
        "duplicated_lines": record.get("duplication", {}).get("duplicated_lines"),
        "added": git.get("added"),
        "removed": git.get("removed"),
        "net": git.get("net"),
        "commits": git.get("commits"),
        "suppressions": _suppressions(record),
    }


def _structure(record: dict[str, Any]) -> dict[str, Any]:
    functions = record.get("functions", {})
    file_size = record.get("lines", {}).get("file_size")
    return {
        "functions": functions.get("functions"),
        "cyclomatic": _summary(functions.get("cyclomatic")),
        "cognitive": _cognitive(record),
        "length": _summary(functions.get("length")),
        "file_size": _summary(file_size),
        "length_distribution": functions.get("length", {}).get("distribution"),
        "cyclomatic_distribution": functions.get("cyclomatic", {}).get("distribution"),
        "file_size_distribution": file_size.get("distribution") if file_size else None,
    }


def _layout(layout: dict[str, Any]) -> dict[str, Any]:
    return {
        "languages": {name: found.get("files", 0) for name, found in layout.get("languages", {}).items()},
        "modules": {name: found.get("files", 0) for name, found in layout.get("modules", {}).items()},
        "tests": layout.get("tests", {}).get("files"),
        "generated": layout.get("generated", {}).get("files"),
        "docs": layout.get("docs", {}).get("files"),
        "excluded": layout.get("excluded", {}).get("files"),
        "config": layout.get("config"),
    }


REWORK_COUNTS = ("added", "survived", "moved", "reworked")


def _rework(record: dict[str, Any]) -> dict[str, Any]:
    """Each matured window: its line counts, per module, and the reworked lines of each file that has some."""
    found = {}
    for window, fate in sorted(record.get("rework", {}).items(), key=lambda pair: int(pair[0])):
        found[window] = {
            **{name: fate.get(name, 0) for name in REWORK_COUNTS},
            "modules": {
                name: {key: counts.get(key, 0) for key in ("added", "reworked")}
                for name, counts in fate.get("modules", {}).items()
            },
            "files": {path: counts.get("reworked", 0) for path, counts in fate.get("files", {}).items()},
        }
    return found


def _measured_graphs(record: dict[str, Any]) -> list[tuple[str, str, str, dict[str, Any]]]:
    """Each module graph a day measured: its key (`python:<package>`, `typescript:<project>`), label and language."""
    found = []
    for name, graph in sorted((_python(record).get("import_graph") or {}).get("packages", {}).items()):
        found.append((f"python:{name}", name, "python", graph))
    for project, measured in _typescript_projects(record):
        graph = measured.get("import_graph") or {}
        found.append((f"typescript:{project}", _project_label(project), "typescript", graph))
    return [entry for entry in found if isinstance(entry[3].get("edges"), int)]


def _node(graph: dict[str, Any], module: str) -> str:
    """The node a module is drawn in, where cycles are taken: a Python package's child, a TypeScript project's file."""
    package = graph.get("package")
    return child_of(package, module) if package else module


def _type_only_breakers(graph: dict[str, Any]) -> list[list[str]] | None:
    """
    The cycle breakers that break no runtime loop: the type-only imports among them, and those between two nodes no
    runtime cycle holds together (a runtime import may be the one nominated to break a loop a type import closes).
    None on a day without runtime figures.
    """
    if "runtime_cycle_breakers" not in graph:
        return None
    cycle_of = {name: index for index, group in enumerate(graph["runtime_cycles"]) for name in group}

    def type_only(importer: str, imported: str) -> bool:
        if imported in graph["type_only_imports"].get(importer, ()):
            return True
        cycle = cycle_of.get(_node(graph, importer))
        return cycle is None or cycle != cycle_of.get(_node(graph, imported))

    return [pair for pair in graph["cycle_breakers"] if type_only(*pair)]


def _count(found: list[Any] | None) -> int | None:
    return None if found is None else len(found)


def _dependencies(record: dict[str, Any]) -> dict[str, Any]:
    """Per package and project, the counts charted over time, and the module it lies in, whose colour it takes."""
    modules = record.get("lines", {}).get("by_module", {})
    return {
        key: {
            "label": label,
            "module": _module_of(key, graph, modules),
            "modules": graph.get("modules"),
            "edges": graph["edges"],
            "cycle_breakers": len(graph.get("cycle_breakers", ())),
            "runtime_cycle_breakers": _count(graph.get("runtime_cycle_breakers")),
            "type_only_cycle_breakers": _count(_type_only_breakers(graph)),
            "fan_in": (graph.get("fan_in") or {}).get("max"),
            "fan_out": (graph.get("fan_out") or {}).get("max"),
        }
        for key, label, _, graph in _measured_graphs(record)
    }


def _module_of(key: str, graph: dict[str, Any], modules: Iterable[str]) -> str | None:
    """The deepest module holding a package's folder or a project's; None when the day does not name its folder."""
    language, name = key.split(":", 1)
    folder = graph.get("path") if language == "python" else name
    if folder is None:
        return None
    holding = [module for module in modules if f"{folder}/".startswith(f"{module}/")]
    return max(holding, key=len, default=".")


def _drawn(language: str, graph: dict[str, Any]) -> dict[str, Any]:
    """
    The graph the page draws: a Python package's children (each squashed with its descendants, where grimp nominates
    the cycle breakers), a TypeScript project's files; each link with its number of imports and the cycle breaker
    among them: `runtime`, `type-only`, `unknown` on a day that does not tell them apart, or None.
    """
    links: dict[tuple[str, str], int] = {}
    members: dict[str, set[str]] = {}
    for importer, imported_modules in graph.get("imports", {}).items():
        source = _node(graph, importer)
        members.setdefault(source, set()).add(importer)
        for imported in imported_modules:
            target = _node(graph, imported)
            members.setdefault(target, set()).add(imported)
            if source != target:
                links[source, target] = links.get((source, target), 0) + 1
    type_only = _type_only_breakers(graph)
    if type_only is None:
        kinds = [("unknown", graph.get("cycle_breakers", []))]
    else:  # the runtime ones last: a link with both kinds is a runtime one
        kinds = [("type-only", type_only), ("runtime", graph["runtime_cycle_breakers"])]
    breakers = {
        (_node(graph, importer), _node(graph, imported)): kind for kind, pairs in kinds for importer, imported in pairs
    }
    return {
        "nodes": [
            {"id": name, "modules": len(modules), "label": _short(language, graph.get("package"), name)}
            for name, modules in sorted(members.items())
        ],
        "links": [
            {"source": source, "target": target, "imports": count, "breaker": breakers.get((source, target))}
            for (source, target), count in sorted(links.items())
        ],
    }


def _short(language: str, package: str | None, name: str) -> str:
    if language == "python":
        return "__init__" if name == package else name.rsplit(".", 1)[-1]
    return name.rsplit("/", 1)[-1]


def graphs(record: dict[str, Any]) -> list[dict[str, Any]]:
    """The module graphs of one day (the last stored), as the page draws them, with their cycle breakers."""
    return [
        {
            "key": key,
            "label": label,
            "language": language,
            "modules": graph.get("modules"),
            "edges": graph["edges"],
            "cycle_breakers": graph.get("cycle_breakers", []),
            "runtime_cycle_breakers": graph.get("runtime_cycle_breakers"),
            "type_only_cycle_breakers": _type_only_breakers(graph),
            "cycles": [len(group) for group in graph.get("cycles", [])],
            "runtime_cycles": [len(group) for group in graph["runtime_cycles"]] if "runtime_cycles" in graph else None,
            **_drawn(language, graph),
        }
        for key, label, language, graph in _measured_graphs(record)
    ]


def point(record: dict[str, Any]) -> dict[str, Any]:
    """One day of the series: its commit and versions, and the numbers of each section of the page."""
    return {
        "date": record["date"],
        "commit": record.get("commit", {}).get("sha"),
        "tare": record.get("tare"),
        "tools": record.get("tools", {}),
        "growth": _growth(record.get("lines", {})),
        "slop": _slop(record),
        "structure": _structure(record),
        "rework": _rework(record),
        "dependencies": _dependencies(record),
        "layout": _layout(record.get("layout", {})),
    }
