"""Regression cases: kept snapshots, run-log failures, interrupts, pinning, tracebacks."""

from __future__ import annotations

import hashlib
import http.client
import json
import shutil
import ssl
import subprocess
import threading
from collections.abc import Generator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from lab_snapshot.cli import app
from lab_snapshot.session import ThumbprintError, pinned_context
from tests.fakes import ENV, FakeVCenter, Spec

runner = CliRunner()
CHAIN: list[Spec] = [("A", 30, [("B", 20, [("C", 10, [])])])]


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("LABSNAP_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.chdir(tmp_path)


@pytest.fixture()
def vc() -> Generator[FakeVCenter]:
    fake = FakeVCenter({"vm1": CHAIN, "vm2": [("old", 40, []), ("keep", 1, [])]})
    with (
        patch("lab_snapshot.cli.vcenter_session", fake.session),
        patch("lab_snapshot.executor.WaitForTask"),
    ):
        yield fake


def run(*args: str) -> tuple[int, str]:
    result = runner.invoke(app, list(args))
    return result.exit_code, result.output


def logs(tmp_path: Path) -> list[dict[str, Any]]:
    return [json.loads(p.read_text()) for p in (tmp_path / "logs").glob("*.json")]


PRUNE = ("prune", "vm1", "--keep", "1", "--no-dry-run", "--yes")


def test_kept_snapshot_gone_after_preview_removes_nothing(vc: FakeVCenter) -> None:
    def session(config: Any, role: Any) -> Any:
        if role.value == "rw":
            vc.vms["vm1"] = [("A", 30, [("B", 20, [])])]  # C, the kept one, is gone
        return vc.session(config, role)

    with patch("lab_snapshot.cli.vcenter_session", session):
        code, out = run(*PRUNE)
    assert code == 1 and "'C'" in out
    assert vc.removed == []


def test_later_vm_is_read_again_before_its_own_removals(vc: FakeVCenter) -> None:
    def wait(_task: object) -> None:
        vc.vms["vm2"] = [("old", 40, [])]  # vm2's kept snapshot vanishes mid-run

    with patch("lab_snapshot.executor.WaitForTask", wait):
        code, out = run("prune", "vm1", "vm2", "--keep", "1", "--no-dry-run", "--yes")
    assert code == 1, out
    assert {vm for _, vm, _, _ in vc.removed} == {"vm1"}


def test_equal_times_keep_the_child() -> None:
    from lab_snapshot.prune_planner import build_prune_plan
    from tests.conftest import make_snapshot

    child = make_snapshot("child", 5, depth=1)
    parent = make_snapshot("parent", 5, children=[child])
    child.create_time = parent.create_time
    plan = build_prune_plan([parent, child], keep=1, vm_name="v")
    assert [e.snapshot.name for e in plan.to_remove] == ["parent"]


@pytest.mark.parametrize("args", [PRUNE, ("create", "vm1", "x", "--no-dry-run", "--yes")])
def test_unwritable_log_dir_changes_nothing(
    vc: FakeVCenter, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, args: tuple[str, ...]
) -> None:
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("LABSNAP_LOG_DIR", str(tmp_path / "file" / "logs"))
    code, out = run(*args)
    assert code == 1 and "nothing was changed" in out
    assert vc.removed == [] and vc.created == [] and vc.opened == ["ro"]


def test_log_write_failure_after_removal_prints_the_record(vc: FakeVCenter) -> None:
    with patch("lab_snapshot.cli.write_run_log", side_effect=OSError("disk full")):
        code, out = run(*PRUNE)
    assert code == 0, out
    assert "run-log not written" in out and '"snapshots": ["B", "A"]' in out


@pytest.mark.parametrize(
    ("args", "removed", "in_flight"),
    [(PRUNE, ["B"], "A"), (("create", "vm1", "x", "--no-dry-run", "--yes"), None, "x-")],
)
def test_interrupt_is_logged(
    vc: FakeVCenter, tmp_path: Path, args: tuple[str, ...], removed: list[str] | None,
    in_flight: str,
) -> None:
    waits: list[BaseException | None] = [KeyboardInterrupt()]
    if removed:
        waits.insert(0, None)
    with patch("lab_snapshot.executor.WaitForTask", side_effect=waits):
        code, _ = run(*args)
    assert code != 0
    (record,) = logs(tmp_path)
    assert record["outcome"] == "interrupted" and record["in_flight"].startswith(in_flight)
    assert record.get("snapshots") == removed


@pytest.mark.parametrize(
    "error",
    [Exception("is down or is not a VIM server"), UnicodeError("label empty or too long")],
)
def test_odd_library_errors_are_one_line(error: Exception) -> None:
    with patch("lab_snapshot.cli.vcenter_session", side_effect=error):
        code, out = run("list", "vm1")
    assert code == 1 and out.startswith("Error: ") and len(out.strip().splitlines()) == 1


def test_huge_days_is_a_usage_error() -> None:
    code, _ = run("prune", "vm1", "--days", "800000")
    assert code == 2


def test_tracebacks_never_show_locals() -> None:
    assert app.pretty_exceptions_show_locals is False


class _Ok(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        self.send_response(200)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        pass


class _Server(HTTPServer):
    def handle_error(self, request: Any, client_address: Any) -> None:
        pass  # a refused handshake is the point of the test


def _serve(directory: Path) -> tuple[HTTPServer, str]:
    directory.mkdir()
    key, cert = directory / "k.pem", directory / "c.pem"
    openssl = shutil.which("openssl")
    assert openssl
    subprocess.run(  # noqa: S603 - fixed arguments
        [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=vcenter.example.invalid", "-keyout", str(key), "-out", str(cert)],
        check=True, capture_output=True,
    )
    server = _Server(("127.0.0.1", 0), _Ok)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    der = ssl.PEM_cert_to_DER_cert(cert.read_text())
    return server, hashlib.sha1(der).hexdigest()  # noqa: S324 - the pin format


def test_pinned_context_trusts_only_the_pinned_certificate(tmp_path: Path) -> None:
    good, thumb = _serve(tmp_path / "good")
    other, _ = _serve(tmp_path / "other")
    colons = ":".join(thumb[i : i + 2] for i in range(0, 40, 2)).upper()
    context = pinned_context("127.0.0.1", good.server_port, colons)

    def get(port: int) -> int:
        conn = http.client.HTTPSConnection("127.0.0.1", port, context=context, timeout=5)
        conn.request("GET", "/")
        return conn.getresponse().status

    try:
        assert get(good.server_port) == 200
        with pytest.raises(ssl.SSLCertVerificationError):
            get(other.server_port)
        for wrong in ("00" * 20, "AA", ""):
            with pytest.raises(ThumbprintError):
                pinned_context("127.0.0.1", good.server_port, wrong)
    finally:
        good.shutdown()
        other.shutdown()


@pytest.mark.parametrize("error", [Exception("server sent HTML"), ValueError("no element found")])
def test_garbled_reply_mid_prune_is_logged(
    vc: FakeVCenter, tmp_path: Path, error: Exception
) -> None:
    with patch("lab_snapshot.executor.WaitForTask", side_effect=[None, error]):
        code, out = run(*PRUNE)
    assert code == 1 and "RemoveSnapshot_Task failed for 'A'" in out
    (record,) = logs(tmp_path)
    assert record["outcome"] == "failed" and record["snapshots"] == ["B"]
