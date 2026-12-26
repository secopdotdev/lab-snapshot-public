"""Prune safety, end to end through the CLI on a fake vCenter."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from lab_snapshot.cli import app
from lab_snapshot.session import SessionRole
from tests.fakes import ENV, FakeVCenter, Spec

runner = CliRunner()

CHAIN: list[Spec] = [("A", 30, [("B", 20, [("C", 10, [])])])]


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("LABSNAP_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.chdir(tmp_path)


@pytest.fixture()
def vc() -> Generator[FakeVCenter]:
    fake = FakeVCenter({"vm1": CHAIN})
    with (
        patch("lab_snapshot.cli.vcenter_session", fake.session),
        patch("lab_snapshot.executor.WaitForTask"),
    ):
        yield fake


def run(*args: str) -> tuple[int, str]:
    result = runner.invoke(app, list(args))
    return result.exit_code, result.output


@pytest.mark.parametrize(
    ("keep", "expected"), [("1", ["B", "A"]), ("2", ["A"]), ("0", ["C", "B", "A"])]
)
def test_keep_removes_only_the_oldest_once_each(
    vc: FakeVCenter, keep: str, expected: list[str]
) -> None:
    code, out = run("prune", "vm1", "--keep", keep, "--no-dry-run", "--yes")
    assert code == 0, out
    assert [name for _, _, name, _ in vc.removed] == expected


def test_newest_is_never_removed_with_its_parent(vc: FakeVCenter) -> None:
    run("prune", "vm1", "--keep", "1", "--no-dry-run", "--yes")
    assert not any(children for _, _, _, children in vc.removed)


def test_removal_uses_the_rw_session_objects(vc: FakeVCenter) -> None:
    run("prune", "vm1", "--days", "15", "--no-dry-run", "--yes")
    assert vc.removed and {role for role, _, _, _ in vc.removed} == {"rw"}


def test_list_prints_each_snapshot_once(vc: FakeVCenter) -> None:
    code, out = run("list", "vm1")
    assert code == 0, out
    assert [out.count(f"] {n}  (") for n in "ABC"] == [1, 1, 1]


CHANGED: list[list[Spec]] = [
    [("A", 30, [])],  # B vanished after the preview
    [("A", 30, [("B", 20, [("C", 10, []), ("NEW", 0, [])])])],  # would go with its parent
]


@pytest.mark.parametrize("tree", CHANGED)
def test_tree_changed_since_preview_removes_nothing(vc: FakeVCenter, tree: list[Spec]) -> None:
    def session(config: Any, role: SessionRole) -> Any:
        if role is SessionRole.RW:
            vc.vms["vm1"] = tree
        return vc.session(config, role)

    with patch("lab_snapshot.cli.vcenter_session", session):
        code, out = run("prune", "vm1", "--days", "5", "--no-dry-run", "--yes")
    assert code != 0, out
    assert vc.removed == []


@pytest.mark.parametrize("flag", ["--keep", "--days"])
def test_negative_criterion_refused_before_any_session(vc: FakeVCenter, flag: str) -> None:
    code, _ = run("prune", "vm1", flag, "-1", "--no-dry-run", "--yes")
    assert code != 0
    assert vc.opened == []
    assert vc.removed == []


@pytest.mark.parametrize("command", [("prune", "vm1", "--keep", "0"), ("create", "vm1", "x")])
def test_duplicate_vm_name_is_refused(vc: FakeVCenter, command: tuple[str, ...]) -> None:
    vc.duplicate_names = ["vm1"]
    code, out = run(*command, "--no-dry-run", "--yes")
    assert code != 0, out
    assert vc.removed == [] and vc.created == []


def test_snapshot_taken_during_a_prune_survives(vc: FakeVCenter) -> None:
    """removeChildren=True would delete a child created after the tree was read."""
    run("prune", "vm1", "--keep", "0", "--no-dry-run", "--yes")
    assert [children for _, _, _, children in vc.removed] == [False, False, False]
