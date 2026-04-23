from modules.tts import TTS, TTSConfig

tts = TTS(TTSConfig(rate=175, volume=0.9, voice_name_contains="zira"))
tts.speak("Hi, I am Ediva. I am your sweet voice assistant.")