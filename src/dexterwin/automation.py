# SPDX-License-Identifier: AGPL-3.0-only
"""Session-local stdio client for the pinned MIT-licensed CursorTouch backend."""

import json
import os
import queue
import subprocess
import sys
from pathlib import Path
import threading
import time

from mcp_types import CallToolResult, Tool
from . import access
from .model_server import BASE

ROOT = BASE / "cursortouch-b4733e6"
PYTHON = ROOT / ".venv/Scripts/python.exe"
CATALOG = ROOT / "approved-tools.json"
CONFIG = ROOT / "integrated.toml"
LIMIT = 15 * 1024 * 1024

# Never auto-export new upstream tools. Desktop and image coordinates are distinct.
NAMES = {
    "ui_snapshot": "Snapshot",
    "ui_screenshot": "Screenshot",
    "ui_wait_for": "WaitFor",
    "ui_wait": "Wait",
    "ui_click": "Click",
    "ui_type": "Type",
    "ui_scroll": "Scroll",
    "ui_move": "Move",
    "ui_shortcut": "Shortcut",
    "ui_multi_select": "MultiSelect",
    "ui_multi_edit": "MultiEdit",
    "ui_displays": "DisplayInventory",
    "ui_control": "ControlStatus",
    "ui_scrape": "Scrape",
    "ui_app": "App",
    "ui_clipboard": "Clipboard",
    "ui_notification": "Notification",
    "system_files": "FileSystem",
    "system_registry": "Registry",
    "system_process": "Process",
    "system_powershell": "PowerShell",
}
SYSTEM = frozenset(name for name in NAMES if name.startswith("system_")) | {
    "ui_clipboard",
    "ui_notification",
}


SMART = {"ui_sequence", "ui_preview", "ui_background"}


def sensitive(name, args):
    return (
        name in SYSTEM
        or (name == "ui_sequence" and args.get("launch") is not None)
        or args.get("save_path") is not None
        or (name == "ui_app" and args.get("mode") not in ("resize", "switch"))
    )


def available():
    return PYTHON.is_file() and CONFIG.is_file() and CATALOG.is_file()


def tools():
    if not available():
        return []
    entries = json.loads(CATALOG.read_text(encoding="utf-8"))
    by_name = {item["name"]: item for item in entries}
    result = []
    for alias, original in NAMES.items():
        spec = by_name[original]
        description = spec["description"]
        if alias == "ui_control":
            description = "Read upstream AI input ownership and takeover status. Input is released after each action. Use release_main to end the Windows approval."
        if alias == "ui_scrape":
            description = "Extract text from a public URL or the active browser with use_dom=true. Returns raw content for the calling agent."
        if original in ("Click", "Type", "Move", "Scroll", "MultiEdit", "MultiSelect"):
            description += " Use desktop coordinates or numeric IDs from ui_snapshot only."
        if alias == "ui_app":
            description += " Launching applications requires one-time approval."
        if alias in SYSTEM:
            description += " Requires separate Windows approval for each call."
        result.append(
            Tool(
                name=alias,
                description="Main only. " + description,
                input_schema=spec["inputSchema"],
            )
        )
    from .sequence import catalog

    return result + catalog()


def _read(stream, inbox):
    try:
        while raw := stream.readline(LIMIT + 1):
            if len(raw) > LIMIT:
                return
            message = json.loads(raw)
            if "id" in message:
                inbox.put(message)
    except (OSError, ValueError):
        pass
    finally:
        inbox.put(None)


class Backend:
    """One warm subprocess per approved owner. No TCP listener and no replay."""

    def __init__(self, session_notice=False):
        self.session_notice = session_notice
        self.proc = None
        self.seq = 0

    def close(self, interrupt=False):
        proc, self.proc = self.proc, None
        if proc is None:
            return
        try:
            if interrupt:
                proc.kill()
            proc.stdin.close()
            proc.wait(timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()
        finally:
            proc.stdout.close()

    def _send(self, msg):
        self.proc.stdin.write(json.dumps(msg, allow_nan=False).encode() + b"\n")
        self.proc.stdin.flush()

    def rpc(self, method, params, timeout=120):
        access.check()
        self.seq += 1
        self._send(dict(jsonrpc="2.0", id=self.seq, method=method, params=params))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            access.check()
            try:
                reply = self.inbox.get(timeout=0.05)
            except queue.Empty:
                continue
            if reply is None:
                raise RuntimeError("Backend disconnected")
            if "method" in reply:
                self._send(
                    {
                        "jsonrpc": "2.0",
                        "id": reply["id"],
                        "error": {"code": -32601, "message": "Client capability unavailable"},
                    }
                )
            elif reply.get("id") == self.seq:
                access.check()
                return reply["result"]
        raise TimeoutError("Automation timed out")

    def start(self):
        if self.proc is not None:
            return
        access.check()
        self.inbox = queue.SimpleQueue()
        env = dict(
            os.environ,
            ANONYMIZED_TELEMETRY="false",
            WINDOWS_MCP_WATCHDOG="false",
            FASTMCP_SHOW_SERVER_BANNER="false",
            NO_COLOR="1",
        )
        entry = ["-m", "windows_mcp"]
        if self.session_notice:
            env["WINDOWS_MCP_DISABLE_FLASH"] = "1"
            entry = [str(Path(__file__).with_name("overlay_backend.py"))]
        self.proc = subprocess.Popen(
            [
                str(PYTHON),
                "-I",
                *entry,
                "serve",
                "--transport",
                "stdio",
                "--config",
                str(CONFIG),
                "--control",
                "--language",
                "en",
            ],
            cwd=ROOT,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        threading.Thread(target=_read, args=(self.proc.stdout, self.inbox), daemon=True).start()
        self.rpc(
            "initialize",
            dict(
                protocolVersion="2025-11-25",
                capabilities={},
                clientInfo=dict(name="windows-computer-use", version="1.2"),
            ),
            35,
        )
        self._send(dict(jsonrpc="2.0", method="notifications/initialized"))

    def call(self, alias, args):
        original = alias if alias in ("ResolveTarget", "InvokeTarget") else NAMES[alias]
        try:
            self.start()
            result = self.rpc("tools/call", {"name": original, "arguments": args})
            # Never keep physical input suppressed between agent turns.
            if original != "ControlStatus":
                released = self.rpc(
                    "tools/call", {"name": "ControlStatus", "arguments": {"release": True}}, 3
                )
                if released.get("isError"):
                    raise RuntimeError("Could not release input")
            return CallToolResult.model_validate(result)
        except BaseException:
            self.close(interrupt=True)
            raise


def prepare():
    if not CONFIG.exists():
        CONFIG.write_text(
            '[control]\npolicy = "relaxed"\nidle_timeout_seconds = 2.0\nconsent_countdown_seconds = 0\n'
        )
    backend = Backend()
    try:
        backend.start()
        specs = backend.rpc("tools/list", {})["tools"]
        if not set(NAMES.values()).issubset({t["name"] for t in specs}):
            raise RuntimeError("Incomplete CursorTouch tool catalog")
        tmp = CATALOG.with_suffix(".tmp")
        tmp.write_text(json.dumps(specs), encoding="utf-8")
        tmp.replace(CATALOG)
        print(f"Installed {len(tools())} Windows automation tools")
    finally:
        backend.close()


def approve_operation(label, name, args):
    # No operation data on the command line, in logs, or on disk.
    access.check()
    payload = json.dumps([label, name, args], allow_nan=False).encode()
    with subprocess.Popen(
        [str(Path(sys.executable).with_name("python.exe")), "-I", "-m", "dexterwin.approval"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as dialog:
        try:
            dialog.stdin.write(payload)
            dialog.stdin.close()
            end = time.monotonic() + 65
            while dialog.poll() is None and time.monotonic() < end:
                access.check()
                time.sleep(0.1)
            access.check()
            return dialog.returncode == 0 and dialog.stdout.read().strip() == b"approved"
        finally:
            if dialog.poll() is None:
                dialog.kill()


if __name__ == "__main__":
    prepare()
