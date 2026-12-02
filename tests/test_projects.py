"""Phase 3: project pages, now.md, `akashactl projects`, `akashactl brief` and the SessionStart hook."""

import datetime
import json
import os
import re
import subprocess

import pytest

from conftest import ROOT, git
from lib import apply as apply_mod
from lib import frontmatter, schema
from lib import plan as plan_mod
from lib import projects as proj
from lib import undo as undo_mod
from lib import vault as vault_mod
from lib.pages import load_pages

WRAPPER = ROOT / "bin" / "akashactl"
TODAY = datetime.date.today()
PLACEHOLDER_RE = re.compile(r"\{\{([^}]*)\}\}")


def run(*args, cwd=None, stdin=None, env=None):
    return subprocess.run([str(WRAPPER), *args], cwd=cwd, capture_output=True, text=True, input=stdin,
                          env={**os.environ, **(env or {})})


def project_page(name, slug, touched, status="active", next_action="Write the parser"):
    text = (ROOT / "templates" / "project.md").read_text()
    values = {"Project name": name, "today": TODAY.isoformat(), "tags": "project",
              "the next concrete step, small enough to start today": next_action,
              "related-page-slug": "spaced-repetition", "what happened": "Started."}
    text = PLACEHOLDER_RE.sub(lambda m: values.get(m.group(1), "filler"), text)
    text = text.replace(f"last_touched: {TODAY.isoformat()}", f"last_touched: {touched.isoformat()}")
    text = text.replace("status: active", f"status: {status}")
    return {"action": "create", "path": f"wiki/projects/{slug}.md", "content": text}


@pytest.fixture
def ctx(fixture_vault):
    return fixture_vault, vault_mod.open_vault(fixture_vault), schema.load()


def apply(ctx, *pages, op="project", log="Projects"):
    _, v, s = ctx
    plan = plan_mod.validate_plan({"operation": op, "log": log, "pages": list(pages)}, v, s)
    return apply_mod.apply_plan(plan, v, s)


def three_projects(ctx):
    apply(ctx,
          project_page("Akasha", "akasha", TODAY, next_action="Run the trial checklist"),
          project_page("Honours thesis", "honours-thesis", TODAY - datetime.timedelta(days=20),
                       next_action="Email supervisor"),
          project_page("Old game", "old-game", TODAY - datetime.timedelta(days=3), status="paused"))


# --- template and now.md ---------------------------------------------------------


def test_project_template_passes_schema(ctx):
    meta, body = frontmatter.parse(project_page("Akasha", "akasha", TODAY)["content"])
    assert meta["type"] == "project" and meta["status"] == "active" and "## Log" in body
    apply(ctx, project_page("Akasha", "akasha", TODAY))


def test_now_md_lists_active_by_last_touched_with_stale_flag(ctx):
    three_projects(ctx)
    now = (ctx[0] / "wiki/now.md").read_text()
    assert now.startswith("# Now\n\n" + proj.NOW_NOTE)
    assert "1 paused · 0 done" in now and "2 active" in now
    active = now.split("## Active")[1].split("## Paused")[0]
    assert active.index("Akasha") < active.index("Honours thesis")
    assert "next: Run the trial checklist · touched today" in active
    assert "next: Email supervisor · touched 20 days ago · **stale (20 days)**" in active
    assert "[[wiki/projects/old-game|Old game]] (touched 3 days ago)" in now.split("## Paused")[1]


def test_stale_threshold_is_14_days():
    p = proj.Project("p", "p", "P", "active", "x", TODAY - datetime.timedelta(days=13))
    assert not p.stale(TODAY)
    p.last_touched = TODAY - datetime.timedelta(days=14)
    assert p.stale(TODAY)
    p.status = "paused"
    assert not p.stale(TODAY)


def test_now_md_regenerated_and_undone(ctx):
    before = (ctx[0] / "wiki/now.md").read_text()
    three_projects(ctx)
    assert "wiki/now.md" in git(ctx[0], "show", "--name-only", "--format=", "HEAD").split()
    undo_mod.undo(ctx[1])
    assert (ctx[0] / "wiki/now.md").read_text() == before


def test_plans_cannot_write_now(ctx):
    with pytest.raises(plan_mod.PlanError, match="maintained by akashactl"):
        apply(ctx, {"action": "update", "path": "wiki/now.md", "base_hash": "0" * 64, "content": "---\n---\n"})


def test_project_must_be_in_projects_folder(ctx):
    page = project_page("Akasha", "akasha", TODAY)
    page["path"] = "wiki/concepts/akasha.md"
    with pytest.raises(plan_mod.PlanError, match="belong directly in wiki/projects/"):
        apply(ctx, page)


def test_project_update_flow(ctx):
    """What /akasha:project update does: prepend a log line, move last_touched and next_action."""
    three_projects(ctx)
    vault = ctx[0]
    path = "wiki/projects/honours-thesis.md"
    old = (vault / path).read_text()
    new = (old.replace("## Log\n\n", f"## Log\n\n- {TODAY}: Sent the draft outline.\n")
              .replace(f"last_touched: {(TODAY - datetime.timedelta(days=20)).isoformat()}", f"last_touched: {TODAY}")
              .replace('next_action: "Email supervisor"', 'next_action: "Book a meeting for feedback"'))
    apply(ctx, {"action": "update", "path": path, "base_hash": plan_mod.sha256_file(vault / path), "content": new},
          log="Honours thesis: sent outline")
    now = (vault / "wiki/now.md").read_text()
    assert "next: Book a meeting for feedback · touched today" in now and "stale" not in now


# --- projects CLI ------------------------------------------------------------------


def test_projects_cli(ctx):
    three_projects(ctx)
    out = run("projects", cwd=ctx[0])
    assert out.returncode == 0
    lines = out.stdout.splitlines()
    assert lines[0].startswith("active  wiki/projects/akasha.md  Akasha  next: Run the trial checklist  (0d ago)")
    assert "STALE" in lines[1] and "paused" in lines[2]
    assert "3 projects (done ones hidden" in out.stdout
    data = json.loads(run("projects", "--json", cwd=ctx[0]).stdout)
    assert [p["stale"] for p in data] == [False, True, False] and data[1]["age_days"] == 20


def test_done_projects_hidden_unless_all(ctx):
    apply(ctx, project_page("Shipped", "shipped", TODAY, status="done"))
    assert "Shipped" not in run("projects", cwd=ctx[0]).stdout
    assert "Shipped" in run("projects", "--all", cwd=ctx[0]).stdout


# --- brief ---------------------------------------------------------------------------


def test_brief_content_order(ctx):
    three_projects(ctx)
    out = run("brief", cwd=ctx[0])
    assert out.returncode == 0
    text = out.stdout
    assert text.splitlines()[0].startswith(f"Akasha brief · vault · {TODAY.isoformat()}")
    assert text.index("Active projects (2)") < text.index("Recent Akasha activity")
    assert "- Akasha [wiki/projects/akasha.md]: next: Run the trial checklist · touched today" in text
    assert "Email supervisor · touched 20 days ago · STALE" in text
    assert "Paused projects: 1" in text
    assert "/akasha:ask" in text and len(text) <= proj.BRIEF_LIMIT


def test_brief_counts_waiting_and_inbox(ctx):
    before = run("brief", cwd=ctx[0]).stdout
    assert "7 new files in inbox/ not captured yet" in before  # 7 non-empty files (two share content); empty.txt and .DS_Store skipped
    run("capture", cwd=ctx[0])
    text = run("brief", cwd=ctx[0]).stdout
    assert "6 captured sources waiting for /akasha:ingest" in text and "inbox/" not in text.split("Waiting:")[1].split("\n")[0]


def test_brief_warns_about_interrupted_write(ctx):
    (ctx[0] / ".akasha").mkdir()
    (ctx[0] / ".akasha/lock").write_text("{}")
    assert "interrupted; run `akashactl recover --dry-run`" in run("brief", cwd=ctx[0]).stdout


def test_brief_is_capped(ctx):
    pages = [project_page(f"Project {i:02d} " + "x" * 60, f"p{i:02d}", TODAY, next_action="y" * 150) for i in range(40)]
    apply(ctx, *pages)
    _, v, _ = ctx
    text = proj.render_brief(v, load_pages(v), "", datetime.datetime.now())
    assert len(text) <= proj.BRIEF_LIMIT and text.endswith("… (brief truncated; see wiki/now.md)\n")
    assert text.startswith("Akasha brief")


def test_brief_without_projects(ctx):
    assert "No active projects (/akasha:project new starts one)." in run("brief", cwd=ctx[0]).stdout


# --- the SessionStart hook ------------------------------------------------------------


def hook_command():
    data = json.loads((ROOT / "hooks" / "hooks.json").read_text())
    (entry,) = data["hooks"]["SessionStart"]
    (hook,) = entry["hooks"]
    return hook


def test_hooks_json_shape():
    hook = hook_command()
    assert hook["type"] == "command" and hook["timeout"] <= 60
    assert hook["command"] == '"${CLAUDE_PLUGIN_ROOT}/bin/akashactl" brief --hook'


def run_hook(cwd):
    cmd = hook_command()["command"].replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT))
    return subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True,
                          input=json.dumps({"source": "startup", "cwd": str(cwd)}))


def test_hook_prints_brief_in_vault_and_subfolder(ctx):
    three_projects(ctx)
    for cwd in (ctx[0], ctx[0] / "wiki" / "concepts"):
        out = run_hook(cwd)
        assert out.returncode == 0 and out.stdout.startswith("Akasha brief") and out.stderr == ""


def test_hook_silent_outside_vaults(tmp_path):
    out = run_hook(tmp_path)
    assert out.returncode == 0 and out.stdout == "" and out.stderr == ""


def test_hook_silent_on_broken_vault(tmp_path):
    (tmp_path / "akasha.json").write_text("{not json")
    out = run_hook(tmp_path)
    assert out.returncode == 0 and out.stdout == ""


def test_brief_without_hook_flag_errors_outside_vault(tmp_path):
    out = run("brief", cwd=tmp_path)
    assert out.returncode == 2 and "akasha.json" in out.stderr


# --- skills ---------------------------------------------------------------------------


def test_project_and_brief_skills():
    for name in ("project", "brief"):
        meta, body = frontmatter.parse((ROOT / "skills" / name / "SKILL.md").read_text())
        assert meta["name"] == name and "\n" not in meta["description"] and len(meta["description"]) <= 120
        assert "disable-model-invocation" not in meta  # usable from plain conversation
    _, body = frontmatter.parse((ROOT / "skills" / "project" / "SKILL.md").read_text())
    assert "--dry-run" in body and "explicit yes" in body and "outside the vault" in body
    _, body = frontmatter.parse((ROOT / "skills" / "brief" / "SKILL.md").read_text())
    assert "never writes" in body and "akashactl brief" in body
