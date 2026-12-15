# SPDX-License-Identifier: AGPL-3.0-only
# Run after the regular Windows setup, using a current release of uv.
$ErrorActionPreference = 'Stop'
$revision = 'b4733e65edf49b401cb3dd507e6a8ef1daa4284d'
$root = Join-Path $env:LOCALAPPDATA 'dexter-win\cursortouch-b4733e6'
$python = Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'
if (!(Test-Path $python)) { throw 'Set up the base Windows MCP client first.' }
if (!(Test-Path $root)) {
    git clone --no-checkout https://github.com/CursorTouch/Windows-MCP.git $root
    if ($LASTEXITCODE) { throw 'Could not clone CursorTouch' }
    git -C $root checkout --detach $revision
    if ($LASTEXITCODE) { throw 'Could not check out pinned revision' }
}
if (!(Test-Path "$root\.git") -or (git -C $root rev-parse HEAD) -ne $revision -or
    (git -C $root status --porcelain --untracked-files=no)) {
    throw 'Existing backend does not match the clean pinned checkout. Leaving it unchanged.'
}
Push-Location $root
try {
    uv sync --frozen --no-dev --python 3.14.4
    if ($LASTEXITCODE) { throw 'Could not create the separate Python environment' }
    & $python -I -m dexterwin.automation
    if ($LASTEXITCODE) { throw 'Could not verify automation tools' }
} finally { Pop-Location }
