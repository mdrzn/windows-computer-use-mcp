# SPDX-License-Identifier: AGPL-3.0-only
$ErrorActionPreference = 'Stop'
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$out = Join-Path $PSScriptRoot 'build'
New-Item -ItemType Directory -Force $out | Out-Null
Push-Location $out
try {
    & $csc /nologo /target:exe ..\Interop.cs
    if ($LASTEXITCODE) { throw 'Interop compilation failed' }
    .\Interop.exe
    if ($LASTEXITCODE) { throw 'RDP type library import failed' }
    & $csc /nologo /target:winexe /r:Rdp.dll ..\Viewer.cs
    if ($LASTEXITCODE) { throw 'Viewer compilation failed' }
    Write-Output (Join-Path $out 'Viewer.exe')
} finally {
    Pop-Location
}
