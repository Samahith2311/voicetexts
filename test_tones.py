"""Tests for the tones file and the focused program.

The program tests create a real window, so they need a Windows desktop session.
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import tones
import ui


class TempTones(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "voicetexts" / "tones.txt"

    def load(self, content):
        self.path.parent.mkdir(exist_ok=True)
        self.path.write_bytes(content.encode() if isinstance(content, str) else content)
        return tones.load(self.path)


class LoadTests(TempTones):
    def test_reads_programs_and_tones_in_any_capitals(self):
        self.assertEqual(
            self.load("# mine\n\nWhatsApp.exe->Casual\r\n  outlook.exe  ->  FORMAL \n"),
            {"whatsapp.exe": "casual", "outlook.exe": "formal"},
        )

    def test_skips_bad_lines_and_keeps_the_rest(self):
        bad = [
            b"no arrow", b"-> casual", b"a.exe ->", b"b.exe -> angry", b"c.exe -> casual -> formal",
            b"\xe9.exe -> casual", b"->",
        ]
        self.assertEqual(
            self.load(b"\n".join([b"one.exe -> casual", *bad, b"two.exe -> formal"])),
            {"one.exe": "casual", "two.exe": "formal"},
        )

    def test_the_first_line_for_a_program_is_used(self):
        self.assertEqual(self.load("a.exe -> formal\nA.exe -> casual"), {"a.exe": "formal"})

    def test_ignores_the_byte_order_mark_notepad_may_add(self):
        self.assertEqual(self.load("\ufeffa.exe -> casual"), {"a.exe": "casual"})

    def test_missing_file_gives_no_tones(self):
        self.assertEqual(tones.load(self.path), {})

    def test_unreadable_file_gives_no_tones_and_a_warning(self):
        self.path.mkdir(parents=True)  # a folder where the file should be
        with self.assertLogs("voicetexts", "WARNING"):
            self.assertEqual(tones.load(self.path), {})


class CreateTests(TempTones):
    def test_creates_the_file_with_the_four_examples_only(self):
        tones.create(self.path)
        self.assertEqual(
            tones.load(self.path),
            {
                "whatsapp.exe": "casual", "code.exe": "plain",
                "notepad.exe": "plain", "outlook.exe": "formal",
            },
        )

    def test_never_overwrites_an_existing_file(self):
        self.load("mine.exe -> formal\n")
        tones.create(self.path)
        self.assertEqual(tones.load(self.path), {"mine.exe": "formal"})


class FocusedProgramTests(unittest.TestCase):
    def focused(self, window):
        with mock.patch.object(tones, "GetForegroundWindow", return_value=window):
            return tones.focused_program()

    def test_gives_only_the_file_name_of_the_program_in_lower_case(self):
        indicator = ui.Indicator()  # a real window of this process
        self.addCleanup(indicator.close)
        self.assertEqual(self.focused(indicator.hwnd), "python.exe")

    def test_no_window_or_a_closed_one_gives_none(self):
        indicator = ui.Indicator()
        closed = indicator.hwnd
        indicator.close()
        for window in (None, closed):
            self.assertIsNone(self.focused(window))

    def test_a_program_that_cannot_be_read_gives_none(self):
        indicator = ui.Indicator()
        self.addCleanup(indicator.close)
        with mock.patch.object(tones, "OpenProcess", return_value=None):
            self.assertIsNone(self.focused(indicator.hwnd))

    def test_a_store_app_is_named_instead_of_the_frame_windows_draws_around_it(self):
        names = {1: "applicationframehost.exe", 2: "whatsapp.exe", None: None}
        with mock.patch.object(tones, "program_name", names.get):
            for inside, expected in ((2, "whatsapp.exe"), (None, None)):
                with mock.patch.object(tones, "FindWindowEx", return_value=inside):
                    self.assertEqual(self.focused(1), expected)

    def test_never_uses_a_function_that_reads_window_titles(self):
        source = Path(tones.__file__).read_text(encoding="utf-8")
        for name in ("GetWindowText", "WM_GETTEXT", "InternalGetWindowText"):
            self.assertNotIn(name, source)


if __name__ == "__main__":
    unittest.main()
