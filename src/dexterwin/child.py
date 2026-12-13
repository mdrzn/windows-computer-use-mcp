# SPDX-License-Identifier: AGPL-3.0-only
"""Route tools to a limited, interactive worker in the current user's Windows child."""

import asyncio
import ctypes as c
import json
import os
import secrets
import sys
import threading
import time
from multiprocessing.connection import Client, Listener
from pathlib import Path

import pythoncom
import win32api
import win32com.client
import win32ts
from mcp_types import CallToolResult

from . import access
from .model_server import BASE

UNAVAILABLE = "Child desktop unavailable. Open the viewer and sign in locally."
INTERRUPTED = "Child interrupted. Inspect the window before another action."


def active(sid):
    try:
        return (
            0 < sid < 0xFFFFFFFF
            and sid != c.windll.kernel32.WTSGetActiveConsoleSessionId()
            and win32ts.WTSQuerySessionInformation(None, sid, win32ts.WTSConnectState)
            == win32ts.WTSActive
        )
    except win32api.error:
        return False


def target():
    sid = c.c_ulong()
    if (
        c.windll.wtsapi32.WTSGetChildSessionId(c.byref(sid))
        and sid.value != win32ts.ProcessIdToSessionId(os.getpid())
        and active(sid.value)
    ):
        return sid.value
    return None


def pipe(nonce):
    return r"\\.\pipe\windows-mcp-" + nonce


def launch(sid, remote):
    pythoncom.CoInitialize()
    try:
        return _launch(sid, remote)
    finally:
        pythoncom.CoUninitialize()


def _launch(sid, remote):
    # The task contains only routing metadata. Exchange a one-use key in LocalAppData.
    nonce = secrets.token_hex(16)
    key = secrets.token_bytes(32)
    ticket = BASE / nonce
    python = Path(sys.executable).with_name("pythonw.exe")
    if not python.is_file():
        raise RuntimeError("Install Windows Python with pythonw.exe")
    service = win32com.client.Dispatch("Schedule.Service")
    service.Connect()
    folder = service.GetFolder("\\")
    task = service.NewTask(0)
    task.Principal.UserId = win32api.GetUserNameEx(2)
    task.Principal.LogonType = 3  # TASK_LOGON_INTERACTIVE_TOKEN
    task.Principal.RunLevel = 0
    task.Settings.ExecutionTimeLimit = "PT0S"
    task.Settings.DisallowStartIfOnBatteries = False
    task.Settings.StopIfGoingOnBatteries = False
    action = task.Actions.Create(0)
    action.Path = str(python)
    action.Arguments = f"-I -m dexterwin.child {sid} {nonce} {int(remote)}"
    name = "WindowsMCP-" + nonce
    registered = folder.RegisterTaskDefinition(name, task, 2, task.Principal.UserId, None, 3)
    try:
        ticket.write_bytes(key)
        registered.RunEx(None, 4, sid, "")  # TASK_RUN_USE_SESSION_ID
        deadline = time.monotonic() + 15
        while ticket.exists():
            if time.monotonic() >= deadline or target() != sid:
                raise RuntimeError(UNAVAILABLE)
            time.sleep(0.05)
        return Client(pipe(nonce), family="AF_PIPE", authkey=key)
    finally:
        ticket.unlink(missing_ok=True)
        folder.DeleteTask(name, 0)


def failure(message):
    return CallToolResult.model_validate(
        {"isError": True, "content": [{"type": "text", "text": message}]}
    )


class Router:
    def __init__(self, remote=False):
        self.remote = remote
        self.lock = threading.Lock()
        self.sid = self.conn = None

    def close(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def call(self, name, arguments, owner=None, stop=None):
        if "desktop" in arguments:
            return failure("Use choose mode to select a desktop.")
        if not self.lock.acquire(False):
            return failure("Child busy. Inspect the window before another action.")
        try:
            sid = target()
            if sid is None or not access.unlocked():
                self.close()
                return failure(UNAVAILABLE)
            if self.conn is None or self.sid != sid or self.conn.poll():
                self.close()
                self.conn = launch(sid, self.remote)
                self.sid = sid

            def check():
                if (stop and stop.is_set()) or target() != sid or not access.unlocked():
                    raise RuntimeError(INTERRUPTED)
                access.check()

            check()
            self.conn.send_bytes(json.dumps([name, arguments, owner]).encode())
            while not self.conn.poll(0.1):
                check()
            result = CallToolResult.model_validate_json(self.conn.recv_bytes(16 << 20))
            check()
            return result
        except Exception:
            self.close()
            return failure(INTERRUPTED)
        finally:
            self.lock.release()

    async def local(self, name, arguments):
        stop = threading.Event()
        try:
            return await asyncio.to_thread(self.call, name, arguments, None, stop)
        finally:
            stop.set()


def worker(sid, nonce, remote):
    if win32ts.ProcessIdToSessionId(os.getpid()) != sid or not active(sid):
        return
    if len(nonce) != 32 or not all(ch in "0123456789abcdef" for ch in nonce):
        return
    from . import mcp_server as app

    ticket = BASE / nonce
    key = ticket.read_bytes()
    if len(key) != 32:
        return
    with Listener(pipe(nonce), family="AF_PIPE", authkey=key) as listener:
        timer = threading.Timer(20, os._exit, args=(1,))
        timer.start()
        ticket.unlink()
        conn = listener.accept()
        timer.cancel()

    access.child_id = sid
    if remote:
        access.pause_file = BASE / "remote" / "paused"
    owner = None
    with conn:
        while True:
            while not conn.poll(0.5):
                if not active(sid):
                    return
            try:
                name, args, client = json.loads(conn.recv_bytes(2 << 20))
            except (EOFError, OSError):
                return
            # A closed pipe during an action cancels input at the next guard.
            access.child_connected = lambda: active(sid) and not conn.poll()
            try:
                access.check()
                if name != "status" and client != owner:
                    app._views.clear()
                    owner = client
                result = asyncio.run(app.mcp.call_tool(name, args))
                access.check()
            except Exception:
                result = failure(INTERRUPTED)
            conn.send_bytes(result.model_dump_json(by_alias=True, exclude_none=True).encode())


if __name__ == "__main__":
    worker(int(sys.argv[1]), sys.argv[2], bool(int(sys.argv[3])))
