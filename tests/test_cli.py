"""Integration tests for the typer CLI (create, list, prune subcommands).

All I/O is mocked:
  - vcenter_session mocked to yield a fake ServiceInstance
  - walk_snapshot_tree, build_create_plan, build_prune_plan mocked
  - execute_create, execute_prune mocked
  - write_run_log mocked

Tests verify STAGE->PAUSE->SUBMIT wiring:
  - dry-run (default): executor never called
  - --yes: executor called
  - --dry-run: explicit dry-run, executor never called
  - mutual-exclusion flags: exits non-zero before session
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from lab_snapshot.cli import app
from lab_snapshot.models import CreateAction, CreatePlan, PruneEntry, PrunePlan
from lab_snapshot.session import SessionRole
from tests.conftest import make_snapshot

runner = CliRunner()


def _valid_env() -> dict[str, str]:
    """Minimal valid env vars for LabSnapConfig."""
    return {
        "LABSNAP_HOST": "vcenter.test",
        "LABSNAP_PORT": "443",
        "LABSNAP_RO_USER": "ro@test",
        "LABSNAP_RO_PASS": "ro-pw",
        "LABSNAP_RW_USER": "rw@test",
        "LABSNAP_RW_PASS": "rw-pw",
        "LABSNAP_SSL_CA_BUNDLE": "/fake/ca.pem",
        "LABSNAP_LOG_DIR": "/tmp/logs",
    }


def _fake_session_cm(si: MagicMock | None = None) -> MagicMock:
    """Build a context manager mock that yields a fake ServiceInstance."""
    fake_si = si or MagicMock()
    ctx = MagicMock()
    ctx.__enter__ = MagicMock(return_value=fake_si)
    ctx.__exit__ = MagicMock(return_value=False)
    return ctx


def _make_vm() -> MagicMock:
    """Minimal fake vim.VirtualMachine."""
    return MagicMock()


# ---------------------------------------------------------------------------
# Helpers to patch all external I/O for CLI tests
# ---------------------------------------------------------------------------

_SESSION_PATCH = "lab_snapshot.cli.vcenter_session"
_CONFIG_PATCH = "lab_snapshot.cli.LabSnapConfig"
_WALK_PATCH = "lab_snapshot.cli.walk_snapshot_tree"
_RESOLVE_PATCH = "lab_snapshot.cli.resolve_vm"
_CREATE_PLAN_PATCH = "lab_snapshot.cli.build_create_plan"
_PRUNE_PLAN_PATCH = "lab_snapshot.cli.build_prune_plan"
_EXEC_CREATE_PATCH = "lab_snapshot.cli.execute_create"
_EXEC_PRUNE_PATCH = "lab_snapshot.cli.execute_prune"
_RUN_LOG_PATCH = "lab_snapshot.cli.write_run_log"


# ---------------------------------------------------------------------------
# create --dry-run (default)
# ---------------------------------------------------------------------------


def test_create_dry_run_no_executor(monkeypatch: pytest.MonkeyPatch) -> None:
    """create with --dry-run: executor is never called; exits 0."""
    for k, v in _valid_env().items():
        monkeypatch.setenv(k, v)

    plan = CreatePlan(action=CreateAction.CREATE, name="mysnap-20260610T120000Z", reason="new")
    fake_session = _fake_session_cm()

    with (
        patch(_SESSION_PATCH, return_value=fake_session),
        patch(_CONFIG_PATCH) as mock_cfg,
        patch(_RESOLVE_PATCH, return_value=_make_vm()),
        patch(_WALK_PATCH, return_value=[]),
        patch(_CREATE_PLAN_PATCH, return_value=plan),
        patch(_EXEC_CREATE_PATCH) as mock_exec,
        patch(_RUN_LOG_PATCH),
    ):
        mock_cfg.return_value = MagicMock()
        result = runner.invoke(app, ["create", "myvm", "mysnap", "--dry-run"])

    assert result.exit_code == 0
    mock_exec.assert_not_called()
    assert "DRY RUN" in result.output or "dry" in result.output.lower()


def test_create_yes_alone_does_not_bypass_dry_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """create --yes (without --no-dry-run): dry_run=True by default, so the PAUSE
    branch exits 0 BEFORE SUBMIT; execute_create is NOT called.

    Safety regression: --yes must not bypass dry-run on its own.
    """
    for k, v in _valid_env().items():
        monkeypatch.setenv(k, v)

    plan = CreatePlan(action=CreateAction.CREATE, name="mysnap-20260610T120000Z", reason="new")
    fake_session = _fake_session_cm()
    fake_log_path = Path("/tmp/logs/test.json")

    with (
        patch(_SESSION_PATCH, return_value=fake_session),
        patch(_CONFIG_PATCH) as mock_cfg,
        patch(_RESOLVE_PATCH, return_value=_make_vm()),
        patch(_WALK_PATCH, return_value=[]),
        patch(_CREATE_PLAN_PATCH, return_value=plan),
        patch(_EXEC_CREATE_PATCH) as mock_exec,
        patch(_RUN_LOG_PATCH, return_value=fake_log_path),
    ):
        mock_cfg.return_value = MagicMock()
        result = runner.invoke(app, ["create", "myvm", "mysnap", "--yes"])

    assert result.exit_code == 0
    mock_exec.assert_not_called()


def test_create_memory_quiesce_exits_nonzero(monkeypatch: pytest.MonkeyPatch) -> None:
    """create --memory --quiesce: exits non-zero before any session."""
    for k, v in _valid_env().items():
        monkeypatch.setenv(k, v)

    with (
        patch(_SESSION_PATCH) as mock_session,
        patch(_CONFIG_PATCH) as mock_cfg,
    ):
        mock_cfg.return_value = MagicMock()
        result = runner.invoke(app, ["create", "myvm", "mysnap", "--memory", "--quiesce"])

    # Should exit non-zero, no session opened
    assert result.exit_code != 0
    mock_session.assert_not_called()


# ---------------------------------------------------------------------------
# list
# ---------------------------------------------------------------------------


def test_list_calls_print_tree(monkeypatch: pytest.MonkeyPatch) -> None:
    """list: walk_snapshot_tree is called; no executor called."""
    for k, v in _valid_env().items():
        monkeypatch.setenv(k, v)

    snapshots = [make_snapshot("snap-a", 5), make_snapshot("snap-b", 10)]
    fake_session = _fake_session_cm()

    with (
        patch(_SESSION_PATCH, return_value=fake_session),
        patch(_CONFIG_PATCH) as mock_cfg,
        patch(_RESOLVE_PATCH, return_value=_make_vm()),
        patch(_WALK_PATCH, return_value=snapshots) as mock_walk,
        patch(_EXEC_CREATE_PATCH) as mock_create_exec,
        patch(_EXEC_PRUNE_PATCH) as mock_prune_exec,
    ):
        mock_cfg.return_value = MagicMock()
        result = runner.invoke(app, ["list", "myvm"])

    assert result.exit_code == 0
    mock_walk.assert_called_once()
    mock_create_exec.assert_not_called()
    mock_prune_exec.assert_not_called()


# ---------------------------------------------------------------------------
# prune --dry-run (default)
# ---------------------------------------------------------------------------


def test_prune_dry_run_no_executor(monkeypatch: pytest.MonkeyPatch) -> None:
    """prune with --dry-run (default): executor never called; exits 0."""
    for k, v in _valid_env().items():
        monkeypatch.setenv(k, v)

    entries = [PruneEntry(snapshot=make_snapshot("old", 30), remove_children=False)]
    plan = PrunePlan(to_remove=entries, rationale="days=7", vm_name="myvm")
    fake_session = _fake_session_cm()

    with (
        patch(_SESSION_PATCH, return_value=fake_session),
        patch(_CONFIG_PATCH) as mock_cfg,
        patch(_RESOLVE_PATCH, return_value=_make_vm()),
        patch(_WALK_PATCH, return_value=[make_snapshot("old", 30)]),
        patch(_PRUNE_PLAN_PATCH, return_value=plan),
        patch(_EXEC_PRUNE_PATCH) as mock_exec,
        patch(_RUN_LOG_PATCH),
    ):
        mock_cfg.return_value = MagicMock()
        result = runner.invoke(app, ["prune", "myvm", "--days", "7"])

    assert result.exit_code == 0
    mock_exec.assert_not_called()


def test_prune_yes_alone_does_not_bypass_dry_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """prune --yes --days N (without --no-dry-run): dry_run=True by default, so the
    PAUSE branch exits 0 BEFORE SUBMIT; execute_prune is NOT called.

    Safety regression: --yes must not bypass dry-run on its own.
    """
    for k, v in _valid_env().items():
        monkeypatch.setenv(k, v)

    entries = [PruneEntry(snapshot=make_snapshot("old", 30), remove_children=False)]
    plan = PrunePlan(to_remove=entries, rationale="days=7", vm_name="myvm")
    fake_session = _fake_session_cm()
    fake_log_path = Path("/tmp/logs/test.json")

    with (
        patch(_SESSION_PATCH, return_value=fake_session),
        patch(_CONFIG_PATCH) as mock_cfg,
        patch(_RESOLVE_PATCH, return_value=_make_vm()),
        patch(_WALK_PATCH, return_value=[make_snapshot("old", 30)]),
        patch(_PRUNE_PLAN_PATCH, return_value=plan),
        patch(_EXEC_PRUNE_PATCH) as mock_exec,
        patch(_RUN_LOG_PATCH, return_value=fake_log_path),
    ):
        mock_cfg.return_value = MagicMock()
        result = runner.invoke(app, ["prune", "myvm", "--days", "7", "--yes"])

    assert result.exit_code == 0
    mock_exec.assert_not_called()


def test_prune_days_and_keep_mutually_exclusive(monkeypatch: pytest.MonkeyPatch) -> None:
    """prune --days N --keep M: exits non-zero before any session."""
    for k, v in _valid_env().items():
        monkeypatch.setenv(k, v)

    with (
        patch(_SESSION_PATCH) as mock_session,
        patch(_CONFIG_PATCH) as mock_cfg,
    ):
        mock_cfg.return_value = MagicMock()
        result = runner.invoke(app, ["prune", "myvm", "--days", "7", "--keep", "3"])

    assert result.exit_code != 0
    mock_session.assert_not_called()


def test_prune_no_criterion_exits_nonzero(monkeypatch: pytest.MonkeyPatch) -> None:
    """prune without --days or --keep: exits non-zero."""
    for k, v in _valid_env().items():
        monkeypatch.setenv(k, v)

    with (
        patch(_SESSION_PATCH) as mock_session,
        patch(_CONFIG_PATCH) as mock_cfg,
    ):
        mock_cfg.return_value = MagicMock()
        result = runner.invoke(app, ["prune", "myvm"])

    assert result.exit_code != 0
    mock_session.assert_not_called()


# ---------------------------------------------------------------------------
# SUBMIT path -- --no-dry-run --yes bypasses PAUSE and executes mutation
# ---------------------------------------------------------------------------


def test_create_no_dry_run_yes_calls_executor(monkeypatch: pytest.MonkeyPatch) -> None:
    """create --no-dry-run --yes: reaches SUBMIT; execute_create and write_run_log each
    called once; RW session opened; exits 0.

    This covers cli.py lines 115-131 (the SUBMIT branch for create).
    """
    for k, v in _valid_env().items():
        monkeypatch.setenv(k, v)

    plan = CreatePlan(action=CreateAction.CREATE, name="mysnap-20260610T120000Z", reason="new")
    fake_si = MagicMock()
    fake_session = _fake_session_cm(fake_si)
    fake_log_path = Path("/tmp/logs/create-test.json")

    with (
        patch(_SESSION_PATCH, return_value=fake_session) as mock_session,
        patch(_CONFIG_PATCH) as mock_cfg,
        patch(_RESOLVE_PATCH, return_value=_make_vm()),
        patch(_WALK_PATCH, return_value=[]),
        patch(_CREATE_PLAN_PATCH, return_value=plan),
        patch(_EXEC_CREATE_PATCH, return_value={"action": "created", "name": plan.name})
        as mock_exec,
        patch(_RUN_LOG_PATCH, return_value=fake_log_path) as mock_log,
    ):
        mock_cfg.return_value = MagicMock()
        result = runner.invoke(app, ["create", "myvm", "mysnap", "--no-dry-run", "--yes"])

    assert result.exit_code == 0, f"Unexpected exit: {result.output}"
    mock_exec.assert_called_once()
    mock_log.assert_called_once()
    # Confirm the RW session was opened (second call to vcenter_session uses SessionRole.RW)
    assert any(c.args[1] is SessionRole.RW for c in mock_session.call_args_list), (
        "Expected vcenter_session to be called with SessionRole.RW for SUBMIT"
    )


def test_prune_no_dry_run_yes_calls_executor(monkeypatch: pytest.MonkeyPatch) -> None:
    """prune --no-dry-run --yes --days 7: reaches SUBMIT; execute_prune and write_run_log
    each called once; RW session opened; plan forwarded in original (leaf-first) order;
    exits 0.

    This covers cli.py lines 201-220 (the SUBMIT branch for prune).
    """
    for k, v in _valid_env().items():
        monkeypatch.setenv(k, v)

    # Two-entry plan already in leaf-first order (child before parent).
    child_snap = make_snapshot("child", 30)
    parent_snap = make_snapshot("parent", 40)
    entries = [
        PruneEntry(snapshot=child_snap, remove_children=False),
        PruneEntry(snapshot=parent_snap, remove_children=False),
    ]
    plan = PrunePlan(to_remove=entries, rationale="days=7", vm_name="myvm")
    fake_si = MagicMock()
    fake_session = _fake_session_cm(fake_si)
    fake_log_path = Path("/tmp/logs/prune-test.json")
    prune_results = [
        {"name": "child", "action": "removed"},
        {"name": "parent", "action": "removed"},
    ]

    with (
        patch(_SESSION_PATCH, return_value=fake_session) as mock_session,
        patch(_CONFIG_PATCH) as mock_cfg,
        patch(_RESOLVE_PATCH, return_value=_make_vm()),
        patch(_WALK_PATCH, return_value=[parent_snap, child_snap]),
        patch(_PRUNE_PLAN_PATCH, return_value=plan),
        patch(_EXEC_PRUNE_PATCH, return_value=prune_results) as mock_exec,
        patch(_RUN_LOG_PATCH, return_value=fake_log_path) as mock_log,
    ):
        mock_cfg.return_value = MagicMock()
        result = runner.invoke(
            app, ["prune", "myvm", "--days", "7", "--no-dry-run", "--yes"]
        )

    assert result.exit_code == 0, f"Unexpected exit: {result.output}"
    mock_exec.assert_called_once()
    mock_log.assert_called_once()
    # Confirm the RW session was opened for SUBMIT
    assert any(c.args[1] is SessionRole.RW for c in mock_session.call_args_list), (
        "Expected vcenter_session to be called with SessionRole.RW for SUBMIT"
    )
    # Confirm the plan is forwarded as-is (entries remain in leaf-first order)
    call_args = mock_exec.call_args
    forwarded_plan: PrunePlan = call_args.args[1]
    assert [e.snapshot.name for e in forwarded_plan.to_remove] == ["child", "parent"]
