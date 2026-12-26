"""Run-log writer and stdout formatters for lab-snapshot.

``write_run_log``: atomic JSON run-log via temp + os.replace (crash-safe).
``print_plan``:    human-readable create/prune plan to stdout.
``print_tree``:    indented snapshot tree to stdout.

All timestamps in output are UTC ISO-8601.
Secret values are never present in run-logs (only passed through models
that exclude them).
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from lab_snapshot.models import CreatePlan, PrunePlan, SnapshotInfo


def write_run_log(log_dir: Path, record: Mapping[str, object]) -> Path:
    """Atomically write a JSON run-log to ``log_dir``.

    Uses temp file + ``os.replace`` (atomic on POSIX; atomic on Windows
    within the same filesystem).  If the process is killed after writing
    the ``.tmp`` file but before ``os.replace``, only the temp file remains
    and the final file is absent -- no partial state.

    Args:
        log_dir: Directory for run-logs (created if absent).
        record:  Dict to serialize as JSON (indent=2).

    Returns:
        Path to the final (non-tmp) JSON file.
    """
    log_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    operation = str(record.get("operation", "unknown"))
    # The suffix keeps two runs in the same second from overwriting each other.
    filename = f"lab-snapshot-{ts}-{operation}-{uuid4().hex[:8]}.json"
    final_path = log_dir / filename
    tmp_path = log_dir / (filename + ".tmp")

    tmp_path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    os.replace(tmp_path, final_path)

    return final_path


def print_plan(plan: CreatePlan | PrunePlan) -> None:
    """Print a human-readable create or prune plan to stdout.

    For ``CreatePlan``: shows action (CREATE or SKIP) and snapshot name.
    For ``PrunePlan``:  shows each candidate name, create_time (UTC), and
                        why it was selected.
    """
    if isinstance(plan, CreatePlan):
        action_str = plan.action.value.upper()
        print(f"[{action_str}] {plan.name}  -- {plan.reason}")
    else:
        # PrunePlan
        if not plan.to_remove:
            print(f"Prune plan for VM '{plan.vm_name}': nothing to remove ({plan.rationale})")
            return

        print(f"Prune plan for VM '{plan.vm_name}' ({plan.rationale}):")
        kind, _, value = plan.rationale.partition("=")
        reason = f"older than {value} days" if kind == "days" else f"not among the {value} newest"
        print(f"  {'Name':<40}  {'Created (UTC)':<25}  {'Reason'}")
        print(f"  {'-'*40}  {'-'*25}  {'-'*24}")
        for entry in plan.to_remove:
            ts = entry.snapshot.create_time.strftime("%Y-%m-%dT%H:%M:%SZ")
            print(f"  {entry.snapshot.name:<40}  {ts:<25}  {reason}")
        print(f"Total: {len(plan.to_remove)} snapshot(s) will be removed.")


def print_tree(snapshots: list[SnapshotInfo], *, vm_name: str) -> None:
    """Print an indented snapshot tree for a VM to stdout.

    Args:
        snapshots: Flat DFS-ordered list from ``walk_snapshot_tree``.
        vm_name:   VM display name for the header.
    """
    print(f"Snapshots for VM: {vm_name}")

    if not snapshots:
        print("  (no snapshots)")
        return

    # Only print root-level nodes (depth=0); children are embedded already
    # in each SnapshotInfo.children -- traverse recursively for indentation.
    def _print_node(node: SnapshotInfo, indent: int = 0) -> None:
        prefix = "  " * indent
        ts = node.create_time.strftime("%Y-%m-%dT%H:%M:%SZ")
        print(f"{prefix}[{node.state}] {node.name}  ({ts})")
        for child in node.children:  # type: ignore[union-attr]
            _print_node(child, indent + 1)

    roots = [s for s in snapshots if s.depth == 0]
    for root in roots:
        _print_node(root)
