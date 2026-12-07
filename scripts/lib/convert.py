"""Convert slide decks and other Office files to PDF with whatever the computer already has.

Claude reads a PDF page as an image plus its text, so a PDF lets source-reader see a deck's diagrams,
charts and layout, not just its words. Rendering slides needs a real presentation app; Python's
standard library has none, so this tries, in order, the apps each system usually has:

- macOS:   Keynote (free with every Mac, driven by `osascript`), then LibreOffice
- Windows: Microsoft PowerPoint, driven by PowerShell (built into Windows); then LibreOffice
- Linux:   LibreOffice (preinstalled on most desktop distributions)

The first one that produces a PDF wins. Set AKASHA_CONVERTERS (for example "soffice" or
"keynote,powerpoint,soffice") to choose or reorder them. Keynote opens briefly while it works, and
macOS asks once for permission to let Terminal or Claude Code control it.

PowerPoint for Mac is left out unless AKASHA_CONVERTERS names it: it is sandboxed and asks
"Grant File Access" for every file it is sent, which turned a batch of decks into a stream of
dialogs in the first real trial. When it is named, files are staged inside its own sandbox
container, where it may read and write without asking.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

__all__ = ["ConvertError", "available", "report", "to_pdf", "CONVERTERS"]

TIMEOUT = 300
KEYNOTE_APPS = [Path("/Applications/Keynote.app"), Path.home() / "Applications" / "Keynote.app"]
POWERPOINT_MAC_APPS = [Path("/Applications/Microsoft PowerPoint.app")]
# Apps are found by name pattern as well (e.g. "Keynote Creator Studio.app"), then by bundle id through
# Spotlight, and AppleScript addresses the app found by its path, so renamed editions work.
MAC_APP_DIRS = [Path("/Applications"), Path.home() / "Applications"]
KEYNOTE_PATTERN = "Keynote*.app"
POWERPOINT_PATTERN = "Microsoft PowerPoint*.app"
KEYNOTE_ID = "com.apple.iWork.Keynote"
POWERPOINT_ID = "com.microsoft.Powerpoint"
POWERPOINT_CONTAINER = Path.home() / "Library" / "Containers" / "com.microsoft.Powerpoint" / "Data" / "tmp"
SOFFICE_PATHS = [Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
                 Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")]
KEYNOTE_FORMATS = {".ppt", ".pptx", ".pps", ".ppsx", ".key", ".odp"}
POWERPOINT_FORMATS = {".ppt", ".pptx", ".pps", ".ppsx", ".odp"}

KEYNOTE_SCRIPT = [
    "on run argv",
    "set src to POSIX file (item 1 of argv)",
    "set dst to POSIX file (item 2 of argv)",
    'tell application "{app}"',
    "set d to open src",
    "export d to dst as PDF",
    "close d saving no",
    "end tell",
    "end run",
]
POWERPOINT_MAC_SCRIPT = [
    "on run argv",
    'tell application "{app}"',
    "open (POSIX file (item 1 of argv))",
    "set p to active presentation",
    "save p in (POSIX file (item 2 of argv) as string) as save as PDF",
    "close p saving no",
    "end tell",
    "end run",
]
# 32 = ppSaveAsPDF. Paths come in through environment variables, so nothing needs shell quoting.
POWERPOINT_WIN_SCRIPT = (
    "$ErrorActionPreference = 'Stop'; "
    "$app = New-Object -ComObject PowerPoint.Application; "
    "try { $p = $app.Presentations.Open($env:AKASHA_SRC, $true, $false, $false); "
    "$p.SaveAs($env:AKASHA_DST, 32); $p.Close() } finally { $app.Quit() }"
)


class ConvertError(Exception):
    pass


def _first_existing(paths: list[Path]) -> Path | None:
    return next((p for p in paths if p.exists()), None)


def _mac_app(paths: list[Path], pattern: str, bundle_id: str) -> str | None:
    """Where a Mac app is: the usual paths, any app matching the name pattern in the Applications
    folders, then Spotlight by bundle id. None off macOS."""
    if not _osascript():
        return None
    found = _first_existing(paths)
    if found:
        return str(found)
    for folder in MAC_APP_DIRS:
        try:
            matches = sorted(folder.glob(pattern))
        except OSError:
            continue
        if matches:
            return str(matches[0])
    mdfind = shutil.which("mdfind")
    if not mdfind:
        return None
    try:
        out = subprocess.run([mdfind, f"kMDItemCFBundleIdentifier == '{bundle_id}'"],
                             capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return next((line for line in out.splitlines() if line.endswith(".app")), None)


def _keynote_app() -> str | None:
    return _mac_app(KEYNOTE_APPS, KEYNOTE_PATTERN, KEYNOTE_ID)


def _powerpoint_app() -> str | None:
    return _mac_app(POWERPOINT_MAC_APPS, POWERPOINT_PATTERN, POWERPOINT_ID)


def _soffice() -> str | None:
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    path = _first_existing(SOFFICE_PATHS)
    return str(path) if path else None


def _osascript() -> str | None:
    return shutil.which("osascript") if sys.platform == "darwin" else None


def _powershell() -> str | None:
    return (shutil.which("powershell") or shutil.which("pwsh")) if sys.platform.startswith("win") else None


def _run(cmd: list[str], env: dict | None = None) -> str:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT,
                              env={**os.environ, **(env or {})})
    except subprocess.TimeoutExpired as e:
        raise ConvertError("timed out") from e
    except OSError as e:
        raise ConvertError(str(e)) from e
    if done.returncode != 0:
        raise ConvertError((done.stderr or done.stdout).strip()[:300] or f"exit code {done.returncode}")
    return done.stdout


def _keynote(src: Path, dst: Path) -> None:
    args = []
    for line in KEYNOTE_SCRIPT:
        args += ["-e", line.replace("{app}", _keynote_app() or "Keynote")]
    _run([_osascript(), *args, str(src), str(dst)])


def _powerpoint_mac(src: Path, dst: Path) -> None:
    args = []
    for line in POWERPOINT_MAC_SCRIPT:
        args += ["-e", line.replace("{app}", _powerpoint_app() or "Microsoft PowerPoint")]
    _run([_osascript(), *args, str(src), str(dst)])


def _powerpoint_win(src: Path, dst: Path) -> None:
    _run([_powershell(), "-NoProfile", "-NonInteractive", "-Command", POWERPOINT_WIN_SCRIPT],
         env={"AKASHA_SRC": str(src), "AKASHA_DST": str(dst)})


def _libreoffice(src: Path, dst: Path) -> None:
    profile = dst.parent / "lo-profile"  # a private profile: works while LibreOffice is also open
    _run([_soffice(), "--headless", f"-env:UserInstallation={profile.as_uri()}", "--convert-to", "pdf",
          "--outdir", str(dst.parent), str(src)])
    produced = dst.parent / f"{src.stem}.pdf"
    if produced.exists() and produced != dst:
        produced.rename(dst)


# name -> (is it available here?, formats it handles, converter)
CONVERTERS = {
    "keynote": (lambda: bool(_keynote_app()), KEYNOTE_FORMATS, _keynote),
    "powerpoint": (lambda: bool(_powerpoint_app()) or bool(_powershell()),
                   POWERPOINT_FORMATS,
                   lambda s, d: _powerpoint_mac(s, d) if sys.platform == "darwin" else _powerpoint_win(s, d)),
    "soffice": (lambda: bool(_soffice()), None, _libreoffice),  # None: every format LibreOffice opens
}
DEFAULT_ORDER = {"darwin": ["keynote", "soffice"]}  # PowerPoint for Mac only by request: see above
OTHER_ORDER = ["powerpoint", "soffice"]


def _order() -> list[str]:
    chosen = os.environ.get("AKASHA_CONVERTERS")
    if chosen:
        return [name.strip() for name in chosen.split(",") if name.strip() in CONVERTERS]
    return DEFAULT_ORDER.get(sys.platform, OTHER_ORDER)


def _staging_parent(name: str) -> str | None:
    """Where to make the temporary folder: PowerPoint for Mac's sandbox, so it never asks for access."""
    if name == "powerpoint" and sys.platform == "darwin" and POWERPOINT_CONTAINER.parent.is_dir():
        POWERPOINT_CONTAINER.mkdir(exist_ok=True)
        return str(POWERPOINT_CONTAINER)
    return None


def report() -> list[str]:
    """One line per converter: where it was found, and whether this computer's default chain uses it."""
    where = {
        "keynote": _keynote_app(),
        "powerpoint": _powerpoint_app() or _powershell(),
        "soffice": _soffice(),
    }
    order = _order()
    lines = []
    for name in CONVERTERS:
        found = where[name]
        used = f"used, #{order.index(name) + 1}" if name in order else "not used (add it to AKASHA_CONVERTERS)"
        lines.append(f"{name}: {found} ({used})" if found else f"{name}: not found")
    return lines


def available(suffix: str) -> list[str]:
    """Converters usable here for this file type, in the order they'd be tried."""
    out = []
    for name in _order():
        is_available, formats, _ = CONVERTERS[name]
        if (formats is None or suffix.lower() in formats) and is_available():
            out.append(name)
    return out


def to_pdf(path: Path) -> tuple[bytes, str]:
    """(PDF bytes, name of the converter that made it). Raises ConvertError listing every attempt."""
    names = available(path.suffix)
    if not names:
        raise ConvertError("no app that can convert it to PDF was found (Keynote, PowerPoint or LibreOffice;"
                           " Keynote is free in the Mac App Store)")
    failures = []
    for name in names:
        with tempfile.TemporaryDirectory(prefix="akasha-", dir=_staging_parent(name)) as tmp:
            src = Path(tmp) / f"source{path.suffix.lower()}"  # a plain copy: odd names and spaces can't trip the apps
            shutil.copyfile(path, src)
            dst = Path(tmp) / "converted.pdf"
            try:
                CONVERTERS[name][2](src, dst)
            except ConvertError as e:
                failures.append(f"{name}: {e}")
                continue
            data = dst.read_bytes() if dst.is_file() else b""
            if data.startswith(b"%PDF"):
                return data, name
            failures.append(f"{name}: produced no PDF")
    raise ConvertError("; ".join(failures))
