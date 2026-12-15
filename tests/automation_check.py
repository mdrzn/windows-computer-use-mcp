# SPDX-License-Identifier: AGPL-3.0-only
"""Optional Windows stdio regression. Simulated input, no hooks, no screen capture."""

import runpy
import sys
import time
from pathlib import Path
from unittest.mock import Mock, patch


def simulate():
    from windows_mcp import __main__ as server
    from windows_mcp.desktop import control_overlay, service
    from windows_mcp.desktop.control import get_controller

    layers = runpy.run_path(sys.argv.pop(1))["cursor_layers"]
    controller = get_controller()
    desktop = Mock(spec=service.Desktop)
    desktop.get_screen_size.return_value = (800, 600)

    def simulate_click(**kwargs):
        if desktop.click.call_count == 3:
            controller._last_physical_event = time.monotonic()
        return f"simulated-{desktop.click.call_count}"

    desktop.click.side_effect = simulate_click
    with (
        patch.object(service, "Desktop", return_value=desktop),
        patch.object(controller, "start", lambda: setattr(controller, "_state", "ready")),
        patch.object(controller, "stop"),
        # Keep the actual indicator loop and generation acknowledgements. Only
        # substitute the display, cursor location and native window drawing.
        patch.object(control_overlay, "_build_layers", layers),
        patch.object(control_overlay, "_monitor_rects", return_value=((0, 0, 800, 600),)),
        patch.object(control_overlay, "_Layer", return_value=Mock(hwnd=0)),
        patch.object(control_overlay.flash_overlay, "_pump_messages"),
        patch.object(control_overlay, "_user32"),
    ):
        server.main()


def check():
    from dexterwin import automation

    backend = automation.Backend(session_notice=True)
    launch = automation.subprocess.Popen

    def fake_desktop(argv, **kwargs):
        assert argv[1] == "-I" and Path(argv[2]).name == "overlay_backend.py"
        return launch([*argv[:2], str(Path(__file__).resolve()), "--simulate", *argv[2:]], **kwargs)

    try:
        with patch.object(automation.subprocess, "Popen", fake_desktop):
            for number in range(1, 4):
                reply = backend.call("ui_click", {"loc": [12, 12]})
                time.sleep(0.85)
                assert not reply.is_error and f"simulated-{number}" in reply.content[0].text, reply
            blocked = backend.call("ui_click", {"loc": [12, 12]})
            assert blocked.is_error and "USER_CONTROL" in blocked.content[0].text, blocked
            time.sleep(2.2)
            resumed = backend.call("ui_click", {"loc": [12, 12]})
            assert not resumed.is_error and "simulated-4" in resumed.content[0].text, resumed
            print("Repeated clicks, user takeover and recovery passed without replay")
    finally:
        backend.close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--simulate"]:
        sys.argv.pop(1)
        simulate()
    else:
        check()
