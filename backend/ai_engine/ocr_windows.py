"""Text recognition with the engine built into Windows — offline, nothing to install.

An applicant's letter is confidential (invariant #7) and most of them arrive on
paper. ``Windows.Media.Ocr`` ships with Windows 10/11, reads Traditional Chinese
when that language is installed (it is on a Taiwanese Windows), runs on the CPU
and has no network path at all.

It is a WinRT API, which Windows PowerShell 5.1 can call without any extra
package; PowerShell 7 cannot. The image goes in through stdin and the words come
back through stdout, so the picture and its text are never written to disk and
never appear on a command line.

Reading order, spacing and paragraphs are rebuilt by ``ocr_text.py``; this module
only returns the words and where they stand.
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys
import threading
from pathlib import Path

from backend.ai_engine.ocr_text import OcrPage, OcrWord
from backend.shared.config import settings

ENGINE = "windows-ocr"


class WindowsOcrError(RuntimeError):
    """This machine cannot read the image; the message is safe to show and log
    (it never contains any of the text)."""


# Single quotes only: the script travels as one -Command argument.
#
# stdin : one image per line, base64.
# stdout: per image  "P <angle> <width> <height>", then one line per word
#         "W <line> <x> <y> <width> <height> <text>", tab separated.
#         "E <reason>" instead, when the image cannot be read.
_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$out = [Console]::OpenStandardOutput()
function Say([string]$s) { $b = [Text.Encoding]::UTF8.GetBytes($s + [char]10); $out.Write($b, 0, $b.Length) }
try {
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  [void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
  [void][Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
  [void][Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime]
  [void][Windows.Storage.Streams.DataWriter, Windows.Storage.Streams, ContentType = WindowsRuntime]
  $asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
  function Await($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(); $t.Result }
  $lang = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]::new('LANGUAGE')
  $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
  if ($null -eq $engine) { Say 'E language'; exit 0 }
  if ('MODE' -eq 'probe') { Say 'OK'; exit 0 }
  $max = [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
  $in = New-Object IO.StreamReader([Console]::OpenStandardInput(), [Text.Encoding]::ASCII)
  while ($null -ne ($line = $in.ReadLine())) {
    if ($line.Length -eq 0) { continue }
    try {
      $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
      $writer = New-Object Windows.Storage.Streams.DataWriter($stream)
      $writer.WriteBytes([Convert]::FromBase64String($line)); $line = $null
      [void](Await ($writer.StoreAsync()) ([uint32]))
      [void]$writer.DetachStream()
      $stream.Seek(0)
      $dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
      $w = [double]$dec.PixelWidth; $h = [double]$dec.PixelHeight
      if ($w * $h -gt PIXELS) { Say 'E size'; continue }
      $best = $null; $score = -1
      foreach ($turn in 0, 1, 3, 2) {
        $k = 1.0
        if ([Math]::Max($w, $h) -lt 2200) { $k = 2.0 }
        $k = [Math]::Min($k, $max / [Math]::Max($w, $h))
        $tr = New-Object Windows.Graphics.Imaging.BitmapTransform
        $tr.ScaledWidth = [uint32][Math]::Round($w * $k); $tr.ScaledHeight = [uint32][Math]::Round($h * $k)
        $tr.InterpolationMode = [Windows.Graphics.Imaging.BitmapInterpolationMode]::Fant
        $tr.Rotation = [Windows.Graphics.Imaging.BitmapRotation]$turn
        $bmp = Await ($dec.GetSoftwareBitmapAsync(
          [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8, [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied,
          $tr, [Windows.Graphics.Imaging.ExifOrientationMode]::RespectExifOrientation,
          [Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $r = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
        $n = $r.Text.Length
        if ($n -gt $score) { $score = $n; $best = $r; $bw = $bmp.PixelWidth; $bh = $bmp.PixelHeight }
        $bmp.Dispose()
        if ($n -ge 160) { break }
      }
      $sb = New-Object Text.StringBuilder
      [void]$sb.Append('P').Append([char]9).Append([int]$best.TextAngle).Append([char]9).Append($bw).Append([char]9).Append($bh)
      $i = 0
      foreach ($l in $best.Lines) {
        foreach ($o in $l.Words) {
          $b = $o.BoundingRect
          [void]$sb.Append([char]10).Append('W').Append([char]9).Append($i)
          foreach ($v in $b.X, $b.Y, $b.Width, $b.Height) { [void]$sb.Append([char]9).Append([int]$v) }
          [void]$sb.Append([char]9).Append($o.Text)
        }
        $i++
      }
      Say $sb.ToString()
    } catch { Say 'E image' }
    finally { if ($stream) { $stream.Dispose() } }
  }
} catch { Say 'E engine' }
"""

_REASONS = {
    "language": "Windows has no text recognition for {lang}; add that language under Settings > Time & language",
    "image": "the image could not be opened",
    "size": "the image is too large",
    "engine": "Windows text recognition is not available",
}
# A 12-megapixel photo is 12e6; an A3 scan at 600 dpi is 70e6.
_MAX_PIXELS = 80_000_000


def _powershell() -> Path:
    """Windows PowerShell 5.1 by its full path (never whatever is first on PATH)."""
    root = os.environ.get("SystemRoot", r"C:\Windows")
    return Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"


def _run(mode: str, data: bytes, timeout: float) -> str:
    script = (
        _SCRIPT.replace("LANGUAGE", settings.OCR_WINDOWS_LANG)
        .replace("MODE", mode)
        .replace("PIXELS", str(_MAX_PIXELS))
    )
    try:
        done = subprocess.run(  # fixed program and script, the picture on stdin
            [str(_powershell()), "-NoProfile", "-NonInteractive", "-Command", script],
            input=data,
            capture_output=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise WindowsOcrError(f"text recognition took longer than {timeout:.0f} s") from exc
    except OSError as exc:
        raise WindowsOcrError("Windows PowerShell could not be started") from exc
    # stderr may quote the script; it is not logged and not shown.
    return done.stdout.decode("utf-8", errors="replace")


def _fail(reason: str) -> WindowsOcrError:
    text = _REASONS.get(reason, _REASONS["engine"])
    return WindowsOcrError(text.format(lang=settings.OCR_WINDOWS_LANG))


_available: bool | None = None
_available_lock = threading.Lock()


def is_available() -> bool:
    """Can this machine read OCR_WINDOWS_LANG? Asked once per process; never raises."""
    global _available
    with _available_lock:
        if _available is None:
            if sys.platform != "win32" or not _powershell().is_file():
                _available = False
            else:
                try:
                    _available = _run("probe", b"", 30.0).strip() == "OK"
                except WindowsOcrError:
                    return False  # a slow start is not a "no" for good
        return _available


def _parse(stdout: str, wanted: int) -> list[OcrPage]:
    pages: list[OcrPage] = []
    for row in stdout.splitlines():
        kind, _, rest = row.partition("\t")
        if kind == "P":
            angle, width, height = (int(v) for v in rest.split("\t"))
            pages.append(OcrPage(width=width, height=height, angle=angle))
        elif kind == "W" and pages:
            line, x, y, w, h, text = rest.split("\t", 5)
            pages[-1].words.append(OcrWord(int(line), int(x), int(y), int(w), int(h), text))
        elif row.startswith("E "):
            raise _fail(row[2:].strip())
    if len(pages) != wanted:
        raise _fail("engine")
    return pages


def read_images(images: list[bytes]) -> list[OcrPage]:
    """Words of each image (PNG or JPEG bytes), in the order given.

    One PowerShell process for the whole letter: starting it costs more than
    reading a page. Raises WindowsOcrError with a reason that is safe to show.
    """
    if not images:
        return []
    data = b"\n".join(base64.b64encode(i) for i in images) + b"\n"
    timeout = settings.OCR_WINDOWS_TIMEOUT_SEC * (1 + len(images)) / 2
    return _parse(_run("read", data, timeout), len(images))
