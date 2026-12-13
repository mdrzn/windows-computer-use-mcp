# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit per-call desktop selection. Require a local prompt before main access."""

import asyncio
import threading
import time

import win32ts

from . import access
from .child import Router, failure
from .model_server import BASE, exclusive

DESCRIPTION = (
    "Defaults to child. Only if the user requests the main desktop, first call status "
    "with desktop=main for local approval. Pass main on every subsequent main call. "
    "Never switch to main because the child is unavailable."
)


def offer_choice(tools):
    for tool in tools:
        tool.input_schema.setdefault("properties", {})["desktop"] = {
            "type": "string",
            "enum": ["child", "main"],
            "default": "child",
            "description": DESCRIPTION,
        }
    return tools


def confirm(label):
    # Yes/No, warning icon, default No, 30 seconds. Only an explicit IDYES counts.
    return (
        win32ts.WTSSendMessage(
            None,
            win32ts.WTS_CURRENT_SESSION,
            "Windows Computer Use MCP",
            f"Allow {label} to see and control your MAIN desktop for 10 minutes? "
            "Only approve a session you just requested.",
            0x124,
            30,
            True,
        )
        == 6
    )


class Choice(Router):
    def __init__(self, remote=False):
        super().__init__(remote)
        self.gate = threading.Lock()
        self.owner = None
        self.until = 0

    def call(self, name, arguments, owner=None, stop=None):
        if not self.gate.acquire(False):
            return failure("Desktop busy")
        try:
            args = dict(arguments)
            desktop = args.pop("desktop", "child")
            if desktop == "child":
                return super().call(name, args, owner, stop)
            if desktop != "main" or (self.remote and not owner):
                return failure("Invalid desktop or client")

            from . import mcp_server as app

            def connected():
                return (
                    not (stop and stop.is_set())
                    and access.unlocked()
                    and not (
                        self.remote and (access.cancelled.is_set() or access.pause_file.exists())
                    )
                )

            if not connected():
                return failure("Desktop unavailable")
            if self.owner != owner or self.until <= time.monotonic():
                if name != "status" or args:
                    return failure("Main needs local approval via status(desktop='main').")
                label = "remote client " + owner[0] if self.remote else "this local MCP client"
                with exclusive(BASE / "desktop.lock"):
                    if not connected():
                        return failure("Desktop unavailable")
                    if not confirm(label) or not connected():
                        return failure("Main access declined or timed out. Stay on child.")
                self.owner = owner
                self.until = time.monotonic() + 600
                app._views.clear()

            def valid():
                return connected() and time.monotonic() < self.until

            access.main_guard = valid
            try:
                access.check()
                result = asyncio.run(app.mcp.direct(name, args))
                access.check()
                return result
            finally:
                access.main_guard = None
        except Exception:
            return failure("Main request failed. Check approval and inspect before continuing.")
        finally:
            self.gate.release()
