"""The things Sophia can do. Each function does one job and returns text (or a result object)
for the assistant to speak or show. Optional packages are imported inside the function that
needs them, so a missing package only disables that one feature."""

from __future__ import annotations

import datetime
import re
import shutil
import subprocess
import os
import smtplib
import webbrowser
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Optional
from urllib.parse import quote_plus

import requests

REQUEST_TIMEOUT = 10  # seconds for any web request

# ---------------------------------------------------------------- time and date


def get_time() -> str:
    return datetime.datetime.now().strftime("%H:%M:%S")


CITY_FILLERS = r"\b(please|right now|now|today|tonight|tomorrow|currently|at the moment|like|now)\b.*$"


def extract_city(command: str) -> str:
    """Finds the place in 'weather in London please' or 'what is the weather like in new york'."""
    match = re.search(r"\b(?:in|for|at)\s+([a-z][a-z .'-]*)", command.lower())
    if not match:
        return ""
    city = re.sub(CITY_FILLERS, "", match.group(1)).strip(" .'-")
    return city


def get_date() -> str:
    return datetime.date.today().strftime("%B %d, %Y")


# ---------------------------------------------------------------- calculator

OPERATOR_WORDS = [("divided by", "/"), ("plus", "+"), ("minus", "-"), ("times", "*"), ("multiplied by", "*")]


def calculate(text: str) -> str:
    """Finds the arithmetic inside a sentence, e.g. 'what is 5 plus 3' -> 8.
    Only digits, decimal points, + - * / ( ) and spaces are evaluated; '**' is refused."""
    expr = text.lower()
    for word, symbol in OPERATOR_WORDS:
        expr = expr.replace(word, symbol)
    candidates = [p.strip() for p in re.findall(r"[\d.+\-*/() ]+", expr) if re.search(r"\d", p)]
    if not candidates:
        return "Calculation error."
    expr = max(candidates, key=len)
    if not re.fullmatch(r"[\d.+\-*/() ]+", expr) or "**" in expr or not re.search(r"\d", expr):
        return "Calculation error."
    try:
        result = eval(expr, {"__builtins__": {}}, {})  # restricted: only literals and operators
    except (ZeroDivisionError, SyntaxError, ValueError, TypeError, OverflowError):
        return "Calculation error."
    if isinstance(result, float) and result.is_integer():
        result = int(result)
    return str(result)


# ---------------------------------------------------------------- WhatsApp parsing

def parse_phone_and_message(text: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Returns (number, message, error). The number is the first 12 digits (country code + 10 digits),
    spaces and dashes inside it are ignored, and the remaining words are the message."""
    digits = re.sub(r"\D", "", text)
    if len(digits) < 12:
        return None, None, "The number must include the country code, for example 91 and ten more digits."
    number = f"+{digits[:2]}{digits[2:12]}"
    # Remove the spoken number (digits, spaces and dashes between them) from the message text.
    message = re.sub(r"\+?\d[\d\s\-]*\d|\d", " ", text)
    message = re.sub(r"\s+", " ", message).strip()
    return number, message or "hello", None


# ---------------------------------------------------------------- email

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def send_email(address: str, password: str, to_email: str, subject: str, body: str) -> str:
    if not address or not password:
        return "Email is not set up. Add ASSISTANT_EMAIL and ASSISTANT_EMAIL_PASS to .env."
    if not EMAIL_PATTERN.match(to_email or ""):
        return f"'{to_email}' is not a valid email address."
    msg = MIMEMultipart()
    msg["From"], msg["To"], msg["Subject"] = address, to_email, subject or "(no subject)"
    msg.attach(MIMEText(body or "", "plain", "utf-8"))
    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=REQUEST_TIMEOUT) as server:
            server.starttls()
            server.login(address, password)
            server.send_message(msg)
        return "Email sent successfully."
    except smtplib.SMTPAuthenticationError:
        return "Email login failed. Check ASSISTANT_EMAIL_PASS (it must be a Gmail App Password)."
    except (smtplib.SMTPException, OSError) as exc:
        return f"Email failed: {exc}"


# ---------------------------------------------------------------- weather

def get_weather(city: str, api_key: str) -> str:
    if not api_key:
        return "Weather is not set up. Add WEATHER_API_KEY to .env."
    if not city:
        return "Please tell me a city name."
    try:
        response = requests.get(
            "https://api.openweathermap.org/data/2.5/weather",
            params={"q": city, "appid": api_key, "units": "metric"},
            timeout=REQUEST_TIMEOUT,
        )
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        return f"Weather service unavailable: {exc}"
    if str(data.get("cod")) != "200":
        return f"I couldn't find weather for {city}."
    try:
        description = data["weather"][0]["description"].capitalize()
        main = data["main"]
        country = data.get("sys", {}).get("country", "")
        place = f"{data.get('name', city)}, {country}" if country else data.get("name", city)
        return (
            f"Weather in {place}: {description}. Temperature {main['temp']}°C, "
            f"feels like {main.get('feels_like')}°C. Humidity {main['humidity']}%. "
            f"Wind {data['wind']['speed']} m/s."
        )
    except (KeyError, IndexError, TypeError):
        return f"I got an unexpected reply for {city}."


# ---------------------------------------------------------------- knowledge and fun

def search_info(query: str) -> str:
    if not query:
        return "What would you like me to look up?"
    try:
        import wikipedia
    except ImportError:
        return web_search(query, "Wikipedia is not installed.")
    try:
        return wikipedia.summary(query, sentences=2, auto_suggest=True)
    except wikipedia.DisambiguationError as exc:
        try:
            return wikipedia.summary(exc.options[0], sentences=2)
        except Exception:
            return web_search(query)
    except Exception:
        return web_search(query)


def web_search(query: str, prefix: str = "") -> str:
    webbrowser.open("https://www.google.com/search?q=" + quote_plus(query))
    return (prefix + " " if prefix else "") + "I opened a Google search for you."


def tell_joke() -> str:
    try:
        import pyjokes
    except ImportError:
        return "Jokes are not installed. Run: pip install pyjokes"
    return pyjokes.get_joke()


def system_status() -> str:
    try:
        import psutil
    except ImportError:
        return "System status is not installed. Run: pip install psutil"
    cpu = psutil.cpu_percent(interval=1)
    ram = psutil.virtual_memory().percent
    return f"CPU usage {cpu}%, RAM usage {ram}%."


# ---------------------------------------------------------------- YouTube and WhatsApp

def play_youtube(query: str) -> str:
    if not query:
        return "What should I play on YouTube?"
    try:
        import pywhatkit
    except ImportError:
        return "YouTube needs pywhatkit. Run: pip install pywhatkit"
    pywhatkit.playonyt(query)
    return f"Playing {query} on YouTube."


def whatsapp_send(number: str, message: str, when: Optional[tuple[int, int]] = None) -> str:
    try:
        import pywhatkit
    except ImportError:
        return "WhatsApp needs pywhatkit. Run: pip install pywhatkit"
    try:
        if when is None:
            pywhatkit.sendwhatmsg_instantly(number, message, wait_time=15, tab_close=True)
            return "WhatsApp message sent."
        hour, minute = when
        pywhatkit.sendwhatmsg(number, message, hour, minute, wait_time=15, tab_close=True)
        return f"WhatsApp message scheduled for {hour:02d}:{minute:02d}."
    except Exception as exc:  # pywhatkit raises plain exceptions when WhatsApp Web is not ready
        return f"WhatsApp failed: {exc}. Make sure you are logged in to WhatsApp Web in your browser."


# ---------------------------------------------------------------- opening things

WEB_APPS = {
    "amazon": "https://www.amazon.in", "flipkart": "https://www.flipkart.com", "myntra": "https://www.myntra.com",
    "ebay": "https://www.ebay.com", "zomato": "https://www.zomato.com", "swiggy": "https://www.swiggy.com",
    "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com",
    "twitter": "https://twitter.com", "linkedin": "https://www.linkedin.com", "youtube": "https://www.youtube.com",
    "gmail": "https://mail.google.com", "google": "https://www.google.com", "google docs": "https://docs.google.com",
    "google sheets": "https://sheets.google.com", "google slides": "https://slides.google.com",
    "notion": "https://www.notion.so", "github": "https://github.com", "wikipedia": "https://www.wikipedia.org",
}

# Program name -> (executable names to search for on PATH, folders to try on Windows)
PROGRAMS = {
    "notepad": (["notepad.exe"], []),
    "calculator": (["calc.exe"], []),
    "paint": (["mspaint.exe"], []),
    "chrome": (["chrome.exe"], [r"Google\Chrome\Application\chrome.exe"]),
    "edge": (["msedge.exe"], [r"Microsoft\Edge\Application\msedge.exe"]),
    "spotify": (["spotify.exe"], []),
}


def find_program(name: str) -> Optional[str]:
    """Returns the path of a known Windows program, or None if it cannot be found."""
    if name not in PROGRAMS:
        return None
    executables, folders = PROGRAMS[name]
    for exe in executables:
        found = shutil.which(exe)
        if found:
            return found
    for folder in folders:
        for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
            if root:
                candidate = Path(root) / folder
                if candidate.is_file():
                    return str(candidate)
    return None


def open_website(target: str) -> Optional[str]:
    """Opens a known site name or a web address. Returns the URL, or None if unknown."""
    url = WEB_APPS.get(target)
    if url is None and re.match(r"^https?://", target):
        url = target
    if url is None:
        return None
    webbrowser.open(url)
    return url


def open_program(name: str) -> str:
    path = find_program(name)
    if path:
        subprocess.Popen([path])
        return f"Opened {name}."
    if name in PROGRAMS:
        return f"I couldn't find {name} on this computer."
    exe = shutil.which(name)
    if exe:
        subprocess.Popen([exe])
        return f"Opened {name}."
    return f"I don't know how to open {name}."


def take_screenshot(folder: Path) -> str:
    try:
        import pyautogui
    except ImportError:
        return "Screenshots need pyautogui. Run: pip install pyautogui"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"screenshot_{datetime.datetime.now():%Y%m%d_%H%M%S}.png"
    try:
        pyautogui.screenshot().save(path)
    except Exception as exc:
        return f"Screenshot failed: {exc}"
    return f"Saved screenshot to {path}"


# ---------------------------------------------------------------- voice pitch (rough)

def dominant_pitch(samples, sample_rate: int) -> float:
    """Frequency (Hz) with the most energy. Returns 0.0 for silence or very short audio."""
    import numpy as np

    signal = np.asarray(samples, dtype=float).flatten()
    if signal.size < sample_rate // 10 or float(np.max(np.abs(signal))) < 1e-4:
        return 0.0
    spectrum = np.abs(np.fft.rfft(signal))
    spectrum[0] = 0.0  # ignore the DC offset
    freqs = np.fft.rfftfreq(signal.size, 1 / sample_rate)
    return float(freqs[int(np.argmax(spectrum))])


def pitch_to_mood(pitch_hz: float) -> str:
    """Very rough mapping from voice pitch to a mood. It is a guess, not emotion recognition."""
    if pitch_hz <= 0:
        return "unable to detect"
    if pitch_hz < 120:
        return "low and calm, maybe tired or sad"
    if pitch_hz < 180:
        return "neutral"
    if pitch_hz < 260:
        return "bright, maybe happy"
    return "high, maybe excited or upset"
