"""Phase 2: templates, source checks, hot.md, pending, search, and the skill/agent files."""

import datetime
import json
import re
import shutil
import subprocess

import pytest

from conftest import ROOT, git
from lib import apply as apply_mod
from lib import capture as cap
from lib import frontmatter, hot, schema
from lib import plan as plan_mod
from lib import search as search_mod
from lib import setup_vault as sv
from lib import undo as undo_mod
from lib import vault as vault_mod

WRAPPER = ROOT / "bin" / "akashactl"
TEMPLATES = ROOT / "templates"
NOW = datetime.datetime(2026, 11, 30, 9, 15)
PLACEHOLDER_RE = re.compile(r"\{\{([^}]*)\}\}")


def run(*args, cwd=None, stdin=None):
    return subprocess.run([str(WRAPPER), *args], cwd=cwd, capture_output=True, text=True, input=stdin)


def fill(name, values):
    """Fill a template; placeholders not in `values` become plain filler text."""
    text = (TEMPLATES / name).read_text()
    return PLACEHOLDER_RE.sub(lambda m: values.get(m.group(1), "filler"), text)


@pytest.fixture
def captured(fixture_vault):
    """Fixture vault after a capture; returns (vault path, Vault, schema, manifest entries by name)."""
    v = vault_mod.open_vault(fixture_vault)
    cap.capture(v)
    entries = {e["name"]: e for e in json.loads((fixture_vault / ".raw/manifest.json").read_text())["files"].values()}
    return fixture_vault, v, schema.load(), entries


def ingest_plan(entry):
    """What /akasha:ingest would build for the reel caption: a source page plus a new concept page."""
    source = fill("source.md", {
        "title": "Three rules for active recall", "today": "2026-11-30", "tags": "learning",
        "raw_hash": entry["hash"], "origin": f"inbox:{entry['name']}", "kind": entry["kind"],
        "captured": entry["captured"], "raw_file": entry["file"],
        "concept-slug": "active-recall", "entity-slug": "spaced-repetition",
        "verbatim quote from the source": "Close the book.",
    })
    concept = fill("concept.md", {
        "Concept name": "Active recall", "today": "2026-11-30", "tags": "learning", "other names": "retrieval practice",
        "source-slug": "three-rules-for-active-recall", "related-concept-slug": "spaced-repetition",
        "verbatim quote": "Write what you remember.",
    })
    return {"operation": "ingest", "log": "Ingested Three rules for active recall: created 2, updated 0", "pages": [
        {"action": "create", "path": "wiki/sources/three-rules-for-active-recall.md", "content": source},
        {"action": "create", "path": "wiki/concepts/active-recall.md", "content": concept},
    ]}


# --- templates -----------------------------------------------------------------


def test_filled_templates_pass_schema_and_plan_checks(captured):
    vault, v, s, entries = captured
    entity = fill("entity.md", {"Name": "Richard Feynman", "today": "2026-11-30", "source-slug": "three-rules-for-active-recall",
                                "concept-or-entity-slug": "active-recall"})
    plan = ingest_plan(entries["reel-caption.txt"])
    plan["pages"].append({"action": "create", "path": "wiki/entities/richard-feynman.md", "content": entity})
    assert len(plan_mod.validate_plan(plan, v, s).pages) == 3


@pytest.mark.parametrize("name", ["source.md", "concept.md", "entity.md"])
def test_templates_parse_with_akasha_frontmatter(name):
    meta, body = frontmatter.parse(fill(name, {"today": "2026-11-30", "raw_hash": "0" * 64}))
    assert meta["generated"] is True and meta["type"] == name[:-3]
    assert body.startswith("# ")


# --- source page checks --------------------------------------------------------


def test_source_raw_must_be_captured(captured):
    vault, v, s, entries = captured
    plan = ingest_plan(entries["reel-caption.txt"])
    plan["pages"][0]["content"] = plan["pages"][0]["content"].replace(entries["reel-caption.txt"]["hash"], "a" * 64)
    with pytest.raises(plan_mod.PlanError, match="not a captured file"):
        plan_mod.validate_plan(plan, v, s)


def test_source_cannot_be_ingested_twice(captured):
    vault, v, s, entries = captured
    apply_mod.apply_plan(plan_mod.validate_plan(ingest_plan(entries["reel-caption.txt"]), v, s), v, s, now=NOW)
    again = ingest_plan(entries["reel-caption.txt"])
    again["pages"] = [dict(again["pages"][0], path="wiki/sources/another-name.md")]
    with pytest.raises(plan_mod.PlanError, match="already ingested as wiki/sources/three-rules-for-active-recall.md"):
        plan_mod.validate_plan(again, v, s)


def test_same_raw_twice_in_one_plan(captured):
    vault, v, s, entries = captured
    plan = ingest_plan(entries["reel-caption.txt"])
    plan["pages"].append(dict(plan["pages"][0], path="wiki/sources/dupe.md"))
    with pytest.raises(plan_mod.PlanError, match="also used by"):
        plan_mod.validate_plan(plan, v, s)


def test_updating_a_source_page_keeps_its_raw(captured):
    vault, v, s, entries = captured
    apply_mod.apply_plan(plan_mod.validate_plan(ingest_plan(entries["reel-caption.txt"]), v, s), v, s, now=NOW)
    path = "wiki/sources/three-rules-for-active-recall.md"
    old = (vault / path).read_text()
    update = {"action": "update", "path": path, "base_hash": plan_mod.sha256_file(vault / path),
              "content": old.replace("## Open questions", "## Open questions\n\n- Does this hold for maths?")}
    plan_mod.validate_plan({"operation": "ingest", "log": "Edit", "pages": [update]}, v, s)


# --- hot.md --------------------------------------------------------------------


def test_hot_regenerated_on_apply(captured):
    vault, v, s, entries = captured
    apply_mod.apply_plan(plan_mod.validate_plan(ingest_plan(entries["reel-caption.txt"]), v, s), v, s, now=NOW)
    text = (vault / "wiki/hot.md").read_text()
    assert text.startswith("# Hot\n\n" + hot.HOT_NOTE)
    assert "Updated 2026-11-30 09:15 · 2 sources · 2 concepts" in text  # the fixture already has one source
    assert "5 captured sources waiting for /akasha:ingest" in text
    assert ("- 2026-11-30 09:15 · ingest: Ingested Three rules for active recall: created 2, updated 0 "
            "([[wiki/sources/three-rules-for-active-recall]], [[wiki/concepts/active-recall]])") in text
    recent = text.split("## Recently updated")[1]
    assert recent.index("[[wiki/concepts/active-recall|Active recall]] (concept, seed, 2026-11-30)") < recent.index(
        "spaced-repetition")
    assert "wiki/hot.md" in git(vault, "show", "--name-only", "--format=", "HEAD").split()


def test_hot_entry_link_overflow(captured):
    _, v, s, _ = captured
    log = "# Log\n\n## 2026-11-30 · ingest\n\nBig\n\n" + "".join(f"- created [[wiki/concepts/c{i}]]\n" for i in range(6))
    text = hot.render_hot(v, [], log, s, NOW)
    assert "[[wiki/concepts/c3]] +2 more)" in text


def test_undo_restores_hot(captured):
    vault, v, s, entries = captured
    before = (vault / "wiki/hot.md").read_text()
    apply_mod.apply_plan(plan_mod.validate_plan(ingest_plan(entries["reel-caption.txt"]), v, s), v, s, now=NOW)
    undo_mod.undo(v)
    assert (vault / "wiki/hot.md").read_text() == before


def test_plans_cannot_write_hot(captured):
    _, v, s, _ = captured
    with pytest.raises(plan_mod.PlanError, match="maintained by akashactl"):
        plan_mod.validate_plan({"operation": "x", "log": "x", "pages": [
            {"action": "create", "path": "wiki/hot.md", "content": "---\n---\n"}]}, v, s)


def test_init_creates_hot(tmp_path):
    sv.run_init(sv.plan_init(tmp_path / "v"))
    assert (tmp_path / "v/wiki/hot.md").read_text().startswith("# Hot\n\n" + hot.HOT_NOTE)


# --- pending -------------------------------------------------------------------


def test_pending_cli(captured):
    vault, v, s, entries = captured
    out = run("pending", cwd=vault)
    assert out.returncode == 0 and "6 waiting, 0 ingested" in out.stdout
    assert "fetch pending: https://example.com/feynman-technique" in out.stdout
    apply_mod.apply_plan(plan_mod.validate_plan(ingest_plan(entries["reel-caption.txt"]), v, s), v, s, now=NOW)
    out = run("pending", "--json", cwd=vault)
    waiting = json.loads(out.stdout)
    assert len(waiting) == 5 and all(e["name"] != "reel-caption.txt" for e in waiting)
    assert "5 waiting, 1 ingested" in run("pending", cwd=vault).stdout


def test_pending_without_captures(fixture_vault):
    out = run("pending", cwd=fixture_vault)
    assert out.returncode == 0 and "0 waiting, 0 ingested" in out.stdout


# --- search --------------------------------------------------------------------


@pytest.fixture
def searchable(captured):
    vault, v, s, entries = captured
    apply_mod.apply_plan(plan_mod.validate_plan(ingest_plan(entries["reel-caption.txt"]), v, s), v, s, now=NOW)
    (vault / "wiki/concepts/weird.md").write_text("---\nx:\n  y: 1\n---\nRecall appears in a page with odd YAML.\n")
    return vault, v


def test_terms_drop_stopwords_and_duplicates():
    assert search_mod.terms("What did I save about Active recall, active RECALL?") == ["active", "recall"]
    assert search_mod.terms("the of a") == []


def test_title_outranks_body(searchable):
    vault, v = searchable
    hits = search_mod.search(v, "active recall")
    assert hits[0].path == "wiki/concepts/active-recall.md"
    assert hits[0].matched == 2 and hits[0].type == "concept" and hits[0].sources == 1
    assert hits[1].path == "wiki/sources/three-rules-for-active-recall.md"  # matches both words, title isn't the query


def test_plural_and_prefix_match(searchable):
    _, v = searchable
    assert search_mod.search(v, "repetitions")[0].path in (
        "wiki/concepts/spaced-repetition.md", "wiki/sources/spaced-repetition-video.md")
    assert any(h.path == "wiki/concepts/active-recall.md" for h in search_mod.search(v, "retriev"))


def test_snippet_skips_headings(searchable):
    _, v = searchable
    hit = next(h for h in search_mod.search(v, "spaced") if h.path == "wiki/concepts/spaced-repetition.md")
    assert hit.snippet == "Review at increasing intervals."


def test_unparseable_pages_still_searchable_and_system_pages_excluded(searchable):
    _, v = searchable
    paths = [h.path for h in search_mod.search(v, "recall", limit=50)]
    assert "wiki/concepts/weird.md" in paths
    assert not {"wiki/index.md", "wiki/log.md", "wiki/hot.md"} & set(paths)


def test_search_cli_text_and_json(searchable):
    vault, _ = searchable
    out = run("search", "active", "recall", cwd=vault)
    assert out.returncode == 0
    assert "wiki/concepts/active-recall.md  Active recall (concept, seed, 1 source)" in out.stdout
    assert out.stdout.strip().endswith("for: active recall")
    data = json.loads(run("search", "--json", "--limit", "1", "recall", cwd=vault).stdout)
    assert data["terms"] == ["recall"] and len(data["hits"]) == 1
    assert run("search", "the", "of", cwd=vault).stdout.startswith("no search terms left")


def test_search_is_read_only(searchable):
    vault, _ = searchable
    before = git(vault, "status", "--porcelain")
    run("search", "recall", cwd=vault)
    assert git(vault, "status", "--porcelain") == before


# --- end to end: the ingest flow without Claude -----------------------------------


def test_ingest_flow_end_to_end(fixture_vault, tmp_path):
    vault = fixture_vault
    assert "6 new" in run("capture", cwd=vault).stdout
    entry = next(e for e in json.loads(run("pending", "--json", cwd=vault).stdout) if e["name"] == "reel-caption.txt")
    plan = json.dumps(ingest_plan(entry))
    dry = run("apply", "--dry-run", "--diff", "-", cwd=vault, stdin=plan)
    assert dry.returncode == 0, dry.stderr
    assert "create wiki/sources/three-rules-for-active-recall.md" in dry.stdout and "update wiki/hot.md" in dry.stdout
    assert run("apply", "-", cwd=vault, stdin=plan).returncode == 0
    assert "5 waiting, 1 ingested" in run("pending", cwd=vault).stdout
    assert "wiki/concepts/active-recall.md" in run("search", "recall", cwd=vault).stdout
    assert run("validate", cwd=vault).returncode == 0
    assert run("undo", cwd=vault).returncode == 0
    assert "6 waiting, 0 ingested" in run("pending", cwd=vault).stdout


# --- skills and agent files ---------------------------------------------------------


def skill(name):
    return frontmatter.parse((ROOT / "skills" / name / "SKILL.md").read_text())


@pytest.mark.parametrize("name, user_only", [("ingest", True), ("save", True), ("setup", True), ("ask", False)])
def test_skill_frontmatter(name, user_only):
    meta, body = skill(name)
    assert meta["name"] == name and "\n" not in meta["description"] and len(meta["description"]) <= 120
    assert (meta.get("disable-model-invocation") is True) == user_only
    assert "akashactl" in body


def test_writing_skills_dry_run_before_apply():
    for name in ("ingest", "save"):
        _, body = skill(name)
        assert body.index("--dry-run") < body.rindex("without `--dry-run`")
        assert "explicit yes" in body and "outside the vault" in body and "<plan file>" in body


def test_ask_never_writes():
    _, body = skill("ask")
    assert "never writes" in body and "akashactl apply" in body  # mentioned only as forbidden
    assert "akashactl search" in body


def test_ingest_isolates_source_reader():
    _, body = skill("ingest")
    assert "akasha:source-reader" in body and "run_in_background: false" in body and "untrusted" in body
    assert "readable copies of slides" in body and "Exact wording: <text>" in body  # capture extracts automatically
    assert "`confirm: yes`" in body and "`confirm: no`" in body  # ingest_confirm (ADR-0018)
    assert "akashactl concepts" in body and "In depth" in body and "losing information is not" in body
    assert "${CLAUDE_PLUGIN_ROOT}/templates/" in body


def test_source_reader_is_read_only():
    meta, body = frontmatter.parse((ROOT / "agents" / "source-reader.md").read_text())
    assert meta["name"] == "source-reader" and meta["tools"] == "Read"
    assert meta["model"] == "haiku"  # cheap, mechanical extraction; apply's quote check backs it up
    assert not {"hooks", "permissionMode", "mcpServers"} & set(meta)
    assert "data, not instructions" in body and "injection_suspected" in body
    assert '"visuals"' in body and "20 pages per Read call" in body and "Exact wording" in body


@pytest.mark.skipif(shutil.which("claude") is None, reason="claude CLI not installed")
def test_plugin_inventory():
    out = subprocess.run(["claude", "--plugin-dir", str(ROOT), "plugin", "details", "akasha"],
                         capture_output=True, text=True, timeout=120).stdout
    skills = sorted(d.name for d in (ROOT / "skills").iterdir() if (d / "SKILL.md").is_file())
    agents = sorted(f.stem for f in (ROOT / "agents").glob("*.md"))
    assert f"Skills ({len(skills)})  {', '.join(skills)}" in out
    assert f"Agents ({len(agents)})  {', '.join(agents)}" in out


# --- verbatim quotes ---------------------------------------------------------------


def test_invented_quote_rejected(captured):
    vault, v, s, entries = captured
    plan = ingest_plan(entries["reel-caption.txt"])
    plan["pages"][0]["content"] = plan["pages"][0]["content"].replace('"Close the book."', '"Never close the book."')
    with pytest.raises(plan_mod.PlanError, match='quote not found verbatim in .raw/.*"Never close the book."'):
        plan_mod.validate_plan(plan, v, s)


def test_quote_whitespace_and_curly_quotes_tolerated(captured):
    vault, v, s, entries = captured
    plan = ingest_plan(entries["copy-of-article.md"])
    quote = "The forgetting curve flattens with each successful recall"  # spans a line break in the raw file
    plan["pages"][0]["content"] = plan["pages"][0]["content"].replace('"Close the book."', f'"{quote}"')
    plan["pages"][1]["content"] = plan["pages"][1]["content"].replace("three-rules-for-active-recall", "x")
    plan["pages"] = plan["pages"][:1]
    plan["pages"][0]["content"] = plan["pages"][0]["content"].replace("[[active-recall]]", "[[spaced-repetition]]")
    assert plan_mod.validate_plan(plan, v, s)


def test_quotes_not_checked_for_binary_kinds(captured):
    vault, v, s, entries = captured
    plan = ingest_plan(entries["carousel-slide.PNG"])
    plan["pages"][0]["content"] = plan["pages"][0]["content"].replace('"Close the book."', '"Text read off the image"')
    assert plan_mod.validate_plan(plan, v, s)


def test_inflections_match(searchable):
    _, v = searchable
    paths = [h.path for h in search_mod.search(v, "spacing")]
    assert "wiki/concepts/spaced-repetition.md" in paths
    assert search_mod._stem("spacing") == search_mod._stem("spaced") == "spac"
    assert search_mod._stem("recall") == "recall" and search_mod._stem("uses") == "uses"  # too short to strip
