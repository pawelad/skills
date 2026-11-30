#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# ///
"""Fail when `mise.toml` lacks a tool, or has one too old, for the shared hk steps.

A template update can add a tool or raise its minimum in `.config/mise/required-tools`
(`hk>=2.11.1`), but it cannot change the project-owned `mise.toml`.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from pathlib import Path

REQUIRED = Path(".config/mise/required-tools")
CONFIG = Path("mise.toml")


# `node@lts` adds the tool from a channel. A scoped npm name keeps its own `@`.
# `[bin=x,python=3.14]` holds mise tool options, which `mise use` writes inline.
LINE = re.compile(
    r"(?P<name>.+?)(?:\[(?P<options>[^\]]+)\])?"
    r"(?:@(?P<channel>[a-z]+))?(?:>=(?P<minimum>.+))?"
)
PYTHON = re.compile(r"(?:^|,)python=(?P<python>[0-9.]+)(?:,|$)")


def _requirements(
    required: str,
) -> list[tuple[str, str | None, str | None, str | None]]:
    """Return the name, minimum, channel and mise options for each requirement."""
    found = []
    for raw in required.splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and (match := LINE.fullmatch(line)):
            found.append(
                (match["name"], match["minimum"], match["channel"], match["options"])
            )
    return found


def _python(options: str | None) -> str | None:
    """Return the private Python that the options select, if any."""
    match = PYTHON.search(options or "")
    return match["python"] if match else None


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version)[:3])


def _configured_version(spec: object) -> str | None:
    """Return the version of a tool entry, or None for a list or an alias."""
    value = spec.get("version") if isinstance(spec, dict) else spec
    return value if isinstance(value, str) and re.match(r"v?\d", value) else None


def missing(required: str, config: str) -> list[str]:
    """Return the tools in the `required` list that the `config` TOML lacks."""
    tools = tomllib.loads(config).get("tools", {})
    return [name for name, _, _, _ in _requirements(required) if name not in tools]


def unpinned(config: str, required: str = "") -> list[str]:
    """Return seeded requests, preserving inline options through mise's own writer."""
    minimums = {name: minimum for name, minimum, _, _ in _requirements(required)}
    found: list[str] = []
    for name, spec in tomllib.loads(config).get("tools", {}).items():
        specs = spec if isinstance(spec, list) else [spec]
        versions = [
            item.get("version") if isinstance(item, dict) else item for item in specs
        ]
        if any(version in ("latest", "lts") for version in versions):
            minimum = minimums.get(name)
            suffix = f">={minimum}" if minimum else ""
            found.extend(
                f"{name}@{version}{suffix if version in ('latest', 'lts') else ''}"
                for version in versions
            )
    return found


def outdated(required: str, config: str) -> list[tuple[str, str, str]]:
    """Return (name, minimum, configured) for each tool below its minimum version."""
    tools = tomllib.loads(config).get("tools", {})
    found = []
    for name, minimum, _, _ in _requirements(required):
        configured = _configured_version(tools.get(name))
        if minimum and configured and _numbers(configured) < _numbers(minimum):
            found.append((name, minimum, configured))
    return found


def channels(required: str, config: str) -> list[tuple[str, str, str]]:
    """Return (name, channel, configured) for each pinned tool that tracks a channel."""
    tools = tomllib.loads(config).get("tools", {})
    found = []
    for name, _, channel, _ in _requirements(required):
        configured = _configured_version(tools.get(name))
        if channel and configured:
            found.append((name, channel, configured))
    return found


def missing_runtimes(required: str, config: str) -> list[tuple[str, str, str]]:
    """Return fixes for private runtimes, preserving every configured tool version."""
    tools = tomllib.loads(config).get("tools", {})
    found = []
    for name, _, _, options in _requirements(required):
        runtime = _python(options)
        if not runtime or name not in tools:
            continue
        specs = tools[name] if isinstance(tools[name], list) else [tools[name]]
        if all(
            isinstance(spec, dict) and spec.get("python") == runtime for spec in specs
        ):
            continue
        for spec in specs:
            version = spec.get("version") if isinstance(spec, dict) else spec
            if isinstance(version, str):
                found.append((name, runtime, version))
    return found


# A tool that imports another tool's package installs its own copy. Its `with` pins that
# copy to the other tool's version, so lint checks against the core that deploys use.
# mise cannot point a `with` entry at another tool's version, so setup copies it.
SHARED = {"pypi:ansible-lint": ("ansible-core", "pypi:ansible-core")}


def shared_pins(config: str) -> list[tuple[str, str, list[str]]]:
    """Return (tool, wanted `with` entry, stale entries) for each drifted shared pin."""
    tools = tomllib.loads(config).get("tools", {})
    found = []
    for tool, (package, source) in SHARED.items():
        spec, version = tools.get(tool), _configured_version(tools.get(source))
        if not isinstance(spec, dict) or not version:
            continue
        wanted = f"{package}=={version}"
        entries = spec.get("with", [])
        if isinstance(entries, str):
            entries = [entry.strip() for entry in entries.split(",") if entry.strip()]
        stale = [
            entry
            for entry in entries
            if re.match(rf"{re.escape(package)}\b(?!-)", entry) and entry != wanted
        ]
        if stale or wanted not in entries:
            found.append((tool, wanted, stale))
    return found


def fix_shared_pins(config: str) -> None:
    """Rewrite each drifted shared pin with `mise config set`, keeping other entries."""
    tools = tomllib.loads(config).get("tools", {})
    drifted = shared_pins(config)
    for tool, wanted, stale in drifted:
        # `mise config set --append` edits only a list.
        if isinstance(tools[tool].get("with"), str):
            sys.exit(f"{CONFIG}: write the `with` of {tool} as a list, then rerun.")
        print(f"Pinning {wanted} in the `with` of {tool}")
        key = f'tools."{tool}".with'
        for entry in stale:
            _mise("config", "set", "--file", str(CONFIG), "--remove", key, entry)
        _mise("config", "set", "--file", str(CONFIG), "--append", key, wanted)
        # mise.lock records the option, and `mise install --locked` in CI checks it.
        _mise("install", tool)
    if drifted:
        # `mise config set` spaces an inline table in a way that dprint rejects.
        _mise("exec", "--", "dprint", "fmt", str(CONFIG))


def _mise(*args: str) -> None:
    subprocess.run(["mise", *args], check=True)  # noqa: S603, S607


def _request(
    name: str, version: str | None, options: str | None, minimum: str | None = None
) -> str:
    request = f"{name}[{options}]" if options else name
    request += f"@{version}" if version else ""
    return request + (f">={minimum}" if minimum else "")


def main(args: list[str]) -> int:
    """Print each tool that `mise.toml` lacks or has too old. `--names` prints fixes.

    `--channels` prints `name channel version` for each pinned channel tool.
    `--fix-shared-pins` rewrites each drifted shared pin through `mise config set`.

    A fix is a mise request, and a missing tool's minimum follows it as `>=version`.
    """
    required, config = REQUIRED.read_text(), CONFIG.read_text()
    if args == ["--unpinned"]:
        print("\n".join(unpinned(config, required)))
        return 0
    if args == ["--channels"]:
        print("\n".join(" ".join(tool) for tool in channels(required, config)))
        return 0
    if args == ["--fix-shared-pins"]:
        fix_shared_pins(config)
        return 0
    tools = missing(required, config)
    old = outdated(required, config)
    runtimes = missing_runtimes(required, config)
    shared = shared_pins(config)
    if args == ["--names"]:
        requirements = {
            name: (channel, options, minimum)
            for name, minimum, channel, options in _requirements(required)
        }
        # setup resolves an added tool to the latest release, raised to its minimum.
        added = [_request(tool, *requirements[tool]) for tool in tools]
        raised = [
            _request(name, minimum, requirements[name][1]) for name, minimum, _ in old
        ]
        changed = set(tools) | {name for name, _, _ in old}
        kept = [
            _request(name, version, requirements[name][1])
            for name, _, version in runtimes
            if name not in changed
        ]
        print("\n".join([*added, *raised, *kept]))
        return 0
    for tool in tools:
        print(f"{CONFIG}: {tool} is missing, and the shared steps need it.")
    for name, minimum, configured in old:
        print(f"{CONFIG}: {name} {configured} is below {minimum}, the minimum.")
    for name, runtime, _ in runtimes:
        print(
            f"{CONFIG}: {name} needs private Python {runtime} for its dependency graph."
        )
    for tool, wanted, _ in shared:
        print(f"{CONFIG}: {tool} needs {wanted} in its `with`, to match the project.")
    if tools or old or runtimes or shared:
        print("Fix: mise run setup")
    return int(bool(tools or old or runtimes or shared))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
