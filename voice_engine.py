import pyttsx3


class PrimeVoice:
    def __init__(self):
        self.engine = pyttsx3.init("sapi5")

        voices = self.engine.getProperty("voices")
        self.engine.setProperty("voice", voices[0].id)

        # Slower delivery creates a calmer, commanding tone.
        self.engine.setProperty("rate", 135)
        self.engine.setProperty("volume", 1.0)

    def speak(self, text: str):
        print(f"PRIME: {text}")
        self.engine.say(text)
        self.engine.runAndWait()


if __name__ == "__main__":
    prime = PrimeVoice()
    prime.speak(
        "PRIME is online. Audio systems are operational. "
        "Ready for your command."
    )