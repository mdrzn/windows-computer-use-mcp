# SPDX-License-Identifier: AGPL-3.0-only
"""Windows.Media.Ocr. The fixed WinRT adapter receives PNG bytes on stdin only."""

import base64
import io
import json
import os
from pathlib import Path
import subprocess


_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.DataWriter,Windows.Foundation,ContentType=WindowsRuntime]
$async = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Length -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Wait-Operation($op, [type]$type) {
    $async.MakeGenericMethod($type).Invoke($null,@($op)).GetAwaiter().GetResult()
}
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (!$engine) { exit 2 }
$buf = [IO.MemoryStream]::new()
[Console]::OpenStandardInput().CopyTo($buf)
$stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
$writer = [Windows.Storage.Streams.DataWriter]::new($stream)
$writer.WriteBytes($buf.ToArray())
$null = Wait-Operation $writer.StoreAsync() ([uint32])
$null = $writer.DetachStream()
$stream.Seek(0)
$decoder = Wait-Operation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Wait-Operation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$result = Wait-Operation ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$lines = @(foreach ($line in $result.Lines) {
    $words = @(foreach ($word in $line.Words) {
        $r = $word.BoundingRect
        @{text=$word.Text; x=$r.X; y=$r.Y; w=$r.Width; h=$r.Height}
    })
    @{words=$words}
})
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::Write((ConvertTo-Json -InputObject $lines -Depth 6 -Compress))
"""


def recognize(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    command = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [
            str(command),
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-EncodedCommand",
            base64.b64encode(_SCRIPT.encode("utf-16le")).decode("ascii"),
        ],
        input=buf.getvalue(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=10,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode:
        raise RuntimeError("Windows OCR unavailable")
    return json.loads(result.stdout)


def matches(lines, names, origin):
    """Match contiguous whole words on one line. Never choose between duplicates."""
    result = {}
    for name in names:
        wanted = name.casefold().split()
        for line in lines:
            words = line["words"]
            for i in range(len(words) - len(wanted) + 1):
                span = words[i : i + len(wanted)]
                if [w["text"].casefold() for w in span] != wanted:
                    continue
                left, top = min(w["x"] for w in span), min(w["y"] for w in span)
                right = max(w["x"] + w["w"] for w in span)
                bottom = max(w["y"] + w["h"] for w in span)
                result[name] = (
                    {"ambiguous": True}
                    if name in result
                    else dict(
                        x=origin[0] + round((left + right) / 2),
                        y=origin[1] + round((top + bottom) / 2),
                        source="ocr",
                        box=[left, top, right, bottom],
                    )
                )
    return result
