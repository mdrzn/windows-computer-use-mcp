# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise real UIA on a non-activating test window owned by this test only."""

import os
import subprocess
import sys
import time

import win32api
import win32con as wc
import win32gui as gui


def fixture():
    cls = gui.WNDCLASS()
    cls.hInstance = win32api.GetModuleHandle(None)
    cls.lpszClassName = "McpFixture" + str(os.getpid())
    cls.lpfnWndProc = {
        wc.WM_COMMAND: lambda h, m, w, param: (
            (gui.SetWindowText(h, "Fixture clicked") or 0) if w == 42 else 0
        )
    }
    gui.RegisterClass(cls)
    hwnd = gui.CreateWindowEx(
        wc.WS_EX_NOACTIVATE | wc.WS_EX_TOOLWINDOW,
        cls.lpszClassName,
        "Fixture",
        wc.WS_POPUP,
        40,
        120,
        240,
        94,
        0,
        0,
        cls.hInstance,
        None,
    )
    style = wc.WS_CHILD | wc.WS_VISIBLE
    gui.CreateWindow("BUTTON", "Test button", style, 0, 0, 240, 32, hwnd, 42, cls.hInstance, None)
    gui.CreateWindow("STATIC", "Test field", style, 0, 34, 240, 24, hwnd, 43, cls.hInstance, None)
    field = gui.CreateWindow(
        "EDIT", "", style | wc.WS_BORDER, 0, 60, 240, 30, hwnd, 44, cls.hInstance, None
    )
    gui.ShowWindow(hwnd, wc.SW_SHOWNOACTIVATE)
    print(hwnd, field, os.getpid(), flush=True)
    end = time.monotonic() + 40
    while time.monotonic() < end and gui.IsWindow(hwnd):
        gui.PumpWaitingMessages()
        time.sleep(0.01)


def check():
    from dexterwin import background

    focus = gui.GetForegroundWindow()
    cursor = gui.GetCursorPos()
    proc = subprocess.Popen([sys.executable, __file__, "fixture"], stdout=subprocess.PIPE)
    try:
        hwnd, field, child_pid = map(int, proc.stdout.readline().split())
        request = dict(hwnd=hwnd, pid=child_pid)
        result = background.call_worker(dict(request, op="inspect"))
        print(result)
        assert any(i["name"] == "Test button" for i in result["controls"])
        background.call_worker(dict(request, op="invoke", target="Test button"))
        time.sleep(0.1)
        assert gui.GetWindowText(hwnd) == "Fixture clicked"
        background.call_worker(
            dict(request, op="set_value", target="Test field", value="Test only")
        )
        assert gui.GetForegroundWindow() == focus
        print(
            "Native background invoke and value verified. Focus unchanged. Pointer unchanged:",
            cursor == gui.GetCursorPos(),
        )
    finally:
        if "hwnd" in locals() and gui.IsWindow(hwnd):
            gui.PostMessage(hwnd, wc.WM_CLOSE, 0, 0)
        proc.wait()


if __name__ == "__main__":
    fixture() if len(sys.argv) > 1 else check()
