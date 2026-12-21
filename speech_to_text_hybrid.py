"""PRIME STT adapter: persistent Parakeet primary, Faster-Whisper fallback."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import socket
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from speech_to_text import PrimeSpeechRecognizer as FasterWhisperRecognizer


DEFAULT_SERVICE_URL = "http://127.0.0.1:8765"
DEFAULT_TRANSCRIPTION_TIMEOUT = 20.0
DEFAULT_HEALTH_TIMEOUT = 2.0
MAX_AUDIO_BYTES = 5 * 1024 * 1024


class ParakeetServiceError(RuntimeError):
    """Raised when the local Parakeet service cannot transcribe audio."""


class SpeechUnavailable(RuntimeError):
    """Neither local speech engine is usable."""


class ParakeetServiceClient:
    """Small standard-library client for PRIME's local STT service."""

    def __init__(
        self,
        service_url: str | None = None,
        transcription_timeout: float = DEFAULT_TRANSCRIPTION_TIMEOUT,
        health_timeout: float = DEFAULT_HEALTH_TIMEOUT,
    ):
        configured_url = service_url or os.environ.get(
            "PRIME_STT_URL",
            DEFAULT_SERVICE_URL,
        )
        self.service_url = configured_url.rstrip("/")
        self.transcription_timeout = transcription_timeout
        self.health_timeout = health_timeout

    @staticmethod
    def _read_json_response(response: Any) -> dict[str, Any]:
        body = response.read().decode("utf-8")
        document = json.loads(body)

        if not isinstance(document, dict):
            raise ParakeetServiceError(
                "The Parakeet service returned invalid JSON."
            )

        return document

    @staticmethod
    def _request_error(error: Exception) -> ParakeetServiceError:
        if isinstance(error, HTTPError):
            try:
                body = error.read().decode("utf-8")
                document = json.loads(body)
                detail = document.get("detail") or document.get("error")
            except Exception:
                detail = str(error)

            return ParakeetServiceError(
                f"Parakeet service HTTP {error.code}: {detail}"
            )

        if isinstance(error, (URLError, TimeoutError, socket.timeout)):
            return ParakeetServiceError(
                f"Parakeet service is unavailable: {error}"
            )

        return ParakeetServiceError(str(error))

    def health(self) -> dict[str, Any]:
        request = Request(
            f"{self.service_url}/health",
            headers={"Accept": "application/json"},
            method="GET",
        )

        try:
            with urlopen(
                request,
                timeout=self.health_timeout,
            ) as response:
                document = self._read_json_response(response)
        except Exception as error:
            raise self._request_error(error) from error

        if document.get("status") != "ready":
            raise ParakeetServiceError(
                "The Parakeet service is not ready."
            )

        return document

    def transcribe(self, audio_path: str | Path) -> tuple[str, dict[str, Any]]:
        path = Path(audio_path).expanduser().resolve()

        if not path.is_file():
            raise FileNotFoundError(f"Audio file is missing: {path}")

        file_size = path.stat().st_size

        if file_size <= 0:
            raise ValueError(f"Audio file is empty: {path}")

        if file_size > MAX_AUDIO_BYTES:
            raise ValueError(
                "Audio file exceeds the 5 MiB client limit: "
                f"{path}"
            )

        request_document = {
            "filename": path.name,
            "audio_base64": base64.b64encode(
                path.read_bytes()
            ).decode("ascii"),
        }
        request_body = json.dumps(request_document).encode("utf-8")
        request = Request(
            f"{self.service_url}/v1/transcribe",
            data=request_body,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urlopen(
                request,
                timeout=self.transcription_timeout,
            ) as response:
                document = self._read_json_response(response)
        except Exception as error:
            raise self._request_error(error) from error

        text = str(document.get("text", "")).strip()

        if not text:
            raise ParakeetServiceError(
                "Parakeet returned an empty transcript."
            )

        return text, document


class PrimeHybridSpeechRecognizer:
    """Use Parakeet first and load offline Whisper on startup or runtime failure."""

    def __init__(
        self,
        service_url: str | None = None,
        transcription_timeout: float = DEFAULT_TRANSCRIPTION_TIMEOUT,
    ):
        print("Connecting to PRIME Parakeet speech service...")
        self.parakeet = ParakeetServiceClient(
            service_url=service_url,
            transcription_timeout=transcription_timeout,
        )
        self._fallback: FasterWhisperRecognizer | None = None
        self.last_engine: str | None = None
        self.last_metadata: dict[str, Any] = {}

        try:
            health = self.parakeet.health()
            print(
                "Parakeet service ready:",
                health.get("model", "unknown model"),
            )
        except ParakeetServiceError as error:
            print("Parakeet service is not currently ready.")
            self.last_metadata = {"startup_warning": str(error)}
            self._fallback_recognizer()

    def _fallback_recognizer(self) -> FasterWhisperRecognizer:
        if self._fallback is None:
            print("Loading Faster-Whisper fallback...")
            try:
                self._fallback = FasterWhisperRecognizer()
            except Exception as error:
                raise SpeechUnavailable(
                    f"Offline Whisper initialization failed ({type(error).__name__}). "
                    "Check the base.en model cache and Parakeet health. Text commands remain available."
                ) from error

        return self._fallback

    def transcribe(self, audio_path: str | Path) -> str:
        started = time.perf_counter()

        try:
            text, service_metadata = self.parakeet.transcribe(audio_path)
            self.last_engine = "parakeet"
            self.last_metadata = {
                **service_metadata,
                "client_seconds": time.perf_counter() - started,
            }
            print(
                "Speech recognized by Parakeet "
                f"in {self.last_metadata['client_seconds']:.3f}s."
            )
            return text
        except Exception as error:
            print(f"Parakeet unavailable: {error}")
            print("Using Faster-Whisper fallback...")

            fallback_started = time.perf_counter()
            text = self._fallback_recognizer().transcribe(str(audio_path))
            self.last_engine = "faster-whisper"
            self.last_metadata = {
                "fallback_reason": str(error),
                "inference_seconds": time.perf_counter()
                - fallback_started,
                "client_seconds": time.perf_counter() - started,
            }
            return text


# Drop-in class name used by prime_integrated.py.
PrimeSpeechRecognizer = PrimeHybridSpeechRecognizer


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Test PRIME's hybrid speech recognizer."
    )
    parser.add_argument("audio_file", type=Path)
    arguments = parser.parse_args()

    recognizer = PrimeHybridSpeechRecognizer()
    transcript = recognizer.transcribe(arguments.audio_file)

    print()
    print("Engine:", recognizer.last_engine)
    print("Transcript:", repr(transcript))
