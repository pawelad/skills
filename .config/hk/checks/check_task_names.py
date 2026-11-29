#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# ///
"""Fail when mise skips a file task, or runs it with another, under its name."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# mise's default task directories, in the order mise picks a winner (mise 2026.11).
# It runs only the first file with an exact name, with no warning.
DIRS = ("mise/tasks", ".config/mise/tasks", ".mise/tasks", ".mise-tasks", "mise-tasks")


def task_name(relative: Path) -> str:
    """Return the task name that mise gives a file under a task directory."""
    parts = [*relative.parent.parts, relative.stem]
    if len(parts) > 1 and parts[-1] == "_default":
        parts.pop()
    return ":".join(parts)


def exact(relative: Path) -> bool:
    """Tell whether mise names the file without dropping an extension."""
    return not relative.suffix or relative.stem == "_default"


def tasks(directory: Path) -> list[Path]:
    """List the file tasks under a directory, relative to it, in mise's load order."""
    found = []
    # Shared task directories link into the template, so follow the links.
    for root, dirs, files in os.walk(directory, followlinks=True):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            path = Path(root, name)
            if not name.startswith(".") and os.access(path, os.X_OK):
                found.append(path.relative_to(directory))
    return found


def failures(root: Path) -> list[str]:
    """Return each file task that loses its name, or that shares it with another file.

    mise drops a file's extension only when no exact file has the name. Files that
    then share a name all run at once.
    """
    holders: dict[str, Path] = {}
    shared: dict[str, list[Path]] = {}
    found = []
    for directory in DIRS:
        for relative in tasks(root / directory):
            name, path = task_name(relative), Path(directory, relative)
            if not exact(relative):
                shared.setdefault(name, []).append(path)
            elif name in holders:
                found.append(
                    f"{path}: mise runs {holders[name]} for {name}, not this file"
                )
            else:
                holders[name] = path
    for name, paths in shared.items():
        if name in holders:
            found += [
                f"{p}: mise runs {holders[name]} for {name}, not this file"
                for p in paths
            ]
        elif len(paths) > 1:
            joined = ", ".join(str(p) for p in paths)
            found.append(f"{joined}: mise runs all of them at once for {name}")
    return found


def main() -> int:
    """Print each clash and how to override a shared task."""
    found = failures(Path())
    for failure in found:
        print(failure)
    if found:
        print(
            "Fix: rename or delete the file. To change a shared task, add"
            ' [tasks."<name>"] with its own run to mise.toml.'
        )
    return int(bool(found))


if __name__ == "__main__":
    sys.exit(main())
