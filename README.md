<div align="center">

# Windows Computer Use MCP

**Give an MCP client a mouse, a keyboard and a view of a Windows app.**

[![Windows tests](https://github.com/mdrzn/windows-computer-use-mcp/actions/workflows/windows.yml/badge.svg)](https://github.com/mdrzn/windows-computer-use-mcp/actions/workflows/windows.yml)
[![License](https://img.shields.io/badge/license-AGPLv3-6c58d5)](LICENSE)
[![Python](https://img.shields.io/badge/Windows%20Python-3.11%2B-2478b8)](pyproject.toml)

[Install](#install) · [Connect](#connect-your-agent) · [Tools](#tool-reference) · [Child desktop](child/README.md) · [Remote access](remote/README.md) · [Performance](#performance) · [Troubleshooting](#troubleshooting)

</div>

Use Claude Code, Codex or another stdio MCP client to interact with a Windows app. Point at an exact pixel in a screenshot, or describe one mouse gesture in English and let [Dexter-1](https://github.com/Steelman-Labs/dexter) find the target.

### Automate forms and wait for UI changes

The optional [Windows automation integration](docs/automation.md) adds 21 CursorTouch tools and three local tools for accessibility snapshots, browser DOM extraction, bulk edits, local waits and system operations. Use `choose-main` for approved main access by default and select the child per call. System operations require separate confirmation.

### Background buttons and text fields

On the approved main desktop, [`ui_background`](docs/automation.md#background-controls) can inspect named controls, invoke a native button or replace a named edit field without global mouse or keyboard input. Applications can still activate themselves. Unsupported controls fail closed.

For foreground work, `ui_sequence` and `ui_preview` can find text locally with Windows OCR when accessibility lookup misses. Named clicks require a second stable match. No OCR model download or cloud service is needed.

### Keep using your mouse while the agent works

[Child desktop mode](child/README.md) gives the agent a separate 1080p Windows session with its own pointer and keyboard focus. Open the viewer, sign in and use the `child` command with your MCP client. You can minimize the viewer. Closing it stops new child calls without redirecting them to your desktop.

Want both desktops? Use `choose` to default to the child and [require local approval](child/README.md#allow-both-desktops) for main access.

Both sessions run under your Windows account and share access to files. The [setup guide](child/README.md#chrome) includes a separate Chrome shortcut for persistent browser profiles.

### From PowerShell to Notepad

![A terminal launches Notepad, types a short note, saves the file and closes its tab](docs/media/notepad.gif)

Run the [Notepad example](examples/notepad.py) after installing the Windows client. It opens a new temporary file, uses MCP to type and save a note, checks the file on disk and closes the demo tab. The terminal prints the saved path. Keep the keyboard and mouse idle during the demo. No model or API key is needed.

```powershell
uv run python examples/notepad.py
```

### Describe a gesture with `act`

![Dexter moving the pointer to Save draft in an editor](docs/media/gesture.gif)

Ask your agent to find the draft editor, inspect it and click **Save draft**. The first model action starts the local WSL worker. Ask for `warmup` before inspecting the window to overlap startup with other work.

### Use image coordinates with `drag`

![Moving a task card from To do to Done](docs/media/drag.gif)

When the target is already visible, use the direct tools. Screenshots, clicks, drags, typing and key combinations work on Windows without loading a model or starting WSL.

## Install

### 1 · Windows client

Use Git and [uv](https://docs.astral.sh/uv/) in PowerShell on an interactive Windows desktop.

```powershell
git clone https://github.com/mdrzn/windows-computer-use-mcp.git
cd windows-computer-use-mcp
uv sync --locked --python 3.11
uv run --locked python tests/stdio_check.py
(Resolve-Path .venv\Scripts\windows-computer-use-mcp.exe).Path
```

The check starts a local MCP process and verifies the 14 tools. Save the executable path for your client configuration. For direct tools only, skip to [Connect your agent](#connect-your-agent).

### 2 · Optional local model

The managed worker uses the default WSL2 distribution, an NVIDIA GPU with CUDA available inside WSL, Git and a separate Linux installation of uv. Run these commands **inside WSL**. If you already have a compatible checkout, keep it and verify its version first.

```bash
nvidia-smi
git clone https://github.com/Steelman-Labs/dexter.git ~/dexter
cd ~/dexter
git checkout 92e4d53e40e5eaf059d5b615927f03422083dc7c
cd server
uv sync --locked --python 3.13
.venv/bin/python -c "from dexter_server.runner import download_model_dir; print(download_model_dir())"
```

The last command downloads the [model weights](https://huggingface.co/SteelmanLabs/Dexter-1-0.8B) ahead of the first call. A first-time download can exceed the client's tool timeout. The Windows package pins the matching protocol dependency in `uv.lock`.

## Connect your agent

Replace the example executable path with the one from installation. WSL clients use the mounted path, e.g. `/mnt/c/projects/windows-computer-use-mcp/.venv/Scripts/windows-computer-use-mcp.exe`. Run the Windows executable even when your agent runs inside WSL.

**Codex** · in `~/.codex/config.toml`

```toml
[mcp_servers.windows-computer-use-mcp]
command = 'C:\projects\windows-computer-use-mcp\.venv\Scripts\windows-computer-use-mcp.exe'
args = ["mcp"]
startup_timeout_sec = 30
tool_timeout_sec = 240
```

**Claude Code** · from the Windows checkout in PowerShell

```powershell
claude mcp add --scope user windows-computer-use-mcp -- (Resolve-Path .venv\Scripts\windows-computer-use-mcp.exe).Path mcp
```

Restart the client and try a read-only request first.

> Use Windows Computer Use MCP to list windows. Take a screenshot of my blank editor and tell me which controls you can see. Do not send input.

## Optional remote access

Run Codex or Claude Code on Linux while the Windows PC handles desktop input and local inference. The [Tailscale bridge](remote/README.md) uses mutual TLS, separate client certificates, a read-only mode and a local pause switch. It is disabled by default.

## Tool reference

| Tool | Purpose |
| --- | --- |
| `windows` | List visible window IDs, process names, sizes and titles. |
| `screenshot` | Focus a window and return its image. Optional region is `[left, top, width, height]` in physical pixels relative to the visible window. |
| `move`, `click`, `double_click` | Point or click in the most recent image. Right-click with `button="right"`. |
| `drag` | Hold the left button from `x,y` to `end_x,end_y`. |
| `scroll` | Send wheel notches at a point. Positive values scroll up. |
| `type_text`, `press_keys` | Type Unicode or send a chord such as `["ctrl","a"]`. |
| `batch` | Run up to 12 direct steps in one stable window and return a final screenshot. |
| `act` | One short English gesture. Use `until="done"` for scrolling or hovering. Default gesture timeout is 15 s after setup. |
| `warmup` | Start loading Dexter in the background without taking a screenshot. |
| `status` | Show worker phase, load time, PyTorch reserved VRAM, idle countdown, JPEG acceleration and recent gesture timings. |
| `close` | Request shutdown of the managed worker when free. |

Use an exact window ID when names are ambiguous. After a crop, coordinates start at the top left of **the returned image**. A full-window result resets that origin. Moving a window updates its origin automatically. Resizing requires another screenshot.

For repeated captures, pass the last full `frame` token as `since` to `screenshot`, `batch` or `act`. With a matching baseline, an unchanged frame returns text only. A small change returns a padded patch with its offset. **Add the offset to patch coordinates** before calling pointer tools. Explicit region crops still use their own image origin. Omit `since` for a fresh full image.

With [Windows automation](docs/automation.md#one-off-sequences) on an approved main desktop, use `ui_sequence` for local waits, named clicks and keystrokes, or `ui_preview` for numbered targets.

Example arguments for `batch` after inspecting an empty text editor with a focused field.

```json
{
  "window": "123456",
  "steps": [
    {"op": "type_text", "text": "Release notes"},
    {"op": "press_keys", "keys": ["enter"]},
    {"op": "type_text", "text": "Check the Windows build."}
  ]
}
```

## Control and privacy

- Use a trusted client in an unlocked session. Input is real and can modify data. Supervise actions and confirm irreversible operations yourself. A failed batch can leave earlier steps applied.
- Only one client can control the desktop at a time. Conflicting calls return busy. Moving the mouse more than three physical pixels from the expected point interrupts a gesture at the next check. There is no system-wide emergency stop.
- Capture reads visible desktop pixels inside the chosen rectangle. Overlays and notifications in that area can appear. Keep sensitive windows clear. The client receives returned images and window titles and may forward them to its own provider.
- The model receives JPEG frames at a target of 30 Hz through a loopback WebSocket. The default worker is local and unauthenticated. Keep the port private and use a trusted machine. The worker stops after five idle minutes by default.
- The model can miss targets. Unusual aspect ratios can produce a smaller crop. A target outside the visible window, a focus change or an overlapping window can stop input. Check the current state before repeating an interrupted action.

## Performance

On a Windows PC with an RTX 4070 Ti SUPER and the model already downloaded, the local server was ready in **8.7–16.6 seconds** across three timed launches. Startup depends on the filesystem cache and system load. The first gesture at each new capture size also requires a model probe.

| Measurement | Observed |
| --- | ---: |
| Windows launch to listening port, three runs | 8.7 s, 11.7 s, 16.6 s |
| WSL model load alone on a separate first run | 22.9 s |
| PyTorch reserved VRAM after loading | 2,226 MiB |
| BGRA to RGB conversion per 2462 × 1945 test frame | 7.4 ms |
| Gesture loop for “Click Continue” after setup, 1440 × 900 test image | 0.45–0.52 s |

The worker skips random weight initialization during strict checkpoint loading. In a local comparison, all 490 parameter and buffer hashes matched the standard load. The fast path is scoped to the worker process. Set `DEXTER_FAST_LOAD=0` for standard initialization.

For a reproducible end-to-end inference check, run `uv run python tests/probe.py` on Windows with the model installed. It generates an image in memory, intercepts input and prints the predicted destination and timings for two independent connections. Response time includes transport and scheduling.

## Configuration

Set environment variables on the Windows MCP process before startup.

| Variable | Default | Effect |
| --- | --- | --- |
| `DEXTER_PORT` | `8765` | Local worker port |
| `DEXTER_IDLE_S` | `300` | Idle seconds before shutdown. Zero disables the timer. |
| `DEXTER_FAST_LOAD` | `1` | Strict accelerated model load |
| `DEXTER_SHOT_MAX` | `1568` | Longest edge of an MCP screenshot |
| `DEXTER_WIN_LOGS` | `%LOCALAPPDATA%\dexter-win\logs` | Rotating client logs |
| `DEXTER_WSL_CMD` | unset | Trusted custom WSL launch command. Custom servers manage their own lifetime. |

## Troubleshooting

| Symptom | Check |
| --- | --- |
| No tools after install | Restart the client. Verify the absolute executable path with the stdio check above. |
| Model fails to start | Check `%LOCALAPPDATA%\dexter-win\8765\startup.log`, the default WSL distribution, GPU access and `~/dexter/server/.venv`. |
| Window missing | Restore the window and use its ID. Run the target and the client at the same privilege level. |
| Repeated capture failure | The client recreates the GDI context once. Check that the session is unlocked and the window is visible. |
| Busy or focus lost | Let the current gesture finish and inspect the window again. |

## Development

```powershell
uv run python -m unittest discover -s tests -v
uv run python tests/stdio_check.py
```

Optional checks include `tests/window_check.py` for three real captures of a temporary Tk window and `tests/stdio_check.py --warmup` for the worker lifecycle. The latter starts and stops the model. Use a separate port for testing.

[Contributing](CONTRIBUTING.md)

## License

Windows Computer Use MCP is licensed under the [GNU Affero General Public License v3.0 only](LICENSE). Commercial use is permitted. If you modify the program and let users interact with that version over a network, offer those users the corresponding source as required by section 13.

Independent Windows client for [Steelman Labs' Dexter-1](https://github.com/Steelman-Labs/dexter). Upstream server code and model weights are distributed separately.
