import wave
import sounddevice as sd

DEVICE_ID = 1
SAMPLE_RATE = 16000
DURATION_SECONDS = 5

print("Recording for 5 seconds. Speak now...")

audio = sd.rec(
    int(DURATION_SECONDS * SAMPLE_RATE),
    samplerate=SAMPLE_RATE,
    channels=1,
    dtype="int16",
    device=DEVICE_ID,
)

sd.wait()

with wave.open("microphone_test.wav", "wb") as audio_file:
    audio_file.setnchannels(1)
    audio_file.setsampwidth(2)
    audio_file.setframerate(SAMPLE_RATE)
    audio_file.writeframes(audio.tobytes())

print("Saved: microphone_test.wav")