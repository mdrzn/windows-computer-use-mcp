# SPDX-License-Identifier: AGPL-3.0-only
"""Retain one scaled frame in RAM. A token must match the client's last full frame."""

import secrets

from PIL import ImageChops


class Views(dict):
    baseline = None

    def clear(self):
        super().clear()
        self.baseline = None

    def invalidate_coordinates(self):
        super().clear()

    def compare(self, key, img, since):
        previous = self.baseline
        if previous and since and previous[:2] == (key, since):
            box = ImageChops.difference(img, previous[2]).getbbox()
            if box is None:
                return None, f"Unchanged | frame={since}"
            x, y, r, b = box
            pad = 32
            box = (
                max(0, x - pad),
                max(0, y - pad),
                min(img.width, r + pad),
                min(img.height, b + pad),
            )
            x, y, r, b = box
            if (r - x) * (b - y) < 0.6 * img.width * img.height:
                # Diff against the same full frame every time. Never chain lossy patches.
                return img.crop(box), (
                    f"Patch at ({x},{y}) in full image | baseline={since} | "
                    "add this offset to patch coordinates for pointer tools"
                )
        token = secrets.token_hex(12)
        self.baseline = (key, token, img.copy())
        return img, f"Full frame={token}"
