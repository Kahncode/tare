"""
The module graph both language plugins record, in the same shape: the modules, the imports between them, the most
imported and most importing module, the strongly connected groups (cycles) and the cycle breakers.

A cycle breaker is an import whose removal, with the others, would leave the graph acyclic: grimp's
`nominate_cycle_breakers`, the set import-linter's `drawgraph --show-cycle-breakers` draws. Python's are nominated
between the children of a package (each child squashed with its descendants, as import-linter draws it), and each
breaker is one of the real imports between two children; TypeScript's between the project's files.

Both are taken twice: over every import, and over the runtime ones alone. A type-only import (`if TYPE_CHECKING:`,
`import type`) is not there when the program runs, so neither is a loop it closes.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, NamedTuple

import grimp

# The package grimp nominates the breakers of, when tare builds the graph itself (TypeScript's files)
ROOT = "root"


Import = tuple[str, str]  # the importer, the imported


class Loops(NamedTuple):
    """The cycle breakers of a graph and its cycles."""

    breakers: list[Import]
    cycles: list[list[str]]


def child_of(package: str, module: str) -> str:
    """The child of `package` holding `module` (the package itself for its `__init__`)."""
    if module == package:
        return package
    return f"{package}.{module[len(package) + 1 :].split('.', maxsplit=1)[0]}"


def nominate(modules: list[str], imports: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """The cycle breakers of a flat graph (no module holds another), as grimp nominates them."""
    names = {module: f"{ROOT}.m{index}" for index, module in enumerate(sorted(modules))}
    back = {name: module for module, name in names.items()}
    graph = grimp.ImportGraph()
    graph.add_module(ROOT)
    for name in names.values():
        graph.add_module(name)
    for importer, imported in imports:
        graph.add_import(importer=names[importer], imported=names[imported])
    return sorted((back[importer], back[imported]) for importer, imported in graph.nominate_cycle_breakers(ROOT))


def _finish_order(successors: dict[str, list[str]]) -> list[str]:
    """The nodes in the order a depth-first search finishes them (iterative, so deep graphs need no recursion)."""
    seen: set[str] = set()
    order: list[str] = []
    for start, following in successors.items():
        if start in seen:
            continue
        seen.add(start)
        work = [(start, iter(following))]
        while work:
            node, rest = work[-1]
            nxt = next((item for item in rest if item not in seen), None)
            if nxt is None:
                work.pop()
                order.append(node)
            else:
                seen.add(nxt)
                work.append((nxt, iter(successors[nxt])))
    return order


def cycles(edges: set[tuple[str, str]]) -> list[list[str]]:
    """
    The groups of nodes that all reach one another (strongly connected, more than one node), largest first:
    Kosaraju's two passes, the second over the reversed edges in reverse finishing order.
    """
    successors: dict[str, list[str]] = {}
    predecessors: dict[str, list[str]] = {}
    for importer, imported in sorted(edges):
        if importer != imported:
            successors.setdefault(importer, []).append(imported)
            successors.setdefault(imported, [])
            predecessors.setdefault(imported, []).append(importer)
    assigned: set[str] = set()
    found: list[list[str]] = []
    for start in reversed(_finish_order(successors)):
        if start in assigned:
            continue
        assigned.add(start)
        group, work = [], [start]
        while work:
            node = work.pop()
            group.append(node)
            for previous in predecessors.get(node, ()):
                if previous not in assigned:
                    assigned.add(previous)
                    work.append(previous)
        if len(group) > 1:
            found.append(sorted(group))
    return sorted(found, key=lambda group: (-len(group), group))


def _fan(counts: Counter[str]) -> dict[str, Any]:
    if not counts:
        return {"max": 0, "module": None}
    top = max(counts.values())
    return {"max": top, "module": min(module for module, count in counts.items() if count == top)}


def _adjacency(edges: list[Import]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for importer, imported in edges:
        found.setdefault(importer, []).append(imported)
    return found


def summarize(
    modules: list[str], imports: list[Import], runtime_imports: list[Import], loops: Loops, runtime_loops: Loops
) -> dict[str, Any]:
    """
    One graph as the snapshot holds it: its counts (modules, edges, the largest fan-in and fan-out of a module), the
    imports themselves (each importing module and the modules it imports), the breakers and the cycles; then the
    breakers and the cycles of the runtime imports alone, and the imports that are not among those.
    """
    edges = sorted({(importer, imported) for importer, imported in imports if importer != imported})
    runtime = set(runtime_imports)
    return {
        "modules": len(modules),
        "edges": len(edges),
        "fan_in": _fan(Counter(imported for _, imported in edges)),
        "fan_out": _fan(Counter(importer for importer, _ in edges)),
        "cycle_breakers": [list(pair) for pair in sorted(set(loops.breakers))],
        "cycles": loops.cycles,
        "imports": _adjacency(edges),
        "runtime_cycle_breakers": [list(pair) for pair in sorted(set(runtime_loops.breakers))],
        "runtime_cycles": runtime_loops.cycles,
        "type_only_imports": _adjacency([edge for edge in edges if edge not in runtime]),
    }
