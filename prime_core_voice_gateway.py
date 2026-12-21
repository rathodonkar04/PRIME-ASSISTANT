"""Strict command gateway from PRIME's voice loop to PRIME Core."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
import uuid

from prime_core.client import PrimeCoreClient, PrimeCoreClientError
from prime_core.config import DEFAULT_DEVICE_ID, default_config_path


DEFAULT_CORE_TIMEOUT_SECONDS = 5.0


class PrimeCoreGatewayError(RuntimeError):
    """Raised when command execution cannot be safely confirmed."""


@dataclass(frozen=True)
class PrimeCoreCommandResult:
    """Validated subset of a PRIME Core command response."""

    request_id: str
    device_id: str
    response: str
    intent: str
    permission: str
    handled: bool
    success: bool
    replayed: bool
    duration_ms: float


class PrimeCoreVoiceGateway:
    """Send one transcribed command to the authoritative Core service."""

    def __init__(
        self,
        client: PrimeCoreClient,
        *,
        request_id_factory: Callable[[], str] | None = None,
    ):
        self.client = client
        self.request_id_factory = request_id_factory or (
            lambda: str(uuid.uuid4())
        )
        self.last_result: PrimeCoreCommandResult | None = None

    @classmethod
    def from_project(
        cls,
        project_root: str | Path,
        *,
        device_id: str = DEFAULT_DEVICE_ID,
        timeout: float = DEFAULT_CORE_TIMEOUT_SECONDS,
    ) -> "PrimeCoreVoiceGateway":
        root = Path(project_root).resolve()
        client = PrimeCoreClient.from_config(
            config_path=default_config_path(root),
            project_root=root,
            device_id=device_id,
            timeout=timeout,
        )
        return cls(client)

    def require_ready(self) -> dict[str, Any]:
        """Verify Core before PRIME opens the voice interaction loop."""

        try:
            health = self.client.health()
        except Exception as error:
            raise PrimeCoreGatewayError(
                "PRIME Core is unavailable. Start the Core service first."
            ) from error

        if health.get("status") != "ready":
            raise PrimeCoreGatewayError(
                "PRIME Core reported that it is not ready."
            )

        if health.get("audit_chain") != "verified":
            raise PrimeCoreGatewayError(
                "PRIME Core audit integrity is not verified."
            )

        return health

    def execute(self, command: str) -> PrimeCoreCommandResult:
        """Execute once; never fall back to an in-process executor."""

        if not isinstance(command, str) or not command.strip():
            raise PrimeCoreGatewayError(
                "An empty transcript cannot be sent to PRIME Core."
            )

        request_id = self.request_id_factory()

        try:
            uuid.UUID(request_id)
        except (TypeError, ValueError) as error:
            raise PrimeCoreGatewayError(
                "The command request ID generator returned an invalid UUID."
            ) from error

        try:
            document = self.client.execute(
                command.strip(),
                request_id=request_id,
            )
        except PrimeCoreClientError as error:
            # Do not retry automatically. A timeout can occur after the Core
            # has already performed an action, so an automatic retry could
            # duplicate a future non-idempotent capability.
            raise PrimeCoreGatewayError(
                "PRIME Core could not confirm command execution. "
                "No local fallback was used."
            ) from error
        except Exception as error:
            raise PrimeCoreGatewayError(
                "PRIME Core command execution failed safely. "
                "No local fallback was used."
            ) from error

        result = self._validate_response(document, request_id)
        self.last_result = result
        return result

    def _validate_response(
        self,
        document: Any,
        request_id: str,
    ) -> PrimeCoreCommandResult:
        if not isinstance(document, dict):
            raise PrimeCoreGatewayError(
                "PRIME Core returned an invalid command response."
            )

        if document.get("request_id") != request_id:
            raise PrimeCoreGatewayError(
                "PRIME Core returned a mismatched request ID."
            )

        if document.get("device_id") != self.client.device_id:
            raise PrimeCoreGatewayError(
                "PRIME Core returned a mismatched device ID."
            )

        required_strings = (
            "response",
            "intent",
            "permission",
        )

        for field in required_strings:
            value = document.get(field)

            if not isinstance(value, str) or not value.strip():
                raise PrimeCoreGatewayError(
                    f"PRIME Core response field is invalid: {field}"
                )

        required_booleans = (
            "handled",
            "success",
            "replayed",
        )

        for field in required_booleans:
            if not isinstance(document.get(field), bool):
                raise PrimeCoreGatewayError(
                    f"PRIME Core response field is invalid: {field}"
                )

        duration_ms = document.get("duration_ms")

        if (
            isinstance(duration_ms, bool)
            or not isinstance(duration_ms, (int, float))
            or duration_ms < 0
        ):
            raise PrimeCoreGatewayError(
                "PRIME Core response field is invalid: duration_ms"
            )

        return PrimeCoreCommandResult(
            request_id=request_id,
            device_id=self.client.device_id,
            response=document["response"].strip(),
            intent=document["intent"].strip(),
            permission=document["permission"].strip(),
            handled=document["handled"],
            success=document["success"],
            replayed=document["replayed"],
            duration_ms=float(duration_ms),
        )
