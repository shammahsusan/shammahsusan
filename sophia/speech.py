"""Voice output (text to speech) and voice input (microphone + speech recognition).

Speech: every reply is spoken on ONE dedicated thread. A fresh speech engine is created for each
reply, which is the reliable way to keep pyttsx3 speaking on Windows. The engine is set to a
female voice when one is installed.

Listening: the microphone is read in short blocks. Recording of one sentence starts when sound is
heard and stops after a short pause, so there is no fixed-length recording and no button press.
"""

from __future__ import annotations

import collections
import queue
import threading
import time
from typing import Callable, Optional

import numpy as np

from .bus import Bus

SAMPLE_RATE = 16000
BLOCK_SECONDS = 0.1
NOISE_MIN = 0.006      # baseline noise floor for ordinary rooms
SPEECH_BLOCKS = 2      # this many loud blocks in a row count as speech (0.2 s)
MIN_SPEECH_SECONDS = 0.4
PRE_ROLL_SECONDS = 0.3 # audio kept from just before speech starts, so the first word is not cut
FEMALE_VOICE_HINTS = ("zira", "hazel", "female", "samantha", "eva", "aria", "jenny")


class ListenError(Exception):
    """A problem the user should hear about, e.g. no microphone or no internet."""


# ------------------------------------------------------------------ speaking

def _com_init() -> None:
    """pyttsx3 uses Windows COM. Each thread that speaks must initialise COM first."""
    try:
        import pythoncom

        pythoncom.CoInitialize()
    except Exception:
        pass


def _default_tts_engine():
    import pyttsx3

    return pyttsx3.init()


def configure_voice(engine, voice_name: str = "", rate: int = 165) -> str:
    """Sets the speaking rate and a female voice if one is installed. Returns the voice name used."""
    engine.setProperty("rate", rate)
    try:
        voices = engine.getProperty("voices") or []
    except Exception:
        voices = []
    chosen = None
    wanted = (voice_name or "").lower()
    if wanted:
        chosen = next((v for v in voices if wanted in f"{v.name} {v.id}".lower()), None)
    if chosen is None:
        for hint in FEMALE_VOICE_HINTS:
            chosen = next((v for v in voices if hint in f"{v.name} {v.id}".lower()), None)
            if chosen is not None:
                break
    if chosen is not None:
        engine.setProperty("voice", chosen.id)
        return chosen.name
    return ""


class Speaker:
    def __init__(self, bus: Bus, engine_factory: Optional[Callable[[], object]] = None,
                 rate: int = 165, voice_name: str = "") -> None:
        self._bus = bus
        self._factory = engine_factory or _default_tts_engine
        self._rate = rate
        self._voice_name = voice_name
        self._queue: "queue.Queue[tuple[Optional[str], Optional[threading.Event]]]" = queue.Queue()
        self._lock = threading.Lock()
        self._pending = 0
        self._last_finished = 0.0
        self.available = True
        self.voice_used = ""
        self._thread = threading.Thread(target=self._run, name="sophia-speech", daemon=True)
        self._thread.start()

    def say(self, text: str, wait: bool = True) -> None:
        """Shows the text and speaks it. With wait=True, returns after the speech has finished."""
        self._bus.log(f"🤖 {text}")
        done = threading.Event() if wait else None
        with self._lock:
            self._pending += 1
        self._queue.put((text, done))
        if done is not None:
            done.wait(timeout=180)

    def is_busy(self) -> bool:
        with self._lock:
            return self._pending > 0

    def seconds_since_speech(self) -> float:
        """Seconds since the last reply finished. Used to ignore the echo of Sophia's own voice."""
        with self._lock:
            if self._pending > 0:
                return 0.0
            return time.monotonic() - self._last_finished

    def stop(self) -> None:
        self._queue.put((None, None))

    def _run(self) -> None:
        _com_init()
        while True:
            text, done = self._queue.get()
            if text is None:
                break
            try:
                self._speak_once(text)
            finally:
                with self._lock:
                    self._pending -= 1
                    self._last_finished = time.monotonic()
                if done is not None:
                    done.set()

    def _speak_once(self, text: str) -> None:
        try:
            engine = self._factory()
        except Exception as exc:
            self.available = False
            self._bus.log(f"Voice output is not available: {exc}")
            return
        try:
            self.voice_used = configure_voice(engine, self._voice_name, self._rate)
            engine.say(text)
            engine.runAndWait()
            self.available = True
        except Exception as exc:
            self.available = False
            self._bus.log(f"Voice output error: {exc}")
        finally:
            try:
                engine.stop()
            except Exception:
                pass


# ------------------------------------------------------------------ listening

def _default_open_stream(sample_rate: int, block: int):
    import sounddevice as sd

    try:
        sd.query_devices(kind="input")
    except Exception as exc:
        raise ListenError("No microphone was found. Connect a microphone and try again.") from exc
    return sd.InputStream(samplerate=sample_rate, channels=1, dtype="float32", blocksize=block)


def _default_recognize(audio_bytes: bytes, sample_rate: int, language: str = "en-IN") -> Optional[str]:
    """Returns the recognised text, or None when the speech could not be understood."""
    import speech_recognition as sr

    recognizer = sr.Recognizer()
    audio = sr.AudioData(audio_bytes, sample_rate, 2)
    try:
        return recognizer.recognize_google(audio, language=language)
    except sr.UnknownValueError:
        return None
    except sr.RequestError as exc:
        raise ListenError("The speech service is not reachable. Check your internet connection.") from exc


def _rms(block: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(block)))) if block.size else 0.0


class MicCapture:
    """Keeps the microphone open for the whole session and buffers every block.

    Nothing is lost between requests: audio keeps arriving while a command runs, and the Listener
    reads it in order. Blocks are dropped only if the buffer is full (about 30 seconds).
    """

    def __init__(self, sample_rate: int = SAMPLE_RATE, open_stream: Optional[Callable[[int, int], object]] = None,
                 on_status: Optional[Callable[[str], None]] = None, retry_seconds: float = 5.0) -> None:
        self.sample_rate = sample_rate
        self.block = int(sample_rate * BLOCK_SECONDS)
        self._open = open_stream or _default_open_stream
        self._on_status = on_status or (lambda message: None)  # shown as "⚠ message" in the window
        self._retry = retry_seconds
        self.blocks: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=300)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.running = False

    def start(self) -> None:
        """Start microphone capture once; repeated calls must not open duplicate streams."""
        if self._thread is not None and self._thread.is_alive():
            return
        if self._stop.is_set():
            # A stopped capture object is not restartable; create a new instance instead.
            self._on_status("Microphone capture has stopped. Restart the assistant to listen again.")
            return
        self._thread = threading.Thread(target=self._run, name="sophia-mic", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def discard_pending(self) -> None:
        """Throws away buffered audio, e.g. what was picked up while Sophia was talking."""
        while True:
            try:
                self.blocks.get_nowait()
            except queue.Empty:
                return

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                with self._open(self.sample_rate, self.block) as stream:
                    self.running = True
                    self._on_status("Microphone is on.")
                    while not self._stop.is_set():
                        data, _ = stream.read(self.block)
                        block = np.asarray(data, dtype=float).flatten()
                        try:
                            self.blocks.put_nowait(block)
                        except queue.Full:
                            # The listener may drain the queue between Full and get_nowait().
                            try:
                                self.blocks.get_nowait()
                            except queue.Empty:
                                pass
                            try:
                                self.blocks.put_nowait(block)
                            except queue.Full:
                                # Prefer dropping one recent block over stopping microphone capture.
                                pass
            except ListenError as exc:
                self.running = False
                self._on_status(str(exc))
                self._stop.wait(self._retry)
            except Exception as exc:
                self.running = False
                self._on_status(f"Microphone problem: {exc}")
                self._stop.wait(self._retry)


class Listener:
    """Turns buffered microphone audio into one sentence of text at a time.

    listen_once() waits for speech, records until a pause, and returns the recognised text, or
    None when nothing was said or the words were not understood. Audio captured while
    is_paused() is true (Sophia is speaking) is thrown away, so she never hears herself.
    """

    def __init__(self, bus: Bus, capture: Optional[MicCapture] = None,
                 recognize: Optional[Callable[..., Optional[str]]] = None,
                 is_paused: Optional[Callable[[], bool]] = None, language: str = "en-IN",
                 pause_seconds: float = 0.8, max_seconds: float = 12.0) -> None:
        self._bus = bus
        self.capture = capture or MicCapture()
        self.sample_rate = self.capture.sample_rate
        self._recognize = recognize or (lambda pcm, rate: _default_recognize(pcm, rate, language))
        self._is_paused = is_paused or (lambda: False)
        self.pause_seconds = pause_seconds
        self.max_seconds = max_seconds
        self._noise = NOISE_MIN

    def listen_once(self, start_timeout: float = 8.0) -> Optional[str]:
        """Waits up to start_timeout seconds for speech. Returns the text, or None."""
        block_seconds = self.capture.block / self.sample_rate
        pre_roll: collections.deque = collections.deque(maxlen=max(1, int(PRE_ROLL_SECONDS / block_seconds)))
        frames: list[np.ndarray] = []
        in_speech = False
        loud_run = 0
        silent_for = 0.0
        recorded = 0.0
        waited = 0.0

        while True:
            if self._is_paused():
                self.capture.discard_pending()
                return None
            try:
                block = self.capture.blocks.get(timeout=0.2)
            except queue.Empty:
                if not in_speech:
                    waited += 0.2
                    if waited >= start_timeout:
                        return None
                continue

            level = _rms(block)
            if not in_speech:
                # Track the room's background level while nobody is talking.
                if level < self._noise * 3:
                    self._noise = 0.95 * self._noise + 0.05 * level
                threshold = max(NOISE_MIN, self._noise * 2.5)
                pre_roll.append(block)
                loud_run = loud_run + 1 if level > threshold else 0
                waited += block_seconds
                if loud_run >= SPEECH_BLOCKS:
                    in_speech = True
                    frames = list(pre_roll)
                    recorded = len(frames) * block_seconds
                    silent_for = 0.0
                elif waited >= start_timeout:
                    return None
                continue

            frames.append(block)
            recorded += block_seconds
            threshold = max(NOISE_MIN, self._noise * 2.5)
            silent_for = 0.0 if level > threshold else silent_for + block_seconds
            if silent_for >= self.pause_seconds or recorded >= self.max_seconds:
                break

        if recorded - silent_for < MIN_SPEECH_SECONDS:
            return None  # a click or a cough, not a request
        audio = np.concatenate(frames)
        pcm = np.clip(audio * 32767, -32768, 32767).astype(np.int16).tobytes()
        text = self._recognize(pcm, self.sample_rate)
        if not text:
            return None
        text = text.strip().lower()
        self._bus.log(f"🗣️ You said: {text}")
        return text

    def discard_pending(self) -> None:
        """Drops audio already captured but not yet listened to."""
        self.capture.discard_pending()

    def record_samples(self, seconds: float):
        """Records a fixed length for the mood check (uses the buffered microphone audio)."""
        deadline = time.monotonic() + seconds + 0.5
        chunks: list[np.ndarray] = []
        target = int(seconds / BLOCK_SECONDS)
        while len(chunks) < target and time.monotonic() < deadline:
            try:
                chunks.append(self.capture.blocks.get(timeout=0.2))
            except queue.Empty:
                pass
        if not chunks:
            raise ListenError("No sound was heard from the microphone.")
        return np.concatenate(chunks), self.sample_rate
