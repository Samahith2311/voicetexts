"""Tests for the personal dictionary. No GPU, microphone or Ollama needed."""

import tempfile
import unittest
from pathlib import Path

import dictionary


class TempDictionary(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "voicetexts" / "dictionary.txt"

    def load(self, content):
        self.path.parent.mkdir(exist_ok=True)
        self.path.write_bytes(content.encode() if isinstance(content, str) else content)
        return dictionary.load(self.path)


class LoadTests(TempDictionary):
    def test_reads_terms_and_skips_blank_lines_and_comments(self):
        terms, replacements = self.load("# names\n\n  Samahith \nClaude Code\r\nC#\n")
        self.assertEqual(terms, ["Samahith", "Claude Code", "C#"])
        self.assertEqual(replacements, [])

    def test_reads_heard_as_lines_and_counts_the_correct_form_as_a_term(self):
        terms, replacements = self.load("Supabase\n super base->Supabase \nver sell -> Vercel\n")
        self.assertEqual(terms, ["Supabase", "Vercel"])
        self.assertEqual(replacements, [("super base", "Supabase"), ("ver sell", "Vercel")])

    def test_skips_bad_lines_and_keeps_the_rest(self):
        bad = [b"-> Vercel", b"ver sell ->", b"a -> b -> c", b"bell\x07", b"\xff\xfe\xfa", b"x" * 101]
        terms, replacements = self.load(b"\n".join([b"GitHub", *bad, b"Ollama"]))
        self.assertEqual((terms, replacements), (["GitHub", "Ollama"], []))

    def test_ignores_the_byte_order_mark_notepad_may_add(self):
        self.assertEqual(self.load("\ufeffVTU\n")[0], ["VTU"])

    def test_missing_file_gives_an_empty_dictionary(self):
        self.assertEqual(dictionary.load(self.path), ([], []))

    def test_unreadable_file_gives_an_empty_dictionary_and_a_warning(self):
        self.path.mkdir(parents=True)  # a folder where the file should be
        with self.assertLogs("voicetexts", "WARNING"):
            self.assertEqual(dictionary.load(self.path), ([], []))


class CreateTests(TempDictionary):
    def test_creates_the_file_with_the_starter_terms(self):
        dictionary.create(self.path)
        terms, replacements = dictionary.load(self.path)
        self.assertEqual(
            terms,
            ["Samahith", "MITM", "VTU", "GitHub", "Vercel", "Supabase", "Ollama",
             "Whisper", "Claude Code"],
        )
        self.assertEqual(replacements, [])

    def test_never_overwrites_an_existing_file(self):
        self.load("mine\n")
        dictionary.create(self.path)
        self.assertEqual(dictionary.load(self.path)[0], ["mine"])

    def test_a_folder_that_cannot_be_made_only_warns(self):
        self.path.parent.write_text("a file where the folder should be")
        with self.assertLogs("voicetexts", "WARNING"):
            dictionary.create(self.path)


class ReplaceTests(unittest.TestCase):
    def check(self, text, expected, *replacements):
        self.assertEqual(dictionary.replace(text, list(replacements)), expected)

    def test_replaces_whatever_the_capitals_and_keeps_the_punctuation(self):
        self.check(
            "Super base, then super  BASE.", "Supabase, then Supabase.",
            ("super base", "Supabase"),
        )

    def test_replaces_whole_words_only(self):
        self.check("a cat concatenates cats", "a dog concatenates cats", ("cat", "dog"))

    def test_does_not_split_a_word_at_a_vowel_sign(self):
        self.check("की क", "की ख", ("क", "ख"))

    def test_the_longest_phrase_wins_and_results_are_not_replaced_again(self):
        self.check(
            "cloud code in the cloud", "Claude Code in the sky",
            ("cloud", "sky"), ("cloud code", "Claude Code"), ("sky", "sea"),
        )

    def test_both_sides_are_taken_literally(self):
        self.check("see (sharp) now", r"see C\1# now", ("(sharp)", r"C\1#"))

    def test_no_replacements_leaves_the_text_alone(self):
        self.check("hello", "hello")


class HintTests(unittest.TestCase):
    def test_lists_the_terms(self):
        self.assertEqual(dictionary.hint(["VTU", "Claude Code"]), "VTU, Claude Code")
        self.assertEqual(dictionary.hint([]), "")

    def test_a_long_list_is_cut_between_terms(self):
        hint = dictionary.hint([f"term{number:03}" for number in range(500)])
        self.assertLessEqual(len(hint), dictionary.MAX_HINT)
        self.assertTrue(hint.startswith("term000, term001"))
        self.assertRegex(hint, r"term\d{3}$")


if __name__ == "__main__":
    unittest.main()
