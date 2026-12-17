"""Recognize an in-memory image without capturing the desktop."""

import os
from PIL import Image, ImageDraw, ImageFont
from dexterwin.ocr import recognize, matches

img = Image.new("RGB", (600, 180), "white")
font = ImageFont.truetype(os.path.join(os.environ["WINDIR"], "Fonts", "arial.ttf"), 48)
ImageDraw.Draw(img).text((40, 50), "Save Document", font=font, fill="black")
rows = recognize(img)
assert "save document" in matches(rows, ["save document"], (0, 0)), rows
print("Windows OCR synthetic image OK")
