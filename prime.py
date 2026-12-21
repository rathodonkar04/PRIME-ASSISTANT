"""PRIME entry point with personalized OpenWakeWord activation."""

from __future__ import annotations

import wave
from pathlib import Path

import sounddevice as sd

from command_executor import PrimeCommandExecutor
from prime_wake_word import (
    DEFAULT_INPUT_DEVICE,
    SAMPLE_RATE,
    PrimeWakeWordDetector,
)
from speech_to_text import PrimeSpeechRecognizer
from voice_engine import PrimeVoice


PROJECT_ROOT = Path(__file__).resolve().parent

# Use the same verified microphone for wake-word and command audio.
MICROPHONE_ID = DEFAULT_INPUT_DEVICE
COMMAND_DURATION = 6

# This file is replaced by each new command recording.
COMMAND_FILE = PROJECT_ROOT / "command.wav"


def validate_command_microphone() -> None:
    """Confirm that command recording supports the required format."""

    sd.check_input_settings(
        device=MICROPHONE_ID,
        channels=1,
        samplerate=SAMPLE_RATE,
        dtype="int16",
    )


def record_command() -> Path:
    """Record one command and save it as mono 16 kHz PCM16 WAV."""

    print()
    print(f"Listening for {COMMAND_DURATION} seconds...")
    print("Speak your command now.", flush=True)

    audio = sd.rec(
        int(COMMAND_DURATION * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="int16",
        device=MICROPHONE_ID,
    )

    sd.wait()

    with wave.open(str(COMMAND_FILE), "wb") as audio_file:
        audio_file.setnchannels(1)
        audio_file.setsampwidth(2)
        audio_file.setframerate(SAMPLE_RATE)
        audio_file.writeframes(audio.tobytes())

    print("Recording complete.")
    return COMMAND_FILE


def main() -> None:
    """Run PRIME's continuous wake-to-command interaction loop."""

    print("=" * 50)
    print("Starting PRIME")
    print("=" * 50)

    validate_command_microphone()

    # Models and application components load only once.
    detector = PrimeWakeWordDetector(
        input_device=MICROPHONE_ID,
    )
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

        # The detector's InputStream has already closed, so command
        # recording can safely take control of the same microphone.
        audio_path = record_command()
        command = recognizer.transcribe(str(audio_path)).strip()

        if not command:
            response = "I could not understand the command."
            print(response)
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
