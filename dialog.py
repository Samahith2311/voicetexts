"""A standard Windows message with buttons and progress, on its own thread."""

import ctypes
import logging
import threading
from ctypes import wintypes

from ui import SetThreadDpiAwarenessContext, bind

log = logging.getLogger("voicetexts")

CALLBACK = ctypes.WINFUNCTYPE(
    ctypes.c_long, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    ctypes.c_ssize_t,
)


class BUTTON(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("nButtonID", ctypes.c_int), ("pszButtonText", wintypes.LPCWSTR)]


class CONFIG(ctypes.Structure):  # TASKDIALOGCONFIG
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("cbSize", wintypes.UINT), ("hwndParent", wintypes.HWND),
        ("hInstance", wintypes.HINSTANCE), ("dwFlags", ctypes.c_int),
        ("dwCommonButtons", ctypes.c_int), ("pszWindowTitle", wintypes.LPCWSTR),
        ("pszMainIcon", ctypes.c_void_p), ("pszMainInstruction", wintypes.LPCWSTR),
        ("pszContent", wintypes.LPCWSTR), ("cButtons", wintypes.UINT),
        ("pButtons", ctypes.POINTER(BUTTON)), ("nDefaultButton", ctypes.c_int),
        ("cRadioButtons", wintypes.UINT), ("pRadioButtons", ctypes.c_void_p),
        ("nDefaultRadioButton", ctypes.c_int), ("pszVerificationText", wintypes.LPCWSTR),
        ("pszExpandedInformation", wintypes.LPCWSTR),
        ("pszExpandedControlText", wintypes.LPCWSTR),
        ("pszCollapsedControlText", wintypes.LPCWSTR), ("pszFooterIcon", ctypes.c_void_p),
        ("pszFooter", wintypes.LPCWSTR), ("pfCallback", CALLBACK),
        ("lpCallbackData", ctypes.c_ssize_t), ("cxWidth", wintypes.UINT),
    ]


_user32 = ctypes.WinDLL("user32")
PostMessage = bind(
    _user32, "PostMessageW", wintypes.BOOL, wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
    wintypes.LPARAM,
)
SendMessageText = bind(
    _user32, "SendMessageW", ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
    wintypes.LPCWSTR,
)

CREATED, CLICKED, TIMER, DESTROYED = 0, 2, 4, 5  # TDN_...
CLICK_BUTTON, SET_PROGRESS, SET_TEXT = 0x466, 0x46A, 0x46C  # TDM_...
CAN_CANCEL, PROGRESS_BAR, CALLBACK_TIMER, CAN_MINIMIZE = 0x8, 0x200, 0x800, 0x8000
FIT_TO_TEXT = 0x1000000
CLOSE_BUTTON, CLOSE_ID = 0x20, 8
FIRST_BUTTON_ID = 100
OK, KEEP_OPEN = 0, 1


class Dialog:
    """buttons are (label, action) pairs, next to a Close button. They do not close it.

    progress returns (text, percent), or None when it is over, which closes the dialog.
    """

    def __init__(self, heading, text, buttons=(), progress=None):
        self.hwnd = None
        self._heading, self._text = heading, text
        self._buttons, self._progress = list(buttons), progress
        self._closing = False
        self._callback = CALLBACK(self._handle)  # kept alive as long as the dialog
        self._thread = threading.Thread(target=self._run, daemon=True)

    @property
    def is_open(self):
        return self._thread.is_alive()

    def start(self):
        self._thread.start()

    def close(self):
        self._closing = True  # seen by the timer, also if the dialog is not up yet

    def click(self, index):
        PostMessage(self.hwnd, CLICK_BUTTON, FIRST_BUTTON_ID + index, 0)

    def _run(self):
        try:
            SetThreadDpiAwarenessContext(-4)  # per monitor: sharp on scaled screens
            labels = [
                BUTTON(FIRST_BUTTON_ID + i, label) for i, (label, _) in enumerate(self._buttons)
            ]
            flags = CAN_CANCEL | CALLBACK_TIMER | CAN_MINIMIZE | FIT_TO_TEXT
            text = self._text
            if self._progress:
                flags |= PROGRESS_BAR
                text += "\n\n…"
            config = CONFIG(
                cbSize=ctypes.sizeof(CONFIG), dwFlags=flags, dwCommonButtons=CLOSE_BUTTON,
                pszWindowTitle="voicetexts", pszMainInstruction=self._heading, pszContent=text,
                cButtons=len(labels), pButtons=(BUTTON * len(labels))(*labels),
                nDefaultButton=CLOSE_ID, pfCallback=self._callback,
            )
            show = ctypes.OleDLL("comctl32").TaskDialogIndirect
            show(ctypes.byref(config), None, None, None)
        except Exception:  # a message that cannot be shown must not stop the app
            log.exception("Could not show a message")

    def _handle(self, hwnd, event, wparam, lparam, data):
        if event == CREATED:
            self.hwnd = hwnd
        elif event == DESTROYED:
            self.hwnd = None
        elif event == CLICKED and wparam >= FIRST_BUTTON_ID:
            try:
                self._buttons[wparam - FIRST_BUTTON_ID][1]()
            except Exception:
                log.exception("A button in a message failed")
            return KEEP_OPEN
        elif event == TIMER:
            now = self._progress() if self._progress else ()
            if self._closing or now is None:
                PostMessage(hwnd, CLICK_BUTTON, CLOSE_ID, 0)
            elif now:
                SendMessageText(hwnd, SET_TEXT, 0, f"{self._text}\n\n{now[0]}")
                PostMessage(hwnd, SET_PROGRESS, int(now[1]), 0)
        return OK
