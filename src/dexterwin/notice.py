# SPDX-License-Identifier: AGPL-3.0-only
"""A non-activating banner for a main-desktop task, independent of input ownership."""

import ctypes
import threading

import win32api
import win32con as wc
import win32gui as gui

from . import access


class Notice:
    def __init__(self):
        self.thread = None
        self.windows = []

    def hide(self):
        if self.thread is not None:
            self.stop.set()
            self.thread.join(2)
            self.thread = None

    def show(self):
        if self.thread and self.thread.is_alive() and self.windows:
            return
        self.hide()
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="main-notice")
        self.thread.start()
        if not self.ready.wait(3) or not self.windows:
            self.hide()
            raise RuntimeError("Cannot display automation notice")

    def _run(self):
        instance = win32api.GetModuleHandle(None)
        key = f"WindowsMCPNotice_{id(self):x}"
        font = brush = edge = registered = None
        try:
            dpi = ctypes.windll.user32.GetDpiForSystem()
            scale = max(1, dpi / 96)
            width, height = round(308 * scale), round(38 * scale)
            brush = gui.CreateSolidBrush(win32api.RGB(17, 38, 67))
            edge = gui.CreateSolidBrush(win32api.RGB(45, 145, 255))
            thickness = max(3, round(3 * scale))
            desc = gui.LOGFONT()
            desc.lfFaceName = "Segoe UI"
            desc.lfHeight = -round(15 * scale)
            desc.lfWeight = 600
            font = gui.CreateFontIndirect(desc)

            def paint(hwnd, msg, wparam, lparam):
                dc, ps = gui.BeginPaint(hwnd) if msg == wc.WM_PAINT else (wparam, None)
                try:
                    rect = gui.GetClientRect(hwnd)
                    if min(rect[2:]) <= thickness:
                        gui.FillRect(dc, rect, edge)
                        return 0
                    gui.FillRect(dc, rect, brush)
                    old = gui.SelectObject(dc, font)
                    gui.SetBkMode(dc, wc.TRANSPARENT)
                    gui.SetTextColor(dc, win32api.RGB(226, 242, 255))
                    gui.DrawText(
                        dc,
                        "AI is controlling this computer",
                        -1,
                        rect,
                        wc.DT_CENTER | wc.DT_VCENTER | wc.DT_SINGLELINE,
                    )
                    gui.SelectObject(dc, old)
                finally:
                    if ps is not None:
                        gui.EndPaint(hwnd, ps)
                return 0

            cls = gui.WNDCLASS()
            cls.hInstance = instance
            cls.lpszClassName = key
            cls.lpfnWndProc = {
                wc.WM_PAINT: paint,
                0x318: paint,
                wc.WM_NCHITTEST: lambda *_: wc.HTTRANSPARENT,
            }
            registered = gui.RegisterClass(cls)
            flags = (
                wc.WS_EX_TOOLWINDOW
                | wc.WS_EX_LAYERED
                | wc.WS_EX_TRANSPARENT
                | wc.WS_EX_NOACTIVATE
                | wc.WS_EX_TOPMOST
            )

            def panel(x, y, w, h, rounded=False):
                hwnd = gui.CreateWindowEx(
                    flags, key, "", wc.WS_POPUP, x, y, w, h, 0, 0, instance, None
                )
                self.windows.append(hwnd)
                if rounded:
                    gui.SetWindowRgn(hwnd, gui.CreateRoundRectRgn(0, 0, w, h, h, h), True)
                gui.SetLayeredWindowAttributes(hwnd, 0, 255, wc.LWA_ALPHA)
                ctypes.windll.user32.SetWindowDisplayAffinity(ctypes.c_void_p(hwnd), 0x11)
                gui.ShowWindow(hwnd, wc.SW_SHOWNOACTIVATE)
                gui.UpdateWindow(hwnd)

            for monitor, _, _ in win32api.EnumDisplayMonitors():
                info = win32api.GetMonitorInfo(monitor)
                left, top, right, bottom = info["Monitor"]
                panel(left, top, right - left, thickness)
                panel(left, bottom - thickness, right - left, thickness)
                panel(left, top + thickness, thickness, bottom - top - 2 * thickness)
                panel(right - thickness, top + thickness, thickness, bottom - top - 2 * thickness)
                left, top, right, _ = info["Work"]
                panel((left + right - width) // 2, top + 8, width, height, rounded=True)
            self.ready.set()
            while not self.stop.wait(0.05):
                gui.PumpWaitingMessages()
                if access.pause_file is not None and (
                    access.cancelled.is_set() or access.pause_file.exists()
                ):
                    break
        finally:
            for hwnd in self.windows:
                if gui.IsWindow(hwnd):
                    gui.DestroyWindow(hwnd)
            self.windows.clear()
            if registered:
                gui.UnregisterClass(key, instance)
            for obj in (font, brush, edge):
                if obj:
                    gui.DeleteObject(obj)
            self.ready.set()
