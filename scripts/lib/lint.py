"""Vault health checks for `akashactl lint` and /akasha:lint. Read-only: findings, never fixes.

Fixes go through normal plans (dry run, then apply), proposed by the /akasha:lint skill.
"""

from __future__ import annotations

import datetime
import hashlib
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from . import schema as schema_mod
from .courses import all_course_codes, course_status
from .pages import Page, load_manifest, load_pages, waiting_hashes
from .plan import link_targets, resolves, vault_files
from .projects import projects, uncaptured_inbox_files
from .vault import LOCK, Vault

__all__ = ["Finding", "lint", "review_sample", "SEVERITIES"]

SEVERITIES = ("error", "warning", "info")
ORPHAN_TYPES = {"source", "concept", "entity", "question"}
HEADING_RE = re.compile(r"^(#{2,6})\s+\S")
MARKER_RE = re.compile(r"^<!--.*-->$")
UNCHECKED_QUOTE_KINDS = {"pdf", "image", "epub", "audio", "video", "other", "slides", "document", "spreadsheet"}


@dataclass
class Finding:
    severity: str  # error: broken or unsafe; warning: worth fixing; info: status to know about
    check: str
    path: str
    message: str

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def lint(vault: Vault, note_schema: dict, today: datetime.date | None = None) -> list[Finding]:
    today = today or datetime.date.today()
    pages = load_pages(vault)
    all_pages = load_pages(vault, include_system=True)
    findings: list[Finding] = []
    add = lambda sev, check, path, msg: findings.append(Finding(sev, check, path, msg))  # noqa: E731

    if (vault.root / LOCK).exists():
        add("error", "lock", LOCK, "an akashactl write was interrupted; run `akashactl recover --dry-run`")

    # Frontmatter: generated pages must pass the schema; pages Akasha can't parse are noted.
    for p in pages:
        if p.meta is None:
            add("info", "frontmatter", p.path, "frontmatter is outside Akasha's YAML subset; Akasha won't rewrite this page")
        elif p.generated:
            for problem in schema_mod.validate(p.meta, p.path, note_schema):
                add("error", "frontmatter", p.path, problem)
        elif p.meta.get("type") in note_schema["types"]:
            add("info", "frontmatter", p.path, "typed page without generated: true; Akasha treats it as yours")

    # Dead links across every wiki page (system pages included: they are generated from page data).
    files = {f.lower() for f in vault_files(vault)}
    names = {PurePosixPath(f).name for f in files}
    for p in all_pages:
        missing = sorted({t for t in link_targets(p.text) if not resolves(t, files, names)})
        if missing:
            add("warning", "dead-link", p.path, "links to pages that don't exist: " + ", ".join(missing))

    # Orphans: generated knowledge pages that no other page links to (index, hot and now don't count).
    inbound: dict[str, int] = {}
    for p in pages:
        for target in link_targets(p.text):
            for q in pages:
                if q.path != p.path and _same_page(target, q.path):
                    inbound[q.path] = inbound.get(q.path, 0) + 1
    for p in pages:
        if p.generated and p.meta.get("type") in ORPHAN_TYPES and not inbound.get(p.path):
            add("warning", "orphan", p.path, "no other page links here")

    # Empty sections in generated pages.
    for p in pages:
        if p.generated:
            for heading in _empty_sections(p.body):
                add("warning", "empty-section", p.path, f"section '{heading}' is empty")

    # Concept and entity pages: thin ones (one source, few words) and look-alikes under two names.
    from .concepts import THIN_WORDS, entries, similar_pairs

    knowledge = entries(pages)
    for e in knowledge:
        if e.thin:
            add("info", "thin-page", e.path,
                f"one source and {e.words} words (under {THIN_WORDS}); it grows when another source covers it, "
                "or fold it into a broader page")
    for a, b in similar_pairs([e for e in knowledge if e.generated]):
        add("warning", "similar-pages", a.path, f"looks like the same {a.type} as {b.path}; merge them into one")

    # Sources: raw copy present and intact.
    manifest = load_manifest(vault)
    for p in pages:
        if not (p.generated and p.meta.get("type") == "source"):
            continue
        raw = p.meta.get("raw")
        entry = manifest.get(raw) if isinstance(raw, str) else None
        if entry is None:
            add("error", "source-raw", p.path, f"raw {str(raw)[:12]} is not in .raw/manifest.json")
            continue
        raw_file = vault.root / entry["file"]
        if not raw_file.is_file():
            note = " (kept out of git; restore it from your backup)" if entry.get("in_git") is False else ""
            add("error", "source-raw", p.path, f"raw file {entry['file']} is missing{note}")
        elif hashlib.sha256(raw_file.read_bytes()).hexdigest() != raw:
            add("error", "source-raw", p.path, f"raw file {entry['file']} no longer matches its hash")

    # Courses: stale summaries and broken provenance.
    for code in all_course_codes(pages):
        st = course_status(vault, pages, code)
        for problem in st.problems:
            add("error", "course", f"wiki/courses/{code}/", problem)
        if st.state == "stale":
            detail = "; ".join(f"{label}: {len(items)}" for label, items in
                               (("new", st.new), ("changed", st.changed), ("removed", st.removed)) if items)
            add("warning", "course-stale", f"wiki/courses/{code}/",
                f"notes changed since the summary was built ({detail}); run /akasha:course {code}")

    # Projects gone quiet.
    for pr in projects(pages):
        if pr.stale(today):
            age = pr.age(today)
            add("info", "project-stale", pr.path, f"active but untouched for {age if age is not None else '?'} days")

    # The canvas map, if the user made one, should match the wiki.
    map_path = vault.root / "wiki" / "map.canvas"
    if map_path.is_file():
        from .graph import build, canvas_map, canvas_text

        if map_path.read_text(encoding="utf-8") != canvas_text(canvas_map(build(vault, pages), note_schema)):
            add("info", "map-stale", "wiki/map.canvas", "out of date with the wiki; run `akashactl graph map`")

    # Queues.
    waiting = waiting_hashes(manifest, pages)
    fetch = sum(1 for h in waiting if manifest[h].get("fetch") == "pending")
    ingestable = len(waiting) - fetch
    uncaptured = uncaptured_inbox_files(vault, manifest)
    if uncaptured:
        add("info", "inbox", "inbox/", f"{uncaptured} file{'s' * (uncaptured != 1)} not captured yet")
    if ingestable:
        add("info", "pending", ".raw/", f"{ingestable} captured source{'s' * (ingestable != 1)} waiting for /akasha:ingest")
    if fetch:
        add("info", "pending-fetch", ".raw/", f"{fetch} link{'s' * (fetch != 1)} waiting for a fetcher (akashactl fetch)")
    return findings


def review_sample(vault: Vault, n: int = 3, seed: str | None = None) -> list[dict]:
    """Source pages to hand to the reviewer agent: unchecked kinds (PDF, image, ...) first, then the rest,
    rotated by a date seed so different pages come up on different days."""
    pages = load_pages(vault)
    manifest = load_manifest(vault)
    candidates = []
    for p in pages:
        if p.generated and p.meta.get("type") == "source" and p.meta.get("raw") in manifest:
            entry = manifest[p.meta["raw"]]
            if (vault.root / entry["file"]).is_file():
                candidates.append({"page": p.path, "raw": entry["file"], "kind": entry.get("kind", "other")})
    seed = seed or datetime.date.today().isoformat()
    candidates.sort(key=lambda c: (c["kind"] not in UNCHECKED_QUOTE_KINDS,
                                   hashlib.sha256((seed + c["page"]).encode()).hexdigest()))
    return candidates[:n]


def _same_page(target: str, path: str) -> bool:
    t = target.lower().lstrip("/")
    if not t:
        return False
    stem = path.lower()[: -len(".md")]
    return t in (stem, path.lower()) or stem.endswith("/" + t) or (
        "/" not in t and PurePosixPath(stem).name == t)


def _empty_sections(body: str) -> list[str]:
    empty = []
    lines = body.splitlines()
    for i, line in enumerate(lines):
        m = HEADING_RE.match(line)
        if not m:
            continue
        level = len(m.group(1))
        content = False
        for nxt in lines[i + 1:]:
            h = HEADING_RE.match(nxt)
            if h and len(h.group(1)) <= level:
                break
            if nxt.strip() and not MARKER_RE.match(nxt.strip()):
                content = True
                break
        if not content:
            empty.append(line.lstrip("#").strip())
    return empty
