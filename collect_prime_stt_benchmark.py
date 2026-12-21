"""Record five fresh, labeled commands for PRIME STT comparison tests."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import time
import wave

import numpy as np
import sounddevice as sd


SAMPLE_RATE = 16_000
CHANNELS = 1
SAMPLE_WIDTH_BYTES = 2
DEFAULT_MICROPHONE_INDEX = 2
DEFAULT_RECORDING_SECONDS = 4.0
DEFAULT_COUNTDOWN_SECONDS = 2

COMMANDS = (
    "Open Notepad",
    "Open Calculator",
    "What time is it",
    "Search for Python tutorials",
    "Create a new folder",
)


def parse_arguments() -> argparse.Namespace:
    project_root = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser(
        description="Record PRIME's five-command STT benchmark."
    )
    parser.add_argument(
        "--microphone-index",
        type=int,
        default=DEFAULT_MICROPHONE_INDEX,
        help="sounddevice input-device index (default: 2).",
    )
    parser.add_argument(
        "--seconds",
        type=float,
        default=DEFAULT_RECORDING_SECONDS,
        help="Recording duration per command (default: 4 seconds).",
    )
    parser.add_argument(
        "--countdown",
        type=int,
        default=DEFAULT_COUNTDOWN_SECONDS,
        help="Countdown before each recording (default: 2 seconds).",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=project_root / "data" / "stt_benchmark",
        help="Parent directory for timestamped benchmark sessions.",
    )
    return parser.parse_args()


def safe_name(text: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return value or "command"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def create_session_directory(output_root: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = output_root.resolve() / f"session_{timestamp}"
    suffix = 2

    while candidate.exists():
        candidate = output_root.resolve() / f"session_{timestamp}_{suffix}"
        suffix += 1

    candidate.mkdir(parents=True)
    return candidate


def save_pcm16_wav(path: Path, samples: np.ndarray) -> None:
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(CHANNELS)
        wav_file.setsampwidth(SAMPLE_WIDTH_BYTES)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(samples.tobytes())


def audio_measurements(samples: np.ndarray) -> dict[str, float | int]:
    normalized = samples.astype(np.float32) / 32768.0
    absolute = np.abs(normalized)

    return {
        "peak": float(absolute.max(initial=0.0)),
        "rms": float(np.sqrt(np.mean(normalized**2))),
        "clipped_samples": int(np.count_nonzero(absolute >= 1.0)),
    }


def main() -> int:
    arguments = parse_arguments()

    if arguments.seconds <= 0:
        raise ValueError("--seconds must be greater than zero.")

    if arguments.countdown < 0:
        raise ValueError("--countdown cannot be negative.")

    sd.check_input_settings(
        device=arguments.microphone_index,
        channels=CHANNELS,
        samplerate=SAMPLE_RATE,
        dtype="int16",
    )

    microphone = sd.query_devices(
        arguments.microphone_index,
        "input",
    )

    session_directory = create_session_directory(arguments.output_root)
    sample_count = int(SAMPLE_RATE * arguments.seconds)
    records: list[dict[str, object]] = []

    print("=== PRIME Fresh STT Benchmark Recorder ===")
    print()
    print("Microphone index:", arguments.microphone_index)
    print("Microphone name: ", microphone["name"])
    print("Sample rate:     ", f"{SAMPLE_RATE} Hz")
    print("Seconds per file:", arguments.seconds)
    print("Output:          ", session_directory)
    print()
    print("Say only the displayed command after SPEAK NOW.")
    print("Do not include the wake phrase or attempt number.")

    for index, command in enumerate(COMMANDS, start=1):
        print()
        print("=" * 64)
        print(f"Command {index}/{len(COMMANDS)}: {command}")
        input("Press Enter when ready...")

        for remaining in range(arguments.countdown, 0, -1):
            print(f"Recording starts in {remaining}...", flush=True)
            time.sleep(1)

        print(f'SPEAK NOW: "{command}"', flush=True)

        recording = sd.rec(
            sample_count,
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
            device=arguments.microphone_index,
        )
        sd.wait()

        samples = np.ascontiguousarray(recording.reshape(-1))
        filename = f"command_{index:02d}_{safe_name(command)}.wav"
        output_path = session_directory / filename
        save_pcm16_wav(output_path, samples)

        measurements = audio_measurements(samples)
        record = {
            "index": index,
            "file": filename,
            "expected_text": command,
            "duration_seconds": arguments.seconds,
            "samples": int(samples.size),
            "peak": measurements["peak"],
            "rms": measurements["rms"],
            "clipped_samples": measurements["clipped_samples"],
            "sha256": sha256(output_path),
        }
        records.append(record)

        print("Saved:", output_path)
        print("Peak: ", f"{measurements['peak']:.6f}")
        print("RMS:  ", f"{measurements['rms']:.6f}")

        if measurements["peak"] < 0.01:
            print("WARNING: This recording is unusually quiet.")

    manifest = {
        "dataset": "PRIME independent five-command STT benchmark",
        "created_at": datetime.now().astimezone().isoformat(),
        "session_directory": str(session_directory),
        "microphone": {
            "index": arguments.microphone_index,
            "name": microphone["name"],
        },
        "audio_format": {
            "sample_rate": SAMPLE_RATE,
            "channels": CHANNELS,
            "sample_width_bits": SAMPLE_WIDTH_BYTES * 8,
            "dtype": "int16",
        },
        "recordings": records,
    }

    manifest_path = session_directory / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8",
    )

    print()
    print("=== Recording Summary ===")
    print("Files recorded:", len(records))
    print("Manifest:", manifest_path)
    print()
    print("FRESH STT BENCHMARK RECORDING PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
