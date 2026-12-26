"""LabSnapConfig -- Pydantic v2 BaseSettings for lab-snapshot."""

from __future__ import annotations

from pathlib import Path

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class LabSnapConfig(BaseSettings):
    """Validated configuration loaded from environment variables or .env file.

    Exactly one of ``ssl_ca_bundle`` or ``ssl_thumbprint`` must be set;
    setting both or neither raises ``ValidationError`` at construction time.
    Password fields use ``SecretStr`` to prevent accidental repr/logging leakage.
    """

    model_config = SettingsConfigDict(
        env_prefix="LABSNAP_",
        env_file=".env",
        env_file_encoding="utf-8",
        # Empty string in env var is treated as not-set for optional fields.
        env_ignore_empty=True,
    )

    # vCenter connection
    host: str
    port: int = 443

    # Read-only account (used for STAGE / list)
    ro_user: str
    ro_pass: SecretStr

    # Read-write account (used for SUBMIT only, after confirmation)
    rw_user: str
    rw_pass: SecretStr

    # SSL -- exactly one of these must be set
    ssl_ca_bundle: Path | None = None
    ssl_thumbprint: str | None = None

    # Run-log output directory
    log_dir: Path = Path("./logs")

    @model_validator(mode="after")
    def _validate_ssl_exactly_one(self) -> LabSnapConfig:
        """Enforce that exactly one SSL option is configured."""
        has_bundle = self.ssl_ca_bundle is not None
        has_thumbprint = self.ssl_thumbprint is not None and self.ssl_thumbprint.strip() != ""

        if has_bundle and has_thumbprint:
            raise ValueError(
                "Exactly one SSL option must be set: "
                "ssl_ca_bundle and ssl_thumbprint cannot both be set. "
                "Unset one of LABSNAP_SSL_CA_BUNDLE or LABSNAP_SSL_THUMBPRINT."
            )
        if not has_bundle and not has_thumbprint:
            raise ValueError(
                "Exactly one SSL option must be set: "
                "set either LABSNAP_SSL_CA_BUNDLE (path to PEM CA bundle) "
                "or LABSNAP_SSL_THUMBPRINT (SHA-1 hex thumbprint). "
                "SmartConnectNoSSL is prohibited."
            )
        return self
