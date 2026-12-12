"""akashactl drop: put text, a link or a file into inbox/ safely (used by the Telegram bot and fetchers).

inbox/ is the drop zone, so this is the only write outside the plan path. It never overwrites,
never writes outside inbox/, sanitises names, and caps sizes. Nothing is committed: inbox/ is
git-ignored, and the next capture copies the file into .raw/.
"""

from __future__ import annotations

import datetime
import os
import re
from pathlib import Path

from .vault import Vault

__all__ = ["DropError", "drop_text", "drop_url", "drop_bytes", "safe_name", "MAX_BYTES"]

MAX_BYTES = 50 * 1024 * 1024
NAME_RE = re.compile(r"[^a-z0-9]+")
EXT_RE = re.compile(r"\.[a-z0-9]{1,10}")


class DropError(Exception):
    pass


def safe_name(hint: str, ext: str, now: datetime.datetime | None = None) -> str:
    """'2026-12-02-1405-short-slug.ext' from any hint; the extension is lowercased and checked."""
    now = now or datetime.datetime.now()
    slug = NAME_RE.sub("-", hint.lower()).strip("-")[:48].strip("-") or "item"
    ext = ext.lower()
    if not EXT_RE.fullmatch(ext):
        ext = ".bin"
    return f"{now:%Y-%m-%d-%H%M%S}-{slug}{ext}"


def _write_new(vault: Vault, name: str, data: bytes) -> Path:
    if not data:
        raise DropError("nothing to save (empty)")
    if len(data) > MAX_BYTES:
        raise DropError(f"too large ({len(data)} bytes; limit {MAX_BYTES})")
    inbox = vault.root / "inbox"
    if inbox.is_symlink() or (inbox.exists() and not inbox.is_dir()):
        raise DropError("inbox/ must be a real folder")
    inbox.mkdir(exist_ok=True)
    stem, ext = os.path.splitext(name)
    for n in range(1000):
        target = inbox / (name if n == 0 else f"{stem}-{n}{ext}")
        try:
            with open(target, "xb") as f:  # create-only: never replace an existing inbox file
                f.write(data)
            return target
        except FileExistsError:
            continue
    raise DropError("could not find a free file name in inbox/")


def drop_text(vault: Vault, text: str, hint: str | None = None, now: datetime.datetime | None = None) -> Path:
    text = text.strip()
    if not text:
        raise DropError("nothing to save (empty)")
    return _write_new(vault, safe_name(hint or text[:40], ".txt", now), (text + "\n").encode("utf-8"))


def drop_url(vault: Vault, url: str, note: str | None = None, now: datetime.datetime | None = None) -> Path:
    """Save a link as a .url file; a comment sent with it goes in an [Akasha] Note= line, so it travels
    with the link (fetch adds it to the fetched text) instead of becoming a separate, unreadable source."""
    url = url.strip()
    if not re.fullmatch(r"https?://\S+", url):
        raise DropError(f"not a web link: {url!r}")
    hint = re.sub(r"^https?://(www\.)?", "", url)[:40]
    content = f"[InternetShortcut]\r\nURL={url}\r\n"
    note = " ".join((note or "").split())[:500]
    if note:
        content += f"\r\n[Akasha]\r\nNote={note.replace('%', '%%')}\r\n"
    content = content.encode("utf-8")
    return _write_new(vault, safe_name(hint, ".url", now), content)


def drop_bytes(vault: Vault, data: bytes, original_name: str, now: datetime.datetime | None = None) -> Path:
    stem, ext = os.path.splitext(os.path.basename(original_name or "file"))
    return _write_new(vault, safe_name(stem, ext or ".bin", now), data)
