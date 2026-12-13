# SPDX-License-Identifier: AGPL-3.0-only
# Create a distinct Start menu entry. The normal Chrome shortcut stays unchanged.
$ErrorActionPreference = 'Stop'
$exe = @($env:ProgramFiles, $env:LOCALAPPDATA, ${env:ProgramFiles(x86)}) |
    Where-Object { $_ } |
    ForEach-Object { Join-Path $_ 'Google\Chrome\Application\chrome.exe' } |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (!$exe) { throw 'Google Chrome was not found' }
$path = Join-Path ([Environment]::GetFolderPath('Programs')) 'Chrome Child.lnk'
if (Test-Path $path) { throw 'Chrome Child already exists. Keeping the existing shortcut.' }
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$shortcut.TargetPath = $exe
$profile = Join-Path $env:LOCALAPPDATA 'dexter-win\ChromeData'
$shortcut.Arguments = '--user-data-dir="' + $profile + '" --no-first-run --no-default-browser-check --start-maximized'
$shortcut.Save()
