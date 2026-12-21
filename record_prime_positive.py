from pathlib import Path
import time
import wave

import numpy as np
import sounddevice as sd


# ============================================================
# RECORDING CONFIGURATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent

OUTPUT_DIRECTORY = (
    PROJECT_ROOT
    / "recordings"
    / "wake_word"
    / "positive"
)

OUTPUT_FILE = (
    OUTPUT_DIRECTORY
    / "hey_prime_positive_01.wav"
)

# Current Intel laptop microphone index.
MICROPHONE_INDEX = 2

SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_DTYPE = "int16"

DURATION_SECONDS = 15
PHRASE_COUNT = 5
COUNTDOWN_SECONDS = 3


# ============================================================
# VERIFY THE MICROPHONE
# ============================================================

device = sd.query_devices(
    MICROPHONE_INDEX,
    "input",
)

host_api = sd.query_hostapis(
    device["hostapi"]
)

microphone_name = device["name"]
host_api_name = host_api["name"]

if device["max_input_channels"] < CHANNELS:
    raise RuntimeError(
        "The selected device has no usable input channel."
    )

sd.check_input_settings(
    device=MICROPHONE_INDEX,
    samplerate=SAMPLE_RATE,
    channels=CHANNELS,
    dtype=SAMPLE_DTYPE,
)


# ============================================================
# PREPARE OUTPUT DIRECTORY
# ============================================================

OUTPUT_DIRECTORY.mkdir(
    parents=True,
    exist_ok=True,
)


# ============================================================
# DISPLAY RECORDING INSTRUCTIONS
# ============================================================

print("=== PRIME Personal Positive Recorder ===")
print()
print("Microphone index:", MICROPHONE_INDEX)
print("Microphone name: ", microphone_name)
print("Windows API:     ", host_api_name)
print("Sample rate:     ", f"{SAMPLE_RATE} Hz")
print("Channels:        ", CHANNELS)
print("Sample format:   ", SAMPLE_DTYPE)
print("Duration:        ", f"{DURATION_SECONDS} seconds")
print("Output:          ", OUTPUT_FILE)
print()
print(
    f"Say \"Hey Prime\" {PHRASE_COUNT} times."
)
print(
    "Use your normal speaking voice and normal laptop position."
)
print(
    "Leave approximately two seconds of silence "
    "between attempts."
)
print(
    "Do not say attempt numbers aloud."
)
print()

input(
    "Confirm that the microphone name is correct, "
    "then press Enter to begin: "
)


# ============================================================
# COUNTDOWN
# ============================================================

for remaining in range(
    COUNTDOWN_SECONDS,
    0,
    -1,
):
    print(
        f"Recording starts in {remaining}..."
    )
    time.sleep(1)


# ============================================================
# RECORD AUDIO
# ============================================================

print()
print(
    "Recording now — say \"Hey Prime\" ten times."
)

frame_count = (
    SAMPLE_RATE * DURATION_SECONDS
)

recording = sd.rec(
    frame_count,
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


# ============================================================
# SAVE STANDARD PCM16 WAV
# ============================================================

with wave.open(
    str(OUTPUT_FILE),
    "wb",
) as wav_file:
    wav_file.setnchannels(CHANNELS)
    wav_file.setsampwidth(2)
    wav_file.setframerate(SAMPLE_RATE)

    wav_file.writeframes(
        recording.astype(
            "<i2",
            copy=False,
        ).tobytes()
    )


# ============================================================
# AUDIO-QUALITY REPORT
# ============================================================

normalized_audio = (
    recording.astype(np.float32)
    / 32768.0
)

peak = float(
    np.max(
        np.abs(normalized_audio)
    )
)

rms = float(
    np.sqrt(
        np.mean(
            normalized_audio ** 2
        )
    )
)

clipped_samples = int(
    np.count_nonzero(
        np.abs(
            recording.astype(np.int32)
        ) >= 32767
    )
)

clipped_percentage = (
    clipped_samples
    / recording.size
    * 100
)


print()
print("Recording completed.")
print()
print("=== Recording Report ===")
print("Saved:", OUTPUT_FILE)
print("Samples:", recording.size)
print("Duration:", f"{DURATION_SECONDS:.2f} seconds")
print("Peak:", f"{peak:.6f}")
print("RMS:", f"{rms:.6f}")
print("Clipped samples:", clipped_samples)
print(
    "Clipped percentage:",
    f"{clipped_percentage:.6f}%",
)

if peak < 0.02:
    print(
        "WARNING: recording level is very low."
    )
elif clipped_percentage > 0.1:
    print(
        "WARNING: significant clipping was detected."
    )
else:
    print(
        "Audio level looks suitable for testing."
    )

print()
print("Personal positive recording completed.")