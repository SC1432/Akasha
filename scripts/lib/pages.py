"""Read every Markdown page under wiki/ once, with parsed frontmatter, for index, hot, search and pending."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import PurePosixPath

from . import frontmatter
from .plan import WIKI, vault_files
from .vault import Vault

__all__ = ["Page", "load_pages", "SYSTEM_PAGES", "ingested_hashes", "load_manifest", "waiting_hashes"]

SYSTEM_PAGES = {f"{WIKI}/index.md", f"{WIKI}/log.md", f"{WIKI}/hot.md", f"{WIKI}/now.md"}


@dataclass
class Page:
    path: str  # vault-relative, e.g. wiki/concepts/x.md
    text: str
    meta: dict | None  # None when the frontmatter is outside Akasha's subset
    body: str

    @property
    def link(self) -> str:
        return self.path[: -len(".md")]

    @property
    def title(self) -> str:
        title = (self.meta or {}).get("title")
        return str(title) if title else PurePosixPath(self.path).stem

    @property
    def generated(self) -> bool:
        return bool(self.meta) and self.meta.get("generated") is True


def load_pages(vault: Vault, overrides: dict[str, str] | None = None, include_system: bool = False) -> list[Page]:
    """All wiki pages, with `overrides` (path -> new content) applied as if already written."""
    texts: dict[str, str] = {}
    for rel in vault_files(vault):
        if rel.startswith(f"{WIKI}/") and rel.endswith(".md"):
            try:
                texts[rel] = (vault.root / rel).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
    texts.update(overrides or {})
    pages = []
    for rel in sorted(texts):
        if not include_system and rel in SYSTEM_PAGES:
            continue
        text = texts[rel]
        try:
            meta, body = frontmatter.parse(text)
        except frontmatter.FrontmatterError:
            meta, body = None, text
        pages.append(Page(path=rel, text=text, meta=meta, body=body))
    return pages


def ingested_hashes(pages: list[Page]) -> dict[str, str]:
    """raw hash -> source page path, for every generated source page."""
    found = {}
    for page in pages:
        if page.generated and page.meta.get("type") == "source" and isinstance(page.meta.get("raw"), str):
            found.setdefault(page.meta["raw"], page.path)
    return found


def waiting_hashes(manifest: dict, pages: list[Page]) -> set[str]:
    """Captured files still to ingest: no source page yet, and not a link whose text was fetched
    (that text is its own manifest entry, so the link itself needs nothing more)."""
    done = ingested_hashes(pages)
    return {h for h, e in manifest.items()
            if h not in done and e.get("fetch") != "done" and not e.get("superseded_by")}


def load_manifest(vault: Vault) -> dict:
    path = vault.root / ".raw" / "manifest.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    files = data.get("files") if isinstance(data, dict) else None
    return files if isinstance(files, dict) else {}
