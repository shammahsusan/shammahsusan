"""Settings from the .env file and environment variables, plus a startup feature check."""

from __future__ import annotations

import importlib.util
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    assistant_name: str = "Sophia"
    weather_api_key: str = ""
    email_address: str = ""
    email_password: str = ""
    voice_name: str = ""
    speech_language: str = "en-IN"
    screenshot_dir: Path = PROJECT_DIR / "screenshots"
    log_file: Path = PROJECT_DIR / "sophia.log"


def load_settings(env_file: Optional[Path] = None) -> Settings:
    """Reads .env (if present). Real environment variables take priority over the file."""
    load_dotenv(env_file or PROJECT_DIR / ".env", override=False)
    env = os.environ
    return Settings(
        assistant_name=(env.get("ASSISTANT_NAME") or "Sophia").strip(),
        weather_api_key=(env.get("WEATHER_API_KEY") or "").strip(),
        email_address=(env.get("ASSISTANT_EMAIL") or "").strip(),
        email_password=(env.get("ASSISTANT_EMAIL_PASS") or "").replace(" ", ""),
        voice_name=(env.get("VOICE_NAME") or "").strip(),
        speech_language=(env.get("SPEECH_LANGUAGE") or "en-IN").strip(),
        screenshot_dir=Path(env.get("SCREENSHOT_DIR") or PROJECT_DIR / "screenshots"),
        log_file=Path(env.get("LOG_FILE") or PROJECT_DIR / "sophia.log"),
    )


def has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


# Each feature: (name, list of required Python packages, list of required settings, hint)
FEATURES = [
    ("Voice output", ["pyttsx3"], [], "pip install pyttsx3"),
    ("Voice input", ["speech_recognition", "sounddevice", "numpy"], [], "pip install SpeechRecognition sounddevice numpy"),
    ("Time, date, calculator", [], [], ""),
    ("Weather", ["requests"], ["weather_api_key"], "Add WEATHER_API_KEY to .env"),
    ("Wikipedia", ["wikipedia"], [], "pip install wikipedia"),
    ("Jokes", ["pyjokes"], [], "pip install pyjokes"),
    ("System status", ["psutil"], [], "pip install psutil"),
    ("YouTube", ["pywhatkit"], [], "pip install pywhatkit"),
    ("WhatsApp", ["pywhatkit"], [], "pip install pywhatkit"),
    ("Email", [], ["email_address", "email_password"], "Add ASSISTANT_EMAIL and ASSISTANT_EMAIL_PASS to .env"),
    ("Reminders", [], [], ""),
    ("Screenshots", ["pyautogui"], [], "pip install pyautogui"),
]


def feature_report(settings: Settings) -> list[tuple[str, bool, str]]:
    """Returns (feature, available, note) for every feature. Used at startup and by the 'help' command."""
    report = []
    for name, modules, fields, hint in FEATURES:
        missing = [m for m in modules if not has_module(m)]
        missing_settings = [f for f in fields if not getattr(settings, f)]
        if missing:
            report.append((name, False, f"missing package: {', '.join(missing)}. {hint}".strip()))
        elif missing_settings:
            report.append((name, False, hint or f"missing setting: {', '.join(missing_settings)}"))
        else:
            report.append((name, True, "ready"))
    return report
