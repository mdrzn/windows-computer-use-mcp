# SPDX-License-Identifier: AGPL-3.0-only
"""dexter-win: `mcp` (default) runs the MCP server on stdio; `serve` starts the model server and returns once ready."""

import sys


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "mcp"
    if cmd == "mcp" and len(sys.argv) <= 2:
        from .mcp_server import main as run

        run()
    elif cmd == "child" and len(sys.argv) == 2:
        from .child import Router
        from .mcp_server import mcp

        mcp.router = Router()
        mcp.run()
    elif cmd in ("choose", "choose-main") and len(sys.argv) == 2:
        from .choice import Choice
        from .mcp_server import mcp

        mcp.choice = True
        mcp.default_desktop = "main" if cmd == "choose-main" else "child"
        mcp.router = Choice(default=mcp.default_desktop)
        mcp.run()
    elif cmd == "serve":
        from .model_server import ModelServer

        ModelServer().ensure()
        print("Dexter-1 server ready")
    else:
        raise SystemExit("usage: dexter-win [mcp|child|choose|choose-main|serve]")


if __name__ == "__main__":
    main()
