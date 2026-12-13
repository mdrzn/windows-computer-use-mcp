# SPDX-License-Identifier: AGPL-3.0-only
"""Windows plumbing, plain ctypes: DPI awareness, mouse and keyboard through SendInput, cursor
position, window list and rectangles. Everything is in physical screen pixels (the process is made
per-monitor DPI aware before anything else), so capture and input share one coordinate space."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


def make_dpi_aware() -> None:
    """Physical pixels everywhere (G9 at 125/150 % scaling would otherwise shift every click)."""
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    except Exception:  # noqa: BLE001
        try:
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
        except Exception:  # noqa: BLE001
            user32.SetProcessDPIAware()


# ---------------------------------------------------------------- SendInput
INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE, MOUSEEVENTF_ABSOLUTE, MOUSEEVENTF_VIRTUALDESK = 0x0001, 0x8000, 0x4000
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x0002, 0x0004
WHEEL_DELTA = 120
# marks our own events: the hand detector ignores them
OUR_TAG = 0x44585752  # "DXWR"

ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


user32.SendInput.argtypes = (wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wt.UINT

SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79


def virtual_screen() -> tuple[int, int, int, int]:
    """(left, top, width, height) of the whole desktop across monitors, physical pixels."""
    g = user32.GetSystemMetrics
    return g(SM_XVIRTUALSCREEN), g(SM_YVIRTUALSCREEN), g(SM_CXVIRTUALSCREEN), g(SM_CYVIRTUALSCREEN)


def _send(*inputs: INPUT) -> None:
    arr = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)) != len(inputs):
        raise OSError(
            ctypes.get_last_error(), "SendInput failed (blocked by a higher-integrity window?)"
        )


def _mouse(flags: int, x: int = 0, y: int = 0, data: int = 0) -> INPUT:
    i = INPUT(type=INPUT_MOUSE)
    i.u.mi = MOUSEINPUT(x, y, data & 0xFFFFFFFF, flags, 0, OUR_TAG)
    return i


def move_to(x: float, y: float) -> None:
    """Absolute move in physical desktop pixels (works across monitors)."""
    left, top, w, h = virtual_screen()
    nx = int(round((x - left) * 65535 / max(1, w - 1)))
    ny = int(round((y - top) * 65535 / max(1, h - 1)))
    _send(_mouse(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, nx, ny))


def button(which: str, down: bool) -> None:
    flag = {
        ("left", True): MOUSEEVENTF_LEFTDOWN,
        ("left", False): MOUSEEVENTF_LEFTUP,
        ("right", True): MOUSEEVENTF_RIGHTDOWN,
        ("right", False): MOUSEEVENTF_RIGHTUP,
    }[(which, down)]
    _send(_mouse(flag))


def wheel(notches: float) -> None:
    """Positive = away from the user (scroll up)."""
    _send(_mouse(MOUSEEVENTF_WHEEL, data=int(round(notches * WHEEL_DELTA))))


def type_text(text: str, delay: float = 0.004, guard=lambda: None) -> None:
    """Unicode text, independent of the keyboard layout (each character as a UTF-16 unit)."""
    for ch in text:
        guard()
        if ch == "\n":
            press_keys(["enter"])
            continue
        units = ch.encode("utf-16-le")
        for k in range(0, len(units), 2):
            code = int.from_bytes(units[k : k + 2], "little")
            down, up = INPUT(type=INPUT_KEYBOARD), INPUT(type=INPUT_KEYBOARD)
            down.u.ki = KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, OUR_TAG)
            up.u.ki = KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, OUR_TAG)
            _send(down, up)
        time.sleep(delay)


VK = {
    "ctrl": 0x11,
    "control": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "win": 0x5B,
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "space": 0x20,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "insert": 0x2D,
    **{f"f{n}": 0x6F + n for n in range(1, 13)},
}


def press_keys(keys: list[str]) -> None:
    """A combination such as ["ctrl", "s"]: modifiers down in order, released in reverse."""
    codes = []
    for k in keys:
        k = k.lower()
        if k in VK:
            codes.append(VK[k])
        elif len(k) == 1:
            vk = user32.VkKeyScanW(ord(k)) & 0xFF
            if vk == 0xFF:
                raise ValueError(f"key not on this keyboard layout: {k!r}")
            codes.append(vk)
        else:
            raise ValueError(f"unknown key: {k!r}")

    def ev(code: int, up: bool) -> INPUT:
        i = INPUT(type=INPUT_KEYBOARD)
        i.u.ki = KEYBDINPUT(code, 0, KEYEVENTF_KEYUP if up else 0, 0, OUR_TAG)
        return i

    _send(*[ev(c, False) for c in codes])
    time.sleep(0.03)
    _send(*[ev(c, True) for c in reversed(codes)])


class POINT(ctypes.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG)]


def cursor_pos() -> tuple[int, int]:
    p = POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


VK_LBUTTON, VK_RBUTTON = 0x01, 0x02


def buttons_down() -> tuple[bool, bool]:
    s = user32.GetAsyncKeyState
    return bool(s(VK_LBUTTON) & 0x8000), bool(s(VK_RBUTTON) & 0x8000)


# ---------------------------------------------------------------- windows
@dataclass
class Window:
    hwnd: int
    title: str
    process: str
    rect: tuple[int, int, int, int]  # left, top, right, bottom (physical pixels, visible frame)

    @property
    def size(self) -> tuple[int, int]:
        return self.rect[2] - self.rect[0], self.rect[3] - self.rect[1]


class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]


DWMWA_EXTENDED_FRAME_BOUNDS, DWMWA_CLOAKED = 9, 14
dwmapi = ctypes.WinDLL("dwmapi")


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    """The visible frame (without the invisible resize borders of Windows 10/11)."""
    r = RECT()
    if (
        dwmapi.DwmGetWindowAttribute(
            wt.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)
        )
        != 0
    ):
        user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _process_name(hwnd: int) -> str:
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(wt.HWND(hwnd), ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        n = wt.DWORD(520)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return buf.value.rsplit("\\", 1)[-1]
        return ""
    finally:
        kernel32.CloseHandle(h)


EnumWindowsProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def list_windows() -> list[Window]:
    """Visible top-level windows with a title, front to back."""
    out: list[Window] = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        cloaked = wt.DWORD()
        dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
        )
        if cloaked.value:
            return True  # on another virtual desktop or a hidden UWP shell window
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        rect = window_rect(hwnd)
        if rect[2] - rect[0] < 50 or rect[3] - rect[1] < 50:
            return True
        out.append(Window(int(hwnd), buf.value, _process_name(int(hwnd)), rect))
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return out


def find_window(query: str) -> Window | None:
    """First window whose title or process name contains `query` (case-insensitive)."""
    q = query.lower()
    for w in list_windows():
        if q in w.title.lower() or q in w.process.lower():
            return w
    return None


def bring_to_front(hwnd: int) -> None:
    """Make `hwnd` the foreground window. Nothing is pressed if it already is (an ALT tap would put
    menu bars into keyboard mode and eat the next typed character)."""
    h = wt.HWND(hwnd)
    if user32.IsIconic(h):
        user32.ShowWindow(h, 9)  # SW_RESTORE
    if user32.GetForegroundWindow() == hwnd:
        return
    # borrow the input queue of the current foreground thread: Windows then lets us switch focus
    fg = user32.GetForegroundWindow()
    fg_thread = user32.GetWindowThreadProcessId(fg, None)
    me = kernel32.GetCurrentThreadId()
    attached = bool(fg_thread and fg_thread != me and user32.AttachThreadInput(me, fg_thread, True))
    try:
        user32.BringWindowToTop(h)
        user32.SetForegroundWindow(h)
    finally:
        if attached:
            user32.AttachThreadInput(me, fg_thread, False)
    time.sleep(0.12)
    if user32.GetForegroundWindow() != hwnd:
        raise RuntimeError("Windows denied foreground activation")


def visible_rect(hwnd):
    x, y, width, height = virtual_screen()
    l, t, r, b = window_rect(hwnd)
    rect = max(x, l), max(y, t), min(x + width, r), min(y + height, b)
    if rect[0] >= rect[2] or rect[1] >= rect[3] or user32.IsIconic(hwnd):
        raise ValueError("Window is not visible on the desktop")
    return rect


def check_focus(hwnd):
    if user32.GetForegroundWindow() != hwnd:
        raise RuntimeError("Target lost focus. Inspect the window before continuing.")


user32.WindowFromPoint.argtypes = [POINT]
user32.WindowFromPoint.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.GetAncestor.restype = wt.HWND


def check_target(hwnd, point):
    check_focus(hwnd)
    hit = user32.WindowFromPoint(POINT(*point))
    if not hit or user32.GetAncestor(hit, 2) != hwnd:
        raise RuntimeError("Point is covered or outside the selected window")
