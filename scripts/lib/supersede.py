"""Mark a captured file as replaced by another, e.g. an old .ppt by the PDF exported from it.

The original stays in .raw/ (create-only, nothing is deleted); its manifest entry gets
`superseded_by: <hash>` and the replacement gets `replaces: <hash>`. Replaced files no longer count as
waiting for ingest, and extraction stops retrying them. Capture links a new readable file to an
unreadable original with the same name automatically; `akashactl supersede` does it by hand.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import PurePosixPath

from . import gitops
from .formats import CONVERT_FORMATS, REPLACEMENTS
from .vault import Vault, write_atomic, write_lock

__all__ = ["SupersedeError", "SupersedeResult", "auto_links", "supersede", "link"]

MANIFEST = ".raw/manifest.json"


class SupersedeError(Exception):
    pass


@dataclass
class SupersedeResult:
    old: dict
    new: dict
    commit: str | None = None


def _ext(entry: dict) -> str:
    return PurePosixPath(entry.get("file", "")).suffix.lower()


def _stem(entry: dict) -> str:
    return PurePosixPath(entry.get("name") or "").stem.strip().lower()


def needs_replacement(entry: dict) -> bool:
    """An original Claude can't read and nothing has replaced or converted yet."""
    return _ext(entry) in CONVERT_FORMATS and not entry.get("text") and not entry.get("superseded_by")


def auto_links(existing: dict, new_entries: list[dict]) -> list[tuple[str, str]]:
    """(old hash, new hash) for each new readable file named like an unreadable original."""
    by_stem: dict[str, list[str]] = {}
    for digest, entry in existing.items():
        if needs_replacement(entry) and _stem(entry):
            by_stem.setdefault(_stem(entry), []).append(digest)
    links, used = [], set()
    for entry in new_entries:
        if _ext(entry) not in REPLACEMENTS:
            continue
        candidates = [h for h in by_stem.get(_stem(entry), []) if h not in used]
        if len(candidates) == 1:  # an ambiguous name is left for `akashactl supersede`
            links.append((candidates[0], entry["hash"]))
            used.add(candidates[0])
    return links


def link(files: dict, old: str, new: str) -> None:
    files[old]["superseded_by"] = new
    files[new]["replaces"] = old


def _resolve(files: dict, prefix: str, label: str) -> str:
    matches = [h for h in files if h.startswith(prefix.lower())]
    if not matches:
        raise SupersedeError(f"no captured file matches {label} {prefix!r} (see akashactl pending)")
    if len(matches) > 1:
        raise SupersedeError(f"{label} {prefix!r} matches {len(matches)} files; give more characters")
    return matches[0]


def supersede(vault: Vault, old_prefix: str, new_prefix: str, dry_run: bool = False) -> SupersedeResult:
    from .pages import ingested_hashes, load_pages

    path = vault.root / MANIFEST
    if not path.is_file():
        raise SupersedeError("nothing captured yet")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    files = manifest["files"]
    old, new = _resolve(files, old_prefix, "old"), _resolve(files, new_prefix, "new")
    if old == new:
        raise SupersedeError("a file can't replace itself")
    if files[old].get("superseded_by"):
        raise SupersedeError(f"{files[old].get('name')} is already replaced by {files[old]['superseded_by'][:12]}")
    if files[new].get("superseded_by"):
        raise SupersedeError(f"{files[new].get('name')} is itself replaced; use its replacement")
    done = ingested_hashes(load_pages(vault))
    if old in done:
        raise SupersedeError(f"{files[old].get('name')} already has a source page ({done[old]}); nothing to replace")
    result = SupersedeResult(old=dict(files[old]), new=dict(files[new]))
    if dry_run:
        return result
    with write_lock(vault, "supersede", [MANIFEST]):
        link(files, old, new)
        write_atomic(path, (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
        result.commit = gitops.commit_paths(
            vault.root, [MANIFEST], f"akasha: supersede {files[old].get('name')} with {files[new].get('name')}",
            "supersede", f"{old} -> {new}")
    return result
