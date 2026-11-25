#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# ///
"""Print a redacted view of the Wealthfolio holdings, for a review against a plan.

`view` prints per holding its ticker, listing, weight, gain, price and quote currency,
and for the portfolio its cash share and gain. `check` lists the tools the token
reaches, with their input schemas. Neither prints an amount, a share count, the total
value, an account name or number, or the token. The script has no write path, and it
refuses a token that reaches a tool that writes.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from wealthfolio_mcp import (
    TESTED_VERSION,
    Mcp,
    McpError,
    load_wealthfolio,
    read_token,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

DATA_DIR_ENV = "FINANCE_DIR"
CONFIG_NAME = "config.local.toml"
# Its own table: this skill needs a read-only token, not the import skills' token.
CONFIG_TABLE = "portfolio_review"
# The name Wealthfolio logs for this client.
CLIENT = "portfolio-review-skill"
# Each tool the view calls, and the token scope that reaches it.
TOOL_SCOPES = {
    "get_holdings": "holdings:read",
    "get_cash_balances": "accounts:read",
}
# `get_holdings` returns at most this many holdings.
MAX_HOLDINGS = 100


class ReviewError(Exception):
    """The view cannot be built: config or data directory."""


@dataclass(frozen=True)
class Line:
    """One holding as the view shows it. Weight and gain are percentages."""

    symbol: str
    listing: str
    weight: float | None
    gain: float | None
    price: float | None
    currency: str


def number(value: object) -> float | None:
    """Return a JSON number as a float, or None when it is missing or not a number."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def percent(value: float | None, *, sign: bool = False) -> str:
    """Format a percentage with one decimal, or `?` when it is unknown."""
    if value is None:
        return "?"
    return f"{value:+.1f}%" if sign else f"{value:.1f}%"


def price_text(value: float | None) -> str:
    """Format a unit price: two decimals, four below 1."""
    if value is None:
        return "?"
    return f"{value:.4f}" if abs(value) < 1 else f"{value:.2f}"


def write_tools(tools: list[dict[str, Any]]) -> list[str]:
    """Return the tools that can write: those that Wealthfolio does not mark read-only.

    A tool without the hint counts as one that writes.
    """
    return sorted(
        str(tool.get("name", "?"))
        for tool in tools
        if (tool.get("annotations") or {}).get("readOnlyHint") is not True
    )


def require_read_only(tools: list[dict[str, Any]]) -> None:
    """Fail when the token reaches a tool that writes, or misses one the view needs."""
    writes = write_tools(tools)
    if writes:
        raise McpError(
            f"The token reaches tools that write: {', '.join(writes)}. Create a token"
            " with only holdings:read and accounts:read."
        )
    names = {tool.get("name") for tool in tools}
    missing = [f"{n} ({s})" for n, s in TOOL_SCOPES.items() if n not in names]
    if missing:
        raise McpError(
            f"The token cannot use {', '.join(missing)}. Add the scope in Wealthfolio."
        )


def build_view(holdings: dict[str, Any], cash: dict[str, Any]) -> list[str]:
    """Return the view's lines from `get_holdings` and `get_cash_balances` output."""
    notes = []
    listed = holdings.get("holdings", [])
    # Wealthfolio also sets `truncated` when it only dropped its cash rows.
    if holdings.get("truncated") and len(listed) >= MAX_HOLDINGS:
        notes.append(
            "Wealthfolio returned only part of the holdings: weights miss the rest."
        )
    # A closed position stays in the list with no shares.
    open_holdings = [
        h for h in listed if isinstance(h, dict) and number(h.get("quantity"))
    ]
    values = [number(h.get("marketValueBase")) for h in open_holdings]
    unvalued = sum(value is None for value in values)
    if unvalued:
        notes.append(
            f"holdings with no value in the base currency: {unvalued}."
            " Weights leave them out."
        )
    cash_value = number(cash.get("grandTotalBase"))
    if cash_value is None:
        notes.append("Wealthfolio has no cash total: weights leave out cash.")
    if any(
        isinstance(a, dict) and a.get("status") != "ready"
        for a in cash.get("accounts", [])
    ):
        notes.append("The cash of some accounts is not ready: cash may be off.")
    # Gross exposure, as Wealthfolio weighs holdings, plus cash.
    total = sum(abs(v) for v in values if v is not None) + (cash_value or 0.0)
    lines = [
        Line(
            symbol=str(h.get("symbol") or "?"),
            listing=str(h.get("exchangeMic") or "?"),
            weight=None if value is None or not total else 100 * value / total,
            gain=None if (g := number(h.get("unrealizedGainPct"))) is None else 100 * g,
            price=number(h.get("price")),
            currency=str(h.get("localCurrency") or "?"),
        )
        for h, value in zip(open_holdings, values, strict=True)
    ]
    lines.sort(key=lambda line: (-(line.weight or 0.0), line.symbol))
    gains = [
        (gain, basis)
        for h in open_holdings
        if (gain := number(h.get("unrealizedGainBase"))) is not None
        and (basis := number(h.get("costBasisBase")))
    ]
    basis_total = sum(abs(basis) for _, basis in gains)
    portfolio_gain = (
        100 * sum(gain for gain, _ in gains) / basis_total if basis_total else None
    )
    if len(gains) < len(open_holdings):
        notes.append("The portfolio gain leaves out holdings with no cost basis.")
    report = [
        f"base currency: {holdings.get('currency') or cash.get('baseCurrency') or '?'}",
        f"holdings: {len(lines)}",
        (
            f"  {'ticker':<12} {'listing':<8} {'weight':>7} {'gain':>8}"
            f" {'price':>12}  currency"
        ),
    ]
    report.extend(
        f"  {line.symbol:<12} {line.listing:<8} {percent(line.weight):>7}"
        f" {percent(line.gain, sign=True):>8} {price_text(line.price):>12}"
        f"  {line.currency}"
        for line in lines
    )
    cash_share = None if cash_value is None or not total else 100 * cash_value / total
    report.append(f"cash: {percent(cash_share)}")
    report.append(f"portfolio gain: {percent(portfolio_gain, sign=True)}")
    report.extend(f"note: {note}" for note in notes)
    return report


def data_dir() -> Path:
    """Return the data directory: the variable, else a working dir with a config."""
    value = os.environ.get(DATA_DIR_ENV)
    if value:
        return Path(value).expanduser()
    if (Path.cwd() / CONFIG_NAME).is_file():
        return Path.cwd()
    raise ReviewError(
        f"Set {DATA_DIR_ENV} to the private data directory, or run from it."
    )


def connect(args: argparse.Namespace, report: list[str]) -> Mcp:
    """Read the config and the token, and return an unopened MCP client."""
    path = args.config or data_dir() / CONFIG_NAME
    if not path.is_file():
        raise ReviewError(f"No config at {path}. Copy config.example.toml there.")
    config = tomllib.loads(path.read_text(encoding="utf-8"))
    wealthfolio = load_wealthfolio(config, path, CONFIG_TABLE)
    if wealthfolio.url.startswith("http://"):
        report.append("mcp_url uses http: the token travels unencrypted.")
    return Mcp(wealthfolio.url, read_token(wealthfolio.token_command), CLIENT)


def run_check(args: argparse.Namespace, report: list[str]) -> None:
    """Run `check`: list the tools the token reaches, then test that it only reads."""
    with connect(args, report) as mcp:
        report.append(f"server: {mcp.server}")
        if mcp.version != TESTED_VERSION:
            report.append(
                f"This skill was built against Wealthfolio {TESTED_VERSION}. Its tools"
                " may have changed: compare the schemas below with the skill's."
            )
        tools = sorted(mcp.tools(), key=lambda tool: str(tool.get("name", "")))
        writes = set(write_tools(tools))
        report.append("tools the token reaches:")
        for tool in tools:
            name = str(tool.get("name", "?"))
            report.append(f"  {name}: {'WRITES' if name in writes else 'read-only'}")
            schema = json.dumps(tool.get("inputSchema", {}), indent=2, sort_keys=True)
            report.extend(f"    {line}" for line in schema.splitlines())
        require_read_only(tools)
    report.append("The token only reads, and reaches every tool the view needs.")


def run_view(args: argparse.Namespace, report: list[str]) -> None:
    """Run `view`: print the redacted view of the holdings."""
    with connect(args, report) as mcp:
        require_read_only(mcp.tools())
        holdings = mcp.call("get_holdings", {"viewMode": "table"})
        cash = mcp.call("get_cash_balances", {})
    report.extend(build_view(holdings, cash))


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line and run a command."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    commands = parser.add_subparsers(dest="command", required=True)
    view = commands.add_parser("view", help="print the redacted view of the holdings")
    check = commands.add_parser("check", help="list the tools the token reaches")
    for command in (view, check):
        command.add_argument(
            "--config", type=Path, help=f"default: ${DATA_DIR_ENV}/{CONFIG_NAME}"
        )
    args = parser.parse_args(argv)
    report: list[str] = []
    try:
        if args.command == "check":
            run_check(args, report)
        else:
            run_view(args, report)
    except (ReviewError, McpError, OSError, tomllib.TOMLDecodeError) as error:
        if report:
            print("\n".join(report))
        print(f"error: {error}", file=sys.stderr)
        return 1
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
