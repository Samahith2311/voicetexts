"""The tray icon, the on-screen indicator and the state both of them show."""

import ctypes
import logging
import threading
from ctypes import wintypes

import pystray
from PIL import Image, ImageDraw

log = logging.getLogger("voicetexts")

COLOURS = {  # RGB
    "loading": (128, 128, 128),
    "ready": (46, 150, 67),
    "recording": (210, 40, 40),
    "command": (30, 110, 210),
    "processing": (200, 120, 0),
    "error": (140, 60, 190),
}


class Status:
    """Reduces what is going on to the one state to show. Thread-safe."""

    def __init__(self, show):
        self._show = show
        self._lock = threading.Lock()
        self._loading, self._recording, self._pending, self._error = True, False, 0, False
        self._command = False
        self.reason = ""  # of the error, if known. Never the user's text.
        self._note = ""  # shown while ready
        self._shown = ("loading", "")

    @property
    def state(self):
        if self._recording:
            return "command" if self._command else "recording"
        if self._pending:
            return "processing"
        if self._error:
            return "error"
        return "loading" if self._loading else "ready"

    @property
    def detail(self):
        """What to add to the state in the tooltip, or ""."""
        return {"error": self.reason, "ready": self._note}.get(self.state, "")

    def _update(self, pending_change=0, reason="", **changes):
        with self._lock:
            self._pending += pending_change  # counted under the lock: two threads
            for name, value in changes.items():
                setattr(self, f"_{name}", value)
            if "error" in changes:
                self.reason = reason
            shown = (self.state, self.detail)
            if shown != self._shown:
                self._shown = shown
                self._show(self.state)

    def loaded(self):
        self._update(loading=False)

    def error(self, reason=""):
        self._update(reason=reason, loading=False, recording=False, error=True)

    def clear_error(self):
        self._update(error=False)

    def set_note(self, note):
        self._update(note=note)

    def set_recording(self, recording, command=False):
        if recording:  # a new recording clears an old error
            self._update(recording=True, command=command, error=False)
        else:
            self._update(recording=False)

    def processing_started(self):
        self._update(pending_change=1)

    def processing_done(self, ok, reason=""):
        self._update(pending_change=-1, reason=reason, error=not ok)


def icon_image(state):
    """A coloured disc. The error disc also carries a "!"."""
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((4, 4, 60, 60), fill=COLOURS[state])
    if state in ("recording", "command"):
        draw.ellipse((22, 22, 42, 42), fill="white")
    elif state == "error":
        draw.rectangle((28, 14, 36, 38), fill="white")
        draw.rectangle((28, 44, 36, 52), fill="white")
    return image


class Tray:
    def __init__(
        self, cleanup_enabled, toggle_cleanup, command_enabled, toggle_command,
        needs_setup, show_setup, edit_dictionary, edit_snippets, edit_tones, quit_app,
    ):
        self._images = {state: icon_image(state) for state in COLOURS}
        self._needs_setup, self._setup_listed = needs_setup, needs_setup()
        menu = pystray.Menu(
            pystray.MenuItem(
                "Cleanup", lambda: toggle_cleanup(), checked=lambda item: cleanup_enabled()
            ),
            pystray.MenuItem(
                "Command mode", lambda: toggle_command(), checked=lambda item: command_enabled()
            ),
            pystray.MenuItem(
                "Set up Ollama", lambda: show_setup(), visible=lambda item: needs_setup()
            ),
            pystray.MenuItem("Edit dictionary", lambda: edit_dictionary()),
            pystray.MenuItem("Edit snippets", lambda: edit_snippets()),
            pystray.MenuItem("Edit tones", lambda: edit_tones()),
            pystray.MenuItem("Quit", lambda: quit_app()),
        )
        self.icon = pystray.Icon("voicetexts", menu=menu)
        self._started = False
        self.show("loading")

    def start(self):
        """Run the icon on its own thread and wait until it is up."""
        ready = threading.Event()

        def setup(icon):
            icon.visible = True
            ready.set()

        self.icon.run_detached(setup)
        self._started = True
        if not ready.wait(10):
            log.error("The tray icon did not appear")

    def show(self, state, detail=""):
        self.icon.icon = self._images[state]
        self.icon.title = f"voicetexts: {state}" + (f", {detail}" if detail else "")
        if self._needs_setup() != self._setup_listed:  # not each time: the menu may be open
            self._setup_listed = self._needs_setup()
            self.icon.update_menu()

    def stop(self):
        if self._started:
            self._started = False
            self.icon.stop()


# --- The indicator: a plain Win32 window, so that focus is fully under control. ---

WNDPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [
        ("hdc", wintypes.HDC), ("fErase", wintypes.BOOL), ("rcPaint", wintypes.RECT),
        ("fRestore", wintypes.BOOL), ("fIncUpdate", wintypes.BOOL),
        ("rgbReserved", wintypes.BYTE * 32),
    ]


def bind(library, name, restype, *argtypes):
    """A private, fully typed function: handles are not cut to 32 bits."""
    function = getattr(library, name)
    function.restype, function.argtypes = restype, argtypes
    return function


_user32, _gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
_kernel32 = ctypes.WinDLL("kernel32")
_RECT = ctypes.POINTER(wintypes.RECT)
_MSG = ctypes.POINTER(wintypes.MSG)

GetModuleHandle = bind(_kernel32, "GetModuleHandleW", wintypes.HMODULE, wintypes.LPCWSTR)
RegisterClass = bind(_user32, "RegisterClassW", wintypes.ATOM, ctypes.POINTER(WNDCLASSW))
UnregisterClass = bind(
    _user32, "UnregisterClassW", wintypes.BOOL, wintypes.LPCWSTR, wintypes.HINSTANCE
)
CreateWindowEx = bind(
    _user32, "CreateWindowExW", wintypes.HWND, wintypes.DWORD, wintypes.LPCWSTR,
    wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
)
DefWindowProc = bind(
    _user32, "DefWindowProcW", ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
    wintypes.WPARAM, wintypes.LPARAM,
)
DestroyWindow = bind(_user32, "DestroyWindow", wintypes.BOOL, wintypes.HWND)
PostQuitMessage = bind(_user32, "PostQuitMessage", None, ctypes.c_int)
PostMessage = bind(
    _user32, "PostMessageW", wintypes.BOOL, wintypes.HWND, wintypes.UINT,
    wintypes.WPARAM, wintypes.LPARAM,
)
GetMessage = bind(
    _user32, "GetMessageW", wintypes.BOOL, _MSG, wintypes.HWND, wintypes.UINT, wintypes.UINT
)
DispatchMessage = bind(_user32, "DispatchMessageW", ctypes.c_ssize_t, _MSG)
ShowWindow = bind(_user32, "ShowWindow", wintypes.BOOL, wintypes.HWND, ctypes.c_int)
SetWindowPos = bind(
    _user32, "SetWindowPos", wintypes.BOOL, wintypes.HWND, wintypes.HWND, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT,
)
InvalidateRect = bind(_user32, "InvalidateRect", wintypes.BOOL, wintypes.HWND, _RECT, wintypes.BOOL)
BeginPaint = bind(
    _user32, "BeginPaint", wintypes.HDC, wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)
)
EndPaint = bind(
    _user32, "EndPaint", wintypes.BOOL, wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)
)
GetClientRect = bind(_user32, "GetClientRect", wintypes.BOOL, wintypes.HWND, _RECT)
FillRect = bind(_user32, "FillRect", ctypes.c_int, wintypes.HDC, _RECT, wintypes.HBRUSH)
DrawText = bind(
    _user32, "DrawTextW", ctypes.c_int, wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int,
    _RECT, wintypes.UINT,
)
SetLayeredWindowAttributes = bind(
    _user32, "SetLayeredWindowAttributes", wintypes.BOOL, wintypes.HWND, wintypes.COLORREF,
    wintypes.BYTE, wintypes.DWORD,
)
SystemParametersInfo = bind(
    _user32, "SystemParametersInfoW", wintypes.BOOL, wintypes.UINT, wintypes.UINT,
    ctypes.c_void_p, wintypes.UINT,
)
SetThreadDpiAwarenessContext = bind(
    _user32, "SetThreadDpiAwarenessContext", wintypes.HANDLE, wintypes.HANDLE
)
GetDpiForWindow = bind(_user32, "GetDpiForWindow", wintypes.UINT, wintypes.HWND)
CreateSolidBrush = bind(_gdi32, "CreateSolidBrush", wintypes.HBRUSH, wintypes.COLORREF)
CreateFont = bind(
    _gdi32, "CreateFontW", wintypes.HFONT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, *[wintypes.DWORD] * 8, wintypes.LPCWSTR,
)
SelectObject = bind(_gdi32, "SelectObject", wintypes.HGDIOBJ, wintypes.HDC, wintypes.HGDIOBJ)
DeleteObject = bind(_gdi32, "DeleteObject", wintypes.BOOL, wintypes.HGDIOBJ)
SetBkMode = bind(_gdi32, "SetBkMode", ctypes.c_int, wintypes.HDC, ctypes.c_int)
SetTextColor = bind(_gdi32, "SetTextColor", wintypes.COLORREF, wintypes.HDC, wintypes.COLORREF)

# Topmost, not in the taskbar, never activated, and clicks pass through it.
EX_STYLE = 0x00000008 | 0x00000080 | 0x08000000 | 0x00080000 | 0x00000020
WS_POPUP = 0x80000000
WM_DESTROY, WM_PAINT, WM_CLOSE, WM_MOUSEACTIVATE = 0x0002, 0x000F, 0x0010, 0x0021
WM_SET_STATE = 0x8000  # WM_APP: our own message
MA_NOACTIVATE = 3
SW_HIDE = 0
HWND_TOPMOST = -1
SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x0010, 0x0040
LABELS = {"recording": "● Recording", "command": "● Command", "processing": "Processing…"}
CODES = tuple(LABELS)  # sent in the message as 1, 2 and 3; 0 hides


class Indicator:
    """A small label near the bottom of the screen that never takes focus."""

    def __init__(self):
        self.hwnd = None
        self._state = "recording"
        self._wndproc = WNDPROC(self._handle)  # kept alive as long as the window
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(ready,), daemon=True)
        self._thread.start()
        if not ready.wait(5) or not self.hwnd:
            log.error("The on-screen indicator could not be created")

    def show(self, state):
        """Show the label for a recording or processing; hide it otherwise."""
        if self.hwnd:
            code = CODES.index(state) + 1 if state in CODES else 0
            PostMessage(self.hwnd, WM_SET_STATE, code, 0)

    def close(self):
        if self.hwnd:
            PostMessage(self.hwnd, WM_CLOSE, 0, 0)
            self._thread.join(2)
            self.hwnd = None

    def _run(self, ready):
        name = f"voicetexts-indicator-{id(self)}"
        instance = GetModuleHandle(None)
        try:
            SetThreadDpiAwarenessContext(-4)  # per monitor: sharp on scaled screens
            window_class = WNDCLASSW(
                lpfnWndProc=self._wndproc, hInstance=instance, lpszClassName=name
            )
            RegisterClass(ctypes.byref(window_class))
            self.hwnd = CreateWindowEx(
                EX_STYLE, name, "voicetexts", WS_POPUP, 0, 0, 0, 0, None, None, instance, None
            )
            SetLayeredWindowAttributes(self.hwnd, 0, 255, 0x2)  # opaque; needed to show
        finally:
            ready.set()
        message = wintypes.MSG()
        while self.hwnd and GetMessage(ctypes.byref(message), None, 0, 0) > 0:
            DispatchMessage(ctypes.byref(message))
        UnregisterClass(name, instance)

    def _handle(self, hwnd, message, wparam, lparam):
        if message == WM_SET_STATE:
            if wparam:
                self._state = CODES[wparam - 1]
                self._place(hwnd)
            else:
                ShowWindow(hwnd, SW_HIDE)
        elif message == WM_PAINT:
            self._paint(hwnd)
        elif message == WM_MOUSEACTIVATE:
            return MA_NOACTIVATE
        elif message == WM_CLOSE:
            DestroyWindow(hwnd)
        elif message == WM_DESTROY:
            PostQuitMessage(0)
        else:
            return DefWindowProc(hwnd, message, wparam, lparam)
        return 0

    def _place(self, hwnd):
        area = wintypes.RECT()
        SystemParametersInfo(0x0030, 0, ctypes.byref(area), 0)  # screen minus taskbar
        scale = GetDpiForWindow(hwnd) / 96
        width, height = int(170 * scale), int(36 * scale)
        x = area.left + (area.right - area.left - width) // 2
        y = area.bottom - height - int(24 * scale)
        SetWindowPos(hwnd, HWND_TOPMOST, x, y, width, height, SWP_NOACTIVATE | SWP_SHOWWINDOW)
        InvalidateRect(hwnd, None, True)

    def _paint(self, hwnd):
        paint, rect = PAINTSTRUCT(), wintypes.RECT()
        hdc = BeginPaint(hwnd, ctypes.byref(paint))
        GetClientRect(hwnd, ctypes.byref(rect))
        red, green, blue = COLOURS[self._state]
        brush = CreateSolidBrush(red | green << 8 | blue << 16)
        FillRect(hdc, ctypes.byref(rect), brush)
        DeleteObject(brush)
        height = int(-15 * GetDpiForWindow(hwnd) / 96)
        font = CreateFont(height, 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
        previous = SelectObject(hdc, font)
        SetBkMode(hdc, 1)  # transparent
        SetTextColor(hdc, 0xFFFFFF)
        DrawText(hdc, LABELS[self._state], -1, ctypes.byref(rect), 0x1 | 0x4 | 0x20)  # centred
        SelectObject(hdc, previous)
        DeleteObject(font)
        EndPaint(hwnd, ctypes.byref(paint))
