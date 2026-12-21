"""Verify PRIME reaches Parakeet and accurately transcribes one command."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import time

from speech_to_text_hybrid import PrimeHybridSpeechRecognizer


DEFAULT_AUDIO = (
    Path(__file__).resolve().parent
    / "data"
    / "stt_benchmark"
    / "session_20260915_161114"
    / "command_01_open_notepad.wav"
)


def normalize_text(text: str) -> str:
    return " ".join(
        re.sub(r"[^a-z0-9']+", " ", text.lower()).split()
    )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Test PRIME's hybrid STT adapter."
    )
    parser.add_argument(
        "audio_file",
        nargs="?",
        type=Path,
        default=DEFAULT_AUDIO,
    )
    parser.add_argument(
        "--expected",
        default="Open Notepad",
    )
    parser.add_argument(
        "--require-engine",
        choices=("parakeet", "faster-whisper"),
        default="parakeet",
    )
    return parser.parse_args()


def main() -> int:
    arguments = parse_arguments()
    audio_path = arguments.audio_file.expanduser().resolve()

    print("=== PRIME Hybrid STT Connection Test ===")
    print("Audio:", audio_path)
    print("Expected:", repr(arguments.expected))
    print("Required engine:", arguments.require_engine)
    print()

    if not audio_path.is_file():
        raise FileNotFoundError(audio_path)

    recognizer = PrimeHybridSpeechRecognizer()
    started = time.perf_counter()
    transcript = recognizer.transcribe(audio_path)
    total_seconds = time.perf_counter() - started
    exact_match = normalize_text(transcript) == normalize_text(
        arguments.expected
    )

    print()
    print("=== Result ===")
    print("Engine:", recognizer.last_engine)
    print("Transcript:", repr(transcript))
    print("Exact normalized match:", exact_match)
    print("Total client time:", f"{total_seconds:.3f} seconds")

    if recognizer.last_engine != arguments.require_engine:
        print()
        print("CONNECTION TEST FAILED: unexpected recognizer engine")
        return 1

    if not exact_match:
        print()
        print("CONNECTION TEST FAILED: transcript mismatch")
        return 1

    print()
    print("HYBRID STT CONNECTION TEST PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
