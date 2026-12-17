# SPDX-License-Identifier: AGPL-3.0-only
import json
import sys
import unittest
from unittest.mock import Mock, patch

if sys.platform != "win32":
    raise unittest.SkipTest("Windows desktop only")

from PIL import Image
from dexterwin import automation, sequence, winapi
from dexterwin import mcp_server as app
from dexterwin.frames import Views


def reply(text):
    return Mock(is_error=False, content=[Mock(text=text)])


class SequenceTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(sequence.ocr, "recognize", return_value=[]))
        self.enterContext(
            patch.object(app.capture.Grabber, "grab", return_value=Image.new("RGB", (500, 300)))
        )
        self.backend = Mock()
        self.notice = Mock()
        self.w = winapi.Window(42, "demo", "chrome.exe", (0, 0, 500, 300))
        self.enterContext(patch.object(sequence, "foreground", return_value=self.w))
        self.enterContext(patch.object(winapi, "buttons_down", return_value=(False, False)))
        self.cursor = self.enterContext(patch.object(winapi, "cursor_pos", return_value=(40, 70)))
        self.focus = self.enterContext(patch.object(winapi, "check_focus"))
        self.enterContext(patch.object(winapi, "check_target"))
        self.enterContext(patch.object(winapi, "visible_rect", return_value=self.w.rect))
        self.run_input = self.enterContext(patch.object(app, "_run"))
        self.match = reply(json.dumps({"Send": {"x": 40, "y": 70, "source": "dom"}}))
        self.click = {"op": "click", "target": "Send"}
        self.keys = {"op": "keys", "keys": ["ctrl", "s"]}

    def plan(self, *steps, **kw):
        return sequence.execute(
            "ui_sequence", dict(window="42", steps=list(steps), **kw), self.backend, self.notice
        )

    def test_native(self):
        self.backend.call.side_effect = [self.match, self.match, self.match, reply("invoked")]
        result = self.plan(
            {"op": "wait", "target": "Send"}, self.click, {"op": "type", "text": "ok"}, self.keys
        )
        self.assertFalse(result.is_error)
        self.assertEqual(self.run_input.call_count, 2)
        self.assertEqual(self.backend.call.call_count, 4)
        self.assertTrue(self.backend.call.call_args_list[0].args[1]["browser"])

    def test_ambiguous_never_retries(self):
        self.backend.call.return_value = reply('{"Send":{"ambiguous":true}}')
        result = self.plan(dict(self.click, desktop_point=[40, 70]), self.keys)
        self.assertTrue(result.is_error)
        self.backend.call.assert_called_once()
        self.run_input.assert_not_called()

    def test_uncertain_never_retries(self):
        self.backend.call.side_effect = [self.match, self.match, TimeoutError()]
        self.assertTrue(self.plan(dict(self.click, desktop_point=[40, 70])).is_error)
        self.assertEqual(self.backend.call.call_count, 3)

    def test_missing_and_point(self):
        self.backend.call.side_effect = [reply("{}"), reply("{}"), reply("clicked")]
        self.assertTrue(self.plan(self.click).is_error)
        self.assertFalse(self.plan(dict(self.click, desktop_point=[40, 70])).is_error)
        self.backend.call.assert_called_with("ui_click", {"loc": [40, 70]})

    def test_stop_on_movement(self):
        self.cursor.side_effect = [(40, 70), (40, 70), (40, 70), (70, 100)]
        self.backend.call.return_value = self.match
        self.assertTrue(self.plan(self.click, self.keys).is_error)
        self.run_input.assert_not_called()

    def test_no_nested_privileged_tools(self):
        self.assertTrue(automation.sensitive("ui_sequence", {"launch": "notepad"}))
        for step in (
            {"op": "system_powershell"},
            dict(self.click, save_path="bad"),
            dict(self.click, fallback="dexter", desktop_point=[1, 2]),
        ):
            self.assertTrue(self.plan(self.keys, step).is_error)
        self.backend.call.assert_not_called()
        self.run_input.assert_not_called()

    def test_fallback_final_only(self):
        click = dict(self.click, fallback="dexter")
        self.backend.call.return_value = reply("{}")
        with (
            patch.object(app, "_server"),
            patch.object(app, "_gesture", return_value=["released ok"]) as gesture,
        ):
            self.assertTrue(self.plan(click, self.keys).is_error)
            self.assertFalse(self.plan(click).is_error)
            gesture.assert_called_once()

    def test_preview(self):
        self.backend.call.return_value = self.match
        with patch.object(app.capture.Grabber, "grab", return_value=Image.new("RGB", (500, 300))):
            result = sequence.execute(
                "ui_preview", dict(window="42", targets=["Send"]), self.backend, self.notice
            )
        self.assertFalse(result.is_error)
        self.assertEqual(result.content[1].type, "image")
        self.notice.preview.assert_called_once_with(42, [(1, (40, 70))])
        self.backend.call.assert_called_once()

    def test_frames(self):
        v = Views()
        img = Image.new("RGB", (400, 200))
        _, tag = v.compare("a", img, None)
        token = tag.split("=")[1]
        self.assertIsNone(v.compare("a", img, token)[0])
        img.putpixel((200, 100), (255, 255, 255))
        patch_img, note = v.compare("a", img, token)
        self.assertEqual(patch_img.size, (65, 65))
        self.assertIn("(168,68)", note)
        self.assertEqual(v.compare("b", img, token)[0].size, img.size)
        v.clear()
        self.assertIsNone(v.baseline)

    def test_patch_keeps_full_coordinates(self):
        image = Image.new("RGB", (500, 300))
        with patch.object(app.capture.Grabber, "grab", return_value=image):
            text, _ = app._shot(self.w, "full")
            token = text.split("frame=")[1]
            self.assertEqual(len(app._shot(self.w, "second", since=token)), 1)
            image.putpixel((200, 150), (255, 255, 255))
            result = self.plan(self.keys, capture=True, since=token)
            self.assertFalse(result.is_error)
            self.assertIn("Patch at", result.content[0].text)
            self.assertEqual(app._point(self.w, 450, 250), (450, 250))
        app._views.clear()

    def test_control_moved(self):
        for changed in (
            reply("{}"),
            reply('{"Send":{"x":43,"y":70,"source":"dom"}}'),
            reply('{"Send":{"x":40,"y":70,"source":"uia"}}'),
        ):
            self.backend.call.side_effect = [self.match, changed]
            self.assertTrue(self.plan(self.click, ocr=False).is_error)
        self.assertTrue(all(c.args[0] == "ResolveTarget" for c in self.backend.call.call_args_list))

    def test_ocr_stable(self):
        self.backend.call.side_effect = [reply("{}"), reply("{}"), reply("clicked")]
        rows = [{"words": [dict(text="SEND", x=30, y=60, w=20, h=20)]}]
        with (
            patch.object(sequence.ocr, "recognize", return_value=rows) as ocr,
            patch.object(sequence, "verify_pixels") as verify,
        ):
            self.assertFalse(self.plan(self.click).is_error)
            self.assertEqual(ocr.call_count, 2)
            verify.assert_called_once()
            self.backend.call.assert_called_with("ui_click", {"loc": [40, 70]})

    def test_ocr_duplicate_or_stale(self):
        self.backend.call.return_value = reply("{}")
        rows = [{"words": [dict(text="Send", x=30, y=60, w=20, h=20)]}]
        with patch.object(sequence.ocr, "recognize", return_value=rows * 2):
            self.assertTrue(self.plan(self.click).is_error)
        with patch.object(sequence.ocr, "recognize", return_value=rows):
            self.assertTrue(self.plan(self.click).is_error)  # Mock returns full frame even for ROI.
        self.assertTrue(all(c.args[0] == "ResolveTarget" for c in self.backend.call.call_args_list))

    def test_no_background_fallback(self):
        from dexterwin import background

        with (
            patch.object(winapi, "list_windows", return_value=[self.w]),
            patch.object(background.win32process, "GetWindowThreadProcessId", return_value=(5, 6)),
            patch.object(background, "call_worker", side_effect=TimeoutError()) as worker,
            patch.object(winapi, "bring_to_front") as focus,
            patch.object(winapi, "move_to") as move,
        ):
            for op in ["keys", "type", "launch", "click", "invoke"]:
                result = sequence.execute(
                    "ui_background",
                    dict(window="42", op=op, target="Send"),
                    self.backend,
                    self.notice,
                )
                self.assertTrue(result.is_error)
            worker.assert_called_once()
            self.backend.call.assert_not_called()
            self.run_input.assert_not_called()
            move.assert_not_called()
            focus.assert_not_called()
