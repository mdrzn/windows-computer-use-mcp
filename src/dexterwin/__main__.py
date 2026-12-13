# SPDX-License-Identifier: AGPL-3.0-only
"""dexter-win: `mcp` (default) runs the MCP server on stdio; `serve` starts the model server and returns once ready."""

import sys


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "mcp"
    if cmd == "mcp":
        from .mcp_server import main as run

        run()
    elif cmd == "serve":
        from .model_server import ModelServer

        ModelServer().ensure()
        print("Dexter-1 server ready")
    else:
        raise SystemExit("usage: dexter-win [mcp|serve]")


if __name__ == "__main__":
    main()
