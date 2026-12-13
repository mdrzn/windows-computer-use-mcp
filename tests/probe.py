# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the real model against a generated image. No desktop reads or input."""

import time
from unittest.mock import patch

from PIL import Image, ImageDraw

from dexterwin import capture, winapi
from dexterwin.model_server import ModelServer
from dexterwin.session import Client


def synthetic(self, rect):
    w, h = rect[2] - rect[0], rect[3] - rect[1]
    img = Image.new("RGB", (w, h), "#fafafa")
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((w // 2 - 100, h // 2 - 36, w // 2 + 100, h // 2 + 36), 8, "#1f64dc")
    draw.text((w // 2, h // 2), "Continue", fill="white", anchor="mm", font_size=22)
    return img


if __name__ == "__main__":
    server = ModelServer()
    start = time.monotonic()
    server.ensure()
    print("boot", round(time.monotonic() - start, 2), server.status().get("load_s"), flush=True)
    for _ in range(2):
        client = Client()
        mouse = [400, 300]

        def move(x, y, mouse=mouse):
            mouse[:] = [x, y]

        with (
            patch.object(capture.Grabber, "grab", synthetic),
            patch.object(winapi, "cursor_pos", lambda mouse=mouse: tuple(mouse)),
            patch.object(winapi, "move_to", move),
            patch.object(winapi, "button"),
            patch.object(winapi, "wheel"),
            patch.object(winapi, "virtual_screen", lambda: (0, 0, 1920, 1080)),
        ):
            try:
                result = client.pointer("Click Continue", (0, 0, 1440, 900), timeout_s=8)
                print(result, client.metrics, flush=True)
                assert result.status == "released" and result.last_point is not None, result
                x, y = result.last_point
                assert 620 <= x <= 820 and 414 <= y <= 486, result
            finally:
                client.close()
