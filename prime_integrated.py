"""Production PRIME voice entry point.

The verified pipeline is:

    startup greeting -> optional direct command -> wake word -> Silero VAD
    -> Parakeet STT -> authenticated PRIME Core

There is deliberately no local command-executor fallback.  Commands are only
acted on after PRIME Core validates and handles them.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import os
import sys
from pathlib import Path
import time
from typing import Callable

from prime_command_recorder_silero import (
    AdaptiveCommandRecorder,
    CommandRecorderConfig,
)
from prime_core_voice_gateway import (
    PrimeCoreGatewayError,
    PrimeCoreVoiceGateway,
)
from prime_wake_word import (
    DEFAULT_INPUT_DEVICE,
    SAMPLE_RATE,
    PrimeWakeWordDetector,
)
from speech_to_text_hybrid import PrimeSpeechRecognizer, SpeechUnavailable
from voice_engine import PrimeVoice


PROJECT_ROOT = Path(__file__).resolve().parent
MICROPHONE_ID = DEFAULT_INPUT_DEVICE
COMMAND_FILE = PROJECT_ROOT / "command.wav"
DEFAULT_DISPLAY_NAME = "Onkar"
STARTUP_COMMAND_WINDOW_SECONDS = 6.0

# pyttsx3 can return while a short tail remains in the Windows speaker/audio
# path. Keep the microphone closed long enough that PRIME cannot hear its own
# greeting and mistake it for the user's startup command.
SPEAKER_SETTLE_SECONDS = 2.00

NO_TRANSCRIPT_RESPONSE = "I could not understand the command."
CORE_FAILURE_RESPONSE = (
    "PRIME Core could not confirm that command, so I did not run it."
)


def greeting_period(hour: int) -> str:
    """Return the time-of-day word used by PRIME's startup greeting."""

    if not 0 <= hour <= 23:
        raise ValueError("hour must be between 0 and 23")

    if 5 <= hour < 12:
        return "morning"

    if 12 <= hour < 17:
        return "afternoon"

    return "evening"


def build_startup_greeting(
    *,
    display_name: str = DEFAULT_DISPLAY_NAME,
    now: datetime | None = None,
) -> str:
    """Build a deterministic, time-aware greeting."""

    current = now or datetime.now().astimezone()
    cleaned_name = display_name.strip()
    name_text = f", {cleaned_name}" if cleaned_name else ""

    return (
        f"Good {greeting_period(current.hour)}{name_text}. "
        "PRIME is online. How can I help you?"
    )


def process_recording(
    audio_path: Path | None,
    *,
    recognizer: PrimeSpeechRecognizer,
    gateway: PrimeCoreVoiceGateway,
    voice: PrimeVoice,
    announce_no_speech: bool,
) -> str:
    """Transcribe and execute one recording through PRIME Core only."""

    if audio_path is None:
        if announce_no_speech:
            response = "I did not hear a command."
            voice.speak(response)

        return "no_speech"

    command = recognizer.transcribe(str(audio_path)).strip()

    if not command:
        voice.speak(NO_TRANSCRIPT_RESPONSE)
        return "empty_transcript"

    print(f"YOU: {command}")

    try:
        result = gateway.execute(command)
    except PrimeCoreGatewayError as error:
        print(f"PRIME Core error: {error}")
        voice.speak(CORE_FAILURE_RESPONSE)
        return "core_error"

    print(
        "Core result:",
        f"intent={result.intent},",
        f"permission={result.permission},",
        f"success={result.success},",
        f"replayed={result.replayed},",
        f"core={result.duration_ms:.3f}ms",
    )
    voice.speak(result.response)
    return "executed"


def run_startup_offer(
    *,
    recorder: AdaptiveCommandRecorder,
    recognizer: PrimeSpeechRecognizer,
    gateway: PrimeCoreVoiceGateway,
    voice: PrimeVoice,
    display_name: str,
    now: datetime | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Greet once and listen once without requiring the wake phrase."""

    greeting = build_startup_greeting(
        display_name=display_name,
        now=now,
    )
    voice.speak(greeting)

    # Avoid feeding the tail of PRIME's own greeting into Silero.
    sleep(SPEAKER_SETTLE_SECONDS)

    print()
    print(
        "Startup command window:",
        f"speak within {STARTUP_COMMAND_WINDOW_SECONDS:.0f} seconds,",
        "or remain silent to enter wake-word mode.",
    )

    outcome = process_recording(
        recorder.record(),
        recognizer=recognizer,
        gateway=gateway,
        voice=voice,
        announce_no_speech=False,
    )

    if outcome == "no_speech":
        print("No startup command heard. Entering wake-word mode.")

    return outcome


def run_wake_word_loop(
    *,
    detector: PrimeWakeWordDetector,
    recorder: AdaptiveCommandRecorder,
    recognizer: PrimeSpeechRecognizer,
    gateway: PrimeCoreVoiceGateway,
    voice: PrimeVoice,
) -> None:
    """Run PRIME's normal wake-word interaction loop."""

    while True:
        print()
        print('PRIME is waiting. Say "Hey Prime".')

        detection = detector.wait_for_wake_word()

        print()
        print(
            "Wake word detected:",
            detection.label,
            f"(score {detection.peak_score:.6f})",
        )

        process_recording(
            recorder.record(),
            recognizer=recognizer,
            gateway=gateway,
            voice=voice,
            announce_no_speech=True,
        )


def main() -> None:
    """Load the verified pipeline, greet once, then listen continuously."""

    print("=" * 56)
    print("Starting PRIME")
    print("=" * 56)

    # Core is authoritative. There is deliberately no local executor fallback.
    gateway = PrimeCoreVoiceGateway.from_project(PROJECT_ROOT)
    health = gateway.require_ready()

    print(
        "PRIME Core ready:",
        f"version {health.get('version', 'unknown')},",
        f"capabilities {health.get('capability_count', 'unknown')}",
    )

    detector = PrimeWakeWordDetector(input_device=MICROPHONE_ID)

    recorder_config = replace(
        CommandRecorderConfig(),
        speech_start_timeout_seconds=STARTUP_COMMAND_WINDOW_SECONDS,
    )
    recorder = AdaptiveCommandRecorder(
        input_device=MICROPHONE_ID,
        sample_rate=SAMPLE_RATE,
        output_path=COMMAND_FILE,
        config=recorder_config,
    )
    recorder.validate_microphone()

    voice = PrimeVoice()
    recognizer = PrimeSpeechRecognizer()
    display_name = os.environ.get(
        "PRIME_DISPLAY_NAME",
        DEFAULT_DISPLAY_NAME,
    )

    runtime = PROJECT_ROOT / "data" / "prime_runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    (runtime / "voice_ready.pid").write_text(f"{os.getpid()} {os.getppid()}", encoding="ascii")
    run_startup_offer(
        recorder=recorder,
        recognizer=recognizer,
        gateway=gateway,
        voice=voice,
        display_name=display_name,
    )

    run_wake_word_loop(
        detector=detector,
        recorder=recorder,
        recognizer=recognizer,
        gateway=gateway,
        voice=voice,
    )


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--check-speech"]:
            PrimeCoreVoiceGateway.from_project(PROJECT_ROOT).require_ready()
            PrimeSpeechRecognizer()
            print("Speech initialized without opening the microphone.")
        else:
            main()
    except SpeechUnavailable as error:
        print(error, file=sys.stderr)
        raise SystemExit(2)
    except PrimeCoreGatewayError as error:
        print()
        print(f"PRIME Core startup check failed: {error}")
        print("Start the PRIME services, then run PRIME again.")
        raise SystemExit(1)
    except KeyboardInterrupt:
        print("\nPRIME stopped.")
