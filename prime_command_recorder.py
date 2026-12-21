"""WebRTC voice endpointing for PRIME command recordings."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
from pathlib import Path
import wave

import numpy as np
import sounddevice as sd
import webrtcvad


@dataclass(frozen=True)
class CommandRecorderConfig:
    """Timing and sensitivity controls for command endpointing."""

    frame_seconds: float = 0.020
    pre_roll_seconds: float = 0.300
    speech_start_timeout_seconds: float = 4.000
    start_window_seconds: float = 0.100
    start_voiced_ratio: float = 0.60
    end_silence_seconds: float = 0.450
    trailing_silence_seconds: float = 0.200
    maximum_command_seconds: float = 8.000
    vad_mode: int = 3
    minimum_start_rms: float = 0.0030


@dataclass(frozen=True)
class CommandRecordingResult:
    """Measurements from the most recent recording attempt."""

    speech_detected: bool
    path: Path | None
    stop_reason: str
    duration_seconds: float
    vad_mode: int
    voiced_frames: int
    peak: float
    rms: float
    overflow_count: int


class AdaptiveCommandRecorder:
    """Record one command and stop after WebRTC detects non-speech."""

    SUPPORTED_SAMPLE_RATES = {8000, 16000, 32000, 48000}
    SUPPORTED_FRAME_MILLISECONDS = {10, 20, 30}

    def __init__(
        self,
        *,
        input_device: int,
        sample_rate: int,
        output_path: str | Path,
        config: CommandRecorderConfig | None = None,
    ):
        self.input_device = input_device
        self.sample_rate = sample_rate
        self.output_path = Path(output_path).expanduser().resolve()
        self.config = config or CommandRecorderConfig()
        self.frame_milliseconds = round(
            self.config.frame_seconds * 1000
        )
        self.frame_samples = round(
            self.sample_rate * self.config.frame_seconds
        )
        self.last_result: CommandRecordingResult | None = None

        self._validate_configuration()

    def _validate_configuration(self) -> None:
        config = self.config

        if self.sample_rate not in self.SUPPORTED_SAMPLE_RATES:
            raise ValueError(
                "WebRTC VAD requires an 8, 16, 32 or 48 kHz sample rate."
            )

        if (
            self.frame_milliseconds
            not in self.SUPPORTED_FRAME_MILLISECONDS
        ):
            raise ValueError(
                "WebRTC VAD frames must be 10, 20 or 30 milliseconds."
            )

        if self.frame_samples <= 0:
            raise ValueError("The configured audio frame is too short.")

        if not 0 <= config.vad_mode <= 3:
            raise ValueError("WebRTC VAD mode must be between 0 and 3.")

        if not 0 < config.start_voiced_ratio <= 1:
            raise ValueError("start_voiced_ratio must be in (0, 1].")

        if config.trailing_silence_seconds > config.end_silence_seconds:
            raise ValueError(
                "Trailing silence cannot exceed the endpoint delay."
            )

    def validate_microphone(self) -> None:
        """Confirm that the microphone supports PRIME's audio format."""

        sd.check_input_settings(
            device=self.input_device,
            channels=1,
            samplerate=self.sample_rate,
            dtype="int16",
        )

    def _block_count(self, seconds: float) -> int:
        return max(
            1,
            math.ceil(seconds / self.config.frame_seconds),
        )

    @staticmethod
    def _normalized_rms(frame: np.ndarray) -> float:
        normalized = frame.reshape(-1).astype(np.float32) / 32768.0
        return float(np.sqrt(np.mean(normalized * normalized)))

    @staticmethod
    def _measure_audio(audio: np.ndarray) -> tuple[float, float]:
        normalized = audio.reshape(-1).astype(np.float32) / 32768.0

        if normalized.size == 0:
            return 0.0, 0.0

        peak = float(np.max(np.abs(normalized)))
        rms = float(np.sqrt(np.mean(normalized * normalized)))
        return peak, rms

    def _contains_speech(
        self,
        vad: webrtcvad.Vad,
        frame: np.ndarray,
    ) -> bool:
        return bool(
            vad.is_speech(
                frame.reshape(-1).tobytes(),
                self.sample_rate,
            )
        )

    def _save_wav(self, audio: np.ndarray) -> None:
        self.output_path.parent.mkdir(parents=True, exist_ok=True)

        with wave.open(str(self.output_path), "wb") as audio_file:
            audio_file.setnchannels(1)
            audio_file.setsampwidth(2)
            audio_file.setframerate(self.sample_rate)
            audio_file.writeframes(audio.astype(np.int16).tobytes())

    def record(self) -> Path | None:
        """Capture one command, returning ``None`` when speech never starts."""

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
                start_window_blocks * config.start_voiced_ratio
            ),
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

        # A fresh detector avoids carrying state between separate commands.
        vad = webrtcvad.Vad(config.vad_mode)
        overflow_count = 0
        voiced_frames = 0

        print()
        print("Preparing command microphone...", flush=True)
        print(
            "Endpoint detector:",
            f"WebRTC VAD mode {config.vad_mode},",
            f"{config.end_silence_seconds:.2f}s non-speech stop.",
            flush=True,
        )

        with sd.InputStream(
            device=self.input_device,
            channels=1,
            samplerate=self.sample_rate,
            dtype="int16",
            blocksize=self.frame_samples,
        ) as microphone:
            print("Listening—speak your command now.", flush=True)

            pre_roll: deque[np.ndarray] = deque(
                maxlen=pre_roll_blocks
            )
            start_window: deque[bool] = deque(
                maxlen=start_window_blocks
            )
            captured_frames: list[np.ndarray] | None = None

            for _ in range(start_timeout_blocks):
                frame, overflowed = microphone.read(self.frame_samples)
                overflow_count += int(overflowed)
                frame = frame.copy()
                pre_roll.append(frame)

                is_voiced = (
                    self._normalized_rms(frame)
                    >= config.minimum_start_rms
                    and self._contains_speech(vad, frame)
                )
                start_window.append(is_voiced)

                if (
                    len(start_window) == start_window_blocks
                    and sum(start_window) >= required_start_blocks
                ):
                    captured_frames = list(pre_roll)
                    voiced_frames = sum(start_window)
                    break

            if captured_frames is None:
                self.last_result = CommandRecordingResult(
                    speech_detected=False,
                    path=None,
                    stop_reason="speech-start timeout",
                    duration_seconds=0.0,
                    vad_mode=config.vad_mode,
                    voiced_frames=0,
                    peak=0.0,
                    rms=0.0,
                    overflow_count=overflow_count,
                )
                print("No command speech was detected.", flush=True)
                return None

            print("Speech detected; recording...", flush=True)

            consecutive_non_speech_blocks = 0
            command_blocks = 0
            stop_reason = "maximum duration"

            while command_blocks < maximum_command_blocks:
                frame, overflowed = microphone.read(self.frame_samples)
                overflow_count += int(overflowed)
                frame = frame.copy()
                captured_frames.append(frame)
                command_blocks += 1

                if self._contains_speech(vad, frame):
                    voiced_frames += 1
                    consecutive_non_speech_blocks = 0
                else:
                    consecutive_non_speech_blocks += 1

                if (
                    consecutive_non_speech_blocks
                    >= end_silence_blocks
                ):
                    stop_reason = "WebRTC trailing silence"
                    removable_blocks = max(
                        0,
                        consecutive_non_speech_blocks
                        - trailing_silence_blocks,
                    )

                    if removable_blocks:
                        del captured_frames[-removable_blocks:]

                    break

        audio = np.concatenate(captured_frames, axis=0).reshape(-1)
        peak, rms = self._measure_audio(audio)
        duration_seconds = audio.size / self.sample_rate

        self._save_wav(audio)

        self.last_result = CommandRecordingResult(
            speech_detected=True,
            path=self.output_path,
            stop_reason=stop_reason,
            duration_seconds=duration_seconds,
            vad_mode=config.vad_mode,
            voiced_frames=voiced_frames,
            peak=peak,
            rms=rms,
            overflow_count=overflow_count,
        )

        print(
            "Recording complete:",
            f"{duration_seconds:.2f}s",
            f"({stop_reason}).",
            flush=True,
        )

        if overflow_count:
            print(
                "Warning: microphone overflow count:",
                overflow_count,
                flush=True,
            )

        return self.output_path

