"""PRIME entry point with wake word and automatic command endpointing."""

from __future__ import annotations

from pathlib import Path

from command_executor import PrimeCommandExecutor
from prime_command_recorder_silero import AdaptiveCommandRecorder
from prime_wake_word import (
    DEFAULT_INPUT_DEVICE,
    SAMPLE_RATE,
    PrimeWakeWordDetector,
)
from speech_to_text_hybrid import PrimeSpeechRecognizer
from voice_engine import PrimeVoice


PROJECT_ROOT = Path(__file__).resolve().parent

# Use the same verified microphone for wake-word and command audio.
MICROPHONE_ID = DEFAULT_INPUT_DEVICE

# This temporary file is replaced by each detected command.
COMMAND_FILE = PROJECT_ROOT / "command.wav"


def main() -> None:
    """Run PRIME's continuous wake-to-command interaction loop."""

    print("=" * 50)
    print("Starting PRIME")
    print("=" * 50)

    # Models and application components load only once.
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
    executor = PrimeCommandExecutor()

    voice.speak("PRIME is online. Command interface ready.")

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

        # The wake-word stream is closed before the recorder takes the mic.
        audio_path = recorder.record()

        if audio_path is None:
            response = "I did not hear a command."
            voice.speak(response)
            continue

        command = recognizer.transcribe(str(audio_path)).strip()

        if not command:
            response = "I could not understand the command."
            voice.speak(response)
            continue

        print(f"YOU: {command}")

        response = executor.execute(command)
        voice.speak(response)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nPRIME stopped.")
