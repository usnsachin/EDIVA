from __future__ import annotations

import time

import pyautogui

from modules.audio_io import AudioIO, AudioConfig
from modules.stt import SpeechToText, STTConfig
from modules.nlu import NLU
from modules.persona import PersonaEngine
from modules.tts import TTS, TTSConfig
from modules.safety import SafetyModule, SafetyDecision
from modules.device_control import ActionDispatcher, DeviceAction, ActionResult
from modules.storage import Storage


def _write_note_in_notepad(
    device_control: ActionDispatcher, content: str, filename: str
) -> ActionResult:
    note_action = device_control.prepare_open_app_action("notepad")
    if note_action is None:
        return ActionResult(
            success=False,
            message="Notepad is not whitelisted in DeviceControl.",
            action_key="write_note",
            error="notepad_not_whitelisted",
        )

    device_control.execute(note_action)
    time.sleep(1.5)

    pyautogui.write(content, interval=0.02)
    pyautogui.hotkey("ctrl", "s")
    time.sleep(0.5)
    pyautogui.write(filename, interval=0.02)
    pyautogui.press("enter")

    return ActionResult(
        success=True,
        message=f"Wrote note and saved as '{filename}' in Notepad.",
        action_key="write_note",
    )


def _emotion_prefix_and_voice(emotion: str) -> tuple[str, int, float]:
    """
    Map emotion label -> sympathetic prefix (spoken before every reply)
    + recommended TTS rate and volume.

    Emotion labels come from NLU: very_negative, negative, neutral,
    positive, very_positive.
    """
    emotion = (emotion or "neutral").lower()

    if emotion == "very_negative":
        prefix = (
            "I can feel a lot of pain in your voice right now. "
            "You are not alone in this; I'm right here listening to you. "
        )
        return prefix, 145, 0.9

    if emotion == "negative":
        prefix = (
            "It sounds like things are a bit rough at the moment. "
            "Take a breath, I’m here with you and I will handle this part. "
        )
        return prefix, 155, 0.9

    if emotion == "positive":
        prefix = (
            "You sound quite cheerful, and I really love that energy from you. "
        )
        return prefix, 185, 0.95

    if emotion == "very_positive":
        prefix = (
            "You sound super excited, and that honestly makes me happy too. "
        )
        return prefix, 195, 0.95

    # neutral
    prefix = (
        "Alright, I hear you clearly. Let me calmly take care of this for you. "
    )
    return prefix, 175, 0.9


def main():
    print("===== EDIVA Emotion-Aware Assistant (single-command turns) =====")

    audio_io = AudioIO(AudioConfig())
    stt = SpeechToText(STTConfig(backend="online", language="en-IN"))
    nlu = NLU(locale="en-IN")
    persona = PersonaEngine()
    safety = SafetyModule()
    device_control = ActionDispatcher()
    tts = TTS(TTSConfig(rate=175, volume=0.9, voice_name_contains="zira"))
    storage = Storage()

    # Welcome sound
    welcome = "Hello sir, how can I help you today? Is everything alright?"
    print("\n💬 EDIVA welcome:")
    print(welcome)
    tts.speak(welcome, rate=180, volume=0.95)

    consecutive_failures = 0
    max_failures = 5

    try:
        while True:
            print("\n──────────────────── New turn ────────────────────\n")

            # 1) Capture one full command (until you stop speaking or timeout)
            wav_path = audio_io.capture_to_wav_file("input_audio.wav")

            # 2) STT
            print("\n🔎 EDIVA: Sending audio to STT backend...\n")
            text, confidence = stt.transcribe_wav(wav_path)

            if not text:
                consecutive_failures += 1
                print(
                    f"😕 EDIVA could not understand that (failure {consecutive_failures}/{max_failures})."
                )
                if consecutive_failures >= max_failures:
                    goodbye = (
                        "Sorry, I did not get any response for a while, so bye bye. "
                        "You can talk to me anytime."
                    )
                    print("\n💬 EDIVA reply:")
                    print(goodbye)
                    tts.speak(goodbye, rate=165, volume=0.9)
                    break

                tts.speak(
                    "Sorry, I could not understand that. You can speak again when you are ready.",
                    rate=170,
                    volume=0.9,
                )

                # Log failed turn with minimal info
                dummy_nlu = nlu.parse("")
                dummy_safety = safety.check("", "")
                storage.log_interaction(
                    Storage.new_record(
                        user_text="",
                        stt_confidence=confidence,
                        nlu_result=dummy_nlu,
                        assistant_reply="I am sorry, I could not understand that.",
                        safety_result=dummy_safety,
                        action_result=None,
                    )
                )
                continue

            # reset failure counter because we heard something
            consecutive_failures = 0

            print(f"🗣️  You said: {text}  (conf={confidence:.2f})")
            persona.add_user_turn(text)

            # 3) NLU
            nlu_result = nlu.parse(text)
            print(f"👉 Intent={nlu_result.intent}, Emotion={nlu_result.emotion}")

            # Exit intent → graceful shutdown
            if nlu_result.intent == "exit":
                farewell = (
                    "Got it buddy, I will go quiet now. Call me again whenever you need me."
                )
                print("\n💬 EDIVA reply:")
                print(farewell)
                prefix, rate, vol = _emotion_prefix_and_voice(nlu_result.emotion)
                tts.speak(prefix + farewell, rate=rate, volume=vol)
                break

            # 4) Persona / dialogue reply (preliminary)
            preliminary_reply = persona.generate_reply(nlu_result)

            # 5) Safety check
            safety_result = safety.check(
                user_text=text,
                candidate_reply=preliminary_reply.text,
            )
            print(f"🛡️  Safety decision: {safety_result.decision.value} ({safety_result.reason})")

            if safety_result.decision is SafetyDecision.PROCEED:
                base_reply = preliminary_reply.text
            else:
                base_reply = safety_result.safe_reply or preliminary_reply.text

            # 6) Blend emotion into reply text + voice
            prefix, rate, vol = _emotion_prefix_and_voice(nlu_result.emotion)
            final_reply_text = prefix + base_reply

            persona.add_assistant_turn(final_reply_text)

            print("\n💬 EDIVA reply:")
            print(final_reply_text)
            print(
                f"[response_id={preliminary_reply.response_id}, "
                f"suggested_action={preliminary_reply.suggested_action}, "
                f"safety={safety_result.decision.value}]"
            )

            # 7) Speak the reply (handles general chat + sympathy)
            tts.speak(final_reply_text, rate=rate, volume=vol)

            # 8) NLU-driven actions (AUTO, no confirmation)
            action_result: ActionResult | None = None

            if safety_result.decision is SafetyDecision.PROCEED:
                if nlu_result.intent == "open_app":
                    app_name = nlu_result.entities.get("app", "that application")
                    action: DeviceAction | None = device_control.prepare_open_app_action(app_name)

                    if action is None:
                        msg = (
                            f"I’m not allowed to control the app '{app_name}' yet. "
                            "I only support a safe whitelist like Notepad, Calculator, browsers, "
                            "Office, VS Code, VLC, Steam, Discord, WhatsApp and Telegram."
                        )
                        print("\n⚙️  Device control:")
                        print(msg)
                        tts.speak(prefix + msg, rate=rate, volume=vol)
                    else:
                        announce = f"Alright, {action.description.lower()} now."
                        print("\n⚙️  Device control:")
                        print(announce)
                        tts.speak(prefix + announce, rate=rate, volume=vol)

                        action_result = device_control.execute(action)
                        print(action_result.message)

                        if not action_result.success:
                            tts.speak(
                                "I tried to run that action, but something went wrong on this device.",
                                rate=rate,
                                volume=vol,
                            )

                elif nlu_result.intent == "write_note":
                    content = nlu_result.entities.get("content", "")
                    filename = nlu_result.entities.get("filename", "note")
                    print("\n📝 EDIVA: Writing note in Notepad and saving it.")
                    action_result = _write_note_in_notepad(device_control, content, filename)
                    print(action_result.message)
                    if action_result.success:
                        tts.speak(
                            prefix + "Your note has been written and saved.",
                            rate=rate,
                            volume=vol,
                        )
                    else:
                        tts.speak(
                            prefix
                            + "I could not save the note correctly. You may need to check Notepad.",
                            rate=rate,
                            volume=vol,
                        )

            # 9) Log interaction
            record = Storage.new_record(
                user_text=text,
                stt_confidence=confidence,
                nlu_result=nlu_result,
                assistant_reply=final_reply_text,
                safety_result=safety_result,
                action_result=action_result,
            )
            storage.log_interaction(record)

            # 10) Prompt for next command (one loop per command)
            tts.speak(
                "You can tell me your next command when you are ready.",
                rate=175,
                volume=0.9,
            )

            time.sleep(0.3)

    except KeyboardInterrupt:
        print("\n\nEDIVA: Stopping on keyboard interrupt. Goodbye buddy!")
        tts.speak("Stopping now. Goodbye buddy.", rate=170, volume=0.9)


if __name__ == "__main__":
    main()