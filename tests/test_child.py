# SPDX-License-Identifier: AGPL-3.0-only
import sys
import unittest
from unittest.mock import Mock, patch

if sys.platform != "win32":
    raise unittest.SkipTest("Windows desktop only")

from dexterwin import access, child, mcp_server, winapi


class Child(unittest.TestCase):
    def setUp(self):
        self.router = child.Router()
        self.addCleanup(self.router.close)
        self.enterContext(patch.object(access, "unlocked", return_value=True))

    def test_missing_session_never_launches(self):
        with (
            patch.object(child, "target", return_value=None),
            patch.object(child, "launch") as start,
        ):
            self.assertTrue(self.router.call("windows", {}).is_error)
            start.assert_not_called()

    def test_no_console_or_disconnected_session(self):
        with patch.object(child.c.windll.kernel32, "WTSGetActiveConsoleSessionId", return_value=7):
            with patch.object(child.win32ts, "WTSQuerySessionInformation", return_value=4):
                for sid in (0, 7, 8, 0xFFFFFFFF):
                    self.assertFalse(child.active(sid))

    def test_disconnect_interrupts_without_replay(self):
        pipe = Mock()
        pipe.poll.return_value = False
        with (
            patch.object(child, "target", side_effect=[2, 2, None]),
            patch.object(child, "launch", return_value=pipe) as start,
        ):
            self.assertTrue(self.router.call("click", {}).is_error)
        pipe.send_bytes.assert_called_once()
        pipe.close.assert_called_once()
        start.assert_called_once()

    def test_busy_rejects_input(self):
        with self.router.lock:
            self.assertTrue(self.router.call("click", {}).is_error)

    def test_process_filter(self):
        import win32process

        w = winapi.Window(42, "Demo", "taskmgr.exe", (1, 1, 100, 100))
        self.assertTrue(access.allowed(w))
        with patch.object(access, "child_id", 2):
            self.assertFalse(access.allowed(w))
            w = winapi.Window(42, "Demo", "demo.exe", (1, 1, 100, 100))
            with patch.object(win32process, "GetWindowThreadProcessId", return_value=(1, 10)):
                with patch.object(child.win32ts, "ProcessIdToSessionId", side_effect=[1, 2]):
                    self.assertFalse(access.allowed(w))
                    self.assertTrue(access.allowed(w))

    def test_worker_stops_on_lost_connection(self):
        with (
            patch.object(access, "child_id", 2),
            patch.object(access, "child_connected", return_value=False),
        ):
            with self.assertRaises(RuntimeError):
                access.check()

    def test_system_keys(self):
        with (
            patch.object(access, "child_id", 2),
            patch.object(mcp_server, "_bounds"),
            patch.object(winapi, "cursor_pos"),
            patch.object(winapi, "press_keys") as send,
        ):
            for keys in (["win", "r"], ["CTRL", "Shift", "Escape"]):
                with self.assertRaises(ValueError):
                    mcp_server._run(None, [mcp_server.Step(op="press_keys", keys=keys)])
            send.assert_not_called()


class DesktopChoice(unittest.TestCase):
    def setUp(self):
        from dexterwin import choice

        self.route = choice.Choice(remote=True)
        self.route.notice = Mock()
        self.client = ("alice", "a" * 32)
        self.main = {"desktop": "main"}
        self.enterContext(patch.object(access, "unlocked", return_value=True))
        self.enterContext(patch.object(access, "pause_file", Mock()))
        access.pause_file.exists.return_value = False
        self.confirm = choice.confirm
        self.prompt = self.enterContext(patch.object(choice, "confirm", return_value=True))
        self.direct = self.enterContext(patch.object(mcp_server.mcp, "direct"))
        self.direct.return_value = "approved"

    def test_default_and_unavailable(self):
        with patch.object(child, "target", return_value=None):
            self.assertTrue(self.route.call("windows", {}, self.client).is_error)
        self.direct.assert_not_called()
        self.prompt.assert_not_called()

    def test_explicit_and_scoped(self):
        self.assertTrue(self.route.call("click", self.main, self.client).is_error)
        self.prompt.assert_not_called()
        self.assertEqual(self.route.call("status", self.main, self.client), "approved")
        self.assertEqual(self.route.call("windows", self.main, self.client), "approved")
        for other in (("bob", self.client[1]), ("alice", "b" * 32)):
            self.assertTrue(self.route.call("windows", self.main, other).is_error)
        self.route.until = 0
        self.assertTrue(self.route.call("click", self.main, self.client).is_error)
        self.assertEqual(self.direct.call_count, 2)
        self.prompt.assert_called_once()
        self.assertIsNone(access.main_guard)

    def test_declined(self):
        self.prompt.return_value = False
        self.assertTrue(self.route.call("status", self.main, self.client).is_error)
        self.assertTrue(self.route.call("windows", self.main, self.client).is_error)
        self.direct.assert_not_called()

    def test_timeout_defaults_to_no(self):
        confirm = self.confirm

        with patch.object(child.win32ts, "WTSSendMessage", side_effect=[32000, 7, 6]):
            self.assertFalse(confirm("test"))
            self.assertFalse(confirm("test"))
            self.assertTrue(confirm("test"))

    def test_fixed_deadline_and_release(self):
        with patch("dexterwin.choice.time.monotonic", return_value=100) as clock:
            self.route.call("status", self.main, self.client)
            self.assertEqual(self.route.until, 1900)
            clock.return_value = 1899
            self.assertEqual(self.route.call("windows", self.main, self.client), "approved")
            clock.return_value = 1900
            self.assertTrue(self.route.call("windows", self.main, self.client).is_error)

    def test_only_owner_can_release(self):
        self.route.call("status", self.main, self.client)
        self.route.call("release_main", {}, ("alice", "b" * 32))
        self.assertEqual(self.route.call("windows", self.main, self.client), "approved")
        with patch.object(access, "unlocked", return_value=False):
            self.assertFalse(self.route.call("release_main", {}, self.client).is_error)
        self.assertTrue(self.route.call("windows", self.main, self.client).is_error)
        self.prompt.assert_called_once()
