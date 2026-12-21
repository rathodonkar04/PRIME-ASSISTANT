"""Evaluate PRIME's current Faster-Whisper pipeline on labeled commands."""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import re
import sys
import time
import wave

from speech_to_text import PrimeSpeechRecognizer


DEFAULT_BENCHMARK_ROOT = (
    Path(__file__).resolve().parent / "data" / "stt_benchmark"
)
REQUIRED_SAMPLE_RATE = 16_000
REQUIRED_CHANNELS = 1
REQUIRED_SAMPLE_WIDTH = 2


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate PRIME's Faster-Whisper STT pipeline."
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
                raise RuntimeError(f"{filename} is not mono.")

            if wav_file.getframerate() != REQUIRED_SAMPLE_RATE:
                raise RuntimeError(f"{filename} is not 16 kHz.")

            if wav_file.getsampwidth() != REQUIRED_SAMPLE_WIDTH:
                raise RuntimeError(f"{filename} is not PCM16.")

            if wav_file.getnframes() <= 0:
                raise RuntimeError(
                    f"{filename} contains no audio frames."
                )

        audio_paths.append(audio_path)

    return manifest_path, records, audio_paths


def load_latest_parakeet_summary(
    session: Path,
) -> tuple[Path, dict[str, object]] | None:
    candidates = sorted(
        session.glob("parakeet_benchmark_results_*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )

    if not candidates:
        return None

    path = candidates[0]
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    summary = document.get("summary")

    if not isinstance(summary, dict):
        return None

    return path, summary


def main() -> int:
    arguments = parse_arguments()
    session = select_session(arguments)
    manifest_path, records, audio_paths = validate_dataset(session)

    print("=== PRIME Faster-Whisper Five-Command Benchmark ===")
    print("Session:", session)
    print("Manifest:", manifest_path)
    print("Recordings:", len(records))
    print("Python:", sys.executable)
    print("Faster-Whisper:", version("faster-whisper"))
    print("CTranslate2:", version("ctranslate2"))
    print()

    print("Loading the current PRIME speech recognizer...")
    load_started = time.perf_counter()
    recognizer = PrimeSpeechRecognizer()
    load_seconds = time.perf_counter() - load_started
    print("Recognizer load: PASSED")
    print("Load time:", f"{load_seconds:.3f} seconds")

    result_records: list[dict[str, object]] = []
    exact_matches = 0
    total_edits = 0
    total_reference_words = 0
    total_inference_seconds = 0.0

    print()
    print("=== Per-Command Results ===")

    for record, audio_path in zip(records, audio_paths):
        inference_started = time.perf_counter()
        transcript = recognizer.transcribe(str(audio_path)).strip()
        inference_seconds = time.perf_counter() - inference_started

        reference = str(record["expected_text"])
        reference_normalized = normalize_text(reference)
        transcript_normalized = normalize_text(transcript)
        exact_match = transcript_normalized == reference_normalized
        edits = word_distance(reference, transcript)
        reference_word_count = len(reference_normalized.split())
        command_wer = edits / max(1, reference_word_count)

        exact_matches += int(exact_match)
        total_edits += edits
        total_reference_words += reference_word_count
        total_inference_seconds += inference_seconds

        result_records.append(
            {
                "index": record["index"],
                "file": record["file"],
                "expected_text": reference,
                "transcript": transcript,
                "normalized_exact_match": exact_match,
                "word_edits": edits,
                "reference_words": reference_word_count,
                "word_error_rate": command_wer,
                "inference_seconds": inference_seconds,
            }
        )

        print()
        print(f"{int(record['index'])}. {record['file']}")
        print("   Expected:  ", repr(reference))
        print("   Transcript:", repr(transcript))
        print("   Exact:     ", exact_match)
        print("   Word edits:", edits)
        print("   Time:      ", f"{inference_seconds:.3f} seconds")

    aggregate_wer = total_edits / max(1, total_reference_words)
    average_inference_seconds = total_inference_seconds / len(records)
    generated_at = datetime.now().astimezone()
    result_path = session / (
        "faster_whisper_benchmark_results_"
        f"{generated_at.strftime('%Y%m%d_%H%M%S')}.json"
    )

    summary = {
        "recording_count": len(records),
        "exact_matches": exact_matches,
        "exact_match_rate": exact_matches / len(records),
        "total_word_edits": total_edits,
        "total_reference_words": total_reference_words,
        "aggregate_word_error_rate": aggregate_wer,
        "model_load_seconds": load_seconds,
        "total_inference_seconds": total_inference_seconds,
        "average_inference_seconds": average_inference_seconds,
    }

    result_document = {
        "engine": "PRIME Faster-Whisper base.en CPU int8",
        "generated_at": generated_at.isoformat(),
        "session_directory": str(session),
        "recordings": result_records,
        "summary": summary,
    }

    result_path.write_text(
        json.dumps(result_document, indent=2),
        encoding="utf-8",
    )

    print()
    print("=== Faster-Whisper Benchmark Summary ===")
    print("Exact matches:", f"{exact_matches}/{len(records)}")
    print(
        "Exact-match rate:",
        f"{exact_matches / len(records):.2%}",
    )
    print(
        "Aggregate WER:",
        f"{aggregate_wer:.4f} ({aggregate_wer:.2%})",
    )
    print(
        "Total inference time:",
        f"{total_inference_seconds:.3f} seconds",
    )
    print(
        "Average per command:",
        f"{average_inference_seconds:.3f} seconds",
    )
    print("Results:", result_path)

    parakeet_result = load_latest_parakeet_summary(session)

    if parakeet_result is not None:
        parakeet_path, parakeet_summary = parakeet_result

        print()
        print("=== Same-Dataset Engine Comparison ===")
        print("Parakeet results:", parakeet_path)
        print()
        print(
            "Engine          | Exact | WER     | Average inference"
        )
        print("-" * 62)
        print(
            "Parakeet FP16   | "
            f"{int(parakeet_summary['exact_matches'])}/"
            f"{int(parakeet_summary['recording_count'])}   | "
            f"{float(parakeet_summary['aggregate_word_error_rate']):7.2%} | "
            f"{float(parakeet_summary['average_inference_seconds']):.3f}s"
        )
        print(
            "Faster-Whisper  | "
            f"{exact_matches}/{len(records)}   | "
            f"{aggregate_wer:7.2%} | "
            f"{average_inference_seconds:.3f}s"
        )

    print()
    print("FASTER-WHISPER BENCHMARK EXECUTION PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
