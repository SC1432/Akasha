"""Replacing an unreadable original (old .ppt) with a readable export."""

import subprocess

import pytest

from conftest import ROOT, git
from lib import capture as cap
from lib import supersede as sup
from lib import vault as vault_mod
from lib.pages import load_manifest, load_pages, waiting_hashes

WRAPPER = ROOT / "bin" / "akashactl"


def run(*args, cwd=None):
    return subprocess.run([str(WRAPPER), *args], cwd=cwd, capture_output=True, text=True)


@pytest.fixture
def ppt_vault(fixture_vault):
    """Two old .ppt decks captured without readable text (extract=False keeps LibreOffice out of it)."""
    inbox = fixture_vault / "inbox"
    (inbox / "Topic 17 Wind and Deserts.ppt").write_bytes(b"\xd0\xcf\x11\xe0 old binary 17")
    (inbox / "Topic 18 Shorelines.ppt").write_bytes(b"\xd0\xcf\x11\xe0 old binary 18")
    v = vault_mod.open_vault(fixture_vault)
    cap.capture(v, extract=False)
    return fixture_vault, v


def by_name(vault):
    return {e["name"]: e for e in load_manifest(vault_mod.open_vault(vault)).values()}


def test_export_with_same_name_replaces_original(ppt_vault):
    vault, v = ppt_vault
    (vault / "inbox" / "topic 17 wind and deserts.PDF").write_bytes(b"%PDF-1.4 exported deck 17")
    res = cap.capture(v, extract=False)
    assert [(o["name"], n["name"]) for o, n in res.superseded] == [("Topic 17 Wind and Deserts.ppt", "topic 17 wind and deserts.PDF")]
    e = by_name(vault)
    old, new = e["Topic 17 Wind and Deserts.ppt"], e["topic 17 wind and deserts.PDF"]
    assert old["superseded_by"] == new["hash"] and new["replaces"] == old["hash"]
    waiting = waiting_hashes(load_manifest(v), load_pages(v))
    assert old["hash"] not in waiting and new["hash"] in waiting
    assert e["Topic 18 Shorelines.ppt"]["hash"] in waiting  # untouched
    assert "akasha: capture" in git(vault, "log", "-1", "--format=%s")


def test_no_link_for_readable_or_ambiguous_originals(fixture_vault):
    inbox = fixture_vault / "inbox"
    v = vault_mod.open_vault(fixture_vault)
    (inbox / "a").mkdir()
    (inbox / "b").mkdir()
    (inbox / "a" / "Notes.ppt").write_bytes(b"\xd0\xcf\x11\xe0 one")
    (inbox / "b" / "Notes.ppt").write_bytes(b"\xd0\xcf\x11\xe0 two")
    (inbox / "Lecture.md").write_text("# readable original\n")
    cap.capture(v, extract=False)
    (inbox / "Notes.pdf").write_bytes(b"%PDF ambiguous")
    (inbox / "Lecture.pdf").write_bytes(b"%PDF of a readable file")
    res = cap.capture(v, extract=False)
    assert res.superseded == []  # two Notes.ppt: ambiguous; Lecture.md is already readable


def test_non_readable_replacement_ignored(ppt_vault):
    vault, v = ppt_vault
    (vault / "inbox" / "Topic 17 Wind and Deserts.mp4").write_bytes(b"video")
    assert cap.capture(v, extract=False).superseded == []


def test_manual_supersede_and_undo(ppt_vault):
    vault, v = ppt_vault
    (vault / "inbox" / "Shorelines export.pdf").write_bytes(b"%PDF-1.4 renamed export")
    cap.capture(v, extract=False)
    e = by_name(vault)
    old, new = e["Topic 18 Shorelines.ppt"]["hash"], e["Shorelines export.pdf"]["hash"]
    dry = run("supersede", old[:8], new[:8], "--dry-run", cwd=vault)
    assert dry.returncode == 0 and "would mark Topic 18 Shorelines.ppt" in dry.stdout
    assert "superseded_by" not in by_name(vault)["Topic 18 Shorelines.ppt"]
    out = run("supersede", old[:8], new[:8], cwd=vault)
    assert out.returncode == 0 and "commit " in out.stdout
    assert by_name(vault)["Topic 18 Shorelines.ppt"]["superseded_by"] == new
    assert "replaces Topic 18 Shorelines.ppt" in run("pending", cwd=vault).stdout
    assert run("undo", cwd=vault).returncode == 0
    assert "superseded_by" not in by_name(vault)["Topic 18 Shorelines.ppt"]


@pytest.mark.parametrize("args, message", [
    (("zzzz", "zzzz"), "no captured file matches"),
    (("SAME", "SAME"), "can't replace itself"),
])
def test_supersede_refusals(ppt_vault, args, message):
    vault, v = ppt_vault
    h = by_name(vault)["Topic 17 Wind and Deserts.ppt"]["hash"][:10]
    args = tuple(h if a == "SAME" else a for a in args)
    with pytest.raises(sup.SupersedeError, match=message):
        sup.supersede(v, *args)


def test_supersede_refuses_ingested_original(fixture_vault):
    v = vault_mod.open_vault(fixture_vault)
    cap.capture(v, extract=False)
    files = load_manifest(v)
    reel = next(h for h, e in files.items() if e["name"] == "reel-caption.txt")
    other = next(h for h, e in files.items() if e["name"] == "copy-of-article.md")
    page = (f'---\ntype: source\ntitle: Reel\nstatus: ingested\ncreated: 2026-12-06\nupdated: 2026-12-06\ntags: []\n'
            f'generated: true\nraw: "{reel}"\norigin: "inbox:reel-caption.txt"\nkind: text\n---\n# Reel\n')
    (fixture_vault / "wiki/sources/reel.md").write_text(page)
    with pytest.raises(sup.SupersedeError, match="already has a source page"):
        sup.supersede(v, reel[:10], other[:10])


def test_extraction_skips_replaced_originals(ppt_vault):
    from lib import extract as ex

    vault, v = ppt_vault
    (vault / "inbox" / "Topic 17 Wind and Deserts.pdf").write_bytes(b"%PDF-1.4 exported")
    cap.capture(v, extract=False)
    planned = {p["name"] for p in ex.extract_pending(v, dry_run=True).planned}
    assert "Topic 17 Wind and Deserts.ppt" not in planned and "Topic 18 Shorelines.ppt" in planned
