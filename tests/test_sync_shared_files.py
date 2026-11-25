from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/sync_shared_files.py"
COPY = "skills/example/one/scripts/shared.py"


def load_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sync_shared_files", SCRIPT)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sync = load_module()


def git(root: Path, *args: str) -> None:
    subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        cwd=root,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository whose committed skill copy matches lib/shared.py."""
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib/shared.py").write_text("v1\n")
    (tmp_path / COPY).parent.mkdir(parents=True)
    (tmp_path / COPY).write_text("v1\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(
        tmp_path,
        *("-c", "user.name=Example", "-c", "user.email=example@example.com"),
        *("commit", "-q", "-m", "init"),
    )
    return tmp_path


def run(repo: Path, *args: str) -> int:
    return int(sync.main([*args, "--root", str(repo)]))


def test_matching_copies_pass_the_check(repo: Path) -> None:
    assert run(repo, "--check") == 0


def test_check_fails_and_names_a_copy_behind_its_source(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "lib/shared.py").write_text("v2\n")
    assert run(repo, "--check") == 1
    assert COPY in capsys.readouterr().out
    assert (repo / COPY).read_text() == "v1\n"


def test_fix_copies_a_changed_source_over_an_unedited_copy(repo: Path) -> None:
    (repo / "lib/shared.py").write_text("v2\n")
    assert run(repo) == 0
    assert (repo / COPY).read_text() == "v2\n"


def test_fix_keeps_a_copy_edited_by_hand_and_fails(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / COPY).write_text("hand edit\n")
    assert run(repo) == 1
    assert (repo / COPY).read_text() == "hand edit\n"
    assert "edited by hand" in capsys.readouterr().out


def test_fix_copies_a_source_edited_again_after_an_earlier_fix(repo: Path) -> None:
    (repo / "lib/shared.py").write_text("v2\n")
    assert run(repo) == 0
    (repo / "lib/shared.py").write_text("v3\n")
    assert run(repo) == 0
    assert (repo / COPY).read_text() == "v3\n"
