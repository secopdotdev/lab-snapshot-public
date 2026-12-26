"""DFS snapshot tree walker.

``walk_snapshot_tree(vm)`` performs a depth-first traversal of
``vm.snapshot.rootSnapshotList``, converting each ``vim.vm.SnapshotTree``
node into a typed ``SnapshotInfo``.

pyVmomi returns tz-aware datetimes for ``createTime`` in normal operation;
however, if a naive datetime is received (edge case), it is coerced to UTC
with a warning rather than failing silently.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from lab_snapshot.models import SnapshotInfo

logger = logging.getLogger(__name__)


def _ensure_aware(dt: datetime, name: str) -> datetime:
    """Return a tz-aware UTC datetime; coerce naive datetimes with a warning."""
    if dt.tzinfo is None:
        logger.warning(
            "Snapshot '%s' has a naive createTime (%s); assuming UTC. "
            "This may indicate a pyVmomi version issue.",
            name,
            dt.isoformat(),
        )
        return dt.replace(tzinfo=UTC)
    return dt


def _walk(nodes: list[Any], depth: int) -> list[SnapshotInfo]:
    """Recursively walk SnapshotTree nodes in DFS pre-order.

    Args:
        nodes: ``vim.vm.SnapshotTree`` node list (``rootSnapshotList`` or
               ``childSnapshotList``).
        depth: Current depth (0 = root-level).

    Returns:
        Flat list of ``SnapshotInfo`` in DFS pre-order (parent before children).
    """
    result: list[SnapshotInfo] = []
    for node in nodes:
        descendants = _walk(node.childSnapshotList, depth + 1)
        info = SnapshotInfo(
            name=node.name,
            create_time=_ensure_aware(node.createTime, node.name),
            state=str(node.state),
            snap_ref=node.snapshot,
            children=[d for d in descendants if d.depth == depth + 1],
            depth=depth,
        )
        result.append(info)
        result.extend(descendants)
    return result


def walk_snapshot_tree(vm: Any) -> list[SnapshotInfo]:
    """Walk the snapshot tree of a VM and return a flat DFS-ordered list.

    Handles ``vm.snapshot is None`` (no snapshots) cleanly.

    Args:
        vm: A ``vim.VirtualMachine`` managed object (or compatible mock).

    Returns:
        Flat list of ``SnapshotInfo`` in DFS pre-order (parent before children).
        Empty list if the VM has no snapshots.
    """
    if vm.snapshot is None:
        return []
    return _walk(vm.snapshot.rootSnapshotList, depth=0)
