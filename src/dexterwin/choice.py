# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit per-call desktop selection. Require a local prompt before main access."""

import asyncio
import threading
import time

import win32ts
from mcp_types import CallToolResult, Tool

from . import access, automation
from .child import Router, failure
from .model_server import BASE, exclusive
from .notice import Notice

APPROVAL_MINUTES = 30

DESCRIPTION = (
    "Defaults to child. Only if the user requests the main desktop, first call status "
    "with desktop=main for local approval. Pass main on every subsequent main call. "
    "Call release_main when finished. Never switch to main because the child is unavailable."
)


def offer_choice(tools, default="child"):
    for tool in tools:
        tool.input_schema.setdefault("properties", {})["desktop"] = {
            "type": "string",
            "enum": ["child", "main"],
            "default": default,
            "description": DESCRIPTION
            if default == "child"
            else (
                "Main by default. Call status for Windows approval first. "
                "Pass desktop=child explicitly for the independent session. "
                "Call release_main after the task."
            ),
        }
    for tool in automation.tools():
        tool.input_schema.setdefault("properties", {})["desktop"] = {
            "type": "string",
            "enum": ["main"],
            "default": "main",
            "description": "Requires status(desktop='main') approval. Never routed to child.",
        }
        tools.append(tool)
    tools.append(
        Tool(
            name="release_main",
            description="End this session's main desktop approval immediately. Call after the task.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        )
    )
    return tools


def confirm(label):
    # Yes/No, warning icon, default No, 30 seconds. Only an explicit IDYES counts.
    return (
        win32ts.WTSSendMessage(
            None,
            win32ts.WTS_CURRENT_SESSION,
            "Windows Computer Use MCP",
            f"Allow {label} to see and control your MAIN desktop for {APPROVAL_MINUTES} minutes? "
            "Only approve a session you just requested.",
            0x124,
            30,
            True,
        )
        == 6
    )


class Choice(Router):
    def __init__(self, remote=False, default="child"):
        super().__init__(remote)
        self.default = default
        self.notice = Notice()
        self.backend = automation.Backend(session_notice=True)
        self.gate = threading.Lock()
        self.owner = None
        self.until = 0

    def expire(self, deadline):
        with self.gate:
            if self.until == deadline:
                from . import mcp_server as app

                app._views.clear()
                self.until = 0
                self.owner = None
                self.notice.hide()
                self.backend.close()

    def call(self, name, arguments, owner=None, stop=None):
        if not self.gate.acquire(False):
            return failure("Desktop busy")
        try:
            if name == "release_main":
                if arguments or (self.remote and not owner):
                    return failure("Invalid release request")
                if self.owner == owner:
                    from . import mcp_server as app

                    self.notice.hide()
                    self.backend.close()
                    self.until = 0
                    self.owner = None
                    app._views.clear()
                return CallToolResult.model_validate(
                    {"content": [{"type": "text", "text": "No main access for this session."}]}
                )
            args = dict(arguments)
            desktop = args.pop("desktop", self.default)
            if name in (automation.NAMES.keys() | automation.SMART) and desktop != "main":
                return failure("Desktop-wide automation requires explicit main access.")
            if desktop == "child":
                if owner == self.owner:
                    self.notice.hide()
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
                self.notice.hide()
                self.backend.close()
                self.owner = owner
                self.until = time.monotonic() + APPROVAL_MINUTES * 60
                expiry = threading.Timer(APPROVAL_MINUTES * 60, self.expire, args=(self.until,))
                expiry.daemon = True
                expiry.start()
                app._views.clear()

            def valid():
                return connected() and time.monotonic() < self.until

            access.main_guard = valid
            try:
                access.check()
                self.notice.markers = None
                if name == "ui_control" and args.get("release") is True:
                    self.notice.hide()
                elif name not in ("status", "warmup", "close", "ui_control"):
                    self.notice.show()
                if name in (automation.NAMES.keys() | automation.SMART):
                    if not automation.available():
                        return failure("Install the CursorTouch integration first.")
                    with exclusive(BASE / "desktop.lock"):
                        if automation.sensitive(name, args):
                            label = "remote client " + owner[0] if self.remote else "local MCP"
                            if not automation.approve_operation(label, name, args):
                                self.notice.hide()
                                return failure("System operation declined or timed out.")
                        access.check()
                        if name in automation.SMART:
                            from .sequence import execute

                            result = execute(name, args, self.backend, self.notice)
                            access.check()
                            if result.is_error:
                                self.notice.hide()
                            return result
                        result = self.backend.call(name, args)
                        if name not in (
                            "ui_snapshot",
                            "ui_screenshot",
                            "ui_control",
                            "ui_displays",
                            "ui_wait",
                            "ui_wait_for",
                        ):
                            app._views.clear()
                else:
                    result = asyncio.run(app.mcp.direct(name, args))
                access.check()
                if getattr(result, "is_error", False):
                    self.notice.hide()
                return result
            finally:
                access.main_guard = None
        except Exception:
            self.notice.hide()
            return failure("Main request failed. Check approval and inspect before continuing.")
        finally:
            self.gate.release()
