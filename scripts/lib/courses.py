"""Course summaries (Phase 4): what a course page was built from, and what changed since.

A course lives in wiki/courses/<code>/ as summary.md and review.md (type `course`). Each lists in
`built_from` the notes it was built from as "path#<first 12 hex of sha256>", and names the notes
folder in `notes`. Comparing that with the notes on disk gives new, changed and removed notes,
which drive the incremental refresh in /akasha:course and the stale check in lint.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .pages import Page
from .vault import Vault

__all__ = ["CourseStatus", "course_status", "all_course_codes", "note_hash", "parse_built_from",
           "CODE_RE", "BUILT_FROM_RE", "COURSE_PAGES"]

CODE_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
BUILT_FROM_RE = re.compile(r"(?P<path>[^#]+)#(?P<hash>[0-9a-f]{12})")
COURSE_PAGES = ("summary.md", "review.md")
NOTE_SUFFIXES = {".md"}


def note_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def parse_built_from(entries) -> dict[str, str]:
    """{note path: hash12} from a built_from list; malformed entries are skipped (lint reports them)."""
    found = {}
    for entry in entries if isinstance(entries, list) else []:
        m = BUILT_FROM_RE.fullmatch(str(entry))
        if m:
            found[m["path"]] = m["hash"]
    return found


@dataclass
class CourseStatus:
    code: str
    state: str  # "missing" (no pages yet), "current" or "stale"
    notes_folder: str | None
    pages: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    hashes: dict[str, str] = field(default_factory=dict)  # current "path#hash12" for every note on disk
    problems: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def course_status(vault: Vault, pages: list[Page], code: str, notes_folder: str | None = None) -> CourseStatus:
    code = code.lower()
    prefix = f"wiki/courses/{code}/"
    course_pages = [p for p in pages if p.path.startswith(prefix) and p.generated and p.meta.get("type") == "course"]
    folder = notes_folder or next((str(p.meta.get("notes")) for p in course_pages if p.meta.get("notes")), None)
    status = CourseStatus(code=code, state="missing" if not course_pages else "current", notes_folder=folder,
                          pages=[p.path for p in course_pages])
    if not CODE_RE.fullmatch(code):
        status.problems.append(f"course code {code!r} must be lowercase letters, digits and hyphens")
        return status
    if folder is None:
        status.problems.append("no notes folder known yet: pass --notes <folder>")
        return status
    folder = folder.strip("/")
    root = vault.root / folder
    p = PurePosixPath(folder)
    if p.is_absolute() or ".." in p.parts or not root.is_dir():
        status.problems.append(f"notes folder {folder!r} is not a folder in the vault")
        return status
    status.notes_folder = folder

    on_disk = {}
    for f in sorted(root.rglob("*")):
        if f.is_file() and f.suffix.lower() in NOTE_SUFFIXES and not any(
                part.startswith(".") for part in f.relative_to(vault.root).parts):
            on_disk[f.relative_to(vault.root).as_posix()] = note_hash(f)
    status.hashes = {path: f"{path}#{h}" for path, h in on_disk.items()}

    # A note counts as built if any course page lists it; a changed hash on any page makes it changed.
    built: dict[str, set[str]] = {}
    for page in course_pages:
        for path, h in parse_built_from(page.meta.get("built_from")).items():
            built.setdefault(path, set()).add(h)
    for path, h in on_disk.items():
        if path not in built:
            status.new.append(path)
        elif built[path] != {h}:
            status.changed.append(path)
        else:
            status.unchanged.append(path)
    status.removed = sorted(path for path in built if path not in on_disk)
    if course_pages and (status.new or status.changed or status.removed):
        status.state = "stale"
    if course_pages and {PurePosixPath(p.path).name for p in course_pages} != set(COURSE_PAGES):
        missing = sorted(set(COURSE_PAGES) - {PurePosixPath(p.path).name for p in course_pages})
        if missing:
            status.problems.append(f"missing course page(s): {', '.join(missing)}")
    return status


def all_course_codes(pages: list[Page]) -> list[str]:
    codes = set()
    for p in pages:
        parts = PurePosixPath(p.path).parts
        if len(parts) == 4 and parts[:2] == ("wiki", "courses") and p.generated and p.meta.get("type") == "course":
            codes.add(parts[2])
    return sorted(codes)
