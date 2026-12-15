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


if __name__ == "__main__":
    overlay._build_layers = cursor_layers
    main()
