"""Error messages, run-log content, several VMs per run, and ``python -m``."""

from __future__ import annotations

import http.client
import json
import ssl
import subprocess
import sys
from collections.abc import Generator
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from pyVmomi import vim
from typer.testing import CliRunner

from lab_snapshot.cli import app
from lab_snapshot.reporter import write_run_log
from lab_snapshot.session import ThumbprintError
from tests.fakes import ENV, FakeVCenter, Spec

runner = CliRunner()

CHAIN: list[Spec] = [("A", 30, [("B", 20, [("C", 10, [])])])]
ARGS: list[tuple[str, ...]] = [
    ("list", "vm1"),
    ("create", "vm1", "x", "--no-dry-run", "--yes"),
    ("prune", "vm1", "--keep", "0", "--no-dry-run", "--yes"),
]


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("LABSNAP_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.chdir(tmp_path)


@pytest.fixture()
def vc() -> Generator[FakeVCenter]:
    fake = FakeVCenter({"vm1": CHAIN, "vm2": [("old", 40, [])]})
    with (
        patch("lab_snapshot.cli.vcenter_session", fake.session),
        patch("lab_snapshot.executor.WaitForTask"),
    ):
        yield fake


def run(*args: str) -> tuple[int, str]:
    result = runner.invoke(app, list(args))
    return result.exit_code, result.output


def logs(tmp_path: Path) -> list[dict[str, Any]]:
    found = (tmp_path / "logs").glob("*.json")
    return sorted((json.loads(p.read_text()) for p in found), key=lambda r: r["vm"])


@pytest.mark.parametrize(
    "error",
    [
        OSError("connection refused"),
        ssl.SSLError("certificate verify failed"),
        http.client.RemoteDisconnected("closed"),
        ThumbprintError("mismatch"),
        vim.fault.InvalidLogin(msg="Cannot complete login"),
    ],
)
@pytest.mark.parametrize("args", ARGS)
def test_connection_errors_are_one_plain_line(args: tuple[str, ...], error: Exception) -> None:
    with patch("lab_snapshot.cli.vcenter_session", side_effect=error):
        result = runner.invoke(app, list(args))
    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit), repr(result.exception)
    assert result.output.startswith("Error: ")
    assert len(result.output.strip().splitlines()) == 1


def test_config_error_names_the_setting_without_printing_passwords(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LABSNAP_HOST")
    code, out = run("list", "vm1")
    assert code == 1
    assert "LABSNAP_HOST" in out
    assert "ro-pw" not in out and "rw-pw" not in out


def test_quiesce_without_tools_says_so_and_logs_the_failure(
    vc: FakeVCenter, tmp_path: Path
) -> None:
    fault = vim.fault.ToolsUnavailable(msg="tools")
    with patch("lab_snapshot.executor.WaitForTask", side_effect=fault):
        code, out = run("create", "vm1", "x", "--quiesce", "--no-dry-run", "--yes")
    assert code == 1
    assert "VMware Tools not running" in out
    (record,) = logs(tmp_path)
    assert record["outcome"] == "failed" and "Tools" in record["error"]


@pytest.mark.parametrize("error", [vim.fault.TaskInProgress(msg="busy"), OSError("reset")])
def test_partial_prune_logs_what_was_removed(
    vc: FakeVCenter, tmp_path: Path, error: Exception
) -> None:
    with patch("lab_snapshot.executor.WaitForTask", side_effect=[None, error]):
        code, out = run("prune", "vm1", "--keep", "0", "--no-dry-run", "--yes")
    assert code == 1, out
    (record,) = logs(tmp_path)
    assert record["outcome"] == "failed"
    assert record["snapshots"] == ["C"] and record["removed"] == 1


def test_run_log_has_utc_timestamp_and_outcome(vc: FakeVCenter, tmp_path: Path) -> None:
    run("create", "vm1", "x", "--no-dry-run", "--yes")
    (record,) = logs(tmp_path)
    assert record["outcome"] == "success"
    offset = datetime.fromisoformat(record["timestamp"]).utcoffset()
    assert offset is not None and offset.total_seconds() == 0


def test_run_logs_in_the_same_second_are_both_kept(tmp_path: Path) -> None:
    for n in range(20):
        write_run_log(tmp_path, {"operation": "create", "n": n})
    assert len(list(tmp_path.glob("*.json"))) == 20


def test_list_several_vms(vc: FakeVCenter) -> None:
    code, out = run("list", "vm1", "vm2")
    assert code == 0, out
    assert "vm1" in out and "vm2" in out and "old" in out


def test_create_several_vms_once_each(vc: FakeVCenter, tmp_path: Path) -> None:
    code, out = run("create", "vm1", "vm2", "vm1", "pre", "--no-dry-run", "--yes")
    assert code == 0, out
    assert vc.created == [("rw", "vm1"), ("rw", "vm2")]
    assert [r["vm"] for r in logs(tmp_path)] == ["vm1", "vm2"]


def test_prune_several_vms(vc: FakeVCenter, tmp_path: Path) -> None:
    code, out = run("prune", "vm1", "vm2", "--days", "15", "--no-dry-run", "--yes")
    assert code == 0, out
    assert [(vm, name) for _, vm, name, _ in vc.removed] == [
        ("vm1", "B"), ("vm1", "A"), ("vm2", "old"),
    ]
    assert [r["removed"] for r in logs(tmp_path)] == [2, 1]


@pytest.mark.parametrize(
    "args", [("create", "vm1", "nope", "pre"), ("prune", "vm1", "nope", "--keep", "0")]
)
def test_one_unknown_vm_stops_everything(vc: FakeVCenter, args: tuple[str, ...]) -> None:
    code, _ = run(*args, "--no-dry-run", "--yes")
    assert code == 1
    assert vc.created == [] and vc.removed == []


def test_python_dash_m() -> None:
    result = subprocess.run(  # noqa: S603 - fixed arguments
        [sys.executable, "-m", "lab_snapshot", "--help"], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert "prune" in result.stdout


@pytest.mark.parametrize("thumbprint", ["", "AA"])  # neither SSL option, then both
def test_bad_ssl_config_prints_no_password(
    monkeypatch: pytest.MonkeyPatch, thumbprint: str
) -> None:
    monkeypatch.setenv("LABSNAP_SSL_THUMBPRINT", thumbprint)
    if thumbprint:
        monkeypatch.setenv("LABSNAP_SSL_CA_BUNDLE", "/nonexistent.pem")
    result = runner.invoke(app, ["list", "vm1"])
    assert result.exit_code == 1 and isinstance(result.exception, SystemExit)
    assert "SSL" in result.output
    assert "ro-pw" not in result.output and "rw-pw" not in result.output


@pytest.mark.parametrize(
    "args", [("create", "vm1", "x"), ("prune", "vm1", "--keep", "0")]
)
@pytest.mark.parametrize("answer", ["n\n", "\n", ""])
def test_declining_the_prompt_opens_no_rw_session(
    vc: FakeVCenter, tmp_path: Path, args: tuple[str, ...], answer: str
) -> None:
    result = runner.invoke(app, [*args, "--no-dry-run"], input=answer)
    assert result.exit_code != 0
    assert vc.opened == ["ro"]
    assert vc.created == [] and vc.removed == [] and not (tmp_path / "logs").exists()


@pytest.mark.parametrize(
    ("args", "reason"),
    [(("--days", "15"), "older than 15 days"), (("--keep", "1"), "not among the 1 newest")],
)
def test_prune_preview_reason_and_prompt_range(
    vc: FakeVCenter, args: tuple[str, str], reason: str
) -> None:
    result = runner.invoke(app, ["prune", "vm1", *args, "--no-dry-run"], input="n\n")
    assert result.output.count(reason) == 2
    prompt = result.output.split("Proceed with")[1]
    assert "oldest 'A'" in prompt and "newest 'B'" in prompt
