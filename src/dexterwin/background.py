# SPDX-License-Identifier: AGPL-3.0-only
"""Coordinate a target-scoped UIA operation with the per-session approval guard."""

import json
from pathlib import Path
import queue
import subprocess
import threading
import time
from typing import Literal

from pydantic import Field
import win32process

from . import access, automation, winapi
from .child import failure
from .sequence import Name, Strict, output


class Background(Strict):
    window: str = Field(pattern=r"^[1-9][0-9]{0,19}$")
    op: Literal["inspect", "invoke", "set_value"]
    target: Name | None = None
    value: str | None = Field(default=None, max_length=4000)


def execute(args):
    from . import mcp_server as app

    try:
        request = Background.model_validate(args)
        if (request.op == "inspect") != (request.target is None) or (request.op == "set_value") != (
            request.value is not None
        ):
            return failure(
                "Inspect takes only a window. Supply target for invoke and target plus value for set_value."
            )
        access.check()
        w = next(
            w for w in winapi.list_windows() if str(w.hwnd) == request.window and access.allowed(w)
        )
        pid = win32process.GetWindowThreadProcessId(w.hwnd)[1]
        focus = winapi.user32.GetForegroundWindow()
        if request.op != "inspect":
            app._views.clear()
        result = call_worker(
            dict(hwnd=w.hwnd, pid=pid, op=request.op, target=request.target, value=request.value)
        )
        if focus != winapi.user32.GetForegroundWindow():
            result["warning"] = "Foreground changed. Check the target before continuing."
        return output(json.dumps(result, ensure_ascii=False))
    except Exception:
        return failure(
            "Background operation unsupported, interrupted or uncertain. Inspect before continuing. No foreground fallback."
        )


def call_worker(request):
    access.check()
    end = time.monotonic() + 15
    with subprocess.Popen(
        [str(automation.PYTHON), "-I", str(Path(__file__).with_name("background_worker.py"))],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as proc:
        lines = queue.Queue()

        def receive():
            try:
                for line in proc.stdout:
                    lines.put(line)
            finally:
                lines.put(None)

        threading.Thread(target=receive, daemon=True).start()
        try:
            proc.stdin.write(json.dumps(request).encode() + b"\n")
            proc.stdin.flush()
            granted = False
            while time.monotonic() < end:
                access.check()
                try:
                    line = lines.get(timeout=0.05)
                except queue.Empty:
                    continue
                if not line:
                    break
                if line.strip() == b"ready" and not granted and request["op"] != "inspect":
                    access.check()
                    granted = True
                    proc.stdin.write(b"go\n")
                    proc.stdin.flush()
                    continue
                if granted or request["op"] == "inspect":
                    return json.loads(line)
                break
            raise RuntimeError("Worker unavailable")
        finally:
            if proc.poll() is None:
                proc.kill()
