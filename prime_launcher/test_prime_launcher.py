"""Side-effect-free structural tests for PRIME's unified launcher."""

from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent


class PrimeLauncherTests(unittest.TestCase):
    def read(self, name: str) -> str:
        return (ROOT / name).read_text(encoding="utf-8")

    def test_required_files_exist(self):
        required = {
            "Start-Prime.ps1",
            "Stop-Prime.ps1",
            "Get-PrimeStatus.ps1",
            "start_parakeet_service.sh",
            "stop_parakeet_service.sh",
            "START_PRIME.bat",
            "STOP_PRIME.bat",
            "PRIME_STATUS.bat",
        }
        self.assertTrue(required.issubset({p.name for p in ROOT.iterdir()}))

    def test_start_order_is_core_then_optional_speech(self):
        source = self.read("Start-Prime.ps1")
        parakeet = source.index("[2/3] Starting Parakeet")
        core = source.index("[1/3] Starting PRIME Core")
        voice = source.index("[3/3]")
        self.assertLess(core, parakeet)
        self.assertLess(parakeet, voice)

    def test_health_checks_are_loopback_only(self):
        source = self.read("Start-Prime.ps1")
        self.assertIn("http://127.0.0.1:8765/health", source)
        self.assertIn("http://127.0.0.1:8770/health", source)
        self.assertNotIn("0.0.0.0", source)

    def test_core_audit_chain_is_required(self):
        source = self.read("Start-Prime.ps1")
        self.assertIn('audit_chain -eq "verified"', source)
        self.assertIn('audit_chain -ne "verified"', source)

    def test_duplicate_ready_services_are_reused(self):
        source = self.read("Start-Prime.ps1")
        self.assertIn("Parakeet is already ready", source)
        self.assertIn("PRIME Core is already ready", source)

    def test_stop_script_verifies_process_identity(self):
        source = self.read("Stop-Prime.ps1")
        self.assertIn("Get-CimInstance", source)
        self.assertIn("RequiredCommandText", source)
        self.assertIn("Refusing to stop PID", source)

    def test_linux_stop_script_verifies_process_identity(self):
        source = self.read("stop_parakeet_service.sh")
        self.assertIn("prime_parakeet_server.py", source)
        self.assertIn("refusing to stop it", source)

    def test_no_broad_process_kill_patterns(self):
        combined = "\n".join(
            self.read(name)
            for name in (
                "Start-Prime.ps1",
                "Stop-Prime.ps1",
                "start_parakeet_service.sh",
                "stop_parakeet_service.sh",
            )
        )
        forbidden = (
            "taskkill /im python",
            "pkill python",
            "killall python",
            "wsl --shutdown",
            "wsl.exe --shutdown",
        )

        for value in forbidden:
            self.assertNotIn(value, combined.casefold())

    def test_start_batch_uses_launcher_script(self):
        source = self.read("START_PRIME.bat")
        self.assertIn("Start-Prime.ps1", source)
        self.assertIn("ExecutionPolicy Bypass", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
