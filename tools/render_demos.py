# SPDX-License-Identifier: AGPL-3.0-only
"""Draw the README simulations from scratch with Pillow, Lato and DejaVu Sans Mono."""

from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import math

BASE = Path(__file__).resolve().parents[1] / "docs/media"
BASE.mkdir(parents=True, exist_ok=True)
S = 2
ink = "#eaf1ff"
gray = "#a3b4cf"
green = "#72e1bb"
lilac = "#c1afff"


@lru_cache(None)
def font(size, kind):
    name = {
        "m": "dejavu/DejaVuSansMono",
        "b": "lato/Lato-Bold",
        "r": "lato/Lato-Regular",
        "h": "lato/Lato-Heavy",
    }[kind]
    return ImageFont.truetype("/usr/share/fonts/truetype/" + name + ".ttf", size * S)


def frame(i, drag):
    img = Image.new("RGB", (960 * S, 400 * S), "#0d1323")
    d = ImageDraw.Draw(img)

    def box(x, y, w, h, fill, r=10, edge=None):
        d.rounded_rectangle((x * S, y * S, (x + w) * S, (y + h) * S), r * S, fill, edge, width=S)

    def text(x, y, value, size=16, c=ink, k="r"):
        d.text((x * S, y * S), value, font=font(size, k), fill=c, anchor="lt")

    def dot(x, y, r, c):
        d.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=c)

    def ease(start, end):
        t = max(0, min(1, (i - start) / (end - start)))
        return t * t * (3 - 2 * t)

    def cursor(x, y):
        for off, fill, stroke in [(3, "#1b243b", "#1b243b"), (0, "#ffffff", "#101728")]:
            pts = [
                ((x + a) * S, (y + b + off) * S)
                for a, b in [
                    (0, 0),
                    (2, 25),
                    (8, 19),
                    (14, 30),
                    (19, 27),
                    (13, 17),
                    (23, 16),
                    (0, 0),
                ]
            ]
            d.polygon(pts, fill)
            d.line(pts, fill=stroke, width=2 * S, joint="curve")

    done = i >= 39
    box(24, 22, 32, 32, green, 8)
    text(32, 27, ">", 20, "#0d1323", "m")
    text(69, 26, "Windows Computer Use MCP", 24, ink, "h")
    text(411, 32, "/   " + ("Direct tools" if drag else "Dexter-1"), 16, gray, "b")
    box(24, 76, 337, 297, "#151f33", 16, "#2b3850")
    text(47, 102, "02   /   COORDINATES" if drag else "01   /   INSTRUCTION", 13, green, "h")
    text(47, 137, "Move a task" if drag else "Save a draft", 28, ink, "h")
    text(
        47,
        180,
        "Use points in the last image." if drag else "Describe one mouse gesture.",
        17,
        gray,
    )
    box(45, 223, 295, 75, "#0b1322", 9)
    text(59, 238, "drag(board, 147, 151," if drag else "act(editor,", 15, lilac, "m")
    text(59, 263, "     408, 151)" if drag else '    "Click Save draft")', 15, ink, "m")
    dot(54, 338, 5, green if done else "#ffbd72")
    text(
        70,
        330,
        "Released" if done else ("Dragging" if drag and i >= 18 else "Moving pointer"),
        16,
        green if done else ink,
        "b",
    )
    box(381, 76, 554, 297, "#f1f4fb", 16)
    for n, c in enumerate(["#f07372", "#f6b95e", "#59c5a1"]):
        dot(404 + 17 * n, 101, 5, c)
    text(465, 93, "Project board" if drag else "Draft editor", 16, "#435171", "b")
    box(382, 123, 552, 1, "#dae2f0", 0)
    if drag:
        for x, title in [(403, "To do"), (665, "Done")]:
            box(x, 144, 248, 203, "#e3e9f4", 11)
            text(x + 17, 160, title, 17, "#394a69", "h")
            text(x + 213, 161, str(int(done == (title == "Done"))), 15, "#5c6e8c", "b")
        t = ease(18, 39)
        x = 416 + 262 * t
        y = 196 - 18 * math.sin(math.pi * t)
        box(x, y + 5, 220, 85, "#ccd6ea")
        box(x, y, 220, 85, "#fff", 10, "#6e58e6" if not done else "#2db48b")
        text(x + 15, y + 16, "Review changes", 18, "#182542", "b")
        box(x + 15, y + 48, 70, 22, "#eae5ff", 6)
        text(x + 24, y + 53, "Release", 13, "#6047bd", "b")
        px = 459 + 69 * ease(3, 18) + 262 * t
        py = 309 - 82 * ease(3, 18) - 18 * math.sin(math.pi * t)
    else:
        text(414, 156, "Release notes", 25, "#192849", "h")
        for j, w in enumerate([371, 445, 304]):
            box(415, 207 + j * 20, w, 8, "#d4ddeb", 4)
        box(741, 301, 165, 47, "#13745b" if done else "#6047ce", 11)
        text(798 if done else 780, 315, "Saved" if done else "Save draft", 18, "#fff", "b")
        t = ease(4, 36)
        px = 461 + 379 * t
        py = 220 + 108 * t - 32 * math.sin(math.pi * t)
    for start in [18, 39] if drag else [38]:
        if 0 <= i - start < 8:
            r = 5 + 3 * (i - start)
            d.ellipse(
                ((px - r) * S, (py - r) * S, (px + r) * S, (py + r) * S),
                outline="#4edab7",
                width=3 * S,
            )
    cursor(px + 23 * ease(44, 52), py + 9 * ease(44, 52))
    return img.resize((960, 400), Image.Resampling.LANCZOS).quantize(
        colors=192, method=Image.Quantize.FASTOCTREE
    )


if __name__ == "__main__":
    for drag, name in [(False, "gesture"), (True, "drag")]:
        frames = [frame(i, drag) for i in range(54)]
        frames[0].save(
            BASE / (name + ".gif"),
            save_all=True,
            append_images=frames[1:],
            duration=[70] * 53 + [1400],
            loop=0,
            disposal=1,
        )


def terminal(i):
    img = Image.new("RGB", (960 * S, 444 * S), "#0d1323")
    d = ImageDraw.Draw(img)

    def box(x, y, w, h, fill, r=10, edge=None):
        d.rounded_rectangle((x * S, y * S, (x + w) * S, (y + h) * S), r * S, fill, edge, width=S)

    def text(x, y, value, size=16, c=ink, k="r"):
        d.text((x * S, y * S), value, font=font(size, k), fill=c, anchor="lt")

    def dot(x, y, r, c):
        d.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=c)

    box(24, 22, 32, 32, green, 8)
    text(32, 27, ">", 20, "#0d1323", "m")
    text(69, 26, "Windows Computer Use MCP", 24, ink, "h")
    text(411, 32, "/   PowerShell", 16, gray, "b")
    box(24, 76, 912, 344, "#10192c", 14, "#2b3850")
    box(34, 84, 173, 32, "#24334d", 7)
    text(46, 92, ">_", 14, green, "m")
    text(77, 92, "PowerShell", 15, ink, "b")
    text(185, 93, "×", 15, gray)
    text(224, 92, "+", 18, gray)
    text(899, 92, "×", 17, gray)
    box(25, 118, 910, 1, "#2b3850", 0)
    text(46, 141, "PS >", 16, green, "m")
    cmd = "uv run python examples/notepad.py"
    typed = min(len(cmd), i * 2)
    text(97, 141, cmd[:typed], 16, ink, "m")
    if i < 20:
        box(99 + typed * 9.65, 139, 8, 19, green, 1)
    for n, (at, label) in enumerate(
        [
            (21, "MCP connected"),
            (26, "Opening Notepad"),
            (37, "Typing a note"),
            (66, "Saving with Ctrl+S"),
            (76, "File verified"),
            (93, "Demo tab closed"),
        ]
    ):
        if i >= at:
            text(48, 185 + 29 * n, label, 16, green if n in [0, 4, 5] else gray, "m")
    if 29 <= i < 93:
        y = 100 + round(20 * (1 - min(1, (i - 29) / 5))) + round(30 * max(0, (i - 89) / 4))
        x = 440
        box(x + 5, y + 7, 468, 279, "#080e1a", 13)
        box(x, y, 468, 279, "#e1e9f4", 13)
        box(x + 13, y + 11, 283, 34, "#ffffff", 7)
        box(x + 28, y + 20, 12, 15, "#409bcc", 2)
        text(x + 51, y + 20, "note-a57f9bd4ef24.txt", 14, "#1e2b43", "b")
        text(x + 271, y + 21, "•" if 38 <= i < 70 else "×", 14, "#435171")
        text(x + 313, y + 20, "+", 16, "#435171")
        text(x + 440, y + 20, "×", 16, "#435171")
        box(x, y + 43, 468, 206, "#ffffff", 0)
        text(x + 20, y + 56, "File       Edit       View", 14, "#344662", "b")
        box(x, y + 82, 468, 1, "#e5e9f3", 0)
        msg = "Hello from Windows Computer Use MCP!"
        n = min(len(msg), max(0, int((i - 37) * 1.5)))
        text(x + 20, y + 107, msg[:n], 17, "#202a3d", "m")
        if i % 10 < 7:
            box(x + 21 + n * 10.24, y + 105, 1, 20, "#273452", 0)
        text(x + 18, y + 258, f"Ln 1, Col {n + 1}", 12, "#405476")
        text(x + 343, y + 258, "100%      UTF-8", 12, "#405476")
        if 66 <= i <= 74 or 84 <= i <= 91:
            box(x + 164, y + 185, 140, 40, "#263251", 9)
            text(x + 199, y + 197, "Ctrl + S" if i < 80 else "Ctrl + W", 16, ink, "m")
    if i >= 94:
        text(47, 364, "…\\Temp\\note-a57f9bd4ef24.txt", 15, lilac, "m")
        text(47, 392, "PS >", 16, green, "m")
        box(98, 390, 8, 18, green, 1)
    return img.resize((960, 444), Image.Resampling.LANCZOS).quantize(
        colors=192, method=Image.Quantize.FASTOCTREE
    )


if __name__ == "__main__":
    frames = [terminal(i) for i in range(98)]
    frames[0].save(
        BASE / "notepad.gif",
        save_all=True,
        append_images=frames[1:],
        duration=[85] * 97 + [1800],
        loop=0,
        disposal=1,
    )
