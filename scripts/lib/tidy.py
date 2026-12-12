"""Keep inbox/ to what still needs ingesting: move finished files to ingested/ (ADR-0019).

A file in inbox/ is finished once its exact bytes (matched by SHA-256) are in .raw/ and no longer
waiting: a source page cites it, it was replaced by a readable export, or it is a link whose text
was fetched. Those files move to ingested/, keeping their subfolders. If a file becomes waiting
again (say `akashactl undo` removed its source page), it moves back.

Nothing is deleted: .raw/ already holds an identical copy, and ingested/ keeps the original with its
name. Both inbox/ and ingested/ are outside git (ingested/ carries its own `.gitignore` of `*`), so
moves are not commits and `undo` doesn't see them; the next tidy puts things right instead.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from .capture import INBOX
from .pages import load_manifest, load_pages, waiting_hashes
from .vault import Vault, VaultError, write_lock

__all__ = ["TidyResult", "tidy", "INGESTED"]

INGESTED = "ingested"
IGNORE_ALL = "*\n"


@dataclass
class TidyResult:
    moved: list[tuple[str, str]] = field(default_factory=list)     # (inbox path, ingested path)
    returned: list[tuple[str, str]] = field(default_factory=list)  # (ingested path, inbox path)


def _files(folder: Path):
    """Visible regular files under folder, as capture sees them (no hidden parts, no symlinks)."""
    if not folder.is_dir():
        return
    for path in sorted(folder.rglob("*")):
        rel = path.relative_to(folder)
        if any(part.startswith(".") for part in rel.parts) or path.is_symlink() or not path.is_file():
            continue
        yield path, rel


def _free(target: Path) -> Path:
    """target, or 'name (2).ext', 'name (3).ext'… if that name is taken."""
    n = 2
    candidate = target
    while candidate.exists():
        candidate = target.with_name(f"{target.stem} ({n}){target.suffix}")
        n += 1
    return candidate


def _check_folder(vault: Vault) -> None:
    if INGESTED in vault.personal:
        raise VaultError(f"{INGESTED}/ is listed as a personal folder in akasha.json; Akasha won't move files into it")
    folder = vault.path(INGESTED)
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise VaultError(f"{INGESTED} must be a real folder")
    marker = folder / ".gitignore"
    if folder.is_dir() and any(folder.iterdir()) and not (
            marker.is_file() and marker.read_text(encoding="utf-8", errors="replace") == IGNORE_ALL):
        raise VaultError(f"{INGESTED}/ already exists and isn't Akasha's; rename it to let Akasha keep ingested files there")


def tidy(vault: Vault, dry_run: bool = False) -> TidyResult:
    result = TidyResult()
    manifest = load_manifest(vault)
    if not manifest:
        return result
    waiting = waiting_hashes(manifest, load_pages(vault))
    finished = set(manifest) - waiting
    inbox, done = vault.path(INBOX), vault.path(INGESTED)

    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    outgoing = [(p, rel) for p, rel in _files(inbox) if digest(p) in finished]
    incoming = [(p, rel) for p, rel in _files(done) if digest(p) in waiting]
    if not outgoing and not incoming:
        return result
    _check_folder(vault)

    def name(path: Path) -> str:
        return path.relative_to(vault.root).as_posix()

    with (write_lock(vault, "tidy") if not dry_run else _nothing()):
        if outgoing and not dry_run:
            done.mkdir(exist_ok=True)
            marker = done / ".gitignore"
            if not marker.exists():
                marker.write_text(IGNORE_ALL, encoding="utf-8")
        for src, rel in outgoing:
            dst = _free(done / rel)
            if not dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                src.rename(dst)
            result.moved.append((name(src), name(dst)))
        for src, rel in incoming:
            dst = _free(inbox / rel)
            if not dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                src.rename(dst)
            result.returned.append((name(src), name(dst)))
        if not dry_run:
            _prune([src.parent for src, _ in outgoing], top=inbox)
            _prune([src.parent for src, _ in incoming], top=done)
    return result


def _prune(folders: list[Path], top: Path) -> None:
    """Remove the subfolders a move just emptied, walking up, but never `top` itself."""
    for folder in sorted(set(folders), key=lambda p: len(p.parts), reverse=True):
        while folder != top and top in folder.parents and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent


class _nothing:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False
