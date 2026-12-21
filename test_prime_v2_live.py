"""Standalone live-microphone validation for the personalized PRIME v2 model.

This script deliberately does not import or modify PRIME's existing Sherpa-ONNX
wake-word listener. It validates the personalized OpenWakeWord classifier with
the same 16 kHz, 1,280-sample streaming frames used during deployment.
"""

from __future__ import annotations

import hashlib
import math
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
from openwakeword.model import Model


# ============================================================
# 1. PROJECT AND MODEL PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent

MODEL_DIRECTORY = (
    PROJECT_ROOT
    / "models"
    / "wake_word"
    / "openwakeword"
)

WAKEWORD_MODEL = MODEL_DIRECTORY / "hey_prime_v2.onnx"
MELSPECTROGRAM_MODEL = MODEL_DIRECTORY / "melspectrogram.onnx"
EMBEDDING_MODEL = MODEL_DIRECTORY / "embedding_model.onnx"

EXPECTED_MODEL_SHA256 = (
    "5cda3b42c9c034dc0c139297205c907a"
    "eda6ccc841dc237742bf27378d70be6c"
)


# ============================================================
# 2. LIVE-AUDIO AND DETECTION SETTINGS
# ============================================================

# Verified Intel Microphone Array from the personal-data sessions.
INPUT_DEVICE = 2

SAMPLE_RATE = 16_000
CHANNELS = 1
SAMPLE_DTYPE = "int16"

# OpenWakeWord processes 1,280 samples (80 ms) per streaming step.
FRAME_SIZE = 1_280

# Selected after synthetic, general-background and real confuser tests.
CANDIDATE_THRESHOLD = 0.7000

# Requiring two adjacent positive frames rejects isolated score spikes.
REQUIRED_CONSECUTIVE_FRAMES = 2

AMBIENT_SECONDS = 10
PREPARATION_SECONDS = 2
ATTEMPT_SECONDS = 3
NUMBER_OF_ATTEMPTS = 5


def validate_files() -> str:
    """Validate all model files and return the classifier checksum."""

    required_files = [
        WAKEWORD_MODEL,
        MELSPECTROGRAM_MODEL,
        EMBEDDING_MODEL,
    ]

    missing_files = [
        path for path in required_files if not path.is_file()
    ]

    if missing_files:
        missing_text = "\n".join(
            f"  - {path}" for path in missing_files
        )
        raise FileNotFoundError(
            "Required OpenWakeWord files are missing:\n"
            f"{missing_text}"
        )

    model_hash = hashlib.sha256(
        WAKEWORD_MODEL.read_bytes()
    ).hexdigest()

    if model_hash.lower() != EXPECTED_MODEL_SHA256:
        raise RuntimeError(
            "The PRIME v2 checksum is incorrect.\n"
            f"Expected: {EXPECTED_MODEL_SHA256}\n"
            f"Found:    {model_hash}"
        )

    return model_hash


def validate_microphone() -> dict:
    """Validate and return information for the selected input device."""

    microphone = sd.query_devices(INPUT_DEVICE, "input")

    if int(microphone["max_input_channels"]) < CHANNELS:
        raise RuntimeError(
            f"Device {INPUT_DEVICE} has no usable input channel."
        )

    sd.check_input_settings(
        device=INPUT_DEVICE,
        channels=CHANNELS,
        samplerate=SAMPLE_RATE,
        dtype=SAMPLE_DTYPE,
    )

    return dict(microphone)


def reset_model(model: Model) -> None:
    """Clear streaming state between independent test phases."""

    reset = getattr(model, "reset", None)
    if callable(reset):
        reset()


def extract_score(
    prediction: dict,
    model_label: str | None,
) -> tuple[str, float]:
    """Extract the single wake-word score from a prediction result."""

    if not prediction:
        raise RuntimeError(
            "OpenWakeWord returned an empty prediction dictionary."
        )

    if model_label is None:
        labels = list(prediction.keys())

        if len(labels) != 1:
            raise RuntimeError(
                "Expected one wake-word label, found: "
                f"{labels}"
            )

        model_label = labels[0]

    if model_label not in prediction:
        raise RuntimeError(
            f"Prediction is missing model label: {model_label}"
        )

    score = float(prediction[model_label])

    if not np.isfinite(score):
        raise RuntimeError(
            f"OpenWakeWord returned a non-finite score: {score}"
        )

    return model_label, score


def process_phase(
    microphone: sd.InputStream,
    model: Model,
    model_label: str | None,
    duration_seconds: float,
) -> tuple[str, dict]:
    """Process one finite live-audio phase and return score statistics."""

    block_count = math.ceil(
        duration_seconds * SAMPLE_RATE / FRAME_SIZE
    )

    peak_score = 0.0
    positive_frames = 0
    consecutive_frames = 0
    detection_events = 0
    overflow_count = 0

    for _ in range(block_count):
        samples, overflowed = microphone.read(FRAME_SIZE)

        if overflowed:
            overflow_count += 1

        samples = np.asarray(
            samples,
            dtype=np.int16,
        ).reshape(-1)

        prediction = model.predict(samples)

        model_label, score = extract_score(
            prediction,
            model_label,
        )

        peak_score = max(peak_score, score)

        if score >= CANDIDATE_THRESHOLD:
            positive_frames += 1
            consecutive_frames += 1

            if (
                consecutive_frames
                == REQUIRED_CONSECUTIVE_FRAMES
            ):
                detection_events += 1
        else:
            consecutive_frames = 0

    return model_label, {
        "peak_score": peak_score,
        "positive_frames": positive_frames,
        "detection_events": detection_events,
        "overflow_count": overflow_count,
        "blocks": block_count,
    }


def main() -> None:
    """Run the ambient and prompted live-microphone validation phases."""

    model_hash = validate_files()
    microphone_info = validate_microphone()

    print("=== PRIME v2 Live OpenWakeWord Test ===")
    print()
    print("Model:", WAKEWORD_MODEL)
    print("Model SHA-256:", model_hash)
    print("Microphone index:", INPUT_DEVICE)
    print("Microphone name:", microphone_info["name"])
    print("Sample rate:", f"{SAMPLE_RATE} Hz")
    print("Frame size:", FRAME_SIZE)
    print("Frame duration:", f"{FRAME_SIZE / SAMPLE_RATE:.3f}s")
    print("Threshold:", f"{CANDIDATE_THRESHOLD:.4f}")
    print(
        "Required consecutive frames:",
        REQUIRED_CONSECUTIVE_FRAMES,
    )
    print()
    print("Loading OpenWakeWord models...")

    model = Model(
        wakeword_models=[str(WAKEWORD_MODEL)],
        inference_framework="onnx",
        melspec_model_path=str(MELSPECTROGRAM_MODEL),
        embedding_model_path=str(EMBEDDING_MODEL),
        vad_threshold=0.0,
        ncpu=1,
    )

    print("Models loaded successfully.")
    print()
    print(
        f"Phase 1 records {AMBIENT_SECONDS} seconds of "
        "normal room ambience."
    )
    print('Do not say "Hey Prime" during that phase.')
    print()

    input("Press Enter when you are ready to begin: ")

    for remaining in range(3, 0, -1):
        print(f"Starting in {remaining}...")
        time.sleep(1)

    model_label: str | None = None
    attempt_reports: list[dict] = []
    preparation_false_events = 0
    total_overflows = 0

    with sd.InputStream(
        device=INPUT_DEVICE,
        channels=CHANNELS,
        samplerate=SAMPLE_RATE,
        dtype=SAMPLE_DTYPE,
        blocksize=FRAME_SIZE,
    ) as microphone:
        reset_model(model)

        print()
        print(
            f"AMBIENT PHASE: remain quiet for "
            f"{AMBIENT_SECONDS} seconds..."
        )

        model_label, ambient_report = process_phase(
            microphone,
            model,
            model_label,
            AMBIENT_SECONDS,
        )

        total_overflows += ambient_report["overflow_count"]

        print("Ambient phase completed.")
        print(
            "Ambient peak score:",
            f'{ambient_report["peak_score"]:.6f}',
        )
        print(
            "Ambient false events:",
            ambient_report["detection_events"],
        )

        for attempt_number in range(
            1,
            NUMBER_OF_ATTEMPTS + 1,
        ):
            reset_model(model)

            print()
            print(
                f"Prepare for attempt "
                f"{attempt_number}/{NUMBER_OF_ATTEMPTS}."
            )
            print(
                f"Stay quiet for {PREPARATION_SECONDS} "
                "seconds while the stream initializes..."
            )

            model_label, preparation_report = process_phase(
                microphone,
                model,
                model_label,
                PREPARATION_SECONDS,
            )

            preparation_false_events += preparation_report[
                "detection_events"
            ]
            total_overflows += preparation_report[
                "overflow_count"
            ]

            print()
            print(
                'SAY "HEY PRIME" ONCE NOW.',
                flush=True,
            )

            model_label, attempt_report = process_phase(
                microphone,
                model,
                model_label,
                ATTEMPT_SECONDS,
            )

            total_overflows += attempt_report[
                "overflow_count"
            ]

            detected = (
                attempt_report["detection_events"] > 0
            )

            attempt_report.update(
                {
                    "attempt": attempt_number,
                    "detected": detected,
                }
            )
            attempt_reports.append(attempt_report)

            print(
                "Peak score:",
                f'{attempt_report["peak_score"]:.6f}',
            )
            print(
                "Frames above threshold:",
                attempt_report["positive_frames"],
            )
            print(
                "Detection events:",
                attempt_report["detection_events"],
            )
            print(
                "Result:",
                "DETECTED" if detected else "MISSED",
            )

    detected_attempts = sum(
        report["detected"] for report in attempt_reports
    )

    ambient_false_events = ambient_report[
        "detection_events"
    ]

    total_false_events = (
        ambient_false_events
        + preparation_false_events
    )

    print()
    print("=== Live Test Summary ===")
    print("Detected model label:", model_label)
    print(
        "Ambient peak score:",
        f'{ambient_report["peak_score"]:.6f}',
    )
    print("Ambient false events:", ambient_false_events)
    print(
        "Preparation false events:",
        preparation_false_events,
    )
    print(
        "Positive attempts detected:",
        f"{detected_attempts}/{NUMBER_OF_ATTEMPTS}",
    )
    print("Microphone overflows:", total_overflows)
    print()
    print("Attempt | Peak score | Positive frames | Result")
    print("-" * 54)

    for report in attempt_reports:
        result_text = (
            "DETECTED" if report["detected"] else "MISSED"
        )
        print(
            f'{report["attempt"]:7d} | '
            f'{report["peak_score"]:10.6f} | '
            f'{report["positive_frames"]:15d} | '
            f"{result_text}"
        )

    print()

    if (
        detected_attempts == NUMBER_OF_ATTEMPTS
        and total_false_events == 0
        and total_overflows == 0
    ):
        print("LIVE VALIDATION PASSED")
        print(
            "PRIME v2 detected every prompted wake phrase "
            "without an ambient false activation."
        )
    else:
        print("LIVE VALIDATION NEEDS REVIEW")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nPRIME v2 live test stopped by the user.")

