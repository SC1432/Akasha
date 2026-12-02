"""The wiki as a graph: stats (hubs, isolated pages, clusters), an Obsidian Graph view preset, and a Canvas map.

Obsidian already draws a graph of any vault's [[links]]. This adds what makes it useful for Akasha:
- `stats`: which pages are hubs, which stand alone, and how the wiki splits into clusters (read-only);
- `obsidian_preset`: colour groups per note type (plus personal notes in grey) merged into
  .obsidian/graph.json, and a filter hiding index/log/hot/now, which link to everything;
- `canvas_map`: wiki/map.canvas, a JSON Canvas with one group per note type and an arrow per link.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from .pages import SYSTEM_PAGES, Page, load_pages
from .plan import link_targets
from .vault import Vault

__all__ = ["Graph", "build", "stats", "obsidian_preset", "merge_graph_settings", "canvas_map",
           "TYPE_COLORS", "MAP", "GRAPH_SETTINGS"]

MAP = "wiki/map.canvas"
GRAPH_SETTINGS = ".obsidian/graph.json"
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


# --- Canvas map ----------------------------------------------------------------------------

NODE_W, NODE_H, GAP, PAD, COLS, HEADER = 280, 70, 30, 40, 3, 60


def _id(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def canvas_map(g: Graph, note_schema: dict) -> dict:
    """JSON Canvas 1.0: a group per note type (plus 'Your pages'), file nodes in a grid, an edge per link."""
    order = list(note_schema["types"])
    columns: dict[str, list[str]] = {t: [] for t in order}
    columns["yours"] = []
    for path, page in sorted(g.nodes.items()):
        t = (page.meta or {}).get("type") if page.generated else None
        columns[t if t in columns else "yours"].append(path)

    nodes, x = [], 0
    for key, paths in columns.items():
        if not paths:
            continue
        cols = min(COLS, len(paths))
        rows = -(-len(paths) // cols)
        width = PAD * 2 + cols * NODE_W + (cols - 1) * GAP
        height = HEADER + PAD + rows * NODE_H + (rows - 1) * GAP + PAD
        label = note_schema["types"][key].get("label", key) if key in note_schema["types"] else "Your pages"
        color = TYPE_COLORS.get(key, (0, ""))[1]
        group = {"id": _id("group:" + key), "type": "group", "label": f"{label} ({len(paths)})",
                 "x": x, "y": 0, "width": width, "height": height}
        if color:
            group["color"] = color
        nodes.append(group)
        for i, path in enumerate(paths):
            r, c = divmod(i, cols)
            node = {"id": _id("file:" + path), "type": "file", "file": path,
                    "x": x + PAD + c * (NODE_W + GAP), "y": HEADER + PAD + r * (NODE_H + GAP),
                    "width": NODE_W, "height": NODE_H}
            if color:
                node["color"] = color
            nodes.append(node)
        x += width + 2 * GAP
    edges = [{"id": _id(f"edge:{a}->{b}"), "fromNode": _id("file:" + a), "toNode": _id("file:" + b),
              "fromSide": "right", "toSide": "left", "toEnd": "arrow"}
             for a, b in sorted(g.edges)]
    return {"nodes": nodes, "edges": edges}


def canvas_text(canvas: dict) -> str:
    return json.dumps(canvas, indent=2) + "\n"
