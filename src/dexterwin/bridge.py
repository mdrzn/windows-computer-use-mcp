# SPDX-License-Identifier: AGPL-3.0-only
"""Optional private desktop bridge. Run as the interactive Windows user only."""

import asyncio
import ipaddress
import json
import logging
import re
import ssl
import sys
import time

from . import access, automation, mcp_server as app
from .model_server import BASE, exclusive

ROOT = BASE / "remote"
LOG = logging.getLogger("dexterwin.bridge")
TOOLS = frozenset(
    "windows screenshot click double_click move drag scroll press_keys type_text act batch warmup status close".split()
)
READ_ONLY = frozenset(("status", "windows", "screenshot"))
MAX_BYTES = 128 * 1024


def address(value):
    ip = ipaddress.ip_address(value)
    if ip not in ipaddress.ip_network("100.64.0.0/10"):
        raise ValueError("Expected a Tailscale IPv4 address")
    return str(ip)


def tls(root, pins):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(root / "server.pem", root / "server.key")
    for pin in pins:
        context.load_verify_locations(cadata=pin)
    context.verify_mode = ssl.CERT_REQUIRED
    return context


def error(message):
    return {"isError": True, "content": [{"type": "text", "text": message}]}


class Bridge:
    def __init__(self, root, config):
        self.root = root
        desktop = config.get("desktop", "current")
        if desktop not in ("current", "child", "choose", "choose-main"):
            raise ValueError("Invalid desktop mode")
        self.desktop = desktop
        self.router = None
        if desktop == "child":
            from .child import Router

            self.router = Router(remote=True)
        elif desktop in ("choose", "choose-main"):
            from .choice import Choice

            self.router = Choice(
                remote=True, default="main" if desktop == "choose-main" else "child"
            )
        self.peer = address(config["peer"])
        self.host = address(config["host"])
        self.port = int(config["port"])
        self.system_clients = set()
        self.clients = {}
        for label, options in config["clients"].items():
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", label):
                raise ValueError("Invalid client label")
            pin = ssl.PEM_cert_to_DER_cert((root / "clients" / (label + ".pem")).read_text())
            if pin in self.clients:
                raise ValueError("Each account needs a unique certificate")
            allowed = TOOLS if options.get("read_only") is False else READ_ONLY
            if desktop in ("choose", "choose-main") and allowed == TOOLS:
                allowed = allowed | {"release_main"} | automation.NAMES.keys() | automation.SMART
                if options.get("allow_system") is True:
                    self.system_clients.add(pin)
            self.clients[pin] = (label, allowed)
        if not self.clients:
            raise ValueError("No trusted clients")
        self.busy = False
        self.owner = None
        access.pause_file = root / "paused"

    def disabled(self):
        return access.pause_file.exists() or not access.unlocked()

    async def dispatch(self, request, reader, client):
        label, allowed = self.clients[client]
        name = request.get("name")
        sid = request.get("session", "")
        args = request.get("arguments", {})
        if (
            name not in allowed
            or not isinstance(args, dict)
            or ("desktop" in args and self.desktop not in ("choose", "choose-main"))
            or (automation.sensitive(name, args) and client not in self.system_clients)
            or (
                args.get("desktop", "main" if self.desktop == "choose-main" else "child") == "main"
                and self.desktop in ("choose", "choose-main")
                and allowed == READ_ONLY
            )
            or not re.fullmatch("[0-9a-f]{32}", sid)
        ):
            return error("Remote tool or session not allowed")
        if self.busy:
            return error("Windows desktop busy. Inspect the window before another action.")
        if name == "release_main":
            # A paused or locked console must still accept revocation.
            result = self.router.call(name, args, (label, sid))
            return result.model_dump(by_alias=True, mode="json", exclude_none=True)
        if self.disabled():
            return error("Remote desktop paused or locked")
        self.busy = True
        access.cancelled.clear()
        if self.owner != (label, sid):
            app._views.clear()
            self.owner = (label, sid)
        started = time.monotonic()
        marker = self.root / "active"
        disconnect = None
        try:
            if name != "status":
                marker.touch()
            disconnect = asyncio.create_task(reader.read(1))
            task = asyncio.create_task(asyncio.to_thread(self.call, name, args))
            while not task.done():
                await asyncio.wait([task], timeout=0.1)
                if disconnect.done() or self.disabled():
                    access.cancelled.set()
                if (
                    name != "status"
                    and time.monotonic() - started > 2
                    and (not marker.exists() or time.time() - marker.stat().st_mtime > 1)
                ):
                    marker.touch()
            reply = await task
            if access.cancelled.is_set() or self.disabled():
                return error("Interrupted. Inspect the desktop before any further action.")
            return reply
        except Exception as exc:
            LOG.warning("Tool %s failed: %s", name, type(exc).__name__)
            return error("Remote call failed. Inspect the window before another action.")
        finally:
            self.busy = False
            if disconnect:
                disconnect.cancel()
            if name != "status":
                marker.touch()
            LOG.info("Client %s tool %s elapsed %.2f s", label, name, time.monotonic() - started)

    def call(self, name, args):
        access.check()
        if self.router is not None:
            result = self.router.call(name, args, self.owner)
            return result.model_dump(by_alias=True, mode="json", exclude_none=True)
        try:
            result = asyncio.run(app.mcp.call_tool(name, args))
        except Exception as exc:
            cause = exc.__cause__
            if isinstance(cause, (ValueError, RuntimeError)) and str(cause).startswith(
                (
                    "Window ",
                    "Target ",
                    "Call screenshot",
                    "Stopped by",
                    "Dexter is busy",
                    "Point is",
                    "Mouse button",
                    "Invalid coordinates",
                )
            ):
                return error(str(cause))
            raise
        return result.model_dump(by_alias=True, mode="json", exclude_none=True)

    async def handle(self, reader, writer):
        try:
            peer = writer.get_extra_info("peername")[0]
            cert = writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
            if peer != self.peer or cert not in self.clients:
                return
            raw = await asyncio.wait_for(reader.readline(), 5)
            if not raw.endswith(b"\n") or len(raw) > MAX_BYTES:
                return
            result = await self.dispatch(json.loads(raw), reader, cert)
            writer.write(json.dumps(result, ensure_ascii=False).encode() + b"\n")
            await asyncio.wait_for(writer.drain(), 15)
        except (ValueError, TypeError, AttributeError, OSError, TimeoutError):
            LOG.warning("Invalid or disconnected remote request")
        finally:
            writer.close()

    async def run(self):
        context = tls(self.root, self.clients)
        while True:
            try:
                async with await asyncio.start_server(
                    self.handle,
                    self.host,
                    self.port,
                    ssl=context,
                    ssl_handshake_timeout=5,
                    limit=MAX_BYTES,
                    backlog=8,
                ) as listener:
                    LOG.info("Private bridge ready")
                    await listener.serve_forever()
            except OSError:
                await asyncio.sleep(10)


async def catalog():
    return [
        t.model_dump(by_alias=True, mode="json", exclude_none=True)
        for t in await app.mcp.list_tools()
    ]


def main():
    if sys.argv[1:] in (["catalog"], ["catalog", "choose"], ["catalog", "choose-main"]):
        app.mcp.choice = len(sys.argv) == 3
        app.mcp.default_desktop = "main" if sys.argv[-1] == "choose-main" else "child"
        print(json.dumps(asyncio.run(catalog())))
        return
    with exclusive(ROOT / "bridge.lock"):
        config = json.loads((ROOT / "bridge.json").read_text(encoding="utf-8-sig"))
        asyncio.run(Bridge(ROOT, config).run())


if __name__ == "__main__":
    main()
