"""The personal dictionary: words to spell right and fixes for misheard ones.

Its contents are private. Never give them to the logger.
"""

import re
import unicodedata

import runtime

DICTIONARY_FILE = runtime.DATA_DIR / "dictionary.txt"
ARROW = "->"
MAX_LINE = 100  # a longer line is not a name or a term
MAX_HINT = 600  # characters of terms given to each model, to leave room for speech

STARTER = """\
# voicetexts dictionary: one term per line, spelled the way you want it.
# For a word that keeps coming out wrong, write: heard as -> correct
# For example, without the #:  super base -> Supabase
# Changes apply from your next dictation.
Samahith
MITM
VTU
GitHub
Vercel
Supabase
Ollama
Whisper
Claude Code
"""


def create(path=DICTIONARY_FILE):
    """Write the starter file unless there is already one."""
    runtime.create_file(path, STARTER)


def parse_line(text):
    """Return (heard or None, term) for a usable line, or None for any other."""
    if len(text) > MAX_LINE or not text.isprintable():
        return None
    parts = [part.strip() for part in text.split(ARROW)]
    if len(parts) > 2 or not all(parts):
        return None
    return (parts[0] if len(parts) == 2 else None), parts[-1]


def hint(terms):
    """The terms as one comma-separated list, as many as fit in MAX_HINT."""
    text = ", ".join(terms)
    if len(text) <= MAX_HINT:
        return text
    return text[:MAX_HINT + 1].rpartition(",")[0]


def replace(text, replacements):
    """Swap each heard phrase, as whole words in any capitals, for its correct form."""
    if not replacements:
        return text
    # One pass, longest first: a result is never replaced again.
    ordered = sorted(replacements, key=lambda pair: len(pair[0]), reverse=True)
    pattern = "|".join(
        rf"((?<!\w){r'\s+'.join(map(re.escape, heard.split()))}(?!\w))" for heard, _ in ordered
    )

    def swap(match):
        # \w misses vowel signs (as in Hindi): a mark next door means mid-word.
        neighbours = text[max(match.start() - 1, 0):match.start()] + text[match.end():][:1]
        if any(unicodedata.category(char)[0] == "M" for char in neighbours):
            return match[0]
        return ordered[match.lastindex - 1][1]

    return re.sub(pattern, swap, text, flags=re.IGNORECASE)


def load(path=DICTIONARY_FILE):
    """Return (terms, [(heard, correct)]). Bad lines and a missing file are skipped."""
    entries = [entry for entry in map(parse_line, runtime.read_lines(path)) if entry]
    terms = list(dict.fromkeys(term for _, term in entries))  # no repeats, same order
    return terms, [(heard, term) for heard, term in entries if heard]
