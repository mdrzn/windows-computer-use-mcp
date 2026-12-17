# SPDX-License-Identifier: AGPL-3.0-only
"""Isolated UIA worker. Never activate windows or synthesize desktop input."""

from collections import deque
import json
import sys
import time

import win32gui
import win32process
from windows_mcp import uia


def require(condition):
    if not condition:
        raise RuntimeError("Target unavailable or changed")


def validate(hwnd, pid):
    require(win32gui.IsWindowVisible(hwnd) and not win32gui.IsIconic(hwnd))
    require(win32gui.GetAncestor(hwnd, 2) == hwnd and win32gui.IsWindowEnabled(hwnd))
    require(win32process.GetWindowThreadProcessId(hwnd)[1] == pid)


def identity(control):
    require(control.IsEnabled and not control.IsOffscreen and not control.IsPassword)
    rect = control.BoundingRectangle
    rid = tuple(control.GetRuntimeId())
    require(rid and rect.right > rect.left and rect.bottom > rect.top)
    return (
        rid,
        control.ProcessId,
        control.Name,
        control.ControlTypeName,
        rect.left,
        rect.top,
        rect.right,
        rect.bottom,
    )


def lookup(hwnd, pid, target):
    validate(hwnd, pid)
    pending = deque([uia.ControlFromHandle(hwnd)])
    matches = []
    items = []
    for _ in range(1500):
        if not pending:
            break
        node = pending.popleft()
        if node.IsPassword:
            continue
        if not node.IsOffscreen and node.IsEnabled:
            role = node.ControlTypeName
            if role in ("ButtonControl", "EditControl"):
                name = node.Name.strip()
                if name:
                    items.append({"role": role, "name": name[:256]})
                    if target and name.casefold() == target.strip().casefold():
                        matches.append(node)
        pending.extend(node.GetChildren())
    if not target:
        return {"controls": items[:100], "truncated": bool(pending) or len(items) > 100}
    require(not pending and len(matches) == 1)
    return matches[0]


def run(request):
    hwnd, pid = request["hwnd"], request["pid"]
    target = request.get("target")
    op = request["op"]
    if op == "inspect":
        return lookup(hwnd, pid, None)
    require(op in ("invoke", "set_value") and target)
    first = identity(lookup(hwnd, pid, target))
    time.sleep(0.08)
    node = lookup(hwnd, pid, target)
    require(identity(node) == first)
    if op == "invoke":
        require(node.ControlTypeName == "ButtonControl")
        pattern = node.GetInvokePattern()
        require(pattern)
    else:
        require(node.ControlTypeName == "EditControl")
        pattern = node.GetValuePattern()
        require(pattern and not pattern.IsReadOnly)
    print("ready", flush=True)
    require(sys.stdin.buffer.readline() == b"go\n")
    validate(hwnd, pid)
    require(identity(node) == first)
    if op == "invoke":
        pattern.Invoke(0)
    else:
        value = request["value"]
        pattern.SetValue(value, 0)
        require(pattern.Value == value)
    return {"submitted": op}


if __name__ == "__main__":
    try:
        with uia.UIAutomationInitializerInThread():
            print(json.dumps(run(json.loads(sys.stdin.buffer.readline()))), flush=True)
    except Exception:
        sys.exit(1)
