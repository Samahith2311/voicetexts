"""Voice snippets: say a trigger phrase, get a saved text.

The contents are private. Never give them to the logger.
"""

import unicodedata

import runtime
from dictionary import ARROW

SNIPPETS_FILE = runtime.DATA_DIR / "snippets.txt"
LINE_BREAK = r"\n"  # typed in the file as a backslash and an n

STARTER = r"""# voicetexts snippets: one per line, written as: trigger phrase -> text to type
# Say only the trigger phrase and the text is pasted instead. \n starts a new line.
# This file is not encrypted: do not keep passwords or other secrets in it.
# Changes apply from your next dictation.
my github -> https://github.com/Samahith2311
my college -> Maharaja Institute of Technology Mysore
"""


def create(path=SNIPPETS_FILE):
    """Write the starter file unless there is already one."""
    runtime.create_file(path, STARTER)


def parse_line(line):
    """Return (trigger, text) for a usable line, or None for any other."""
    trigger, _, text = line.partition(ARROW)
    trigger, text = trigger.strip(), text.strip()
    if not trigger or not text:
        return None
    if any(unicodedata.category(char) == "Cc" and char != "\t" for char in line):
        return None
    return trigger, text.replace(LINE_BREAK, "\r\n")  # what the Windows clipboard uses


def load(path=SNIPPETS_FILE):
    """Return [(trigger, text)]. Bad lines and a missing file are skipped."""
    return [snippet for snippet in map(parse_line, runtime.read_lines(path)) if snippet]
