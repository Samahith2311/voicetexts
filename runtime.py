"""What the app needs to run without a console: its files, log and single copy.

Standard library only, so it can be set up before anything else is imported.
"""

import ctypes
import faulthandler
import json
import logging
import os
import sys
import threading
from ctypes import wintypes
from logging.handlers import RotatingFileHandler
from pathlib import Path

DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "voicetexts"
SETTINGS_FILE = DATA_DIR / "settings.json"
LOG_FILE = DATA_DIR / "voicetexts.log"
INSTANCE_NAME = "Local\\voicetexts-dictation"  # one copy per signed-in user
ERROR_ALREADY_EXISTS = 183

log = logging.getLogger("voicetexts")
log.addHandler(logging.NullHandler())  # silent until setup_logging adds the file

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def ensure_streams():
    """pythonw has no console: give print() and libraries somewhere to write."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def setup_logging(path=LOG_FILE):
    """Send warnings, errors and crashes to the log file.

    Never pass dictated text to the logger.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.WARNING)  # libraries log transcripts only below this

    def unhandled(kind, error, trace):
        log.critical("Unhandled error", exc_info=(kind, error, trace))
        sys.__excepthook__(kind, error, trace)

    sys.excepthook = unhandled
    threading.excepthook = lambda args: log.critical(
        "Unhandled error in a thread",
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
    )
    # A crash inside a native library skips Python. Kept apart so the log can rotate.
    faulthandler.enable(open(path.with_name("crash.log"), "a", encoding="utf-8"))


def read_settings(path):
    """The saved choices, or {} if there are none."""
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(settings, dict):
            raise ValueError("not a list of settings")
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        log.warning("Cannot read %s (%s). Using the defaults.", path, error)
        return {}
    return settings


def load_setting(name, default, path=SETTINGS_FILE):
    """The saved on/off choice, or default if there is none."""
    value = read_settings(path).get(name, default)
    if not isinstance(value, bool):
        log.warning("%s in %s is not true or false. Using the default.", name, path)
        return default
    return value


def save_setting(name, value, path=SETTINGS_FILE):
    settings = {**read_settings(path), name: value}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(settings), encoding="utf-8")
    os.replace(temporary, path)  # never leaves a half-written file


def create_file(path, text):
    """Write a starter file unless there is already one."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as file:
            file.write(text)
    except OSError as error:
        if not path.is_file():
            log.warning("Cannot create %s (%s)", path.name, type(error).__name__)


def read_lines(path):
    """The lines of a file the user edits, without blanks, # comments and non-UTF-8.

    The contents are private: a problem is logged without them.
    """
    try:
        lines = path.read_bytes().splitlines()
    except FileNotFoundError:
        return []
    except OSError as error:
        log.warning("Cannot read %s (%s)", path.name, type(error).__name__)
        return []
    usable = []
    for line in lines:
        try:
            text = line.decode("utf-8-sig").strip()
        except UnicodeDecodeError:
            continue
        if text and not text.startswith("#"):
            usable.append(text)
    return usable


def claim_single_instance(name=INSTANCE_NAME):
    """Return a handle to keep while running, or None if another copy holds it."""
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None
    return handle


def release_single_instance(handle):
    kernel32.CloseHandle(handle)
