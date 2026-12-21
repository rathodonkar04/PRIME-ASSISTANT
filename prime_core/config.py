"""Configuration and per-device authentication for PRIME Core."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hmac
import json
import os
from pathlib import Path
import re
import secrets
from typing import Any


CONFIG_SCHEMA_VERSION = 1
DEFAULT_BIND = "127.0.0.1"
DEFAULT_PORT = 8770
DEFAULT_DEVICE_ID = "prime-laptop"
DEFAULT_MAX_BODY_BYTES = 16 * 1024
DEVICE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
LOOPBACK_HOSTS = frozenset({"127.0.0.1"})


@dataclass(frozen=True)
class DeviceCredential:
    """One explicitly registered PRIME client device."""

    device_id: str
    token: str
    enabled: bool = True


@dataclass(frozen=True)
class CoreConfig:
    """Validated immutable server configuration."""

    config_path: Path
    project_root: Path
    bind: str
    port: int
    max_body_bytes: int
    audit_path: Path
    devices: dict[str, DeviceCredential]

    @property
    def service_url(self) -> str:
        return f"http://{self.bind}:{self.port}"

    def authenticate(self, device_id: str, token: str) -> bool:
        credential = self.devices.get(device_id)

        if credential is None or not credential.enabled:
            return False

        return hmac.compare_digest(credential.token, token)

    def credential_for(self, device_id: str) -> DeviceCredential:
        try:
            credential = self.devices[device_id]
        except KeyError as error:
            raise KeyError(f"Unknown PRIME device: {device_id}") from error

        if not credential.enabled:
            raise ValueError(f"PRIME device is disabled: {device_id}")

        return credential


def default_config_path(project_root: Path) -> Path:
    return project_root / "data" / "prime_core" / "config.json"


def _validate_device_id(device_id: str) -> str:
    normalized = device_id.strip().casefold()

    if DEVICE_ID_PATTERN.fullmatch(normalized) is None:
        raise ValueError(
            "Device IDs must contain only lowercase letters, numbers, "
            "underscores or hyphens and be at most 64 characters."
        )

    return normalized


def _resolve_inside_project(project_root: Path, value: str) -> Path:
    candidate = Path(value)

    if not candidate.is_absolute():
        candidate = project_root / candidate

    resolved = candidate.resolve()

    try:
        resolved.relative_to(project_root)
    except ValueError as error:
        raise ValueError(
            "PRIME Core data paths must remain inside the project directory."
        ) from error

    return resolved


def load_core_config(path: str | Path, project_root: str | Path) -> CoreConfig:
    """Load and strictly validate a PRIME Core configuration file."""

    config_path = Path(path).resolve()
    root = Path(project_root).resolve()

    if not config_path.is_file():
        raise FileNotFoundError(
            f"PRIME Core configuration is missing: {config_path}"
        )

    document = json.loads(config_path.read_text(encoding="utf-8"))

    if not isinstance(document, dict):
        raise ValueError("PRIME Core configuration must be a JSON object.")

    if document.get("schema_version") != CONFIG_SCHEMA_VERSION:
        raise ValueError("Unsupported PRIME Core configuration schema.")

    bind = str(document.get("bind", "")).strip()

    if bind not in LOOPBACK_HOSTS:
        raise ValueError(
            "PRIME Core v1 is intentionally restricted to loopback."
        )

    port = document.get("port")

    if not isinstance(port, int) or not 1 <= port <= 65_535:
        raise ValueError("PRIME Core port must be between 1 and 65535.")

    max_body_bytes = document.get("max_body_bytes")

    if (
        not isinstance(max_body_bytes, int)
        or not 1024 <= max_body_bytes <= 1024 * 1024
    ):
        raise ValueError("max_body_bytes must be between 1 KiB and 1 MiB.")

    audit_value = document.get("audit_path")

    if not isinstance(audit_value, str) or not audit_value.strip():
        raise ValueError("audit_path must be a non-empty string.")

    raw_devices = document.get("devices")

    if not isinstance(raw_devices, dict) or not raw_devices:
        raise ValueError("At least one PRIME device must be registered.")

    devices: dict[str, DeviceCredential] = {}

    for raw_device_id, raw_credential in raw_devices.items():
        device_id = _validate_device_id(str(raw_device_id))

        if device_id != raw_device_id:
            raise ValueError(f"Device ID is not canonical: {raw_device_id}")

        if not isinstance(raw_credential, dict):
            raise ValueError(f"Invalid credential for device: {device_id}")

        token = raw_credential.get("token")
        enabled = raw_credential.get("enabled", True)

        if not isinstance(token, str) or len(token) < 32:
            raise ValueError(
                f"Authentication token is too short for device: {device_id}"
            )

        if not isinstance(enabled, bool):
            raise ValueError(f"enabled must be boolean for device: {device_id}")

        devices[device_id] = DeviceCredential(
            device_id=device_id,
            token=token,
            enabled=enabled,
        )

    return CoreConfig(
        config_path=config_path,
        project_root=root,
        bind=bind,
        port=port,
        max_body_bytes=max_body_bytes,
        audit_path=_resolve_inside_project(root, audit_value),
        devices=devices,
    )


def create_default_config(path: str | Path, project_root: str | Path) -> Path:
    """Create a new config without ever overwriting an existing secret."""

    config_path = Path(path).resolve()
    root = Path(project_root).resolve()
    config_path.parent.mkdir(parents=True, exist_ok=True)

    if config_path.exists():
        raise FileExistsError(
            f"Refusing to overwrite existing configuration: {config_path}"
        )

    ignore_path = config_path.parent / ".gitignore"

    if not ignore_path.exists():
        ignore_path.write_text(
            "*\n!.gitignore\n",
            encoding="utf-8",
            newline="\n",
        )

    document: dict[str, Any] = {
        "schema_version": CONFIG_SCHEMA_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "bind": DEFAULT_BIND,
        "port": DEFAULT_PORT,
        "max_body_bytes": DEFAULT_MAX_BODY_BYTES,
        "audit_path": "data/prime_core/audit.jsonl",
        "devices": {
            DEFAULT_DEVICE_ID: {
                "token": secrets.token_urlsafe(32),
                "enabled": True,
            }
        },
    }

    temporary_path = config_path.with_suffix(config_path.suffix + ".tmp")

    with temporary_path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())

    try:
        os.chmod(temporary_path, 0o600)
    except OSError:
        pass

    os.replace(temporary_path, config_path)

    try:
        os.chmod(config_path, 0o600)
    except OSError:
        pass

    load_core_config(config_path, root)
    return config_path
