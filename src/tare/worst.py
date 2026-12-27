"""The lists naming what is behind a total: its worst entries, each with its file and line, app and test code apart."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from tare.detect import APP, TEST, Layout

LIMIT = 20  # entries, for each category


def worst(
    layout: Layout,
    entries: Iterable[dict[str, Any]],
    by: tuple[str, ...] = (),
    categories: tuple[str, ...] = (APP, TEST),
) -> dict[str, list[dict[str, Any]]]:
    """
    Each category's first entries (`file`, `line`, `name` and what was measured): the largest of the `by` fields
    first, then by file, line, name and type, so tools that order theirs by chance give the same list. An entry whose
    file is in none of the categories (generated, excluded) is left out.
    """
    found: dict[str, list[dict[str, Any]]] = {category: [] for category in categories}
    for entry in entries:
        item = layout.files.get(entry["file"])
        if item is not None and item.category in found:
            found[item.category].append(entry)

    def order(entry: dict[str, Any]) -> tuple[Any, ...]:
        return (*(-entry[name] for name in by), entry["file"], entry["line"], entry["name"], entry.get("type", ""))

    return {category: sorted(listed, key=order)[:LIMIT] for category, listed in found.items()}


def most_complex(layout: Layout, functions: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """The functions of the highest cognitive complexity (`value`), those of 0 left out: sonarjs reports none of them."""
    return worst(layout, (function for function in functions if function["value"] > 0), by=("value",))
