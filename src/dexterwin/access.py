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
            and user.GetForegroundWindow()
        )
    finally:
        user.CloseDesktop(c.c_void_p(desktop))


def check():
    if pause_file is not None and (cancelled.is_set() or pause_file.exists() or not unlocked()):
        raise RuntimeError("Remote control interrupted or desktop locked")
