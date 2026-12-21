"""Authenticated standard-library client for PRIME Core."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import uuid

from .config import CoreConfig, load_core_config


class PrimeCoreClientError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class PrimeCoreClient:
    """Client that keeps authentication details out of command payloads."""

    def __init__(
        self,
        *,
        service_url: str,
        device_id: str,
        token: str,
        timeout: float = 10.0,
    ):
        self.service_url = service_url.rstrip("/")
        self.device_id = device_id
        self.token = token
        self.timeout = timeout

    @classmethod
    def from_config(
        cls,
        *,
        config_path: str | Path,
        project_root: str | Path,
        device_id: str,
        timeout: float = 10.0,
    ) -> "PrimeCoreClient":
        config = load_core_config(config_path, project_root)
        credential = config.credential_for(device_id)
        return cls(
            service_url=config.service_url,
            device_id=credential.device_id,
            token=credential.token,
            timeout=timeout,
        )

    @staticmethod
    def _decode(response: Any) -> dict[str, Any]:
        document = json.loads(response.read().decode("utf-8"))

        if not isinstance(document, dict):
            raise PrimeCoreClientError("PRIME Core returned invalid JSON.")

        return document

    def _request(
        self,
        path: str,
        *,
        method: str = "GET",
        document: dict[str, Any] | None = None,
        authenticated: bool = True,
    ) -> dict[str, Any]:
        headers = {"Accept": "application/json"}
        body = None

        if authenticated:
            headers["Authorization"] = f"Bearer {self.token}"
            headers["X-Prime-Device-ID"] = self.device_id

        if document is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(document).encode("utf-8")

        request = Request(
            f"{self.service_url}{path}",
            data=body,
            headers=headers,
            method=method,
        )

        try:
            with urlopen(request, timeout=self.timeout) as response:
                return self._decode(response)
        except HTTPError as error:
            try:
                detail = self._decode(error).get("detail", str(error))
            except Exception:
                detail = str(error)

            raise PrimeCoreClientError(
                f"PRIME Core HTTP {error.code}: {detail}",
                status_code=error.code,
            ) from error
        except (URLError, TimeoutError) as error:
            raise PrimeCoreClientError(
                f"PRIME Core is unavailable: {error}"
            ) from error

    def health(self) -> dict[str, Any]:
        return self._request("/health", authenticated=False)

    def capabilities(self) -> dict[str, Any]:
        return self._request("/v1/capabilities")

    def recent_audit(self, limit: int = 20) -> dict[str, Any]:
        return self._request(f"/v1/audit/recent?limit={limit}")

    def execute(
        self,
        command: str,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "/v1/commands",
            method="POST",
            document={
                "request_id": request_id or str(uuid.uuid4()),
                "command": command,
            },
        )

