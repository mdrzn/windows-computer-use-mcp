# SPDX-License-Identifier: AGPL-3.0-only
"""Run on an unlocked Windows desktop. Leave the keyboard and mouse idle during the demo."""

import asyncio
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

NOTE = "Hello from Windows Computer Use MCP!"


async def main():
    params = StdioServerParameters(command=sys.executable, args=["-m", "dexterwin", "mcp"])
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        print("MCP connected", flush=True)

        async def call(tool, **arguments):
            result = await session.call_tool(tool, arguments)
            if result.is_error:
                raise RuntimeError(result.content[0].text)
            return result.content[0].text

        note = Path(tempfile.gettempdir()) / f"note-{uuid.uuid4().hex[:12]}.txt"
        note.touch(exist_ok=False)
        print("Opening Notepad", flush=True)
        subprocess.Popen(["notepad.exe", str(note)])

        async def find_demo():
            listing = await call("windows")
            for row in listing.splitlines():
                fields = row.split("\t", 3)
                if (
                    len(fields) == 4
                    and fields[1].lower() == "notepad.exe"
                    and note.stem in fields[3]
                ):
                    return fields[0]
            return None

        for _ in range(60):
            await asyncio.sleep(0.2)
            hwnd = await find_demo()
            if hwnd:
                break
        else:
            raise TimeoutError("Could not identify the new Notepad window")

        async def send(tool, **args):
            if await find_demo() != hwnd:
                raise RuntimeError("The demo tab changed. Stopping.")
            await call(tool, window=note.stem, **args)

        await asyncio.sleep(0.35)
        print("Typing a note", flush=True)
        await send("type_text", text=NOTE)
        print("Saving with Ctrl+S", flush=True)
        await send("press_keys", keys=["ctrl", "s"])
        for _ in range(50):
            await asyncio.sleep(0.1)
            try:
                if note.read_text(encoding="utf-8-sig").rstrip("\r\n") == NOTE:
                    break
            except PermissionError:
                continue
        else:
            raise RuntimeError("File verification failed. Leaving the tab open.")
        print("File verified", flush=True)
        await send("press_keys", keys=["ctrl", "w"])
        for _ in range(30):
            await asyncio.sleep(0.1)
            if not await find_demo():
                print("Demo tab closed", flush=True)
                print(note)
                return
        raise RuntimeError("The demo tab is still visible")


if __name__ == "__main__":
    asyncio.run(main())
