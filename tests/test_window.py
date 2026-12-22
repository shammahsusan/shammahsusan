"""Window tests. Tkinter is replaced by a stand-in, so these run without a display.

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

fake_tk = mock.MagicMock(name="tkinter")
fake_tk.BOTH = "both"
sys.modules["tkinter"] = fake_tk
import queue  # noqa: E402

import assistant  # noqa: E402
from sophia.bus import Bus  # noqa: E402


class FakeApp:
    def __init__(self):
        self.ended = threading.Event()

    def end(self):
        self.ended.set()


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.root = mock.MagicMock(name="root")
        self.bus = Bus()
        self.app = FakeApp()
        self.label = fake_tk.Label.return_value
        assistant.build_window(self.root, self.app, self.bus, "Sophia")
        self.pump = self.root.after.call_args[0][1]

    def test_window_has_no_text_box_or_extra_buttons(self):
        self.assertFalse(fake_tk.Entry.called)
        labels = [c.kwargs.get("text") for c in fake_tk.Button.call_args_list]
        self.assertEqual(labels[-1], "End")

    def test_speech_and_heard_lines_update_the_status(self):
        self.bus.log("🤖 The time is 10:00")
        self.bus.log("🗣️ You said: what time is it")
        self.pump()
        texts = [c.kwargs.get("text") for c in self.label.configure.call_args_list]
        self.assertIn("The time is 10:00", texts)
        self.assertIn("You said: what time is it", texts)

    def test_other_log_lines_stay_in_the_log_file_only(self):
        self.bus.log("  OK  Weather: ready")
        self.pump()
        self.assertFalse(self.label.configure.called)

    def test_end_button_runs_end_off_the_window_thread(self):
        button = [c for c in fake_tk.Button.call_args_list if c.kwargs.get("text") == "End"][-1]
        button.kwargs["command"]()
        self.assertTrue(self.app.ended.wait(2))

    def test_closing_the_window_only_minimises_it(self):
        close = self.root.protocol.call_args_list[-1]
        self.assertEqual(close.args[0], "WM_DELETE_WINDOW")
        close.args[1]()
        self.root.iconify.assert_called_once()
        self.assertFalse(self.app.ended.wait(0.2), "closing the window must not stop Sophia")

    def test_reminder_alert_opens_a_message_box(self):
        self.bus.alert("Drink water", title="Reminder")
        with mock.patch.object(assistant, "messagebox") as box:
            self.pump()
        box.showinfo.assert_called_once_with("Reminder", "Drink water", parent=self.root)

    def test_email_dialog_returns_the_answer(self):
        reply = queue.Queue(maxsize=1)
        self.bus.events.put(("ask", "Email", "Subject?", reply))
        with mock.patch.object(assistant, "simpledialog") as dialog:
            dialog.askstring.return_value = "Hello"
            self.pump()
        self.assertEqual(reply.get_nowait(), "Hello")

    def test_quit_event_closes_the_window_and_exits(self):
        self.bus.quit()
        with mock.patch.object(assistant.os, "_exit") as exit_now:
            self.pump()
        self.root.destroy.assert_called_once()
        exit_now.assert_called_once_with(0)


if __name__ == "__main__":
    unittest.main()
