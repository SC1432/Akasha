"""The wiki as a graph: stats (hubs, isolated pages, clusters), an Obsidian Graph view preset, and a Canvas map.

Obsidian already draws a graph of any vault's [[links]]. This adds what makes it useful for Akasha:
- `stats`: which pages are hubs, which stand alone, and how the wiki splits into clusters (read-only);
- `obsidian_preset`: colour groups per note type (plus personal notes in grey) merged into
  .obsidian/graph.json, and a filter hiding index/log/hot/now, which link to everything;
- `canvas_map`: wiki/map.canvas, a JSON Canvas topic map: concepts and entities grouped by topic
  around their most-cited page, with labelled arrows only where pages link to each other.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from .pages import SYSTEM_PAGES, Page, load_pages
from .plan import link_targets
from .vault import Vault

__all__ = ["Graph", "build", "stats", "obsidian_preset", "merge_graph_settings", "canvas_map",
           "TYPE_COLORS", "MAP", "GRAPH_SETTINGS", "SNIPPET", "SNIPPET_CSS", "APPEARANCE", "merge_appearance"]

MAP = "wiki/map.canvas"
GRAPH_SETTINGS = ".obsidian/graph.json"
APPEARANCE = ".obsidian/appearance.json"
SNIPPET_NAME = "akasha-canvas"
SNIPPET = f".obsidian/snippets/{SNIPPET_NAME}.css"
# Obsidian (checked in 1.15.1's app.css) sizes canvas arrow labels as font-size * --zoom-multiplier and
# sets --zoom-multiplier to sqrt(1/zoom), so on screen a label still shrinks with sqrt(zoom). Multiplying
# by it twice cancels the zoom: labels and topic names stay the same size on screen at any zoom.
SNIPPET_CSS = """/* Akasha (written by `akashactl graph obsidian`): canvas arrow labels and group names stay
   readable at any zoom. Obsidian scales them by --zoom-multiplier = sqrt(1/zoom); squaring it
   cancels the zoom. Turn off in Settings > Appearance > CSS snippets. */
.canvas-path-label {
  font-size: calc(var(--font-ui-medium) * var(--zoom-multiplier) * var(--zoom-multiplier));
  padding: calc(var(--size-2-3) * var(--zoom-multiplier) * var(--zoom-multiplier));
}
.canvas-group-label {
  top: calc(-1 * var(--size-4-1) * var(--zoom-multiplier) * var(--zoom-multiplier));
  transform: translateY(-100%) scale(calc(var(--zoom-multiplier) * var(--zoom-multiplier)));
  max-width: calc(100% / var(--zoom-multiplier) / var(--zoom-multiplier));
}
"""
# Obsidian stores colours as {"a": alpha, "rgb": int}; canvas uses preset colour ids "1".."6".
TYPE_COLORS = {
    "source": (0x4E79A7, "5"),    # blue
    "concept": (0x59A14F, "4"),   # green
    "entity": (0xF28E2B, "2"),    # orange
    "question": (0xB07AA1, "6"),  # purple
    "course": (0xE15759, "1"),    # red
    "project": (0xEDC948, "3"),   # yellow
}
PERSONAL_RGB = 0x9C9C9C


@dataclass
class Graph:
    nodes: dict[str, Page] = field(default_factory=dict)          # path -> page
    edges: set[tuple[str, str]] = field(default_factory=set)       # (from path, to path), wiki pages only
    unresolved: dict[str, set[str]] = field(default_factory=dict)  # path -> link targets that point nowhere in wiki

    def degree(self) -> dict[str, tuple[int, int]]:
        deg = {p: [0, 0] for p in self.nodes}
        for a, b in self.edges:
            deg[a][0] += 1
            deg[b][1] += 1
        return {p: (o, i) for p, (o, i) in deg.items()}

    def components(self) -> list[list[str]]:
        adjacent = {p: set() for p in self.nodes}
        for a, b in self.edges:
            adjacent[a].add(b)
            adjacent[b].add(a)
        seen, out = set(), []
        for start in sorted(self.nodes):
            if start in seen:
                continue
            stack, group = [start], []
            seen.add(start)
            while stack:
                node = stack.pop()
                group.append(node)
                for nxt in adjacent[node]:
                    if nxt not in seen:
                        seen.add(nxt)
                        stack.append(nxt)
            out.append(sorted(group))
        return sorted(out, key=lambda g: (-len(g), g[0]))


def _resolver(paths: list[str]):
    """Obsidian-style: a link resolves by full path, by trailing path, or by file name (case-insensitive)."""
    by_full, by_name = {}, {}
    for p in paths:
        low = p.lower()
        by_full[low] = p
        by_full[low[: -len(".md")]] = p
        by_name.setdefault(PurePosixPath(low).stem, p)

    def resolve(target: str) -> str | None:
        t = target.lower().strip().lstrip("/")
        if not t:
            return None
        if t in by_full:
            return by_full[t]
        if "/" in t:
            stem = t[: -len(".md")] if t.endswith(".md") else t
            for full, p in by_full.items():
                if full.endswith("/" + stem) or full.endswith("/" + stem + ".md"):
                    return p
            return None
        return by_name.get(t[: -len(".md")] if t.endswith(".md") else t)

    return resolve


def build(vault: Vault, pages: list[Page] | None = None) -> Graph:
    """Wiki pages (system pages excluded: they link to everything) and the links between them."""
    pages = pages if pages is not None else load_pages(vault)
    g = Graph(nodes={p.path: p for p in pages if p.path.startswith("wiki/") and p.path not in SYSTEM_PAGES})
    resolve = _resolver(list(g.nodes))
    for path, page in g.nodes.items():
        for target in link_targets(page.text):
            if not target.strip():  # [[#Heading]] points within the same page
                continue
            dest = resolve(target)
            if dest and dest != path:
                g.edges.add((path, dest))
            elif dest is None:
                g.unresolved.setdefault(path, set()).add(target)
    return g


def stats(g: Graph, top: int = 10) -> dict:
    deg = g.degree()
    comps = g.components()
    linked = [c for c in comps if len(c) > 1]
    isolated = sorted(p for p, (o, i) in deg.items() if o == 0 and i == 0)
    hubs = sorted(((p, i) for p, (o, i) in deg.items() if i > 0), key=lambda x: (-x[1], x[0]))[:top]
    by_type: dict[str, int] = {}
    for page in g.nodes.values():
        t = (page.meta or {}).get("type") if page.generated else "yours"
        by_type[str(t or "untyped")] = by_type.get(str(t or "untyped"), 0) + 1
    return {
        "pages": len(g.nodes),
        "links": len(g.edges),
        "by_type": dict(sorted(by_type.items())),
        "hubs": [{"path": p, "title": g.nodes[p].title, "inbound": n} for p, n in hubs],
        "isolated": isolated,
        "clusters": [{"size": len(c), "pages": c if len(c) <= 8 else c[:8], "more": max(0, len(c) - 8)} for c in linked],
        "largest_cluster_share": round(len(linked[0]) / len(g.nodes), 2) if linked and g.nodes else 0.0,
    }


# --- Obsidian Graph view preset ----------------------------------------------------------


def obsidian_preset(note_schema: dict, personal: list[str]) -> tuple[list[dict], str]:
    """(colour groups, search filter). Queries use Obsidian search syntax on paths."""
    groups = []
    for tname, spec in note_schema["types"].items():
        rgb = TYPE_COLORS.get(tname, (0x76B7B2, "4"))[0]
        groups.append({"query": f'path:"{spec["folder"]}/"', "color": {"a": 1, "rgb": rgb}})
    for folder in personal:
        groups.append({"query": f'path:"{folder.strip("/")}/"', "color": {"a": 1, "rgb": PERSONAL_RGB}})
    search = " ".join(f'-path:"{p}"' for p in sorted(SYSTEM_PAGES))
    return groups, search


def merge_graph_settings(current: dict, groups: list[dict], search: str) -> tuple[dict, list[str]]:
    """Merge Akasha's colour groups into existing Graph view settings, keeping everything else.

    Groups whose query matches one of ours are replaced; the user's own groups stay, after ours.
    The search filter is only set when the user hasn't set one.
    """
    merged = dict(current)
    notes = []
    ours = {g["query"] for g in groups}
    theirs = [g for g in current.get("colorGroups", []) if isinstance(g, dict) and g.get("query") not in ours]
    merged["colorGroups"] = groups + theirs
    replaced = len(current.get("colorGroups", [])) - len(theirs)
    notes.append(f"{len(groups)} Akasha colour groups set ({replaced} replaced), {len(theirs)} of yours kept")
    existing_search = str(current.get("search", "")).strip()
    if not existing_search:
        merged["search"] = search
        notes.append("search filter set to hide index, log, hot and now")
    elif existing_search != search:
        notes.append(f"your search filter {existing_search!r} kept; add {search!r} to hide Akasha's system pages")
    merged.setdefault("showArrow", True)
    return merged, notes


def merge_appearance(current: dict) -> tuple[dict, bool]:
    """Turn Akasha's CSS snippet on in .obsidian/appearance.json, keeping every other setting and snippet."""
    merged = dict(current)
    enabled = [s for s in current.get("enabledCssSnippets", []) if isinstance(s, str)]
    if SNIPPET_NAME in enabled:
        return merged, False
    merged["enabledCssSnippets"] = enabled + [SNIPPET_NAME]
    return merged, True


# --- Canvas map ----------------------------------------------------------------------------

GAP, PAD, HEADER = 30, 50, 60
CARD_W, CARD_H, HUB_W, HUB_H = 260, 90, 340, 120
RING_RX, RING_RY, RING_SIZES, TOPIC_MAX = 420, 230, (6, 12), 19  # hub + 6 + 12 cards; the rest are listed
BUSY, KEEP_LINKS = 8, 2  # in a topic of more than BUSY cards, draw each card's KEEP_LINKS strongest links
ROW_WIDTH, GROUP_GAP, LOOSE_COLS = 3600, 160, 4
MAP_TYPES = ("concept", "entity")
LABEL_RE = re.compile(r"^\s*[-*]\s*\[\[([^\]]+)\]\]\s*[:–—-]\s*(.+)$")
LABEL_MAX = 40


def _id(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _sources_of(page: Page) -> set[str]:
    """The source pages a concept or entity cites in `sources`, as lowercase file names."""
    out = set()
    for item in (page.meta or {}).get("sources") or []:
        for target in link_targets(str(item)) or [str(item)]:
            name = PurePosixPath(target.strip().strip('"').lower()).name
            out.add(name[: -len(".md")] if name.endswith(".md") else name)
    return out


def _edge_label(page: Page, target_stem: str) -> str:
    """The note after a link in a bullet like "- [[groynes]]: walls that trap sediment", shortened."""
    for line in page.body.splitlines():
        m = LABEL_RE.match(line)
        if m and PurePosixPath(m.group(1).split("|")[0].strip().lower()).name.removesuffix(".md") == target_stem:
            text = m.group(2).strip().rstrip(".")
            return text if len(text) <= LABEL_MAX else text[: LABEL_MAX - 1].rstrip() + "…"
    return ""


def _communities(nodes: list[str], weight: dict[frozenset, int]) -> list[list[str]]:
    """Topic groups by label propagation (deterministic): each page joins the group it is most tied
    to, by direct links (weight 3) and shared sources (1 each). Unlike plain connected components,
    one broad source citing everything doesn't merge the whole wiki into a single blob."""
    neighbours: dict[str, dict[str, int]] = {n: {} for n in nodes}
    for pair, w in weight.items():
        a, b = sorted(pair)
        neighbours[a][b] = neighbours[a].get(b, 0) + w
        neighbours[b][a] = neighbours[b].get(a, 0) + w
    label = {n: n for n in nodes}
    for _ in range(30):
        changed = False
        for n in nodes:
            if not neighbours[n]:
                continue
            score: dict[str, int] = {}
            for m, w in neighbours[n].items():
                score[label[m]] = score.get(label[m], 0) + w
            score[label[n]] = score.get(label[n], 0)  # staying put wins ties
            best = max(sorted(score), key=lambda lab: (score[lab], lab == label[n]))
            if best != label[n]:
                label[n], changed = best, True
        if not changed:
            break
    groups: dict[str, list[str]] = {}
    for n in nodes:
        groups.setdefault(label[n], []).append(n)
    return sorted((sorted(g) for g in groups.values()), key=lambda g: (-len(g), g[0]))


def _card(page: Page, n_sources: int, hub: bool) -> str:
    meta = page.meta or {}
    stem = PurePosixPath(page.path).stem
    status = meta.get("status") if isinstance(meta.get("status"), str) else ""
    detail = " · ".join(x for x in (f"{n_sources} source{'s' * (n_sources != 1)}", status) if x)
    return f"{'##' if hub else '###'} [[{stem}|{page.title}]]\n{detail}"


def canvas_map(g: Graph, note_schema: dict) -> dict:
    """JSON Canvas 1.0 topic map: concepts and entities only (sources, questions and the rest are
    summarised, not drawn), one group per topic with its most-cited page in the middle and the
    others in a ring around it, and an arrow only where pages link to each other, labelled with
    the page's own note on that link. Pages with no topic yet sit together in one group."""
    pages = {p: pg for p, pg in g.nodes.items() if (pg.meta or {}).get("type") in MAP_TYPES and pg.generated}
    srcs = {p: _sources_of(pg) for p, pg in pages.items()}
    nodes_list = sorted(pages)
    weight: dict[frozenset, int] = {}
    links = {(a, b) for a, b in g.edges if a in pages and b in pages}
    for a, b in links:
        key = frozenset((a, b))
        weight[key] = weight.get(key, 0) + 3
    for i, a in enumerate(nodes_list):
        for b in nodes_list[i + 1:]:
            shared = len(srcs[a] & srcs[b])
            if shared:
                key = frozenset((a, b))
                weight[key] = weight.get(key, 0) + shared
    degree = {p: 0 for p in pages}
    for pair in weight:
        for p in pair:
            degree[p] += 1
    rank = lambda p: (-(len(srcs[p]) + degree[p]), -len(srcs[p]), p)  # noqa: E731  most cited + connected

    topics = [c for c in _communities(nodes_list, weight) if len(c) > 1]
    loose = sorted(p for p in nodes_list if not any(p in c for c in topics))

    out_nodes: list[dict] = []
    shown: set[str] = set()
    counts = {t: 0 for t in note_schema["types"]}
    for pg in g.nodes.values():
        t = (pg.meta or {}).get("type")
        if t in counts and pg.generated:
            counts[t] += 1
    legend = ", ".join(f"{n} {note_schema['types'][t].get('label', t).lower()}" for t, n in counts.items() if n)
    out_nodes.append({"id": _id("title"), "type": "text", "x": 0, "y": 0, "width": 760, "height": 150,
                      "text": f"# Wiki map\n{legend or 'empty wiki'}. Each box is a topic, centred on its most-cited "
                              f"page; arrows are links between pages. Green: concept, orange: entity. "
                              f"Rebuild with `akashactl graph map`."})

    def place(group_nodes: list[dict], width: int, height: int, label: str, cursor: list[int], row_h: list[int]):
        if cursor[0] and cursor[0] + width > ROW_WIDTH:
            cursor[0], cursor[1], row_h[0] = 0, cursor[1] + row_h[0] + GROUP_GAP, 0
        dx, dy = cursor[0], cursor[1]
        out_nodes.append({"id": _id("group:" + label), "type": "group", "label": label,
                          "x": dx, "y": dy, "width": width, "height": height})
        for n in group_nodes:
            n["x"] += dx
            n["y"] += dy
            out_nodes.append(n)
        cursor[0] += width + GROUP_GAP
        row_h[0] = max(row_h[0], height)

    def card(p: str, x: int, y: int, hub: bool) -> dict:
        t = pages[p].meta.get("type")
        shown.add(p)
        node = {"id": _id("file:" + p), "type": "text", "text": _card(pages[p], len(srcs[p]), hub),
                "x": x, "y": y, "width": HUB_W if hub else CARD_W, "height": HUB_H if hub else CARD_H}
        color = TYPE_COLORS.get(t, (0, ""))[1]
        if color:
            node["color"] = color
        return node

    cursor, row_h = [0, 150 + GROUP_GAP], [0]
    for topic in topics:
        members = sorted(topic, key=rank)
        hub, rest = members[0], members[1:]
        visible, hidden = rest[: TOPIC_MAX - 1], rest[TOPIC_MAX - 1:]
        if len(visible) <= 2:  # a small topic: hub and the rest in one row, no ring
            width = 2 * PAD + HUB_W + len(visible) * (CARD_W + 2 * GAP)
            height = HEADER + 2 * PAD + HUB_H
            group_nodes = [card(hub, PAD, HEADER + PAD, True)]
            for j, p in enumerate(visible):
                group_nodes.append(card(p, PAD + HUB_W + 2 * GAP + j * (CARD_W + 2 * GAP),
                                        HEADER + PAD + (HUB_H - CARD_H) // 2, False))
            place(group_nodes, width, height, f"{pages[hub].title} ({len(topic)})", cursor, row_h)
            continue
        rings, i, ring = [], 0, 0
        while i < len(visible):
            size = RING_SIZES[min(ring, len(RING_SIZES) - 1)]
            rings.append(visible[i: i + size])
            i += size
            ring += 1
        radius_x = [RING_RX * (k + 1) for k in range(len(rings))]
        radius_y = [RING_RY * (k + 1) for k in range(len(rings))]
        outer_x, outer_y = (radius_x[-1], radius_y[-1]) if rings else (0, 0)
        width = 2 * outer_x + CARD_W + 2 * PAD
        height = HEADER + 2 * outer_y + CARD_H + 2 * PAD + (CARD_H + GAP if hidden else 0)
        width = max(width, HUB_W + 2 * PAD)
        cx, cy = width // 2, HEADER + PAD + outer_y + CARD_H // 2
        group_nodes = [card(hub, cx - HUB_W // 2, cy - HUB_H // 2, True)]
        for k, members_k in enumerate(rings):
            for j, p in enumerate(members_k):
                angle = 2 * math.pi * j / len(members_k) - math.pi / 2 + (k * 0.4)
                x = round(cx + radius_x[k] * math.cos(angle)) - CARD_W // 2
                y = round(cy + radius_y[k] * math.sin(angle)) - CARD_H // 2
                group_nodes.append(card(p, x, y, False))
        if hidden:
            names = ", ".join(f"[[{PurePosixPath(p).stem}|{pages[p].title}]]" for p in hidden)
            group_nodes.append({"id": _id("more:" + hub), "type": "text", "text": f"Also in this topic: {names}",
                                "x": PAD, "y": height - PAD - CARD_H, "width": width - 2 * PAD, "height": CARD_H})
        place(group_nodes, width, height, f"{pages[hub].title} ({len(topic)})", cursor, row_h)

    if loose:
        cols = min(LOOSE_COLS, len(loose))
        rows = -(-len(loose) // cols)
        width = 2 * PAD + cols * CARD_W + (cols - 1) * GAP
        height = HEADER + 2 * PAD + rows * CARD_H + (rows - 1) * GAP
        group_nodes = []
        for i, p in enumerate(sorted(loose, key=rank)):
            r, c = divmod(i, cols)
            group_nodes.append(card(p, PAD + c * (CARD_W + GAP), HEADER + PAD + r * (CARD_H + GAP), False))
        place(group_nodes, width, height, f"Not linked to a topic yet ({len(loose)})", cursor, row_h)

    topic_of = {p: i for i, t in enumerate(topics) for p in t}
    busy = {i for i, t in enumerate(topics) if len(t) > BUSY}
    keep: set[frozenset] = set()
    for p in shown:
        linked = sorted({b for a, b in links if a == p} | {a for a, b in links if b == p},
                        key=lambda q: (-weight.get(frozenset((p, q)), 0), q))
        keep.update(frozenset((p, q)) for q in linked[:KEEP_LINKS])
    edges, done = [], set()
    for a, b in sorted(links):
        pair = frozenset((a, b))
        if a not in shown or b not in shown or pair in done:
            continue
        if topic_of.get(a) == topic_of.get(b) and topic_of.get(a) in busy and pair not in keep:
            continue  # a busy topic: only each card's strongest links, so the picture stays readable
        done.add(frozenset((a, b)))
        edge = {"id": _id(f"edge:{a}->{b}"), "fromNode": _id("file:" + a), "toNode": _id("file:" + b), "toEnd": "arrow"}
        if (b, a) in links:
            edge["fromEnd"] = "arrow"
        label = _edge_label(pages[a], PurePosixPath(b).stem) or ((b, a) in links and _edge_label(pages[b], PurePosixPath(a).stem))
        if label:
            edge["label"] = label
        edges.append(edge)
    return {"nodes": out_nodes, "edges": edges}


def canvas_text(canvas: dict) -> str:
    return json.dumps(canvas, indent=2) + "\n"
