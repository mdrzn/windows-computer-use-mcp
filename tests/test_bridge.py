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
