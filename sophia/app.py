"""The assistant core: routes each command to the right feature and runs commands one at a time
on a worker thread, so the window never freezes while Sophia listens or waits for a reply."""

from __future__ import annotations

import queue
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

from . import skills
from .bus import Bus
from .config import Settings, feature_report
from .speech import Listener, ListenError, Speaker

ECHO_GUARD_SECONDS = 0.8  # wait this long after Sophia stops talking before listening again
STOP_PATTERN = re.compile(
    r"(sophia[ ,]*)?(please[ ,]*)?(end|stop|exit|quit|bye|goodbye|good bye)([ ,]+(sophia|now|please))*"
    r"|(stop|end) listening|that'?s all|end conversation"
)

HELP_LINES = [
    "time, date",
    "play <song or video>",
    "weather in <city>, weather world",
    "who is <person>, what is <topic>, define <word>",
    "tell me a joke",
    "<number> plus <number>, times, minus, divided by",
    "system status",
    "remind me to <text> in <seconds> (or <minutes> minutes)",
    "screenshot",
    "whatsapp  (then say the number with country code and the message)",
    "email  (asks for recipient, subject and body)",
    "open <website name or address>, open notepad / calculator / paint / chrome / edge / spotify",
    "emotion or mood  (rough guess from your voice)",
    "help",
    "exit, quit, bye",
]


class Assistant:
    """Listens all the time, runs each recognised command on a worker thread, and speaks the reply.

    The listening thread only listens when no command is running and Sophia is not speaking,
    so she never hears her own voice or a half-finished command.
    """

    def __init__(self, settings: Settings, bus: Bus, speaker: Speaker, listener: Listener) -> None:
        self.settings = settings
        self.bus = bus
        self.speaker = speaker
        self.listener = listener
        self._commands: "queue.Queue[Optional[str]]" = queue.Queue()
        self._idle = threading.Event()
        self._idle.set()
        self._stopping = threading.Event()
        self._last_error_spoken = 0.0
        self._worker = threading.Thread(target=self._run, name="sophia-commands", daemon=True)
        self._worker.start()
        self._listen_thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------ public API
    def start(self) -> None:
        """Starts listening for voice commands. Called once the greeting has been spoken."""
        self._listen_thread = threading.Thread(target=self._listen_loop, name="sophia-listen", daemon=True)
        self._listen_thread.start()

    def submit(self, command: str) -> None:
        """Queues a command (spoken or internal). Commands run one after another."""
        command = (command or "").strip()
        if not command:
            return
        self._idle.clear()
        self._commands.put(command)

    def wait_idle(self, timeout: float = 30) -> bool:
        """Blocks until queued commands have finished. Used by tests."""
        return self._idle.wait(timeout)

    def is_stop_phrase(self, text: str) -> bool:
        return bool(STOP_PATTERN.fullmatch(" ".join(text.lower().split())))

    def end(self) -> None:
        """Says goodbye, stops listening and closes the program."""
        if self._stopping.is_set():
            return
        self._stopping.set()
        self.speaker.say("Goodbye!")
        self.bus.quit()

    # ------------------------------------------------------------ threads
    def _listen_loop(self) -> None:
        """Always listening. Audio is only heard when no command is running and Sophia is not
        talking; anything captured during those times is thrown away so it is never misheard."""
        while not self._stopping.is_set():
            if not self._idle.is_set() or self.speaker.is_busy() or self.speaker.seconds_since_speech() < ECHO_GUARD_SECONDS:
                self.listener.discard_pending()
                time.sleep(0.1)
                continue
            try:
                text = self.listener.listen_once(start_timeout=1.0)
            except ListenError as exc:
                self._say_error_once(str(exc))
                time.sleep(5)
                continue
            except Exception as exc:
                self.bus.log(f"Listening error: {exc}")
                time.sleep(2)
                continue
            if not text:
                continue
            if self.is_stop_phrase(text):
                self.end()
                break
            self.submit(text)

    def _say_error_once(self, message: str) -> None:
        """Speaks a listening problem at most once a minute, so it does not repeat forever."""
        now = time.monotonic()
        if now - self._last_error_spoken > 60:
            self._last_error_spoken = now
            self.speaker.say(message)
        else:
            self.bus.log(message)

    def _run(self) -> None:
        while True:
            command = self._commands.get()
            if command is None:
                break
            try:
                self.handle(command)
            except ListenError as exc:
                self.speaker.say(str(exc))
            except Exception as exc:  # never let one bad command stop the assistant
                self.bus.log(f"Error while running the command: {exc}")
                self.speaker.say("Sorry, something went wrong with that request.")
            finally:
                if self._commands.empty():
                    self.listener.discard_pending()
                    self._idle.set()

    # ------------------------------------------------------------ helpers used by handlers
    def say(self, text: str) -> None:
        self.speaker.say(text)

    def ask_by_voice(self, prompt: str) -> str:
        """Speaks a question and listens for the answer. Returns '' when nothing was heard."""
        self.speaker.say(prompt)
        self.listener.discard_pending()
        return self.listener.listen_once(start_timeout=8.0) or ""

    def ask_in_dialog(self, prompt: str, title: str = "Sophia") -> Optional[str]:
        return self.bus.ask(prompt, title=title)

    def quit(self) -> None:
        self.end()

    # ------------------------------------------------------------ routing
    def handle(self, raw: str) -> None:
        """Runs one command. Commands are checked in the order of ROUTES; the first match wins."""
        command = " ".join(raw.lower().split())
        for route in ROUTES:
            if route.matches(command):
                route.run(self, command)
                return
        self.say("I couldn't map that command. I'll search the web for you.")
        skills.web_search(command)


# ------------------------------------------------------------------ handlers

def _exit(app: Assistant, command: str) -> None:
    app.quit()


def _help(app: Assistant, command: str) -> None:
    for line in HELP_LINES:
        app.bus.log(f"  • {line}")
    app.say("You can ask me the time, the date, the weather, jokes, calculations, or to open a website, play music on YouTube, set a reminder, or take a screenshot. Say goodbye when you are finished.")


def _whatsapp(app: Assistant, command: str) -> None:
    details = app.ask_by_voice("Please say the number with country code, then your message.")
    if not details:
        app.say("I didn't catch that. Please try again.")
        return
    number, message, error = skills.parse_phone_and_message(details)
    if error:
        app.say(error)
        return
    answer = app.ask_by_voice(f"Send '{message}' to {number}? Say yes to send now, or no to schedule it.")
    if answer and "yes" in answer:
        app.say(skills.whatsapp_send(number, message))
        return
    hour = app.ask_by_voice("What hour, in 24 hour format?")
    minute = app.ask_by_voice("What minute?")
    try:
        when = (int(re.sub(r"\D", "", hour)), int(re.sub(r"\D", "", minute)))
        if not (0 <= when[0] <= 23 and 0 <= when[1] <= 59):
            raise ValueError
    except ValueError:
        app.say("That isn't a valid time. The message was not scheduled.")
        return
    app.say(skills.whatsapp_send(number, message, when))


def _email(app: Assistant, command: str) -> None:
    if not app.settings.email_address or not app.settings.email_password:
        app.say(skills.send_email("", "", "", "", ""))
        return
    to = app.ask_in_dialog("Recipient email address:", "Email")
    if not to:
        app.say("Email cancelled.")
        return
    subject = app.ask_in_dialog("Subject:", "Email") or ""
    body = app.ask_in_dialog("Message:", "Email") or ""
    app.say(skills.send_email(app.settings.email_address, app.settings.email_password, to.strip(), subject, body))


def _open(app: Assistant, command: str) -> None:
    target = command[len("open "):].strip()
    if not target:
        app.say("What should I open?")
        return
    url = skills.open_website(target)
    if url:
        app.say(f"Opened {target}.")
        return
    app.say(skills.open_program(target))


def _remind(app: Assistant, command: str) -> None:
    match = re.search(r"remind me to (.+?) in (\d+)\s*(seconds?|minutes?|mins?)?", command)
    if not match:
        app.say("Say it like: remind me to drink water in 30 seconds, or in 5 minutes.")
        return
    text, amount, unit = match.group(1).strip(), int(match.group(2)), (match.group(3) or "seconds")
    seconds = amount * 60 if unit.startswith(("min",)) else amount
    if seconds <= 0:
        app.say("The reminder time must be more than zero.")
        return

    def fire() -> None:
        app.bus.log(f"⏰ Reminder: {text}")
        app.speaker.say(f"Reminder: {text}", wait=False)
        app.bus.alert(text, title="Reminder")

    timer = threading.Timer(seconds, fire)
    timer.daemon = True
    timer.start()
    app.say(f"Reminder set for {amount} {unit if unit else 'seconds'}: {text}.")


def _weather(app: Assistant, command: str) -> None:
    city = skills.extract_city(command)
    if not city:
        city = app.ask_by_voice("Which city?")
    app.say(skills.get_weather(city, app.settings.weather_api_key))


def _screenshot(app: Assistant, command: str) -> None:
    app.say(skills.take_screenshot(app.settings.screenshot_dir))


def _system(app: Assistant, command: str) -> None:
    app.say(skills.system_status())


def _mood(app: Assistant, command: str) -> None:
    app.say("Please speak for three seconds. I am listening to your voice.")
    try:
        samples, rate = app.listener.record_samples(3)
    except ListenError as exc:
        app.say(str(exc))
        return
    pitch = skills.dominant_pitch(samples, rate)
    app.bus.log(f"📈 Dominant pitch: {int(pitch)} Hz")
    app.say(f"Your voice sounds {skills.pitch_to_mood(pitch)}. This is only a rough guess from pitch.")


def _joke(app: Assistant, command: str) -> None:
    app.say(skills.tell_joke())


def _play(app: Assistant, command: str) -> None:
    query = re.sub(r"\b(play|on youtube|youtube)\b", "", command).strip()
    app.say(skills.play_youtube(query))


def _time(app: Assistant, command: str) -> None:
    if re.search(r"\btime (in|at|for)\b", command) and not re.search(r"\b(in|at|for) (this|my|here|the computer)\b", command):
        app.say("I can only tell the time on this computer. It is " + skills.get_time() + " here.")
        return
    app.say("The time is " + skills.get_time())


def _date(app: Assistant, command: str) -> None:
    app.say("Today is " + skills.get_date())


def _math(app: Assistant, command: str) -> None:
    app.say("The result is " + skills.calculate(command))


def _small_talk(app: Assistant, command: str) -> None:
    if re.search(r"\b(thank you|thanks)\b", command):
        app.say("You're welcome!")
    elif re.search(r"\bhow are you\b", command):
        app.say(f"I'm doing well, thank you for asking. How can I help you?")
    elif re.search(r"\b(who are you|your name|what is your name|what's your name)\b", command):
        app.say(f"I am {app.settings.assistant_name}, your personal assistant.")
    else:
        app.say(f"Hello! I am {app.settings.assistant_name}. How can I help you?")


def _info(app: Assistant, command: str) -> None:
    query = re.sub(r"^.*?\b(who is|what is|define|tell me about)\b\s*", "", command).strip()
    app.say(skills.search_info(query))


# ------------------------------------------------------------------ routing table

@dataclass(frozen=True)
class Route:
    name: str
    matches: Callable[[str], bool]
    run: Callable[[Assistant, str], None]


def _has(pattern: str) -> Callable[[str], bool]:
    regex = re.compile(pattern)
    return lambda command: bool(regex.search(command))


def _has_math(command: str) -> bool:
    has_op = bool(re.search(r"[+*/]|\bplus\b|\bminus\b|\btimes\b|divided by|(?<=\d)\s*-\s*(?=\d)", command))
    return has_op and bool(re.search(r"\d", command))


# Order matters: specific commands first, the calculator and the general lookups last.
ROUTES: list[Route] = [
    Route("exit", lambda c: c in ("exit", "quit", "stop", "bye", "goodbye", "end"), _exit),
    Route("help", _has(r"^(help|what can you do|commands)\b"), _help),
    Route("whatsapp", _has(r"\bwhatsapp\b"), _whatsapp),
    Route("email", _has(r"\b(email|e-mail|mail)\b"), _email),
    Route("open", lambda c: c.startswith("open "), _open),
    Route("remind", _has(r"\bremind me\b"), _remind),
    Route("weather", _has(r"\bweather\b"), _weather),
    Route("screenshot", _has(r"\bscreenshot\b"), _screenshot),
    Route("system", _has(r"\bsystem (status|usage|info)\b|\bcpu\b|\bram\b"), _system),
    Route("mood", _has(r"\b(emotion|mood)\b"), _mood),
    Route("joke", _has(r"\bjoke\b"), _joke),
    Route("play", _has(r"\bplay\b"), _play),
    Route("time", _has(r"\btime\b"), _time),
    Route("date", _has(r"\bdate\b"), _date),
    Route("math", _has_math, _math),
    Route("small_talk", _has(r"\b(hi|hello|hey|good morning|good evening|good afternoon|how are you|thank you|thanks|who are you|your name)\b"), _small_talk),
    Route("info", _has(r"\b(who is|what is|define|tell me about)\b"), _info),
]
