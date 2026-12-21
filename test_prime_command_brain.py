"""No-side-effect regression tests for PRIME's command brain."""

from __future__ import annotations

from datetime import datetime
import unittest

from command_executor import PrimeCommandExecutor
from prime_brain import PermissionLevel, build_default_registry


class PrimeCommandBrainTests(unittest.TestCase):
    def setUp(self) -> None:
        self.launched: list[tuple[str, ...]] = []
        self.opened_urls: list[str] = []

        def launcher(command):
            self.launched.append(tuple(command))
            return object()

        def opener(url):
            self.opened_urls.append(url)
            return True

        def clock():
            return datetime(2026, 9, 15, 18, 7)

        registry = build_default_registry(
            app_launcher=launcher,
            url_opener=opener,
            clock=clock,
        )
        self.executor = PrimeCommandExecutor(registry)

    def test_open_notepad_is_backward_compatible(self) -> None:
        response = self.executor.execute("Open Notepad.")
        self.assertEqual(response, "Opening Notepad.")
        self.assertEqual(self.launched, [("notepad.exe",)])
        self.assertEqual(
            self.executor.last_result.intent,
            "open_application",
        )

    def test_open_calculator(self) -> None:
        response = self.executor.execute("please launch calculator")
        self.assertEqual(response, "Opening Calculator.")
        self.assertEqual(self.launched, [("calc.exe",)])

    def test_open_visual_studio_code(self) -> None:
        response = self.executor.execute("start VS Code")
        self.assertEqual(response, "Opening Visual Studio Code.")
        self.assertEqual(self.launched, [("code",)])

    def test_open_google(self) -> None:
        response = self.executor.execute("Open Google")
        self.assertEqual(response, "Opening Google.")
        self.assertEqual(
            self.opened_urls,
            ["https://www.google.com"],
        )

    def test_open_youtube_alias(self) -> None:
        response = self.executor.execute("go to You Tube")
        self.assertEqual(response, "Opening YouTube.")
        self.assertEqual(
            self.opened_urls,
            ["https://www.youtube.com"],
        )

    def test_current_time(self) -> None:
        response = self.executor.execute("What time is it?")
        self.assertEqual(response, "It is 6:07 PM.")
        self.assertEqual(
            self.executor.last_result.permission,
            PermissionLevel.INFORMATION,
        )

    def test_current_date(self) -> None:
        response = self.executor.execute("What is the date?")
        self.assertEqual(
            response,
            "Today is Tuesday, September 15, 2026.",
        )

    def test_web_search_encodes_query_and_enables_safe_search(self) -> None:
        response = self.executor.execute(
            "Search for Python list comprehensions"
        )
        self.assertEqual(
            response,
            "Searching Google for python list comprehensions.",
        )
        self.assertEqual(len(self.opened_urls), 1)
        self.assertIn("safe=active", self.opened_urls[0])
        self.assertIn(
            "q=python+list+comprehensions",
            self.opened_urls[0],
        )

    def test_help_lists_capabilities(self) -> None:
        response = self.executor.execute("What can you do?")
        self.assertIn("Notepad", response)
        self.assertIn("time", response)

    def test_unknown_command_has_no_side_effect(self) -> None:
        response = self.executor.execute("Make me breakfast")
        self.assertEqual(
            response,
            "That command is not available yet.",
        )
        self.assertEqual(self.launched, [])
        self.assertEqual(self.opened_urls, [])

    def test_explanatory_sentence_does_not_launch_application(self) -> None:
        response = self.executor.execute(
            "Explain how to open Notepad"
        )
        self.assertEqual(
            response,
            "That command is not available yet.",
        )
        self.assertEqual(self.launched, [])

    def test_negated_command_is_cancelled(self) -> None:
        response = self.executor.execute("Do not open Notepad")
        self.assertEqual(response, "Okay, I will not do that.")
        self.assertEqual(self.launched, [])
        self.assertEqual(
            self.executor.last_result.intent,
            "cancelled_command",
        )

    def test_empty_command(self) -> None:
        response = self.executor.execute("  ...  ")
        self.assertEqual(response, "I did not receive a command.")
        self.assertEqual(self.launched, [])

    def test_permission_block_prevents_application_launch(self) -> None:
        blocked_launches = []

        registry = build_default_registry(
            app_launcher=lambda command: blocked_launches.append(command),
            url_opener=lambda url: True,
            clock=lambda: datetime(2026, 9, 15, 18, 7),
            allowed_permissions=[PermissionLevel.INFORMATION],
        )
        executor = PrimeCommandExecutor(registry)

        response = executor.execute("Open Notepad")

        self.assertEqual(
            response,
            "That command needs permission before I can run it.",
        )
        self.assertEqual(blocked_launches, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
