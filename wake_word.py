import time
from pathlib import Path

import sounddevice as sd
import sherpa_onnx


# ---------------------------------------------------------
# AUDIO CONFIGURATION
# ---------------------------------------------------------

# Samsung USB headset microphone from your device list.
INPUT_DEVICE = 2

# Sherpa processes speech internally at 16 kHz.
SAMPLE_RATE = 16_000

# Read 100 milliseconds of audio at a time.
BLOCK_DURATION = 0.1
SAMPLES_PER_BLOCK = int(SAMPLE_RATE * BLOCK_DURATION)


# ---------------------------------------------------------
# MODEL FILE PATHS
# ---------------------------------------------------------

# __file__ means the location of this wake_word.py file.
PROJECT_ROOT = Path(__file__).resolve().parent

MODEL_DIR = (
    PROJECT_ROOT
    / "models"
    / "wake_word"
    / "sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20"
)

TOKENS_PATH = MODEL_DIR / "tokens.txt"
KEYWORDS_PATH = MODEL_DIR / "keywords.txt"

ENCODER_PATH = (
    MODEL_DIR
    / "encoder-epoch-13-avg-2-chunk-16-left-64.int8.onnx"
)

DECODER_PATH = (
    MODEL_DIR
    / "decoder-epoch-13-avg-2-chunk-16-left-64.onnx"
)

JOINER_PATH = (
    MODEL_DIR
    / "joiner-epoch-13-avg-2-chunk-16-left-64.int8.onnx"
)


class PrimeWakeWordDetector:
    """Listens to the microphone and detects the phrase 'Hey Prime'."""

    def __init__(self, input_device: int = INPUT_DEVICE):
        self.input_device = input_device

        self._validate_files()
        self._validate_microphone()

        self.keyword_spotter = sherpa_onnx.KeywordSpotter(
            tokens=str(TOKENS_PATH),
            encoder=str(ENCODER_PATH),
            decoder=str(DECODER_PATH),
            joiner=str(JOINER_PATH),
            keywords_file=str(KEYWORDS_PATH),

            # Keep CPU use low while PRIME waits.
            num_threads=1,

            # Number of possible recognition paths retained.
            max_active_paths=4,

            # Global defaults. Our keywords.txt also contains
            # phrase-specific values.
            keywords_score=1.5,
            keywords_threshold=0.35,

            num_trailing_blanks=1,
            provider="cpu",
        )

    @staticmethod
    def _validate_files():
        """Stop immediately if any required model file is missing."""

        required_files = [
            TOKENS_PATH,
            KEYWORDS_PATH,
            ENCODER_PATH,
            DECODER_PATH,
            JOINER_PATH,
        ]

        missing_files = [
            path for path in required_files if not path.is_file()
        ]

        if missing_files:
            missing_text = "\n".join(str(path) for path in missing_files)

            raise FileNotFoundError(
                "Required wake-word files are missing:\n"
                f"{missing_text}"
            )

    def _validate_microphone(self):
        """Check whether device 1 can record the required audio format."""

        sd.check_input_settings(
            device=self.input_device,
            channels=1,
            samplerate=SAMPLE_RATE,
            dtype="float32",
        )

    def wait_for_wake_word(self) -> str:
        """Block until 'Hey Prime' is detected, then return its label."""

        recognition_stream = self.keyword_spotter.create_stream()

        with sd.InputStream(
            device=self.input_device,
            channels=1,
            samplerate=SAMPLE_RATE,
            dtype="float32",
            blocksize=SAMPLES_PER_BLOCK,
        ) as microphone:

            while True:
                samples, overflowed = microphone.read(SAMPLES_PER_BLOCK)

                if overflowed:
                    print(
                        "\nWarning: microphone audio overflowed.",
                        flush=True,
                    )

                # Convert the two-dimensional microphone block
                # into one continuous array of samples.
                samples = samples.reshape(-1)

                recognition_stream.accept_waveform(
                    SAMPLE_RATE,
                    samples,
                )

                # Decode everything currently ready for processing.
                while self.keyword_spotter.is_ready(
                    recognition_stream
                ):
                    self.keyword_spotter.decode_stream(
                        recognition_stream
                    )

                result = self.keyword_spotter.get_result(
                    recognition_stream
                )

                if result:
                    self.keyword_spotter.reset_stream(
                        recognition_stream
                    )
                    return result


def main():
    print("Loading PRIME wake-word engine...")

    detector = PrimeWakeWordDetector()

    microphone_info = sd.query_devices(INPUT_DEVICE, "input")

    print(f"Microphone: {microphone_info['name']}")
    print('PRIME is waiting. Say "Hey Prime".')
    print("Press Ctrl+C to stop.")

    while True:
        detected_keyword = detector.wait_for_wake_word()

        print(
            f"\nWake word detected: {detected_keyword}",
            flush=True,
        )

        # Prevent an immediate repeated activation.
        time.sleep(1.0)

        print('PRIME is waiting. Say "Hey Prime" again.')


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nPRIME wake-word test stopped.")