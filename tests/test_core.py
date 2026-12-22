"""Tests for the Sophia core. No microphone, speakers, window, internet or Windows-only package is
needed: every hardware and network call is replaced with a fake.

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from sophia import skills  # noqa: E402
from sophia.app import Assistant  # noqa: E402
from sophia.bus import Bus  # noqa: E402
from sophia.config import Settings, feature_report, load_settings  # noqa: E402
from sophia.speech import Listener, ListenError, MicCapture, Speaker, _default_recognize, configure_voice  # noqa: E402


# ------------------------------------------------------------------ fakes

class FakeSpeaker:
    def __init__(self):
        self.spoken: list[str] = []

    def say(self, text, wait=True):
        self.spoken.append(text)

    def is_busy(self):
        return False

    def seconds_since_speech(self):
        return 10.0


class FakeListener:
    def __init__(self, answers=(), samples=None):
        self.answers = list(answers)
        self.samples = samples if samples is not None else np.zeros(3 * 44100)

    def listen_once(self, start_timeout=8.0):
        if not self.answers:
            return None
        return self.answers.pop(0)

    def discard_pending(self):
        pass

    def record_samples(self, seconds):
        return self.samples, 44100


class FakeTimer:
    created: list = []

    def __init__(self, seconds, fn):
        self.seconds, self.fn, self.daemon = seconds, fn, False
        FakeTimer.created.append(self)

    def start(self):
        pass


def settings(**overrides) -> Settings:
    base = dict(assistant_name="Sophia", weather_api_key="", email_address="", email_password="",
                voice_name="", screenshot_dir=Path("shots"), log_file=Path(tempfile.gettempdir()) / "x.log")
    base.update(overrides)
    return Settings(**base)


def make_app(answers=(), **cfg):
    bus = Bus()
    speaker = FakeSpeaker()
    listener = FakeListener(answers)
    app = Assistant(settings(**cfg), bus, speaker, listener)
    return app, bus, speaker


def events(bus, kind):
    return [e for e in bus.drain() if e[0] == kind]


# ------------------------------------------------------------------ command routing

class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.app, self.bus, self.speaker = make_app()

    def said(self, command):
        self.speaker.spoken.clear()
        self.app.handle(command)
        return " | ".join(self.speaker.spoken)

    def test_time_and_date(self):
        self.assertIn("The time is", self.said("what time is it"))
        self.assertIn("Today is", self.said("what is the date"))

    def test_times_is_multiplication_not_time(self):
        self.assertEqual(self.said("10 times 4"), "The result is 40")

    def test_calculator_inside_a_question_beats_lookup(self):
        self.assertEqual(self.said("what is 5 plus 3"), "The result is 8")

    def test_subtraction_with_spaces(self):
        self.assertEqual(self.said("5 - 3"), "The result is 2")

    def test_lookup(self):
        with mock.patch.object(skills, "search_info", return_value="SUMMARY") as info:
            self.assertEqual(self.said("who is albert einstein"), "SUMMARY")
            info.assert_called_once_with("albert einstein")

    def test_display_is_not_youtube(self):
        with mock.patch.object(skills, "play_youtube") as yt, mock.patch.object(skills, "web_search", return_value=""):
            self.said("display my files")
            yt.assert_not_called()

    def test_play_youtube(self):
        with mock.patch.object(skills, "play_youtube", return_value="Playing despacito") as yt:
            self.said("play despacito")
            yt.assert_called_once_with("despacito")

    def test_open_known_website_and_program(self):
        with mock.patch.object(skills, "open_website", return_value="https://www.amazon.in") as w:
            self.said("open amazon")
            w.assert_called_once_with("amazon")
        with mock.patch.object(skills, "open_website", return_value=None), \
                mock.patch.object(skills, "open_program", return_value="Opened notepad.") as p:
            self.assertEqual(self.said("open notepad"), "Opened notepad.")
            p.assert_called_once_with("notepad")

    def test_whatsapp_with_plus_is_not_calculator(self):
        app, bus, speaker = make_app(answers=["91 6361890852 hi there", "yes"])
        with mock.patch.object(skills, "whatsapp_send", return_value="WhatsApp message sent.") as send:
            app.handle("whatsapp")
            send.assert_called_once_with("+916361890852", "hi there")
        self.assertIn("WhatsApp message sent.", speaker.spoken)

    def test_whatsapp_schedule_path(self):
        app, bus, speaker = make_app(answers=["91 6361890852 hi", "no", "21", "5"])
        with mock.patch.object(skills, "whatsapp_send", return_value="scheduled") as send:
            app.handle("whatsapp")
            send.assert_called_once_with("+916361890852", "hi", (21, 5))

    def test_whatsapp_bad_time_is_refused(self):
        app, bus, speaker = make_app(answers=["91 6361890852 hi", "no", "25", "0"])
        with mock.patch.object(skills, "whatsapp_send") as send:
            app.handle("whatsapp")
            send.assert_not_called()
        self.assertIn("That isn't a valid time. The message was not scheduled.", speaker.spoken)

    def test_email_without_settings(self):
        self.assertIn("Email is not set up", self.said("send an email"))

    def test_email_uses_dialogs(self):
        app, bus, speaker = make_app(email_address="me@gmail.com", email_password="pw")

        answers = iter(["friend@example.com", "Hello", "How are you?"])
        bus.ask = mock.MagicMock(side_effect=lambda prompt, title="Sophia", timeout=300: next(answers))
        with mock.patch.object(skills, "send_email", return_value="Email sent successfully.") as send:
            app.handle("email")
            send.assert_called_once_with("me@gmail.com", "pw", "friend@example.com", "Hello", "How are you?")
        self.assertIn("Email sent successfully.", speaker.spoken)

    def test_email_cancelled(self):
        app, bus, speaker = make_app(email_address="me@gmail.com", email_password="pw")
        bus.ask = mock.MagicMock(return_value=None)
        with mock.patch.object(skills, "send_email") as send:
            app.handle("email")
            send.assert_not_called()
        self.assertIn("Email cancelled.", speaker.spoken)

    def test_reminder_seconds_and_minutes(self):
        FakeTimer.created.clear()
        with mock.patch("sophia.app.threading.Timer", FakeTimer):
            self.said("remind me to drink water in 30 seconds")
            self.said("remind me to stretch in 5 minutes")
        self.assertEqual([t.seconds for t in FakeTimer.created], [30, 300])

    def test_reminder_fires_speech_and_alert(self):
        FakeTimer.created.clear()
        with mock.patch("sophia.app.threading.Timer", FakeTimer):
            self.said("remind me to drink water in 1 second")
        FakeTimer.created[0].fn()
        alerts = events(self.bus, "alert")
        self.assertEqual(alerts[0][1:], ("Reminder", "drink water"))

    def test_reminder_needs_a_time(self):
        self.assertIn("Say it like", self.said("remind me to drink water"))

    def test_weather_city_and_missing_city(self):
        with mock.patch.object(skills, "get_weather", return_value="sunny") as w:
            self.assertEqual(self.said("weather in London"), "sunny")
            w.assert_called_once_with("london", "")

    def test_weather_asks_by_voice_when_no_city(self):
        app, bus, speaker = make_app(answers=["paris"])
        with mock.patch.object(skills, "get_weather", return_value="rain") as w:
            app.handle("weather")
            w.assert_called_once_with("paris", "")

    def test_screenshot(self):
        with mock.patch.object(skills, "take_screenshot", return_value="Saved screenshot to x") as s:
            self.assertEqual(self.said("take a screenshot"), "Saved screenshot to x")
            s.assert_called_once()

    def test_joke_and_system(self):
        with mock.patch.object(skills, "tell_joke", return_value="JOKE"):
            self.assertEqual(self.said("tell me a joke"), "JOKE")
        with mock.patch.object(skills, "system_status", return_value="CPU 5%"):
            self.assertEqual(self.said("system status"), "CPU 5%")

    def test_help_lists_commands(self):
        self.said("help")
        logged = " ".join(e[1] for e in events(self.bus, "log"))
        self.assertIn("time, date", logged)
        self.assertIn("whatsapp", logged)

    def test_exit_says_goodbye_and_quits(self):
        self.said("exit")
        self.assertIn("Goodbye!", self.speaker.spoken)
        self.assertTrue(events(self.bus, "quit"))

    def test_weather_city_with_fillers(self):
        with mock.patch.object(skills, "get_weather", return_value="sunny") as w:
            self.said("weather in london please")
            w.assert_called_with("london", "")
            self.said("what's the weather like in new york")
            w.assert_called_with("new york", "")

    def test_time_in_another_place_is_honest(self):
        self.assertIn("only tell the time on this computer", self.said("what's the time in tokyo"))

    def test_small_talk(self):
        self.assertIn("I'm doing well", self.said("hello how are you"))
        self.assertIn("I am Sophia", self.said("what is your name"))
        self.assertIn("You're welcome", self.said("thank you"))

    def test_end_is_a_stop_word(self):
        self.said("end")
        self.assertTrue(events(self.bus, "quit"))

    def test_mood_uses_recorded_voice(self):
        app, bus, speaker = make_app()
        app.listener = FakeListener(samples=sine(200))
        app.handle("what is my mood")
        self.assertIn("bright, maybe happy", " ".join(speaker.spoken))

    def test_unknown_goes_to_web_search(self):
        with mock.patch.object(skills, "web_search", return_value="") as ws:
            self.said("random words here")
            ws.assert_called_once_with("random words here")


# ------------------------------------------------------------------ skills

def sine(freq, seconds=1.0, rate=44100):
    t = np.arange(int(seconds * rate)) / rate
    return 0.5 * np.sin(2 * np.pi * freq * t)


class SkillsTests(unittest.TestCase):
    def test_calculator(self):
        self.assertEqual(skills.calculate("what is 5 plus 3"), "8")
        self.assertEqual(skills.calculate("9 divided by 3"), "3")
        self.assertEqual(skills.calculate("8 minus 2"), "6")
        self.assertEqual(skills.calculate("2.5 times 2"), "5")
        self.assertEqual(skills.calculate("2 ** 99999"), "Calculation error.")
        self.assertEqual(skills.calculate("1 divided by 0"), "Calculation error.")
        self.assertEqual(skills.calculate("plus"), "Calculation error.")

    def test_phone_parsing(self):
        self.assertEqual(skills.parse_phone_and_message("91 6361890852 hello there"),
                         ("+916361890852", "hello there", None))
        number, message, _ = skills.parse_phone_and_message("+91 9170 2270 8539 hi how are you")
        self.assertEqual((number, message), ("+919170227085", "hi how are you"))
        self.assertEqual(skills.parse_phone_and_message("91 6361890852")[1], "hello")
        self.assertIsNotNone(skills.parse_phone_and_message("12")[2])

    def test_email_validation_and_missing_setup(self):
        self.assertIn("not set up", skills.send_email("", "", "a@b.com", "s", "b"))
        self.assertIn("not a valid email", skills.send_email("me@x.com", "pw", "not-an-email", "s", "b"))

    def test_email_login_failure_is_reported(self):
        import smtplib

        smtp = mock.MagicMock()
        smtp.return_value.__enter__.return_value.login.side_effect = smtplib.SMTPAuthenticationError(535, b"no")
        with mock.patch.object(skills.smtplib, "SMTP", smtp):
            self.assertIn("App Password", skills.send_email("me@x.com", "pw", "you@x.com", "s", "b"))

    def test_weather_without_key(self):
        self.assertIn("WEATHER_API_KEY", skills.get_weather("Paris", ""))

    def test_weather_parsing_and_errors(self):
        ok = mock.MagicMock()
        ok.json.return_value = {"cod": 200, "name": "Paris", "sys": {"country": "FR"},
                                "weather": [{"description": "clear sky"}],
                                "main": {"temp": 21.5, "feels_like": 20.9, "humidity": 40},
                                "wind": {"speed": 3.1}}
        with mock.patch.object(skills.requests, "get", return_value=ok):
            text = skills.get_weather("Paris", "key")
        self.assertIn("Clear sky", text)
        self.assertIn("21.5°C", text)

        missing = mock.MagicMock()
        missing.json.return_value = {"cod": "404", "message": "city not found"}
        with mock.patch.object(skills.requests, "get", return_value=missing):
            self.assertIn("couldn't find weather for Atlantis", skills.get_weather("Atlantis", "key"))

        with mock.patch.object(skills.requests, "get", side_effect=skills.requests.ConnectionError("down")):
            self.assertIn("unavailable", skills.get_weather("Paris", "key"))

    def test_website_resolution(self):
        with mock.patch.object(skills.webbrowser, "open") as op:
            self.assertEqual(skills.open_website("amazon"), "https://www.amazon.in")
            self.assertEqual(skills.open_website("https://example.org"), "https://example.org")
            self.assertIsNone(skills.open_website("not a site"))
            self.assertEqual(op.call_count, 2)

    def test_program_lookup(self):
        with mock.patch.object(skills.shutil, "which", return_value=r"C:\Windows\notepad.exe"):
            self.assertEqual(skills.find_program("notepad"), r"C:\Windows\notepad.exe")
        with mock.patch.object(skills.shutil, "which", return_value=None):
            self.assertIsNone(skills.find_program("notepad"))
        self.assertIsNone(skills.find_program("unknown-app"))

    def test_pitch_detection(self):
        self.assertAlmostEqual(skills.dominant_pitch(sine(200), 44100), 200, delta=2)
        self.assertEqual(skills.dominant_pitch(np.zeros(44100), 44100), 0.0)

    def test_mood_mapping(self):
        self.assertEqual(skills.pitch_to_mood(0), "unable to detect")
        self.assertEqual(skills.pitch_to_mood(100), "low and calm, maybe tired or sad")
        self.assertEqual(skills.pitch_to_mood(150), "neutral")
        self.assertEqual(skills.pitch_to_mood(200), "bright, maybe happy")
        self.assertEqual(skills.pitch_to_mood(300), "high, maybe excited or upset")

    def test_wikipedia_missing_falls_back_to_search(self):
        with mock.patch.dict(sys.modules, {"wikipedia": None}), mock.patch.object(skills.webbrowser, "open"):
            self.assertIn("Wikipedia is not installed", skills.search_info("python"))


# ------------------------------------------------------------------ settings and feature check

class SettingsTests(unittest.TestCase):
    def test_load_from_env_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text("ASSISTANT_NAME=Nova\nWEATHER_API_KEY=abc\nVOICE_NAME=Microsoft Zira\n", encoding="utf-8")
            # A clean environment, so only the .env file supplies the values.
            with mock.patch.dict("os.environ", {}, clear=True):
                cfg = load_settings(env)
            self.assertEqual(cfg.assistant_name, "Nova")
            self.assertEqual(cfg.weather_api_key, "abc")
            self.assertEqual(cfg.voice_name, "Microsoft Zira")

    def test_defaults(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            cfg = load_settings(Path("does-not-exist.env"))
        self.assertEqual(cfg.assistant_name, "Sophia")
        self.assertEqual(cfg.voice_name, "")

    def test_feature_report_flags_missing_settings(self):
        report = dict((name, (ok, note)) for name, ok, note in feature_report(settings()))
        self.assertFalse(report["Weather"][0])
        self.assertIn("WEATHER_API_KEY", report["Weather"][1])
        self.assertFalse(report["Email"][0])
        self.assertTrue(report["Time, date, calculator"][0])


# ------------------------------------------------------------------ bus

class BusTests(unittest.TestCase):
    def test_log_events_in_order_and_file_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            bus = Bus(Path(tmp) / "sub" / "sophia.log")
            bus.log("one")
            bus.log("two")
            self.assertEqual([e[1] for e in bus.drain()], ["one", "two"])
            self.assertEqual(len((Path(tmp) / "sub" / "sophia.log").read_text(encoding="utf-8").splitlines()), 2)

    def test_ask_returns_the_answer_from_the_window(self):
        bus = Bus()
        result = {}

        def worker():
            result["value"] = bus.ask("Name?")

        t = threading.Thread(target=worker)
        t.start()
        kind, title, prompt, reply = bus.events.get(timeout=2)
        self.assertEqual(prompt, "Name?")
        reply.put("Ada")
        t.join(2)
        self.assertEqual(result["value"], "Ada")

    def test_ask_times_out(self):
        self.assertIsNone(Bus().ask("Name?", timeout=0.05))


# ------------------------------------------------------------------ speech threads

class AlwaysOnTests(unittest.TestCase):
    """End to end without a window: a microphone that keeps producing audio, a speech engine that
    records what it says, and recognised text. Requests must be answered and goodbye must stop her."""
    RATE, BLOCK = 16000, int(0.1 * 16000)

    def test_requests_are_answered_and_goodbye_stops_her(self):
        phrases = iter(["what time is it", "what is 4 times 4", "goodbye"])
        spoken_engine_lines = []

        class Engine:
            def setProperty(self, *a):
                pass

            def getProperty(self, name):
                return []

            def say(self, text):
                spoken_engine_lines.append(text)

            def runAndWait(self):
                pass

            def stop(self):
                pass

        def speech_blocks():
            # One short sentence of loud audio followed by a pause, forever.
            loud = sine(220, 0.9, self.RATE) * 0.3
            for i in range(0, len(loud), self.BLOCK):
                yield loud[i:i + self.BLOCK]
            for _ in range(10):
                yield np.zeros(self.BLOCK)

        def stream_factory(rate, frame_size):
            class Stream:
                def __enter__(self):
                    self.gen = self.source()
                    return self

                def __exit__(self, *exc):
                    return False

                def source(self):
                    while True:
                        yield from ([np.zeros(frame_size)] * 5)
                        yield from speech_blocks()
                        time.sleep(0.005)

                def read(self, n):
                    time.sleep(0.002)
                    return next(self.gen).reshape(-1, 1), False

            return Stream()

        bus = Bus()
        speaker = Speaker(bus, engine_factory=Engine)
        capture = MicCapture(sample_rate=self.RATE, open_stream=stream_factory)
        listener = Listener(bus, capture=capture, recognize=lambda pcm, rate: next(phrases, "goodbye"),
                            is_paused=lambda: speaker.is_busy() or speaker.seconds_since_speech() < 0.1)
        app = Assistant(settings(), bus, speaker, listener)
        capture.start()
        app.start()

        deadline = time.time() + 20
        while time.time() < deadline and not events(bus, "quit"):
            time.sleep(0.05)
        capture.stop()
        self.assertIn("The time is", " ".join(spoken_engine_lines), spoken_engine_lines)
        self.assertIn("The result is 16", " ".join(spoken_engine_lines), spoken_engine_lines)
        self.assertIn("Goodbye!", spoken_engine_lines)


class SpeakerTests(unittest.TestCase):
    def test_speaks_in_order_on_one_thread(self):
        spoken, threads = [], set()

        class Engine:
            def setProperty(self, *a):
                pass

            def say(self, text):
                threads.add(threading.get_ident())
                spoken.append(text)

            def runAndWait(self):
                pass

            def stop(self):
                pass

        bus = Bus()
        speaker = Speaker(bus, engine_factory=Engine)
        speaker.say("first")
        speaker.say("second")
        self.assertEqual(spoken, ["first", "second"])
        self.assertEqual(len(threads), 1)
        self.assertIn("🤖 first", [e[1] for e in bus.drain() if e[0] == "log"])

    def test_missing_voice_engine_is_reported_not_fatal(self):
        def broken():
            raise RuntimeError("no voices installed")

        bus = Bus()
        speaker = Speaker(bus, engine_factory=broken)
        time.sleep(0.05)
        speaker.say("hello")
        self.assertFalse(speaker.available)
        logged = " ".join(e[1] for e in bus.drain() if e[0] == "log")
        self.assertIn("Voice output is not available", logged)
        self.assertIn("hello", logged)


class ListenerTests(unittest.TestCase):
    """Feeds synthetic 0.1-second blocks straight into the capture buffer."""
    RATE = 16000
    BLOCK = int(0.1 * 16000)

    def listener(self, recognize=None, is_paused=None):
        capture = MicCapture(sample_rate=self.RATE, open_stream=lambda r, b: None)
        return Listener(Bus(), capture=capture, recognize=recognize or (lambda pcm, rate: "ok"),
                        is_paused=is_paused)

    def blocks_of(self, signal):
        return [signal[i:i + self.BLOCK] for i in range(0, len(signal), self.BLOCK)]

    def quiet(self, n):
        return [np.full(self.BLOCK, 0.001) for _ in range(n)]

    def speech(self, seconds=1.0, amplitude=0.3):
        return self.blocks_of(sine(220, seconds, self.RATE) * amplitude)

    def feed(self, listener, blocks):
        for b in blocks:
            listener.capture.blocks.put(b)

    def test_speech_is_recognised_after_a_pause(self):
        listener = self.listener(recognize=lambda pcm, rate: "  What Time Is It  ")
        self.feed(listener, self.quiet(5) + self.speech(1.0) + self.quiet(12))
        self.assertEqual(listener.listen_once(start_timeout=3), "what time is it")

    def test_first_word_is_not_cut_off(self):
        captured = {}

        def recognize(pcm, rate):
            captured["len"] = len(pcm) // 2
            return "ok"

        listener = self.listener(recognize=recognize)
        self.feed(listener, self.quiet(5) + self.speech(1.0) + self.quiet(12))
        listener.listen_once(start_timeout=3)
        # 1.0 s of speech + pre-roll + 0.8 s pause: the recording starts before the loud part.
        self.assertGreaterEqual(captured["len"], int(self.RATE * 1.0))

    def test_recording_stops_at_the_pause_not_a_fixed_length(self):
        captured = {}

        def recognize(pcm, rate):
            captured["seconds"] = len(pcm) / 2 / rate
            return "ok"

        listener = self.listener(recognize=recognize)
        self.feed(listener, self.quiet(5) + self.speech(1.0) + self.quiet(40))
        listener.listen_once(start_timeout=3)
        self.assertLess(captured["seconds"], 3.0)

    def test_nothing_said_returns_none_after_the_timeout(self):
        listener = self.listener(recognize=lambda pcm, rate: "should not be called")
        self.feed(listener, self.quiet(40))
        self.assertIsNone(listener.listen_once(start_timeout=1))

    def test_a_click_is_not_a_request(self):
        listener = self.listener(recognize=lambda pcm, rate: "should not be called")
        self.feed(listener, self.quiet(5) + self.speech(0.2) + self.quiet(12))
        self.assertIsNone(listener.listen_once(start_timeout=3))

    def test_audio_while_paused_is_thrown_away(self):
        paused = {"value": True}
        listener = self.listener(recognize=lambda pcm, rate: "should not be called",
                                 is_paused=lambda: paused["value"])
        self.feed(listener, self.quiet(5) + self.speech(1.0) + self.quiet(12))
        self.assertIsNone(listener.listen_once(start_timeout=3))
        self.assertTrue(listener.capture.blocks.empty())

    def test_unrecognised_speech_returns_none_quietly(self):
        listener = self.listener(recognize=lambda pcm, rate: None)
        self.feed(listener, self.quiet(5) + self.speech(1.0) + self.quiet(12))
        self.assertIsNone(listener.listen_once(start_timeout=3))

    def test_audio_is_converted_to_16_bit(self):
        captured = {}

        def recognize(pcm, rate):
            captured["pcm"] = pcm
            return "ok"

        loud = [np.full(self.BLOCK, 2.0), np.full(self.BLOCK, -2.0)]
        listener = self.listener(recognize=recognize)
        self.feed(listener, self.quiet(5) + loud * 3 + self.quiet(12))
        listener.listen_once(start_timeout=3)
        samples = np.frombuffer(captured["pcm"], dtype=np.int16)
        self.assertIn(32767, samples)
        self.assertIn(-32768, samples)

    def test_mic_buffer_keeps_audio_between_requests(self):
        capture = MicCapture(sample_rate=self.RATE, open_stream=lambda r, b: None)
        for b in self.quiet(3):
            capture.blocks.put(b)
        self.assertEqual(capture.blocks.qsize(), 3)  # nothing is lost while no one is listening

    def test_unknown_words_are_not_an_error(self):
        class UnknownValueError(Exception):
            pass

        class Recognizer:
            def recognize_google(self, audio, language=None):
                raise UnknownValueError()

        fake_sr = types.SimpleNamespace(UnknownValueError=UnknownValueError, RequestError=RuntimeError,
                                        Recognizer=Recognizer, AudioData=lambda *a: None)
        with mock.patch.dict(sys.modules, {"speech_recognition": fake_sr}):
            self.assertIsNone(_default_recognize(b"", 16000))

    def test_internet_problem_is_a_user_message(self):
        class RequestError(Exception):
            pass

        class Recognizer:
            def recognize_google(self, audio, language=None):
                raise RequestError()

        fake_sr = types.SimpleNamespace(UnknownValueError=ValueError, RequestError=RequestError,
                                        Recognizer=Recognizer, AudioData=lambda *a: None)
        with mock.patch.dict(sys.modules, {"speech_recognition": fake_sr}):
            with self.assertRaisesRegex(ListenError, "internet"):
                _default_recognize(b"", 16000)

    def test_language_is_passed_to_the_recogniser(self):
        seen = {}

        class Recognizer:
            def recognize_google(self, audio, language=None):
                seen["language"] = language
                return "hi"

        fake_sr = types.SimpleNamespace(UnknownValueError=ValueError, RequestError=RuntimeError,
                                        Recognizer=Recognizer, AudioData=lambda *a: None)
        with mock.patch.dict(sys.modules, {"speech_recognition": fake_sr}):
            _default_recognize(b"", 16000, "en-IN")
        self.assertEqual(seen["language"], "en-IN")

    def test_no_microphone_is_a_user_message(self):
        sd = mock.MagicMock()
        sd.query_devices.side_effect = RuntimeError("no device")
        with mock.patch.dict(sys.modules, {"sounddevice": sd}):
            with self.assertRaisesRegex(ListenError, "No microphone"):
                from sophia.speech import _default_open_stream
                _default_open_stream(16000, 1600)

    def test_microphone_failure_is_reported_and_retried(self):
        messages = []
        attempts = {"n": 0}

        def open_stream(rate, block):
            attempts["n"] += 1
            raise ListenError("No microphone was found.")

        capture = MicCapture(sample_rate=self.RATE, open_stream=open_stream,
                             on_status=messages.append, retry_seconds=0.05)
        capture.start()
        time.sleep(0.3)
        capture.stop()
        self.assertGreaterEqual(attempts["n"], 2)
        self.assertIn("No microphone was found.", messages)


class VoiceTests(unittest.TestCase):
    def test_female_voice_is_chosen_when_installed(self):
        voices = [types.SimpleNamespace(name="Microsoft David Desktop", id="david"),
                  types.SimpleNamespace(name="Microsoft Zira Desktop", id="zira")]
        engine = mock.MagicMock()
        engine.getProperty.return_value = voices
        used = configure_voice(engine, "", 165)
        self.assertEqual(used, "Microsoft Zira Desktop")
        engine.setProperty.assert_any_call("voice", "zira")
        engine.setProperty.assert_any_call("rate", 165)

    def test_voice_name_setting_overrides_the_choice(self):
        voices = [types.SimpleNamespace(name="Microsoft Zira Desktop", id="zira"),
                  types.SimpleNamespace(name="Microsoft Hazel Desktop", id="hazel")]
        engine = mock.MagicMock()
        engine.getProperty.return_value = voices
        self.assertEqual(configure_voice(engine, "hazel", 165), "Microsoft Hazel Desktop")

    def test_no_female_voice_keeps_the_default(self):
        engine = mock.MagicMock()
        engine.getProperty.return_value = [types.SimpleNamespace(name="Microsoft David", id="david")]
        self.assertEqual(configure_voice(engine, "", 165), "")
        engine.setProperty.assert_called_once_with("rate", 165)

    def test_each_reply_gets_a_fresh_engine(self):
        created = []

        class Engine:
            def __init__(self):
                created.append(self)
                self.said = []

            def setProperty(self, *a):
                pass

            def getProperty(self, name):
                return []

            def say(self, text):
                self.said.append(text)

            def runAndWait(self):
                pass

            def stop(self):
                pass

        bus = Bus()
        speaker = Speaker(bus, engine_factory=Engine)
        speaker.say("first")
        speaker.say("second")
        self.assertEqual(len(created), 2)
        self.assertEqual([e.said for e in created], [["first"], ["second"]])


# ------------------------------------------------------------------ worker

class WorkerTests(unittest.TestCase):
    def test_commands_run_in_order_and_idle_is_reported(self):
        app, bus, speaker = make_app()
        app.submit("5 plus 5")
        app.submit("10 times 2")
        self.assertTrue(app.wait_idle(5))
        self.assertEqual(speaker.spoken, ["The result is 10", "The result is 20"])

    def test_a_failing_command_does_not_stop_the_worker(self):
        app, bus, speaker = make_app()
        with mock.patch.object(skills, "calculate", side_effect=[RuntimeError("boom"), "20"]):
            app.submit("5 plus 5")
            app.submit("10 times 2")
            self.assertTrue(app.wait_idle(5))
        self.assertIn("Sorry, something went wrong with that request.", speaker.spoken)
        self.assertIn("The result is 20", speaker.spoken)

    def test_continuous_listening_runs_commands_and_stops_on_goodbye(self):
        app, bus, speaker = make_app(answers=["what is 4 times 4", "goodbye"])
        app.start()
        deadline = time.time() + 5
        while time.time() < deadline and not events(bus, "quit"):
            time.sleep(0.05)
        self.assertIn("The result is 16", speaker.spoken)
        self.assertIn("Goodbye!", speaker.spoken)

    def test_listening_is_not_done_while_speaking(self):
        app, bus, speaker = make_app(answers=["what time is it"])
        speaker.is_busy = lambda: True
        calls = []
        app.listener.listen_once = lambda start_timeout=8.0: calls.append(1) or None
        app.start()
        time.sleep(0.5)
        self.assertEqual(calls, [])
        app.end()

    def test_listen_error_is_spoken_once_not_repeated(self):
        app, bus, speaker = make_app()
        app._say_error_once("No microphone was found.")
        app._say_error_once("No microphone was found.")
        self.assertEqual(speaker.spoken.count("No microphone was found."), 1)

    def test_stop_phrases(self):
        app, bus, speaker = make_app()
        for phrase in ["goodbye", "good bye", "sophia goodbye", "end", "stop", "that's all", "exit now"]:
            self.assertTrue(app.is_stop_phrase(phrase), phrase)
        for phrase in ["what time is it", "stop the music please now", "end date of the war"]:
            self.assertFalse(app.is_stop_phrase(phrase), phrase)

    def test_empty_input_is_ignored(self):
        app, bus, speaker = make_app()
        app.submit("   ")
        self.assertTrue(app.wait_idle(1))
        self.assertEqual(speaker.spoken, [])


if __name__ == "__main__":
    unittest.main()
