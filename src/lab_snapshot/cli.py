"""lab-snapshot CLI -- typer-based subcommands: create, list, prune.

STAGE->PAUSE->SUBMIT safety pattern:
  STAGE:  Open RO session; walk snapshot tree; compute plan; print plan.
  PAUSE:  If --dry-run (default): print summary and exit 0 (no mutation).
          Otherwise prompt for confirmation (or --yes bypasses prompt).
  SUBMIT: Open RW session; execute plan; write atomic run-log; disconnect.

The RO session is always closed before any prompt or SUBMIT step.
The RW session is opened only after the user confirms.

VM resolution: uses GetObjectsByName against the vCenter content.
The VM is re-resolved in SUBMIT (separate RW session) because MoRefs can
differ across sessions.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Annotated, Any

import typer
from pydantic import ValidationError

from lab_snapshot.config import LabSnapConfig
from lab_snapshot.executor import (
    Interrupted,
    LabSnapError,
    describe_fault,
    execute_create,
    execute_prune,
)
from lab_snapshot.idempotent_creator import build_create_plan
from lab_snapshot.models import CreatePlan, PrunePlan
from lab_snapshot.prune_planner import build_prune_plan, rebind_prune_plan
from lab_snapshot.reporter import print_plan, print_tree, write_run_log
from lab_snapshot.session import SessionRole, vcenter_session
from lab_snapshot.tree_walker import walk_snapshot_tree

app = typer.Typer(
    name="lab-snapshot",
    help="Idempotent vCenter snapshot CLI -- create, list, prune.",
    add_completion=False,
    pretty_exceptions_show_locals=False,  # locals hold passwords
)


def resolve_vm(si: Any, vm_name: str) -> Any:
    """Resolve a VM by name from the vCenter inventory.

    Args:
        si:      pyVmomi ServiceInstance.
        vm_name: Display name of the VM.

    Returns:
        ``vim.VirtualMachine`` managed object.

    Raises:
        typer.Exit: If no VM with the given name is found.
    """
    from pyVmomi import vim  # pyright: ignore[reportMissingModuleSource]

    content = si.RetrieveContent()
    container = content.viewManager.CreateContainerView(
        content.rootFolder, [vim.VirtualMachine], True
    )
    try:
        matches = [vm for vm in container.view if vm.name == vm_name]
    finally:
        container.Destroy()

    if len(matches) == 1:
        return matches[0]
    if matches:
        typer.echo(
            f"Error: {len(matches)} VMs are named '{vm_name}'; rename so the name is unique.",
            err=True,
        )
        raise typer.Exit(code=1)
    typer.echo(f"Error: VM '{vm_name}' not found in vCenter inventory.", err=True)
    raise typer.Exit(code=1)


def _fail(message: str) -> typer.Exit:
    typer.echo(f"Error: {message}", err=True)
    return typer.Exit(code=1)


@contextmanager
def _plain_errors() -> Generator[None]:
    """Turn config, connection and vCenter errors into one line and exit 1."""
    try:
        yield
    except ValidationError as exc:
        # Never print the exception itself: it echoes the input, passwords included.
        problems = [
            f"{'LABSNAP_' + str(e['loc'][0]).upper() if e['loc'] else 'config'}: {e['msg']}"
            for e in exc.errors()
        ]
        raise _fail("; ".join(problems)) from None
    except LabSnapError as exc:
        raise _fail(str(exc)) from None
    except (typer.Exit, typer.Abort):
        raise
    except Exception as exc:  # pyVmomi raises bare Exception; a traceback helps no one here
        raise _fail(describe_fault(exc)) from None


def _check_log_dir(cfg: LabSnapConfig) -> None:
    """Fail before any change if the run-log could not be written afterwards."""
    try:
        cfg.log_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=cfg.log_dir):
            pass
    except OSError as exc:
        raise _fail(
            f"cannot write run-logs to '{cfg.log_dir}' ({exc.strerror}); nothing was changed"
        ) from None


def _log(cfg: LabSnapConfig, record: dict[str, object]) -> str:
    """Write the run-log; if that fails, print the record so it is not lost."""
    record = {"timestamp": datetime.now(UTC).isoformat(), **record}
    try:
        return str(write_run_log(cfg.log_dir, record))
    except OSError as exc:
        typer.echo(f"Warning: run-log not written ({exc}): {json.dumps(record)}", err=True)
        return "not written"


def _create_one(cfg: LabSnapConfig, si: Any, vm: Any, vm_name: str, plan: CreatePlan) -> None:
    record: dict[str, object] = {"operation": "create", "vm": vm_name, "name": plan.name}
    try:
        result = execute_create(si, vm, plan)
    except LabSnapError as exc:
        _log(cfg, {**record, "outcome": "failed", "error": str(exc)})
        raise
    except Interrupted as exc:
        _log(cfg, {**record, "outcome": "interrupted", "in_flight": exc.in_flight})
        raise
    log_path = _log(cfg, {**record, "action": result["action"], "outcome": "success"})
    typer.echo(f"Done: {result['action']} '{result['name']}' on '{vm_name}'. Log: {log_path}")


def _prune_one(cfg: LabSnapConfig, si: Any, plan: PrunePlan) -> None:
    record: dict[str, object] = {"operation": "prune", "vm": plan.vm_name}

    def partial(completed: list[str]) -> dict[str, object]:
        return {**record, "removed": len(completed), "snapshots": completed}

    try:
        names = [r["name"] for r in execute_prune(si, plan)]
    except LabSnapError as exc:
        _log(cfg, {**partial(exc.completed), "outcome": "failed", "error": str(exc)})
        raise
    except Interrupted as exc:
        _log(cfg, {**partial(exc.completed), "outcome": "interrupted", "in_flight": exc.in_flight})
        raise
    log_path = _log(cfg, {**partial(names), "outcome": "success"})
    typer.echo(f"Done: removed {len(names)} snapshot(s) on '{plan.vm_name}'. Log: {log_path}")


# ---------------------------------------------------------------------------
# create subcommand
# ---------------------------------------------------------------------------


@app.command("create")
def cmd_create(
    vm_names: Annotated[list[str], typer.Argument(help="Names of the target VMs.")],
    label: Annotated[str, typer.Argument(help="Snapshot label prefix (timestamp appended).")],
    memory: Annotated[
        bool, typer.Option("--memory/--no-memory", help="Include VM memory state.")
    ] = False,
    quiesce: Annotated[
        bool, typer.Option("--quiesce/--no-quiesce", help="Quiesce guest filesystem.")
    ] = False,
    dry_run: Annotated[
        bool, typer.Option("--dry-run/--no-dry-run", help="Preview only; no changes.")
    ] = True,
    yes: Annotated[
        bool, typer.Option("--yes", "-y", help="Skip confirmation prompt.")
    ] = False,
) -> None:
    """Create a named snapshot on each VM with label LABEL-<timestamp>."""
    # Validate before opening any session
    if memory and quiesce:
        raise _fail(
            "--memory and --quiesce cannot both be set. "
            "VMware does not support memory snapshots with guest quiescing."
        )
    names = list(dict.fromkeys(vm_names))

    with _plain_errors():
        cfg = LabSnapConfig()  # type: ignore[call-arg]  # fields populated from env vars

        # --- STAGE ---
        plans: dict[str, CreatePlan] = {}
        with vcenter_session(cfg, SessionRole.RO) as si:
            for name in names:
                snapshots = walk_snapshot_tree(resolve_vm(si, name))
                plans[name] = build_create_plan(
                    snapshots, label=label, memory=memory, quiesce=quiesce
                )
                typer.echo(f"VM '{name}':")
                print_plan(plans[name])

        # --- PAUSE ---
        if dry_run:
            typer.echo("DRY RUN -- no changes made. Pass --no-dry-run to apply.")
            raise typer.Exit(code=0)

        if not yes:
            typer.confirm(f"Proceed with create on {', '.join(names)}?", abort=True)

        # --- SUBMIT ---
        _check_log_dir(cfg)
        with vcenter_session(cfg, SessionRole.RW) as si_rw:
            vms = {name: resolve_vm(si_rw, name) for name in names}
            for name in names:
                _create_one(cfg, si_rw, vms[name], name, plans[name])


# ---------------------------------------------------------------------------
# list subcommand
# ---------------------------------------------------------------------------


@app.command("list")
def cmd_list(
    vm_names: Annotated[list[str], typer.Argument(help="Names of the target VMs.")],
) -> None:
    """List all snapshots for each VM."""
    with _plain_errors():
        cfg = LabSnapConfig()  # type: ignore[call-arg]  # fields populated from env vars

        with vcenter_session(cfg, SessionRole.RO) as si:
            for name in dict.fromkeys(vm_names):
                print_tree(walk_snapshot_tree(resolve_vm(si, name)), vm_name=name)


# ---------------------------------------------------------------------------
# prune subcommand
# ---------------------------------------------------------------------------


@app.command("prune")
def cmd_prune(
    vm_names: Annotated[list[str], typer.Argument(help="Names of the target VMs.")],
    days: Annotated[
        int | None,
        typer.Option("--days", min=0, max=36500, help="Remove snapshots older than N days."),
    ] = None,
    keep: Annotated[
        int | None, typer.Option("--keep", min=0, help="Keep the N newest snapshots.")
    ] = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run/--no-dry-run", help="Preview only; no changes.")
    ] = True,
    yes: Annotated[
        bool, typer.Option("--yes", "-y", help="Skip confirmation prompt.")
    ] = False,
) -> None:
    """Prune snapshots on each VM by age (--days) or count (--keep)."""
    # Validate before opening any session
    if days is not None and keep is not None:
        raise _fail("--days and --keep are mutually exclusive. Provide exactly one.")
    if days is None and keep is None:
        raise _fail("provide either --days N or --keep N.")

    with _plain_errors():
        cfg = LabSnapConfig()  # type: ignore[call-arg]  # fields populated from env vars

        # --- STAGE ---
        plans: list[PrunePlan] = []
        with vcenter_session(cfg, SessionRole.RO) as si:
            for name in dict.fromkeys(vm_names):
                snapshots = walk_snapshot_tree(resolve_vm(si, name))
                plans.append(build_prune_plan(snapshots, days=days, keep=keep, vm_name=name))
                print_plan(plans[-1])

        # --- PAUSE ---
        n = sum(len(p.to_remove) for p in plans)
        if dry_run:
            typer.echo(f"DRY RUN -- {n} snapshot(s) would be removed. Pass --no-dry-run to apply.")
            raise typer.Exit(code=0)

        if n == 0:
            typer.echo("Nothing to prune.")
            return

        plans = [p for p in plans if p.to_remove]
        if not yes:
            targets = ", ".join(p.vm_name for p in plans)
            doomed = [e.snapshot for p in plans for e in p.to_remove]
            oldest = min(doomed, key=lambda s: s.create_time).name
            newest = max(doomed, key=lambda s: s.create_time).name
            typer.confirm(
                f"Proceed with pruning {n} snapshot(s) on {targets} "
                f"(oldest '{oldest}', newest '{newest}')?",
                abort=True,
            )

        # --- SUBMIT ---
        _check_log_dir(cfg)
        with vcenter_session(cfg, SessionRole.RW) as si_rw:

            def current(plan: PrunePlan) -> PrunePlan:
                """The plan against the tree as it is now; exit if it no longer fits."""
                tree = walk_snapshot_tree(resolve_vm(si_rw, plan.vm_name))
                try:
                    return rebind_prune_plan(plan, tree)
                except ValueError as exc:
                    raise _fail(f"VM '{plan.vm_name}': {exc}") from exc

            for plan in plans:  # every VM must still fit before the first removal
                current(plan)
            for plan in plans:  # and again just before its own removals
                _prune_one(cfg, si_rw, current(plan))


def main() -> None:
    """Entry point for lab-snapshot CLI."""
    app()


if __name__ == "__main__":
    main()
