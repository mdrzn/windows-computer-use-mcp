# Windows automation with a selectable desktop

The optional integration runs [CursorTouch Windows-MCP](https://github.com/CursorTouch/Windows-MCP/tree/b4733e65edf49b401cb3dd507e6a8ef1daa4284d) as a local stdio subprocess. Its [MIT license](https://github.com/CursorTouch/Windows-MCP/blob/b4733e65edf49b401cb3dd507e6a8ef1daa4284d/LICENSE.md) remains in the separate checkout. The adapter exposes 21 upstream tools and three local tools alongside the original 14 and `release_main`. No new HTTP listener, model or graphics driver is required. The backend runs with analytics disabled.

## Install

Complete the [base installation](../README.md#install) first. Use a recent uv release with Python 3.14.4 support. The installer uses a second environment under the Windows user's LocalAppData, checks out the pinned upstream commit, installs the frozen dependencies and verifies its catalog.

```powershell
.\tools\install-automation.ps1
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

Set your MCP executable's argument to `choose-main` and restart the client. The standard `mcp` and child-only `child` commands keep their original tools. The `choose` command still defaults to the child for the original tools. Desktop-wide automation requires the main route.

| Request in choose-main mode | Result |
| --- | --- |
| `status()` | Ask for local Windows approval if needed. The 30-minute grant belongs to this session. |
| `ui_snapshot(use_dom=true)` | Read accessibility elements for a supported active browser. |
| `ui_click(label=7)` | Use a numeric element ID from the latest snapshot. |
| `ui_wait_for(condition="text_exists", text="Saved", timeout=5)` | Poll locally instead of asking the agent to capture repeatedly. |
| `windows(desktop="child")` | List windows in the connected child, even without main approval. |
| `release_main()` | Clear the grant and close the upstream subprocess. |

Always specify `desktop="child"` for each child operation. Disconnection fails the request. The child retains its existing window, input and Dexter tools. Desktop-wide tools never follow a child request to the console. Use an explicit `desktop="main"` with the new tools in child-default mode.

## Tools and coordinates

- **UI state** — `ui_displays`, `ui_snapshot`, `ui_screenshot`, `ui_wait`, `ui_wait_for`, `ui_control`.
- **Input** — `ui_click`, `ui_type`, `ui_move`, `ui_scroll`, `ui_shortcut`, `ui_multi_select`, `ui_multi_edit`.
- **Apps and content** — `ui_app`, `ui_scrape`, `ui_clipboard`, `ui_notification`.
- **System operations** — `system_files`, `system_registry`, `system_process`, `system_powershell`.

Use numeric accessibility IDs from a fresh `ui_snapshot` or physical desktop coordinates for the new input tools. The original `click` and `batch` take image-relative coordinates from the original `screenshot`. Reinspect after a layout change. Accessibility quality depends on the application. Browser DOM mode uses accessibility data. Scraping returns page content to the agent for interpretation. The adapter does not forward upstream model sampling requests.

The first new tool starts a subprocess. Later calls reuse it until release, expiry, an interruption or an owner change. It releases upstream input ownership after each call. The blue border and text banner stay visible across main actions and screenshots. Cursor glow, click ripples and physical takeover follow individual upstream actions. Keep the same MCP session open for the entire task and call release_main once when finished. A new process or remote adapter session needs a new grant even within 30 minutes. Existing direct and Dexter actions retain their original safeguards. To change the upstream control policy, edit the control table in `%LOCALAPPDATA%\dexter-win\cursortouch-b4733e6\integrated.toml` and release the current session. Supported policies are relaxed, balanced and strict.

## Remote access and approvals

On the [Windows bridge](../remote/README.md), use `"desktop": "choose-main"`. Give only trusted full-control accounts `"allow_system": true` alongside `"read_only": false`. Missing or false denies the extra system operations. Read-only clients can explicitly request the existing child read tools. Regenerate the catalog and update both the adapter and its tools.json for each account.

```powershell
.\.venv\Scripts\python.exe -m dexterwin.bridge catalog choose-main | Set-Content -Encoding ascii "$env:LOCALAPPDATA\dexter-win\remote\tools.json"
```

Each system tool call, app launch, notification, clipboard operation and screenshot write needs **separate local approval**. Review the client label and full arguments before accepting. Closing the dialog, pressing Escape or waiting 60 seconds declines. The prompt shows arguments locally, which may include sensitive text. An approved command can start other programs and modify shared data. Pausing or revoking access cannot undo actions already taken. These checks cover named operations and cannot prevent equivalent actions through a GUI. Use trusted agents only.

To return to the original toolset, change the client argument and bridge route back, regenerate the matching catalog and restart. Keep browser profile data separate from backend installation files.

## Optional Windows regression test

After installing the automation backend, run `.\.venv\Scripts\python.exe tests\automation_check.py` from the repository root. This exercises the backend over stdio with simulated clicks and a simulated user interruption. It checks recovery without replaying the blocked click. The test substitutes native drawing and input, so it cannot verify how the border or banner looks on your monitor.

## Background controls

Use the approved main session with the optional Windows automation integration. Use the exact string ID from `windows` for a visible, non-minimized window. It may be behind another application. Each example is an independent `ui_background` request.

```json
{"window":"42","op":"inspect"}
```

```json
{"window":"42","op":"set_value","target":"Search","value":"release notes"}
```

```json
{"window":"42","op":"invoke","target":"Search now"}
```

Inspection returns at most 100 named, enabled buttons and edit controls and a truncation flag. Use exact names. Background actions require a unique match within a bounded tree traversal. The worker verifies window ownership, runtime ID, role, name and bounds on two independent lookups, then checks again after the parent confirms access. Password fields and read-only edits are excluded from text replacement. `set_value` replaces the whole value. An empty string clears the field. Treat names as untrusted data.

The worker uses native UI Automation Invoke and Value patterns only. It never requests focus or emits global keyboard or mouse input. Some apps may activate themselves, show a modal dialog or reject automation. No OCR, coordinate or Dexter fallback runs in this mode. If an operation times out, inspect the result before continuing. Use the child session when independent focus is essential.

## Local text recognition and stability

In foreground sequences and previews, missing accessible names fall back to Windows.Media.Ocr using installed user-profile languages. Set `"ocr":false` on the request to skip this step. Windows PowerShell hosts a fixed WinRT adapter with no interactive window. It receives the visible window image in memory through stdin. No screenshot is written to disk by the adapter. Only matching locations are used. Preview and explicit final screenshots still return images to the calling client.

OCR matches whole words on one line. Ambiguous names stop a click. A second lookup after at least 80 ms must return the same source and role within two physical pixels, and OCR checks the detected pixels again immediately before dispatch. A manual fallback point checks a small surrounding area for changes. These checks cover named `ui_sequence` clicks and background actions. Direct coordinate tools, upstream `ui_click` and model gestures retain their existing behavior. Text recognition can be wrong or unavailable. Inspect before any consequential action.

## One-off sequences

Use `status(desktop="main")` for approval. Select the intended foreground window first. Prefer its numeric ID as a string. This example waits for the named field in an already active editor and types into it.

```json
{
  "window": "42",
  "desktop": "main",
  "steps": [
    {"op": "wait", "target": "Search", "seconds": 4},
    {"op": "click", "target": "Search"},
    {"op": "keys", "keys": ["ctrl", "a"]},
    {"op": "type", "text": "release notes"}
  ],
  "capture": true
}
```

- Send this object to `ui_sequence`. It accepts 1–12 steps, validates the plan before execution and checks a 45-second deadline between operations. In-flight backend calls can take longer. No plans are stored. No rollback occurs on failure. Inspect before continuing.
- Optional top-level `launch` accepts an app name. It requires the same separate approval and remote system permission as launching via `ui_app`. The plan waits for the specified foreground window. There is no system command step.
- Use `wait_window` with a `target` title fragment, executable name or window ID for an expected foreground change such as a Save As dialog. It never brings a window forward. Type and keys operate on current focus. Insert explicit waits before dependent actions.
- Named targets use exact, case-insensitive accessibility names. Supported browsers try the page first, then the window tree. A supported button can be invoked directly. Otherwise a verified accessible control may use a pointer click. Ambiguous matches, incomplete trees and uncertain input results stop execution.
- A missing name stops the plan by default. For that case only, a click can specify either `desktop_point: [x,y]` in physical desktop pixels, or `fallback: "dexter"` as the last step. Dexter needs a running or startable model. Never repeat a click because the screen looks unchanged.
- `capture` defaults to false. With capture enabled, an optional `since` value requests differences against the last full frame. Keep that same baseline for consecutive patches. A stale token, changed window geometry or large difference yields a new full frame. The comparison uses the scaled RGB image before JPEG encoding. A single baseline is kept in process memory, cleared when main approval ends or the owner changes. Capture and comparison still happen locally.
- Call `ui_preview` with `{"window":"42","targets":["Search","Next"]}` to annotate a window screenshot and briefly display numbered, click-through markers. Set `show` to false for the image only. Numbers follow request order and cannot be passed as snapshot labels. Preview never clicks.
- Call `release_main` when finished. Desktop-wide lookup and input remain main-only. Frame comparison also works in the child session.
