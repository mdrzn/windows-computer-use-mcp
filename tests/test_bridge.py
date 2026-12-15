# SPDX-License-Identifier: AGPL-3.0-only
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from dexterwin import access, bridge


class Remote(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.addCleanup(setattr, access, "pause_file", access.pause_file)
        self.addCleanup(access.cancelled.clear)
        with patch.object(bridge.ssl, "PEM_cert_to_DER_cert", return_value=b"pin"):
            (root / "clients").mkdir()
            (root / "clients" / "test.pem").touch()
            self.service = bridge.Bridge(
                root, dict(host="100.64.1.1", peer="100.64.1.2", port=8080, clients={"test": {}})
            )
        self.req = dict(name="windows", session="a" * 32)
        self.reader = asyncio.StreamReader()
        self.guard = patch.object(access, "unlocked", return_value=True)
        self.guard.start()
        self.addCleanup(self.guard.stop)

    def test_tailnet_only(self):
        for addr in ["0.0.0.0", "127.0.0.1", "192.168.1.1", "100.128.0.1"]:
            with self.assertRaises(ValueError):
                bridge.address(addr)

    async def test_blocked(self):
        with patch.object(self.service, "call") as call:
            for name in ("click", "type_text", "act", "unknown", "close"):
                reply = await self.service.dispatch(dict(self.req, name=name), self.reader, b"pin")
                self.assertTrue(reply["isError"])
            self.service.busy = True
            self.assertTrue((await self.service.dispatch(self.req, self.reader, b"pin"))["isError"])
            self.service.busy = False
            access.pause_file.touch()
            self.assertTrue((await self.service.dispatch(self.req, self.reader, b"pin"))["isError"])
            call.assert_not_called()

    async def test_status(self):
        reply = await self.service.dispatch(dict(self.req, name="status"), self.reader, b"pin")
        self.assertFalse(reply["isError"])
        self.assertFalse((self.service.root / "active").exists())

    async def test_interrupt(self):
        def slow(*args):
            access.cancelled.wait(1)
            return {"content": ["private"]}

        self.reader.feed_eof()
        with patch.object(self.service, "call", side_effect=slow):
            result = await self.service.dispatch(self.req, self.reader, b"pin")
            self.assertTrue(result["isError"])
            self.assertNotIn("private", str(result))
            self.assertFalse(self.service.busy)

    async def test_child_only(self):
        from dexterwin.child import failure

        self.service.router = unittest.mock.Mock()
        self.service.router.call.return_value = failure("Unavailable")
        with patch.object(bridge.app.mcp, "call_tool") as current:
            result = await self.service.dispatch(self.req, self.reader, b"pin")
            self.assertTrue(result["isError"])
            current.assert_not_called()
            self.service.router.call.assert_called_once_with("windows", {}, ("test", "a" * 32))

    def test_unknown_desktop(self):
        with self.assertRaises(ValueError):
            bridge.Bridge(self.service.root, {"desktop": "chlid"})

    async def test_stale_catalog_and_read_only(self):
        for mode, target in [("current", "child"), ("choose", "main")]:
            self.service.desktop = mode
            req = dict(self.req, name="status", arguments={"desktop": target})
            with patch.object(self.service, "call") as call:
                result = await self.service.dispatch(req, self.reader, b"pin")
                self.assertTrue(result["isError"])
                call.assert_not_called()

    async def test_main_permissions(self):
        self.service.desktop = "choose-main"
        with patch.object(self.service, "call") as call:
            for name in ("windows", "ui_snapshot", "system_files"):
                result = await self.service.dispatch(dict(self.req, name=name), self.reader, b"pin")
                self.assertTrue(result["isError"])
            self.service.clients[b"pin"] = ("test", {"system_files", "ui_app"})
            for name in ("system_files", "ui_app"):
                result = await self.service.dispatch(dict(self.req, name=name), self.reader, b"pin")
                self.assertTrue(result["isError"])
            call.assert_not_called()
            self.service.system_clients.add(b"pin")
            call.return_value = {"isError": False}
            result = await self.service.dispatch(
                dict(self.req, name="system_files"), self.reader, b"pin"
            )
            self.assertFalse(result["isError"])
            call.assert_called_once()
