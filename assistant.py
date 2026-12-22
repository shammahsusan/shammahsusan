"""Sophia window. Start with:  python assistant.py

The window only shows Sophia's status and has one End button. Sophia starts listening by herself;
there is nothing to press to talk to her. Stop her with the End button or by saying "goodbye".
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import traceback

try:
    import tkinter as tk
    from tkinter import messagebox, simpledialog
except ImportError:
    sys.exit("Tkinter is missing. Reinstall Python from python.org with the 'tcl/tk' option ticked.")

from sophia.app import Assistant
from sophia.bus import Bus
from sophia.config import feature_report, load_settings
from sophia.speech import Listener, MicCapture, Speaker

POLL_MS = 100  # how often the window applies pending events from the workers


def build_window(root: tk.Tk, app: Assistant, bus: Bus, name: str) -> None:
    root.title(f"{name} - Personal Assistant")
    root.geometry("460x170")
    root.resizable(False, False)

    status = tk.Label(root, text=f"{name} is starting...", font=("Segoe UI", 12), wraplength=420, justify="center")
    status.pack(padx=20, pady=(24, 12), expand=True, fill=tk.BOTH)

    def end_clicked() -> None:
        # Saying goodbye waits for the speech to finish, so run it off the window thread.
        threading.Thread(target=app.end, name="sophia-end", daemon=True).start()

    def minimise() -> None:
        # Closing the window only hides it. Sophia keeps listening; use End (or say goodbye) to stop her.
        root.iconify()

    tk.Button(root, text="End", width=14, font=("Segoe UI", 10), command=end_clicked).pack(pady=(0, 18))
    root.protocol("WM_DELETE_WINDOW", minimise)

    def pump() -> None:
        for event in bus.drain():
            kind = event[0]
            if kind == "log":
                message = event[1]
                if message.startswith(("🤖", "🗣", "⏰", "⚠")):
                    status.configure(text=message[2:].strip())
            elif kind == "alert":
                _, title, message = event
                messagebox.showinfo(title, message, parent=root)  # e.g. reminders
            elif kind == "ask":
                _, title, prompt, reply = event
                reply.put(simpledialog.askstring(title, prompt, parent=root))  # e.g. email fields
            elif kind == "quit":
                root.destroy()
                os._exit(0)  # ends the background threads too
        root.after(POLL_MS, pump)

    root.after(POLL_MS, pump)


def main() -> None:
    settings = load_settings()
    logging.basicConfig(level=logging.WARNING)

    bus = Bus(settings.log_file)
    speaker = Speaker(bus, voice_name=settings.voice_name)

    def speaking_now() -> bool:
        # The microphone is ignored while Sophia talks and for a moment after, so she never hears herself.
        return speaker.is_busy() or speaker.seconds_since_speech() < 0.8

    capture = MicCapture(on_status=lambda message: bus.log(f"⚠ {message}"))
    listener = Listener(bus, capture=capture, is_paused=speaking_now, language=settings.speech_language)
    app = Assistant(settings, bus, speaker, listener)

    bus.log(f"{settings.assistant_name} is starting. Log file: {settings.log_file}")
    for name, ok, note in feature_report(settings):
        bus.log(("  OK  " if ok else "  --  ") + f"{name}: {note}")

    root = tk.Tk()
    build_window(root, app, bus, settings.assistant_name)

    # Open the microphone, greet, then start handling requests. Requests are taken whether the window
    # is open, minimised or hidden, because listening does not depend on the window.
    capture.start()
    speaker.say(f"Hello! I am {settings.assistant_name}. How can I help you today?", wait=False)
    app.start()

    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        details = traceback.format_exc()
        print(details)
        try:
            from sophia.config import load_settings as _load
            with open(_load().log_file, "a", encoding="utf-8") as fh:
                fh.write(details)
        except Exception:
            pass
        raise
