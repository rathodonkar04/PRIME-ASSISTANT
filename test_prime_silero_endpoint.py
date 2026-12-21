"""Non-executing live validation for PRIME's Silero command recorder."""

from __future__ import annotations

from pathlib import Path
import time

from prime_command_recorder_silero import AdaptiveCommandRecorder
from prime_wake_word import DEFAULT_INPUT_DEVICE, SAMPLE_RATE


PROJECT_ROOT = Path(__file__).resolve().parent
TEST_AUDIO_PATH = (
    PROJECT_ROOT
    / "evaluation_results"
    / "vad_evidence"
    / "silero_live_speech_test.wav"
)


def display_result() -> None:
    result = recorder.last_result

    if result is None:
        print("No result object was produced.")
        return

    print("Stop reason:", result.stop_reason)
    print("Duration:", f"{result.duration_seconds:.3f}s")
    print("Speech chunks:", result.speech_chunks)
    print(
        "Peak speech probability:",
        f"{result.peak_speech_probability:.6f}",
    )
    print("Audio peak:", f"{result.peak:.6f}")
    print("Audio RMS:", f"{result.rms:.6f}")
    print("Microphone overflows:", result.overflow_count)


def countdown() -> None:
    for value in (3, 2, 1):
        print(f"Starting in {value}...", flush=True)
        time.sleep(1)


print("=== PRIME Silero Live Endpoint Validation ===")
print("This test cannot transcribe or execute commands.")
print("Microphone index:", DEFAULT_INPUT_DEVICE)
print("Sample rate:", SAMPLE_RATE)
print("Test output:", TEST_AUDIO_PATH)
print()

recorder = AdaptiveCommandRecorder(
    input_device=DEFAULT_INPUT_DEVICE,
    sample_rate=SAMPLE_RATE,
    output_path=TEST_AUDIO_PATH,
)
recorder.validate_microphone()

print("Silero model:", recorder.model_path)
print("Silero SHA-256:", recorder.model_sha256)
print()

input(
    "Phase 1: do NOT speak. You may reproduce the same fan, "
    "keyboard or handling noise. Press Enter to begin: "
)
countdown()

silence_path = recorder.record()
silence_result = recorder.last_result

print()
print("=== Phase 1 Result ===")
display_result()

silence_passed = (
    silence_path is None
    and silence_result is not None
    and not silence_result.speech_detected
)

print(
    "Phase 1:",
    "PASSED - no speech accepted"
    if silence_passed
    else "FAILED - noise was accepted as speech",
)

print()
input(
    "Phase 2: say 'Open Notepad' once in your normal voice. "
    "Press Enter when ready: "
)
countdown()

speech_path = recorder.record()
speech_result = recorder.last_result

print()
print("=== Phase 2 Result ===")
display_result()

speech_passed = (
    speech_path is not None
    and speech_result is not None
    and speech_result.speech_detected
    and speech_result.stop_reason == "Silero trailing silence"
)

print(
    "Phase 2:",
    "PASSED - real speech captured and endpointed"
    if speech_passed
    else "FAILED - real speech was not endpointed correctly",
)

print()

if silence_passed and speech_passed:
    print("SILERO LIVE ENDPOINT VALIDATION PASSED")
    print("No speech recognition or command execution occurred.")
else:
    print("SILERO LIVE ENDPOINT VALIDATION FAILED")
    raise SystemExit(1)
