"""Shared test fixtures for lab-snapshot.

Provides fake SnapshotInfo tree builders and named fixtures for common
tree shapes used across prune_planner, tree_walker, and executor tests.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from lab_snapshot.models import SnapshotInfo


def make_snapshot(
    name: str,
    age_days: float,
    children: list[SnapshotInfo] | None = None,
    depth: int = 0,
) -> SnapshotInfo:
    """Build a SnapshotInfo with a tz-aware UTC create_time offset by age_days.

    ``snap_ref`` is a MagicMock, representing the opaque pyVmomi MoRef that
    would be passed to RemoveSnapshot_Task in real usage.
    """
    return SnapshotInfo(
        name=name,
        create_time=datetime.now(UTC) - timedelta(days=age_days),
        state="poweredOn",
        snap_ref=MagicMock(),
        children=children or [],
        depth=depth,
    )


# ---------------------------------------------------------------------------
# Named fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def flat_snapshots() -> list[SnapshotInfo]:
    """Five flat (no-children) snapshots at ages 1, 3, 7, 14, 30 days."""
    return [
        make_snapshot("snap-1d", 1),
        make_snapshot("snap-3d", 3),
        make_snapshot("snap-7d", 7),
        make_snapshot("snap-14d", 14),
        make_snapshot("snap-30d", 30),
    ]


@pytest.fixture()
def linear_chain() -> list[SnapshotInfo]:
    """Linear A(30d) -> B(20d) -> C(10d) chain; depths 0/1/2."""
    c = make_snapshot("C", 10, depth=2)
    b = make_snapshot("B", 20, children=[c], depth=1)
    a = make_snapshot("A", 30, children=[b], depth=0)
    return [a]


@pytest.fixture()
def branch_tree() -> list[SnapshotInfo]:
    """Branching tree: A(30d) -> [B(20d), C(15d)], B -> D(10d).

    Tree shape:
        A (depth 0, age 30d)
        ├── B (depth 1, age 20d)
        │   └── D (depth 2, age 10d)
        └── C (depth 1, age 15d)
    """
    d = make_snapshot("D", 10, depth=2)
    b = make_snapshot("B", 20, children=[d], depth=1)
    c = make_snapshot("C", 15, depth=1)
    a = make_snapshot("A", 30, children=[b, c], depth=0)
    return [a]


@pytest.fixture()
def empty_snapshots() -> list[SnapshotInfo]:
    """Empty snapshot list -- VM with no snapshots."""
    return []


@pytest.fixture()
def new_only() -> list[SnapshotInfo]:
    """Three snapshots, all less than 2 days old."""
    return [
        make_snapshot("new-1", 0.5),
        make_snapshot("new-2", 1.0),
        make_snapshot("new-3", 1.5),
    ]
