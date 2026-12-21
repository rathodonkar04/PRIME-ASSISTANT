from pathlib import Path
from datetime import datetime
import hashlib
import json
import time
import wave

import numpy as np
import sounddevice as sd


# ============================================================
# 1. COLLECTION SETTINGS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent

DATASET_ROOT = (
    PROJECT_ROOT
    / "data"
    / "personal_voice"
    / "prime_v2"
)

NUMBER_OF_RECORDINGS = 5
TARGET_PHRASE = "Non-target controls"

MICROPHONE_INDEX = 2

SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_DTYPE = "int16"

RECORDING_SECONDS = 3
COUNTDOWN_SECONDS = 2


# ============================================================
# 2. CREATE A UNIQUE SESSION
# ============================================================

# A timestamp prevents new recordings from overwriting any
# previous recording session.
session_timestamp = datetime.now().strftime(
    "%Y%m%d_%H%M%S"
)

SESSION_DIRECTORY = (
    DATASET_ROOT
    / "negative_test"
    / f"session_{session_timestamp}"
)

SESSION_DIRECTORY.mkdir(
    parents=True,
    exist_ok=False,
)

MANIFEST_PATH = (
    SESSION_DIRECTORY
    / "manifest.json"
)


# ============================================================
# 3. VERIFY MICROPHONE
# ============================================================

microphone = sd.query_devices(
    MICROPHONE_INDEX,
    "input",
)

host_api = sd.query_hostapis(
    microphone["hostapi"]
)

microphone_name = microphone["name"]
host_api_name = host_api["name"]


if microphone["max_input_channels"] < CHANNELS:
    raise RuntimeError(
        "The selected device has no usable input channel."
    )


if "microphone array" not in microphone_name.lower():
    raise RuntimeError(
        "Microphone index 2 is no longer the expected "
        "Intel Microphone Array.\n"
        f"Current device: {microphone_name}"
    )


sd.check_input_settings(
    device=MICROPHONE_INDEX,
    samplerate=SAMPLE_RATE,
    channels=CHANNELS,
    dtype=SAMPLE_DTYPE,
)


# ============================================================
# 4. AUDIO HELPER FUNCTIONS
# ============================================================

def save_pcm16_wav(path, samples):
    """Save a NumPy int16 array as a standard mono WAV."""

    audio = np.asarray(
        samples,
        dtype=np.int16,
    ).reshape(-1)

    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(CHANNELS)
        wav_file.setsampwidth(2)
        wav_file.setframerate(SAMPLE_RATE)

        wav_file.writeframes(
            audio.astype(
                "<i2",
                copy=False,
            ).tobytes()
        )


def inspect_audio(samples):
    """Calculate volume and clipping measurements."""

    audio_int16 = np.asarray(
        samples,
        dtype=np.int16,
    ).reshape(-1)

    audio_float = (
        audio_int16.astype(np.float32)
        / 32768.0
    )

    peak = float(
        np.max(
            np.abs(audio_float)
        )
    )

    rms = float(
        np.sqrt(
            np.mean(
                audio_float ** 2
            )
        )
    )

    clipped_samples = int(
        np.count_nonzero(
            np.abs(
                audio_int16.astype(np.int32)
            ) >= 32767
        )
    )

    clipped_percentage = (
        clipped_samples
        / audio_int16.size
        * 100
    )

    return {
        "peak": peak,
        "rms": rms,
        "clipped_samples": clipped_samples,
        "clipped_percentage": clipped_percentage,
    }


def sha256_file(path):
    """Return a fingerprint identifying the exact WAV file."""

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


# ============================================================
# 5. DISPLAY SESSION INFORMATION
# ============================================================

print("=== PRIME v2 Fresh Voice Collection ===")
print()
print("Target phrase:    ", TARGET_PHRASE)
print("Recordings:       ", NUMBER_OF_RECORDINGS)
print("Seconds per file: ", RECORDING_SECONDS)
print("Microphone index: ", MICROPHONE_INDEX)
print("Microphone name:  ", microphone_name)
print("Windows API:      ", host_api_name)
print("Sample rate:      ", f"{SAMPLE_RATE} Hz")
print("Output directory: ", SESSION_DIRECTORY)
print()
print(
    "Each recording contains one assigned non-target phrase. "
    "Follow the numbered phrase plan provided before starting."
)
print(
    "Use your normal voice and normal laptop position."
)
print(
    "Wait for SPEAK NOW before saying the phrase."
)
print(
    "Do not say the attempt number."
)
print()


input(
    "Confirm that the microphone is correct, "
    "then press Enter: "
)


# ============================================================
# 6. COLLECT FIVE SEPARATE RECORDINGS
# ============================================================

recording_reports = []


for attempt_number in range(
    1,
    NUMBER_OF_RECORDINGS + 1,
):
    print()
    print(
        f"Preparing attempt "
        f"{attempt_number}/{NUMBER_OF_RECORDINGS}"
    )

    input(
        "Press Enter when you are ready "
        "for this attempt: "
    )

    for remaining in range(
        COUNTDOWN_SECONDS,
        0,
        -1,
    ):
        print(
            f"Recording starts in {remaining}..."
        )
        time.sleep(1)

    print(
        f'SPEAK NOW: say "{TARGET_PHRASE}" once.'
    )

    total_samples = (
        SAMPLE_RATE
        * RECORDING_SECONDS
    )

    recording = sd.rec(
        total_samples,
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype=SAMPLE_DTYPE,
        device=MICROPHONE_INDEX,
    )

    sd.wait()

    recording = np.asarray(
        recording,
        dtype=np.int16,
    ).reshape(-1)

    output_file = (
        SESSION_DIRECTORY
        / f"negative_control_{attempt_number:02d}.wav"
    )

    save_pcm16_wav(
        output_file,
        recording,
    )

    measurements = inspect_audio(
        recording
    )

    file_hash = sha256_file(
        output_file
    )

    report = {
        "attempt": attempt_number,
        "file": output_file.name,
        "samples": int(recording.size),
        "duration_seconds": RECORDING_SECONDS,
        "peak": measurements["peak"],
        "rms": measurements["rms"],
        "clipped_samples": (
            measurements["clipped_samples"]
        ),
        "clipped_percentage": (
            measurements["clipped_percentage"]
        ),
        "sha256": file_hash,
    }

    recording_reports.append(report)

    print("Recording saved:", output_file)
    print(
        "Peak:",
        f'{measurements["peak"]:.6f}',
    )
    print(
        "RMS:",
        f'{measurements["rms"]:.6f}',
    )
    print(
        "Clipped:",
        f'{measurements["clipped_percentage"]:.6f}%',
    )

    if measurements["peak"] < 0.02:
        print(
            "QUALITY WARNING: audio level is low."
        )
    elif measurements["rms"] < 0.003:
        print(
            "QUALITY WARNING: average audio level is low."
        )
    elif measurements["clipped_percentage"] > 0.1:
        print(
            "QUALITY WARNING: significant clipping detected."
        )
    else:
        print(
            "Initial audio-level check passed."
        )


# ============================================================
# 7. SAVE SESSION MANIFEST
# ============================================================

manifest = {
    "dataset": "PRIME v2 negative and confuser evaluation",
    "target_phrase": TARGET_PHRASE,
    "created_at": datetime.now().astimezone().isoformat(),
    "session_directory": str(SESSION_DIRECTORY),
    "microphone": {
        "index": MICROPHONE_INDEX,
        "name": microphone_name,
        "host_api": host_api_name,
    },
    "audio_format": {
        "sample_rate": SAMPLE_RATE,
        "channels": CHANNELS,
        "sample_width_bits": 16,
        "dtype": SAMPLE_DTYPE,
    },
    "recordings": recording_reports,
}

MANIFEST_PATH.write_text(
    json.dumps(
        manifest,
        indent=2,
    ),
    encoding="utf-8",
)


# ============================================================
# 8. FINAL REPORT
# ============================================================

print()
print("=== Collection Report ===")
print("Session:", SESSION_DIRECTORY)
print("Manifest:", MANIFEST_PATH)
print(
    "WAV files:",
    len(recording_reports),
)
print()

for report in recording_reports:
    print(
        f'{report["file"]}'
        f' | peak={report["peak"]:.6f}'
        f' | rms={report["rms"]:.6f}'
        f' | clipped='
        f'{report["clipped_percentage"]:.6f}%'
    )

print()
print(
    "Fresh PRIME v2 voice collection completed."
)
print(
    "No previous voice recordings were used."
)