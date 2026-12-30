"""What Windows says about the clipboard after a simulated copy. No text is read here."""

import ctypes
from ctypes import wintypes

from ui import bind

_user32, _kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
OpenClipboard = bind(_user32, "OpenClipboard", wintypes.BOOL, wintypes.HWND)
CloseClipboard = bind(_user32, "CloseClipboard", wintypes.BOOL)
GetClipboardData = bind(_user32, "GetClipboardData", wintypes.HANDLE, wintypes.UINT)
RegisterClipboardFormat = bind(
    _user32, "RegisterClipboardFormatW", wintypes.UINT, wintypes.LPCWSTR
)
GlobalLock = bind(_kernel32, "GlobalLock", wintypes.LPVOID, wintypes.HGLOBAL)
GlobalUnlock = bind(_kernel32, "GlobalUnlock", wintypes.BOOL, wintypes.HGLOBAL)
GlobalSize = bind(_kernel32, "GlobalSize", ctypes.c_size_t, wintypes.HGLOBAL)

# Goes up each time anything is put on the clipboard.
sequence_number = bind(_user32, "GetClipboardSequenceNumber", wintypes.DWORD)


def is_empty_mark(data):
    """True if data holds the mark VS Code leaves when it copied without a selection."""
    return '"isFromEmptySelection":true'.encode("utf-16-le") in data


def nothing_was_selected():
    """True if the copied text is the line VS Code copies when nothing is selected."""
    if not OpenClipboard(None):
        return False
    try:
        handle = GetClipboardData(RegisterClipboardFormat("Chromium Web Custom MIME Data Format"))
        address = GlobalLock(handle) if handle else None
        if not address:
            return False
        try:
            return is_empty_mark(ctypes.string_at(address, GlobalSize(handle)))
        finally:
            GlobalUnlock(handle)
    finally:
        CloseClipboard()
