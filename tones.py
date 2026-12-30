"""Tone by app: how the cleanup may write, chosen by the program that has focus.

The contents and the program names are private. Never give them to the logger.
"""

import runtime
from dictionary import ARROW

TONES_FILE = runtime.DATA_DIR / "tones.txt"
PLAIN, CASUAL, FORMAL = TONES = ("plain", "casual", "formal")

STARTER = """\
# voicetexts tones: one per line, written as: program name -> tone
# Tones: plain, casual, formal. A program that is not listed uses plain.
# The program name is in Task Manager, on the Details tab.
# Every site in a browser gets the browser's tone, for example: chrome.exe -> casual
# Changes apply from your next dictation.
whatsapp.exe -> casual
code.exe -> plain
notepad.exe -> plain
outlook.exe -> formal
"""


def create(path=TONES_FILE):
    """Write the starter file unless there is already one."""
    runtime.create_file(path, STARTER)


def load(path=TONES_FILE):
    """Return {program: tone}, in lower case. Bad lines and a missing file are skipped."""
    found = {}
    for line in runtime.read_lines(path):
        program, _, tone = (part.strip() for part in line.lower().partition(ARROW))
        if program and tone in TONES:
            found.setdefault(program, tone)
    return found
