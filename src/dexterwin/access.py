# SPDX-License-Identifier: AGPL-3.0-only
"""A bridge process can interrupt remote calls without changing local stdio clients."""

from threading import Event

cancelled = Event()
pause_file = None


def unlocked():
    import ctypes as c

    user = c.windll.user32
    user.OpenInputDesktop.restype = c.c_void_p
    desktop = user.OpenInputDesktop(0, False, 1)  # DESKTOP_READOBJECTS
    if not desktop:
        return False
    try:
        name = c.create_unicode_buffer(256)
        return bool(
            user.GetUserObjectInformationW(c.c_void_p(desktop), 2, name, c.sizeof(name), None)
            and name.value.lower() == "default"
            and (child_id is not None or user.GetForegroundWindow())
        )
    finally:
        user.CloseDesktop(c.c_void_p(desktop))


def check():
    if main_guard is not None and not main_guard():
        raise RuntimeError("Main access expired or interrupted")
    if child_id is not None and (not child_connected() or not unlocked()):
        raise RuntimeError("Child desktop disconnected or locked")
    if pause_file is not None and (cancelled.is_set() or pause_file.exists() or not unlocked()):
        raise RuntimeError("Remote control interrupted or desktop locked")


main_guard = None
child_id = None
child_connected = None
BLOCKED = {
    "taskmgr.exe",
    "cmd.exe",
    "powershell.exe",
    "powershell_ise.exe",
    "pwsh.exe",
    "windowsterminal.exe",
    "conhost.exe",
    "mmc.exe",
    "regedit.exe",
    "wsl.exe",
}


def allowed(window):
    if child_id is None:
        return True
    import win32api
    import win32process
    import win32ts

    if not window.process or window.process.lower() in BLOCKED:
        return False
    try:
        _, pid = win32process.GetWindowThreadProcessId(window.hwnd)
        return bool(pid and win32ts.ProcessIdToSessionId(pid) == child_id)
    except win32api.error:
        return False
