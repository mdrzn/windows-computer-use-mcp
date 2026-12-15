# Optional Tailscale bridge

Run your MCP client on Linux and keep Windows input, window capture and Dexter inference on the desktop. Direct tools work without WSL. The default local stdio server never opens the bridge. Start it separately in the signed-in Windows account.

```text
Linux MCP client ── stdio ── stdio.py
                                │
                  Tailscale + mutual TLS
                                │
Windows desktop ── tools ── dexterwin.bridge
```

The adapter lists the tools from a local catalog. Each call opens a separate authenticated TLS 1.3 connection. A successful tool listing alone does not establish that the PC is reachable. Use `status` for that check. The adapter does not replay interrupted input.

## Choose the Windows desktop

For main by default with Windows approval and 21 optional desktop-wide tools, see the [automation guide](../docs/automation.md).

By default the bridge controls its current desktop. For a separate pointer and keyboard, follow the [child session guide](../child/README.md) and add a top-level `"desktop": "child"` field to the Windows `bridge.json`. Restart the bridge on the console. Verify that `status` reports `"desktop": "child"`. Closing the viewer makes the child unavailable to every account. Only the Windows operator can change the route by editing the configuration and restarting the bridge.

For [both desktops](../child/README.md#allow-both-desktops), use `"desktop": "choose"` on Windows. The child remains the default. Main access requires a local confirmation for that client session. Read-only clients cannot request the main desktop in this mode. Generate the matching tool catalog with `uv run --locked python -m dexterwin.bridge catalog choose` in step 4, copy it to each adapter as `tools.json`, then restart the adapters. Keep the original `catalog` command for current or child-only mode.

## Before enabling

Use only with trusted accounts and machines. An account with full control can interact with applications signed into the Windows desktop. Even a read-only client can focus windows and see titles, overlays and private content. A Linux administrator can access credentials held by local users. Keep the two machines on a private tailnet, restrict the network policy and firewall to the two devices, and keep both private keys out of Git.

Use a separate certificate per Linux account. Each machine must trust the exact public certificate of the other endpoint. No shared certificate authority is required. Only exchange the public PEM files through an authenticated channel. The examples below use documentation placeholders within the Tailscale IPv4 range.

## Windows host

1. Complete the [Windows installation](../README.md#install). Set up a user-private directory at `%LOCALAPPDATA%\dexter-win\remote`. Restrict it to your Windows account and SYSTEM. Create a `clients` subdirectory.
2. Generate a TLS server key and a self-signed certificate with your Windows Tailscale IPv4 address as an IP subject alternative name and the server authentication usage. With OpenSSL installed, run the following from the private directory, substituting your address.

```powershell
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 365 -keyout server.key -out server.pem -subj /CN=windows-mcp -addext "subjectAltName=IP:100.64.1.1" -addext extendedKeyUsage=serverAuth -addext basicConstraints=critical,CA:FALSE
```

3. Save this as `bridge.json` in the private directory. Use the actual host and peer addresses. The peer is the only Linux device accepted. Start with read-only access. Setting `read_only` to JSON `false` grants all 14 tools, including real mouse and keyboard input.

```json
{
  "host": "100.64.1.1",
  "peer": "100.64.1.2",
  "port": 18769,
  "clients": {"demo": {"read_only": true}}
}
```

4. From the repository directory, export the tool catalog for the Linux adapter. Regenerate it after upgrades.

```powershell
uv run --locked python -m dexterwin.bridge catalog | Set-Content -Encoding ascii "$env:LOCALAPPDATA\dexter-win\remote\tools.json"
```

## Linux adapter

Use a private directory owned by the account running Codex or Claude Code. Copy [stdio.py](stdio.py), the generated `tools.json` and the public `server.pem` into that directory. The adapter needs Python 3.11 or later and uses the standard library. Generate the client credentials **on Linux**, substituting a distinct name for each account.

```bash
umask 077
mkdir -p ~/.local/share/windows-remote
cd ~/.local/share/windows-remote
chmod 700 .
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 365 -keyout client.key -out client.pem -subj /CN=windows-mcp-demo -addext extendedKeyUsage=clientAuth -addext basicConstraints=critical,CA:FALSE
printf '%s\n' '{"host":"100.64.1.1","port":18769}' > endpoint.json
```

Transfer the public `client.pem` to `clients\demo.pem` on Windows. The filename stem must match the entry in `bridge.json`. Check certificate fingerprints on both machines. Plan to rotate the certificates before expiration.

## Start and verify

Allow inbound TCP on the chosen Windows port only on the Tailscale adapter, with the local and remote addresses matching the configuration. Avoid router port forwards. Start the bridge from the Windows checkout under the interactive, non-elevated user.

```powershell
uv run --locked python -m dexterwin.bridge
```

For automatic startup, use a Windows logon task with that same account and the checkout as the working directory. Launch `.venv\Scripts\pythonw.exe` with arguments `-m dexterwin.bridge`. The bridge retries the bind while the Tailscale address is unavailable.

On Linux, register the adapter in your preferred client.

```bash
codex mcp add windows-remote -- /usr/bin/python3 -I "$HOME/.local/share/windows-remote/stdio.py"
claude mcp add --scope user --transport stdio windows-remote -- /usr/bin/python3 -I "$HOME/.local/share/windows-remote/stdio.py"
```

Set a tool timeout of 240 seconds for slow model starts. Verify `status` from the client. The bridge rejects simultaneous calls, interrupted sessions, untrusted certificates, locked desktops and unknown tools. Read-only mode allows `windows`, `screenshot` and `status`. Use a fresh screenshot when changing agents.

## Local stop and revocation

To pause remote access, create an empty file named `paused` in the Windows private directory. The bridge checks it during calls and before sending input. Already delivered input cannot be undone. Delete that file locally to resume. The `active` file's modification time tracks recent remote activity other than status requests and can drive a local indicator. Calling `close` unloads the model and leaves the bridge running.

To revoke one account, stop the bridge, remove its configuration entry and public certificate, then restart. To disable remote access entirely, stop the task, disable automatic startup and remove the firewall rule. Local stdio tools continue to work independently.
