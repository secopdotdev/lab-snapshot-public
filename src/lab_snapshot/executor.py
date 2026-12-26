"""Prune and create executors -- apply plans against a live vCenter session.

Both ``execute_create`` and ``execute_prune`` operate on a
``vim.ServiceInstance`` opened by ``vcenter_session``.  They never open or
close sessions themselves.

Fault handling:
  ``vim.fault.VimFault`` (and any ``vmodl.MethodFault`` subclass) is caught
  and re-raised as ``LabSnapError`` so the caller gets a clean, typed
  exception rather than raw pyVmomi fault objects.  The context manager in
  ``session.py`` guarantees ``Disconnect()`` regardless of which exception
  escapes.
"""

from __future__ import annotations

from typing import Any

from pyVim.task import WaitForTask  # pyright: ignore[reportUnknownVariableType]
from pyVmomi import vim  # pyright: ignore[reportMissingModuleSource]

from lab_snapshot.models import CreateAction, CreatePlan, PrunePlan


class LabSnapError(Exception):
    """Raised when a vCenter task fails with a vim.fault.VimFault.

    Wraps the original ``vmodl.MethodFault`` as ``fault`` for callers
    that need to inspect the specific fault type.
    """

    def __init__(
        self,
        message: str,
        fault: BaseException | None = None,
        completed: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.fault = fault
        self.completed = completed or []  # snapshots removed before the failure


class Interrupted(KeyboardInterrupt):
    """Ctrl-C during a task: the task may still finish on the server."""

    def __init__(self, completed: list[str], in_flight: str) -> None:
        super().__init__()
        self.completed = completed
        self.in_flight = in_flight


def describe_fault(exc: BaseException) -> str:
    """One line for an exception; a vim fault's ``str`` is a many-line dump."""
    message = getattr(exc, "msg", None) or str(exc)
    return f"{type(exc).__name__}: {' '.join(str(message).split())}"


def execute_create(
    si: Any,
    vm: Any,
    plan: CreatePlan,
) -> dict[str, str]:
    """Execute a create plan against a live VM.

    If ``plan.action == SKIP``, returns immediately without touching vCenter.
    Otherwise calls ``CreateSnapshot_Task`` and waits for completion.

    Args:
        si:   ``vim.ServiceInstance`` (opened by ``vcenter_session``).
        vm:   ``vim.VirtualMachine`` resolved by the CLI.
        plan: Output of ``build_create_plan``.

    Returns:
        Dict with ``action`` (``"created"`` or ``"skipped"``) and ``name``.

    Raises:
        LabSnapError: If the task call or wait raises.
    """
    if plan.action is CreateAction.SKIP:
        return {"action": "skipped", "name": plan.name}

    try:
        task = vm.CreateSnapshot_Task(
            name=plan.name,
            description="",
            memory=plan.memory,
            quiesce=plan.quiesce,
        )
        WaitForTask(task)
    except KeyboardInterrupt:
        raise Interrupted([], plan.name) from None
    except Exception as exc:  # pyVmomi also raises bare Exception
        hint = ""
        tools_faults = (vim.fault.ToolsUnavailable, vim.fault.InvalidState)
        if plan.quiesce and isinstance(exc, tools_faults):
            hint = "VMware Tools not running on VM (--quiesce needs it). "
        raise LabSnapError(
            f"CreateSnapshot_Task failed for '{plan.name}': {hint}{describe_fault(exc)}",
            fault=exc,
        ) from exc

    return {"action": "created", "name": plan.name}


def execute_prune(
    si: Any,
    plan: PrunePlan,
) -> list[dict[str, str]]:
    """Execute a prune plan against a live vCenter session.

    Iterates ``plan.to_remove`` in order (already leaf-first from the
    planner) and calls ``RemoveSnapshot_Task`` per entry, waiting for each
    task before proceeding to the next.

    Args:
        si:   ``vim.ServiceInstance`` (opened by ``vcenter_session``).
        plan: Output of ``build_prune_plan`` with leaf-first ordering.

    Returns:
        List of dicts, one per removed snapshot: ``{"name": ..., "action": "removed"}``.

    Raises:
        LabSnapError: If any task call or wait raises.
    """
    results: list[dict[str, str]] = []

    for entry in plan.to_remove:
        try:
            # Never removeChildren=True: every planned child is already queued ahead of
            # its parent, so it could only delete a snapshot created mid-run.
            task = entry.snapshot.snap_ref.RemoveSnapshot_Task(removeChildren=False)
            WaitForTask(task)
        except KeyboardInterrupt:
            raise Interrupted([r["name"] for r in results], entry.snapshot.name) from None
        except Exception as exc:  # pyVmomi also raises bare Exception
            raise LabSnapError(
                f"RemoveSnapshot_Task failed for '{entry.snapshot.name}': {describe_fault(exc)}",
                fault=exc,
                completed=[r["name"] for r in results],
            ) from exc

        results.append({"name": entry.snapshot.name, "action": "removed"})

    return results
