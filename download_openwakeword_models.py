from pathlib import Path

from openwakeword.utils import download_models


# Find the directory containing this Python file.
PROJECT_ROOT = Path(__file__).resolve().parent

# Keep OpenWakeWord models separate from the old Sherpa models.
MODEL_DIR = PROJECT_ROOT / "models" / "wake_word" / "openwakeword"

# Create the complete folder structure if it does not exist.
MODEL_DIR.mkdir(parents=True, exist_ok=True)


print("=== PRIME OpenWakeWord Model Downloader ===")
print(f"Project folder: {PROJECT_ROOT}")
print(f"Model folder:   {MODEL_DIR}")
print()
print("Downloading OpenWakeWord foundation models...")
print("Downloading the temporary Hey Jarvis test model...")
print()


download_models(
    model_names=["hey_jarvis"],
    target_directory=str(MODEL_DIR),
)


# These are the ONNX files required for our first test.
required_onnx_models = [
    "melspectrogram.onnx",
    "embedding_model.onnx",
    "silero_vad.onnx",
    "hey_jarvis_v0.1.onnx",
]


# Check whether any required model is missing.
missing_models = [
    filename
    for filename in required_onnx_models
    if not (MODEL_DIR / filename).exists()
]


if missing_models:
    raise FileNotFoundError(
        "The following required models were not downloaded: "
        + ", ".join(missing_models)
    )


print()
print("Download completed successfully.")
print()
print("Files in the OpenWakeWord model folder:")


for model_file in sorted(MODEL_DIR.iterdir()):
    if model_file.is_file():
        size_mb = model_file.stat().st_size / (1024 * 1024)
        print(f"  {model_file.name:<30} {size_mb:>8.2f} MB")


print()
print("All required ONNX models are ready.")