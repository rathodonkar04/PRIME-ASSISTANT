"""Production OpenWakeWord listener for the personalized PRIME v2 model."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import sounddevice as sd
from openwakeword.model import Model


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

# Verified Intel Microphone Array used for training and live validation.
DEFAULT_INPUT_DEVICE = 2

SAMPLE_RATE = 16_000
CHANNELS = 1
SAMPLE_DTYPE = "int16"
FRAME_SIZE = 1_280

# Validated using unseen personal positives, confusers and live audio.
DETECTION_THRESHOLD = 0.7000
REQUIRED_CONSECUTIVE_FRAMES = 2


@dataclass(frozen=True)
class WakeWordDetection:
    """Information returned after a confirmed wake-word event."""

    label: str
    peak_score: float


class PrimeWakeWordDetector:
    """Wait for the personalized PRIME v2 wake phrase."""

    def __init__(
        self,
        input_device: int = DEFAULT_INPUT_DEVICE,
        threshold: float = DETECTION_THRESHOLD,
        required_consecutive_frames: int = (
            REQUIRED_CONSECUTIVE_FRAMES
        ),
    ) -> None:
        if not 0.0 < threshold <= 1.0:
            raise ValueError(
                "Wake-word threshold must be greater than 0 "
                "and no greater than 1."
            )

        if required_consecutive_frames < 1:
            raise ValueError(
                "At least one consecutive frame is required."
            )

        self.input_device = input_device
        self.threshold = float(threshold)
        self.required_consecutive_frames = int(
            required_consecutive_frames
        )

        self.model_hash = self._validate_model_files()
        self.microphone_info = self._validate_microphone()

        print("Loading personalized PRIME wake-word model...")

        self.model = Model(
            wakeword_models=[str(WAKEWORD_MODEL)],
            inference_framework="onnx",
            melspec_model_path=str(MELSPECTROGRAM_MODEL),
            embedding_model_path=str(EMBEDDING_MODEL),
            vad_threshold=0.0,
            ncpu=1,
        )

        self.model_label: str | None = None

        print("Personalized wake-word model ready.")

    @staticmethod
    def _validate_model_files() -> str:
        """Validate required files and return the v2 model checksum."""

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
                "The PRIME v2 model checksum is incorrect.\n"
                f"Expected: {EXPECTED_MODEL_SHA256}\n"
                f"Found:    {model_hash}"
            )

        return model_hash

    def _validate_microphone(self) -> dict:
        """Validate and return the selected input-device details."""

        microphone = sd.query_devices(
            self.input_device,
            "input",
        )

        if int(microphone["max_input_channels"]) < CHANNELS:
            raise RuntimeError(
                f"Device {self.input_device} has no usable "
                "input channel."
            )

        sd.check_input_settings(
            device=self.input_device,
            channels=CHANNELS,
            samplerate=SAMPLE_RATE,
            dtype=SAMPLE_DTYPE,
        )

        return dict(microphone)

    def _reset_model(self) -> None:
        """Clear feature and prediction history before listening."""

        reset = getattr(self.model, "reset", None)

        if callable(reset):
            reset()

    def _extract_score(
        self,
        prediction: dict,
    ) -> tuple[str, float]:
        """Extract and validate the classifier's single score."""

        if not prediction:
            raise RuntimeError(
                "OpenWakeWord returned no prediction."
            )

        if self.model_label is None:
            labels = list(prediction.keys())

            if len(labels) != 1:
                raise RuntimeError(
                    "Expected one wake-word label, found: "
                    f"{labels}"
                )

            self.model_label = labels[0]

        if self.model_label not in prediction:
            raise RuntimeError(
                "Prediction is missing the expected model "
                f"label: {self.model_label}"
            )

        score = float(prediction[self.model_label])

        if not np.isfinite(score):
            raise RuntimeError(
                "OpenWakeWord returned a non-finite score: "
                f"{score}"
            )

        return self.model_label, score

    def wait_for_wake_word(self) -> WakeWordDetection:
        """Block until two adjacent frames confirm "Hey Prime"."""

        self._reset_model()

        consecutive_frames = 0
        streak_peak = 0.0

        # The stream is deliberately local to this method. It closes
        # before PRIME opens the microphone to record the command.
        with sd.InputStream(
            device=self.input_device,
            channels=CHANNELS,
            samplerate=SAMPLE_RATE,
            dtype=SAMPLE_DTYPE,
            blocksize=FRAME_SIZE,
        ) as microphone:
            while True:
                samples, overflowed = microphone.read(FRAME_SIZE)

                if overflowed:
                    print(
                        "\nWarning: wake-word microphone "
                        "audio overflowed.",
                        flush=True,
                    )

                audio_frame = np.asarray(
                    samples,
                    dtype=np.int16,
                ).reshape(-1)

                prediction = self.model.predict(audio_frame)
                label, score = self._extract_score(prediction)

                if score >= self.threshold:
                    consecutive_frames += 1
                    streak_peak = max(streak_peak, score)

                    if (
                        consecutive_frames
                        >= self.required_consecutive_frames
                    ):
                        return WakeWordDetection(
                            label=label,
                            peak_score=streak_peak,
                        )
                else:
                    consecutive_frames = 0
                    streak_peak = 0.0


def main() -> None:
    """Run one standalone production-detector check."""

    print("=== PRIME v2 Production Wake-Word Check ===")
    detector = PrimeWakeWordDetector()
    print("Microphone:", detector.microphone_info["name"])
    print("Threshold:", f"{detector.threshold:.4f}")
    print(
        "Required consecutive frames:",
        detector.required_consecutive_frames,
    )
    print()
    print('Waiting. Say "Hey Prime" once...')

    detection = detector.wait_for_wake_word()

    print()
    print("WAKE WORD DETECTED")
    print("Label:", detection.label)
    print("Peak score:", f"{detection.peak_score:.6f}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nPRIME wake-word listener stopped.")
