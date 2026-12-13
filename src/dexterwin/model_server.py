# SPDX-License-Identifier: AGPL-3.0-only
"""Shared Windows launcher. The WSL worker owns idle shutdown, even if an MCP client exits."""

import contextlib
import json
import logging
import msvcrt
import os
import socket
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger("dexterwin.server")
HOST = os.getenv("DEXTER_HOST", "127.0.0.1")
PORT = int(os.getenv("DEXTER_PORT", "8765"))
IDLE_S = float(os.getenv("DEXTER_IDLE_S", "300"))
URL = f"ws://{HOST}:{PORT}/ws"
BASE = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "dexter-win"
ROOT = BASE / str(PORT)
ROOT.mkdir(parents=True, exist_ok=True)


@contextlib.contextmanager
def exclusive(path, wait=False):
    # Fail fast rather than queue a stale click behind another agent's action.
    with path.open("a+b") as lock:
        lock.seek(0)
        try:
            deadline = time.monotonic() + (160 if wait else 0)
            while True:
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.15)
        except OSError as exc:
            raise RuntimeError(
                "Dexter is busy in another call. Inspect the window before retrying."
            ) from exc
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def port_open(timeout=0.12):
    try:
        with socket.create_connection((HOST, PORT), timeout=timeout):
            return True
    except OSError:
        return False


class ModelServer:
    def __init__(self):
        self.proc = None
        self.error = None
        self.thread = None
        self.lock = threading.Lock()

    def status(self):
        try:
            state = json.loads((ROOT / "state.json").read_text())
        except (OSError, ValueError):
            state = {}
        if time.time() - state.get("timestamp", 0) > (
            180 if state.get("phase") == "loading" else 4
        ):
            state = {}
        return state

    def _launch(self):
        if HOST not in ("localhost", "127.0.0.1"):
            raise RuntimeError("External model server unavailable")
        cmd = os.getenv("DEXTER_WSL_CMD")
        args = ["wsl.exe", "-e", "bash", "-lc"]
        if cmd:
            args.append(cmd)
        else:
            args += [
                (
                    'cd ~/dexter/server && exec .venv/bin/python -P "$(wslpath -u "$1")" '
                    '"$(wslpath -u "$2")" "$3" "$4" "$5"'
                ),
                "dexter-win",
                str(Path(__file__).with_name("worker.py")),
                str(ROOT),
                str(PORT),
                str(IDLE_S),
                os.getenv("DEXTER_FAST_LOAD", "1"),
            ]
        with (ROOT / "startup.log").open("wb") as stream:
            self.proc = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

    def ensure(self, timeout=160):
        start = time.monotonic()
        if port_open():
            self.touch()
            return
        with exclusive(ROOT / "start.lock", wait=True):
            if not port_open():
                self._launch()
                while not port_open():
                    if self.proc.poll() is not None:
                        raise RuntimeError(f"WSL startup failed. See {ROOT / 'startup.log'}")
                    if time.monotonic() - start >= timeout:
                        raise TimeoutError("Dexter startup timed out")
                    time.sleep(0.15)
            self.touch()
        log.info("model ready in %.2fs", time.monotonic() - start)

    def warmup(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            self.error = None

            def prepare():
                try:
                    self.ensure()
                except Exception as exc:
                    self.error = str(exc)
                    log.exception("warmup failed")

            self.thread = threading.Thread(target=prepare, daemon=True)
            self.thread.start()

    def touch(self):
        (ROOT / "touch").touch()

    def stop(self):
        state = self.status()
        if state.get("phase") == "busy":
            return "Model in use. Try again after the gesture."
        if state.get("phase") not in ("ready", "loading"):
            return "No managed worker to stop."
        (ROOT / ("stop-" + state["token"])).touch()
        for _ in range(40):
            if self.status().get("phase") == "stopped":
                return "Model stopped."
            time.sleep(0.1)
        return "Shutdown requested. The worker waits for active clients."
