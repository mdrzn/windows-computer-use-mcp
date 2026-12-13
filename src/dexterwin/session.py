# SPDX-License-Identifier: AGPL-3.0-only
"""Our client of the Dexter-1 wire protocol (v106), written for Windows.

One websocket connection to the official server; for each pointer action: view -> warmup (once per
capture size) -> session_begin -> instruction -> a 30 Hz stream of observations (JPEG of the capture
rect with the cursor drawn in + cursor state), while the 4-row action chunks the server answers are
played one row per 33 ms tick through SendInput. The server keeps the history and the fovea crop.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
from dataclasses import dataclass

from PIL import ImageDraw
from vla_protocol import messages as thin
from websockets.sync.client import connect

from . import access, capture, winapi
from .model_server import URL

log = logging.getLogger("dexterwin.session")

HZ = 30
TICK = 1.0 / HZ
REQUEST_STRIDE = 4
JPEG_QUALITY = 50  # what the reference stream uses
ANSWER_TIMEOUT_S = 10.0  # no actions for this long while waiting = failure
WARMUP_TIMEOUT_S = 300.0  # the first warmup of a new size probes the model
TAKEOVER_PX = 3


class UserTookOver(RuntimeError):
    pass


@dataclass
class PointerResult:
    status: str  # "released" | "complete" | "impossible" | "timeout" | "user" | "error"
    detail: str = ""
    steps: int = 0
    seconds: float = 0.0
    last_point: tuple[int, int] | None = None


@dataclass
class _Step:
    start: int  # frame id of the first row
    rows: list
    status: str = "none"

    @property
    def end(self) -> int:
        return self.start + len(self.rows)


def _draw_cursor(img, x: float, y: float) -> None:
    """The model was trained on streams with the cursor visible: draw a standard arrow."""
    d = ImageDraw.Draw(img)
    pts = [(0, 0), (0, 17), (4, 13), (7, 20), (10, 19), (7, 12), (12, 12)]
    poly = [(x + px, y + py) for px, py in pts]
    d.polygon(poly, fill=(255, 255, 255), outline=(0, 0, 0))


class Client:
    def __init__(self, url: str = URL):
        self.url = url
        self.ws = None
        self.inbox: queue.Queue = queue.Queue()
        self.warmed: set[tuple[int, int]] = set()
        self._rx: threading.Thread | None = None
        self.grab = None

    # ------------------------------------------------------------ connection
    def open(self) -> None:
        if self.ws is not None:
            return
        self.inbox = queue.Queue()
        self.ws = connect(self.url, compression=None, max_size=16 * 2**20, open_timeout=10)
        # "windows" is not in the protocol's Platform enum; the server only logs it
        self._send(
            thin.ConfigMessage(package_version="windows-computer-use-mcp-1.0.0", platform=thin.Platform.LINUX)
        )
        cfg = thin.decode(self.ws.recv(timeout=30))
        if not isinstance(cfg, thin.ServerConfigMessage):
            raise RuntimeError(f"unexpected reply to config: {cfg!r}")
        if cfg.control_hz != HZ:
            raise RuntimeError(f"server runs at {cfg.control_hz} Hz, this client at {HZ}")
        self._rx = threading.Thread(target=self._reader, args=(self.ws, self.inbox), daemon=True)
        self._rx.start()
        self.warmed.clear()
        log.info("connected to %s (model %s)", self.url, cfg.model)

    def close(self) -> None:
        if self.grab:
            self.grab.close()
            self.grab = None
        if self.ws is not None:
            try:
                self.ws.close(1000)
            except Exception:  # noqa: BLE001
                log.debug("WebSocket already closed", exc_info=True)
        self.ws = None

    def _send(self, msg) -> None:
        self.ws.send(thin.encode(msg))

    @staticmethod
    def _reader(ws, inbox) -> None:
        try:
            while True:
                inbox.put(thin.decode(ws.recv()))
        except Exception as e:  # noqa: BLE001
            inbox.put(e)

    def _wait(self, kinds: tuple, timeout: float):
        """Next message of one of `kinds` (acks and stray actions in between are dropped)."""
        t_end = time.monotonic() + timeout
        while True:
            left = t_end - time.monotonic()
            if left <= 0:
                raise TimeoutError(f"no {[k.__name__ for k in kinds]} from the server")
            try:
                m = self.inbox.get(timeout=left)
            except queue.Empty as exc:
                raise TimeoutError("Timed out waiting for the model") from exc
            if isinstance(m, Exception):
                self.ws = None
                raise ConnectionError(f"connection lost: {m}")
            if isinstance(m, kinds):
                return m

    # ------------------------------------------------------------ view
    def set_view(self, wanted: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        """wanted = (left, top, right, bottom) in physical pixels -> the capture rect the server serves."""
        left, top, right, bottom = wanted
        vx, vy, vw, vh = winapi.virtual_screen()
        self._send(
            thin.ViewMessage(
                display=thin.Rect(vx, vy, vw, vh),
                wanted=thin.Rect(left, top, right - left, bottom - top),
            )
        )
        r = self._wait((thin.ViewSetMessage, thin.ViewRefusedMessage), 30)
        if isinstance(r, thin.ViewRefusedMessage):
            raise ValueError(f"the server refused this area: {r.reason}")
        c = r.capture
        rect = (c.x, c.y, c.x + c.w, c.y + c.h)
        if not (left <= c.x < rect[2] <= right and top <= c.y < rect[3] <= bottom):
            raise ValueError("Model crop exceeds visible window. Resize the window and retry.")
        if (c.w, c.h) not in self.warmed:
            if self.grab is None:
                self.grab = capture.Grabber()
            jpeg = capture.to_jpeg(self.grab.grab(rect), JPEG_QUALITY)
            self._send(thin.WarmupMessage(jpeg))
            self._wait((thin.SignalMessage,), WARMUP_TIMEOUT_S)  # warmup_done
            self.warmed.add((c.w, c.h))
        return rect

    # ------------------------------------------------------------ one pointer action
    def pointer(
        self,
        instruction: str,
        wanted: tuple[int, int, int, int],
        timeout_s: float = 15.0,
        end: str = "release",
        should_stop=lambda: False,
        hwnd=None,
    ) -> PointerResult:
        """Let the model drive the mouse inside `wanted` until it releases a button (end="release")
        or reports the task complete/impossible (end="status"), the time runs out, or the user moves
        the mouse."""
        expected = winapi.cursor_pos()

        def guard(point=None):
            access.check()
            if hwnd is not None:
                winapi.check_focus(hwnd)
                if winapi.visible_rect(hwnd) != wanted:
                    raise RuntimeError("Window moved during action")
                if point is not None:
                    winapi.check_target(hwnd, point)
            x, y = winapi.cursor_pos()
            if max(abs(x - expected[0]), abs(y - expected[1])) > TAKEOVER_PX:
                raise UserTookOver("the user moved the mouse")

        self.open()
        if hwnd is not None:
            winapi.check_focus(hwnd)
        access.check()
        rect = self.set_view(wanted)
        x0, y0, x1, y1 = rect
        log.info("view: wanted %s -> capture %s (%dx%d)", wanted, rect, x1 - x0, y1 - y0)
        w, h = x1 - x0, y1 - y0
        if self.grab is None:
            self.grab = capture.Grabber()
        sid = uuid.uuid4().hex
        self._send(thin.SessionMessage(thin.MessageType.SESSION_BEGIN, sid))
        self._wait((thin.SessionMessage,), 30)  # session_ready
        self._send(thin.InstructionMessage(sid, instruction, 0))

        steps: list[_Step] = []
        left_cmd = right_cmd = False
        scroll_acc = 0.0
        scroll_obs = 0.0
        waiting = False
        last_request = -(10**9)
        request_after = 0
        last_answer = time.monotonic()
        pressed_once = False
        released = False
        grab_time = jpeg_time = inference_time = 0.0
        sent = frames = 0
        status = "timeout"
        detail = ""
        n_steps = 0
        played_until = -1
        t0 = time.perf_counter()
        frame = -1
        try:
            while True:
                now = time.perf_counter() - t0
                if now > timeout_s:
                    status, detail = "timeout", f"no result in {timeout_s:.0f} s"
                    break
                if should_stop():
                    status, detail = "stopped", "stop requested"
                    break
                f = int(now * HZ)
                if f <= frame:
                    time.sleep(max(0.0, (frame + 1) / HZ - now))
                    continue
                frame = f
                guard()
                # 1. drain the answers that arrived
                while True:
                    try:
                        m = self.inbox.get_nowait()
                    except queue.Empty:
                        break
                    if isinstance(m, Exception):
                        self.ws = None
                        raise ConnectionError(f"connection lost: {m}")
                    if isinstance(m, thin.ActionsMessage) and m.session_id == sid:
                        start = max(frame, steps[-1].end if steps else frame)
                        st = m.step_status.value if m.step_status else "none"
                        steps.append(_Step(start, [list(r) for r in m.rows], st))
                        n_steps += 1
                        inference_time += time.perf_counter() - sent
                        waiting = False
                        last_answer = time.monotonic()
                        request_after = start + max(
                            1, len(m.rows) - (m.first_frame_id - m.read_frame_id)
                        )
                # 2. play the row due now (and any missed rows that press or scroll)
                for st in steps:
                    for i, row in enumerate(st.rows):
                        fid = st.start + i
                        if fid <= played_until or fid > frame:
                            continue
                        if (
                            fid < frame
                            and not (left_cmd or right_cmd)
                            and row[2] <= 0.5
                            and row[3] <= 0.5
                            and abs(row[4]) < 0.5
                        ):
                            continue  # a skipped plain move: only the latest position matters
                        px = int(round(x0 + min(max(row[0], 0.0), 1.0) * w))
                        py = int(round(y0 + min(max(row[1], 0.0), 1.0) * h))
                        px, py = min(px, x1 - 1), min(py, y1 - 1)
                        guard((px, py))
                        winapi.move_to(px, py)
                        expected = (px, py)
                        guard((px, py))
                        want_l, want_r = row[2] > 0.5, row[3] > 0.5
                        if want_l != left_cmd:
                            winapi.button("left", want_l)
                            if want_l:
                                pressed_once = True
                            elif pressed_once:
                                released = True
                            left_cmd = want_l
                        if want_r != right_cmd:
                            winapi.button("right", want_r)
                            released |= right_cmd and not want_r
                            right_cmd = want_r
                        if released and end == "release":
                            break
                        if abs(row[4]) >= 0.5:
                            scroll_acc += row[4]
                            ticks = int(scroll_acc)
                            if ticks:
                                winapi.wheel(ticks)
                                scroll_acc -= ticks
                            if abs(row[4]) > abs(scroll_obs):
                                scroll_obs = row[4]
                    if released and end == "release":
                        break
                played_until = frame
                if end == "release" and released:
                    status = "released"
                    break
                guard()
                cx, cy = winapi.cursor_pos()
                before = time.perf_counter()
                img = self.grab.grab(rect)
                grab_time += time.perf_counter() - before
                _draw_cursor(img, cx - x0, cy - y0)
                state = (
                    min(max((cx - x0) / w, 0.0), 1.0),
                    min(max((cy - y0) / h, 0.0), 1.0),
                    1.0 if left_cmd else 0.0,
                    1.0 if right_cmd else 0.0,
                    float(scroll_obs),
                )
                scroll_obs = 0.0
                req = (frame == 0 or last_request < 0) or (
                    not waiting
                    and frame >= request_after
                    and frame - last_request >= REQUEST_STRIDE
                )
                if req:
                    waiting, last_request = True, frame
                before = time.perf_counter()
                jpeg = self.grab.jpeg(img, JPEG_QUALITY)
                jpeg_time += time.perf_counter() - before
                frames += 1
                if req:
                    sent = time.perf_counter()
                self._send(thin.ObsMessage(sid, jpeg, state, frame, frame / HZ, req))
                # 5. end conditions
                if waiting and time.monotonic() - last_answer > ANSWER_TIMEOUT_S:
                    status, detail = "error", "the server stopped answering"
                    break
                done = [
                    s
                    for s in steps
                    if s.status in ("complete", "impossible") and frame + 1 >= s.end
                ]
                if done:
                    status = done[0].status
                    break
                steps = [s for s in steps if s.end > frame + 1]
        except UserTookOver as e:
            status, detail = "user", str(e)
        finally:
            if left_cmd:
                winapi.button("left", False)
            if right_cmd:
                winapi.button("right", False)
            try:
                self._send(thin.SessionMessage(thin.MessageType.SESSION_END, sid))
                self._wait((thin.SessionMessage,), 5)  # session_ended
            except Exception as e:  # noqa: BLE001
                log.warning("session end: %s", e)
        self.metrics = dict(
            frames=frames,
            steps=n_steps,
            **{
                name: round(1000 * value / max(count, 1), 2)
                for name, value, count in [
                    ("capture_ms", grab_time, frames),
                    ("jpeg_ms", jpeg_time, frames),
                    ("response_ms", inference_time, n_steps),
                ]
            },
        )
        return PointerResult(status, detail, n_steps, time.perf_counter() - t0, expected)
