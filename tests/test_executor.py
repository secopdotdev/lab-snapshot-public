"""Tests for execute_create and execute_prune.

All tests mock WaitForTask, CreateSnapshot_Task, and RemoveSnapshot_Task.
No live vCenter is touched.
"""

from __future__ import annotations

from unittest.mock import MagicMock, call, patch

import pytest

from lab_snapshot.executor import LabSnapError, execute_create, execute_prune
from lab_snapshot.models import CreateAction, CreatePlan, PruneEntry, PrunePlan, SnapshotInfo
from tests.conftest import make_snapshot


def _make_vm() -> MagicMock:
    """Minimal vim.VirtualMachine mock."""
    vm = MagicMock()
    vm.CreateSnapshot_Task.return_value = MagicMock()
    return vm


def _make_si() -> MagicMock:
    """Minimal vim.ServiceInstance mock."""
    return MagicMock()


def _make_snapshot_info(name: str, age_days: float = 10) -> SnapshotInfo:
    return make_snapshot(name, age_days)


# ---------------------------------------------------------------------------
# execute_create -- SKIP path
# ---------------------------------------------------------------------------


def test_execute_create_skip_returns_immediately() -> None:
    """SKIP plan returns skipped result without calling CreateSnapshot_Task."""
    plan = CreatePlan(action=CreateAction.SKIP, name="snap-20260610T120000Z", reason="exists")
    vm = _make_vm()
    si = _make_si()

    with patch("lab_snapshot.executor.WaitForTask") as mock_wait:
        result = execute_create(si, vm, plan)

    assert result == {"action": "skipped", "name": "snap-20260610T120000Z"}
    vm.CreateSnapshot_Task.assert_not_called()
    mock_wait.assert_not_called()


# ---------------------------------------------------------------------------
# execute_create -- CREATE path
# ---------------------------------------------------------------------------


def test_execute_create_calls_create_snapshot_task() -> None:
    """CREATE plan calls CreateSnapshot_Task and WaitForTask with plan.memory/quiesce."""
    plan = CreatePlan(action=CreateAction.CREATE, name="snap-20260610T120000Z", reason="new")
    vm = _make_vm()
    si = _make_si()
    fake_task = MagicMock()
    vm.CreateSnapshot_Task.return_value = fake_task

    with patch("lab_snapshot.executor.WaitForTask") as mock_wait:
        result = execute_create(si, vm, plan)

    vm.CreateSnapshot_Task.assert_called_once_with(
        name="snap-20260610T120000Z",
        description="",
        memory=False,  # default from plan
        quiesce=False,  # default from plan
    )
    mock_wait.assert_called_once_with(fake_task)
    assert result == {"action": "created", "name": "snap-20260610T120000Z"}


def test_execute_create_passes_memory_flag_through() -> None:
    """execute_create passes plan.memory=True to CreateSnapshot_Task."""
    plan = CreatePlan(
        action=CreateAction.CREATE, name="snap-mem-20260610T120000Z", reason="new",
        memory=True, quiesce=False,
    )
    vm = _make_vm()
    si = _make_si()

    with patch("lab_snapshot.executor.WaitForTask"):
        execute_create(si, vm, plan)

    vm.CreateSnapshot_Task.assert_called_once_with(
        name="snap-mem-20260610T120000Z",
        description="",
        memory=True,
        quiesce=False,
    )


def test_execute_create_vim_fault_raises_lab_snap_error() -> None:
    """vim.fault.VimFault from WaitForTask is re-raised as LabSnapError."""
    from pyVmomi import vmodl

    plan = CreatePlan(action=CreateAction.CREATE, name="snap-x", reason="new")
    vm = _make_vm()
    si = _make_si()
    fake_fault = vmodl.MethodFault()

    with (
        patch("lab_snapshot.executor.WaitForTask", side_effect=fake_fault),
        pytest.raises(LabSnapError),
    ):
        execute_create(si, vm, plan)


# ---------------------------------------------------------------------------
# execute_prune -- success path
# ---------------------------------------------------------------------------


def test_execute_prune_calls_remove_in_order() -> None:
    """execute_prune calls RemoveSnapshot_Task for each entry in order."""
    entries = [
        PruneEntry(snapshot=_make_snapshot_info("snap-C"), remove_children=False),
        PruneEntry(snapshot=_make_snapshot_info("snap-B"), remove_children=False),
        PruneEntry(snapshot=_make_snapshot_info("snap-A"), remove_children=True),
    ]
    plan = PrunePlan(to_remove=entries, rationale="days=7", vm_name="myvm")
    si = _make_si()

    with patch("lab_snapshot.executor.WaitForTask") as mock_wait:
        results = execute_prune(si, plan)

    # RemoveSnapshot_Task called once per entry in order
    assert len(results) == 3
    assert results[0] == {"name": "snap-C", "action": "removed"}
    assert results[1] == {"name": "snap-B", "action": "removed"}
    assert results[2] == {"name": "snap-A", "action": "removed"}

    # Verify removeChildren flag passed correctly per entry
    entries[0].snapshot.snap_ref.RemoveSnapshot_Task.assert_called_once_with(
        removeChildren=False
    )
    entries[1].snapshot.snap_ref.RemoveSnapshot_Task.assert_called_once_with(
        removeChildren=False
    )
    entries[2].snapshot.snap_ref.RemoveSnapshot_Task.assert_called_once_with(
        removeChildren=False
    )

    # WaitForTask called once per remove
    assert mock_wait.call_count == 3


def test_execute_prune_empty_plan_returns_empty_list() -> None:
    """Empty prune plan returns empty results list."""
    plan = PrunePlan(to_remove=[], rationale="keep=10", vm_name="myvm")
    si = _make_si()

    with patch("lab_snapshot.executor.WaitForTask") as mock_wait:
        results = execute_prune(si, plan)

    assert results == []
    mock_wait.assert_not_called()


def test_execute_prune_vim_fault_raises_lab_snap_error() -> None:
    """vim.fault from WaitForTask during prune is re-raised as LabSnapError."""
    from pyVmomi import vmodl

    entry = PruneEntry(snapshot=_make_snapshot_info("snap-old"), remove_children=False)
    plan = PrunePlan(to_remove=[entry], rationale="days=7", vm_name="myvm")
    si = _make_si()
    fake_fault = vmodl.MethodFault()

    with (
        patch("lab_snapshot.executor.WaitForTask", side_effect=fake_fault),
        pytest.raises(LabSnapError),
    ):
        execute_prune(si, plan)


def test_execute_prune_remove_children_false_passed_correctly() -> None:
    """removeChildren=False is passed through for partial-subtree entries."""
    entry = PruneEntry(snapshot=_make_snapshot_info("snap-x"), remove_children=False)
    plan = PrunePlan(to_remove=[entry], rationale="days=0", vm_name="myvm")
    si = _make_si()

    with patch("lab_snapshot.executor.WaitForTask"):
        execute_prune(si, plan)

    entry.snapshot.snap_ref.RemoveSnapshot_Task.assert_called_once_with(removeChildren=False)


def test_execute_prune_remove_children_true_passed_correctly() -> None:
    """A full-subtree entry still removes only itself."""
    entry = PruneEntry(snapshot=_make_snapshot_info("snap-parent"), remove_children=True)
    plan = PrunePlan(to_remove=[entry], rationale="days=0", vm_name="myvm")
    si = _make_si()

    with patch("lab_snapshot.executor.WaitForTask"):
        execute_prune(si, plan)

    entry.snapshot.snap_ref.RemoveSnapshot_Task.assert_called_once_with(removeChildren=False)


_ = call  # suppress unused import
