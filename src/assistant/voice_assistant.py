"""CHAPPIE assistant — talk (voice) or type (text) to control skills.

    python chappie.py            # voice mode: speak, Chappie answers aloud
    python chappie.py --text     # text mode: type / paste YouTube links
"""
import os
import queue
import sys
import threading
import time
from typing import Optional

from src.core.memory import Memory
from src.core.queue import JobManager
from src.assistant.router import Router
from src.models.ollama_client import OllamaClient
from src.skills.shorts_skill import ShortsSkill
from src.utils.config import section
from src.utils.logger import get_logger

logger = get_logger("assistant")


class Speaker:
    """Owns the pyttsx3 engine on one thread (pyttsx3 isn't thread-safe), so
    background jobs can announce results while the main loop is listening."""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self._q: "queue.Queue[Optional[str]]" = queue.Queue()
        self._idle = threading.Event()
        self._idle.set()
        if enabled:
            threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        try:
            import comtypes  # type: ignore  # SAPI needs COM initialised on this thread

            comtypes.CoInitialize()
        except Exception:
            pass
        import pyttsx3

        engine = pyttsx3.init()
        engine.setProperty("rate", 185)
        while True:
            text = self._q.get()
            if text is None:
                break
            self._idle.clear()
            try:
                engine.say(text)
                engine.runAndWait()
            except Exception as e:
                logger.error(f"TTS error: {e}")
            finally:
                if self._q.empty():
                    self._idle.set()

    def say(self, text: str):
        if self.enabled and text:
            self._idle.clear()
            self._q.put(text)

    def wait(self, timeout: float = 30):
        if self.enabled:
            self._idle.wait(timeout)


class Chappie:
    def __init__(self, voice: bool = True):
        ollama_cfg = section("ollama")
        self.voice = voice
        self.memory = Memory()
        self.job_manager = JobManager()
        self.ollama = OllamaClient(
            base_url=ollama_cfg.get("base_url", "http://localhost:11434"),
            model_name=ollama_cfg.get("model", "gemma4:12b"),
        )
        self.router = Router(self.ollama)
        self.speaker = Speaker(enabled=voice)
        self.shorts = ShortsSkill(job_manager=self.job_manager, notify=self.announce)
        self.is_running = True

    # ------------------------------------------------------------------ output
    def announce(self, text: str):
        """Background notifications (job finished etc.)."""
        print(f"\n🔔 Chappie: {text}", flush=True)
        if not self.voice:
            print("You: ", end="", flush=True)
        self.memory.add_interaction("assistant", text)
        self.speaker.say(text)

    def respond(self, text: str):
        print(f"Chappie: {text}", flush=True)
        self.speaker.say(text)

    # ------------------------------------------------------------------ brain
    def handle(self, text: str) -> str:
        """Route one user message to an action and return the reply."""
        logger.info(f"User: {text}")
        history = self.memory.get_recent_context(limit=6)
        self.memory.add_interaction("user", text)

        decision = self.router.route(text, history, context=self.shorts.status())
        action, args, reply = decision["action"], decision["args"], decision["reply"]
        logger.info(f"Action: {action} {args}")

        try:
            if action == "make_shorts":
                job_id = self.shorts.make_shorts(
                    source=args.get("source"),
                    user_text=text,
                    num_clips=_to_int(args.get("num_clips")),
                    section_range=args.get("section"),
                    live_minutes=_to_float(args.get("live_minutes")),
                    crop=args.get("crop"),
                    style=args.get("style"),
                    hook=args.get("hook"),
                    watermark=args.get("watermark"),
                    broll=args.get("broll"),
                )
                src = self.job_manager.get_job(job_id).params.get("source", "")
                reply = (reply or "Theek hai, shorts bana raha hoon.") + \
                    f" (Source: {os.path.basename(src) if os.path.isfile(src) else src})"
            elif action == "watch_obs_start":
                reply = self.shorts.start_watch()
            elif action == "watch_obs_stop":
                reply = self.shorts.stop_watch()
            elif action == "job_status":
                reply = self.shorts.status()
            elif action == "cancel_jobs":
                n = self.shorts.cancel()
                reply = f"{n} job band kar diya." if n else "Koi job chal hi nahi raha."
            elif action == "retry_job":
                job = self.job_manager.get_job(self.shorts.retry())
                reply = f"Theek hai, job dobara chala raha hoon: {os.path.basename(job.params.get('source', ''))}"
            elif action == "clear_history":
                n = self.shorts.clear_history()
                reply = f"{n} purane job aur unke logs hata diye. Shorts videos safe hain." if n else "History pehle se khaali hai."
            elif action == "open_shorts_folder":
                reply = self.shorts.open_last_folder()
            elif action == "exit":
                reply = reply or "Bye! Chappie band ho raha hai."
                self.is_running = False
        except ValueError as e:  # unclear source etc. — say it to the user
            reply = str(e)
        except Exception as e:
            logger.exception("Action failed")
            reply = f"Kuch gadbad ho gayi: {e}"

        self.memory.add_interaction("assistant", reply)
        return reply

    # ------------------------------------------------------------------ input loops
    def run_text(self):
        print("CHAPPIE text mode. YouTube link paste karo ya kuch bhi pucho. ('exit' to quit)\n")
        while self.is_running:
            try:
                text = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not text:
                continue
            if text.lower() in ("exit", "quit", "bye"):
                break
            self.respond(self.handle(text))
        self.shutdown()

    def run_voice(self):
        import speech_recognition as sr

        lang = section("assistant").get("listen_language", "en-IN")
        recognizer = sr.Recognizer()
        recognizer.dynamic_energy_threshold = True
        self.respond("Chappie system online. Bolo, kya karna hai?")
        with sr.Microphone() as source:
            recognizer.adjust_for_ambient_noise(source, duration=1)
            while self.is_running:
                self.speaker.wait()  # don't listen to our own voice
                try:
                    print("🎤 Listening...", flush=True)
                    audio = recognizer.listen(source, timeout=8, phrase_time_limit=12)
                    text = recognizer.recognize_google(audio, language=lang)
                except sr.WaitTimeoutError:
                    continue
                except sr.UnknownValueError:
                    continue
                except KeyboardInterrupt:
                    break
                except Exception as e:
                    logger.error(f"Speech recognition error: {e}")
                    time.sleep(1)
                    continue
                print(f"You: {text}", flush=True)
                self.respond(self.handle(text))
        self.shutdown()

    def shutdown(self):
        self.shorts.stop_watch()
        self.speaker.wait(10)
        print("Chappie band.")


def _to_int(v) -> Optional[int]:
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _to_float(v) -> Optional[float]:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


if __name__ == "__main__":
    text_mode = "--text" in sys.argv
    bot = Chappie(voice=not text_mode)
    bot.run_text() if text_mode else bot.run_voice()
