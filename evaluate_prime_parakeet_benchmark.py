"""Evaluate NVIDIA Parakeet on PRIME's labeled five-command dataset."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import sys
import time
import wave

import nemo.collections.asr as nemo_asr
from omegaconf import OmegaConf, open_dict
import psutil
import torch


DEFAULT_MODEL = "nvidia/parakeet-unified-en-0.6b"
DEFAULT_BENCHMARK_ROOT = Path(
    "/mnt/d/PRIME_AI/data/stt_benchmark"
)
REQUIRED_SAMPLE_RATE = 16_000
REQUIRED_CHANNELS = 1
REQUIRED_SAMPLE_WIDTH = 2


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate Parakeet on PRIME's STT benchmark."
    )
    parser.add_argument(
        "--session",
        type=Path,
        help="Benchmark session directory; defaults to the latest session.",
    )
    parser.add_argument(
        "--benchmark-root",
        type=Path,
        default=DEFAULT_BENCHMARK_ROOT,
        help="Directory containing timestamped benchmark sessions.",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help="NeMo/Hugging Face ASR model identifier.",
    )
    return parser.parse_args()


def select_session(arguments: argparse.Namespace) -> Path:
    if arguments.session is not None:
        session = arguments.session.expanduser().resolve()
    else:
        root = arguments.benchmark_root.expanduser().resolve()

        if not root.is_dir():
            raise FileNotFoundError(
                f"Benchmark root does not exist: {root}"
            )

        sessions = sorted(
            (
                path
                for path in root.glob("session_*")
                if path.is_dir()
            ),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )

        if not sessions:
            raise FileNotFoundError(
                f"No benchmark sessions were found under: {root}"
            )

        session = sessions[0].resolve()

    if not session.is_dir():
        raise FileNotFoundError(
            f"Benchmark session does not exist: {session}"
        )

    return session


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as input_file:
        for chunk in iter(lambda: input_file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def normalize_text(text: str) -> str:
    return " ".join(
        re.sub(r"[^a-z0-9']+", " ", text.lower()).split()
    )


def word_distance(reference: str, hypothesis: str) -> int:
    reference_words = normalize_text(reference).split()
    hypothesis_words = normalize_text(hypothesis).split()

    previous = list(range(len(hypothesis_words) + 1))

    for reference_index, reference_word in enumerate(
        reference_words,
        start=1,
    ):
        current = [reference_index]

        for hypothesis_index, hypothesis_word in enumerate(
            hypothesis_words,
            start=1,
        ):
            substitution_cost = int(reference_word != hypothesis_word)
            current.append(
                min(
                    current[-1] + 1,
                    previous[hypothesis_index] + 1,
                    previous[hypothesis_index - 1]
                    + substitution_cost,
                )
            )

        previous = current

    return previous[-1]


def extract_text(result: object) -> str:
    if isinstance(result, str):
        return result

    if hasattr(result, "text"):
        return str(result.text)

    if isinstance(result, (list, tuple)) and len(result) == 1:
        return extract_text(result[0])

    return str(result)


def validate_dataset(
    session: Path,
) -> tuple[Path, list[dict[str, object]], list[Path]]:
    manifest_path = session / "manifest.json"

    if not manifest_path.is_file():
        raise FileNotFoundError(
            f"Benchmark manifest is missing: {manifest_path}"
        )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    records = manifest.get("recordings")

    if not isinstance(records, list) or not records:
        raise RuntimeError(
            "The benchmark manifest has no recording entries."
        )

    audio_paths: list[Path] = []
    seen_names: set[str] = set()

    for record in records:
        filename = str(record.get("file", ""))
        expected_text = str(record.get("expected_text", "")).strip()

        if not filename or filename in seen_names:
            raise RuntimeError(
                f"Invalid or duplicate manifest filename: {filename!r}"
            )

        if not expected_text:
            raise RuntimeError(
                f"Missing expected text for: {filename}"
            )

        seen_names.add(filename)
        audio_path = (session / filename).resolve()

        if not audio_path.is_file():
            raise FileNotFoundError(
                f"Benchmark WAV is missing: {audio_path}"
            )

        expected_hash = str(record.get("sha256", "")).lower()
        actual_hash = file_sha256(audio_path)

        if expected_hash and actual_hash != expected_hash:
            raise RuntimeError(
                "Benchmark WAV checksum mismatch:\n"
                f"  File:     {audio_path}\n"
                f"  Expected: {expected_hash}\n"
                f"  Found:    {actual_hash}"
            )

        with wave.open(str(audio_path), "rb") as wav_file:
            if wav_file.getnchannels() != REQUIRED_CHANNELS:
                raise RuntimeError(
                    f"{filename} is not mono."
                )

            if wav_file.getframerate() != REQUIRED_SAMPLE_RATE:
                raise RuntimeError(
                    f"{filename} is not 16 kHz."
                )

            if wav_file.getsampwidth() != REQUIRED_SAMPLE_WIDTH:
                raise RuntimeError(
                    f"{filename} is not PCM16."
                )

            if wav_file.getnframes() <= 0:
                raise RuntimeError(
                    f"{filename} contains no audio frames."
                )

        audio_paths.append(audio_path)

    return manifest_path, records, audio_paths


def main() -> int:
    arguments = parse_arguments()
    session = select_session(arguments)
    manifest_path, records, audio_paths = validate_dataset(session)

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable.")

    process = psutil.Process()
    torch.cuda.empty_cache()
    free_before, total_memory = torch.cuda.mem_get_info()

    print("=== PRIME Parakeet Five-Command Benchmark ===", flush=True)
    print("Session:", session, flush=True)
    print("Manifest:", manifest_path, flush=True)
    print("Recordings:", len(records), flush=True)
    print("Model:", arguments.model, flush=True)
    print("Python:", sys.executable, flush=True)
    print("NeMo:", version("nemo-toolkit"), flush=True)
    print("PyTorch:", torch.__version__, flush=True)
    print("GPU:", torch.cuda.get_device_name(0), flush=True)
    print(
        "GPU memory before load:",
        f"{free_before / 1024**3:.3f} / "
        f"{total_memory / 1024**3:.3f} GiB free",
        flush=True,
    )
    print("Hugging Face cache:", os.environ.get("HF_HOME"), flush=True)
    print("NeMo cache:", os.environ.get("NEMO_CACHE_DIR"), flush=True)
    print(flush=True)

    print("Loading Parakeet on CPU...", flush=True)
    load_started = time.perf_counter()
    model = nemo_asr.models.ASRModel.from_pretrained(
        model_name=arguments.model,
        map_location="cpu",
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

    load_seconds = time.perf_counter() - load_started
    parameter_count = sum(
        parameter.numel() for parameter in model.parameters()
    )

    print("CPU model load: PASSED", flush=True)
    print("Load time:", f"{load_seconds:.3f} seconds", flush=True)
    print("Parameters:", f"{parameter_count:,}", flush=True)
    print(flush=True)

    print("Moving FP16 model to CUDA...", flush=True)
    transfer_started = time.perf_counter()

    try:
        model = model.half().cuda()
        torch.cuda.synchronize()
    except torch.OutOfMemoryError as error:
        torch.cuda.empty_cache()
        raise RuntimeError(
            "Parakeet did not fit in available GPU memory."
        ) from error

    transfer_seconds = time.perf_counter() - transfer_started
    print("GPU model transfer: PASSED", flush=True)
    print(
        "Transfer time:",
        f"{transfer_seconds:.3f} seconds",
        flush=True,
    )
    print(
        "GPU allocated:",
        f"{torch.cuda.memory_allocated() / 1024**3:.3f} GiB",
        flush=True,
    )
    print(flush=True)

    print("Transcribing all five commands in one model load...", flush=True)
    torch.cuda.reset_peak_memory_stats()
    inference_started = time.perf_counter()

    with torch.inference_mode():
        outputs = model.transcribe(
            [str(path) for path in audio_paths],
            batch_size=1,
        )

    torch.cuda.synchronize()
    inference_seconds = time.perf_counter() - inference_started

    if len(outputs) != len(records):
        raise RuntimeError(
            "Parakeet output count does not match the dataset: "
            f"{len(outputs)} versus {len(records)}"
        )

    result_records: list[dict[str, object]] = []
    exact_matches = 0
    total_edits = 0
    total_reference_words = 0

    print(flush=True)
    print("=== Per-Command Results ===", flush=True)

    for record, output in zip(records, outputs):
        reference = str(record["expected_text"])
        hypothesis = extract_text(output).strip()
        reference_normalized = normalize_text(reference)
        hypothesis_normalized = normalize_text(hypothesis)
        exact_match = hypothesis_normalized == reference_normalized
        edits = word_distance(reference, hypothesis)
        reference_word_count = len(reference_normalized.split())
        command_wer = edits / max(1, reference_word_count)

        exact_matches += int(exact_match)
        total_edits += edits
        total_reference_words += reference_word_count

        result_record = {
            "index": record["index"],
            "file": record["file"],
            "expected_text": reference,
            "transcript": hypothesis,
            "normalized_exact_match": exact_match,
            "word_edits": edits,
            "reference_words": reference_word_count,
            "word_error_rate": command_wer,
        }
        result_records.append(result_record)

        print(flush=True)
        print(
            f"{int(record['index'])}. {record['file']}",
            flush=True,
        )
        print("   Expected:  ", repr(reference), flush=True)
        print("   Transcript:", repr(hypothesis), flush=True)
        print("   Exact:     ", exact_match, flush=True)
        print("   Word edits:", edits, flush=True)

    aggregate_wer = total_edits / max(1, total_reference_words)
    average_inference_seconds = inference_seconds / len(records)
    peak_gpu_memory = torch.cuda.max_memory_allocated()
    generated_at = datetime.now().astimezone()
    result_path = session / (
        "parakeet_benchmark_results_"
        f"{generated_at.strftime('%Y%m%d_%H%M%S')}.json"
    )

    result_document = {
        "engine": "NVIDIA Parakeet Unified English 0.6B",
        "model": arguments.model,
        "generated_at": generated_at.isoformat(),
        "session_directory": str(session),
        "precision": "float16",
        "device": "cuda:0",
        "recordings": result_records,
        "summary": {
            "recording_count": len(records),
            "exact_matches": exact_matches,
            "exact_match_rate": exact_matches / len(records),
            "total_word_edits": total_edits,
            "total_reference_words": total_reference_words,
            "aggregate_word_error_rate": aggregate_wer,
            "model_load_seconds": load_seconds,
            "model_transfer_seconds": transfer_seconds,
            "total_inference_seconds": inference_seconds,
            "average_inference_seconds": average_inference_seconds,
            "peak_gpu_memory_gib": peak_gpu_memory / 1024**3,
            "process_ram_after_inference_gib": (
                process.memory_info().rss / 1024**3
            ),
        },
    }

    result_path.write_text(
        json.dumps(result_document, indent=2),
        encoding="utf-8",
    )

    print(flush=True)
    print("=== Parakeet Benchmark Summary ===", flush=True)
    print(
        "Exact matches:",
        f"{exact_matches}/{len(records)}",
        flush=True,
    )
    print(
        "Exact-match rate:",
        f"{exact_matches / len(records):.2%}",
        flush=True,
    )
    print(
        "Aggregate WER:",
        f"{aggregate_wer:.4f} ({aggregate_wer:.2%})",
        flush=True,
    )
    print(
        "Total inference time:",
        f"{inference_seconds:.3f} seconds",
        flush=True,
    )
    print(
        "Average per command:",
        f"{average_inference_seconds:.3f} seconds",
        flush=True,
    )
    print(
        "Peak GPU allocation:",
        f"{peak_gpu_memory / 1024**3:.3f} GiB",
        flush=True,
    )
    print("Results:", result_path, flush=True)
    print(flush=True)
    print("PARAKEET BENCHMARK EXECUTION PASSED", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
