"""akashactl: the only process that writes to an Akasha vault.

Skills and agents produce write plans; this CLI validates and applies them.
Implemented: `init`, `capture`, `apply`, `undo`, `recover`, and the read-only `pending`, `search`,
`projects`, `brief`, `course-status`, `lint`, `validate` and `hash`.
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
    return 0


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
    done = pages_mod.ingested_hashes(pages_mod.load_pages(vault))
    waiting = sorted((e for h, e in manifest.items() if h not in done), key=lambda e: (e.get("captured", ""), e["file"]))
    if args.json:
        print(json.dumps(waiting, indent=2, sort_keys=True))
        return 0
    for e in waiting:
        extra = f"  fetch pending: {e.get('origin')}" if e.get("fetch") == "pending" else ""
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
