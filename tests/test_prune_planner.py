"""TDD tests for build_prune_plan -- the pure prune planner.

Tests cover all 12 cases from PLAN Phase 2.2. Each test was written before
the implementation it exercises (red -> green TDD).

Fixtures are defined in conftest.py:
  flat_snapshots  -- 5 nodes, ages 1/3/7/14/30 days, no children
  linear_chain    -- A(30d) -> B(20d) -> C(10d), depths 0/1/2
  branch_tree     -- A(30d) -> [B(20d), C(15d)], B -> D(10d)
  empty_snapshots -- []
  new_only        -- 3 nodes, all < 2 days old
"""

from __future__ import annotations

import pytest

from lab_snapshot.models import SnapshotInfo
from lab_snapshot.prune_planner import build_prune_plan

# ---------------------------------------------------------------------------
# Age-cutoff tests (cases 1-3)
# ---------------------------------------------------------------------------


def test_age_cutoff_all_candidates(flat_snapshots: list[SnapshotInfo]) -> None:
    """Age cutoff = 0: all 5 snapshots are candidates (all age > 0 days)."""
    plan = build_prune_plan(flat_snapshots, days=0, vm_name="myvm")
    assert len(plan.to_remove) == 5


def test_age_cutoff_mixed(flat_snapshots: list[SnapshotInfo]) -> None:
    """Age cutoff = 5: ages 7, 14, 30 are candidates; 1 and 3 are not."""
    plan = build_prune_plan(flat_snapshots, days=5, vm_name="myvm")
    names = {e.snapshot.name for e in plan.to_remove}
    assert names == {"snap-7d", "snap-14d", "snap-30d"}
    assert len(plan.to_remove) == 3


def test_age_cutoff_no_candidates(new_only: list[SnapshotInfo]) -> None:
    """Age cutoff = 30: all 3 snapshots are < 2 days old -> empty plan."""
    plan = build_prune_plan(new_only, days=30, vm_name="myvm")
    assert plan.to_remove == []


# ---------------------------------------------------------------------------
# Keep-N tests (cases 4-5)
# ---------------------------------------------------------------------------


def test_keep_n_normal(flat_snapshots: list[SnapshotInfo]) -> None:
    """keep=3 on 5 snapshots: 2 oldest are candidates."""
    plan = build_prune_plan(flat_snapshots, keep=3, vm_name="myvm")
    assert len(plan.to_remove) == 2
    names = {e.snapshot.name for e in plan.to_remove}
    # The 2 oldest are snap-14d and snap-30d
    assert names == {"snap-14d", "snap-30d"}


def test_keep_n_keep_exceeds_count(flat_snapshots: list[SnapshotInfo]) -> None:
    """keep=10 on 5 snapshots: nothing to remove."""
    plan = build_prune_plan(flat_snapshots, keep=10, vm_name="myvm")
    assert plan.to_remove == []


# ---------------------------------------------------------------------------
# Leaf-first ordering tests (cases 6-7)
# ---------------------------------------------------------------------------


def test_leaf_first_linear_chain(linear_chain: list[SnapshotInfo]) -> None:
    """Linear A -> B -> C, all old: removal order must be C, B, A (deepest first)."""
    plan = build_prune_plan(linear_chain, days=0, vm_name="myvm")
    assert len(plan.to_remove) == 3
    names = [e.snapshot.name for e in plan.to_remove]
    # Leaf C before B before A
    assert names.index("C") < names.index("B")
    assert names.index("B") < names.index("A")


def test_leaf_first_branch_tree(branch_tree: list[SnapshotInfo]) -> None:
    """Branch tree A->[B,C], B->D, all old: D and C before B; B before A."""
    plan = build_prune_plan(branch_tree, days=0, vm_name="myvm")
    assert len(plan.to_remove) == 4
    names = [e.snapshot.name for e in plan.to_remove]
    # Leaves D and C must both appear before B
    assert names.index("D") < names.index("B")
    assert names.index("C") < names.index("A")
    # B must appear before A
    assert names.index("B") < names.index("A")


# ---------------------------------------------------------------------------
# removeChildren decision tests (cases 8-10)
# ---------------------------------------------------------------------------


def test_remove_children_true_when_full_subtree_pruned(linear_chain: list[SnapshotInfo]) -> None:
    """A->B->C all old: A.remove_children should be True (all descendants in set)."""
    plan = build_prune_plan(linear_chain, days=0, vm_name="myvm")
    names_map = {e.snapshot.name: e for e in plan.to_remove}
    # A's descendants B and C are both in the prune set -> removeChildren=True
    assert names_map["A"].remove_children is True


def test_remove_children_false_partial_subtree(branch_tree: list[SnapshotInfo]) -> None:
    """Branch tree: only A and B are old (C and D are new) -> B.remove_children=False.

    Use a custom tree where A(30d)->B(20d)->D(1d), A->C(1d).
    B's child D is new (not in prune set) -> B.remove_children must be False.
    """
    from tests.conftest import make_snapshot

    d_new = make_snapshot("D", 1, depth=2)   # new -- NOT a candidate for days=5
    b_old = make_snapshot("B", 20, children=[d_new], depth=1)  # old -- IS a candidate
    c_new = make_snapshot("C", 1, depth=1)   # new -- NOT a candidate
    a_old = make_snapshot("A", 30, children=[b_old, c_new], depth=0)  # old

    plan = build_prune_plan([a_old], days=5, vm_name="myvm")
    names_map = {e.snapshot.name: e for e in plan.to_remove}

    # Only A and B are candidates (C and D are new)
    assert set(names_map.keys()) == {"A", "B"}
    # B has a child D that is NOT in the prune set -> removeChildren=False
    assert names_map["B"].remove_children is False
    # A has child C that is NOT in the prune set -> removeChildren=False
    assert names_map["A"].remove_children is False


def test_remove_children_false_for_leaf(flat_snapshots: list[SnapshotInfo]) -> None:
    """Leaf nodes (no children) always have remove_children=False."""
    plan = build_prune_plan(flat_snapshots, days=0, vm_name="myvm")
    for entry in plan.to_remove:
        assert entry.remove_children is False, (
            f"Expected remove_children=False for leaf {entry.snapshot.name}"
        )


# ---------------------------------------------------------------------------
# Mutual exclusion and edge case tests (cases 11-12)
# ---------------------------------------------------------------------------


def test_days_and_keep_mutually_exclusive() -> None:
    """Providing both days and keep raises ValueError."""
    with pytest.raises(ValueError, match="mutually exclusive|days.*keep|keep.*days"):
        build_prune_plan([], days=7, keep=3, vm_name="myvm")


def test_empty_input(empty_snapshots: list[SnapshotInfo]) -> None:
    """Empty snapshot list produces an empty plan without error."""
    plan = build_prune_plan(empty_snapshots, days=7, vm_name="myvm")
    assert plan.to_remove == []
    assert plan.vm_name == "myvm"


def test_no_criterion_returns_empty_plan_with_rationale() -> None:
    """build_prune_plan(days=None, keep=None) -> empty PrunePlan with 'no criterion'.

    Covers prune_planner.py line 109: the else no-op branch when both
    days and keep are None.
    """
    plan = build_prune_plan([], vm_name="myvm")
    assert plan.to_remove == []
    assert plan.vm_name == "myvm"
    assert "no criterion" in plan.rationale
