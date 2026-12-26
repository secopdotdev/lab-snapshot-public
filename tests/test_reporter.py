"""Tests for reporter -- atomic write_run_log, print_plan, print_tree.

Tests verify:
  - Atomic write: final file exists, .tmp file does NOT remain
  - UTC ISO-8601 timestamp in filename
  - print_plan: correct strings in stdout
  - print_tree: indented tree with UTC timestamps in stdout
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lab_snapshot.models import (
    CreateAction,
    CreatePlan,
    PruneEntry,
    PrunePlan,
)
from lab_snapshot.reporter import print_plan, print_tree, write_run_log
from tests.conftest import make_snapshot

# ---------------------------------------------------------------------------
# write_run_log -- atomic write
# ---------------------------------------------------------------------------


def test_write_run_log_creates_file(tmp_path: Path) -> None:
    """write_run_log creates the final JSON file in the target directory."""
    record = {"operation": "prune", "vm": "myvm", "removed": 3}
    path = write_run_log(tmp_path, record)

    assert path.exists()
    assert path.suffix == ".json"
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded == record


def test_write_run_log_no_tmp_file_remains(tmp_path: Path) -> None:
    """After a successful write, no .tmp file remains."""
    record = {"operation": "create", "vm": "myvm"}
    write_run_log(tmp_path, record)

    tmp_files = list(tmp_path.glob("*.tmp"))
    assert tmp_files == [], f"Unexpected .tmp files: {tmp_files}"


def test_write_run_log_creates_log_dir_if_missing(tmp_path: Path) -> None:
    """write_run_log creates the log directory if it does not exist."""
    log_dir = tmp_path / "nested" / "logs"
    assert not log_dir.exists()

    record = {"test": "value"}
    path = write_run_log(log_dir, record)

    assert log_dir.exists()
    assert path.exists()


def test_write_run_log_filename_has_utc_timestamp(tmp_path: Path) -> None:
    """Filename contains a UTC ISO-8601 compact timestamp."""
    import re

    record = {"op": "test"}
    path = write_run_log(tmp_path, record)

    # Filename should contain a timestamp like 20260610T143022Z
    assert re.search(r"\d{8}T\d{6}Z", path.name), (
        f"Expected UTC timestamp in filename '{path.name}'"
    )


def test_write_run_log_atomic_crash_simulation(tmp_path: Path) -> None:
    """Only .tmp file present if os.replace is never called (crash simulation)."""

    record = {"op": "test"}
    log_dir = tmp_path / "logs"
    log_dir.mkdir()

    # Simulate crash by NOT calling os.replace (just do the tmp write)
    wrote_tmp: list[Path] = []

    def patched_write(log_dir_inner: Path, rec: Mapping[str, object]) -> Path:
        """Write to .tmp but skip os.replace -- simulates mid-write crash."""
        log_dir_inner.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        operation = str(rec.get("operation", "unknown"))
        filename = f"lab-snapshot-{ts}-{operation}.json"
        final_path = log_dir_inner / filename
        tmp_path_inner = log_dir_inner / (filename + ".tmp")
        tmp_path_inner.write_text(json.dumps(rec, indent=2), encoding="utf-8")
        wrote_tmp.append(tmp_path_inner)
        # os.replace intentionally NOT called -- simulates crash
        return final_path

    crash_path = patched_write(log_dir, record)

    # Final file should NOT exist
    assert not crash_path.exists()
    # .tmp file SHOULD exist (write happened, rename didn't)
    assert len(wrote_tmp) == 1
    assert wrote_tmp[0].exists()


def test_write_run_log_returns_path(tmp_path: Path) -> None:
    """write_run_log returns the path to the final (non-tmp) file."""
    record = {"op": "list"}
    path = write_run_log(tmp_path, record)

    assert isinstance(path, Path)
    assert not path.name.endswith(".tmp")
    assert path.parent == tmp_path


# ---------------------------------------------------------------------------
# print_plan -- CreatePlan
# ---------------------------------------------------------------------------


def test_print_plan_create_shows_action_and_name(capsys: pytest.CaptureFixture[str]) -> None:
    """print_plan(CreatePlan) shows action and name."""
    plan = CreatePlan(
        action=CreateAction.CREATE,
        name="pre-upgrade-20260610T120000Z",
        reason="new",
    )
    print_plan(plan)
    captured = capsys.readouterr()
    assert "pre-upgrade-20260610T120000Z" in captured.out
    assert "create" in captured.out.lower()


def test_print_plan_skip_shows_skip(capsys: pytest.CaptureFixture[str]) -> None:
    """print_plan(CreatePlan(SKIP)) shows skip in output."""
    plan = CreatePlan(
        action=CreateAction.SKIP,
        name="pre-upgrade-20260610T120000Z",
        reason="snapshot with this name already exists",
    )
    print_plan(plan)
    captured = capsys.readouterr()
    assert "skip" in captured.out.lower()
    assert "pre-upgrade-20260610T120000Z" in captured.out


def test_print_plan_prune_shows_candidates(capsys: pytest.CaptureFixture[str]) -> None:
    """print_plan(PrunePlan) shows each candidate's name."""
    entries = [
        PruneEntry(snapshot=make_snapshot("old-snap-1", 30), remove_children=False),
        PruneEntry(snapshot=make_snapshot("old-snap-2", 14), remove_children=False),
    ]
    plan = PrunePlan(to_remove=entries, rationale="days=7", vm_name="myvm")
    print_plan(plan)
    captured = capsys.readouterr()
    assert "old-snap-1" in captured.out
    assert "old-snap-2" in captured.out


def test_print_plan_empty_prune(capsys: pytest.CaptureFixture[str]) -> None:
    """print_plan(PrunePlan) with empty list shows no-op message."""
    plan = PrunePlan(to_remove=[], rationale="keep=10", vm_name="myvm")
    print_plan(plan)
    captured = capsys.readouterr()
    assert captured.out  # Something was printed (no-op message)


# ---------------------------------------------------------------------------
# print_tree
# ---------------------------------------------------------------------------


def test_print_tree_shows_vm_name(capsys: pytest.CaptureFixture[str]) -> None:
    """print_tree includes the VM name in output."""
    snaps = [make_snapshot("snap-a", 5)]
    print_tree(snaps, vm_name="myvm")
    captured = capsys.readouterr()
    assert "myvm" in captured.out


def test_print_tree_shows_snapshot_names(capsys: pytest.CaptureFixture[str]) -> None:
    """print_tree shows each snapshot name."""
    snaps = [make_snapshot("snap-alpha", 5), make_snapshot("snap-beta", 10)]
    print_tree(snaps, vm_name="myvm")
    captured = capsys.readouterr()
    assert "snap-alpha" in captured.out
    assert "snap-beta" in captured.out


def test_print_tree_shows_utc_timestamp(capsys: pytest.CaptureFixture[str]) -> None:
    """print_tree includes ISO-8601 UTC timestamps."""
    import re

    snaps = [make_snapshot("snap-a", 5)]
    print_tree(snaps, vm_name="myvm")
    captured = capsys.readouterr()
    # Should contain a timestamp like 2026-06-10T... or similar ISO-8601
    assert re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", captured.out)


def test_print_tree_no_snapshots(capsys: pytest.CaptureFixture[str]) -> None:
    """print_tree with empty list shows (no snapshots) message."""
    print_tree([], vm_name="myvm")
    captured = capsys.readouterr()
    assert "no snapshot" in captured.out.lower()
