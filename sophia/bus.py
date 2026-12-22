"""Thread-safe message bus between background workers and the Tkinter window.

Tkinter must only be touched from the main thread. Workers (commands, speech, reminders) never
call the window directly; they put events on this bus and the main thread applies them.
"""

from __future__ import annotations

import datetime
import logging
import queue
import threading
from pathlib import Path
from typing import Optional

log = logging.getLogger("sophia")


class Bus:
    def __init__(self, log_file: Optional[Path] = None) -> None:
        self.events: "queue.Queue[tuple]" = queue.Queue()
        self._log_file = log_file
        self._file_lock = threading.Lock()
        if log_file is not None:
            log_file.parent.mkdir(parents=True, exist_ok=True)

    # ---- called from any thread -------------------------------------------------
    def log(self, message: str) -> None:
        """Shows a line in the window and appends it to the log file."""
        self.events.put(("log", message))
        self._write_file(message)

    def alert(self, message: str, title: str = "Sophia") -> None:
        """Shows a pop-up message box on the main thread."""
        self.events.put(("alert", title, message))

    def ask(self, prompt: str, title: str = "Sophia", timeout: float = 300) -> Optional[str]:
        """Asks the user for text in a dialog. Blocks the calling worker until answered.
        Returns None when the dialog is cancelled or times out."""
        reply: "queue.Queue[Optional[str]]" = queue.Queue(maxsize=1)
        self.events.put(("ask", title, prompt, reply))
        try:
            return reply.get(timeout=timeout)
        except queue.Empty:
            return None

    def quit(self) -> None:
        self.events.put(("quit",))

    # ---- called from the main thread -------------------------------------------
    def drain(self):
        """Yields every pending event without blocking."""
        while True:
            try:
                yield self.events.get_nowait()
            except queue.Empty:
                return

    def _write_file(self, message: str) -> None:
        if self._log_file is None:
            return
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._file_lock:
            with self._log_file.open("a", encoding="utf-8") as fh:
                fh.write(f"{stamp}  {message}\n")
