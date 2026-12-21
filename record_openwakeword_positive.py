from pathlib import Path
import time
import wave

import numpy as np
import sounddevice as sd


# ---------------------------------------------------------
# 1. RECORDING SETTINGS
# ---------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent

OUTPUT_FILE = PROJECT_ROOT / "hey_jarvis_positive.wav"

SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH = 2
DURATION_SECONDS = 8

# We use a name instead of a fixed device number because
# Windows microphone numbers can change after a restart
# or when USB devices are connected and disconnected.
MICROPHONE_NAME = "Microphone Array"


# ---------------------------------------------------------
# 2. FIND THE LAPTOP MICROPHONE
# ---------------------------------------------------------

def find_microphone(name_fragment):
    """
    Find an input device whose name contains name_fragment.

    If Windows exposes the same microphone through multiple
    audio systems, prefer MME because it previously worked
    correctly with this laptop microphone.
    """

    candidates = []

    for device_index, device_info in enumerate(sd.query_devices()):
        device_name = str(device_info["name"])
        input_channels = int(device_info["max_input_channels"])

        # Ignore speakers and other output-only devices.
        if input_channels <= 0:
            continue

        # Ignore input devices that do not contain
        # "Microphone Array" in their name.
        if name_fragment.lower() not in device_name.lower():
            continue

        host_api_index = int(device_info["hostapi"])
        host_api_info = sd.query_hostapis(host_api_index)
        host_api_name = str(host_api_info["name"])

        # Lower priority number means a better candidate.
        if host_api_name == "MME":
            priority = 0
        elif "WASAPI" in host_api_name:
            priority = 1
        elif "DirectSound" in host_api_name:
            priority = 2
        else:
            priority = 3

        candidates.append(
            (
                priority,
                device_index,
                device_name,
                host_api_name,
            )
        )

    if not candidates:
        raise RuntimeError(
            f'No input microphone containing "{name_fragment}" '
            "was found."
        )

    # Sort using priority first and device number second.
    candidates.sort()

    _, device_index, device_name, host_api_name = candidates[0]

    return device_index, device_name, host_api_name


microphone_index, microphone_name, host_api = find_microphone(
    MICROPHONE_NAME
)


# ---------------------------------------------------------
# 3. SHOW RECORDING INFORMATION
# ---------------------------------------------------------

print("=== OpenWakeWord Positive-Control Recorder ===")
print()
print(f"Microphone index: {microphone_index}")
print(f"Microphone name:  {microphone_name}")
print(f"Windows audio API: {host_api}")
print(f"Sample rate:      {SAMPLE_RATE} Hz")
print(f"Duration:         {DURATION_SECONDS} seconds")
print(f"Output file:      {OUTPUT_FILE}")
print()

print('During recording, say "Hey Jarvis" three times.')
print("Use your normal speaking voice with a short pause each time.")
print()

for countdown in range(3, 0, -1):
    print(f"Recording starts in {countdown}...")
    time.sleep(1)

print()
print('Recording now — say "Hey Jarvis" three times.')


# ---------------------------------------------------------
# 4. CAPTURE AUDIO
# ---------------------------------------------------------

sample_count = SAMPLE_RATE * DURATION_SECONDS

audio = sd.rec(
    frames=sample_count,
    samplerate=SAMPLE_RATE,
    channels=CHANNELS,
    dtype="int16",
    device=microphone_index,
    blocking=True,
)

print("Recording completed.")


# ---------------------------------------------------------
# 5. SAVE STANDARD 16-BIT PCM WAV
# ---------------------------------------------------------

with wave.open(str(OUTPUT_FILE), "wb") as wav_file:
    wav_file.setnchannels(CHANNELS)
    wav_file.setsampwidth(SAMPLE_WIDTH)
    wav_file.setframerate(SAMPLE_RATE)
    wav_file.writeframes(audio.tobytes())


# ---------------------------------------------------------
# 6. MEASURE RECORDING VOLUME
# ---------------------------------------------------------

# Convert signed 16-bit samples from approximately
# -32768...32767 into approximately -1.0...1.0.
normalized_audio = audio.astype(np.float32) / 32768.0

peak = float(np.max(np.abs(normalized_audio)))

rms = float(
    np.sqrt(
        np.mean(
            np.square(normalized_audio)
        )
    )
)

print()
print("=== Recording Report ===")
print(f"Saved: {OUTPUT_FILE}")
print(f"Peak:  {peak:.4f}")
print(f"RMS:   {rms:.4f}")

if peak < 0.02:
    print(
        "WARNING: The recording is probably too quiet."
    )
elif peak >= 0.98:
    print(
        "WARNING: The recording may be clipping because "
        "the microphone level is too high."
    )
else:
    print(
        "Audio level looks suitable for wake-word testing."
    )