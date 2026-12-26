"""Tests for vcenter_session context manager.

All tests mock SmartConnect and Disconnect -- no live vCenter is touched.
Tests verify:
  - RO / RW credential selection
  - CA-bundle path: ssl.create_default_context called with correct cafile
  - Thumbprint path: SmartConnect gets the pinned context, never thumbprint=
  - Disconnect always called (success and exception paths)
  - Exception propagates to caller
"""

from __future__ import annotations

import socket
import ssl
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

from lab_snapshot.session import SessionRole, vcenter_session


def _make_config(
    *,
    ssl_ca_bundle: Path | None = None,
    ssl_thumbprint: str | None = None,
) -> MagicMock:
    """Build a minimal config mock for session tests."""
    cfg = MagicMock()
    cfg.host = "vcenter.example.com"
    cfg.port = 443
    cfg.ro_user = "ro@vsphere.local"
    cfg.ro_pass = MagicMock()
    cfg.ro_pass.get_secret_value.return_value = "ro-pw"
    cfg.rw_user = "rw@vsphere.local"
    cfg.rw_pass = MagicMock()
    cfg.rw_pass.get_secret_value.return_value = "rw-pw"
    cfg.ssl_ca_bundle = ssl_ca_bundle
    cfg.ssl_thumbprint = ssl_thumbprint
    return cfg


# ---------------------------------------------------------------------------
# Credential selection
# ---------------------------------------------------------------------------


def test_ro_session_uses_ro_credentials() -> None:
    """RO session uses ro_user and ro_pass."""
    cfg = _make_config(ssl_ca_bundle=Path("/fake/ca.pem"))

    fake_si = MagicMock()
    with (
        patch("lab_snapshot.session.SmartConnect", return_value=fake_si) as mock_connect,
        patch("lab_snapshot.session.Disconnect"),
        patch("lab_snapshot.session.ssl") as mock_ssl,
    ):
        mock_ssl.create_default_context.return_value = MagicMock()
        with vcenter_session(cfg, SessionRole.RO) as si:
            assert si is fake_si

        # Verify RO credentials were used
        connect_kwargs = mock_connect.call_args.kwargs
        assert connect_kwargs["user"] == "ro@vsphere.local"
        assert connect_kwargs["pwd"] == "ro-pw"


def test_rw_session_uses_rw_credentials() -> None:
    """RW session uses rw_user and rw_pass."""
    cfg = _make_config(ssl_ca_bundle=Path("/fake/ca.pem"))

    fake_si = MagicMock()
    with (
        patch("lab_snapshot.session.SmartConnect", return_value=fake_si) as mock_connect,
        patch("lab_snapshot.session.Disconnect"),
        patch("lab_snapshot.session.ssl") as mock_ssl,
    ):
        mock_ssl.create_default_context.return_value = MagicMock()
        with vcenter_session(cfg, SessionRole.RW) as si:
            assert si is fake_si

        connect_kwargs = mock_connect.call_args.kwargs
        assert connect_kwargs["user"] == "rw@vsphere.local"
        assert connect_kwargs["pwd"] == "rw-pw"


# ---------------------------------------------------------------------------
# SSL path: CA bundle
# ---------------------------------------------------------------------------


def test_ca_bundle_path_uses_ssl_context() -> None:
    """CA bundle path: ssl.create_default_context called with correct cafile."""
    ca_path = Path("/fake/ca.pem")
    cfg = _make_config(ssl_ca_bundle=ca_path)

    fake_si = MagicMock()
    fake_ssl_ctx = MagicMock()
    with (
        patch("lab_snapshot.session.SmartConnect", return_value=fake_si) as mock_connect,
        patch("lab_snapshot.session.Disconnect"),
        patch("lab_snapshot.session.ssl") as mock_ssl,
    ):
        mock_ssl.create_default_context.return_value = fake_ssl_ctx
        with vcenter_session(cfg, SessionRole.RO):
            pass

        # ssl.create_default_context must be called with cafile=str(ca_path)
        mock_ssl.create_default_context.assert_called_once_with(cafile=str(ca_path))

        # SmartConnect must receive sslContext (not thumbprint)
        connect_kwargs = mock_connect.call_args.kwargs
        assert connect_kwargs["sslContext"] is fake_ssl_ctx
        assert "thumbprint" not in connect_kwargs or connect_kwargs.get("thumbprint") is None


# ---------------------------------------------------------------------------
# SSL path: thumbprint
# ---------------------------------------------------------------------------


def test_thumbprint_path_uses_pinned_context() -> None:
    """Thumbprint path: SmartConnect gets the pinned context, never thumbprint=."""
    cfg = _make_config(ssl_thumbprint="AA:BB:CC:DD:EE")

    fake_si = MagicMock()
    with (
        patch("lab_snapshot.session.pinned_context") as mock_pin,
        patch("lab_snapshot.session.SmartConnect", return_value=fake_si) as mock_connect,
        patch("lab_snapshot.session.Disconnect"),
    ):
        with vcenter_session(cfg, SessionRole.RO):
            pass

        connect_kwargs = mock_connect.call_args.kwargs
        assert "thumbprint" not in connect_kwargs
        assert connect_kwargs["sslContext"] is mock_pin.return_value
        mock_pin.assert_called_once_with(cfg.host, cfg.port, "AA:BB:CC:DD:EE")



# ---------------------------------------------------------------------------
# Disconnect on success
# ---------------------------------------------------------------------------


def test_disconnect_called_on_success() -> None:
    """Disconnect is called after the context manager exits normally."""
    cfg = _make_config(ssl_ca_bundle=Path("/fake/ca.pem"))
    fake_si = MagicMock()

    with (
        patch("lab_snapshot.session.SmartConnect", return_value=fake_si),
        patch("lab_snapshot.session.Disconnect") as mock_disconnect,
        patch("lab_snapshot.session.ssl") as mock_ssl,
    ):
        mock_ssl.create_default_context.return_value = MagicMock()
        with vcenter_session(cfg, SessionRole.RO):
            pass

        mock_disconnect.assert_called_once_with(fake_si)


# ---------------------------------------------------------------------------
# Disconnect on exception
# ---------------------------------------------------------------------------


def test_disconnect_called_on_exception() -> None:
    """Disconnect is called even when an exception is raised inside the context."""
    cfg = _make_config(ssl_ca_bundle=Path("/fake/ca.pem"))
    fake_si = MagicMock()

    with (
        patch("lab_snapshot.session.SmartConnect", return_value=fake_si),
        patch("lab_snapshot.session.Disconnect") as mock_disconnect,
        patch("lab_snapshot.session.ssl") as mock_ssl,
    ):
        mock_ssl.create_default_context.return_value = MagicMock()
        with pytest.raises(RuntimeError, match="test error"):
            with vcenter_session(cfg, SessionRole.RO):
                raise RuntimeError("test error")

        mock_disconnect.assert_called_once_with(fake_si)


def test_exception_propagates_from_smart_connect() -> None:
    """socket.error from SmartConnect propagates to the caller."""
    cfg = _make_config(ssl_ca_bundle=Path("/fake/ca.pem"))

    with (
        patch("lab_snapshot.session.SmartConnect", side_effect=OSError("unreachable")),
        patch("lab_snapshot.session.Disconnect") as mock_disconnect,
        patch("lab_snapshot.session.ssl") as mock_ssl,
    ):
        mock_ssl.create_default_context.return_value = MagicMock()
        with pytest.raises(socket.error, match="unreachable"):
            with vcenter_session(cfg, SessionRole.RO):
                pass  # should not be reached

        # Disconnect must NOT be called if SmartConnect failed (si is None)
        mock_disconnect.assert_not_called()


def test_ssl_error_propagates() -> None:
    """ssl.SSLError from SmartConnect propagates to the caller."""
    cfg = _make_config(ssl_ca_bundle=Path("/fake/ca.pem"))

    with (
        patch(
            "lab_snapshot.session.SmartConnect",
            side_effect=ssl.SSLError("cert verify failed"),
        ),
        patch("lab_snapshot.session.Disconnect") as mock_disconnect,
        patch("lab_snapshot.session.ssl") as mock_ssl,
    ):
        mock_ssl.create_default_context.return_value = MagicMock()
        mock_ssl.SSLError = ssl.SSLError  # restore the real exception type on the mock
        with pytest.raises(ssl.SSLError):
            with vcenter_session(cfg, SessionRole.RO):
                pass

        mock_disconnect.assert_not_called()


# ---------------------------------------------------------------------------
# Host / port passed through
# ---------------------------------------------------------------------------


def test_host_and_port_passed_to_smart_connect() -> None:
    """SmartConnect receives host and port from config."""
    cfg = _make_config(ssl_ca_bundle=Path("/fake/ca.pem"))
    fake_si = MagicMock()

    with (
        patch("lab_snapshot.session.SmartConnect", return_value=fake_si) as mock_connect,
        patch("lab_snapshot.session.Disconnect"),
        patch("lab_snapshot.session.ssl") as mock_ssl,
    ):
        mock_ssl.create_default_context.return_value = MagicMock()
        with vcenter_session(cfg, SessionRole.RO):
            pass

        connect_kwargs = mock_connect.call_args.kwargs
        assert connect_kwargs["host"] == "vcenter.example.com"
        assert connect_kwargs["port"] == 443


_ = call  # suppress unused import warning
