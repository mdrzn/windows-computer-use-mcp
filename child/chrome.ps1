# SPDX-License-Identifier: AGPL-3.0-only
# Register a manual, limited task for the viewer. Keep an existing Chrome Child profile.
$ErrorActionPreference = 'Stop'
$exe = @($env:ProgramFiles, $env:LOCALAPPDATA, ${env:ProgramFiles(x86)}) |
    Where-Object { $_ } |
    ForEach-Object { Join-Path $_ 'Google\Chrome\Application\chrome.exe' } |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (!$exe) { throw 'Google Chrome was not found' }
$path = Join-Path ([Environment]::GetFolderPath('Programs')) 'Chrome Child.lnk'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$profile = Join-Path $env:LOCALAPPDATA 'dexter-win\ChromeData'
if (Test-Path $path) {
    if ($shortcut.TargetPath -ne $exe -or $shortcut.Arguments -notmatch '^--user-data-dir="([^"]+)"( |$)') {
        throw 'Unrecognized Chrome Child shortcut. No changes made.'
    }
    $profile = [IO.Path]::GetFullPath($Matches[1])
    if (!( $profile.StartsWith("$env:LOCALAPPDATA\", [StringComparison]::OrdinalIgnoreCase)) -or
        (Split-Path $profile -Leaf) -ne 'ChromeData') { throw 'Unexpected Chrome data directory' }
}
$options = '--user-data-dir="' + $profile + '" --no-first-run --no-default-browser-check --start-maximized'
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $exe -Argument $options
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances Parallel
Register-ScheduledTask -TaskName 'WindowsMCP-ChromeChild' -Action $action -Principal $principal -Settings $settings -Force | Out-Null
if (!(Test-Path $path)) {
    $shortcut.TargetPath = $exe
    $shortcut.Arguments = $options
    $shortcut.Save()
}
