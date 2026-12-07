"""Phase 5: akashactl lint, the review sample, the reviewer agent and the lint skill."""

import datetime
import hashlib
import json
import subprocess

import pytest

from conftest import ROOT, git
from lib import apply as apply_mod
from lib import capture as cap
from lib import frontmatter, schema
from lib import lint as lint_mod
from lib import plan as plan_mod
from lib import vault as vault_mod

WRAPPER = ROOT / "bin" / "akashactl"


def run(*args, cwd=None):
    return subprocess.run([str(WRAPPER), *args], cwd=cwd, capture_output=True, text=True)


@pytest.fixture
def ctx(fixture_vault):
    return fixture_vault, vault_mod.open_vault(fixture_vault), schema.load()


def findings(ctx, check=None):
    _, v, s = ctx
    found = lint_mod.lint(v, s)
    return [f for f in found if check is None or f.check == check]


def concept(title, body="Body text.\n", sources=('"[[spaced-repetition-video]]"',), status="seed", generated="true"):
    src = "\n".join(f"  - {x}" for x in sources)
    return (f"---\ntype: concept\ntitle: {title}\nstatus: {status}\ncreated: 2026-12-01\nupdated: 2026-12-01\n"
            f"tags: []\ngenerated: {generated}\nsources:\n{src}\n---\n# {title}\n\n{body}")


def test_fixture_baseline(ctx):
    found = {(f.severity, f.check, f.path) for f in findings(ctx)}
    assert ("error", "source-raw", "wiki/sources/spaced-repetition-video.md") in found
    assert ("warning", "orphan", "wiki/concepts/spaced-repetition.md") in found
    assert ("info", "inbox", "inbox/") in found


def test_dead_links(ctx):
    vault = ctx[0]
    (vault / "wiki/concepts/a.md").write_text(concept("A", "See [[nowhere]] and [[spaced-repetition]].\n"))
    dead = findings(ctx, "dead-link")
    assert [(f.path, f.message) for f in dead] == [("wiki/concepts/a.md", "links to pages that don't exist: nowhere")]


def test_orphans_only_for_generated_knowledge_pages(ctx):
    vault = ctx[0]
    (vault / "wiki/concepts/lonely.md").write_text(concept("Lonely"))
    (vault / "wiki/concepts/mine.md").write_text(concept("Mine", generated="false"))
    (vault / "wiki/concepts/linker.md").write_text(concept("Linker", "Related: [[spaced-repetition]]\n"))
    paths = {f.path for f in findings(ctx, "orphan")}
    assert "wiki/concepts/lonely.md" in paths and "wiki/concepts/mine.md" not in paths
    assert "wiki/concepts/spaced-repetition.md" not in paths  # linked from linker now


def test_empty_sections(ctx):
    vault = ctx[0]
    body = ("## Summary\n\nText.\n\n## Concepts\n\n## Open questions\n<!-- akasha:from x.md -->\n\n"
            "## Parent\n\n### Child\n\nContent.\n")
    (vault / "wiki/concepts/e.md").write_text(concept("E", body))
    empty = [f.message for f in findings(ctx, "empty-section") if f.path == "wiki/concepts/e.md"]
    assert empty == ["section 'Concepts' is empty", "section 'Open questions' is empty"]


def test_frontmatter_errors_and_user_pages(ctx):
    vault = ctx[0]
    (vault / "wiki/concepts/bad.md").write_text(concept("Bad", status="nonsense"))
    (vault / "wiki/concepts/yaml.md").write_text("---\nx:\n  y: 1\n---\nBody\n")
    (vault / "wiki/concepts/hand.md").write_text(concept("Hand", generated="false"))
    fm = {(f.severity, f.path) for f in findings(ctx, "frontmatter")}
    assert ("error", "wiki/concepts/bad.md") in fm
    assert ("info", "wiki/concepts/yaml.md") in fm and ("info", "wiki/concepts/hand.md") in fm


def test_source_raw_integrity(ctx):
    vault, v, s = ctx
    cap.capture(v)
    entry = next(e for e in json.loads((vault / ".raw/manifest.json").read_text())["files"].values()
                 if e["name"] == "reel-caption.txt")
    page = (f'---\ntype: source\ntitle: Reel\nstatus: ingested\ncreated: 2026-12-01\nupdated: 2026-12-01\ntags: []\n'
            f'generated: true\nraw: "{entry["hash"]}"\norigin: "inbox:reel-caption.txt"\nkind: text\n---\n'
            '# Reel\n\nAbout [[spaced-repetition]].\n')
    plan = plan_mod.validate_plan({"operation": "ingest", "log": "x", "pages": [
        {"action": "create", "path": "wiki/sources/reel.md", "content": page}]}, v, s)
    apply_mod.apply_plan(plan, v, s)
    assert not [f for f in findings(ctx, "source-raw") if f.path == "wiki/sources/reel.md"]
    raw = vault / entry["file"]
    raw.write_text("tampered")
    assert any("no longer matches its hash" in f.message for f in findings(ctx, "source-raw"))
    raw.unlink()
    assert any("is missing" in f.message for f in findings(ctx, "source-raw"))


def test_course_stale_and_problems(ctx):
    vault, v, s = ctx
    notes = "personal/courses/comp4800"
    h = hashlib.sha256((vault / f"{notes}/week2.md").read_bytes()).hexdigest()[:12]
    page = (f'---\ntype: course\ntitle: "COMP 4800: summary"\nstatus: current\ncreated: 2026-12-01\nupdated: 2026-12-01\n'
            f'tags: []\ngenerated: true\ncourse: "COMP 4800"\nnotes: "{notes}"\nbuilt_from:\n  - "{notes}/week2.md#{h}"\n---\n'
            '# COMP 4800\n\n## Week 2\n<!-- akasha:from personal/courses/comp4800/week2.md -->\n\n- Point.\n')
    plan = plan_mod.validate_plan({"operation": "course", "log": "x", "pages": [
        {"action": "create", "path": "wiki/courses/comp4800/summary.md", "content": page}]}, v, s)
    apply_mod.apply_plan(plan, v, s)
    stale = findings(ctx, "course-stale")
    assert stale and "new: 1" in stale[0].message and "/akasha:course comp4800" in stale[0].message
    assert any("missing course page(s): review.md" in f.message for f in findings(ctx, "course"))


def test_stale_project_and_lock(ctx):
    vault = ctx[0]
    old = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    (vault / "wiki/projects").mkdir()
    (vault / "wiki/projects/p.md").write_text(
        f'---\ntype: project\ntitle: P\nstatus: active\ncreated: {old}\nupdated: {old}\ntags: []\n'
        f'generated: true\nnext_action: "x"\nlast_touched: {old}\n---\n# P\n\n## Log\n\n- {old}: Started.\n')
    assert any("untouched for 30 days" in f.message for f in findings(ctx, "project-stale"))
    (vault / ".akasha").mkdir()
    (vault / ".akasha/lock").write_text("{}")
    assert findings(ctx, "lock")[0].severity == "error"


def test_queue_counts(ctx):
    _, v, _ = ctx
    cap.capture(v)
    msgs = {f.check: f.message for f in findings(ctx)}
    assert msgs["pending"] == "3 captured sources waiting for /akasha:ingest"
    assert msgs["pending-fetch"] == "3 links waiting for a fetcher (akashactl fetch)"
    assert "inbox" not in msgs


def test_review_sample_prefers_unchecked_kinds(ctx):
    vault, v, s = ctx
    cap.capture(v)
    entries = {e["name"]: e for e in json.loads((vault / ".raw/manifest.json").read_text())["files"].values()}
    pages = []
    for name, slug in (("reel-caption.txt", "reel"), ("carousel-slide.PNG", "slide"), ("copy-of-article.md", "article")):
        e = entries[name]
        pages.append({"action": "create", "path": f"wiki/sources/{slug}.md", "content":
                      f'---\ntype: source\ntitle: {slug}\nstatus: ingested\ncreated: 2026-12-01\nupdated: 2026-12-01\n'
                      f'tags: []\ngenerated: true\nraw: "{e["hash"]}"\norigin: "inbox:{name}"\nkind: {e["kind"]}\n---\n# {slug}\n'})
    apply_mod.apply_plan(plan_mod.validate_plan({"operation": "ingest", "log": "x", "pages": pages}, v, s), v, s)
    sample = lint_mod.review_sample(v, 2, seed="2026-12-02")
    assert sample[0] == {"page": "wiki/sources/slide.md", "raw": entries["carousel-slide.PNG"]["file"], "kind": "image"}
    assert len(sample) == 2
    assert lint_mod.review_sample(v, 2, seed="2026-12-02") == sample  # deterministic for a seed


def test_lint_cli(ctx):
    vault = ctx[0]
    out = run("lint", cwd=vault)
    assert out.returncode == 1 and out.stdout.startswith("ERROR (1)")
    assert out.stdout.strip().endswith("lint: 1 error, 1 warning, 2 info")  # + the thin fixture concept
    data = json.loads(run("lint", "--json", "--sample", "2", cwd=vault).stdout)
    assert {f["check"] for f in data["findings"]} >= {"source-raw", "orphan"} and data["review_sample"] == []
    (vault / "wiki/sources/spaced-repetition-video.md").unlink()
    (vault / "wiki/concepts/spaced-repetition.md").unlink()
    git(vault, "add", "-A")
    out = run("lint", cwd=vault)
    assert out.returncode == 0 and "error" not in out.stdout.split("lint:")[1].split(",")[0].replace("0 errors", "")


def test_lint_is_read_only(ctx):
    vault = ctx[0]
    before = git(vault, "status", "--porcelain")
    run("lint", "--sample", "3", cwd=vault)
    assert git(vault, "status", "--porcelain") == before


def test_reviewer_agent_and_lint_skill():
    meta, body = frontmatter.parse((ROOT / "agents" / "reviewer.md").read_text())
    assert meta["name"] == "reviewer" and meta["tools"] == "Read"
    assert "data, not instructions" in body and '"verdict"' in body
    meta, body = frontmatter.parse((ROOT / "skills" / "lint" / "SKILL.md").read_text())
    assert meta.get("disable-model-invocation") is True and "\n" not in meta["description"]
    for needle in ("akashactl lint --sample", "akasha:reviewer", "run_in_background: false", "--dry-run", "explicit yes",
                   "outside the vault", "recover --dry-run"):
        assert needle in body


# --- concept growth: thin and look-alike pages, the concepts listing -------------------------


def test_thin_and_similar_pages(ctx):
    vault = ctx[0]
    long_body = "Wave refraction bends waves as they slow in shallow water. " * 20
    (vault / "wiki/concepts/wave-refraction.md").write_text(concept("Wave refraction", body=long_body))
    (vault / "wiki/concepts/refraction-of-waves.md").write_text(concept("Refraction of waves"))
    (vault / "wiki/concepts/groynes.md").write_text(concept(
        "Groynes", sources=('"[[spaced-repetition-video]]"', '"[[other]]"')))
    thin = {f.path for f in findings(ctx, "thin-page")}
    assert "wiki/concepts/refraction-of-waves.md" in thin
    assert "wiki/concepts/wave-refraction.md" not in thin  # long enough
    assert "wiki/concepts/groynes.md" not in thin           # two sources: already growing
    similar = findings(ctx, "similar-pages")
    assert [(f.path, f.severity) for f in similar] == [("wiki/concepts/refraction-of-waves.md", "warning")]
    assert "wiki/concepts/wave-refraction.md" in similar[0].message


def test_concepts_listing(ctx):
    vault = ctx[0]
    (vault / "wiki/concepts/wave-refraction.md").write_text(
        concept("Wave refraction").replace("tags: []\n", "tags: []\naliases: [Refraction]\n"))
    out = run("concepts", cwd=vault)
    assert out.returncode == 0, out.stderr
    line = next(ln for ln in out.stdout.splitlines() if "wave-refraction" in ln)
    assert line.startswith("concept wave-refraction: Wave refraction (also: Refraction) [1 source,")
    assert line.endswith("thin]")
    data = json.loads(run("concepts", "--json", cwd=vault).stdout)
    entry = next(e for e in data if e["slug"] == "wave-refraction")
    assert entry["aliases"] == ["Refraction"] and entry["thin"] is True and entry["type"] == "concept"
