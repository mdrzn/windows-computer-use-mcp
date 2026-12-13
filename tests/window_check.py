# SPDX-License-Identifier: AGPL-3.0-only
"""Opt-in Windows GDI test. Opens an empty demo window and only reads that window."""

import sys
import subprocess
import uuid
import base64
import asyncio
import io
from PIL import Image
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    name = "dexter-demo-" + uuid.uuid4().hex
    script = """import tkinter as tk,sys
w=tk.Tk()
w.title(sys.argv[1])
w.geometry("720x480+120+120")
w.configure(bg="#107050")
w.after(30000,w.destroy)
w.mainloop()"""
    demo = subprocess.Popen([sys.executable, "-c", script, name])
    try:
        params = StdioServerParameters(command=sys.executable, args=["-m", "dexterwin", "mcp"])
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            for _ in range(3):
                result = await s.call_tool(
                    "screenshot", {"window": name, "region": [120, 120, 240, 180]}
                )
                assert not result.is_error, result.content[0].text
                img = Image.open(io.BytesIO(base64.b64decode(result.content[1].data)))
                assert img.size == (240, 180)
                assert max(abs(a - b) for a, b in zip(img.getpixel((90, 90)), (16, 112, 80))) < 5
        print("Three GDI captures OK")
    finally:
        if demo.poll() is None:
            demo.terminate()
        demo.wait()


asyncio.run(main())
