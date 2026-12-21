"""Silero ONNX voice endpointing for PRIME command recordings."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import wave

import numpy as np
import onnxruntime as ort
import sounddevice as sd


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_VAD_MODEL = (
    PROJECT_ROOT
    / "models"
    / "vad"
    / "silero_vad_16k_op15.onnx"
)

EXPECTED_VAD_MODEL_SHA256 = (
    "7ed98ddbad84ccac4cd0aeb309904928"
    "0713df825c610a8ed34543318f1b2c49"
)


@dataclass(frozen=True)
class CommandRecorderConfig:
    """Timing and sensitivity controls for neural endpointing."""

    chunk_samples: int = 512
    context_samples: int = 64
    pre_roll_seconds: float = 0.350
    speech_start_timeout_seconds: float = 5.000
    start_window_seconds: float = 0.160
    start_required_ratio: float = 0.60
    speech_start_threshold: float = 0.50
    speech_continue_threshold: float = 0.35
    minimum_speech_seconds: float = 0.200
    end_silence_seconds: float = 0.800
    trailing_silence_seconds: float = 0.250
    maximum_command_seconds: float = 12.000


@dataclass(frozen=True)
class CommandRecordingResult:
    """Measurements from the most recent recording attempt."""

    speech_detected: bool
    path: Path | None
    stop_reason: str
    duration_seconds: float
    speech_chunks: int
    peak_speech_probability: float
    peak: float
    rms: float
    overflow_count: int


class AdaptiveCommandRecorder:
    """Record one command using Silero VAD for start and end detection."""

    REQUIRED_SAMPLE_RATE = 16000

    def __init__(
        self,
        *,
        input_device: int,
        sample_rate: int,
        output_path: str | Path,
        model_path: str | Path = DEFAULT_VAD_MODEL,
        config: CommandRecorderConfig | None = None,
    ):
        self.input_device = input_device
        self.sample_rate = sample_rate
        self.output_path = Path(output_path).expanduser().resolve()
        self.model_path = Path(model_path).expanduser().resolve()
        self.config = config or CommandRecorderConfig()
        self.frame_seconds = (
            self.config.chunk_samples / self.sample_rate
        )
        self.last_result: CommandRecordingResult | None = None

        self._validate_configuration()
        self.model_sha256 = self._verify_model()
        self.session = self._create_session()

    def _validate_configuration(self) -> None:
        config = self.config

        if self.sample_rate != self.REQUIRED_SAMPLE_RATE:
            raise ValueError(
                "Silero's selected model requires 16 kHz audio."
            )

        if config.chunk_samples != 512:
            raise ValueError(
                "Silero's 16 kHz model requires 512-sample chunks."
            )

        if config.context_samples != 64:
            raise ValueError(
                "Silero's 16 kHz model requires 64 context samples."
            )

        for name, value in (
            ("speech_start_threshold", config.speech_start_threshold),
            (
                "speech_continue_threshold",
                config.speech_continue_threshold,
            ),
            ("start_required_ratio", config.start_required_ratio),
        ):
            if not 0.0 < value <= 1.0:
                raise ValueError(f"{name} must be in (0, 1].")

        if (
            config.speech_continue_threshold
            > config.speech_start_threshold
        ):
            raise ValueError(
                "The continuation threshold cannot exceed the "
                "start threshold."
            )

        if (
            config.trailing_silence_seconds
            > config.end_silence_seconds
        ):
            raise ValueError(
                "Trailing silence cannot exceed the endpoint delay."
            )

        if (
            config.minimum_speech_seconds
            >= config.maximum_command_seconds
        ):
            raise ValueError(
                "Minimum speech must be shorter than the maximum command."
            )

    def _verify_model(self) -> str:
        if not self.model_path.is_file():
            raise FileNotFoundError(
                f"Silero VAD model is missing: {self.model_path}"
            )

        model_hash = hashlib.sha256(
            self.model_path.read_bytes()
        ).hexdigest()

        if model_hash.lower() != EXPECTED_VAD_MODEL_SHA256:
            raise RuntimeError(
                "The Silero VAD checksum is unexpected.\n"
                f"Expected: {EXPECTED_VAD_MODEL_SHA256}\n"
                f"Found:    {model_hash}"
            )

        return model_hash

    def _create_session(self) -> ort.InferenceSession:
        options = ort.SessionOptions()
        options.inter_op_num_threads = 1
        options.intra_op_num_threads = 1

        session = ort.InferenceSession(
            str(self.model_path),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )

        input_names = {
            item.name for item in session.get_inputs()
        }
        required_inputs = {"input", "state", "sr"}

        if not required_inputs.issubset(input_names):
            raise RuntimeError(
                "The Silero model has unexpected inputs: "
                f"{sorted(input_names)}"
            )

        if len(session.get_outputs()) < 2:
            raise RuntimeError(
                "The Silero model does not expose output and state."
            )

        return session

    def validate_microphone(self) -> None:
        """Confirm that the microphone supports PRIME's audio format."""

        sd.check_input_settings(
            device=self.input_device,
            channels=1,
            samplerate=self.sample_rate,
            dtype="int16",
        )

    def _block_count(self, seconds: float) -> int:
        return max(1, math.ceil(seconds / self.frame_seconds))

    @staticmethod
    def _measure_audio(audio: np.ndarray) -> tuple[float, float]:
        normalized = audio.reshape(-1).astype(np.float32) / 32768.0

        if normalized.size == 0:
            return 0.0, 0.0

        peak = float(np.max(np.abs(normalized)))
        rms = float(np.sqrt(np.mean(normalized * normalized)))
        return peak, rms

    def _new_vad_state(self) -> tuple[np.ndarray, np.ndarray]:
        state = np.zeros((2, 1, 128), dtype=np.float32)
        context = np.zeros(
            (1, self.config.context_samples),
            dtype=np.float32,
        )
        return state, context

    def _speech_probability(
        self,
        frame: np.ndarray,
        state: np.ndarray,
        context: np.ndarray,
    ) -> tuple[float, np.ndarray, np.ndarray]:
        normalized = (
            frame.reshape(1, -1).astype(np.float32) / 32768.0
        )

        model_input = np.concatenate(
            [context, normalized],
            axis=1,
        ).astype(np.float32)

        output, next_state = self.session.run(
            None,
            {
                "input": model_input,
                "state": state,
                "sr": np.array(
                    self.sample_rate,
                    dtype=np.int64,
                ),
            },
        )

        probability = float(
            np.asarray(output).reshape(-1)[0]
        )

        next_context = model_input[
            :,
            -self.config.context_samples:
        ].copy()

        return probability, next_state, next_context

    def _save_wav(self, audio: np.ndarray) -> None:
        self.output_path.parent.mkdir(parents=True, exist_ok=True)

        with wave.open(str(self.output_path), "wb") as audio_file:
            audio_file.setnchannels(1)
            audio_file.setsampwidth(2)
            audio_file.setframerate(self.sample_rate)
            audio_file.writeframes(
                audio.astype(np.int16).tobytes()
            )

    def _set_no_speech_result(
        self,
        *,
        reason: str,
        peak_probability: float,
        speech_chunks: int,
        overflow_count: int,
    ) -> None:
        self.last_result = CommandRecordingResult(
            speech_detected=False,
            path=None,
            stop_reason=reason,
            duration_seconds=0.0,
            speech_chunks=speech_chunks,
            peak_speech_probability=peak_probability,
            peak=0.0,
            rms=0.0,
            overflow_count=overflow_count,
        )

    def record(self) -> Path | None:
        """Capture one command; return ``None`` if valid speech is absent."""

        config = self.config
        pre_roll_blocks = self._block_count(config.pre_roll_seconds)
        start_timeout_blocks = self._block_count(
            config.speech_start_timeout_seconds
        )
        start_window_blocks = self._block_count(
            config.start_window_seconds
        )
        required_start_blocks = max(
            1,
            math.ceil(
                start_window_blocks * config.start_required_ratio
            ),
        )
        minimum_speech_blocks = self._block_count(
            config.minimum_speech_seconds
        )
        end_silence_blocks = self._block_count(
            config.end_silence_seconds
        )
        trailing_silence_blocks = self._block_count(
            config.trailing_silence_seconds
        )
        maximum_command_blocks = self._block_count(
            config.maximum_command_seconds
        )

        state, context = self._new_vad_state()
        overflow_count = 0
        observed_peak_probability = 0.0

        print()
        print("Preparing command microphone...", flush=True)
        print(
            "Endpoint detector:",
            "Silero neural VAD,",
            f"start={config.speech_start_threshold:.2f},",
            f"end={config.end_silence_seconds:.2f}s silence.",
            flush=True,
        )

        with sd.InputStream(
            device=self.input_device,
            channels=1,
            samplerate=self.sample_rate,
            dtype="int16",
            blocksize=config.chunk_samples,
        ) as microphone:
            print("Listening - speak your command now.", flush=True)

            pre_roll: deque[np.ndarray] = deque(
                maxlen=pre_roll_blocks
            )
            pre_roll_scores: deque[float] = deque(
                maxlen=pre_roll_blocks
            )
            start_window: deque[bool] = deque(
                maxlen=start_window_blocks
            )
            captured_frames: list[np.ndarray] | None = None

            for _ in range(start_timeout_blocks):
                frame, overflowed = microphone.read(
                    config.chunk_samples
                )
                overflow_count += int(overflowed)
                frame = frame.copy()

                probability, state, context = (
                    self._speech_probability(
                        frame,
                        state,
                        context,
                    )
                )

                observed_peak_probability = max(
                    observed_peak_probability,
                    probability,
                )

                pre_roll.append(frame)
                pre_roll_scores.append(probability)
                start_window.append(
                    probability >= config.speech_start_threshold
                )

                if (
                    len(start_window) == start_window_blocks
                    and sum(start_window) >= required_start_blocks
                ):
                    captured_frames = list(pre_roll)
                    captured_scores = list(pre_roll_scores)
                    break

            if captured_frames is None:
                self._set_no_speech_result(
                    reason="speech-start timeout",
                    peak_probability=observed_peak_probability,
                    speech_chunks=0,
                    overflow_count=overflow_count,
                )
                print(
                    "No command speech was detected.",
                    f"Silero peak={observed_peak_probability:.6f}.",
                    flush=True,
                )
                return None

            print(
                "Speech detected; recording...",
                f"Silero peak={observed_peak_probability:.6f}.",
                flush=True,
            )

            speech_chunks = sum(
                probability >= config.speech_continue_threshold
                for probability in captured_scores
            )
            consecutive_silence_blocks = 0

            for probability in reversed(captured_scores):
                if probability >= config.speech_continue_threshold:
                    break
                consecutive_silence_blocks += 1

            command_blocks = 0
            stop_reason = "maximum duration"

            while command_blocks < maximum_command_blocks:
                frame, overflowed = microphone.read(
                    config.chunk_samples
                )
                overflow_count += int(overflowed)
                frame = frame.copy()

                probability, state, context = (
                    self._speech_probability(
                        frame,
                        state,
                        context,
                    )
                )

                observed_peak_probability = max(
                    observed_peak_probability,
                    probability,
                )

                captured_frames.append(frame)
                captured_scores.append(probability)
                command_blocks += 1

                if probability >= config.speech_continue_threshold:
                    speech_chunks += 1
                    consecutive_silence_blocks = 0
                else:
                    consecutive_silence_blocks += 1

                if (
                    speech_chunks >= minimum_speech_blocks
                    and consecutive_silence_blocks
                    >= end_silence_blocks
                ):
                    stop_reason = "Silero trailing silence"
                    removable_blocks = max(
                        0,
                        consecutive_silence_blocks
                        - trailing_silence_blocks,
                    )

                    if removable_blocks:
                        del captured_frames[-removable_blocks:]

                    break

        if speech_chunks < minimum_speech_blocks:
            self._set_no_speech_result(
                reason="insufficient confirmed speech",
                peak_probability=observed_peak_probability,
                speech_chunks=speech_chunks,
                overflow_count=overflow_count,
            )
            print(
                "Rejected: insufficient confirmed speech.",
                f"Speech chunks={speech_chunks},",
                f"Silero peak={observed_peak_probability:.6f}.",
                flush=True,
            )
            return None

        audio = np.concatenate(
            captured_frames,
            axis=0,
        ).reshape(-1)
        peak, rms = self._measure_audio(audio)
        duration_seconds = audio.size / self.sample_rate

        self._save_wav(audio)

        self.last_result = CommandRecordingResult(
            speech_detected=True,
            path=self.output_path,
            stop_reason=stop_reason,
            duration_seconds=duration_seconds,
            speech_chunks=speech_chunks,
            peak_speech_probability=observed_peak_probability,
            peak=peak,
            rms=rms,
            overflow_count=overflow_count,
        )

        print(
            "Recording complete:",
            f"{duration_seconds:.2f}s",
            f"({stop_reason}),",
            f"Silero peak={observed_peak_probability:.6f}.",
            flush=True,
        )

        if overflow_count:
            print(
                "Warning: microphone overflow count:",
                overflow_count,
                flush=True,
            )

        return self.output_path
