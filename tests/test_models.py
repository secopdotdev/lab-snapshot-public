"""Tests for lab_snapshot.models dataclasses."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

from lab_snapshot.models import (
    CreateAction,
    CreatePlan,
    PruneEntry,
    PrunePlan,
    SnapshotInfo,
)


def test_snapshot_info_roundtrip() -> None:
    """SnapshotInfo fields are stored and retrieved correctly."""
    now = datetime.now(UTC)
    snap_ref = MagicMock()
    info = SnapshotInfo(
        name="test-snap",
        create_time=now,
        state="poweredOn",
        snap_ref=snap_ref,
        children=[],
        depth=0,
    )
    assert info.name == "test-snap"
    assert info.create_time == now
    assert info.state == "poweredOn"
    assert info.snap_ref is snap_ref
    assert info.children == []
    assert info.depth == 0


def test_snapshot_info_with_children() -> None:
    """SnapshotInfo children list is stored correctly."""
    now = datetime.now(UTC)
    child = SnapshotInfo(
        name="child-snap",
        create_time=now,
        state="poweredOff",
        snap_ref=MagicMock(),
        children=[],
        depth=1,
    )
    parent = SnapshotInfo(
        name="parent-snap",
        create_time=now,
        state="poweredOn",
        snap_ref=MagicMock(),
        children=[child],
        depth=0,
    )
    assert len(parent.children) == 1
    assert parent.children[0].name == "child-snap"
    assert parent.children[0].depth == 1


def test_create_action_enum_values() -> None:
    """CreateAction has SKIP and CREATE variants."""
    assert CreateAction.SKIP != CreateAction.CREATE
    # Verify we can compare by identity
    assert CreateAction.SKIP is CreateAction.SKIP
    assert CreateAction.CREATE is CreateAction.CREATE


def test_create_plan_roundtrip() -> None:
    """CreatePlan stores action, name, and reason."""
    plan = CreatePlan(action=CreateAction.CREATE, name="pre-upgrade-20260610T120000Z", reason="new")
    assert plan.action is CreateAction.CREATE
    assert plan.name == "pre-upgrade-20260610T120000Z"
    assert plan.reason == "new"


def test_create_plan_skip() -> None:
    """CreatePlan with SKIP action is valid."""
    plan = CreatePlan(
        action=CreateAction.SKIP,
        name="pre-upgrade-20260610T120000Z",
        reason="snapshot with this name already exists",
    )
    assert plan.action is CreateAction.SKIP


def test_prune_entry_roundtrip() -> None:
    """PruneEntry stores snapshot reference and remove_children flag."""
    now = datetime.now(UTC)
    info = SnapshotInfo(
        name="old-snap",
        create_time=now,
        state="poweredOn",
        snap_ref=MagicMock(),
        children=[],
        depth=0,
    )
    entry = PruneEntry(snapshot=info, remove_children=True)
    assert entry.snapshot is info
    assert entry.remove_children is True


def test_prune_plan_roundtrip() -> None:
    """PrunePlan stores to_remove list, rationale, and vm_name."""
    now = datetime.now(UTC)
    info = SnapshotInfo(
        name="old-snap",
        create_time=now,
        state="poweredOn",
        snap_ref=MagicMock(),
        children=[],
        depth=0,
    )
    entry = PruneEntry(snapshot=info, remove_children=False)
    plan = PrunePlan(to_remove=[entry], rationale="age > 7 days", vm_name="myvm")
    assert len(plan.to_remove) == 1
    assert plan.to_remove[0] is entry
    assert plan.rationale == "age > 7 days"
    assert plan.vm_name == "myvm"


def test_prune_plan_empty() -> None:
    """PrunePlan with empty to_remove is valid."""
    plan = PrunePlan(to_remove=[], rationale="keep-N: nothing to prune", vm_name="myvm")
    assert plan.to_remove == []
