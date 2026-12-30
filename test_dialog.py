"""Tests for the message dialog. They show a window for a moment."""

import ctypes
import threading
import time
import unittest

import dialog


def wait_for(condition, seconds=5):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.02)
    return condition()


class DialogTests(unittest.TestCase):
    def open(self, *args, **options):
        box = dialog.Dialog("A test", *args, **options)
        box.start()
        self.addCleanup(box.close)
        self.assertTrue(wait_for(lambda: box.hwnd), "the dialog did not appear")
        return box

    def test_a_button_runs_its_action_and_leaves_the_dialog_open(self):
        clicked = threading.Event()
        box = self.open("Text", buttons=[("Other", lambda: None), ("Do it", clicked.set)])
        box.click(1)
        self.assertTrue(clicked.wait(2))
        self.assertTrue(ctypes.windll.user32.IsWindow(box.hwnd))
        hwnd = box.hwnd
        box.close()
        self.assertTrue(wait_for(lambda: not ctypes.windll.user32.IsWindow(hwnd)))

    def test_progress_is_shown_until_there_is_none(self):
        now = ["1 MB of 2 MB", 50]
        asked = []

        def progress():
            asked.append(1)
            return now

        box = self.open("Text", progress=progress)
        self.assertTrue(wait_for(lambda: len(asked) > 1))
        now = None
        self.assertTrue(wait_for(lambda: box.hwnd is None))

    def test_closing_before_it_appears_is_safe(self):
        box = dialog.Dialog("A test", "Text")
        box.close()
        box.start()
        box.close()
        self.assertTrue(wait_for(lambda: not box.is_open))


if __name__ == "__main__":
    unittest.main()
