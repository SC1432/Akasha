"""akashactl: the only process that writes to an Akasha vault.

Skills and agents produce write plans; this CLI validates and applies them.
Implemented: `init`, `capture`, `apply`, `undo`, `recover`, the read-only `pending`, `search`,
`projects`, `brief`, `course-status`, `lint`, `validate` and `hash`, `extract` (text from slides,
documents and EPUBs), `supersede` (mark an unreadable original as replaced), and the capture and automation
commands `drop`, `fetch`, `bot`, `digest` and `schedule` (Phase 7), and `graph` (stats, Obsidian
Graph view colours, a Canvas map).
`brief` and `lint` arrive per docs/roadmap.md.
"""

import sys

if sys.version_info < (3, 11):
    sys.exit(
        f"akashactl needs Python 3.11 or newer (found {sys.version.split()[0]}). "
        "On macOS, install it with Homebrew: brew install python"
    )

import argparse
import json
import subprocess
import tomllib
from pathlib import Path

# Run with `python3 -I`, which does not add this directory to sys.path; add it explicitly.
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from lib import apply as apply_mod  # noqa: E402
from lib import capture, frontmatter, gitops, plan as plan_mod, schema, setup_vault, undo as undo_mod  # noqa: E402
from lib import courses as courses_mod  # noqa: E402
from lib import lint as lint_mod  # noqa: E402
from lib import pages as pages_mod  # noqa: E402
from lib import projects as projects_mod  # noqa: E402
from lib import recover as recover_mod  # noqa: E402
from lib import search as search_mod  # noqa: E402
from lib import vault as vault_mod  # noqa: E402

PLUGIN_ROOT = SCRIPTS_DIR.parent
EXTRACTABLE = {".pptx", ".docx", ".epub", ".ppt", ".pps", ".pot", ".doc", ".rtf", ".xls", ".xlsx", ".odp", ".odt",
               ".key", ".pages"}


def plugin_version() -> str:
    manifest = PLUGIN_ROOT / ".claude-plugin" / "plugin.json"
    return json.loads(manifest.read_text(encoding="utf-8"))["version"]


def cmd_validate(args: argparse.Namespace) -> int:
    """Check generated pages' frontmatter and location against the schema. Never writes."""
    vault = Path(args.vault).resolve()
    if not vault.is_dir():
        print(f"error: vault {vault} is not a directory", file=sys.stderr)
        return 2
    try:
        note_schema = schema.load(args.schema) if args.schema else schema.load()
    except (OSError, schema.SchemaError) as e:
        print(f"error: schema: {e}", file=sys.stderr)
        return 2

    if args.paths:
        targets, explicit = [Path(p) for p in args.paths], True
    else:
        targets, explicit = sorted((vault / "wiki").rglob("*.md")), False

    problems = checked = skipped = 0
    for target in targets:
        full = (target if target.is_absolute() else Path.cwd() / target).resolve()
        if not full.is_relative_to(vault):
            print(f"{target}: outside the vault {vault}")
            problems += 1
            continue
        rel = full.relative_to(vault).as_posix()
        try:
            meta, _ = frontmatter.parse(full.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as e:
            print(f"{rel}: cannot read: {e}")
            problems += 1
            continue
        except frontmatter.FrontmatterError as e:
            print(f"{rel}: frontmatter: {e}")
            problems += 1
            continue
        if not explicit and meta.get("generated") is not True:
            skipped += 1
            continue
        checked += 1
        errors = schema.validate(meta, rel, note_schema)
        for err in errors:
            print(f"{rel}: {err}")
        problems += bool(errors)

    print(f"{checked} checked, {problems} with problems, {skipped} skipped (not generated)")
    return 1 if problems else 0


def cmd_init(args: argparse.Namespace) -> int:
    """Make a folder an Akasha vault (or adopt an existing one). --dry-run previews and writes nothing."""
    personal = [] if args.no_personal else args.personal
    limit = None if args.raw_git_max_mb == 0 else args.raw_git_max_mb
    try:
        plan = setup_vault.plan_init(args.vault, personal, limit, args.git_dir)
    except setup_vault.InitError as e:
        print("setup refused, nothing written:", file=sys.stderr)
        for err in e.errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("dry run, nothing written." if args.dry_run else "setting up:")
    for line in plan.describe():
        print(line)
    if args.dry_run:
        return 0
    try:
        commit = setup_vault.run_init(plan)
    except (gitops.GitError, OSError, subprocess.CalledProcessError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"done; commit {commit[:12]}" if commit else "done")
    return 0


def cmd_capture(args: argparse.Namespace) -> int:
    """Hash inbox files into .raw/ (create-only) and commit. The inbox is left as it is."""
    try:
        vault = vault_mod.open_vault(args.vault)
        result = capture.capture(vault, dry_run=args.dry_run)
    except (vault_mod.VaultError, capture.CaptureError, gitops.GitError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    prefix = "would capture" if args.dry_run else "captured"
    for entry in result.new:
        extra = f" (link, fetch pending: {entry['origin']})" if entry.get("fetch") else ""
        print(f"{prefix}: {entry['inbox_path']} -> {entry['file']}{extra}")
    for rel, digest in result.duplicates:
        print(f"duplicate: {rel} (already {digest[:12]})")
    for rel, reason in result.skipped:
        print(f"skipped: {rel} ({reason})")
    summary = f"{len(result.new)} new, {len(result.duplicates)} duplicate, {len(result.skipped)} skipped"
    if result.commit:
        summary += f"; commit {result.commit[:12]}"
    elif args.dry_run:
        summary += "; dry run, nothing written"
    print(summary)
    for old, new in result.superseded:
        verb = "would mark" if args.dry_run else "marked"
        print(f"{verb} {old.get('name')} as replaced by {new.get('name')} (same name, readable format)")
    ex = result.extract
    if ex is not None:
        if args.dry_run and any(Path(e["file"]).suffix.lower() in EXTRACTABLE for e in result.new):
            print("text will also be extracted from the new slides/documents above")
        for p in ex.planned:
            print(f"would extract text: {p['name']} ({p['how']})")
        for x in ex.extracted:
            print(f"readable copies of {x['name']}: {x['how']}")
        for f in ex.failed:
            print(f"couldn't extract text: {f['name']}: {f['reason']}")
        if ex.commit:
            print(f"extract commit {ex.commit[:12]}")
    print_tidy(result.tidy, args.dry_run)
    return 0


def print_tidy(result, dry_run: bool = False) -> None:
    """Report inbox files moved to ingested/ (finished) or back (waiting again)."""
    if result is None:
        return
    for src, dst in result.moved:
        print(f"{'would move' if dry_run else 'moved'} ingested {src} -> {dst}")
    for src, dst in result.returned:
        print(f"{'would move' if dry_run else 'moved'} back to the inbox (waiting again): {src} -> {dst}")


def tidy_after(vault) -> None:
    """Keep the inbox to unfinished files after a write that can finish or reopen a source."""
    from lib import tidy as tidy_mod

    try:
        print_tidy(tidy_mod.tidy(vault))
    except (vault_mod.VaultError, OSError) as e:
        print(f"note: couldn't tidy the inbox: {e}", file=sys.stderr)


def cmd_apply(args: argparse.Namespace) -> int:
    """Validate a write plan, then write it as one commit (or only show it with --dry-run)."""
    try:
        vault = vault_mod.open_vault(args.vault)
        note_schema = schema.load()
        text = sys.stdin.read() if args.plan == "-" else Path(args.plan).read_text(encoding="utf-8")
        plan = plan_mod.validate_plan(plan_mod.load_plan(text), vault, note_schema)
        result = apply_mod.apply_plan(plan, vault, note_schema, dry_run=args.dry_run)
    except plan_mod.PlanError as e:
        print("plan rejected, nothing written:", file=sys.stderr)
        for err in e.errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    except (vault_mod.VaultError, apply_mod.ApplyError, schema.SchemaError, gitops.GitError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print("dry run, nothing written:" if args.dry_run else f"applied {plan.operation}:")
    for line in result.summary_lines(diff=args.diff):
        print(f"  {line}" if not args.diff else line)
    print("log entry:")
    for line in result.log_entry.rstrip("\n").splitlines():
        print(f"  {line}")
    if result.commit:
        print(f"commit {result.commit[:12]}")
    if args.dry_run:
        ask, why = apply_mod.needs_confirmation(plan, vault)
        print(f"confirm: {'yes' if ask else 'no'} ({why})")
    elif plan.operation == "ingest":
        tidy_after(vault)
    return 0


def cmd_undo(args: argparse.Namespace) -> int:
    """Restore the files of the last Akasha operation that hasn't been undone, as a new commit."""
    try:
        vault = vault_mod.open_vault(args.vault)
        result = undo_mod.undo(vault, dry_run=args.dry_run)
    except undo_mod.UndoError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except (vault_mod.VaultError, gitops.GitError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    verb = "would undo" if args.dry_run else "undid"
    print(f"{verb} {result.target[:12]} {result.subject}")
    for path in result.restored:
        print(f"  restore {path}")
    for path in result.deleted:
        print(f"  delete {path}")
    if result.commit:
        print(f"commit {result.commit[:12]}")
        tidy_after(vault)
    return 0


def cmd_recover(args: argparse.Namespace) -> int:
    """Clean up after an interrupted write: restore the files it was writing and clear the lock."""
    try:
        vault = vault_mod.open_vault(args.vault)
        result = recover_mod.recover(vault, dry_run=args.dry_run)
    except recover_mod.RecoverError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except (vault_mod.VaultError, gitops.GitError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if not result.found:
        print("nothing to recover: no interrupted write (no .akasha/lock)")
        return 0
    when = f", started {result.started}" if result.started else ""
    pid = f", pid {result.pid}" if result.pid is not None else ""
    print(f"{'would recover' if args.dry_run else 'recovered'} interrupted {result.operation}{when}{pid}:")
    for path in result.restored:
        print(f"  restore {path} (back to the last commit)")
    for path in result.deleted:
        print(f"  delete {path} (created by the interrupted write)")
    for path in result.kept:
        print(f"  keep {path} (complete raw copy; the next capture records it)")
    for path in result.unchanged:
        print(f"  ok {path} (already matches the last commit)")
    for note in result.notes:
        print(f"  note: {note}")
    print("  would clear .akasha/lock" if args.dry_run else "  cleared .akasha/lock")
    return 0


def cmd_pending(args: argparse.Namespace) -> int:
    """List captured sources that have no source page yet (read-only)."""
    try:
        vault = vault_mod.open_vault(args.vault)
    except vault_mod.VaultError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    manifest = pages_mod.load_manifest(vault)
    pages = pages_mod.load_pages(vault)
    done = pages_mod.ingested_hashes(pages)
    waiting_set = pages_mod.waiting_hashes(manifest, pages)
    waiting = sorted((manifest[h] for h in waiting_set), key=lambda e: (e.get("captured", ""), e["file"]))
    if args.json:
        print(json.dumps(waiting, indent=2, sort_keys=True))
        return 0
    for e in waiting:
        extra = f"  fetch pending: {e.get('origin')}" if e.get("fetch") == "pending" else ""
        if e.get("replaces"):
            replaced = manifest.get(e["replaces"], {})
            extra += f"  replaces {replaced.get('name', e['replaces'][:12])}"
        if e.get("pdf"):
            extra += f"  pdf: {e['pdf']}"
        if e.get("text"):
            extra += f"  text: {e['text']}"
        if e.get("pictures"):
            extra += f"  pictures: {len(e['pictures'])}"
        elif e.get("extract_error"):
            extra += f"  unreadable: {e['extract_error'][:80]}"
        elif Path(e["file"]).suffix.lower() in EXTRACTABLE:
            extra += "  (run akashactl extract)"
        print(f"{e['hash'][:12]}  {e.get('kind', 'other'):6}  {e.get('captured', '')}  {e['file']}  ({e.get('name', '')}){extra}")
    print(f"{len(waiting)} waiting, {len(set(manifest) & set(done))} ingested")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    """Ranked keyword search over wiki/ (read-only)."""
    try:
        vault = vault_mod.open_vault(args.vault)
    except vault_mod.VaultError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    query = " ".join(args.query)
    hits = search_mod.search(vault, query, limit=args.limit)
    if args.json:
        print(json.dumps({"query": query, "terms": search_mod.terms(query), "hits": [h.as_dict() for h in hits]},
                         indent=2))
        return 0
    if not search_mod.terms(query):
        print("no search terms left after dropping common words; try more specific words")
        return 0
    for h in hits:
        kind = ", ".join(str(x) for x in (h.type, h.status) if x)
        cites = f", {h.sources} source{'s' * (h.sources != 1)}" if h.type in ("concept", "entity") else ""
        print(f"{h.score:3}  {h.path}  {h.title}" + (f" ({kind}{cites})" if kind else ""))
        if h.snippet:
            print(f"     {h.snippet}")
    print(f"{len(hits)} result{'s' * (len(hits) != 1)} for: {' '.join(search_mod.terms(query))}")
    return 0


def cmd_concepts(args: argparse.Namespace) -> int:
    """Concept and entity pages with their names, sources and length (read-only), for ingest to build on."""
    from lib import concepts as concepts_mod
    from lib.pages import load_pages

    try:
        vault = vault_mod.open_vault(args.vault)
    except vault_mod.VaultError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    items = concepts_mod.entries(load_pages(vault))
    if args.json:
        print(json.dumps([e.as_dict() for e in items], indent=2))
        return 0
    for e in items:
        aka = f" (also: {', '.join(e.aliases)})" if e.aliases else ""
        flags = ", thin" if e.thin else ("" if e.generated else ", yours")
        print(f"{e.type:7} {e.slug}: {e.title}{aka} [{e.sources} source{'s' * (e.sources != 1)}, {e.words} words{flags}]")
    print(f"{len(items)} concept and entity page{'s' * (len(items) != 1)}")
    return 0


def cmd_projects(args: argparse.Namespace) -> int:
    """List projects with next actions and stale flags (read-only)."""
    import datetime

    try:
        vault = vault_mod.open_vault(args.vault)
    except vault_mod.VaultError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    today = datetime.date.today()
    found = projects_mod.projects(pages_mod.load_pages(vault))
    if not args.all:
        found = [p for p in found if p.status != "done"]
    if args.json:
        print(json.dumps([{**p.__dict__, "last_touched": p.last_touched.isoformat() if p.last_touched else None,
                           "age_days": p.age(today), "stale": p.stale(today)} for p in found], indent=2))
        return 0
    for p in found:
        age = p.age(today)
        stale = "  STALE" if p.stale(today) else ""
        print(f"{p.status:7} {p.path}  {p.title}  next: {p.next_action or '(none)'}  "
              f"({'never' if age is None else str(age) + 'd ago'}){stale}")
    print(f"{len(found)} project{'s' * (len(found) != 1)}" + ("" if args.all else " (done ones hidden; --all shows them)"))
    return 0


def cmd_brief(args: argparse.Namespace) -> int:
    """Print the session brief. With --hook: find the vault from the hook's working folder and stay silent
    (exit 0) outside Akasha vaults, so the plugin's SessionStart hook never disturbs other projects."""
    import datetime

    if args.hook:
        try:
            root = projects_mod.find_vault_root(Path(args.vault))
            if root is None:
                return 0
            vault = vault_mod.open_vault(root)
        except Exception:  # a broken vault must never break session start
            return 0
    else:
        try:
            vault = vault_mod.open_vault(args.vault)
        except vault_mod.VaultError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
    try:
        pages = pages_mod.load_pages(vault)
        log_path = vault.root / "wiki" / "log.md"
        log_text = log_path.read_text(encoding="utf-8") if log_path.is_file() else ""
        print(projects_mod.render_brief(vault, pages, log_text, datetime.datetime.now().astimezone()), end="")
    except Exception as e:
        if args.hook:
            return 0
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


def cmd_course_status(args: argparse.Namespace) -> int:
    """Compare a course's notes with what its pages were built from (read-only)."""
    try:
        vault = vault_mod.open_vault(args.vault)
    except vault_mod.VaultError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    pages = pages_mod.load_pages(vault)
    codes = [args.code] if args.code else courses_mod.all_course_codes(pages)
    results = [courses_mod.course_status(vault, pages, code, args.notes) for code in codes]
    if args.json:
        print(json.dumps([r.as_dict() for r in results], indent=2))
        return 1 if any(r.problems for r in results) else 0
    if not results:
        print("no courses yet: /akasha:course <code> <notes folder> builds one")
        return 0
    for r in results:
        print(f"{r.code}: {r.state}" + (f" (notes: {r.notes_folder}/)" if r.notes_folder else ""))
        for label, items in (("new", r.new), ("changed", r.changed), ("removed", r.removed)):
            for path in items:
                print(f"  {label:9} {path}")
        if r.unchanged:
            print(f"  unchanged {len(r.unchanged)} note{'s' * (len(r.unchanged) != 1)}")
        if args.hashes and r.hashes:
            print("  built_from values for the notes on disk:")
            for value in r.hashes.values():
                print(f"    {value}")
        for problem in r.problems:
            print(f"  problem: {problem}")
    return 1 if any(r.problems for r in results) else 0


def cmd_lint(args: argparse.Namespace) -> int:
    """Vault health report (read-only). Exit 1 when there are errors."""
    try:
        vault = vault_mod.open_vault(args.vault)
        note_schema = schema.load()
    except (vault_mod.VaultError, schema.SchemaError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    findings = lint_mod.lint(vault, note_schema)
    sample = lint_mod.review_sample(vault, args.sample) if args.sample else []
    errors = sum(f.severity == "error" for f in findings)
    if args.json:
        print(json.dumps({"findings": [f.as_dict() for f in findings], "review_sample": sample}, indent=2))
        return 1 if errors else 0
    for severity in lint_mod.SEVERITIES:
        group = [f for f in findings if f.severity == severity]
        if group:
            print(f"{severity.upper()} ({len(group)})")
            for f in group:
                print(f"  [{f.check}] {f.path}: {f.message}")
    if sample:
        print("REVIEW SAMPLE (hand each to the reviewer agent)")
        for c in sample:
            print(f"  {c['page']}  raw: {c['raw']}  ({c['kind']})")
    tally = {s: sum(f.severity == s for f in findings) for s in lint_mod.SEVERITIES}
    counts = ", ".join(f"{n} {s}{'s' * (n != 1 and s != 'info')}" for s, n in tally.items())
    print(f"lint: {counts}" if findings else "lint: clean")
    return 1 if errors else 0


def _vault_for_automation(arg: str | None):
    """--vault, else the vault in the user config, else the current folder."""
    from lib import userconfig

    path = arg or userconfig.load().get("vault") or "."
    return vault_mod.open_vault(path)


def cmd_extract(args: argparse.Namespace) -> int:
    """Readable copies of captured slides, documents and EPUBs, for source-reader and the quote check."""
    from lib import extract as extract_mod

    if args.converters:
        from lib import convert

        print("\n".join(convert.report()))
        return 0
    try:
        vault = vault_mod.open_vault(args.vault)
        result = extract_mod.extract_pending(vault, only=args.hash, dry_run=args.dry_run, retry=args.retry)
    except (vault_mod.VaultError, gitops.GitError, OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    for p in result.planned:
        print(f"would extract {p['hash'][:12]} {p['name']} ({p['how']})")
    for x in result.extracted:
        print(f"extracted {x['hash'][:12]} {x['name']}: {x['how']}")
    for f in result.failed:
        print(f"failed    {f['hash'][:12]} {f['name']}: {f['reason']}")
    if result.commit:
        print(f"commit {result.commit[:12]}")
    if not (result.planned or result.extracted or result.failed):
        print("nothing to extract")
    return 1 if result.failed else 0


def cmd_supersede(args: argparse.Namespace) -> int:
    """Mark a captured file as replaced by another (e.g. an old .ppt by its PDF export)."""
    from lib import supersede as sup

    try:
        vault = vault_mod.open_vault(args.vault)
        result = sup.supersede(vault, args.old, args.new, dry_run=args.dry_run)
    except (vault_mod.VaultError, sup.SupersedeError, gitops.GitError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    verb = "would mark" if args.dry_run else "marked"
    print(f"{verb} {result.old.get('name')} ({result.old['hash'][:12]}) as replaced by "
          f"{result.new.get('name')} ({result.new['hash'][:12]})")
    if result.commit:
        print(f"commit {result.commit[:12]}; `akashactl undo` reverses it")
    return 0


def cmd_drop(args: argparse.Namespace) -> int:
    """Put text, a link or a file into inbox/ (never overwrites; nothing committed until capture)."""
    from lib import drop as drop_mod

    try:
        vault = vault_mod.open_vault(args.vault)
        if args.url:
            path = drop_mod.drop_url(vault, args.url)
        elif args.file:
            src = Path(args.file)
            path = drop_mod.drop_bytes(vault, src.read_bytes(), src.name)
        else:
            text = args.text if args.text is not None else sys.stdin.read()
            path = drop_mod.drop_text(vault, text)
    except (vault_mod.VaultError, drop_mod.DropError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"saved {path.relative_to(vault.root).as_posix()}")
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    """Fetch the text behind captured links (fetch: pending), drop it into inbox/ and capture it."""
    from lib import fetch as fetch_mod
    from lib import userconfig

    try:
        vault = vault_mod.open_vault(args.vault)
        settings = userconfig.load()
        result = fetch_mod.fetch_pending(vault, only=args.link, dry_run=args.dry_run,
                                         capture_after=not args.no_capture, settings=settings)
    except (vault_mod.VaultError, userconfig.ConfigError, capture.CaptureError, gitops.GitError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    for p in result.planned:
        print(f"would fetch {p['link'][:12]} {p['url']} via {p['via']}")
    for f in result.fetched:
        print(f"fetched {f['link'][:12]} {f['url']} via {f['via']}: {f['title']} -> {f['inbox']}")
    for f in result.failed:
        print(f"failed  {f['link'][:12]} {f['url']}: {f['reason']}")
    if result.capture and result.capture.commit:
        print(f"captured {len(result.capture.new)} file(s); commit {result.capture.commit[:12]}")
    n = len(result.planned) if args.dry_run else len(result.fetched)
    print(f"{n} {'to fetch' if args.dry_run else 'fetched'}, {len(result.failed)} failed")
    return 1 if result.failed else 0


def cmd_bot(args: argparse.Namespace) -> int:
    """Telegram capture bot: `token` (read from stdin), `pair`, `run` (long-poll), `send`."""
    from lib import telegram as tg_mod
    from lib import userconfig

    try:
        settings = userconfig.load()
        if args.action == "token":
            token = sys.stdin.readline().strip()
            tg_mod.Telegram(token)  # format check
            settings.setdefault("telegram", {})["token"] = token
            print(f"saved the bot token to {userconfig.save(settings)} (mode 600); next: akashactl bot pair")
            return 0
        token = settings.get("telegram", {}).get("token")
        if not token:
            print("error: no bot token yet: run `akashactl bot token` and paste the token from @BotFather",
                  file=sys.stderr)
            return 2
        tg = tg_mod.Telegram(token)
        if args.action == "pair":
            chat = tg_mod.pair(tg, settings, wait_seconds=args.wait)
            print(f"paired with chat {chat}; the bot now answers only that chat")
            return 0
        chat_id = settings.get("telegram", {}).get("chat_id")
        if chat_id is None:
            print("error: not paired yet: run `akashactl bot pair`", file=sys.stderr)
            return 2
        if args.action == "send":
            tg.send(chat_id, " ".join(args.text) or sys.stdin.read())
            return 0
        vault = _vault_for_automation(args.vault)
        bot = tg_mod.Bot(vault, tg, chat_id, settings, log=lambda m: print(m, flush=True))
        if args.once:
            print(f"handled {bot.poll_once(timeout=args.poll_timeout)} update(s)")
        else:
            print(f"Akasha bot running for {vault.root} (Ctrl-C to stop)", flush=True)
            bot.run()
    except (userconfig.ConfigError, tg_mod.TelegramError, vault_mod.VaultError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0
    return 0


def cmd_digest(args: argparse.Namespace) -> int:
    """Print (or send via Telegram) the morning or weekly digest. Never writes to the vault."""
    import datetime

    from lib import digest as digest_mod
    from lib import telegram as tg_mod
    from lib import userconfig

    try:
        vault = _vault_for_automation(args.vault)
        now = datetime.datetime.now().astimezone()
        build = digest_mod.morning if args.kind == "morning" else digest_mod.weekly
        if not args.send:
            print(build(vault, now), end="")
            return 0
        settings = userconfig.load().get("telegram", {})
        if not settings.get("token") or settings.get("chat_id") is None:
            print("error: Telegram isn't set up: run `akashactl bot token` and `akashactl bot pair`", file=sys.stderr)
            return 2
        tg_mod.Telegram(settings["token"]).send(settings["chat_id"], build(vault, now, html=True), html=True)
        print(f"sent the {args.kind} digest")
    except (vault_mod.VaultError, userconfig.ConfigError, tg_mod.TelegramError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


def cmd_schedule(args: argparse.Namespace) -> int:
    """launchd agents for the bot and the digests: print (default), install, uninstall."""
    import plistlib

    from lib import schedule as sched
    from lib import userconfig

    try:
        if args.action == "uninstall":
            for path in sched.uninstall():
                print(f"removed {path}")
            return 0
        vault = _vault_for_automation(args.vault)
        plists = sched.agents(vault.root, Path(__file__), args.morning, args.weekly, include_bot=not args.no_bot)
        if args.action == "print":
            for label, plist in plists.items():
                print(f"--- {sched.agents_dir() / (label + '.plist')}")
                print(plistlib.dumps(plist).decode())
            print("dry run: nothing installed; `akashactl schedule install` writes and loads these")
            return 0
        settings = userconfig.load()
        settings["vault"] = str(vault.root)
        userconfig.save(settings)
        for path in sched.install(plists):
            print(f"installed {path}")
        print("logs: ~/Library/Logs/akasha/. Re-run `akashactl schedule install` after updating the plugin.")
    except (sched.ScheduleError, vault_mod.VaultError, userconfig.ConfigError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


def cmd_graph(args: argparse.Namespace) -> int:
    """`stats` (read-only), `obsidian` (Graph view colour preset), `map` (wiki/map.canvas, one commit)."""
    import shutil

    from lib import graph as graph_mod

    try:
        vault = vault_mod.open_vault(args.vault)
        note_schema = schema.load()
    except (vault_mod.VaultError, schema.SchemaError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    g = graph_mod.build(vault)

    if args.action == "stats":
        st = graph_mod.stats(g, top=args.top)
        if args.json:
            print(json.dumps(st, indent=2))
            return 0
        types = ", ".join(f"{n} {t}" for t, n in st["by_type"].items())
        print(f"{st['pages']} pages ({types}), {st['links']} link{'s' * (st['links'] != 1)} between them")
        if st["hubs"]:
            print("Hubs (most linked-to):")
            for h in st["hubs"]:
                print(f"  {h['inbound']:3}  {h['path']}  {h['title']}")
        clusters = st["clusters"]
        if clusters:
            share = int(st["largest_cluster_share"] * 100)
            print(f"Clusters: {len(clusters)} linked group{'s' * (len(clusters) != 1)}; the largest holds {share}% of pages")
            for c in clusters[1:6]:
                more = f" +{c['more']} more" if c["more"] else ""
                print(f"  {c['size']} pages: {', '.join(c['pages'])}{more}")
        if st["isolated"]:
            print(f"Isolated (no links in or out): {len(st['isolated'])}")
            for p in st["isolated"][:15]:
                print(f"  {p}")
        return 0

    if args.action == "obsidian":
        settings = vault.root / graph_mod.GRAPH_SETTINGS
        if settings.parent.is_symlink() or settings.is_symlink():
            print("error: .obsidian or graph.json is a symlink; refusing to write through it", file=sys.stderr)
            return 2
        try:
            current = json.loads(settings.read_text(encoding="utf-8")) if settings.is_file() else {}
        except (OSError, json.JSONDecodeError) as e:
            print(f"error: {settings}: {e}", file=sys.stderr)
            return 2
        groups, search = graph_mod.obsidian_preset(note_schema, vault.personal)
        merged, notes = graph_mod.merge_graph_settings(current, groups, search)
        for note in notes:
            print(note)
        for grp in groups:
            print(f"  #{grp['color']['rgb']:06x}  {grp['query']}")
        appearance = vault.root / graph_mod.APPEARANCE
        snippet = vault.root / graph_mod.SNIPPET
        if any(p.is_symlink() for p in (appearance, snippet, snippet.parent)):
            print("error: an Obsidian settings file or the snippets folder is a symlink; refusing to write through it",
                  file=sys.stderr)
            return 2
        try:
            looks = json.loads(appearance.read_text(encoding="utf-8")) if appearance.is_file() else {}
        except (OSError, json.JSONDecodeError) as e:
            print(f"error: {appearance}: {e}", file=sys.stderr)
            return 2
        looks_merged, enabling = graph_mod.merge_appearance(looks)
        old_css = snippet.read_text(encoding="utf-8") if snippet.is_file() else None
        print(f"canvas labels: {graph_mod.SNIPPET} "
              + ("up to date" if old_css == graph_mod.SNIPPET_CSS else "updated" if old_css else "added")
              + (", turned on in appearance.json" if enabling else ", already on")
              + " (arrow labels and topic names stay the same size on screen at any zoom)")
        if args.dry_run:
            print(f"dry run: {graph_mod.GRAPH_SETTINGS}, {graph_mod.APPEARANCE} and the snippet not changed")
            return 0
        settings.parent.mkdir(exist_ok=True)
        if old_css != graph_mod.SNIPPET_CSS:
            snippet.parent.mkdir(exist_ok=True)
            vault_mod.write_atomic(snippet, graph_mod.SNIPPET_CSS.encode())
        if enabling:
            looks_backup = appearance.with_name("appearance.json.akasha-backup")
            if appearance.is_file() and not looks_backup.exists():
                shutil.copy2(appearance, looks_backup)
                print(f"backed up your previous appearance settings to {looks_backup.relative_to(vault.root)}")
            vault_mod.write_atomic(appearance, (json.dumps(looks_merged, indent=2) + "\n").encode())
        backup = settings.with_name("graph.json.akasha-backup")
        if settings.is_file() and not backup.exists():
            shutil.copy2(settings, backup)
            print(f"backed up your previous settings to {backup.relative_to(vault.root)}")
        vault_mod.write_atomic(settings, (json.dumps(merged, indent=2) + "\n").encode())
        print(f"wrote {graph_mod.GRAPH_SETTINGS}. If Obsidian is open, reload it (Command palette: \"Reload app without "
              "saving\"), or close and reopen the Graph view; Obsidian rewrites these files from memory when it closes.")
        return 0

    canvas = graph_mod.canvas_text(graph_mod.canvas_map(g, note_schema))
    target = vault.root / graph_mod.MAP
    data = json.loads(canvas)
    groups = sum(1 for n in data["nodes"] if n["type"] == "group")
    cards = sum(1 for n in data["nodes"] if n["type"] == "text" and n["text"].lstrip("#").lstrip().startswith("[["))
    print(f"{graph_mod.MAP}: {cards} concept and entity pages in {groups} topic group{'s' * (groups != 1)}, "
          f"{len(data['edges'])} link{'s' * (len(data['edges']) != 1)} drawn")
    old = target.read_text(encoding="utf-8") if target.is_file() else None
    if old == canvas:
        print("already up to date")
        return 0
    if args.dry_run:
        print("dry run: nothing written" + (" (would update the existing map)" if old else ""))
        return 0
    if target.is_symlink() or (vault.root / "wiki").is_symlink():
        print("error: wiki/ or the map is a symlink; refusing to write through it", file=sys.stderr)
        return 2
    try:
        with vault_mod.write_lock(vault, "graph", [graph_mod.MAP]):
            vault_mod.write_atomic(target, canvas.encode())
            commit = gitops.commit_paths(vault.root, [graph_mod.MAP],
                                         f"akasha: graph: map of {len(g.nodes)} pages", "graph")
    except (vault_mod.VaultError, gitops.GitError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if commit is None:
        print("already up to date: the map matches the last commit, so nothing was committed")
        return 0
    print(f"commit {commit[:12]}. Open wiki/map.canvas in Obsidian; `akashactl undo` removes it.")
    return 0


def cmd_hash(args: argparse.Namespace) -> int:
    """Print the sha256 of each file, for use as base_hash in an update."""
    status = 0
    for path in args.paths:
        try:
            print(f"{plan_mod.sha256_file(Path(path))}  {path}")
        except OSError as e:
            print(f"error: {path}: {e}", file=sys.stderr)
            status = 2
    return status


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="akashactl", description=__doc__.splitlines()[0])
    parser.add_argument("--version", action="version", version=f"akashactl {plugin_version()}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="command")

    p = sub.add_parser("init", help="make a folder an Akasha vault, or adopt an existing vault")
    p.add_argument("--vault", default=".", help="vault folder (default: current directory)")
    p.add_argument("--personal", action="append", metavar="FOLDER",
                   help="folder of your own notes, read-only to Akasha (repeatable; default: personal/)")
    p.add_argument("--no-personal", action="store_true", help="no personal folders")
    p.add_argument("--raw-git-max-mb", type=float, default=setup_vault.DEFAULT_RAW_GIT_MAX_MB, metavar="MB",
                   help=f"keep captured files larger than this out of git (default {setup_vault.DEFAULT_RAW_GIT_MAX_MB}; 0 = no limit)")
    p.add_argument("--git-dir", metavar="PATH",
                   help="keep git's history outside the vault, e.g. when the vault is in Google Drive or iCloud")
    p.add_argument("--dry-run", action="store_true", help="show what setup would do; write nothing")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("capture", help="hash inbox/ files into .raw/ and commit")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--dry-run", action="store_true", help="show what would be captured; write nothing")
    p.set_defaults(func=cmd_capture)

    p = sub.add_parser("apply", help="validate a write plan and apply it as one commit")
    p.add_argument("plan", help="plan JSON file, or - for stdin")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--dry-run", action="store_true", help="validate and show the changes; write nothing")
    p.add_argument("--diff", action="store_true", help="also print a unified diff of every file")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("undo", help="revert the last Akasha operation that hasn't been undone")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--dry-run", action="store_true", help="show what would be restored; write nothing")
    p.set_defaults(func=cmd_undo)

    p = sub.add_parser("recover", help="clean up after an interrupted write and clear the stale lock")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--dry-run", action="store_true", help="show what would be restored or deleted; write nothing")
    p.set_defaults(func=cmd_recover)

    p = sub.add_parser("pending", help="list captured sources not yet ingested (read-only)")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--json", action="store_true", help="print manifest entries as JSON")
    p.set_defaults(func=cmd_pending)

    p = sub.add_parser("search", help="ranked keyword search over wiki/ (read-only)")
    p.add_argument("query", nargs="+", help="words to search for")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--limit", type=int, default=10, help="maximum results (default 10)")
    p.add_argument("--json", action="store_true", help="print results as JSON")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("concepts", help="list concept and entity pages with aliases, sources and length (read-only)")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--json", action="store_true", help="print as JSON")
    p.set_defaults(func=cmd_concepts)

    p = sub.add_parser("projects", help="list projects with next actions and stale flags (read-only)")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--all", action="store_true", help="include done projects")
    p.add_argument("--json", action="store_true", help="print as JSON")
    p.set_defaults(func=cmd_projects)

    p = sub.add_parser("brief", help="print the session brief: active projects, waiting sources, recent work")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--hook", action="store_true",
                   help="SessionStart mode: search upwards for the vault, print nothing and exit 0 outside one")
    p.set_defaults(func=cmd_brief)

    p = sub.add_parser("course-status", help="what changed in a course's notes since its pages were built (read-only)")
    p.add_argument("code", nargs="?", help="course code, e.g. comp4800 (default: every course)")
    p.add_argument("--notes", help="notes folder for a course with no pages yet")
    p.add_argument("--hashes", action="store_true", help="print the built_from value for every note")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--json", action="store_true", help="print as JSON")
    p.set_defaults(func=cmd_course_status)

    p = sub.add_parser("lint", help="vault health report: links, orphans, frontmatter, stale courses, queues (read-only)")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--sample", type=int, default=0, metavar="N", help="also pick N source pages for the reviewer agent")
    p.add_argument("--json", action="store_true", help="print as JSON")
    p.set_defaults(func=cmd_lint)

    p = sub.add_parser("extract", help="readable text from captured slides, documents and EPUBs")
    p.add_argument("hash", nargs="?", help="only this captured file (hash prefix)")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--dry-run", action="store_true", help="list what would be extracted; write nothing")
    p.add_argument("--retry", action="store_true", help="try again files whose conversion failed before")
    p.add_argument("--converters", action="store_true", help="show which PDF converters this computer has; write nothing")
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("supersede", help="mark a captured file as replaced by another, e.g. a .ppt by its PDF export")
    p.add_argument("old", help="hash prefix of the original (from akashactl pending)")
    p.add_argument("new", help="hash prefix of the replacement")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--dry-run", action="store_true", help="show what would be linked; write nothing")
    p.set_defaults(func=cmd_supersede)

    p = sub.add_parser("drop", help="put text, a link or a file into inbox/")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--text", help="text to save (default: read stdin)")
    g.add_argument("--url", help="a link to save as a .url file")
    g.add_argument("--file", help="a file to copy in")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.set_defaults(func=cmd_drop)

    p = sub.add_parser("fetch", help="fetch the text behind captured links into inbox/, then capture it")
    p.add_argument("link", nargs="?", help="only this link (hash prefix)")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--dry-run", action="store_true", help="list what would be fetched; no network")
    p.add_argument("--no-capture", action="store_true", help="leave fetched text in inbox/ uncaptured")
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("bot", help="Telegram capture bot: token, pair, run, send")
    p.add_argument("action", choices=["token", "pair", "run", "send"])
    p.add_argument("text", nargs="*", help="message for `send`")
    p.add_argument("--vault", help="vault root (default: from the user config, else current directory)")
    p.add_argument("--once", action="store_true", help="`run`: handle one batch of updates and exit")
    p.add_argument("--poll-timeout", type=int, default=50, help=argparse.SUPPRESS)
    p.add_argument("--wait", type=int, default=300, help="`pair`: seconds to wait for the code")
    p.set_defaults(func=cmd_bot)

    p = sub.add_parser("digest", help="morning or weekly digest (read-only); --send delivers it by Telegram")
    p.add_argument("kind", choices=["morning", "weekly"])
    p.add_argument("--send", action="store_true", help="send via Telegram instead of printing")
    p.add_argument("--vault", help="vault root (default: from the user config, else current directory)")
    p.set_defaults(func=cmd_digest)

    p = sub.add_parser("schedule", help="launchd agents (Mac) for the bot and digests: print, install, uninstall")
    p.add_argument("action", choices=["print", "install", "uninstall"], nargs="?", default="print")
    p.add_argument("--vault", help="vault root (default: from the user config, else current directory)")
    p.add_argument("--morning", default="07:40", help="morning digest time, HH:MM (default 07:40)")
    p.add_argument("--weekly", default="sun 18:10", help="weekly digest day and time (default 'sun 18:10')")
    p.add_argument("--no-bot", action="store_true", help="schedule the digests only")
    p.set_defaults(func=cmd_schedule)

    p = sub.add_parser("graph", help="wiki graph: stats (hubs, clusters), Obsidian Graph view colours, Canvas map")
    p.add_argument("action", choices=["stats", "obsidian", "map"], nargs="?", default="stats")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--dry-run", action="store_true", help="`obsidian`/`map`: show what would change; write nothing")
    p.add_argument("--top", type=int, default=10, help="`stats`: how many hubs to list")
    p.add_argument("--json", action="store_true", help="`stats`: print as JSON")
    p.set_defaults(func=cmd_graph)

    p = sub.add_parser("hash", help="print sha256 of files (the base_hash for an update)")
    p.add_argument("paths", nargs="+")
    p.set_defaults(func=cmd_hash)

    p = sub.add_parser("validate", help="check generated pages against the schema (read-only)")
    p.add_argument("paths", nargs="*", help="pages to check; default: every generated page in wiki/")
    p.add_argument("--vault", default=".", help="vault root (default: current directory)")
    p.add_argument("--schema", help="schema file (default: the plugin's schema/note-types.toml)")
    p.set_defaults(func=cmd_validate)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
