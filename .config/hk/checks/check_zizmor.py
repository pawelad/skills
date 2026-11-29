#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# ///
"""Run zizmor offline, without the lines that a clean run always prints in a project.

Each project has `actions.lock`, so zizmor's lockfile notice says nothing new. A clean
run's "No findings" line is noise in CI logs. Findings and other warnings stay.
"""

from __future__ import annotations

import re
import subprocess
import sys

# zizmor colors its output when hk forces color, so a match ignores escape codes.
ANSI = re.compile(r"\x1b\[[0-9;]*m")

LOCKFILE_NOTICE = "uses a GitHub Actions workflow lockfile"
CLEAN_SUMMARY = "No findings to report."


def without(text: str, drop: str) -> str:
    """Return `text` without the lines that contain `drop`."""
    lines = text.splitlines(keepends=True)
    return "".join(line for line in lines if drop not in ANSI.sub("", line))


def main(argv: list[str]) -> int:
    """Run zizmor on `argv` and return its exit code."""
    # A CI token would turn on the online audits, which `audit:actions` owns. `-q` drops
    # the INFO lines: the version banner and one "completed" line per file.
    command = ["zizmor", "--no-progress", "--offline", "-q", *argv]
    try:
        # zizmor writes UTF-8, such as the arrows in its findings, whatever the locale.
        run = subprocess.run(  # noqa: S603
            command,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        print(
            "check_zizmor: zizmor is not installed. Fix: mise install", file=sys.stderr
        )
        return 1
    stdout = run.stdout
    if run.returncode == 0:
        stdout = without(stdout, CLEAN_SUMMARY)
    sys.stdout.write(stdout)
    sys.stderr.write(without(run.stderr, LOCKFILE_NOTICE))
    return run.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
