from modules.tts import TTS, TTSConfig

tts = TTS(TTSConfig(rate=175, volume=0.9, voice_name_contains="zira"))

tts.speak("This is EDIVA speaking for the first time.")
tts.speak("This is the second sentence.")
tts.speak("And this is the third one, just to be sure everything works.")