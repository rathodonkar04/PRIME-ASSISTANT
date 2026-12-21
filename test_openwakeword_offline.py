from pathlib import Path
import sys
import wave

from openwakeword.model import Model


# ---------------------------------------------------------
# 1. PROJECT AND FILE LOCATIONS
# ---------------------------------------------------------

# __file__ means the current Python file.
# resolve() converts it to a complete absolute path.
# parent gives us the folder containing this script:
# D:\PRIME_AI
PROJECT_ROOT = Path(__file__).resolve().parent

# Folder containing the downloaded OpenWakeWord models.
MODEL_DIR = (
    PROJECT_ROOT
    / "models"
    / "wake_word"
    / "openwakeword"
)

# Temporary wake-word classifier.
WAKEWORD_MODEL = MODEL_DIR / "hey_jarvis_v0.1.onnx"

# OpenWakeWord foundation models.
MELSPEC_MODEL = MODEL_DIR / "melspectrogram.onnx"
EMBEDDING_MODEL = MODEL_DIR / "embedding_model.onnx"

# Existing recording containing your spoken "Hey Prime" examples.
# Use the calibration recording when no filename is provided.
DEFAULT_AUDIO_FILE = (
    PROJECT_ROOT / "hey_prime_calibration.wav"
)

# Only zero or one command-line filename is allowed.
if len(sys.argv) > 2:
    raise SystemExit(
        "Usage: python test_openwakeword_offline.py "
        "[audio_file.wav]"
    )

if len(sys.argv) == 2:
    requested_audio_file = Path(sys.argv[1])

    # If only a filename was provided, look for it inside
    # D:\PRIME_AI.
    if not requested_audio_file.is_absolute():
        requested_audio_file = (
            PROJECT_ROOT / requested_audio_file
        )

    AUDIO_FILE = requested_audio_file.resolve()

else:
    AUDIO_FILE = DEFAULT_AUDIO_FILE


# ---------------------------------------------------------
# 2. AUDIO AND DETECTION SETTINGS
# ---------------------------------------------------------

# OpenWakeWord expects 16,000 audio samples every second.
REQUIRED_SAMPLE_RATE = 16000

# One channel means mono audio.
REQUIRED_CHANNELS = 1

# Two bytes per sample means signed 16-bit PCM audio.
REQUIRED_SAMPLE_WIDTH = 2

# OpenWakeWord processes 1,280 samples at a time.
# 1280 / 16000 = 0.08 seconds, or 80 milliseconds.
FRAME_SIZE = 1280

# predict_clip() adds one second of silence before and after
# the recording. This lets the streaming feature extractor
# initialize properly.
PADDING_SECONDS = 1

# This is only an initial reference threshold.
# We will calibrate PRIME's real threshold later.
REFERENCE_THRESHOLD = 0.50


# ---------------------------------------------------------
# 3. CHECK THAT EVERY REQUIRED FILE EXISTS
# ---------------------------------------------------------

required_files = [
    WAKEWORD_MODEL,
    MELSPEC_MODEL,
    EMBEDDING_MODEL,
    AUDIO_FILE,
]

missing_files = [
    path for path in required_files if not path.exists()
]

if missing_files:
    missing_text = "\n".join(
        f"  - {path}" for path in missing_files
    )

    raise FileNotFoundError(
        "The following required files are missing:\n"
        f"{missing_text}"
    )


# ---------------------------------------------------------
# 4. INSPECT AND VALIDATE THE WAV FILE
# ---------------------------------------------------------

with wave.open(str(AUDIO_FILE), "rb") as wav_file:
    sample_rate = wav_file.getframerate()
    channels = wav_file.getnchannels()
    sample_width = wav_file.getsampwidth()
    frame_count = wav_file.getnframes()

duration_seconds = frame_count / sample_rate

print("=== PRIME OpenWakeWord Offline Test ===")
print()
print(f"Audio file:   {AUDIO_FILE}")
print(f"Sample rate:  {sample_rate} Hz")
print(f"Channels:     {channels}")
print(f"Sample width: {sample_width * 8} bits")
print(f"Duration:     {duration_seconds:.2f} seconds")
print()

# Stop immediately if the WAV does not have the format
# expected by OpenWakeWord.
if sample_rate != REQUIRED_SAMPLE_RATE:
    raise ValueError(
        f"The recording must be {REQUIRED_SAMPLE_RATE} Hz, "
        f"but it is {sample_rate} Hz."
    )

if channels != REQUIRED_CHANNELS:
    raise ValueError(
        f"The recording must be mono, but it has "
        f"{channels} channels."
    )

if sample_width != REQUIRED_SAMPLE_WIDTH:
    raise ValueError(
        "The recording must contain 16-bit PCM audio, "
        f"but it contains {sample_width * 8}-bit audio."
    )


# ---------------------------------------------------------
# 5. LOAD THE OPENWAKEWORD PIPELINE
# ---------------------------------------------------------

print("Loading OpenWakeWord models...")

model = Model(
    # This is the classifier being tested.
    wakeword_models=[str(WAKEWORD_MODEL)],

    # Explicitly use ONNX Runtime on Windows.
    inference_framework="onnx",

    # Explicit paths prevent OpenWakeWord from searching
    # another default download directory.
    melspec_model_path=str(MELSPEC_MODEL),
    embedding_model_path=str(EMBEDDING_MODEL),

    # Disable voice-activity filtering for this raw model test.
    # We want to inspect the classifier score directly.
    vad_threshold=0.0,

    # Use one CPU thread for predictable initial testing.
    ncpu=1,
)

print("Models loaded successfully.")
print()


# ---------------------------------------------------------
# 6. PROCESS THE RECORDING AS STREAMING AUDIO
# ---------------------------------------------------------

predictions = model.predict_clip(
    str(AUDIO_FILE),

    # Add one second of silence before and after the file.
    padding=PADDING_SECONDS,

    # Send 80 milliseconds of audio per prediction cycle.
    chunk_size=FRAME_SIZE,
)

if not predictions:
    raise RuntimeError(
        "OpenWakeWord returned no predictions."
    )

# Each prediction is a dictionary similar to:
# {"hey_jarvis_v0.1": 0.0042}
model_labels = list(predictions[0].keys())

if not model_labels:
    raise RuntimeError(
        "The prediction result does not contain a model label."
    )

model_label = model_labels[0]

# Extract only the numerical score from every processed frame.
scores = [
    float(frame_prediction.get(model_label, 0.0))
    for frame_prediction in predictions
]


# ---------------------------------------------------------
# 7. ANALYZE THE RESULTS
# ---------------------------------------------------------

highest_score = max(scores)
highest_frame = scores.index(highest_score)

frame_duration = FRAME_SIZE / REQUIRED_SAMPLE_RATE

# The processing timeline includes one second of added silence.
# Subtract it to estimate the time inside the original recording.
highest_score_time = max(
    0.0,
    highest_frame * frame_duration - PADDING_SECONDS,
)

frames_above_threshold = sum(
    score >= REFERENCE_THRESHOLD for score in scores
)

# Find the five strongest predictions.
top_five = sorted(
    enumerate(scores),
    key=lambda item: item[1],
    reverse=True,
)[:5]


# ---------------------------------------------------------
# 8. DISPLAY THE REPORT
# ---------------------------------------------------------

print("=== Prediction Results ===")
print()
print(f"Detected model label: {model_label}")
print(f"Frames evaluated:     {len(scores)}")
print(f"Highest score:        {highest_score:.6f}")
print(f"Approximate time:     {highest_score_time:.2f} seconds")
print(
    f"Frames at or above {REFERENCE_THRESHOLD:.2f}: "
    f"{frames_above_threshold}"
)
print()

print("Five highest frame scores:")

for frame_number, score in top_five:
    audio_time = max(
        0.0,
        frame_number * frame_duration - PADDING_SECONDS,
    )

    print(
        f"  Time {audio_time:6.2f}s"
        f" | Score {score:.6f}"
    )

print()

if highest_score >= REFERENCE_THRESHOLD:
    print(
        "THRESHOLD CROSSED: "
        "the wake-word model detected its target phrase."
    )
else:
    print(
        "THRESHOLD NOT CROSSED: "
        "the wake-word model did not detect its target phrase."
    )