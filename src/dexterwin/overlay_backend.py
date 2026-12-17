# SPDX-License-Identifier: AGPL-3.0-only
"""Entry point for the pinned backend when the parent draws the persistent frame."""

from windows_mcp.__main__ import main
from windows_mcp.desktop import control_overlay as overlay


def cursor_layers(rects, pending, beat=None, notice=True):
    # The parent renders the banner and edges throughout the task, even during
    # captures. Keep the upstream cursor and click ripple tied to actual input.
    color = overlay._AMBER if pending else overlay._BLUE
    size = overlay._CURSOR_SIZE
    if beat:
        beat()
    return [], overlay._Layer(0, 0, size, size, overlay._cursor_bitmap(color), "cursor")


def register_targets(server, *, get_desktop, **kwargs):
    """Private RPC for the parent only. Never parse captions out of rendered tree text."""
    import json
    import win32gui
    from windows_mcp import uia
    from windows_mcp.desktop.control import get_controller

    @server.tool(name="ResolveTarget")
    def resolve(hwnd: int, names: list[str], browser: bool) -> str:
        desktop = get_desktop()
        results = {}
        for dom in [True, False] if browser else [False]:
            if win32gui.GetForegroundWindow() != hwnd:
                raise RuntimeError("Focus changed")
            state = desktop.tree.get_state(hwnd, [], use_dom=dom)
            if state.truncated or state.failed_handles:
                raise RuntimeError("Incomplete tree")
            for name in names:
                if name in results:
                    continue
                matches = [
                    n
                    for n in state.interactive_nodes
                    if n.name.strip().casefold() == name.strip().casefold()
                ]
                if len(matches) > 1:
                    results[name] = {"ambiguous": True}
                elif matches:
                    node = matches[0]
                    results[name] = dict(
                        x=node.center.x,
                        y=node.center.y,
                        role=node.control_type,
                        source="dom" if dom else "uia",
                    )
            if len(results) == len(names):
                break
        return json.dumps(results)

    @server.tool(name="InvokeTarget")
    def invoke(hwnd: int, x: int, y: int, name: str) -> str:
        def guard():
            get_controller().checkpoint_current()
            if (
                win32gui.GetForegroundWindow() != hwnd
                or win32gui.GetAncestor(win32gui.WindowFromPoint((x, y)), 2) != hwnd
            ):
                raise RuntimeError("Target changed")

        guard()
        with uia.UIAutomationInitializerInThread():
            control = uia.ControlFromPoint(x, y)
            if not control or control.Name.strip().casefold() != name.strip().casefold():
                raise RuntimeError("Control changed")
            if not control.IsEnabled:
                raise RuntimeError("Disabled control")
            pattern = (
                control.GetInvokePattern() if control.ControlTypeName == "ButtonControl" else None
            )
            guard()
            if pattern:
                pattern.Invoke(0)
                return "invoked"
            return "pointer"


if __name__ == "__main__":
    from windows_mcp import tools

    upstream = tools.register_all

    def register(server, **kwargs):
        upstream(server, **kwargs)
        register_targets(server, **kwargs)

    tools.register_all = register
    overlay._build_layers = cursor_layers
    main()
