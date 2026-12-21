"""Loopback-only standard-library HTTP transport for PRIME Core."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .config import CoreConfig, DEVICE_ID_PATTERN
from .contracts import InvalidCommandRequest, RequestConflict
from .service import PrimeCoreService


class PrimeCoreHTTPServer(ThreadingHTTPServer):
    # Wait for active commands before closing the desktop scheduler.
    daemon_threads = False
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        *,
        service: PrimeCoreService,
        config: CoreConfig,
    ):
        self.service = service
        self.config = config
        super().__init__(address, PrimeCoreRequestHandler)


class PrimeCoreRequestHandler(BaseHTTPRequestHandler):
    """Strict JSON API with per-device bearer authentication."""

    server: PrimeCoreHTTPServer
    timeout = 10
    server_version = "PRIME-Core/1.0"
    sys_version = ""

    def _send_json(
        self,
        status: HTTPStatus | int,
        document: dict[str, Any],
    ) -> None:
        body = json.dumps(
            document,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def _error(
        self,
        status: HTTPStatus | int,
        code: str,
        detail: str,
    ) -> None:
        self._send_json(
            status,
            {
                "error": code,
                "detail": detail,
            },
        )

    def _authenticate(self) -> str | None:
        device_id = self.headers.get("X-Prime-Device-ID", "").strip()
        authorization = self.headers.get("Authorization", "")

        if not device_id or not authorization:
            self._error(
                HTTPStatus.UNAUTHORIZED,
                "authentication_required",
                "Device identity and bearer token are required.",
            )
            return None

        if DEVICE_ID_PATTERN.fullmatch(device_id) is None:
            self._error(
                HTTPStatus.UNAUTHORIZED,
                "invalid_device_identity",
                "The device identity is invalid.",
            )
            return None

        prefix = "Bearer "

        if not authorization.startswith(prefix):
            self._error(
                HTTPStatus.UNAUTHORIZED,
                "invalid_authorization",
                "Bearer authentication is required.",
            )
            return None

        token = authorization[len(prefix):]

        if not self.server.config.authenticate(device_id, token):
            self._error(
                HTTPStatus.FORBIDDEN,
                "device_not_authorized",
                "The device is not authorized.",
            )
            return None

        return device_id

    def _read_json_body(self) -> dict[str, Any] | None:
        content_type = self.headers.get("Content-Type", "")

        if content_type.split(";", 1)[0].strip().casefold() != "application/json":
            self._error(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                "json_required",
                "Content-Type must be application/json.",
            )
            return None

        content_length_text = self.headers.get("Content-Length")

        try:
            content_length = int(content_length_text or "")
        except ValueError:
            self._error(
                HTTPStatus.LENGTH_REQUIRED,
                "content_length_required",
                "A valid Content-Length header is required.",
            )
            return None

        if content_length <= 0:
            self._error(
                HTTPStatus.BAD_REQUEST,
                "empty_body",
                "The request body must not be empty.",
            )
            return None

        if content_length > self.server.config.max_body_bytes:
            self._error(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                "request_too_large",
                "The request body exceeds the configured limit.",
            )
            return None

        body = self.rfile.read(content_length)

        try:
            document = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._error(
                HTTPStatus.BAD_REQUEST,
                "invalid_json",
                "The request body is not valid UTF-8 JSON.",
            )
            return None

        if not isinstance(document, dict):
            self._error(
                HTTPStatus.BAD_REQUEST,
                "object_required",
                "The JSON request must be an object.",
            )
            return None

        return document

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)

        if parsed.path == "/health":
            self._send_json(HTTPStatus.OK, self.server.service.health())
            return

        device_id = self._authenticate()

        if device_id is None:
            return

        if parsed.path == "/v1/capabilities":
            self._send_json(
                HTTPStatus.OK,
                {
                    "device_id": device_id,
                    "capabilities": self.server.service.capabilities(),
                },
            )
            return

        if parsed.path == "/v1/audit/recent":
            query = parse_qs(parsed.query)
            raw_limit = query.get("limit", ["20"])[0]

            try:
                limit = int(raw_limit)
            except ValueError:
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_limit",
                    "Audit limit must be an integer.",
                )
                return

            if not 1 <= limit <= 100:
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_limit",
                    "Audit limit must be between 1 and 100.",
                )
                return

            self._send_json(
                HTTPStatus.OK,
                {
                    "device_id": device_id,
                    "events": self.server.service.audit_log.recent(limit),
                },
            )
            return

        self._error(HTTPStatus.NOT_FOUND, "not_found", "Endpoint not found.")

    def do_POST(self) -> None:
        parsed = urlsplit(self.path)

        if parsed.path != "/v1/commands":
            self._error(HTTPStatus.NOT_FOUND, "not_found", "Endpoint not found.")
            return

        device_id = self._authenticate()

        if device_id is None:
            return

        document = self._read_json_body()

        if document is None:
            return

        unexpected = set(document) - {"request_id", "command"}

        if unexpected:
            self._error(
                HTTPStatus.BAD_REQUEST,
                "unexpected_fields",
                "Unexpected request fields: " + ", ".join(sorted(unexpected)),
            )
            return

        request_id = document.get("request_id")
        command = document.get("command")

        if not isinstance(request_id, str) or not isinstance(command, str):
            self._error(
                HTTPStatus.BAD_REQUEST,
                "invalid_request",
                "request_id and command must both be strings.",
            )
            return

        try:
            result = self.server.service.execute(
                device_id=device_id,
                request_id=request_id,
                command=command,
            )
        except InvalidCommandRequest as error:
            self._error(
                HTTPStatus.BAD_REQUEST,
                "invalid_request",
                str(error),
            )
            return
        except RequestConflict as error:
            self._error(
                HTTPStatus.CONFLICT,
                "request_conflict",
                str(error),
            )
            return

        self._send_json(HTTPStatus.OK, result.to_dict())

    def do_OPTIONS(self) -> None:
        self._error(
            HTTPStatus.METHOD_NOT_ALLOWED,
            "method_not_allowed",
            "Browser cross-origin access is disabled in PRIME Core v1.",
        )

    def log_message(self, format_string: str, *arguments: object) -> None:
        print(
            f"[{self.log_date_time_string()}] "
            f"{self.client_address[0]} "
            f"{format_string % arguments}",
            flush=True,
        )


def build_http_server(
    *,
    service: PrimeCoreService,
    config: CoreConfig,
) -> PrimeCoreHTTPServer:
    """Create the loopback HTTP server without starting its event loop."""

    return PrimeCoreHTTPServer(
        (config.bind, config.port),
        service=service,
        config=config,
    )

