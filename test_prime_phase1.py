"""No microphone, downloads, visible notifications or live desktop state."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch
import time

from command_executor import PrimeCommandExecutor
from prime_brain import build_default_registry
from prime_desktop.engine import DesktopEngine
from speech_to_text_hybrid import PrimeSpeechRecognizer, ParakeetServiceError


class PhaseOneTests(TestCase):
    def test_no_speech_still_runs_commands_and_reminders(self):
        with TemporaryDirectory() as folder:
            notified = Event()
            registry = build_default_registry()
            engine = DesktopEngine(Path(folder), registry, notifier=lambda text: notified.set())
            executor = PrimeCommandExecutor(registry, desktop_engine=engine)
            try:
                self.assertEqual(float(executor.execute('Calculate 125 * 2')), 250)
                engine.store.add_item('reminder', 'phase one', due=time.time()-1)
                self.assertTrue(notified.wait(4))
                self.assertFalse(engine.store.due_reminders())
            finally:
                executor.close()
            self.assertFalse(engine.worker.is_alive())

    @patch('speech_to_text_hybrid.FasterWhisperRecognizer')
    @patch('speech_to_text_hybrid.ParakeetServiceClient')
    def test_fallback_then_primary_recovery(self, client, fallback):
        primary = client.return_value
        down = ParakeetServiceError('offline')
        primary.health.side_effect = down
        primary.transcribe.side_effect = [down, ('recovered', {})]
        fallback.return_value.transcribe.return_value = 'offline transcript'
        speech = PrimeSpeechRecognizer()
        fallback.assert_called_once()
        self.assertEqual(speech.transcribe('sample.wav'), 'offline transcript')
        self.assertEqual(speech.transcribe('sample.wav'), 'recovered')
        self.assertEqual(speech.last_engine, 'parakeet')
        fallback.assert_called_once()

    @patch('speech_to_text_hybrid.FasterWhisperRecognizer')
    @patch('speech_to_text_hybrid.ParakeetServiceClient')
    def test_healthy_primary_skips_fallback(self, client, fallback):
        client.return_value.health.return_value = {'model':'test'}
        PrimeSpeechRecognizer()
        fallback.assert_not_called()
