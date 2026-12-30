"""Tests for the voice snippets file. No GPU, microphone or Ollama needed."""

import tempfile
import unittest
from pathlib import Path

import snippets


class TempSnippets(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "voicetexts" / "snippets.txt"

    def load(self, content):
        self.path.parent.mkdir(exist_ok=True)
        self.path.write_bytes(content.encode() if isinstance(content, str) else content)
        return snippets.load(self.path)


class LoadTests(TempSnippets):
    def test_reads_triggers_and_texts_and_skips_blank_lines_and_comments(self):
        self.assertEqual(
            self.load("# mine\n\n my site->https://example.com/a?b=1#c \r\nmy town -> Mysore\n"),
            [("my site", "https://example.com/a?b=1#c"), ("my town", "Mysore")],
        )

    def test_the_marker_becomes_a_windows_line_break(self):
        self.assertEqual(
            self.load(r"sign off -> Regards,\nSam\n\nMysore"),
            [("sign off", "Regards,\r\nSam\r\n\r\nMysore")],
        )

    def test_only_the_first_arrow_separates(self):
        self.assertEqual(self.load("the path -> File -> Open"), [("the path", "File -> Open")])

    def test_skips_bad_lines_and_keeps_the_rest(self):
        bad = [b"no arrow", b"-> text", b"trigger ->", b"bell -> \x07", b"latin -> \xe9", b"->"]
        self.assertEqual(
            self.load(b"\n".join([b"one -> 1", *bad, b"two -> 2"])), [("one", "1"), ("two", "2")]
        )

    def test_keeps_tabs_accents_and_joined_emoji(self):
        self.assertEqual(self.load("row -> é\t👩‍💻"), [("row", "é\t👩‍💻")])

    def test_ignores_the_byte_order_mark_notepad_may_add(self):
        self.assertEqual(self.load("\ufeffone -> 1"), [("one", "1")])

    def test_missing_file_gives_no_snippets(self):
        self.assertEqual(snippets.load(self.path), [])

    def test_unreadable_file_gives_no_snippets_and_a_warning(self):
        self.path.mkdir(parents=True)  # a folder where the file should be
        with self.assertLogs("voicetexts", "WARNING"):
            self.assertEqual(snippets.load(self.path), [])


class CreateTests(TempSnippets):
    def test_creates_the_file_with_the_two_examples_only(self):
        snippets.create(self.path)
        self.assertEqual(
            snippets.load(self.path),
            [
                ("my github", "https://github.com/Samahith2311"),
                ("my college", "Maharaja Institute of Technology Mysore"),
            ],
        )

    def test_never_overwrites_an_existing_file(self):
        self.load("mine -> 1\n")
        snippets.create(self.path)
        self.assertEqual(snippets.load(self.path), [("mine", "1")])


if __name__ == "__main__":
    unittest.main()
