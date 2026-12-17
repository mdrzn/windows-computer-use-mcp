# SPDX-License-Identifier: AGPL-3.0-only
import sys
import unittest
from unittest.mock import Mock, patch

if sys.platform != "win32":
    raise unittest.SkipTest("Windows desktop only")

from dexterwin import access, automation, choice


class Integrated(unittest.TestCase):
    def setUp(self):
        self.route = choice.Choice(default="main")
        self.route.notice = Mock()
        self.enterContext(patch.object(access, "unlocked", return_value=True))
        self.prompt = self.enterContext(patch.object(choice, "confirm", return_value=True))
        self.confirm = self.enterContext(
            patch.object(automation, "approve_operation", return_value=False)
        )
        self.enterContext(patch.object(automation, "available", return_value=True))
        self.backend = self.route.backend = Mock()
        self.backend.call.return_value.is_error = False

    def test_denial_and_release(self):
        self.assertTrue(self.route.call("ui_snapshot", {}).is_error)
        self.prompt.assert_not_called()
        self.assertFalse(self.route.call("status", {}).is_error)
        self.route.call("ui_snapshot", {})
        self.backend.call.assert_called_once_with("ui_snapshot", {})
        self.confirm.assert_not_called()
        self.route.call("release_main", {})
        self.assertTrue(self.route.call("ui_snapshot", {}).is_error)
        self.assertIsNone(access.main_guard)

    def test_system_approval_each_time(self):
        self.route.call("status", {})
        for name in automation.SYSTEM:
            self.assertTrue(self.route.call(name, {}).is_error)
        self.backend.call.assert_not_called()
        self.confirm.side_effect = [True, False]
        self.route.call("system_process", {"mode": "list"})
        self.assertTrue(self.route.call("system_process", {"mode": "list"}).is_error)
        self.backend.call.assert_called_once_with("system_process", {"mode": "list"})

    def test_other_side_effects(self):
        self.route.call("status", {})
        for name, args in [
            ("ui_app", {}),
            ("ui_app", {"mode": "launch_executable"}),
            ("ui_snapshot", {"save_path": "file.png"}),
            ("ui_screenshot", {"save_path": "file.png"}),
        ]:
            self.assertTrue(self.route.call(name, args).is_error)
        self.assertEqual(self.confirm.call_count, 4)
        self.backend.call.assert_not_called()

    def test_explicit_child(self):
        with patch.object(choice.Router, "call", return_value="child") as worker:
            self.assertEqual(self.route.call("windows", {"desktop": "child"}), "child")
            for name in automation.NAMES:
                self.assertTrue(self.route.call(name, {"desktop": "child"}).is_error)
            worker.assert_called_once()
        self.prompt.assert_not_called()

    def test_control_handoff(self):
        b = automation.Backend()
        with patch.object(b, "start"), patch.object(b, "rpc", return_value={"content": []}) as rpc:
            b.call("ui_click", {"label": 7})
            self.assertEqual(rpc.call_count, 2)
            self.assertEqual(rpc.call_args_list[0].args[1]["name"], "Click")
            self.assertEqual(
                rpc.call_args.args[1], {"name": "ControlStatus", "arguments": {"release": True}}
            )

    def test_interrupt_never_replays(self):
        b = automation.Backend()
        with (
            patch.object(b, "start"),
            patch.object(b, "rpc", side_effect=TimeoutError) as rpc,
            patch.object(b, "close") as close,
        ):
            with self.assertRaises(TimeoutError):
                b.call("ui_type", {"text": "demo"})
            rpc.assert_called_once()
            close.assert_called_once_with(interrupt=True)

    def test_notice_lifetime(self):
        self.route.call("status", {})
        self.route.notice.show.assert_not_called()
        self.route.notice.hide.reset_mock()
        self.route.call("ui_wait", {"duration": 0.1})
        self.route.call("ui_snapshot", {})
        self.route.notice.show.assert_called()
        self.route.notice.hide.assert_not_called()
        self.route.call("release_main", {})
        self.route.notice.hide.assert_called_once()

    def test_notice_expiry_and_interrupt(self):
        self.route.call("status", {})
        self.route.notice.hide.reset_mock()
        self.route.expire(self.route.until - 1)
        self.route.notice.hide.assert_not_called()
        self.backend.call.side_effect = TimeoutError()
        self.assertTrue(self.route.call("ui_wait", {"duration": 1}).is_error)
        self.route.notice.hide.assert_called_once()
        self.route.expire(self.route.until)
        self.assertEqual(self.route.notice.hide.call_count, 2)

    def test_scoped_plan_and_preview(self):
        for tool in automation.SMART:
            self.assertTrue(self.route.call(tool, {}).is_error)
            self.assertTrue(self.route.call(tool, {"desktop": "child"}).is_error)
        self.route.call("status", {})
        self.assertTrue(self.route.call("ui_sequence", {"launch": "demo", "steps": []}).is_error)
        self.confirm.assert_called_once()
        self.backend.call.assert_not_called()
