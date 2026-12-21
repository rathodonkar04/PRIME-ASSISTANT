import pyttsx3

engine = pyttsx3.init("sapi5")
voices = engine.getProperty("voices")

print(f"Found {len(voices)} voices:\n")

for number, voice in enumerate(voices):
    print(f"VOICE {number}")
    print(f"Name: {voice.name}")
    print(f"ID: {voice.id}")
    print("-" * 50)