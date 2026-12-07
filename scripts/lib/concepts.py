"""The vault's concept and entity pages at a glance, so ingest builds on them instead of adding near-duplicates.

`akashactl concepts` prints one line per page (slug, title, aliases, sources, length) for /akasha:ingest
to match a source's ideas against, synonyms included. Lint uses the same data to flag thin pages and
pages that look like the same idea under two names.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

from .pages import Page
from .search import _stem, _words, terms

__all__ = ["Entry", "entries", "similar_pairs", "THIN_WORDS", "KNOWLEDGE_TYPES"]

KNOWLEDGE_TYPES = ("concept", "entity")
THIN_WORDS = 120  # body words below which a one-source page counts as thin


@dataclass
class Entry:
    slug: str
    path: str
    type: str
    title: str
    aliases: list[str]
    sources: int
    words: int
    status: str | None
    generated: bool

    @property
    def thin(self) -> bool:
        return self.generated and self.sources <= 1 and self.words < THIN_WORDS

    def as_dict(self) -> dict:
        return {**self.__dict__, "thin": self.thin}


def entries(pages: list[Page]) -> list[Entry]:
    out = []
    for p in pages:
        meta = p.meta or {}
        if meta.get("type") not in KNOWLEDGE_TYPES:
            continue
        aliases = meta.get("aliases") if isinstance(meta.get("aliases"), list) else []
        sources = meta.get("sources") if isinstance(meta.get("sources"), list) else []
        out.append(Entry(
            slug=PurePosixPath(p.path).stem, path=p.path, type=meta["type"], title=p.title,
            aliases=[str(a) for a in aliases if str(a).strip()], sources=len(sources),
            words=len(_words(p.body)), status=meta.get("status") if isinstance(meta.get("status"), str) else None,
            generated=p.generated,
        ))
    return sorted(out, key=lambda e: (e.type, e.slug))


def _keys(e: Entry) -> set[frozenset[str]]:
    """Each name of a page (title, slug, aliases) as a set of word stems, ignoring order and small words."""
    names = [e.title, e.slug.replace("-", " "), *e.aliases]
    return {key for name in names if (key := frozenset(_stem(w) for w in terms(name)))}


def similar_pairs(items: list[Entry]) -> list[tuple[Entry, Entry]]:
    """Pages of the same type sharing a name once word order, plurals and small words are ignored
    ("Wave refraction" and "Refraction of waves")."""
    pairs = []
    keyed = [(e, _keys(e)) for e in items]
    for i, (a, ka) in enumerate(keyed):
        for b, kb in keyed[i + 1:]:
            if a.type == b.type and ka & kb:
                pairs.append((a, b))
    return pairs
