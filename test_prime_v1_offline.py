from pathlib import Path
import argparse
import hashlib
import wave

from openwakeword.model import Model


# ============================================================
# 1. COMMAND-LINE ARGUMENTS
# ============================================================

parser = argparse.ArgumentParser(
    description=(
        "Evaluate the trained PRIME OpenWakeWord model "
        "against a 16 kHz mono PCM16 WAV recording."
    )
)

parser.add_argument(
    "audio_file",
    nargs="?",
    default="hey_prime_calibration.wav",
    help=(
        "WAV file to evaluate. Relative paths are resolved "
        "from D:\\PRIME_AI."
    ),
)

arguments = parser.parse_args()


# ============================================================
# 2. PROJECT AND MODEL PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent

MODEL_DIRECTORY = (
    PROJECT_ROOT
    / "models"
    / "wake_word"
    / "openwakeword"
)

WAKEWORD_MODEL = (
    MODEL_DIRECTORY
    / "hey_prime_v1.onnx"
)

MELSPECTROGRAM_MODEL = (
    MODEL_DIRECTORY
    / "melspectrogram.onnx"
)

EMBEDDING_MODEL = (
    MODEL_DIRECTORY
    / "embedding_model.onnx"
)

EXPECTED_MODEL_SHA256 = (
    "7fae612348d23e643751fac0aafab6e"
    "97c4f2637c392b40ceb5bfe9f01de280c"
)


requested_audio = Path(arguments.audio_file)

if not requested_audio.is_absolute():
    requested_audio = (
        PROJECT_ROOT / requested_audio
    )

AUDIO_FILE = requested_audio.resolve()


# ============================================================
# 3. AUDIO AND DETECTION SETTINGS
# ============================================================

REQUIRED_SAMPLE_RATE = 16000
REQUIRED_CHANNELS = 1
REQUIRED_SAMPLE_WIDTH = 2

# OpenWakeWord receives 1,280 samples every cycle.
#
# 1,280 / 16,000 = 0.08 seconds
FRAME_SIZE = 1280

FRAME_DURATION_SECONDS = (
    FRAME_SIZE / REQUIRED_SAMPLE_RATE
)

# Silence helps initialize and flush the streaming feature
# pipeline at the beginning and end of a recording.
PADDING_SECONDS = 1

# Selected from the synthetic threshold sweep.
CANDIDATE_THRESHOLD = 0.0200

# These additional thresholds let us compare sensitivity.
ANALYSIS_THRESHOLDS = [
    0.0100,
    0.0200,
    0.0300,
    0.0500,
    0.1000,
    0.5000,
]

# Threshold-positive frames close together normally belong
# to the same spoken phrase. Group them into one event.
EVENT_CLUSTER_GAP_SECONDS = 0.75


# ============================================================
# 4. VERIFY REQUIRED FILES
# ============================================================

required_files = [
    WAKEWORD_MODEL,
    MELSPECTROGRAM_MODEL,
    EMBEDDING_MODEL,
    AUDIO_FILE,
]

missing_files = [
    path
    for path in required_files
    if not path.is_file()
]

if missing_files:
    missing_text = "\n".join(
        f"  - {path}"
        for path in missing_files
    )

    raise FileNotFoundError(
        "Required files are missing:\n"
        f"{missing_text}"
    )


# ============================================================
# 5. VERIFY MODEL IDENTITY
# ============================================================

model_hash = hashlib.sha256(
    WAKEWORD_MODEL.read_bytes()
).hexdigest()

if model_hash.lower() != EXPECTED_MODEL_SHA256:
    raise RuntimeError(
        "The model checksum does not match the trained "
        "PRIME v1 model.\n"
        f"Expected: {EXPECTED_MODEL_SHA256}\n"
        f"Found:    {model_hash}"
    )


# ============================================================
# 6. INSPECT THE WAV FILE
# ============================================================

with wave.open(str(AUDIO_FILE), "rb") as wav_file:
    sample_rate = wav_file.getframerate()
    channels = wav_file.getnchannels()
    sample_width = wav_file.getsampwidth()
    frame_count = wav_file.getnframes()

duration_seconds = frame_count / sample_rate


print("=== PRIME v1 Offline Audio Evaluation ===")
print()
print("Model:", WAKEWORD_MODEL)
print("Model SHA-256:", model_hash)
print("Audio:", AUDIO_FILE)
print("Sample rate:", f"{sample_rate} Hz")
print("Channels:", channels)
print("Sample width:", f"{sample_width * 8} bits")
print("Duration:", f"{duration_seconds:.2f} seconds")
print("Candidate threshold:", CANDIDATE_THRESHOLD)
print()


if sample_rate != REQUIRED_SAMPLE_RATE:
    raise ValueError(
        "The recording must use a 16,000 Hz sample rate. "
        f"Found {sample_rate} Hz."
    )

if channels != REQUIRED_CHANNELS:
    raise ValueError(
        "The recording must be mono. "
        f"Found {channels} channels."
    )

if sample_width != REQUIRED_SAMPLE_WIDTH:
    raise ValueError(
        "The recording must use signed 16-bit PCM. "
        f"Found {sample_width * 8}-bit audio."
    )


# ============================================================
# 7. LOAD THE OPENWAKEWORD PIPELINE
# ============================================================

print("Loading PRIME and foundation models...")

model = Model(
    wakeword_models=[
        str(WAKEWORD_MODEL)
    ],

    inference_framework="onnx",

    melspec_model_path=str(
        MELSPECTROGRAM_MODEL
    ),

    embedding_model_path=str(
        EMBEDDING_MODEL
    ),

    # Disable VAD during classifier calibration.
    # VAD will be evaluated separately during live testing.
    vad_threshold=0.0,

    ncpu=1,
)

print("Models loaded successfully.")
print()


# ============================================================
# 8. RUN STREAMING-STYLE INFERENCE
# ============================================================

predictions = model.predict_clip(
    str(AUDIO_FILE),
    padding=PADDING_SECONDS,
    chunk_size=FRAME_SIZE,
)

if not predictions:
    raise RuntimeError(
        "OpenWakeWord returned no prediction frames."
    )

model_labels = list(
    predictions[0].keys()
)

if not model_labels:
    raise RuntimeError(
        "The predictions contain no model label."
    )

model_label = model_labels[0]

scores = [
    float(
        frame_prediction.get(
            model_label,
            0.0,
        )
    )
    for frame_prediction in predictions
]


# ============================================================
# 9. CONVERT FRAME NUMBERS TO AUDIO TIMES
# ============================================================

def frame_to_audio_time(frame_number):
    """
    Convert the prediction-frame number to approximate time
    inside the original recording.

    The added one-second beginning padding is subtracted.
    """

    return (
        frame_number
        * FRAME_DURATION_SECONDS
        - PADDING_SECONDS
    )


def valid_audio_time(audio_time):
    """Return True only for time inside the original WAV."""

    return (
        0.0
        <= audio_time
        <= duration_seconds
    )


# ============================================================
# 10. GROUP NEARBY FRAMES INTO DETECTION EVENTS
# ============================================================

def detection_events(threshold):
    """
    Return one representative event for each cluster of
    threshold-positive frames.

    Each returned value is:
        (event_time, highest_score_in_cluster)
    """

    hits = []

    for frame_number, score in enumerate(scores):
        audio_time = frame_to_audio_time(
            frame_number
        )

        if (
            valid_audio_time(audio_time)
            and score >= threshold
        ):
            hits.append(
                (audio_time, score)
            )

    if not hits:
        return []

    clusters = [
        [hits[0]]
    ]

    for hit in hits[1:]:
        previous_hit = clusters[-1][-1]

        time_gap = (
            hit[0] - previous_hit[0]
        )

        if time_gap <= EVENT_CLUSTER_GAP_SECONDS:
            clusters[-1].append(hit)
        else:
            clusters.append([hit])

    events = []

    for cluster in clusters:
        strongest_hit = max(
            cluster,
            key=lambda item: item[1],
        )

        events.append(strongest_hit)

    return events


# ============================================================
# 11. CALCULATE THE STRONGEST SCORES
# ============================================================

valid_scored_frames = []

for frame_number, score in enumerate(scores):
    audio_time = frame_to_audio_time(
        frame_number
    )

    if valid_audio_time(audio_time):
        valid_scored_frames.append(
            (
                frame_number,
                audio_time,
                score,
            )
        )

if not valid_scored_frames:
    raise RuntimeError(
        "There were no prediction frames inside "
        "the original audio timeline."
    )

strongest_frames = sorted(
    valid_scored_frames,
    key=lambda item: item[2],
    reverse=True,
)[:10]

highest_frame, highest_time, highest_score = (
    strongest_frames[0]
)


# ============================================================
# 12. DISPLAY SCORE SUMMARY
# ============================================================

print("=== Score Summary ===")
print()
print("Detected model label:", model_label)
print("Total prediction frames:", len(scores))
print(
    "Frames inside original audio:",
    len(valid_scored_frames),
)
print("Highest score:", f"{highest_score:.6f}")
print(
    "Highest-score time:",
    f"{highest_time:.2f} seconds",
)
print()

print("Ten strongest frames:")

for frame_number, audio_time, score in strongest_frames:
    print(
        f"  Frame {frame_number:4d}"
        f" | Time {audio_time:6.2f}s"
        f" | Score {score:.6f}"
    )


# ============================================================
# 13. COMPARE THRESHOLDS
# ============================================================

print()
print("=== Threshold Comparison ===")
print(
    "Threshold | Positive Frames | Detection Events | "
    "Event Times"
)
print("-" * 74)

for threshold in ANALYSIS_THRESHOLDS:
    positive_frame_count = sum(
        score >= threshold
        for _, _, score in valid_scored_frames
    )

    events = detection_events(
        threshold
    )

    if events:
        event_times = ", ".join(
            f"{event_time:.2f}s"
            for event_time, _ in events
        )
    else:
        event_times = "<none>"

    print(
        f"{threshold:9.4f} | "
        f"{positive_frame_count:15d} | "
        f"{len(events):16d} | "
        f"{event_times}"
    )


# ============================================================
# 14. CANDIDATE-THRESHOLD REPORT
# ============================================================

candidate_events = detection_events(
    CANDIDATE_THRESHOLD
)

print()
print(
    "=== Candidate Threshold "
    f"{CANDIDATE_THRESHOLD:.4f} ==="
)

if candidate_events:
    print(
        "WAKE WORD DETECTED:",
        len(candidate_events),
        "event(s)",
    )

    for event_number, (event_time, score) in enumerate(
        candidate_events,
        start=1,
    ):
        print(
            f"  Event {event_number}:"
            f" time={event_time:.2f}s,"
            f" peak_score={score:.6f}"
        )
else:
    print(
        "WAKE WORD NOT DETECTED at the "
        "candidate threshold."
    )

print()
print("Offline PRIME evaluation completed.")

