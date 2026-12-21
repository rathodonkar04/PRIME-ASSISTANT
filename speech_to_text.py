from faster_whisper import WhisperModel


class PrimeSpeechRecognizer:
    def __init__(self):
        print("Loading PRIME speech-recognition model...")

        self.model = WhisperModel(
            "base.en",
            device="cpu",
            compute_type="int8",
            local_files_only=True,
        )

        print("Speech-recognition model ready.")

    def transcribe(self, audio_path: str) -> str:
        segments, _ = self.model.transcribe(
            audio_path,
            language="en",
            beam_size=5,
            vad_filter=True,
        )

        text_parts = [
            segment.text.strip()
            for segment in segments
            if segment.text.strip()
        ]

        return " ".join(text_parts)


if __name__ == "__main__":
    recognizer = PrimeSpeechRecognizer()
    command = recognizer.transcribe("microphone_test.wav")

    if command:
        print(f"\nYou said: {command}")
    else:
        print("\nNo speech was detected.")
