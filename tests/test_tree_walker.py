"""Tests for walk_snapshot_tree -- fake SnapshotTree MagicMock fixtures.

All tests use MagicMock objects shaped like vim.VirtualMachine and
vim.vm.SnapshotTree. No live vCenter is touched.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

from lab_snapshot.tree_walker import walk_snapshot_tree


def _make_tree_node(
    name: str,
    create_time: datetime,
    state: str = "poweredOn",
    children: list[MagicMock] | None = None,
) -> MagicMock:
    """Build a MagicMock that mimics vim.vm.SnapshotTree."""
    node = MagicMock()
    node.name = name
    node.createTime = create_time
    node.state = state
    node.snapshot = MagicMock()  # MoRef
    node.childSnapshotList = children or []
    return node


def _make_vm(root_snapshots: list[MagicMock] | None) -> MagicMock:
    """Build a MagicMock that mimics vim.VirtualMachine."""
    vm = MagicMock()
    if root_snapshots is None:
        vm.snapshot = None
    else:
        vm.snapshot = MagicMock()
        vm.snapshot.rootSnapshotList = root_snapshots
    return vm


# ---------------------------------------------------------------------------
# No-snapshot case
# ---------------------------------------------------------------------------


def test_no_snapshots_returns_empty() -> None:
    """vm.snapshot is None -> walk returns empty list."""
    vm = _make_vm(root_snapshots=None)
    result = walk_snapshot_tree(vm)
    assert result == []


# ---------------------------------------------------------------------------
# Flat tree (no children)
# ---------------------------------------------------------------------------


def test_flat_tree_returns_all_nodes() -> None:
    """Three root-level snapshots with no children -> flat list."""
    now = datetime.now(UTC)
    nodes = [
        _make_tree_node("snap-a", now),
        _make_tree_node("snap-b", now),
        _make_tree_node("snap-c", now),
    ]
    vm = _make_vm(root_snapshots=nodes)
    result = walk_snapshot_tree(vm)
    assert len(result) == 3
    names = [r.name for r in result]
    assert names == ["snap-a", "snap-b", "snap-c"]


def test_flat_tree_depth_is_zero() -> None:
    """Root-level snapshots have depth=0."""
    now = datetime.now(UTC)
    vm = _make_vm(root_snapshots=[_make_tree_node("snap-a", now)])
    result = walk_snapshot_tree(vm)
    assert result[0].depth == 0


# ---------------------------------------------------------------------------
# Linear chain (A -> B -> C)
# ---------------------------------------------------------------------------


def test_linear_chain_dfs_order() -> None:
    """Linear A -> B -> C: DFS order is A, B, C."""
    now = datetime.now(UTC)
    c = _make_tree_node("C", now)
    b = _make_tree_node("B", now, children=[c])
    a = _make_tree_node("A", now, children=[b])
    vm = _make_vm(root_snapshots=[a])

    result = walk_snapshot_tree(vm)
    assert len(result) == 3
    assert [r.name for r in result] == ["A", "B", "C"]


def test_linear_chain_depths() -> None:
    """Linear chain: A=0, B=1, C=2."""
    now = datetime.now(UTC)
    c = _make_tree_node("C", now)
    b = _make_tree_node("B", now, children=[c])
    a = _make_tree_node("A", now, children=[b])
    vm = _make_vm(root_snapshots=[a])

    result = walk_snapshot_tree(vm)
    depths = {r.name: r.depth for r in result}
    assert depths == {"A": 0, "B": 1, "C": 2}


# ---------------------------------------------------------------------------
# Branch tree
# ---------------------------------------------------------------------------


def test_branch_tree_dfs_order() -> None:
    """Branch tree A -> [B, C], B -> D: DFS order is A, B, D, C."""
    now = datetime.now(UTC)
    d = _make_tree_node("D", now)
    b = _make_tree_node("B", now, children=[d])
    c = _make_tree_node("C", now)
    a = _make_tree_node("A", now, children=[b, c])
    vm = _make_vm(root_snapshots=[a])

    result = walk_snapshot_tree(vm)
    assert len(result) == 4
    assert [r.name for r in result] == ["A", "B", "D", "C"]


def test_branch_tree_depths() -> None:
    """Branch tree: A=0, B=1, D=2, C=1."""
    now = datetime.now(UTC)
    d = _make_tree_node("D", now)
    b = _make_tree_node("B", now, children=[d])
    c = _make_tree_node("C", now)
    a = _make_tree_node("A", now, children=[b, c])
    vm = _make_vm(root_snapshots=[a])

    result = walk_snapshot_tree(vm)
    depths = {r.name: r.depth for r in result}
    assert depths == {"A": 0, "B": 1, "D": 2, "C": 1}


# ---------------------------------------------------------------------------
# snap_ref and create_time propagation
# ---------------------------------------------------------------------------


def test_snap_ref_propagated() -> None:
    """snap_ref (MoRef) from SnapshotTree.snapshot is propagated to SnapshotInfo."""
    now = datetime.now(UTC)
    node = _make_tree_node("snap-a", now)
    expected_ref = node.snapshot
    vm = _make_vm(root_snapshots=[node])

    result = walk_snapshot_tree(vm)
    assert result[0].snap_ref is expected_ref


def test_create_time_tz_aware() -> None:
    """create_time in SnapshotInfo is always tz-aware."""
    tz_aware = datetime.now(UTC)
    node = _make_tree_node("snap-a", tz_aware)
    vm = _make_vm(root_snapshots=[node])

    result = walk_snapshot_tree(vm)
    assert result[0].create_time.tzinfo is not None


def test_naive_datetime_gets_utc_attached() -> None:
    """Naive createTime is converted to tz-aware UTC."""
    naive_dt = datetime(2026, 1, 1, 12, 0, 0)  # no tzinfo
    node = _make_tree_node("snap-naive", naive_dt)
    vm = _make_vm(root_snapshots=[node])

    result = walk_snapshot_tree(vm)
    # Should have tzinfo after walker converts it
    assert result[0].create_time.tzinfo is not None
    assert result[0].create_time.tzinfo == UTC
