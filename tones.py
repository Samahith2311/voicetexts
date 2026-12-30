"""Tone by app: how the cleanup may write, chosen by the program that has focus.

The contents and the program names are private. Never give them to the logger.
"""

import ctypes
import os
from ctypes import wintypes

import runtime
from dictionary import ARROW
from ui import bind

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

_user32, _kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
GetForegroundWindow = bind(_user32, "GetForegroundWindow", wintypes.HWND)
FindWindowEx = bind(
    _user32, "FindWindowExW", wintypes.HWND, wintypes.HWND, wintypes.HWND,
    wintypes.LPCWSTR, wintypes.LPCWSTR,
)
GetWindowThreadProcessId = bind(
    _user32, "GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND,
    ctypes.POINTER(wintypes.DWORD),
)
OpenProcess = bind(
    _kernel32, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD
)
QueryFullProcessImageName = bind(
    _kernel32, "QueryFullProcessImageNameW", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD,
    wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
)
CloseHandle = bind(_kernel32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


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


def program_name(window):
    """The file name of the program that owns window, or None if it cannot be read."""
    process_id = wintypes.DWORD()
    GetWindowThreadProcessId(window, ctypes.byref(process_id))
    process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, process_id)
    if not process:
        return None
    path = ctypes.create_unicode_buffer(1024)
    length = wintypes.DWORD(len(path))
    found = QueryFullProcessImageName(process, 0, path, ctypes.byref(length))
    CloseHandle(process)
    return os.path.basename(path.value).lower() if found else None


def focused_program():
    """The file name of the program that has focus, such as "code.exe", or None.

    Nothing else is read: no window title, no contents.
    """
    window = GetForegroundWindow()
    name = program_name(window)
    if name == "applicationframehost.exe":  # Windows' frame around some Store apps
        name = program_name(FindWindowEx(window, None, "Windows.UI.Core.CoreWindow", None))
    return name
