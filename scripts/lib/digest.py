"""Deterministic digests sent by the scheduled jobs (Phase 7). Read-only: nothing is written to the vault.

- morning: active projects and next actions, what's waiting, and one review question.
- weekly: what happened this week, five older pages resurfaced (the point of Akasha: saved things come
  back), stale projects, three review questions, and the queues.
Review answers go inside Telegram spoilers (tap to reveal), so the digest doubles as active recall.
Choices rotate with the date, so each day or week shows different pages, but a rerun is identical.
"""

from __future__ import annotations

import datetime
import hashlib
import html as html_mod
import re

from .courses import all_course_codes
from .pages import Page, load_manifest, load_pages, waiting_hashes
from .projects import projects, uncaptured_inbox_files
from .vault import Vault

__all__ = ["morning", "weekly", "review_questions", "resurface"]

RESURFACE_TYPES = {"source", "concept", "entity", "question"}
RESURFACE_MIN_AGE = 14
QUESTION_RE = re.compile(r"^> \[!question\]-\s*(.+)$")


def _seeded(items: list, seed: str, key=lambda x: x) -> list:
    return sorted(items, key=lambda x: hashlib.sha256((seed + str(key(x))).encode()).hexdigest())


def review_questions(vault: Vault, pages: list[Page], n: int, seed: str) -> list[tuple[str, str, str]]:
    """(course, question, answer) from the courses' review.md pages."""
    found = []
    for code in all_course_codes(pages):
        page = next((p for p in pages if p.path == f"wiki/courses/{code}/review.md"), None)
        if page is None:
            continue
        lines = page.body.splitlines()
        for i, line in enumerate(lines):
            m = QUESTION_RE.match(line.strip())
            if not m:
                continue
            answer = []
            for nxt in lines[i + 1:]:
                if not nxt.startswith(">") or QUESTION_RE.match(nxt.strip()):
                    break
                answer.append(nxt.lstrip("> ").strip())
            course = str(page.meta.get("course") or code) if page.meta else code
            found.append((course, m.group(1).strip(), re.sub(r"\[\[[^\]|]*\|?([^\]]*)\]\]", r"\1", " ".join(answer))))
    return _seeded(found, seed, key=lambda q: q[1])[:n]


def resurface(pages: list[Page], today: datetime.date, n: int, seed: str) -> list[Page]:
    """Older knowledge pages, rotated by seed; oldest-updated pages get two chances."""
    old = []
    for p in pages:
        if not (p.generated and p.meta.get("type") in RESURFACE_TYPES):
            continue
        try:
            updated = datetime.date.fromisoformat(str(p.meta.get("updated")))
        except ValueError:
            continue
        if (today - updated).days >= RESURFACE_MIN_AGE:
            old.append((p, (today - updated).days))
    pool = [p for p, age in old] + [p for p, age in old if age >= 90]
    chosen, seen = [], set()
    for p in _seeded(pool, seed, key=lambda x: x.path):
        if p.path not in seen:
            seen.add(p.path)
            chosen.append(p)
    return chosen[:n]


def _first_line(page: Page) -> str:
    for line in page.body.splitlines():
        s = line.strip()
        if s and not s.startswith(("#", "<!--", "> [!info]", ">")):
            s = re.sub(r"\[\[[^\]|]*\|?([^\]]*)\]\]", r"\1", s).lstrip("-* ")
            return s if len(s) <= 180 else s[:179] + "…"
    return ""


class _Out:
    def __init__(self, html: bool):
        self.html, self.lines = html, []

    def esc(self, text: str) -> str:
        return html_mod.escape(text, quote=False) if self.html else text

    def head(self, text: str):
        self.lines.append(f"<b>{self.esc(text)}</b>" if self.html else text.upper())

    def add(self, text: str = "", raw: bool = False):
        self.lines.append(text if raw else self.esc(text))

    def spoiler(self, label: str, hidden: str):
        if self.html:
            self.lines.append(f"{self.esc(label)} <tg-spoiler>{self.esc(hidden)}</tg-spoiler>")
        else:
            self.lines.append(f"{label} [answer: {hidden}]")

    def text(self) -> str:
        return "\n".join(self.lines).strip() + "\n"


def _queues(vault: Vault, pages: list[Page]) -> list[str]:
    manifest = load_manifest(vault)
    waiting = waiting_hashes(manifest, pages)
    fetch = sum(1 for h in waiting if manifest[h].get("fetch") == "pending")
    out = []
    if len(waiting) - fetch:
        out.append(f"{len(waiting) - fetch} source{'s' * (len(waiting) - fetch != 1)} waiting for /akasha:ingest")
    if fetch:
        out.append(f"{fetch} link{'s' * (fetch != 1)} couldn't be fetched yet (send screenshots, or run akashactl fetch)")
    inbox = uncaptured_inbox_files(vault, manifest)
    if inbox:
        out.append(f"{inbox} inbox file{'s' * (inbox != 1)} not captured yet")
    return out


def morning(vault: Vault, now: datetime.datetime, html: bool = False) -> str:
    today = now.date()
    pages = load_pages(vault)
    o = _Out(html)
    o.head(f"Good morning · {today:%A %d %B}")
    active = [p for p in projects(pages) if p.status == "active"]
    if active:
        o.add()
        o.head("Today's next actions")
        for p in active[:6]:
            flag = " (stale)" if p.stale(today) else ""
            o.add(f"• {p.title}: {p.next_action or 'no next action set'}{flag}")
    queues = _queues(vault, pages)
    if queues:
        o.add()
        o.head("Waiting")
        for q in queues:
            o.add(f"• {q}")
    questions = review_questions(vault, pages, 1, seed=today.isoformat())
    if questions:
        course, q, a = questions[0]
        o.add()
        o.head(f"Recall ({course})")
        o.spoiler(q, a or "see review.md")
    if not (active or queues or questions):
        o.add("Nothing pressing. Capture something interesting today.")
    return o.text()


def weekly(vault: Vault, now: datetime.datetime, html: bool = False) -> str:
    today = now.date()
    year, week, _ = today.isocalendar()
    seed = f"{year}-W{week:02d}"
    pages = load_pages(vault)
    o = _Out(html)
    o.head(f"Akasha weekly · week {week}")

    log_path = vault.root / "wiki" / "log.md"
    recent = []
    if log_path.is_file():
        for line in log_path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^## (\d{4}-\d{2}-\d{2})[^·]*· (.+)$", line)
            if m and (today - datetime.date.fromisoformat(m.group(1))).days < 7:
                recent.append(m.group(2).strip())
    o.add()
    o.add(f"This week: {len(recent)} Akasha operation{'s' * (len(recent) != 1)}"
          + (f" ({', '.join(sorted(set(recent)))})" if recent else ""))

    back = resurface(pages, today, 5, seed)
    if back:
        o.add()
        o.head("From your archive")
        for p in back:
            line = _first_line(p)
            o.add(f"• {p.title} ({p.meta.get('type')}, {p.path})" + (f": {line}" if line else ""))

    stale = [p for p in projects(pages) if p.stale(today)]
    if stale:
        o.add()
        o.head("Projects gone quiet")
        for p in stale:
            o.add(f"• {p.title}: next was '{p.next_action or '-'}', last touched {p.last_touched or 'never'}")

    questions = review_questions(vault, pages, 3, seed)
    if questions:
        o.add()
        o.head("Recall")
        for course, q, a in questions:
            o.spoiler(f"({course}) {q}", a or "see review.md")

    queues = _queues(vault, pages)
    if queues:
        o.add()
        o.head("Waiting")
        for q in queues:
            o.add(f"• {q}")
    return o.text()
