"""Keyword search over wiki/ for /akasha:ask. Read-only; no index on disk (fine until a few hundred notes)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .pages import Page, load_pages
from .vault import Vault

__all__ = ["Hit", "search", "terms"]

WORD_RE = re.compile(r"[\w'-]+", re.UNICODE)
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "did", "do", "does", "for", "from", "how", "i", "in", "is",
    "it", "my", "of", "on", "or", "say", "said", "that", "the", "this", "to", "was", "what", "when", "where",
    "which", "who", "why", "with", "about", "me", "have", "has", "saved", "save", "vault", "wiki", "note", "notes",
}
TITLE_WEIGHT, META_WEIGHT, BODY_CAP = 5, 3, 5
EXACT_TITLE_BONUS = 10  # the whole title is what was asked about: "active recall" -> "Active recall"
SNIPPET_CHARS = 160


@dataclass
class Hit:
    path: str
    title: str
    type: str | None
    status: str | None
    sources: int  # how many sources a concept/entity cites; a hint for "thin evidence"
    matched: int  # distinct query terms matched
    score: int
    snippet: str

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def terms(query: str) -> list[str]:
    seen = []
    for word in WORD_RE.findall(query.lower()):
        word = word.strip("'-")
        if len(word) < 2 or word in STOPWORDS or word in seen:
            continue
        seen.append(word)
    return seen


def search(vault: Vault, query: str, limit: int = 10) -> list[Hit]:
    wanted = terms(query)
    if not wanted:
        return []
    hits = [hit for page in load_pages(vault) if (hit := _score(page, wanted))]
    hits.sort(key=lambda h: (-h.matched, -h.score, h.path))
    return hits[:limit]


def _words(text: str) -> list[str]:
    return [w.strip("'-") for w in WORD_RE.findall(text.lower())]


SUFFIXES = ("ing", "ed", "es", "s")


def _stem(word: str) -> str:
    """Strip one common English suffix, so "spacing", "spaced" and "spaces" all become "spac"."""
    for suffix in SUFFIXES:
        if len(word) - len(suffix) >= 4 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _matches(word: str, term: str) -> bool:
    # Prefix match catches longer forms ("repetition" finds "repetitions"); stems catch inflections.
    return word.startswith(term) or word.startswith(_stem(term)) and len(_stem(term)) >= 4


def _score(page: Page, wanted: list[str]) -> Hit | None:
    meta = page.meta or {}
    title_words = _words(page.title + " " + page.path.rsplit("/", 1)[-1].replace("-", " "))
    meta_words = []
    for key in ("aliases", "tags"):
        value = meta.get(key)
        if isinstance(value, list):
            meta_words += _words(" ".join(str(v) for v in value))
    body_words = _words(page.body)

    score = matched = 0
    for term in wanted:
        t = sum(_matches(w, term) for w in title_words)
        m = sum(_matches(w, term) for w in meta_words)
        b = min(sum(_matches(w, term) for w in body_words), BODY_CAP)
        if t or m or b:
            matched += 1
            score += TITLE_WEIGHT * bool(t) + META_WEIGHT * bool(m) + b
    if not matched:
        return None
    title_terms = terms(page.title)
    if title_terms and all(any(_matches(w, t) for t in wanted) for w in title_terms):
        score += EXACT_TITLE_BONUS
    sources = meta.get("sources")
    return Hit(
        path=page.path,
        title=page.title,
        type=meta.get("type") if isinstance(meta.get("type"), str) else None,
        status=meta.get("status") if isinstance(meta.get("status"), str) else None,
        sources=len(sources) if isinstance(sources, list) else 0,
        matched=matched,
        score=score,
        snippet=_snippet(page.body, wanted),
    )


def _snippet(body: str, wanted: list[str]) -> str:
    """First body line (not a heading) that mentions a query term; else the first body line."""
    lines = [ln.strip().lstrip(">-* ").strip() for ln in body.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    lines = [ln for ln in lines if ln]
    chosen = next((ln for ln in lines if any(_matches(w, t) for w in _words(ln) for t in wanted)), lines[0] if lines else "")
    return chosen if len(chosen) <= SNIPPET_CHARS else chosen[: SNIPPET_CHARS - 1] + "…"
