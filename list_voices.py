import pyttsx3

engine = pyttsx3.init()
voices = engine.getProperty("voices")

print("Available voices:\n")
for idx, v in enumerate(voices):
    print(f"{idx}: {v.id} | name={v.name}")

print("\nType the index of the voice you want to test (e.g., 0 or 1).")
choice = int(input("Voice index: "))

engine.setProperty("voice", voices[choice].id)
engine.setProperty("rate", 175)
engine.setProperty("volume", 0.9)

print(f"\nTesting voice #{choice}: {voices[choice].name}")
engine.say("Hi, I am Ediva. I am here just for you.")
engine.runAndWait()