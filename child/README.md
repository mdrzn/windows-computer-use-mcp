# A second Windows desktop for your agent

Keep working on the console while an MCP client uses its own pointer, keyboard focus and windows. This optional mode uses a [Windows Child Session](https://learn.microsoft.com/en-us/windows/win32/termserv/child-sessions) with a 1920 × 1080 desktop. The preview scales to fit your screen. You can minimize it while the agent works.

**Trust the client as much as your Windows account.** Both sessions share the same user, files, permissions and many settings. Startup programs may run twice. Some single-instance apps may activate a window on the console. Use a separate machine or VM for untrusted workloads.

## 1. Build the viewer

Complete the [Windows client setup](../README.md#install). Use Windows PowerShell from the repository root on x64 Windows with Child Sessions support, the Remote Desktop ActiveX control, .NET Framework 4.x and Task Scheduler. Tested on Windows 11. Keep the generated files together.

```powershell
.\child\build.ps1
```

If Child Sessions are disabled, enable the Windows feature once with administrator approval. Run the viewer itself as your normal user.

```powershell
Start-Process .\child\build\Viewer.exe -ArgumentList enable -Verb RunAs -Wait
Start-Process .\child\build\Viewer.exe
```

Sign in through the Windows dialog. The viewer connects locally with clipboard, drive and printer redirection disabled. It doesn't open inbound RDP or change firewall rules. Windows supports one active child at a time.

## 2. Connect an MCP client

Start the MCP server **on the console**, using the same executable as in the [client configuration](../README.md#connect-your-agent). Replace the argument `mcp` with `child`.

```toml
[mcp_servers.windows_child]
command = 'C:\projects\windows-computer-use-mcp\.venv\Scripts\windows-computer-use-mcp.exe'
args = ["child"]
```

If you want the agent restricted to this route, remove any other desktop-control entries from that client's configuration. For the [Tailscale bridge](../remote/README.md), set the top-level `"desktop": "child"` in the private Windows `bridge.json` and restart the bridge. All bridge accounts use that route. The client cannot switch it per request.

1. Open a test app inside the viewer.
2. Ask the agent to call `status` and check for `"desktop": "child"`. Then call `windows` and inspect a screenshot of that app.
3. Close the viewer. A new `windows` call should report that the child is unavailable. Reopen it and request a fresh screenshot before continuing.

Closing the viewer disconnects the session. Signing out inside the viewer ends it and closes its applications. Save work first. To undo the feature change, sign out of the child and run the enable command with `disable` in place of `enable` only if you enabled it for this project.

## Allow both desktops

For main by default with Windows approval and 21 optional desktop-wide tools, see the [automation guide](../docs/automation.md).

Use `args = ["choose"]` instead of `["child"]` for local stdio. For remote use, follow the [bridge instructions](../remote/README.md#choose-the-windows-desktop). Each desktop tool gets an optional `desktop` parameter.

| Request | Behavior |
| --- | --- |
| `status()` or `windows()` | Always targets the child, even during an approved main session |
| `status(desktop="main")` | Asks the Windows user for permission on the console |
| `windows(desktop="main")` | Lists main windows only while approval is valid |
| `screenshot(window="…", desktop="main")` | Takes a fresh main screenshot after approval |

Only request main access when the user explicitly asks for it. No response within 30 seconds counts as a refusal. Approval lasts 30 minutes from confirmation for one local server process or one remote account and client session. A new approved remote session replaces the previous grant. Call `release_main()` when the task ends to revoke your session’s approval immediately. This leaves the child running. Local approval ends with the MCP process. The updated Linux adapter attempts to release approval on normal shutdown. If the connection drops, the bridge is busy or the adapter is killed, the original deadline still applies. Remote read-only accounts stay on the child. Keep the existing pause switch available.

Desktop selection is explicit on **each** tool call. Always inspect the target again after switching. The child never needs to be connected for an explicitly approved main request. Use `child` mode to disable main requests entirely. The dialog is an operator check for trusted clients, not a security boundary against other software running under your account.

## Chrome

Run `.\child\chrome.ps1` once as the Windows user to register a limited, on-demand task. Use **Open Chrome Child** in the viewer to launch Chrome inside the active child. If you already have a compatible Chrome Child shortcut, the task reuses its data directory. Otherwise setup adds **Chrome Child** to Start. Use the Start shortcut inside the child only. Avoid pinning the browser to the shared taskbar. A generated pin may omit the custom data directory. The shortcut is visible in both sessions and launches Chrome wherever you click it. New profiles default to `%LOCALAPPDATA%\dexter-win\ChromeData`. The usual Chrome shortcut stays unchanged.

Add profiles and sign in manually. With multiple profiles, enable **Show on startup** in Chrome's picker. Browser sessions remain independent. [Chrome instances cannot share a live data directory](https://chromium.googlesource.com/chromium/src/+/main/docs/user_data_dir.md). No profile files are copied or merged.

## How routing works

The first call uses a temporary [interactive task](https://learn.microsoft.com/en-us/windows/win32/taskschd/registeredtask-runex) to start a limited Python worker in the active child. It exchanges JSON over an authenticated Windows named pipe. The task registration and one-use key file are removed after startup. The worker uses its own Windows environment, so set any custom Dexter paths for the Windows user.

The router checks the session before dispatch and during calls. It returns an error on interruption and never retries a gesture or falls back to the console. A partially completed action can still have effects. The bridge keeps its existing client permissions, pause switch and owner checks.

Child mode filters window targets by session and excludes Task Manager, common terminals and several administrative tools. It rejects Windows-key combinations and Ctrl+Shift+Esc. These checks reduce accidental input. They cannot prevent a trusted app from launching another process or accessing shared files. Other windows can also overlap a screenshot. Keep sensitive content out of the child.
