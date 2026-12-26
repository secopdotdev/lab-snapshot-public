"""Tests for LabSnapConfig (Pydantic v2 BaseSettings)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from lab_snapshot.config import LabSnapConfig


def test_valid_config_with_ca_bundle(monkeypatch: pytest.MonkeyPatch) -> None:
    """Config loads successfully when only ssl_ca_bundle is set."""
    monkeypatch.setenv("LABSNAP_HOST", "vcenter.example.com")
    monkeypatch.setenv("LABSNAP_PORT", "443")
    monkeypatch.setenv("LABSNAP_RO_USER", "ro@vsphere.local")
    monkeypatch.setenv("LABSNAP_RO_PASS", "ro-secret")
    monkeypatch.setenv("LABSNAP_RW_USER", "rw@vsphere.local")
    monkeypatch.setenv("LABSNAP_RW_PASS", "rw-secret")
    monkeypatch.setenv("LABSNAP_SSL_CA_BUNDLE", "/path/to/ca.pem")
    monkeypatch.setenv("LABSNAP_LOG_DIR", "./logs")
    monkeypatch.delenv("LABSNAP_SSL_THUMBPRINT", raising=False)

    cfg = LabSnapConfig(_env_file=None)  # type: ignore[call-arg]
    assert cfg.host == "vcenter.example.com"
    assert cfg.port == 443
    assert cfg.ssl_ca_bundle == Path("/path/to/ca.pem")
    assert cfg.ssl_thumbprint is None
    assert cfg.ro_pass.get_secret_value() == "ro-secret"
    assert cfg.rw_pass.get_secret_value() == "rw-secret"


def test_valid_config_with_thumbprint(monkeypatch: pytest.MonkeyPatch) -> None:
    """Config loads successfully when only ssl_thumbprint is set."""
    monkeypatch.setenv("LABSNAP_HOST", "vcenter.example.com")
    monkeypatch.setenv("LABSNAP_PORT", "443")
    monkeypatch.setenv("LABSNAP_RO_USER", "ro@vsphere.local")
    monkeypatch.setenv("LABSNAP_RO_PASS", "ro-secret")
    monkeypatch.setenv("LABSNAP_RW_USER", "rw@vsphere.local")
    monkeypatch.setenv("LABSNAP_RW_PASS", "rw-secret")
    monkeypatch.setenv("LABSNAP_SSL_THUMBPRINT", "AA:BB:CC:DD:EE")
    monkeypatch.setenv("LABSNAP_LOG_DIR", "./logs")
    monkeypatch.delenv("LABSNAP_SSL_CA_BUNDLE", raising=False)

    cfg = LabSnapConfig(_env_file=None)  # type: ignore[call-arg]
    assert cfg.ssl_thumbprint == "AA:BB:CC:DD:EE"
    assert cfg.ssl_ca_bundle is None


def test_both_ssl_options_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """Config rejects configs where both SSL options are set."""
    monkeypatch.setenv("LABSNAP_HOST", "vcenter.example.com")
    monkeypatch.setenv("LABSNAP_PORT", "443")
    monkeypatch.setenv("LABSNAP_RO_USER", "ro@vsphere.local")
    monkeypatch.setenv("LABSNAP_RO_PASS", "ro-secret")
    monkeypatch.setenv("LABSNAP_RW_USER", "rw@vsphere.local")
    monkeypatch.setenv("LABSNAP_RW_PASS", "rw-secret")
    monkeypatch.setenv("LABSNAP_SSL_CA_BUNDLE", "/path/to/ca.pem")
    monkeypatch.setenv("LABSNAP_SSL_THUMBPRINT", "AA:BB:CC:DD:EE")
    monkeypatch.setenv("LABSNAP_LOG_DIR", "./logs")

    with pytest.raises(ValidationError, match="(?i)exactly one|ssl_ca_bundle|ssl_thumbprint"):
        LabSnapConfig(_env_file=None)  # type: ignore[call-arg]


def test_neither_ssl_option_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """Config rejects configs where neither SSL option is set."""
    monkeypatch.setenv("LABSNAP_HOST", "vcenter.example.com")
    monkeypatch.setenv("LABSNAP_PORT", "443")
    monkeypatch.setenv("LABSNAP_RO_USER", "ro@vsphere.local")
    monkeypatch.setenv("LABSNAP_RO_PASS", "ro-secret")
    monkeypatch.setenv("LABSNAP_RW_USER", "rw@vsphere.local")
    monkeypatch.setenv("LABSNAP_RW_PASS", "rw-secret")
    monkeypatch.setenv("LABSNAP_LOG_DIR", "./logs")
    monkeypatch.delenv("LABSNAP_SSL_CA_BUNDLE", raising=False)
    monkeypatch.delenv("LABSNAP_SSL_THUMBPRINT", raising=False)

    with pytest.raises(ValidationError, match="(?i)exactly one|ssl_ca_bundle|ssl_thumbprint"):
        LabSnapConfig(_env_file=None)  # type: ignore[call-arg]


def test_missing_host_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """Config rejects configs missing required LABSNAP_HOST."""
    monkeypatch.setenv("LABSNAP_PORT", "443")
    monkeypatch.setenv("LABSNAP_RO_USER", "ro@vsphere.local")
    monkeypatch.setenv("LABSNAP_RO_PASS", "ro-secret")
    monkeypatch.setenv("LABSNAP_RW_USER", "rw@vsphere.local")
    monkeypatch.setenv("LABSNAP_RW_PASS", "rw-secret")
    monkeypatch.setenv("LABSNAP_SSL_CA_BUNDLE", "/path/to/ca.pem")
    monkeypatch.setenv("LABSNAP_LOG_DIR", "./logs")
    monkeypatch.delenv("LABSNAP_HOST", raising=False)
    monkeypatch.delenv("LABSNAP_SSL_THUMBPRINT", raising=False)

    with pytest.raises(ValidationError):
        LabSnapConfig(_env_file=None)  # type: ignore[call-arg]


def test_secret_str_not_leaked_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    """SecretStr fields do not expose password values in repr."""
    monkeypatch.setenv("LABSNAP_HOST", "vcenter.example.com")
    monkeypatch.setenv("LABSNAP_PORT", "443")
    monkeypatch.setenv("LABSNAP_RO_USER", "ro@vsphere.local")
    monkeypatch.setenv("LABSNAP_RO_PASS", "super-secret-password")
    monkeypatch.setenv("LABSNAP_RW_USER", "rw@vsphere.local")
    monkeypatch.setenv("LABSNAP_RW_PASS", "another-secret")
    monkeypatch.setenv("LABSNAP_SSL_CA_BUNDLE", "/path/to/ca.pem")
    monkeypatch.setenv("LABSNAP_LOG_DIR", "./logs")
    monkeypatch.delenv("LABSNAP_SSL_THUMBPRINT", raising=False)

    cfg = LabSnapConfig(_env_file=None)  # type: ignore[call-arg]
    repr_str = repr(cfg)
    assert "super-secret-password" not in repr_str
    assert "another-secret" not in repr_str


def test_default_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """Port defaults to 443 when not set."""
    monkeypatch.setenv("LABSNAP_HOST", "vcenter.example.com")
    monkeypatch.setenv("LABSNAP_RO_USER", "ro@vsphere.local")
    monkeypatch.setenv("LABSNAP_RO_PASS", "ro-secret")
    monkeypatch.setenv("LABSNAP_RW_USER", "rw@vsphere.local")
    monkeypatch.setenv("LABSNAP_RW_PASS", "rw-secret")
    monkeypatch.setenv("LABSNAP_SSL_CA_BUNDLE", "/path/to/ca.pem")
    monkeypatch.setenv("LABSNAP_LOG_DIR", "./logs")
    monkeypatch.delenv("LABSNAP_PORT", raising=False)
    monkeypatch.delenv("LABSNAP_SSL_THUMBPRINT", raising=False)

    cfg = LabSnapConfig(_env_file=None)  # type: ignore[call-arg]
    assert cfg.port == 443
