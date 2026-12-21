"""Data contracts shared by PRIME Core's service and HTTP layer."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class CoreCommandResponse:
    """Serializable result for one accepted command request."""

    request_id: str
    device_id: str
    received_at: str
    completed_at: str
    command_fingerprint: str
    normalized_command: str
    handled: bool
    success: bool
    response: str
    intent: str
    permission: str
    duration_ms: float
    replayed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, document: dict[str, Any]) -> "CoreCommandResponse":
        """Reconstruct a response previously recorded in the audit log."""

        return cls(
            request_id=str(document["request_id"]),
            device_id=str(document["device_id"]),
            received_at=str(document["received_at"]),
            completed_at=str(document["completed_at"]),
            command_fingerprint=str(document["command_fingerprint"]),
            normalized_command=str(document["normalized_command"]),
            handled=bool(document["handled"]),
            success=bool(document["success"]),
            response=str(document["response"]),
            intent=str(document["intent"]),
            permission=str(document["permission"]),
            duration_ms=float(document["duration_ms"]),
            replayed=bool(document.get("replayed", False)),
        )


class PrimeCoreError(RuntimeError):
    """Base class for expected PRIME Core request errors."""


class InvalidCommandRequest(PrimeCoreError):
    """Raised when a command request violates the API contract."""


class RequestConflict(PrimeCoreError):
    """Raised when a request ID is reused for different command content."""

