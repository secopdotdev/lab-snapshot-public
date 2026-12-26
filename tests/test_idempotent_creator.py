"""Tests for build_create_plan -- idempotent snapshot creator.

Tests verify:
  - Name absent -> CreateAction.CREATE with timestamp-suffix name
  - Name present (exact match) -> CreateAction.SKIP
  - Generated name format matches expected pattern
  - memory=True + quiesce=True -> ValueError raised before session
  - memory/quiesce combinations that ARE valid raise no error
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from lab_snapshot.idempotent_creator import build_create_plan
from lab_snapshot.models import CreateAction, SnapshotInfo
from tests.conftest import make_snapshot


def _make_snapshots_with_names(names: list[str]) -> list[SnapshotInfo]:
    """Build a flat snapshot list with given names."""
    return [make_snapshot(name, 1) for name in names]


# ---------------------------------------------------------------------------
# Name absent -> CREATE
# ---------------------------------------------------------------------------


def test_name_absent_returns_create() -> None:
    """When no existing snapshot matches the generated name, action=CREATE."""
    snapshots = _make_snapshots_with_names(["old-snap-1", "old-snap-2"])
    # Freeze time so the generated name is deterministic
    frozen = datetime(2026, 6, 10, 14, 30, 22, tzinfo=UTC)
    with patch("lab_snapshot.idempotent_creator.datetime") as mock_dt:
        mock_dt.now.return_value = frozen
        plan = build_create_plan(snapshots, label="pre-upgrade", memory=False, quiesce=False)

    assert plan.action is CreateAction.CREATE
    assert plan.name == "pre-upgrade-20260610T143022Z"
    assert plan.reason == "new"
    assert plan.memory is False
    assert plan.quiesce is False


# ---------------------------------------------------------------------------
# Name present -> SKIP
# ---------------------------------------------------------------------------


def test_name_present_returns_skip() -> None:
    """When an existing snapshot name matches exactly, action=SKIP."""
    frozen = datetime(2026, 6, 10, 14, 30, 22, tzinfo=UTC)
    existing_name = "pre-upgrade-20260610T143022Z"
    snapshots = _make_snapshots_with_names([existing_name, "some-other-snap"])

    with patch("lab_snapshot.idempotent_creator.datetime") as mock_dt:
        mock_dt.now.return_value = frozen
        plan = build_create_plan(snapshots, label="pre-upgrade", memory=False, quiesce=False)

    assert plan.action is CreateAction.SKIP
    assert plan.name == existing_name
    assert "already exists" in plan.reason


# ---------------------------------------------------------------------------
# Name format
# ---------------------------------------------------------------------------


def test_generated_name_format() -> None:
    """Generated name matches <label>-YYYYMMDDTHHMMSSz pattern."""
    plan = build_create_plan([], label="my-label", memory=False, quiesce=False)
    assert re.match(r"^[a-zA-Z0-9_-]+-\d{8}T\d{6}Z$", plan.name), (
        f"Name '{plan.name}' does not match expected pattern"
    )


# ---------------------------------------------------------------------------
# memory + quiesce validation
# ---------------------------------------------------------------------------


def test_memory_and_quiesce_both_true_raises() -> None:
    """memory=True + quiesce=True raises ValueError before any session."""
    with pytest.raises(ValueError, match="memory.*quiesce|quiesce.*memory|cannot both"):
        build_create_plan([], label="snap", memory=True, quiesce=True)


def test_memory_true_quiesce_false_valid() -> None:
    """memory=True, quiesce=False is a valid combination; plan stores the values."""
    plan = build_create_plan([], label="snap", memory=True, quiesce=False)
    assert plan.action is CreateAction.CREATE
    assert plan.memory is True
    assert plan.quiesce is False


def test_memory_false_quiesce_true_valid() -> None:
    """memory=False, quiesce=True is a valid combination; plan stores the values."""
    plan = build_create_plan([], label="snap", memory=False, quiesce=True)
    assert plan.action is CreateAction.CREATE
    assert plan.memory is False
    assert plan.quiesce is True


def test_memory_false_quiesce_false_valid() -> None:
    """memory=False, quiesce=False is the default valid combination."""
    plan = build_create_plan([], label="snap", memory=False, quiesce=False)
    assert plan.action is CreateAction.CREATE


# ---------------------------------------------------------------------------
# Empty snapshot list
# ---------------------------------------------------------------------------


def test_empty_snapshots_returns_create() -> None:
    """Empty snapshot list -> action=CREATE (nothing to collide with)."""
    plan = build_create_plan([], label="snap", memory=False, quiesce=False)
    assert plan.action is CreateAction.CREATE
