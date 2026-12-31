"""
Build the static dashboard: the page's files beside `data.json`, the series of every stored day and the module graphs
of the last one. `publish` puts it in a folder of a larger site: the caller's own static files around it, or at least a
root page leading to it.

The output depends only on the data folder and the title (no build time, keys and days in order), so building again
from the same data writes the same site, byte for byte.
"""

from __future__ import annotations

import json
import shutil
from html import escape
from importlib import resources
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from tare import store
from tare.site.series import graphs, point

STATIC = ("index.html", "style.css", "charts.js", "graph.js", "app.js")
REDIRECT = """<!doctype html>
<meta charset="utf-8" />
<meta http-equiv="refresh" content="0; url={url}" />
<title>{title}</title>
<a href="{url}">{title}</a>
"""


class SiteError(Exception):
    """The folders asked for cannot make a site."""


def records(data: Path) -> list[dict]:
    """Every stored day's record, oldest first."""
    return [record for day in store.days(data) if (record := store.read(data, day)) is not None]


def build(data: Path, out: Path, title: str) -> Path:
    """Write the site into `out` (created when missing); the files it writes are replaced, nothing else is touched."""
    out.mkdir(parents=True, exist_ok=True)
    static = resources.files("tare.site") / "static"
    for name in STATIC:
        text = (static / name).read_text(encoding="utf-8")
        if name == "index.html":
            text = text.replace("{{title}}", escape(title))
        (out / name).write_text(text, encoding="utf-8", newline="\n")
    stored = records(data)
    # every day's counts, but only the last day's module graphs: they are what the page draws
    payload = {
        "title": title,
        "days": [point(record) for record in stored],
        "graphs": graphs(stored[-1]) if stored else [],
    }
    (out / "data.json").write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return out


def publish(data: Path, out: Path, title: str, *, path: str = "", site: Path | None = None) -> Path:
    """
    Write a site into `out`: the files of `site` at its root, and the dashboard in its folder `path` (the root when
    empty). Where the dashboard is in a folder and nothing else gives a root `index.html`, one redirects to it. Return
    the dashboard's folder.
    """
    folder = PurePosixPath(path)
    if folder.is_absolute() or ".." in folder.parts:
        msg = f"{path} is not a folder inside the site"
        raise SiteError(msg)
    if site is not None:
        if not site.is_dir():
            msg = f"{site} is not a folder"
            raise SiteError(msg)
        if out.resolve().is_relative_to(site.resolve()):
            msg = f"the site's folder {out} is inside {site}, which would be copied into itself"
            raise SiteError(msg)
        shutil.copytree(site, out, dirs_exist_ok=True)
    dashboard = build(data, out / folder, title)
    index = out / "index.html"
    if not index.exists():
        redirect = REDIRECT.format(url=f"{quote(folder.as_posix())}/", title=escape(title))
        index.write_text(redirect, encoding="utf-8", newline="\n")
    return dashboard
