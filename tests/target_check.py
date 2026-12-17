# SPDX-License-Identifier: AGPL-3.0-only
"""Run with the CursorTouch interpreter. Fake tree, hit tests and invocation only."""

import json
import runpy
from pathlib import Path
from unittest.mock import Mock, patch
from types import SimpleNamespace as Node

from windows_mcp import uia

entry = Path(__file__).resolve().parents[1] / "src/dexterwin/overlay_backend.py"
register = runpy.run_path(str(entry))["register_targets"]
tools = {}


class Registry:
    def tool(self, name):
        return lambda fn: tools.setdefault(name, fn)


desk = Mock()
register(Registry(), get_desktop=lambda: desk)
button = Node(control_type="Button", name="Next", center=Node(x=32, y=54))
other = Node(control_type="Button", name="Save", center=Node(x=11, y=22))


def state(*nodes):
    return Node(interactive_nodes=nodes, failed_handles=[], truncated=False)


with patch("win32gui.GetForegroundWindow", return_value=42):
    desk.tree.get_state.side_effect = [state(button), state(other, button)]
    targets = json.loads(tools["ResolveTarget"](42, ["Next", "Save"], True))
    assert targets["Next"]["source"] == "dom" and targets["Save"]["source"] == "uia"
    desk.tree.get_state.side_effect = [state(button, button)]
    assert json.loads(tools["ResolveTarget"](42, ["Next"], False))["Next"]["ambiguous"]
    control = Mock(Name="Next", IsEnabled=True, ControlTypeName="ButtonControl")
    with (
        patch("win32gui.WindowFromPoint", return_value=42),
        patch("win32gui.GetAncestor", return_value=42),
        patch.object(uia, "ControlFromPoint", return_value=control),
        patch("windows_mcp.desktop.control.get_controller"),
    ):
        assert tools["InvokeTarget"](42, 32, 54, "Next") == "invoked"
        control.GetInvokePattern.return_value.Invoke.assert_called_once()
print("Private target checks OK")
