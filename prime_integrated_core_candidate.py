"""PRIME voice candidate with all command execution routed through Core."""

from __future__ import annotations

from pathlib import Path

from prime_command_recorder_silero import AdaptiveCommandRecorder
from prime_core_voice_gateway import (
    PrimeCoreGatewayError,
    PrimeCoreVoiceGateway,
)
from prime_wake_word import (
    DEFAULT_INPUT_DEVICE,
    SAMPLE_RATE,
    PrimeWakeWordDetector,
)
from speech_to_text_hybrid import PrimeSpeechRecognizer
from voice_engine import PrimeVoice


PROJECT_ROOT = Path(__file__).resolve().parent
MICROPHONE_ID = DEFAULT_INPUT_DEVICE
COMMAND_FILE = PROJECT_ROOT / "command.wav"


def main() -> None:
    """Run wake word, endpointing, STT and centralized Core execution."""

    print("=" * 50)
    print("Starting PRIME Core Voice Candidate")
    print("=" * 50)

    # Connect to the authoritative command service before loading the voice
    # pipeline. The candidate never creates a local executor fallback.
    gateway = PrimeCoreVoiceGateway.from_project(PROJECT_ROOT)
    health = gateway.require_ready()

    print(
        "PRIME Core ready:",
        f"version {health.get('version', 'unknown')},",
        f"capabilities {health.get('capability_count', 'unknown')}",
    )

    detector = PrimeWakeWordDetector(
        input_device=MICROPHONE_ID,
    )
    recorder = AdaptiveCommandRecorder(
        input_device=MICROPHONE_ID,
        sample_rate=SAMPLE_RATE,
        output_path=COMMAND_FILE,
    )
    recorder.validate_microphone()

    voice = PrimeVoice()
    recognizer = PrimeSpeechRecognizer()

    voice.speak("PRIME Core voice candidate is online.")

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

        audio_path = recorder.record()

        if audio_path is None:
            response = "I did not hear a command."
            print(f"PRIME: {response}")
            voice.speak(response)
            continue

        command = recognizer.transcribe(str(audio_path)).strip()

        if not command:
            response = "I could not understand the command."
            print(f"PRIME: {response}")
            voice.speak(response)
            continue

        print(f"YOU: {command}")

        try:
            result = gateway.execute(command)
        except PrimeCoreGatewayError as error:
            print(f"PRIME Core error: {error}")
            response = (
                "PRIME Core could not confirm that command, "
                "so I did not run it locally."
            )
            voice.speak(response)
            continue

        print(
            "Core result:",
            f"intent={result.intent},",
            f"permission={result.permission},",
            f"success={result.success},",
            f"replayed={result.replayed},",
            f"core={result.duration_ms:.3f}ms",
        )
        voice.speak(result.response)


if __name__ == "__main__":
    try:
        main()
    except PrimeCoreGatewayError as error:
        print()
        print(f"PRIME Core startup check failed: {error}")
        print("Start prime_core_server.py, then run this candidate again.")
        raise SystemExit(1)
    except KeyboardInterrupt:
        print("\nPRIME stopped.")
