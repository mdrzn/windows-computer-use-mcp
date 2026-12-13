# SPDX-License-Identifier: AGPL-3.0-only
"""One GDI context per call, constructed and released on the calling thread."""

import io
import logging
import time

import mss
from PIL import Image, features

log = logging.getLogger(__name__)
TURBO = features.check_feature("libjpeg_turbo")


class Grabber:
    def __init__(self):
        self._sct = None
        self.buffer = io.BytesIO()

    def grab(self, rect):
        left, top, right, bottom = rect
        for attempt in range(2):
            if self._sct is None:
                self._sct = mss.MSS()
            try:
                shot = self._sct.grab(
                    {"left": left, "top": top, "width": right - left, "height": bottom - top}
                )
                return Image.frombuffer("RGB", shot.size, shot.raw, "raw", "BGRX")
            except mss.ScreenShotError:
                self.close()
                if attempt:
                    raise
                log.warning("Recreating capture context after GDI error")
                time.sleep(0.025)

    def jpeg(self, img, quality):
        self.buffer.seek(0)
        self.buffer.truncate()
        img.save(self.buffer, "JPEG", quality=quality)
        return self.buffer.getvalue()

    def close(self):
        if self._sct is not None:
            self._sct.close()
            self._sct = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def to_jpeg(img, quality=80, max_side=None):
    if max_side and max(img.size) > max_side:
        scale = max_side / max(img.size)
        size = tuple(max(1, round(d * scale)) for d in img.size)
        img = img.resize(size, Image.Resampling.LANCZOS, reducing_gap=2)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()
