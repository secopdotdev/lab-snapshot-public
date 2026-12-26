"""vCenter session context manager.

Wraps SmartConnect + Disconnect with proper SSL handling and guaranteed
cleanup. Supports CA-bundle verification (recommended) and SHA-1 thumbprint
pinning.

SmartConnectNoSSL is prohibited; ssl._create_unverified_context is prohibited.
Exactly one SSL option (ssl_ca_bundle XOR ssl_thumbprint) must be configured,
enforced by LabSnapConfig.model_validator before this module is called.

Credential selection:
  SessionRole.RO -> config.ro_user / config.ro_pass  (used for STAGE / list)
  SessionRole.RW -> config.rw_user / config.rw_pass  (used for SUBMIT only)

The RW session is opened only after the user confirms. The context manager
guarantees Disconnect() even on exception.
"""

from __future__ import annotations

import hashlib
import ssl
from collections.abc import Generator
from contextlib import contextmanager
from enum import Enum
from typing import TYPE_CHECKING, Any

from pyVim.connect import Disconnect, SmartConnect  # pyright: ignore[reportUnknownVariableType]

if TYPE_CHECKING:
    from lab_snapshot.config import LabSnapConfig


_PIN_HASHES = {40: "sha1", 64: "sha256", 128: "sha512"}


class ThumbprintError(Exception):
    """The server's certificate does not match the configured thumbprint."""


def pinned_context(host: str, port: int, thumbprint: str) -> ssl.SSLContext:
    """A context that trusts only the certificate matching ``thumbprint``.

    pyVmomi's own ``thumbprint=`` is not used: it fails on a self-signed server
    before it compares the pin, and it does not verify at all on loopback hosts.
    """
    wanted = thumbprint.replace(":", "").strip().lower()
    algorithm = _PIN_HASHES.get(len(wanted))
    if algorithm is None:
        raise ThumbprintError(
            "LABSNAP_SSL_THUMBPRINT must be a SHA-1, SHA-256 or SHA-512 fingerprint"
        )
    pem = ssl.get_server_certificate((host, port), timeout=30)
    actual = hashlib.new(algorithm, ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
    if actual != wanted:
        raise ThumbprintError(f"server certificate thumbprint is {actual}, not {wanted}")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False  # the exact certificate is the identity
    context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    context.load_verify_locations(cadata=pem)
    return context


class SessionRole(Enum):
    """Which credential set to use for a vCenter session."""

    RO = "ro"   # Read-Only -- STAGE and list operations
    RW = "rw"   # Read-Write -- SUBMIT operations (post-confirm only)


@contextmanager
def vcenter_session(config: LabSnapConfig, role: SessionRole) -> Generator[Any]:
    """Open a vCenter session and yield the ServiceInstance.

    Selects credentials based on ``role``.  SSL is configured from
    ``config.ssl_ca_bundle`` (CA-bundle path) or ``config.ssl_thumbprint``
    (SHA-1 thumbprint pinning).  ``Disconnect()`` is called in a finally
    block, guaranteeing cleanup even on exception.

    Usage::

        with vcenter_session(cfg, SessionRole.RO) as si:
            content = si.RetrieveContent()

    Args:
        config: Validated ``LabSnapConfig`` instance.
        role:   ``SessionRole.RO`` or ``SessionRole.RW``.

    Yields:
        pyVmomi ``vim.ServiceInstance``.

    Raises:
        Any exception from ``SmartConnect`` propagates to the caller.
        ``Disconnect()`` is NOT called if ``SmartConnect`` itself raises
        (no session was established).
    """
    # Select credentials based on role
    if role is SessionRole.RO:
        user = config.ro_user
        pwd = config.ro_pass.get_secret_value()
    else:
        user = config.rw_user
        pwd = config.rw_pass.get_secret_value()

    # Build connect kwargs -- exactly one SSL path is set (enforced by config)
    connect_kwargs: dict[str, Any] = {
        "host": config.host,
        "port": config.port,
        "user": user,
        "pwd": pwd,
    }

    if config.ssl_ca_bundle is not None:
        # Option A: CA-bundle -- recommended for self-signed vCenter CAs
        ssl_ctx = ssl.create_default_context(cafile=str(config.ssl_ca_bundle))
    else:
        # Option B: pin one certificate (config guarantees the thumbprint is set)
        ssl_ctx = pinned_context(config.host, config.port, config.ssl_thumbprint or "")
    connect_kwargs["sslContext"] = ssl_ctx

    # SmartConnect raises on failure; si is None until it succeeds
    si = SmartConnect(**connect_kwargs)
    try:
        yield si
    finally:
        Disconnect(si)
