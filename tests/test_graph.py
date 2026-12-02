"""Wiki graph: stats, the Obsidian Graph view preset, and the Canvas map."""

import json
import subprocess

import pytest

from conftest import ROOT, git
from lib import graph as graph_mod
from lib import schema
from lib import vault as vault_mod

WRAPPER = ROOT / "bin" / "akashactl"


def run(*args, cwd=None):
    return subprocess.run([str(WRAPPER), *args], cwd=cwd, capture_output=True, text=True)


def page(vault, path, title, body, type_="concept", generated=True):
    meta = (f"---\ntype: {type_}\ntitle: {title}\nstatus: seed\ncreated: 2026-12-01\nupdated: 2026-12-01\n"
            f"tags: []\ngenerated: {'true' if generated else 'false'}\nsources: []\n---\n")
    target = vault / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(meta + f"# {title}\n\n{body}\n")


@pytest.fixture
def rich(fixture_vault):
    """Hub 'memory' linked from three pages, a separate two-page cluster, one isolated page."""
    v = fixture_vault
    page(v, "wiki/concepts/memory.md", "Memory", "Core idea.")
    page(v, "wiki/concepts/recall.md", "Recall", "Part of [[memory]] and [[Spaced-Repetition]].")
    page(v, "wiki/concepts/spacing.md", "Spacing", "See [[wiki/concepts/memory]] and [[concepts/recall|recall]].")
    page(v, "wiki/questions/why.md", "Why?", "Answer uses [[memory]], [[nowhere]] and [[#Heading]].", type_="question")
    page(v, "wiki/entities/ebbinghaus.md", "Ebbinghaus", "Studied [[forgetting]].", type_="entity")
    page(v, "wiki/concepts/forgetting.md", "Forgetting", "Linked by [[ebbinghaus]].")
    page(v, "wiki/concepts/alone.md", "Alone", "No links at all.")
    page(v, "wiki/concepts/mine.md", "Mine", "My own page about [[memory]].", generated=False)
    (v / "wiki/index.md").write_text("# Index\n\n[[memory]] [[recall]] [[spacing]] [[alone]]\n")
    return v, vault_mod.open_vault(v)


def test_build_resolves_like_obsidian_and_skips_system_pages(rich):
    _, v = rich
    g = graph_mod.build(v)
    assert "wiki/index.md" not in g.nodes
    assert ("wiki/concepts/recall.md", "wiki/concepts/memory.md") in g.edges
    assert ("wiki/concepts/recall.md", "wiki/concepts/spaced-repetition.md") in g.edges  # case-insensitive name
    assert ("wiki/concepts/spacing.md", "wiki/concepts/memory.md") in g.edges  # full path
    assert ("wiki/concepts/spacing.md", "wiki/concepts/recall.md") in g.edges  # trailing path with alias
    assert g.unresolved["wiki/questions/why.md"] == {"nowhere"}


def test_stats(rich):
    _, v = rich
    st = graph_mod.stats(graph_mod.build(v))
    assert st["hubs"][0] == {"path": "wiki/concepts/memory.md", "title": "Memory", "inbound": 4}
    assert st["isolated"] == ["wiki/concepts/alone.md"]
    sizes = [c["size"] for c in st["clusters"]]
    assert sizes[0] >= 6 and 2 in sizes
    assert st["by_type"]["yours"] == 1 and st["by_type"]["question"] == 1


def test_obsidian_preset_and_merge():
    groups, search = graph_mod.obsidian_preset(schema.load(), ["personal", "Courses/"])
    queries = [g["query"] for g in groups]
    assert queries[:2] == ['path:"wiki/sources/"', 'path:"wiki/concepts/"']
    assert queries[-2:] == ['path:"personal/"', 'path:"Courses/"']
    assert groups[1]["color"] == {"a": 1, "rgb": 0x59A14F}
    assert search == '-path:"wiki/hot.md" -path:"wiki/index.md" -path:"wiki/log.md" -path:"wiki/now.md"'
    current = {"showTags": True, "search": "tag:#school",
               "colorGroups": [{"query": "tag:#mine", "color": {"a": 1, "rgb": 1}},
                               {"query": 'path:"wiki/concepts/"', "color": {"a": 1, "rgb": 2}}]}
    merged, notes = graph_mod.merge_graph_settings(current, groups, search)
    assert merged["showTags"] is True and merged["search"] == "tag:#school"
    assert merged["colorGroups"][-1]["query"] == "tag:#mine"
    assert sum(g["query"] == 'path:"wiki/concepts/"' for g in merged["colorGroups"]) == 1
    assert "1 replaced" in notes[0] and any("kept" in n for n in notes)
    assert graph_mod.merge_graph_settings({}, groups, search)[0]["search"] == search


def test_canvas_map(rich):
    _, v = rich
    g = graph_mod.build(v)
    canvas = graph_mod.canvas_map(g, schema.load())
    groups = [n for n in canvas["nodes"] if n["type"] == "group"]
    files = [n for n in canvas["nodes"] if n["type"] == "file"]
    assert [x["label"] for x in groups] == ["Sources (1)", "Concepts (6)", "Entities (1)", "Questions (1)", "Your pages (1)"]
    assert {f["file"] for f in files} == set(g.nodes) and len(canvas["edges"]) == len(g.edges)
    ids = {n["id"] for n in canvas["nodes"]}
    assert all(e["fromNode"] in ids and e["toNode"] in ids for e in canvas["edges"])
    for f in files:  # every file node sits inside its group
        grp = next(x for x in groups if x["x"] <= f["x"] and f["x"] + f["width"] <= x["x"] + x["width"])
        assert grp["y"] <= f["y"] and f["y"] + f["height"] <= grp["y"] + grp["height"]
    assert graph_mod.canvas_map(g, schema.load()) == canvas  # deterministic


def test_cli_stats(rich):
    vault, _ = rich
    out = run("graph", cwd=vault)
    assert out.returncode == 0
    assert "Hubs (most linked-to):" in out.stdout and "wiki/concepts/memory.md  Memory" in out.stdout
    assert "Isolated (no links in or out): 1" in out.stdout
    assert json.loads(run("graph", "stats", "--json", cwd=vault).stdout)["isolated"] == ["wiki/concepts/alone.md"]


def test_cli_obsidian(rich):
    vault, _ = rich
    settings = vault / ".obsidian" / "graph.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps({"scale": 1.5, "colorGroups": []}))
    assert run("graph", "obsidian", "--dry-run", cwd=vault).returncode == 0
    assert json.loads(settings.read_text()) == {"scale": 1.5, "colorGroups": []}
    from conftest import snapshot

    wiki_before = snapshot(vault, "wiki")
    out = run("graph", "obsidian", cwd=vault)
    assert out.returncode == 0 and "backed up" in out.stdout
    data = json.loads(settings.read_text())
    assert data["scale"] == 1.5 and len(data["colorGroups"]) == 7 and data["search"].startswith("-path:")
    assert json.loads((vault / ".obsidian" / "graph.json.akasha-backup").read_text()) == {"scale": 1.5, "colorGroups": []}
    assert "backed up" not in run("graph", "obsidian", cwd=vault).stdout  # backup only once
    assert snapshot(vault, "wiki") == wiki_before  # nothing in the wiki touched


def test_cli_obsidian_refuses_symlink(rich, tmp_path):
    vault, _ = rich
    (tmp_path / "elsewhere").mkdir()
    (vault / ".obsidian").symlink_to(tmp_path / "elsewhere")
    assert run("graph", "obsidian", cwd=vault).returncode == 2
    assert not list((tmp_path / "elsewhere").iterdir())


def test_cli_map_commit_idempotent_undo_and_lint(rich):
    vault, _ = rich
    git(vault, "add", "-A")
    git(vault, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "pages")
    assert "dry run: nothing written" in run("graph", "map", "--dry-run", cwd=vault).stdout
    assert not (vault / "wiki/map.canvas").exists()
    out = run("graph", "map", cwd=vault)
    assert out.returncode == 0 and "commit " in out.stdout
    assert "Akasha-Operation: graph" in git(vault, "log", "-1", "--format=%B")
    assert "already up to date" in run("graph", "map", cwd=vault).stdout
    assert "map-stale" not in run("lint", cwd=vault).stdout
    (vault / "wiki/concepts/new.md").write_text((vault / "wiki/concepts/alone.md").read_text().replace("Alone", "New"))
    assert "[map-stale] wiki/map.canvas" in run("lint", cwd=vault).stdout
    (vault / "wiki/concepts/new.md").unlink()
    assert run("undo", cwd=vault).returncode == 0
    assert not (vault / "wiki/map.canvas").exists()


def test_graph_skill():
    from lib import frontmatter

    meta, body = frontmatter.parse((ROOT / "skills" / "graph" / "SKILL.md").read_text())
    assert meta["name"] == "graph" and meta.get("disable-model-invocation") is True
    assert "\n" not in meta["description"] and len(meta["description"]) <= 140
    for needle in ("akashactl graph stats", "akashactl graph obsidian --dry-run", "akashactl graph map --dry-run",
                   "explicit yes", "akashactl undo"):
        assert needle in body
