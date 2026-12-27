"""action/package-manager.sh: the version of pnpm and yarn the action runs in a project."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from repos import write

SCRIPT = Path(__file__).parents[1] / "action" / "package-manager.sh"


@pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("node") is None, reason="the action runs on Linux, with Node.js"
)
@pytest.mark.parametrize(
    ("name", "root", "lockfile", "expected"),
    [
        ("pnpm", '{"packageManager": "pnpm@9.1.0"}', "lockfileVersion: '6.0'\n", "pnpm"),  # Corepack reads the field
        ("pnpm", "{}", "lockfileVersion: 5.4\n", "pnpm@7"),
        ("pnpm", "{}", "lockfileVersion: '6.0'\n", "pnpm@8"),
        ("pnpm", "{}", "lockfileVersion: '9.0'\n", "pnpm@10"),
        ("pnpm", '{"packageManager": "npm@10.9.0"}', "lockfileVersion: '9.0'\n", "pnpm@10"),  # another's field
        ("yarn", "{}", "# yarn lockfile v1\n", "yarn@1"),
        ("yarn", "{}", "__metadata:\n  version: 6\n", "yarn@3"),
        ("yarn", "{}", "__metadata:\n  version: 8\n", "yarn@4"),
        ("yarn", "{}", "__metadata:\n  version: 10\n", "yarn@4"),
    ],
)
def test_the_version_is_the_fields_or_one_that_reads_the_lockfile(
    tmp_path: Path, name: str, root: str, lockfile: str, expected: str
) -> None:
    lock = {"pnpm": "pnpm-lock.yaml", "yarn": "yarn.lock"}[name]
    folder = tmp_path / "a project é"
    write(folder, {"package.json": root, "web/package.json": "{}", f"web/{lock}": lockfile})
    programs = tmp_path / "bin"
    write(programs, {"corepack": '#!/bin/sh\necho "$@" "$YARN_ENABLE_IMMUTABLE_INSTALLS"\n'})  # stands for the download
    shutil.copy(SCRIPT, programs / name)
    for program in programs.iterdir():
        program.chmod(0o755)

    done = subprocess.run(
        [programs / name, "install", "--flag"],
        cwd=folder / "web",
        env={
            **os.environ,
            "YARN_ENABLE_IMMUTABLE_INSTALLS": "true",
            "PATH": f"{programs}{os.pathsep}{os.environ['PATH']}",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )

    ran, *arguments = done.stdout.split()
    assert ran.partition(".")[0] == expected
    # The lockfile is frozen only for the version the project names
    assert arguments == ["install", "--flag", "true" if ran == name else "false"]
