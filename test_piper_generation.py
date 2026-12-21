from pathlib import Path
import os
import shutil
import sys
import wave

import numpy as np


# ---------------------------------------------------------
# 1. PATH CONFIGURATION
# ---------------------------------------------------------

# This script is stored in:
# /home/onkar/prime_training
TRAINING_ROOT = Path(__file__).resolve().parent

PIPER_ROOT = (
    TRAINING_ROOT
    / "sources"
    / "piper-sample-generator"
)

PIPER_MODEL = (
    PIPER_ROOT
    / "models"
    / "en_US-libritts_r-medium.pt"
)

# Keep the main generation result inside Linux because the
# Linux filesystem is faster for future bulk generation.
LINUX_OUTPUT_DIR = (
    TRAINING_ROOT
    / "output"
    / "pronunciation_tests"
)

# Copy the test clip to Windows so it is easy to play.
WINDOWS_OUTPUT_DIR = Path(
    "/mnt/d/PRIME_AI/training_audio"
)

OUTPUT_FILENAME = "hey_prime_piper_test.wav"

TARGET_TEXT = "hey prime"

EXPECTED_MODEL_SIZE = 204089915


# ---------------------------------------------------------
# 2. VERIFY THE PIPER MODEL
# ---------------------------------------------------------

if not PIPER_MODEL.exists():
    raise FileNotFoundError(
        f"Piper model not found:\n{PIPER_MODEL}"
    )

actual_model_size = PIPER_MODEL.stat().st_size

if actual_model_size != EXPECTED_MODEL_SIZE:
    raise RuntimeError(
        "The Piper model has an unexpected size.\n"
        f"Expected: {EXPECTED_MODEL_SIZE} bytes\n"
        f"Actual:   {actual_model_size} bytes"
    )


# ---------------------------------------------------------
# 3. CREATE OUTPUT DIRECTORIES
# ---------------------------------------------------------

LINUX_OUTPUT_DIR.mkdir(
    parents=True,
    exist_ok=True,
)

WINDOWS_OUTPUT_DIR.mkdir(
    parents=True,
    exist_ok=True,
)


# ---------------------------------------------------------
# 4. IMPORT THE GENERATOR SOURCE
# ---------------------------------------------------------

# The generator is cloned source code, so its directory
# must be added to Python's module-search path.
sys.path.insert(0, str(PIPER_ROOT))

from generate_samples import generate_samples


# ---------------------------------------------------------
# 5. GENERATE ONE SYNTHETIC CLIP
# ---------------------------------------------------------

print("=== PRIME Piper Pronunciation Test ===")
print()
print(f"Target text: {TARGET_TEXT}")
print(f"Piper model: {PIPER_MODEL}")
print(f"Linux output: {LINUX_OUTPUT_DIR}")
print()
print("Generating one synthetic example...")

# The Piper generator expects its models directory relative
# to the piper-sample-generator source directory.
previous_directory = Path.cwd()

try:
    os.chdir(PIPER_ROOT)

    generate_samples(
        text=TARGET_TEXT,

        # Only one sample for the pronunciation test.
        max_samples=1,

        # 1.1 makes the phrase slightly slower and clearer.
        length_scales=[1.1],

        # These introduce natural variation into the voice.
        noise_scales=[0.7],
        noise_scale_ws=[0.7],

        output_dir=str(LINUX_OUTPUT_DIR),

        # Batch size 1 uses minimal VRAM.
        batch_size=1,

        # If GPU memory is insufficient, reduce the batch
        # automatically instead of crashing.
        auto_reduce_batch_size=True,

        file_names=[OUTPUT_FILENAME],
    )

finally:
    # Always restore the original directory, even if Piper
    # raises an exception.
    os.chdir(previous_directory)


# ---------------------------------------------------------
# 6. VERIFY THE GENERATED WAV
# ---------------------------------------------------------

generated_file = LINUX_OUTPUT_DIR / OUTPUT_FILENAME

if not generated_file.exists():
    raise RuntimeError(
        "Piper finished without creating the expected WAV:\n"
        f"{generated_file}"
    )

with wave.open(str(generated_file), "rb") as wav_file:
    channels = wav_file.getnchannels()
    sample_rate = wav_file.getframerate()
    sample_width = wav_file.getsampwidth()
    frame_count = wav_file.getnframes()
    raw_audio = wav_file.readframes(frame_count)

duration = frame_count / sample_rate

if sample_width == 2:
    audio = (
        np.frombuffer(raw_audio, dtype=np.int16)
        .astype(np.float32)
        / 32768.0
    )

    peak = float(np.max(np.abs(audio)))
    rms = float(np.sqrt(np.mean(np.square(audio))))
else:
    peak = None
    rms = None


# ---------------------------------------------------------
# 7. COPY THE TEST TO WINDOWS
# ---------------------------------------------------------

windows_file = WINDOWS_OUTPUT_DIR / OUTPUT_FILENAME

shutil.copyfile(
    generated_file,
    windows_file,
)


# ---------------------------------------------------------
# 8. PRINT THE REPORT
# ---------------------------------------------------------

print()
print("=== Generated Audio Report ===")
print(f"Linux file:  {generated_file}")
print(f"Windows file: {windows_file}")
print(f"Channels:    {channels}")
print(f"Sample rate: {sample_rate} Hz")
print(f"Sample width:{sample_width * 8} bits")
print(f"Duration:    {duration:.2f} seconds")

if peak is not None:
    print(f"Peak:        {peak:.4f}")
    print(f"RMS:         {rms:.4f}")

print()
print("Piper pronunciation test completed.")