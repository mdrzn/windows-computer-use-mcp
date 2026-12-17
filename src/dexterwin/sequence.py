# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded in-memory plans for one approved, foreground desktop."""

import json
import time
from typing import Annotated, Literal

from mcp_types import CallToolResult, Tool
from pydantic import BaseModel, ConfigDict, Field

from . import access, winapi, capture, ocr
from .child import failure

Name = Annotated[str, Field(min_length=1, max_length=256, pattern=r"\S")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Wait(Strict):
    op: Literal["wait", "wait_window"]
    target: Name
    seconds: float = Field(default=5, gt=0, le=15)


class Click(Strict):
    op: Literal["click"]
    target: Name
    fallback: Literal["stop", "dexter"] = "stop"
    desktop_point: list[int] | None = Field(default=None, min_length=2, max_length=2)


class Type(Strict):
    op: Literal["type"]
    text: str = Field(min_length=1, max_length=2000)


class Keys(Strict):
    op: Literal["keys"]
    keys: list[Name] = Field(min_length=1, max_length=6)


class Plan(Strict):
    ocr: bool = True
    window: Name
    launch: Name | None = None
    steps: list[Wait | Click | Type | Keys] = Field(min_length=1, max_length=12)
    capture: bool = False
    since: str | None = None


class Preview(Strict):
    ocr: bool = True
    window: Name
    targets: list[Name] = Field(min_length=1, max_length=12)
    show: bool = True


def catalog():
    from .background import Background

    return [
        Tool(
            name="ui_background",
            input_schema=Background.model_json_schema(),
            description="Approved main only. Use numeric window ID as string. inspect lists named buttons and edits; invoke presses a unique named button, set_value replaces a named edit using value. No global input or focus fallback. Apps may activate themselves.",
        ),
        Tool(
            name="ui_sequence",
            input_schema=Plan.model_json_schema(),
            description=(
                "Main only. Run 1-12 local steps against the foreground window ID or title. "
                "wait/click use exact DOM, UIA then local OCR (ocr=false disables). Click checks twice. wait_window target "
                "explicitly changes the foreground binding. type and keys use current focus. "
                "Optional launch app name requires separate approval. Fallback only on absence: "
                "provide desktop_point in physical pixels OR opt into Dexter on the last click. "
                "capture=true for a final image. Never retry interrupted input automatically."
            ),
        ),
        Tool(
            name="ui_preview",
            input_schema=Preview.model_json_schema(),
            description=(
                "Main only. Number exact target names on the foreground window and returned image. "
                "show=false skips the brief local markers. Numbers are not ui_snapshot IDs."
            ),
        ),
    ]


class Halt(Exception):
    pass


def output(text, image=None):
    content = [{"type": "text", "text": text}]
    if image is not None:
        import base64

        content.append(
            {
                "type": "image",
                "mimeType": "image/jpeg",
                "data": base64.b64encode(image).decode("ascii"),
            }
        )
    return CallToolResult.model_validate({"content": content})


def foreground(query):
    hwnd = winapi.user32.GetForegroundWindow()
    for w in winapi.list_windows():
        if w.hwnd == hwnd and (
            str(hwnd) == query
            or (
                not query.isdigit()
                and (
                    query.casefold() in w.title.casefold()
                    or query.casefold() == w.process.casefold()
                )
            )
        ):
            return w
    return None


def rpc(backend, name, args):
    access.check()
    result = backend.call(name, args)
    access.check()
    if result.is_error or not result.content:
        raise Halt("Backend refused or interrupted the operation")
    return result.content[0].text


def resolve(backend, w, names, use_ocr=True):
    browser = w.process.lower() in {
        "chrome.exe",
        "msedge.exe",
        "firefox.exe",
        "brave.exe",
        "opera.exe",
        "vivaldi.exe",
    }
    raw = rpc(backend, "ResolveTarget", dict(hwnd=w.hwnd, browser=browser, names=names))
    found = json.loads(raw)
    missing = [n for n in names if n not in found]
    if use_ocr and missing:
        rect = winapi.visible_rect(w.hwnd)
        winapi.check_focus(w.hwnd)
        with capture.Grabber() as grab:
            img = grab.grab(rect)
        lines = ocr.recognize(img)
        access.check()
        winapi.check_focus(w.hwnd)
        if rect != winapi.visible_rect(w.hwnd):
            raise Halt("Window moved during OCR")
        for key, match in ocr.matches(lines, missing, rect).items():
            if not match.get("ambiguous"):
                box = match["box"]
                match["pixels"] = img.crop(box).tobytes()
                match["area"] = tuple(int(v + rect[i % 2]) for i, v in enumerate(box))
            found[key] = match
    return found


def stable(first, second):
    if (
        not second
        or second.get("ambiguous")
        or first["source"] != second["source"]
        or first.get("role") != second.get("role")
        or any(abs(first[k] - second[k]) > 2 for k in ("x", "y"))
    ):
        raise Halt("Target changed during verification")
    return second


def verify_pixels(area, previous):
    with capture.Grabber() as grab:
        if grab.grab(area).tobytes() != previous:
            raise Halt("Target changed before click")


def preview(request, w, backend, notice, guard):
    from PIL import ImageDraw

    rect = winapi.visible_rect(w.hwnd)
    matches = resolve(backend, w, request.targets, request.ocr)
    guard()
    points, details = [], []
    with capture.Grabber() as grab:
        img = grab.grab(rect)
    for i, name in enumerate(request.targets, 1):
        m = matches.get(name)
        if not m or m.get("ambiguous"):
            details.append(f"{i}: missing or ambiguous")
            continue
        point = m["x"], m["y"]
        winapi.check_target(w.hwnd, point)
        points.append((i, point))
        details.append(f"{i}: {m['source']} desktop {point}")
    guard()
    if rect != winapi.visible_rect(w.hwnd):
        raise Halt("Window moved")
    img.thumbnail((1568, 1568))
    draw = ImageDraw.Draw(img)
    for i, (x, y) in points:
        x = round((x - rect[0]) * img.width / (rect[2] - rect[0]))
        y = round((y - rect[1]) * img.height / (rect[3] - rect[1]))
        draw.ellipse((x - 12, y - 12, x + 12, y + 12), fill="#0756c3", outline="white", width=2)
        draw.text((x, y), str(i), anchor="mm", fill="white")
    if request.show:
        notice.preview(w.hwnd, points)
    return output(
        "Preview only. Numbers follow request order. " + "; ".join(details),
        capture.to_jpeg(img, 85),
    )


def execute(name, args, backend, notice):
    from . import mcp_server as app

    if name == "ui_background":
        from . import background

        return background.execute(args)
    previewing = name == "ui_preview"
    try:
        request = (Preview if previewing else Plan).model_validate(args)
    except ValueError:
        return failure("Invalid plan. No actions taken.")
    done = []
    deadline = time.monotonic() + 45
    expected = winapi.cursor_pos()
    w = None

    def guard():
        access.check()
        if time.monotonic() >= deadline:
            raise Halt("Sequence deadline reached")
        if (
            any(winapi.buttons_down())
            or max(abs(a - b) for a, b in zip(expected, winapi.cursor_pos())) > 3
        ):
            raise Halt("Pointer takeover")
        if w is not None:
            winapi.check_focus(w.hwnd)

    def bind(query, timeout):
        until = time.monotonic() + timeout
        while True:
            guard()
            match = foreground(query)
            if match:
                return match
            if time.monotonic() >= until:
                raise Halt("Expected foreground window unavailable")
            time.sleep(0.1)

    try:
        if previewing:
            w = bind(request.window, 0)
            return preview(request, w, backend, notice, guard)
        for i, step in enumerate(request.steps):
            if (
                isinstance(step, Click)
                and step.fallback == "dexter"
                and (step.desktop_point is not None or i != len(request.steps) - 1)
            ):
                raise Halt("Dexter must be the final step without a point")
            if isinstance(step, Keys) and any(
                k.lower() not in winapi.VK and len(k) != 1 for k in step.keys
            ):
                raise Halt("Unknown shortcut")
        app._views.invalidate_coordinates()
        if request.launch:
            guard()
            rpc(backend, "ui_app", {"mode": "launch", "name": request.launch})
        w = bind(request.window, 10 if request.launch else 0)
        for step in request.steps:
            if step.op == "wait_window":
                w = None
                w = bind(step.target, step.seconds)
                done.append("window")
                continue
            guard()
            if isinstance(step, (Type, Keys)):
                action = (
                    app.Step(op="type_text", text=step.text)
                    if isinstance(step, Type)
                    else app.Step(op="press_keys", keys=step.keys)
                )
                app._run(w, [action])
                done.append(step.op)
                continue
            until = time.monotonic() + (step.seconds if isinstance(step, Wait) else 0)
            while True:
                match = resolve(backend, w, [step.target], request.ocr).get(step.target)
                guard()
                if match or time.monotonic() >= until:
                    break
                time.sleep(0.15)
            if match and match.get("ambiguous"):
                raise Halt("Ambiguous control")
            if not match:
                if isinstance(step, Wait):
                    raise Halt("Control wait timed out")
                if step.fallback == "dexter":
                    started = time.perf_counter()
                    app._server.ensure()
                    guard()
                    result = app._gesture(
                        w, "Click " + step.target, 12, "release", started, capture_result=False
                    )
                    if not result[0].startswith(("complete ", "released ")):
                        raise Halt("Gesture interrupted or uncertain")
                    expected = winapi.cursor_pos()
                    done.append("dexter")
                    break
                if step.desktop_point is None:
                    raise Halt("No control found")
                point = tuple(step.desktop_point)
                method = "point"
                winapi.check_target(w.hwnd, point)
                x, y = point
                left, top, right, bottom = winapi.visible_rect(w.hwnd)
                area = (
                    max(left, x - 16),
                    max(top, y - 16),
                    min(right, x + 17),
                    min(bottom, y + 17),
                )
                with capture.Grabber() as grab:
                    pixels = grab.grab(area).tobytes()
                time.sleep(0.08)
                guard()
                verify_pixels(area, pixels)
            else:
                point = match["x"], match["y"]
                method = match["source"]
            winapi.check_target(w.hwnd, point)
            if isinstance(step, Wait):
                done.append("wait/" + method)
                continue
            if match:
                time.sleep(0.08)
                guard()
                match = stable(
                    match, resolve(backend, w, [step.target], request.ocr).get(step.target)
                )
                guard()
                point = match["x"], match["y"]
                winapi.check_target(w.hwnd, point)
                if method == "ocr":
                    verify_pixels(match["area"], match["pixels"])
            if match and method != "ocr":
                mode = rpc(
                    backend,
                    "InvokeTarget",
                    dict(hwnd=w.hwnd, x=point[0], y=point[1], name=step.target),
                )
                if mode == "invoked":
                    done.append(method + "/invoke")
                    continue
                if mode != "pointer":
                    raise Halt("Uncertain invocation")
            guard()
            winapi.check_target(w.hwnd, point)
            rpc(backend, "ui_click", {"loc": list(point)})
            expected = point
            done.append(method + "/click")
        message = f"Completed {len(done)} steps: " + ", ".join(done)
        if request.capture:
            guard()
            shot = app._shot(w, message, settle=True, since=request.since)
            return output(shot[0], shot[1].data if len(shot) > 1 else None)
        return output(message)
    except Exception as exc:
        reason = str(exc) if isinstance(exc, Halt) else "Focus, access or backend changed"
        return failure(
            f"{reason}. {len(done)} steps completed. Inspect before continuing; do not replay."
        )
