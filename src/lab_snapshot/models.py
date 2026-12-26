"""Data models for lab-snapshot.

All models are plain dataclasses to keep them free of pydantic/pyvmomi dependencies.
``snap_ref`` is typed as ``Any`` because it holds a pyVmomi MoRef opaque at this layer.
``create_time`` is always timezone-aware UTC -- never a naive datetime.
"""

# NOTE: No 'from __future__ import annotations' here -- it causes pyright strict-mode
# issues with self-referential dataclass fields and field(default_factory=list).

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


@dataclass
class SnapshotInfo:
    """Typed representation of a single vCenter snapshot node.

    Populated by ``tree_walker.walk_snapshot_tree``; consumed by the
    prune planner and executor. ``snap_ref`` holds the pyVmomi
    ``vim.vm.SnapshotTree.snapshot`` MoRef -- opaque at this layer, passed
    through to ``RemoveSnapshot_Task`` by the executor.
    """

    name: str
    create_time: datetime  # always tz-aware UTC
    state: str
    snap_ref: Any  # vim.vm.SnapshotTree.snapshot MoRef
    children: list["SnapshotInfo"] = field(  # pyright: ignore[reportUnknownVariableType]
        default_factory=list
    )
    depth: int = 0


class CreateAction(Enum):
    """Whether a create operation should proceed or be skipped (idempotent)."""

    SKIP = "skip"
    CREATE = "create"


@dataclass
class CreatePlan:
    """Output of ``build_create_plan`` -- the decision to create or skip.

    ``memory`` and ``quiesce`` are stored here so ``execute_create`` can pass
    them to ``CreateSnapshot_Task`` without re-reading config or re-validating.
    They are always False when action is SKIP (snapshot already exists).
    """

    action: CreateAction
    name: str
    reason: str
    memory: bool = False
    quiesce: bool = False


@dataclass
class PruneEntry:
    """A single snapshot scheduled for removal.

    ``remove_children`` is True only when ALL descendants of ``snapshot``
    are also in the prune set -- allowing a single ``RemoveSnapshot_Task``
    with ``removeChildren=True`` instead of individual per-leaf calls.
    """

    snapshot: SnapshotInfo
    remove_children: bool


@dataclass
class PrunePlan:
    """Output of ``build_prune_plan`` -- leaf-first ordered list of removals."""

    to_remove: list[PruneEntry]
    rationale: str
    vm_name: str
    kept: list[SnapshotInfo] = field(  # pyright: ignore[reportUnknownVariableType]
        default_factory=list
    )
