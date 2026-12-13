# SPDX-License-Identifier: AGPL-3.0-only
import sys
import unittest
from unittest.mock import MagicMock, patch

if sys.platform != "win32":
    raise unittest.SkipTest("Windows desktop only")

from PIL import Image

from dexterwin import capture, winapi
from dexterwin import mcp_server as m
from dexterwin.model_server import BASE, exclusive
from dexterwin.session import Client


class Desktop(unittest.TestCase):
    def setUp(self):
        self.w = winapi.Window(42, "demo", "demo.exe", (10, 20, 410, 220))
        stub = patch.object(m, "winapi", autospec=True)
        self.api = stub.start()
        self.addCleanup(stub.stop)
        self.api.visible_rect.return_value = self.w.rect
        self.api.cursor_pos.return_value = (50, 60)
        self.api.buttons_down.return_value = (False, False)
        self.api.list_windows.return_value = [self.w]
        m._views.clear()
        grab = patch.object(capture.Grabber, "grab", return_value=Image.new("RGB", (200, 100)))
        grab.start()
        self.addCleanup(grab.stop)

    def test_crop_and_move(self):
        m._shot(self.w, "test", (5, 6, 200, 100))
        self.assertEqual(m._point(self.w, 7, 9), (22, 35))
        self.api.visible_rect.return_value = (110, 120, 510, 320)
        self.assertEqual(m._point(self.w, 7, 9), (122, 135))
        for x in (-1, 200):
            with self.assertRaises(ValueError):
                m._point(self.w, x, 0)
        self.api.visible_rect.return_value = (110, 120, 511, 320)
        with self.assertRaises(ValueError):
            m._point(self.w, 7, 9)

    def test_preflight(self):
        m._shot(self.w, "test")
        with self.assertRaises(ValueError):
            m._run(self.w, [m.Step(op="click", x=20, y=20), m.Step(op="scroll", x=1, y=1)])
        self.api.button.assert_not_called()

    def test_takeover(self):
        m._shot(self.w, "test")
        self.api.cursor_pos.side_effect = [(50, 60), (100, 70)]
        with self.assertRaises(RuntimeError):
            m._run(self.w, [m.Step(op="click", x=20, y=20)])
        self.api.move_to.assert_not_called()

    def test_drag_release(self):
        m._shot(self.w, "test")
        self.api.cursor_pos.side_effect = [(50, 60), (50, 60), (50, 60), (200, 180)]
        with self.assertRaises(RuntimeError):
            m._run(self.w, [m.Step(op="drag", x=20, y=20, end_x=30, end_y=30)])
        self.assertEqual(
            [x.args for x in self.api.button.call_args_list], [("left", True), ("left", False)]
        )

    def test_ambiguous(self):
        self.api.list_windows.return_value = [self.w, self.w]
        with self.assertRaises(ValueError):
            m._window("demo")

    def test_no_retry(self):
        with (
            patch.object(m._server, "ensure"),
            patch.object(m._server, "touch"),
            patch.object(Client, "pointer", side_effect=ConnectionError) as send,
        ):
            with self.assertRaises(ConnectionError):
                m.act("42", "Click demo")
            send.assert_called_once()

    def test_lock(self):
        with exclusive(BASE / "test.lock"):
            with self.assertRaises(RuntimeError), exclusive(BASE / "test.lock"):
                self.fail("Lock acquired twice")


class Capture(unittest.TestCase):
    @patch.object(capture.mss, "MSS")
    def test_recover(self, mss):
        one, two = MagicMock(), MagicMock()
        mss.side_effect = [one, two]
        one.grab.side_effect = capture.mss.ScreenShotError("BitBlt")
        shot = two.grab.return_value
        shot.raw = bytearray([10, 20, 30, 255])
        shot.size = (1, 1)
        with capture.Grabber() as grab:
            self.assertEqual(grab.grab((0, 0, 1, 1)).getpixel((0, 0)), (30, 20, 10))
        one.close.assert_called_once()
        two.close.assert_called_once()

    def test_crop_safety(self):
        c = Client()
        with (
            patch.object(c, "_send"),
            patch.object(c, "_wait") as reply,
            patch.object(winapi, "virtual_screen", return_value=(0, 0, 1000, 900)),
        ):
            reply.return_value.capture.x = -10
            reply.return_value.capture.y = 0
            reply.return_value.capture.w = 800
            reply.return_value.capture.h = 600
            with self.assertRaises(ValueError):
                c.set_view((0, 0, 800, 600))


class Lifecycle(unittest.TestCase):
    def test_external_worker_is_preserved(self):
        with (
            patch.object(m._server, "status", return_value={}),
            patch("pathlib.Path.touch") as touch,
        ):
            self.assertEqual(m._server.stop(), "No managed worker to stop.")
            touch.assert_not_called()

    def test_busy_worker_is_preserved(self):
        with (
            patch.object(m._server, "status", return_value={"phase": "busy"}),
            patch("pathlib.Path.touch") as touch,
        ):
            self.assertIn("in use", m._server.stop())
            touch.assert_not_called()

    def test_focus_loss_blocks_input(self):
        from dexterwin.session import Client

        client = Client()
        with (
            patch.object(winapi, "cursor_pos", return_value=(0, 0)),
            patch.object(client, "open"),
            patch.object(winapi, "check_focus", side_effect=RuntimeError),
            patch.object(winapi, "move_to") as move,
        ):
            with self.assertRaises(RuntimeError):
                client.pointer("Move", (0, 0, 800, 600), hwnd=42)
            move.assert_not_called()
