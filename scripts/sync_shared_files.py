#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# ///
"""Copy each shared module in `lib/` over its copies in the skills' `scripts/` folders.

An install copies only a skill's directory, so a skill cannot import from `lib/`. A
skill that needs a shared module carries a copy with the same name. To add one, copy
the module into the skill's `scripts/` once. This script keeps it in step after that,
and refuses to overwrite a copy edited by hand while its source was not.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def drifted(root: Path) -> list[tuple[Path, Path]]:
    """Return each (source, copy) pair whose copy differs from its source in `lib/`."""
    pairs = []
    for source in sorted((root / "lib").glob("*.py")):
        content = source.read_bytes()
        for copy in sorted((root / "skills").glob(f"*/*/scripts/{source.name}")):
            if copy.read_bytes() != content:
                pairs.append((source, copy))
    return pairs


def committed(root: Path, path: Path) -> bytes | None:
    """Return the file's content at HEAD, or None when HEAD does not hold it."""
    done = subprocess.run(  # noqa: S603
        ["git", "show", f"HEAD:{path.relative_to(root).as_posix()}"],  # noqa: S607
        cwd=root,
        capture_output=True,
        check=False,
    )
    return None if done.returncode else done.stdout


def main(argv: list[str] | None = None) -> int:
    """Copy the drifted files, or with `--check` list them and fail."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="only list drifted copies")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    failed = False
    for source, copy in drifted(args.root):
        where = copy.relative_to(args.root).as_posix()
        origin = source.relative_to(args.root).as_posix()
        if args.check:
            print(f"{where} differs from {origin}. Run `mise run format`.")
            failed = True
        # Only the copy changed since HEAD: copying would lose its hand edit.
        elif copy.read_bytes() != committed(args.root, copy) and (
            source.read_bytes() == committed(args.root, source)
        ):
            print(f"{where} was edited by hand. Move its edits to {origin}.")
            failed = True
        else:
            shutil.copyfile(source, copy)
            print(f"{where}: copied from {origin}.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
