"""Append-only, hash-chained audit log for PRIME Core commands."""

from __future__ import annotations

from collections import deque
import hashlib
import json
import os
from pathlib import Path
import threading
from typing import Any


GENESIS_HASH = "0" * 64


def _canonical_json(document: dict[str, Any]) -> bytes:
    return json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


class AuditIntegrityError(RuntimeError):
    """Raised when an existing audit chain is malformed or modified."""


class AuditLog:
    """Thread-safe JSONL audit log with SHA-256 chain verification."""

    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._last_hash = self.verify_integrity()

    def _iter_records(self):
        if not self.path.exists():
            return

        with self.path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue

                try:
                    record = json.loads(line)
                except json.JSONDecodeError as error:
                    raise AuditIntegrityError(
                        f"Audit line {line_number} is invalid JSON."
                    ) from error

                if not isinstance(record, dict):
                    raise AuditIntegrityError(
                        f"Audit line {line_number} is not an object."
                    )

                yield line_number, record

    def verify_integrity(self) -> str:
        """Verify the entire chain and return its current final hash."""

        previous_hash = GENESIS_HASH

        for line_number, record in self._iter_records() or ():
            actual_hash = record.get("entry_hash")

            if record.get("previous_hash") != previous_hash:
                raise AuditIntegrityError(
                    f"Audit chain break at line {line_number}."
                )

            unsigned = dict(record)
            unsigned.pop("entry_hash", None)
            expected_hash = hashlib.sha256(
                _canonical_json(unsigned)
            ).hexdigest()

            if actual_hash != expected_hash:
                raise AuditIntegrityError(
                    f"Audit hash mismatch at line {line_number}."
                )

            previous_hash = expected_hash

        return previous_hash

    def append(self, event: dict[str, Any]) -> dict[str, Any]:
        """Append one immutable event and synchronously persist it."""

        if "entry_hash" in event or "previous_hash" in event:
            raise ValueError("Audit hash fields are managed internally.")

        with self._lock:
            record = {
                **event,
                "previous_hash": self._last_hash,
            }
            record["entry_hash"] = hashlib.sha256(
                _canonical_json(record)
            ).hexdigest()

            with self.path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(
                    json.dumps(
                        record,
                        sort_keys=True,
                        ensure_ascii=False,
                    )
                )
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())

            self._last_hash = record["entry_hash"]
            return dict(record)

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        if not 1 <= limit <= 1000:
            raise ValueError("Audit limit must be between 1 and 1000.")

        records: deque[dict[str, Any]] = deque(maxlen=limit)

        for _, record in self._iter_records() or ():
            records.append(record)

        return [dict(record) for record in records]

    def find_command_response(
        self,
        *,
        device_id: str,
        request_id: str,
    ) -> dict[str, Any] | None:
        """Find a prior response anywhere in the verified audit history."""

        for _, record in self._iter_records() or ():
            if record.get("event") != "command_completed":
                continue

            response = record.get("response")

            if not isinstance(response, dict):
                continue

            if (
                response.get("device_id") == device_id
                and response.get("request_id") == request_id
            ):
                return dict(response)

        return None
