"""Idempotent snapshot create planner.

``build_create_plan`` checks whether a snapshot with the computed name
already exists. If it does, it returns ``CreateAction.SKIP`` -- ensuring
that re-running the same ``lab-snapshot create`` command in the same second
is a no-op rather than creating a duplicate.

Name format: ``<label>-YYYYMMDDTHHMMSSz`` (UTC, Z-suffixed).
Because names include a UTC timestamp, re-runs on different seconds produce
different names and are correctly treated as new snapshots.
"""

from __future__ import annotations

from datetime import UTC, datetime

from lab_snapshot.models import CreateAction, CreatePlan, SnapshotInfo


def build_create_plan(
    snapshots: list[SnapshotInfo],
    label: str,
    *,
    memory: bool,
    quiesce: bool,
) -> CreatePlan:
    """Compute a create plan, checking for idempotent name collisions.

    Args:
        snapshots: Existing snapshots from ``walk_snapshot_tree``.
        label:     Human-readable prefix for the snapshot name.
        memory:    Include VM memory state in the snapshot.
        quiesce:   Quiesce guest filesystem before snapshotting.

    Returns:
        ``CreatePlan`` with ``action=CREATE`` (name is new) or
        ``action=SKIP`` (a snapshot with this name already exists).

    Raises:
        ValueError: If both ``memory`` and ``quiesce`` are True (VMware
                    does not support both simultaneously).
    """
    if memory and quiesce:
        raise ValueError(
            "--memory and --quiesce cannot both be set: "
            "VMware does not support memory snapshots with guest quiescing simultaneously."
        )

    name = f"{label}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"

    # Scan all existing snapshots for an exact name match
    for snap in snapshots:
        if snap.name == name:
            return CreatePlan(
                action=CreateAction.SKIP,
                name=name,
                reason=f"snapshot with this name already exists: {name}",
                memory=False,
                quiesce=False,
            )

    return CreatePlan(
        action=CreateAction.CREATE, name=name, reason="new", memory=memory, quiesce=quiesce
    )
