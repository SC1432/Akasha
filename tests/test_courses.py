"""Phase 4: course status, built_from provenance checks, templates and the build/refresh cycle."""

import json
import re
import subprocess

import pytest

from conftest import ROOT, git
from lib import apply as apply_mod
from lib import courses
from lib import frontmatter, schema
from lib import plan as plan_mod
from lib import vault as vault_mod
from lib.pages import load_pages

WRAPPER = ROOT / "bin" / "akashactl"
NOTES = "personal/courses/comp4800"
W1, W2 = f"{NOTES}/week1.md", f"{NOTES}/week2.md"
PLACEHOLDER_RE = re.compile(r"\{\{([^}]*)\}\}")


def run(*args, cwd=None):
    return subprocess.run([str(WRAPPER), *args], cwd=cwd, capture_output=True, text=True)


@pytest.fixture
def ctx(fixture_vault):
    return fixture_vault, vault_mod.open_vault(fixture_vault), schema.load()


def bf(vault, path):
    return f"{path}#{courses.note_hash(vault / path)}"


def course_page(vault, kind, notes=(W1, W2), extra=""):
    """A filled course template covering `notes`, one marked section per note."""
    text = (ROOT / "templates" / f"course-{kind}.md").read_text()
    head, _, _ = text.partition("\n## {{Topic from the note}}")
    values = {"COURSE CODE": "COMP 4800", "course-code": "comp4800", "today": "2026-12-02", "notes folder": NOTES}
    head = PLACEHOLDER_RE.sub(lambda m: values.get(m.group(1), "x"), head)
    lines = "\n".join(f'  - "{bf(vault, n)}"' for n in notes)
    head = re.sub(r'built_from:\n  - "[^"]*"', f"built_from:\n{lines}", head)
    sections = []
    for n in notes:
        if kind == "summary":
            body = f"- Spaced practice beats massed practice. (see [[spaced-repetition]])\n\nSource note: [[{n[:-3]}|{n.rsplit('/', 1)[1]}]]"
        else:
            body = f"> [!question]- Why does spacing beat cramming?\n> Spread study gives better retention. ([[{n[:-3]}|note]])"
        sections.append(f"## {n.rsplit('/', 1)[1][:-3]}\n<!-- akasha:from {n} -->\n\n{body}{extra}\n")
    return head + "\n" + "\n".join(sections)


def build(ctx, notes=(W1, W2), base=None):
    vault, v, s = ctx
    pages = []
    for kind in ("summary", "review"):
        path = f"wiki/courses/comp4800/{kind}.md"
        page = {"action": "create", "path": path, "content": course_page(vault, kind, notes)}
        if base:
            page.update(action="update", base_hash=plan_mod.sha256_file(vault / path))
        pages.append(page)
    plan = plan_mod.validate_plan({"operation": "course", "log": "COMP 4800 built", "pages": pages}, v, s)
    return apply_mod.apply_plan(plan, v, s)


def status(ctx, notes=None):
    _, v, _ = ctx
    return courses.course_status(v, load_pages(v), "comp4800", notes)


# --- status ----------------------------------------------------------------------------


def test_missing_course_lists_all_notes_as_new(ctx):
    st = status(ctx, NOTES)
    assert st.state == "missing" and st.new == [W1, W2] and not st.problems
    assert st.hashes[W1] == bf(ctx[0], W1)


def test_missing_course_without_folder(ctx):
    st = status(ctx)
    assert st.problems == ["no notes folder known yet: pass --notes <folder>"]


def test_built_course_is_current(ctx):
    build(ctx)
    st = status(ctx)
    assert st.state == "current" and st.unchanged == [W1, W2] and st.notes_folder == NOTES
    assert st.pages == ["wiki/courses/comp4800/review.md", "wiki/courses/comp4800/summary.md"]


def test_edit_add_remove_make_course_stale(ctx):
    vault = ctx[0]
    build(ctx)
    (vault / W2).write_text((vault / W2).read_text() + "\n- New point from the lecture.\n")
    (vault / NOTES / "week3.md").write_text("# Week 3\n\n- Interleaving.\n")
    (vault / W1).unlink()
    st = status(ctx)
    assert st.state == "stale"
    assert st.changed == [W2] and st.new == [f"{NOTES}/week3.md"] and st.removed == [W1]


def test_bad_inputs(ctx):
    _, v, _ = ctx
    assert "lowercase" in courses.course_status(v, [], "COMP 4800", NOTES).problems[0]
    assert "not a folder" in courses.course_status(v, [], "comp4800", "nope/folder").problems[0]
    assert "not a folder" in courses.course_status(v, [], "comp4800", "../outside").problems[0]


def test_course_status_cli(ctx):
    vault = ctx[0]
    out = run("course-status", "comp4800", "--notes", NOTES, "--hashes", cwd=vault)
    assert out.returncode == 0 and "comp4800: missing (notes: personal/courses/comp4800/)" in out.stdout
    assert f"new       {W1}" in out.stdout and bf(vault, W2) in out.stdout
    assert run("course-status", cwd=vault).stdout.startswith("no courses yet")
    build(ctx)
    assert run("course-status", cwd=vault).stdout.startswith("comp4800: current")
    data = json.loads(run("course-status", "comp4800", "--json", cwd=vault).stdout)
    assert data[0]["state"] == "current"
    assert run("course-status", "comp4800", cwd=vault).returncode == 0
    assert run("course-status", "nope", cwd=vault).returncode == 1


# --- provenance checks in apply ------------------------------------------------------------


def rejected(ctx, content, path="wiki/courses/comp4800/summary.md"):
    _, v, s = ctx
    with pytest.raises(plan_mod.PlanError) as exc:
        plan_mod.validate_plan({"operation": "course", "log": "x",
                                "pages": [{"action": "create", "path": path, "content": content}]}, v, s)
    return "\n".join(exc.value.errors)


def test_stale_hash_rejected(ctx):
    content = course_page(ctx[0], "summary").replace(bf(ctx[0], W1), f"{W1}#000000000000")
    assert "has changed since #000000000000" in rejected(ctx, content)


def test_invented_note_rejected(ctx):
    content = course_page(ctx[0], "summary").replace(bf(ctx[0], W1), f"{NOTES}/week9.md#0123456789ab")
    assert "is not a file in personal/courses/comp4800/" in rejected(ctx, content)


def test_note_outside_notes_folder_rejected(ctx):
    content = course_page(ctx[0], "summary").replace(bf(ctx[0], W1), bf(ctx[0], "personal/journal.md"))
    assert "is not a file in personal/courses/comp4800/" in rejected(ctx, content)


def test_malformed_entry_rejected(ctx):
    content = course_page(ctx[0], "summary").replace(bf(ctx[0], W1), W1)
    assert "must look like 'path#<12 hex>'" in rejected(ctx, content)


def test_bad_notes_folder_rejected(ctx):
    content = course_page(ctx[0], "summary").replace(f'notes: "{NOTES}"', 'notes: "../elsewhere"')
    assert "is not a folder in the vault" in rejected(ctx, content)


def test_wrong_page_name_rejected(ctx):
    assert "named summary.md or review.md" in rejected(ctx, course_page(ctx[0], "summary"),
                                                       path="wiki/courses/comp4800/notes.md")


# --- templates and the build/refresh cycle -----------------------------------------------------


def test_templates_build_both_pages(ctx):
    build(ctx)
    vault = ctx[0]
    review = (vault / "wiki/courses/comp4800/review.md").read_text()
    assert review.count("> [!question]- ") == 2 and f"<!-- akasha:from {W2} -->" in review
    meta, _ = frontmatter.parse(review)
    assert meta["built_from"] == [bf(vault, W1), bf(vault, W2)]
    index = (vault / "wiki/index.md").read_text()
    assert "## Courses" in index and "[[wiki/courses/comp4800/summary|COMP 4800: summary]]" in index


def test_refresh_cycle(ctx):
    vault = ctx[0]
    build(ctx)
    (vault / W2).write_text((vault / W2).read_text() + "\n- Interleaving mixes topics.\n")
    assert status(ctx).changed == [W2]
    _, v, s = ctx
    with pytest.raises(plan_mod.PlanError, match="has changed since"):  # the old built_from is now stale
        path = "wiki/courses/comp4800/summary.md"
        plan_mod.validate_plan({"operation": "course", "log": "x", "pages": [{
            "action": "update", "path": path, "base_hash": plan_mod.sha256_file(vault / path),
            "content": (vault / path).read_text() + "\n"}]}, v, s)
    build(ctx, base=True)  # rebuilt with current hashes
    assert status(ctx).state == "current"
    assert git(vault, "log", "-1", "--format=%s").startswith("akasha: course: COMP 4800 built")


def test_personal_notes_untouched_by_course_build(ctx):
    vault = ctx[0]
    before = {p: p.read_bytes() for p in (vault / "personal").rglob("*") if p.is_file()}
    build(ctx)
    assert {p: p.read_bytes() for p in (vault / "personal").rglob("*") if p.is_file()} == before


def test_course_skill():
    meta, body = frontmatter.parse((ROOT / "skills" / "course" / "SKILL.md").read_text())
    assert meta["name"] == "course" and meta.get("disable-model-invocation") is True
    assert "\n" not in meta["description"] and len(meta["description"]) <= 120
    for needle in ("akashactl course-status", "--hashes", "> [!question]-", "<!-- akasha:from", "--dry-run",
                   "explicit yes", "outside the vault", "never edit them"):
        assert needle in body
