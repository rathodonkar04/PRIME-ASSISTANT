"""Side-effect-free API, authentication and integrity tests for PRIME Core."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import uuid

from prime_core.audit import AuditIntegrityError, AuditLog
from prime_core.client import PrimeCoreClient, PrimeCoreClientError
from prime_core.config import (
    CoreConfig,
    DeviceCredential,
    create_default_config,
    load_core_config,
)
from prime_core.http_server import build_http_server
from prime_core.service import PrimeCoreService


TEST_DEVICE = "prime-laptop"
TEST_TOKEN = "test-token-that-is-longer-than-thirty-two-characters"


@dataclass(frozen=True)
class FakePermission:
    value: str = "information"


@dataclass(frozen=True)
class FakeResult:
    handled: bool
    success: bool
    normalized_command: str
    intent: str
    permission: FakePermission


@dataclass(frozen=True)
class FakeSkill:
    name: str = "test_information"
    description: str = "Return a deterministic test response"
    permission: FakePermission = FakePermission()


class FakeRegistry:
    skills = (FakeSkill(),)


class FakeExecutor:
    def __init__(self):
        self.registry = FakeRegistry()
        self.last_result = None
        self.execution_count = 0
        self.raise_error = False

    def execute(self, command: str) -> str:
        self.execution_count += 1

        if self.raise_error:
            raise RuntimeError("simulated executor failure")

        normalized = " ".join(command.casefold().split())
        self.last_result = FakeResult(
            handled=True,
            success=True,
            normalized_command=normalized,
            intent="test_information",
            permission=FakePermission(),
        )
        return f"Test response for {normalized}."


class PrimeCoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.audit_path = self.root / "audit.jsonl"
        self.config = CoreConfig(
            config_path=self.root / "config.json",
            project_root=self.root,
            bind="127.0.0.1",
            port=0,
            max_body_bytes=4096,
            audit_path=self.audit_path,
            devices={
                TEST_DEVICE: DeviceCredential(
                    device_id=TEST_DEVICE,
                    token=TEST_TOKEN,
                )
            },
        )
        self.executor = FakeExecutor()
        self.audit = AuditLog(self.audit_path)
        self.service = PrimeCoreService(self.executor, self.audit)
        self.server = build_http_server(
            service=self.service,
            config=self.config,
        )
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.01},
            daemon=True,
        )
        self.thread.start()
        host, port = self.server.server_address[:2]
        self.base_url = f"http://{host}:{port}"
        self.client = PrimeCoreClient(
            service_url=self.base_url,
            device_id=TEST_DEVICE,
            token=TEST_TOKEN,
            timeout=2.0,
        )

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2.0)
        self.temporary.cleanup()

    def raw_request(
        self,
        path: str,
        *,
        method: str = "GET",
        document=None,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ):
        request_headers = dict(headers or {})

        if document is not None:
            body = json.dumps(document).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")

        request = Request(
            f"{self.base_url}{path}",
            data=body,
            headers=request_headers,
            method=method,
        )

        try:
            with urlopen(request, timeout=2.0) as response:
                payload = json.loads(response.read().decode("utf-8"))
                return response.status, payload, dict(response.headers)
        except HTTPError as error:
            payload = json.loads(error.read().decode("utf-8"))
            return error.code, payload, dict(error.headers)

    @property
    def auth_headers(self):
        return {
            "Authorization": f"Bearer {TEST_TOKEN}",
            "X-Prime-Device-ID": TEST_DEVICE,
        }

    def test_health_is_public_and_ready(self):
        status, payload, _ = self.raw_request("/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ready")
        self.assertEqual(payload["audit_chain"], "verified")

    def test_protected_endpoint_requires_authentication(self):
        status, payload, _ = self.raw_request("/v1/capabilities")
        self.assertEqual(status, 401)
        self.assertEqual(payload["error"], "authentication_required")

    def test_wrong_token_is_rejected(self):
        headers = dict(self.auth_headers)
        headers["Authorization"] = "Bearer definitely-wrong-token"
        status, payload, _ = self.raw_request(
            "/v1/capabilities",
            headers=headers,
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"], "device_not_authorized")

    def test_unknown_device_is_rejected(self):
        headers = dict(self.auth_headers)
        headers["X-Prime-Device-ID"] = "unknown-device"
        status, payload, _ = self.raw_request(
            "/v1/capabilities",
            headers=headers,
        )
        self.assertEqual(status, 403)
        self.assertEqual(payload["error"], "device_not_authorized")

    def test_capabilities_are_authenticated(self):
        payload = self.client.capabilities()
        self.assertEqual(payload["device_id"], TEST_DEVICE)
        self.assertEqual(len(payload["capabilities"]), 1)
        self.assertEqual(
            payload["capabilities"][0]["intent"],
            "test_information",
        )

    def test_valid_command_executes_once(self):
        request_id = str(uuid.uuid4())
        payload = self.client.execute(
            "What time is it?",
            request_id=request_id,
        )
        self.assertEqual(payload["request_id"], request_id)
        self.assertEqual(payload["intent"], "test_information")
        self.assertTrue(payload["success"])
        self.assertFalse(payload["replayed"])
        self.assertEqual(self.executor.execution_count, 1)

    def test_retry_is_replayed_without_second_execution(self):
        request_id = str(uuid.uuid4())
        first = self.client.execute("Status", request_id=request_id)
        second = self.client.execute("Status", request_id=request_id)
        self.assertFalse(first["replayed"])
        self.assertTrue(second["replayed"])
        self.assertEqual(first["response"], second["response"])
        self.assertEqual(self.executor.execution_count, 1)

    def test_request_id_conflict_is_rejected(self):
        request_id = str(uuid.uuid4())
        self.client.execute("First command", request_id=request_id)

        with self.assertRaises(PrimeCoreClientError) as context:
            self.client.execute("Different command", request_id=request_id)

        self.assertEqual(context.exception.status_code, 409)
        self.assertEqual(self.executor.execution_count, 1)

    def test_replay_cache_survives_service_restart(self):
        request_id = str(uuid.uuid4())
        first = self.service.execute(
            device_id=TEST_DEVICE,
            request_id=request_id,
            command="Persistent retry",
        )
        replacement_executor = FakeExecutor()
        replacement_service = PrimeCoreService(
            replacement_executor,
            AuditLog(self.audit_path),
        )
        replayed = replacement_service.execute(
            device_id=TEST_DEVICE,
            request_id=request_id,
            command="Persistent retry",
        )
        self.assertFalse(first.replayed)
        self.assertTrue(replayed.replayed)
        self.assertEqual(replacement_executor.execution_count, 0)

    def test_noncanonical_request_id_is_rejected(self):
        with self.assertRaises(PrimeCoreClientError) as context:
            self.client.execute("Status", request_id="NOT-A-UUID")

        self.assertEqual(context.exception.status_code, 400)
        self.assertEqual(self.executor.execution_count, 0)

    def test_unknown_json_fields_are_rejected(self):
        status, payload, _ = self.raw_request(
            "/v1/commands",
            method="POST",
            headers=self.auth_headers,
            document={
                "request_id": str(uuid.uuid4()),
                "command": "Status",
                "shell": "not allowed",
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"], "unexpected_fields")
        self.assertEqual(self.executor.execution_count, 0)

    def test_wrong_content_type_is_rejected(self):
        status, payload, _ = self.raw_request(
            "/v1/commands",
            method="POST",
            headers={
                **self.auth_headers,
                "Content-Type": "text/plain",
            },
            body=b"not json",
        )
        self.assertEqual(status, 415)
        self.assertEqual(payload["error"], "json_required")

    def test_oversized_body_is_rejected(self):
        status, payload, _ = self.raw_request(
            "/v1/commands",
            method="POST",
            headers={
                **self.auth_headers,
                "Content-Type": "application/json",
            },
            body=b"x" * (self.config.max_body_bytes + 1),
        )
        self.assertEqual(status, 413)
        self.assertEqual(payload["error"], "request_too_large")

    def test_executor_failure_is_contained_and_audited(self):
        self.executor.raise_error = True
        payload = self.client.execute("Simulate safe failure")
        self.assertTrue(payload["handled"])
        self.assertFalse(payload["success"])
        self.assertEqual(payload["intent"], "executor_error")
        self.assertEqual(
            payload["response"],
            "I could not complete that command.",
        )
        self.assertEqual(len(self.audit.recent()), 1)

    def test_audit_is_hash_chained_and_contains_no_token(self):
        self.client.execute("Audit this request")
        final_hash = self.audit.verify_integrity()
        self.assertEqual(len(final_hash), 64)
        self.assertNotIn(
            TEST_TOKEN,
            self.audit_path.read_text(encoding="utf-8"),
        )
        events = self.client.recent_audit(limit=1)["events"]
        self.assertEqual(events[0]["event"], "command_completed")

    def test_audit_tampering_is_detected(self):
        isolated_path = self.root / "tamper_test.jsonl"
        isolated = AuditLog(isolated_path)
        isolated.append({"event": "test", "value": "original"})
        contents = isolated_path.read_text(encoding="utf-8")
        isolated_path.write_text(
            contents.replace("original", "modified"),
            encoding="utf-8",
        )

        with self.assertRaises(AuditIntegrityError):
            AuditLog(isolated_path)

    def test_browser_cors_preflight_is_not_enabled(self):
        status, payload, headers = self.raw_request(
            "/v1/commands",
            method="OPTIONS",
        )
        self.assertEqual(status, 405)
        self.assertEqual(payload["error"], "method_not_allowed")
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_setup_never_overwrites_an_existing_config(self):
        config_path = self.root / "setup" / "config.json"
        create_default_config(config_path, self.root)
        loaded = load_core_config(config_path, self.root)
        self.assertIn("prime-laptop", loaded.devices)
        self.assertEqual(
            (config_path.parent / ".gitignore").read_text(encoding="utf-8"),
            "*\n!.gitignore\n",
        )

        with self.assertRaises(FileExistsError):
            create_default_config(config_path, self.root)

    def test_non_loopback_binding_is_rejected(self):
        config_path = self.root / "unsafe_bind" / "config.json"
        create_default_config(config_path, self.root)
        document = json.loads(config_path.read_text(encoding="utf-8"))
        document["bind"] = "0.0.0.0"
        config_path.write_text(
            json.dumps(document),
            encoding="utf-8",
        )

        with self.assertRaises(ValueError):
            load_core_config(config_path, self.root)


if __name__ == "__main__":
    unittest.main(verbosity=2)
