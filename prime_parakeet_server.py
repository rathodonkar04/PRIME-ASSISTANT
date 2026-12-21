"""Persistent local HTTP service for PRIME's Parakeet STT model."""

from __future__ import annotations

import argparse
import base64
import binascii
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import traceback
from typing import Any
import wave

import nemo.collections.asr as nemo_asr
from omegaconf import OmegaConf, open_dict
import torch


DEFAULT_MODEL = "nvidia/parakeet-unified-en-0.6b"
DEFAULT_BIND = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_MAX_AUDIO_MIB = 5
MAX_AUDIO_SECONDS = 30.0
MIN_AUDIO_SECONDS = 0.1
REQUIRED_SAMPLE_RATE = 16_000
REQUIRED_CHANNELS = 1
REQUIRED_SAMPLE_WIDTH = 2


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run PRIME's persistent local Parakeet STT service."
    )
    parser.add_argument("--bind", default=DEFAULT_BIND)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument(
        "--runtime-directory",
        type=Path,
        default=Path.home() / "prime_stt_lab" / "runtime",
    )
    parser.add_argument(
        "--max-audio-mib",
        type=int,
        default=DEFAULT_MAX_AUDIO_MIB,
    )
    return parser.parse_args()


def extract_text(result: object) -> str:
    if isinstance(result, str):
        return result

    if hasattr(result, "text"):
        return str(result.text)

    if isinstance(result, (list, tuple)) and len(result) == 1:
        return extract_text(result[0])

    return str(result)


def validate_wav(audio_bytes: bytes) -> float:
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wav_file:
            channels = wav_file.getnchannels()
            sample_rate = wav_file.getframerate()
            sample_width = wav_file.getsampwidth()
            frame_count = wav_file.getnframes()
    except (EOFError, wave.Error) as error:
        raise ValueError("The uploaded data is not a readable WAV file.") from error

    if channels != REQUIRED_CHANNELS:
        raise ValueError(
            f"Audio must be mono; received {channels} channels."
        )

    if sample_rate != REQUIRED_SAMPLE_RATE:
        raise ValueError(
            "Audio must be 16000 Hz; "
            f"received {sample_rate} Hz."
        )

    if sample_width != REQUIRED_SAMPLE_WIDTH:
        raise ValueError(
            "Audio must be PCM16; "
            f"received {sample_width * 8}-bit samples."
        )

    duration = frame_count / sample_rate

    if duration < MIN_AUDIO_SECONDS:
        raise ValueError("Audio is too short for transcription.")

    if duration > MAX_AUDIO_SECONDS:
        raise ValueError(
            f"Audio exceeds the {MAX_AUDIO_SECONDS:.0f}-second limit."
        )

    return duration


class ParakeetEngine:
    """Own one GPU model instance and serialize inference requests."""

    def __init__(self, model_name: str, runtime_directory: Path):
        self.model_name = model_name
        self.runtime_directory = runtime_directory.expanduser().resolve()
        self.runtime_directory.mkdir(parents=True, exist_ok=True)
        self.inference_lock = threading.Lock()
        self.started_at = time.time()

        if not torch.cuda.is_available():
            raise RuntimeError("CUDA is unavailable.")

        print("=== PRIME Persistent Parakeet Service ===", flush=True)
        print("Model:", model_name, flush=True)
        print("GPU:", torch.cuda.get_device_name(0), flush=True)
        print("Loading the model once; please wait...", flush=True)

        load_started = time.perf_counter()
        checkpoint = os.environ.get("PRIME_PARAKEET_CHECKPOINT")
        if checkpoint:
            model = nemo_asr.models.ASRModel.restore_from(
                restore_path=checkpoint, map_location="cpu"
            )
        else:
            model = nemo_asr.models.ASRModel.from_pretrained(
                model_name=model_name, map_location="cpu"
            )
        model.eval()
        model.freeze()

        if model.cfg.get("validation_ds") is None:
            with open_dict(model.cfg):
                model.cfg.validation_ds = OmegaConf.create(
                    {"use_start_end_token": False}
                )

            print(
                "NeMo validation config compatibility: APPLIED",
                flush=True,
            )

        try:
            self.model = model.half().cuda()
            torch.cuda.synchronize()
        except torch.OutOfMemoryError as error:
            torch.cuda.empty_cache()
            raise RuntimeError(
                "Parakeet did not fit in available GPU memory."
            ) from error

        self.load_seconds = time.perf_counter() - load_started
        self.device = str(next(self.model.parameters()).device)
        self.precision = str(next(self.model.parameters()).dtype)

        print("MODEL READY", flush=True)
        print("Load time:", f"{self.load_seconds:.3f} seconds", flush=True)
        print("Device:", self.device, flush=True)
        print("Precision:", self.precision, flush=True)
        print(
            "GPU allocated:",
            f"{torch.cuda.memory_allocated() / 1024**3:.3f} GiB",
            flush=True,
        )

    def health(self) -> dict[str, Any]:
        return {
            "status": "ready",
            "model": self.model_name,
            "device": self.device,
            "precision": self.precision,
            "load_seconds": self.load_seconds,
            "uptime_seconds": time.time() - self.started_at,
        }

    def transcribe(self, audio_bytes: bytes) -> dict[str, Any]:
        audio_seconds = validate_wav(audio_bytes)
        temporary_path: Path | None = None

        with self.inference_lock:
            try:
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    suffix=".wav",
                    prefix="prime_command_",
                    dir=self.runtime_directory,
                    delete=False,
                ) as temporary_file:
                    temporary_file.write(audio_bytes)
                    temporary_path = Path(temporary_file.name)

                inference_started = time.perf_counter()

                with torch.inference_mode():
                    output = self.model.transcribe(
                        [str(temporary_path)],
                        batch_size=1,
                    )

                torch.cuda.synchronize()
                inference_seconds = time.perf_counter() - inference_started

                if not output:
                    raise RuntimeError("Parakeet returned no output object.")

                text = extract_text(output[0]).strip()

                return {
                    "text": text,
                    "engine": "parakeet-unified-en-0.6b",
                    "inference_seconds": inference_seconds,
                    "audio_seconds": audio_seconds,
                }
            finally:
                if temporary_path is not None:
                    temporary_path.unlink(missing_ok=True)


class PrimeHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        engine: ParakeetEngine,
        max_audio_bytes: int,
    ):
        super().__init__(server_address, PrimeRequestHandler)
        self.engine = engine
        self.max_audio_bytes = max_audio_bytes
        self.max_request_bytes = max_audio_bytes * 2


class PrimeRequestHandler(BaseHTTPRequestHandler):
    server: PrimeHTTPServer
    server_version = "PrimeParakeet/1.0"

    def send_json(
        self,
        status: HTTPStatus,
        document: dict[str, Any],
    ) -> None:
        body = json.dumps(document).encode("utf-8")
        self.send_response(status.value)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self.send_json(HTTPStatus.OK, self.server.engine.health())
            return

        self.send_json(
            HTTPStatus.NOT_FOUND,
            {"error": "not_found"},
        )

    def do_POST(self) -> None:
        if self.path != "/v1/transcribe":
            self.send_json(
                HTTPStatus.NOT_FOUND,
                {"error": "not_found"},
            )
            return

        content_type = self.headers.get("Content-Type", "")

        if not content_type.lower().startswith("application/json"):
            self.send_json(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                {"error": "content_type_must_be_application_json"},
            )
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            content_length = 0

        if content_length <= 0:
            self.send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "empty_request"},
            )
            return

        if content_length > self.server.max_request_bytes:
            self.send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {"error": "request_too_large"},
            )
            return

        try:
            request_bytes = self.rfile.read(content_length)
            request_document = json.loads(request_bytes.decode("utf-8"))
            encoded_audio = request_document.get("audio_base64")

            if not isinstance(encoded_audio, str) or not encoded_audio:
                raise ValueError("audio_base64 is required.")

            try:
                audio_bytes = base64.b64decode(
                    encoded_audio,
                    validate=True,
                )
            except (binascii.Error, ValueError) as error:
                raise ValueError("audio_base64 is invalid.") from error

            if len(audio_bytes) > self.server.max_audio_bytes:
                self.send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    {"error": "audio_too_large"},
                )
                return

            result = self.server.engine.transcribe(audio_bytes)
            self.send_json(HTTPStatus.OK, result)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
            self.send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "invalid_request", "detail": str(error)},
            )
        except Exception as error:
            traceback.print_exc()
            self.send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "transcription_failed", "detail": str(error)},
            )

    def log_message(self, format_string: str, *arguments: object) -> None:
        print(
            f"[{self.log_date_time_string()}] "
            f"{self.client_address[0]} "
            f"{format_string % arguments}",
            flush=True,
        )


def main() -> int:
    arguments = parse_arguments()

    if not 1 <= arguments.port <= 65_535:
        raise ValueError("--port must be between 1 and 65535.")

    if arguments.max_audio_mib <= 0:
        raise ValueError("--max-audio-mib must be positive.")

    if arguments.bind not in {"127.0.0.1", "localhost", "::1"}:
        print(
            "WARNING: The service is not restricted to loopback.",
            flush=True,
        )

    engine = ParakeetEngine(
        model_name=arguments.model,
        runtime_directory=arguments.runtime_directory,
    )
    server = PrimeHTTPServer(
        (arguments.bind, arguments.port),
        engine,
        arguments.max_audio_mib * 1024 * 1024,
    )

    print(
        f"Listening on http://{arguments.bind}:{arguments.port}",
        flush=True,
    )
    print("Health endpoint: /health", flush=True)
    print("Transcription endpoint: /v1/transcribe", flush=True)
    print("Press Ctrl+C to stop.", flush=True)

    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nStopping PRIME Parakeet service...", flush=True)
    finally:
        server.server_close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
