"""Finished inbox files move to ingested/, and back if they become waiting again (ADR-0019)."""

import hashlib
import json
import subprocess

import pytest

from conftest import ROOT, git
from lib import frontmatter
from lib import tidy as tidy_mod
from lib import vault as vault_mod

WRAPPER = ROOT / "bin" / "akashactl"


def run(*args, cwd):
    return subprocess.run([str(WRAPPER), *args], cwd=cwd, capture_output=True, text=True)


def source_plan(raw_hash, slug="reel-caption"):
    content = frontmatter.render({
        "type": "source", "title": "Reel caption", "status": "ingested",
        "created": "2026-12-06", "updated": "2026-12-06", "tags": [], "generated": True,
        "raw": raw_hash, "origin": "inbox:reel-caption.txt", "kind": "text",
    }, "# Reel caption\n\nA caption.\n")
    return {"operation": "ingest", "log": "Ingested Reel caption",
            "pages": [{"action": "create", "path": f"wiki/sources/{slug}.md", "content": content}]}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def captured(fixture_vault):
    out = run("capture", cwd=fixture_vault)
    assert out.returncode == 0, out.stderr
    return fixture_vault


def ingest(vault, tmp_path, raw_hash):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(source_plan(raw_hash)))
    return run("apply", str(plan), cwd=vault)


def test_ingest_moves_the_file_and_undo_brings_it_back(captured, tmp_path):
    reel = captured / "inbox" / "reels" / "reel-caption.txt"
    digest = sha(reel)
    before = sorted(p.name for p in (captured / "inbox").rglob("*") if p.is_file())

    out = ingest(captured, tmp_path, digest)
    assert out.returncode == 0, out.stderr
    assert "moved ingested inbox/reels/reel-caption.txt -> ingested/reels/reel-caption.txt" in out.stdout
    moved = captured / "ingested" / "reels" / "reel-caption.txt"
    assert moved.is_file() and sha(moved) == digest
    assert not (captured / "inbox" / "reels").exists()  # the emptied subfolder is removed
    assert (captured / "inbox").is_dir()
    assert "ingested/" not in git(captured, "status", "--porcelain", "--untracked-files=all")  # outside git

    out = run("undo", cwd=captured)
    assert out.returncode == 0, out.stderr
    assert "moved back to the inbox (waiting again): ingested/reels/reel-caption.txt -> inbox/reels/reel-caption.txt" in out.stdout
    assert reel.is_file() and sha(reel) == digest
    assert sorted(p.name for p in (captured / "inbox").rglob("*") if p.is_file()) == before


def test_capture_tidies_earlier_ingests_and_duplicates(captured, tmp_path):
    article = captured / "inbox" / "spaced-repetition-article.md"
    copy = captured / "inbox" / "copy-of-article.md"
    assert sha(article) == sha(copy)  # the fixture's duplicate pair
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(source_plan(sha(article), slug="article")))
    # Apply through the library, so only capture's tidy can move the files.
    from lib import apply as apply_mod, plan as plan_mod, schema
    vault = vault_mod.open_vault(captured)
    apply_mod.apply_plan(plan_mod.validate_plan(json.loads(plan.read_text()), vault, schema.load()),
                         vault, schema.load())

    dry = run("capture", "--dry-run", cwd=captured)
    assert "would move ingested inbox/copy-of-article.md -> ingested/copy-of-article.md" in dry.stdout
    assert article.is_file() and not (captured / "ingested").exists()

    out = run("capture", cwd=captured)
    assert out.returncode == 0, out.stderr
    assert not article.exists() and not copy.exists()
    assert (captured / "ingested" / "spaced-repetition-article.md").is_file()
    assert (captured / "ingested" / "copy-of-article.md").is_file()
    assert (captured / "ingested" / ".gitignore").read_text() == "*\n"
    assert (captured / "inbox" / "feynman.url").is_file()  # not ingested: stays


def test_name_clash_gets_a_number(captured, tmp_path):
    reel = captured / "inbox" / "reels" / "reel-caption.txt"
    taken = captured / "ingested" / "reels" / "reel-caption.txt"
    taken.parent.mkdir(parents=True)
    taken.write_text("an older file with the same name")
    (captured / "ingested" / ".gitignore").write_text("*\n")
    out = ingest(captured, tmp_path, sha(reel))
    assert out.returncode == 0, out.stderr
    assert (captured / "ingested" / "reels" / "reel-caption (2).txt").is_file()
    assert taken.read_text() == "an older file with the same name"


def test_refuses_a_folder_that_isnt_akashas(captured, tmp_path):
    (captured / "ingested").mkdir()
    (captured / "ingested" / "my-notes.md").write_text("mine")
    out = ingest(captured, tmp_path, sha(captured / "inbox" / "reels" / "reel-caption.txt"))
    assert out.returncode == 0  # the ingest itself still succeeds
    assert "couldn't tidy the inbox" in out.stderr and "isn't Akasha's" in out.stderr
    assert (captured / "inbox" / "reels" / "reel-caption.txt").is_file()


def test_personal_folder_named_ingested_is_refused(captured):
    cfg = json.loads((captured / "akasha.json").read_text())
    cfg["personal"] = ["personal", "ingested"]
    (captured / "akasha.json").write_text(json.dumps(cfg))
    vault = vault_mod.open_vault(captured)
    from lib import pages
    manifest = pages.load_manifest(vault)
    reel_hash = sha(captured / "inbox" / "reels" / "reel-caption.txt")
    # Pretend it's finished by marking it replaced.
    manifest[reel_hash]["superseded_by"] = "x"
    (captured / ".raw" / "manifest.json").write_text(json.dumps({"files": manifest}))
    with pytest.raises(vault_mod.VaultError, match="personal folder"):
        tidy_mod.tidy(vault)
