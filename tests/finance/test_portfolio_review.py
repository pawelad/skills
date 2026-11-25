from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self

import pytest

if TYPE_CHECKING:
    from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "skills/finance/portfolio-review/scripts/portfolio_review.py"
FIXTURES = Path(__file__).parent / "fixtures/portfolio-review"
TOKEN = "example-token-0000"  # noqa: S105


def load_module() -> ModuleType:
    # `uv run` puts the script's folder on the path, for its `wealthfolio_mcp` import.
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("portfolio_review", SCRIPT)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["portfolio_review"] = module
    spec.loader.exec_module(module)
    return module


pr = load_module()


def fixture(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return data


def tool(name: str, *, read_only: bool | None = True) -> dict[str, Any]:
    annotations = {} if read_only is None else {"readOnlyHint": read_only}
    schema = {"type": "object", "properties": {"accountId": {"type": "string"}}}
    return {"name": name, "inputSchema": schema, "annotations": annotations}


READ_TOOLS = [tool("get_cash_balances"), tool("get_holdings")]
# Every number in the fixtures that is an amount or a share count.
PRIVATE = (
    "13.75", "41.5", "1200", "2661", "3660", "1140", "538", "7462", "8001",
    "2000", "3900", "1000", "661", "239", "140.47", "12.34", "2893", "974",
    "2173", "Example Broker", "Example Junior", "Example A Inc", "0000000000a0",
    TOKEN,
)  # fmt: skip


class FakeMcp:
    """Stands in for the Wealthfolio client, and records each tool call."""

    tools_list: list[dict[str, Any]] = READ_TOOLS
    calls: list[str]

    def __init__(self, url: str, token: str, client: str) -> None:
        assert token == TOKEN
        assert client == "portfolio-review-skill"
        self.url = url
        self.server = "wealthfolio 3.13.1"
        self.version = "3.13.1"
        FakeMcp.calls = []

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def tools(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self.tools_list)

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        FakeMcp.calls.append(name)
        assert arguments in ({}, {"viewMode": "table"})
        return fixture({"get_holdings": "holdings.json"}.get(name, "cash.json"))


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    command = json.dumps([sys.executable, "-c", f"print({TOKEN!r})"])
    path = tmp_path / "config.local.toml"
    path.write_text(
        '[portfolio_review]\nmcp_url = "https://wealthfolio.example.com/mcp"\n'
        f"token_command = {command}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("FINANCE_DIR", str(tmp_path))
    monkeypatch.setattr(pr, "Mcp", FakeMcp)
    monkeypatch.setattr(FakeMcp, "tools_list", READ_TOOLS)
    return path


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    code = pr.main(args)
    out, err = capsys.readouterr()
    return code, out + err


def test_view_shows_weights_gains_prices_and_currencies_by_weight() -> None:
    view = pr.build_view(fixture("holdings.json"), fixture("cash.json"))
    rows = [line.split() for line in view[3:6]]
    assert rows == [
        ["EXAMPLEB.DE", "XETR", "45.7%", "-6.1%", "88.20", "EUR"],
        ["EXAMPLEA", "XNAS", "33.3%", "+33.1%", "210.40", "USD"],
        ["EXAMPLEC.L", "XLON", "14.3%", "+14.0%", "0.8123", "GBP"],
    ]
    assert view[0] == "base currency: EUR"
    assert "cash: 6.7%" in view
    assert "portfolio gain: +8.1%" in view


def test_view_leaves_out_closed_positions() -> None:
    view = "\n".join(pr.build_view(fixture("holdings.json"), fixture("cash.json")))
    assert "EXAMPLED" not in view
    assert "holdings: 3" in view


@pytest.mark.usefixtures("config")
def test_view_prints_no_amount_share_count_name_or_token(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, out = run(capsys, "view")
    assert code == 0
    for private in PRIVATE:
        assert private not in out, private


@pytest.mark.usefixtures("config")
def test_view_refuses_a_token_that_reaches_a_write_tool_before_reading_holdings(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = [*READ_TOOLS, tool("commit_activity_import", read_only=False)]
    monkeypatch.setattr(FakeMcp, "tools_list", tools)
    code, out = run(capsys, "view")
    assert code == 1
    assert "reaches tools that write: commit_activity_import" in out
    assert FakeMcp.calls == []


def test_a_tool_without_a_read_only_hint_counts_as_one_that_writes() -> None:
    assert pr.write_tools([tool("get_holdings", read_only=None)]) == ["get_holdings"]


@pytest.mark.usefixtures("config")
def test_view_names_the_scope_of_a_tool_the_token_misses(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FakeMcp, "tools_list", [tool("get_holdings")])
    code, out = run(capsys, "view")
    assert code == 1
    assert "get_cash_balances (accounts:read)" in out


@pytest.mark.usefixtures("config")
def test_check_lists_each_tool_with_its_schema_and_whether_it_writes(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = [*READ_TOOLS, tool("commit_activity_import", read_only=False)]
    monkeypatch.setattr(FakeMcp, "tools_list", tools)
    code, out = run(capsys, "check")
    assert code == 1
    assert "  commit_activity_import: WRITES" in out
    assert "  get_holdings: read-only" in out
    assert '"accountId": {' in out
    assert TOKEN not in out


@pytest.mark.usefixtures("config")
def test_check_passes_a_read_only_token(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "check")
    assert code == 0
    assert "The token only reads" in out


def test_view_notes_missing_cash_and_unvalued_holdings_instead_of_guessing() -> None:
    holdings = fixture("holdings.json")
    holdings["holdings"][0]["marketValueBase"] = None
    cash = fixture("cash.json") | {"grandTotalBase": None}
    cash["accounts"][0]["status"] = "pending"
    view = pr.build_view(holdings, cash)
    assert "cash: ?" in view
    assert any(line.split()[:3] == ["EXAMPLEA", "XNAS", "?"] for line in view)
    notes = [line for line in view if line.startswith("note:")]
    assert len(notes) == 3


def test_view_notes_a_holdings_list_cut_at_wealthfolios_limit() -> None:
    holdings = fixture("holdings.json")
    holdings["holdings"] *= 25
    holdings |= {"truncated": True, "originalCount": 140}
    view = pr.build_view(holdings, fixture("cash.json"))
    assert any("only part of the holdings" in line for line in view)


def test_view_ignores_the_truncated_flag_that_cash_rows_alone_set() -> None:
    holdings = fixture("holdings.json") | {"truncated": True, "originalCount": 5}
    view = pr.build_view(holdings, fixture("cash.json"))
    assert not any("only part of the holdings" in line for line in view)


def test_view_reads_its_own_config_table(
    config: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config.write_text(
        '[wealthfolio]\nmcp_url = "https://wealthfolio.example.com/mcp"\n',
        encoding="utf-8",
    )
    code, out = run(capsys, "view")
    assert code == 1
    assert "needs [portfolio_review] mcp_url" in out
