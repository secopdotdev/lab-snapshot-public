"""Pure prune planner for lab-snapshot.

``build_prune_plan`` is a side-effect-free function: given a list of
``SnapshotInfo`` nodes (from the tree walker) and a pruning criterion,
it returns a ``PrunePlan`` with leaf-first ordering and correct
``removeChildren`` flags. No I/O, no pyVmomi calls.

Pruning criteria (mutually exclusive):
  - ``days``:  remove snapshots older than N days
  - ``keep``:  keep the N newest; remove the rest

``removeChildren`` semantics per node C:
  True  -> ALL descendants of C are also in the prune set;
           a single RemoveSnapshot_Task(removeChildren=True) suffices.
  False -> at least one descendant is NOT in the prune set; vCenter must
           promote children when C is removed; caller passes
           removeChildren=False.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from lab_snapshot.models import PruneEntry, PrunePlan, SnapshotInfo


def _flatten(snapshots: list[SnapshotInfo]) -> list[SnapshotInfo]:
    """DFS-flatten a tree into a list (pre-order: parent before children)."""
    result: list[SnapshotInfo] = []
    stack = list(reversed(snapshots))  # process in original order
    while stack:
        node = stack.pop()
        result.append(node)
        stack.extend(reversed(node.children))
    return result


def _postorder(snapshots: list[SnapshotInfo]) -> list[SnapshotInfo]:
    """Post-order DFS traversal: children before parents (leaf-first).

    This ordering guarantees that when we issue RemoveSnapshot_Task calls,
    children are always removed before their parents -- preventing a race
    where a parent removal with removeChildren=True would delete children
    that were not in the prune set.
    """
    result: list[SnapshotInfo] = []

    def _visit(nodes: list[SnapshotInfo]) -> None:
        for node in nodes:
            _visit(node.children)  # type: ignore[arg-type]
            result.append(node)

    _visit(snapshots)
    return result


def _all_descendants_in_set(node: SnapshotInfo, prune_set: set[int]) -> bool:
    """Return True iff every descendant of node is in the prune set (by id)."""
    for child in node.children:  # type: ignore[union-attr]
        if id(child) not in prune_set:
            return False
        if not _all_descendants_in_set(child, prune_set):  # type: ignore[arg-type]
            return False
    return True


def build_prune_plan(
    snapshots: list[SnapshotInfo],
    *,
    days: int | None = None,
    keep: int | None = None,
    vm_name: str,
) -> PrunePlan:
    """Compute a leaf-first prune plan with removeChildren flags.

    Args:
        snapshots: Root-level snapshot list from ``walk_snapshot_tree``.
        days:      Remove snapshots older than this many days. Mutually
                   exclusive with ``keep``.
        keep:      Keep the N newest snapshots; remove the rest. Mutually
                   exclusive with ``days``.
        vm_name:   VM display name stored in the plan for reporting.

    Returns:
        ``PrunePlan`` with ``to_remove`` in leaf-first order.

    Raises:
        ValueError: If both ``days`` and ``keep`` are provided.
    """
    if days is not None and keep is not None:
        raise ValueError(
            "--days and --keep are mutually exclusive: provide exactly one. "
            "Both days and keep cannot be set simultaneously."
        )

    # The walker returns every node in one list; traverse from the roots only, so
    # that no snapshot is queued twice.
    child_ids = {id(c) for n in _flatten(snapshots) for c in n.children}
    snapshots = [n for n in snapshots if id(n) not in child_ids]
    all_nodes = _flatten(snapshots)

    # --- Candidate selection ---
    if days is not None:
        cutoff = datetime.now(UTC) - timedelta(days=days)
        candidates = [n for n in all_nodes if n.create_time < cutoff]
    elif keep is not None:
        # Sort by create_time descending (newest first), keep the top N
        sorted_nodes = sorted(all_nodes, key=lambda n: (n.create_time, n.depth), reverse=True)
        candidates = sorted_nodes[keep:]  # oldest (beyond keep limit)
    else:
        # Neither set -- return empty plan (both None means no-op)
        return PrunePlan(to_remove=[], rationale="no criterion specified", vm_name=vm_name)

    if not candidates:
        rationale = f"days={days}" if days is not None else f"keep={keep}"
        return PrunePlan(to_remove=[], rationale=rationale, vm_name=vm_name)

    # --- Leaf-first ordering (post-order DFS over the full tree) ---
    # We want only the candidates, but ordered leaf-first relative to
    # the original tree structure.
    candidate_ids = {id(c) for c in candidates}
    ordered = [n for n in _postorder(snapshots) if id(n) in candidate_ids]

    # --- removeChildren decision per node ---
    entries: list[PruneEntry] = []
    for node in ordered:
        # Leaf nodes (no children) must use removeChildren=False --
        # RemoveSnapshot_Task(removeChildren=True) on a leaf is harmless but
        # misleading, so leaves always get False.
        has_children = len(node.children) > 0  # type: ignore[arg-type]
        remove_children = has_children and _all_descendants_in_set(node, candidate_ids)
        entries.append(PruneEntry(snapshot=node, remove_children=remove_children))

    rationale = f"days={days}" if days is not None else f"keep={keep}"
    kept = [n for n in all_nodes if id(n) not in candidate_ids]
    return PrunePlan(to_remove=entries, rationale=rationale, vm_name=vm_name, kept=kept)


def rebind_prune_plan(plan: PrunePlan, snapshots: list[SnapshotInfo]) -> PrunePlan:
    """Point a previewed plan at the snapshot objects of the current session.

    A managed object reference only works on the session that returned it, so the
    plan computed on the RO session is matched to the RW session's tree by id.

    Raises:
        ValueError: If a planned or kept snapshot is gone, or a subtree to be removed
                    now holds a snapshot that was not in the preview.
    """
    current = {s.snap_ref._moId: s for s in snapshots}
    planned = {e.snapshot.snap_ref._moId for e in plan.to_remove}
    for kept in plan.kept:
        if kept.snap_ref._moId not in current:
            raise ValueError(
                f"snapshot '{kept.name}', which was to be kept, is gone since the preview; "
                "run again"
            )
    entries: list[PruneEntry] = []
    for entry in plan.to_remove:
        node = current.get(entry.snapshot.snap_ref._moId)
        if node is None:
            raise ValueError(
                f"snapshot '{entry.snapshot.name}' is gone since the preview; run again"
            )
        if entry.remove_children and any(
            d.snap_ref._moId not in planned for d in _flatten(node.children)
        ):
            raise ValueError(
                f"snapshot '{node.name}' has new children since the preview; run again"
            )
        entries.append(PruneEntry(snapshot=node, remove_children=entry.remove_children))
    return PrunePlan(
        to_remove=entries, rationale=plan.rationale, vm_name=plan.vm_name, kept=plan.kept
    )
