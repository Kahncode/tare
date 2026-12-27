"""
Print one Python package's import graph as JSON: its modules, the imports between them and its cycle breakers, then the
imports and the cycle breakers without the imports under `if TYPE_CHECKING:`.

Run by the Python plugin as `python -I grimp_graph.py <package> <source root>`, in a process of its own: grimp finds
the package through the import system, so the source root goes on `sys.path` (before the installed packages, after the
standard library), which must not touch tare's own process. grimp reads the files and never imports them.
"""

import importlib.util
import json
import sys
from pathlib import Path

import grimp


def imports_of(graph: grimp.ImportGraph) -> list[tuple[str, str]]:
    return sorted(
        (module, imported) for module in graph.modules for imported in graph.find_modules_directly_imported_by(module)
    )


def main(package: str, root: str) -> None:
    folder = Path(root).resolve()
    site = next((index for index, entry in enumerate(sys.path) if "-packages" in entry), len(sys.path))
    sys.path.insert(site, str(folder))
    spec = importlib.util.find_spec(package)
    locations = list(spec.submodule_search_locations or ()) if spec else []
    if not any(Path(location).resolve().is_relative_to(folder) for location in locations):
        print(json.dumps({"error": f"{package} resolves outside {root}: an installed module of that name shadows it"}))
        return
    graph = grimp.build_graph(package, cache_dir=None)
    # grimp keeps an import made both under the guard and outside it
    runtime = grimp.build_graph(package, cache_dir=None, exclude_type_checking_imports=True)
    built = {
        "modules": sorted(graph.modules),
        "imports": imports_of(graph),
        "breakers": sorted(graph.nominate_cycle_breakers(package)),
        "runtime_imports": imports_of(runtime),
        "runtime_breakers": sorted(runtime.nominate_cycle_breakers(package)),
    }
    print(json.dumps(built))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
