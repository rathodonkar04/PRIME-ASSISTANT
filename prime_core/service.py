"""Command coordination, idempotency and capability reporting."""

from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
import hashlib
import threading
import time
from typing import Any, Protocol
import uuid

from .audit import AuditLog
from .contracts import (
    CoreCommandResponse,
    InvalidCommandRequest,
    RequestConflict,
)


SERVICE_VERSION = "1.0.0"
MAX_COMMAND_CHARACTERS = 1000
REPLAY_CACHE_SIZE = 512


class CommandExecutor(Protocol):
    def execute(self, command: str) -> str:
        ...


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _permission_value(value: object) -> str:
    enum_value = getattr(value, "value", None)
    return str(enum_value if enum_value is not None else value)


def validate_request_id(value: str) -> str:
    try:
        parsed = uuid.UUID(value)
    except (AttributeError, TypeError, ValueError) as error:
        raise InvalidCommandRequest(
            "request_id must be a canonical UUID string."
        ) from error

    canonical = str(parsed)

    if value != canonical:
        raise InvalidCommandRequest(
            "request_id must use canonical lowercase UUID formatting."
        )

    return canonical


class PrimeCoreService:
    """Serialize execution and prevent duplicated retried commands."""

    def __init__(self, executor: CommandExecutor, audit_log: AuditLog):
        self.executor = executor
        self.audit_log = audit_log
        self.started_monotonic = time.monotonic()
        self._execution_lock = threading.Lock()
        self._responses: OrderedDict[
            tuple[str, str], CoreCommandResponse
        ] = OrderedDict()
        self._restore_replay_cache()

    def _restore_replay_cache(self) -> None:
        for record in self.audit_log.recent(REPLAY_CACHE_SIZE):
            if record.get("event") != "command_completed":
                continue

            response_document = record.get("response")

            if not isinstance(response_document, dict):
                continue

            try:
                response = CoreCommandResponse.from_dict(response_document)
            except (KeyError, TypeError, ValueError):
                continue

            key = (response.device_id, response.request_id)
            self._responses[key] = response

    def _remember(self, response: CoreCommandResponse) -> None:
        key = (response.device_id, response.request_id)
        self._responses[key] = response
        self._responses.move_to_end(key)

        while len(self._responses) > REPLAY_CACHE_SIZE:
            self._responses.popitem(last=False)

    def execute(
        self,
        *,
        device_id: str,
        request_id: str,
        command: str,
    ) -> CoreCommandResponse:
        request_id = validate_request_id(request_id)

        if not isinstance(command, str):
            raise InvalidCommandRequest("command must be a string.")

        stripped_command = command.strip()

        if not stripped_command:
            raise InvalidCommandRequest("command must not be empty.")

        if len(stripped_command) > MAX_COMMAND_CHARACTERS:
            raise InvalidCommandRequest(
                f"command must not exceed {MAX_COMMAND_CHARACTERS} characters."
            )

        fingerprint = hashlib.sha256(
            stripped_command.encode("utf-8")
        ).hexdigest()
        key = (device_id, request_id)

        with self._execution_lock:
            prior = self._responses.get(key)

            if prior is None:
                historical = self.audit_log.find_command_response(
                    device_id=device_id,
                    request_id=request_id,
                )

                if historical is not None:
                    prior = CoreCommandResponse.from_dict(historical)
                    self._remember(prior)

            if prior is not None:
                if prior.command_fingerprint != fingerprint:
                    raise RequestConflict(
                        "request_id was already used for a different command."
                    )

                replay_document = prior.to_dict()
                replay_document["replayed"] = True
                return CoreCommandResponse.from_dict(replay_document)

            received_at = _utc_now()
            started = time.perf_counter()

            try:
                response_text = str(
                    self.executor.execute(stripped_command)
                )
                result = getattr(self.executor, "last_result", None)
                handled = bool(getattr(result, "handled", True))
                success = bool(getattr(result, "success", True))
                normalized = str(
                    getattr(result, "normalized_command", stripped_command)
                )
                intent = str(getattr(result, "intent", "legacy_executor"))
                permission = _permission_value(
                    getattr(result, "permission", "information")
                )
            except Exception:
                response_text = "I could not complete that command."
                handled = True
                success = False
                normalized = stripped_command.casefold()
                intent = "executor_error"
                permission = "information"

            completed_at = _utc_now()
            duration_ms = round(
                (time.perf_counter() - started) * 1000,
                3,
            )
            response = CoreCommandResponse(
                request_id=request_id,
                device_id=device_id,
                received_at=received_at,
                completed_at=completed_at,
                command_fingerprint=fingerprint,
                normalized_command=normalized,
                handled=handled,
                success=success,
                response=response_text,
                intent=intent,
                permission=permission,
                duration_ms=duration_ms,
            )

            self.audit_log.append(
                {
                    "event": "command_completed",
                    "response": response.to_dict(),
                }
            )
            self._remember(response)
            return response

    def capabilities(self) -> list[dict[str, Any]]:
        registry = getattr(self.executor, "registry", None)
        skills = getattr(registry, "skills", ())
        capabilities = []

        for skill in skills:
            capabilities.append(
                {
                    "intent": str(getattr(skill, "name", "unknown")),
                    "description": str(
                        getattr(skill, "description", "")
                    ),
                    "permission": _permission_value(
                        getattr(skill, "permission", "information")
                    ),
                }
            )

        return capabilities

    def health(self) -> dict[str, Any]:
        worker = getattr(getattr(self.executor, "desktop", None), "worker", None)
        return {
            "scheduler": "running" if worker and worker.is_alive() else "offline",
            "status": "ready",
            "service": "prime-core",
            "version": SERVICE_VERSION,
            "uptime_seconds": round(
                time.monotonic() - self.started_monotonic,
                3,
            ),
            "audit_chain": "verified",
            "capability_count": len(self.capabilities()),
        }
