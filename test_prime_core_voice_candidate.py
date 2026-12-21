"""Side-effect-free tests for the PRIME voice-to-Core gateway."""

from __future__ import annotations

import ast
from pathlib import Path
import unittest

from prime_core.client import PrimeCoreClientError
from prime_core_voice_gateway import (
    PrimeCoreGatewayError,
    PrimeCoreVoiceGateway,
)


TEST_REQUEST_ID = "12345678-1234-4234-8234-123456789abc"


class FakeClient:
    def __init__(self):
        self.device_id = "prime-laptop"
        self.health_document = {
            "status": "ready",
            "audit_chain": "verified",
            "version": "1.0.0",
            "capability_count": 6,
        }
        self.execute_calls = []
        self.execute_error = None
        self.response_overrides = {}

    def health(self):
        return dict(self.health_document)

    def execute(self, command, *, request_id=None):
        self.execute_calls.append((command, request_id))

        if self.execute_error is not None:
            raise self.execute_error

        response = {
            "request_id": request_id,
            "device_id": self.device_id,
            "response": "Opening Calculator.",
            "intent": "open_calculator",
            "permission": "application_launch",
            "handled": True,
            "success": True,
            "replayed": False,
            "duration_ms": 1.25,
        }
        response.update(self.response_overrides)
        return response


class PrimeCoreVoiceGatewayTests(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.gateway = PrimeCoreVoiceGateway(
            self.client,
            request_id_factory=lambda: TEST_REQUEST_ID,
        )

    def test_ready_health_is_accepted(self):
        health = self.gateway.require_ready()
        self.assertEqual(health["status"], "ready")

    def test_nonready_health_is_rejected(self):
        self.client.health_document["status"] = "starting"

        with self.assertRaises(PrimeCoreGatewayError):
            self.gateway.require_ready()

    def test_unverified_audit_is_rejected(self):
        self.client.health_document["audit_chain"] = "failed"

        with self.assertRaises(PrimeCoreGatewayError):
            self.gateway.require_ready()

    def test_command_is_sent_once_with_one_request_id(self):
        result = self.gateway.execute("  Open Calculator  ")
        self.assertEqual(
            self.client.execute_calls,
            [("Open Calculator", TEST_REQUEST_ID)],
        )
        self.assertEqual(result.intent, "open_calculator")
        self.assertTrue(result.success)

    def test_empty_command_is_not_sent(self):
        with self.assertRaises(PrimeCoreGatewayError):
            self.gateway.execute("   ")

        self.assertEqual(self.client.execute_calls, [])

    def test_transport_failure_is_not_retried(self):
        self.client.execute_error = PrimeCoreClientError(
            "simulated timeout"
        )

        with self.assertRaises(PrimeCoreGatewayError):
            self.gateway.execute("Open Calculator")

        self.assertEqual(len(self.client.execute_calls), 1)

    def test_http_failure_is_not_retried(self):
        self.client.execute_error = PrimeCoreClientError(
            "simulated rejection",
            status_code=403,
        )

        with self.assertRaises(PrimeCoreGatewayError):
            self.gateway.execute("Open Calculator")

        self.assertEqual(len(self.client.execute_calls), 1)

    def test_mismatched_request_id_is_rejected(self):
        self.client.response_overrides["request_id"] = (
            "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        )

        with self.assertRaises(PrimeCoreGatewayError):
            self.gateway.execute("Open Calculator")

    def test_mismatched_device_id_is_rejected(self):
        self.client.response_overrides["device_id"] = "unknown-device"

        with self.assertRaises(PrimeCoreGatewayError):
            self.gateway.execute("Open Calculator")

    def test_invalid_response_field_is_rejected(self):
        self.client.response_overrides["success"] = "yes"

        with self.assertRaises(PrimeCoreGatewayError):
            self.gateway.execute("Open Calculator")

    def test_candidate_has_no_local_command_executor_import(self):
        candidate_path = (
            Path(__file__).resolve().parent
            / "prime_integrated_core_candidate.py"
        )
        tree = ast.parse(
            candidate_path.read_text(encoding="utf-8"),
            filename=str(candidate_path),
        )
        imported_modules = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(
                    alias.name for alias in node.names
                )
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)

        self.assertNotIn("command_executor", imported_modules)
        self.assertIn("prime_core_voice_gateway", imported_modules)


if __name__ == "__main__":
    unittest.main(verbosity=2)
