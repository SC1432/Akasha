# Akasha

A Claude Code plugin that turns an Obsidian vault into a personal assistant. Drop in what you save (articles, PDFs, reel captions, screenshots), and Akasha turns it into a linked wiki with real quotes. It also tracks your projects, turns your course notes into active-recall review, and starts every Claude session with a brief of what you're working on.

It follows the inbox → raw → wiki pattern from [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian) (MIT), rebuilt smaller so every part is understood and owned.

> Status: **0.1.0: all seven phases built** and merged to `main` (2026-12-12). Tagged `v0.1.0`; the Mac trial has passed sections 0–9 (setup to the installed plugin); the real-use gates are still to do, and phone capture is skipped for now; see [docs/trial-checklist.md](docs/trial-checklist.md) and [docs/phone-capture.md](docs/phone-capture.md).

The name comes from *akasha* (Sanskrit ākāśa, "aether" or "sky"), the root of the Akashic records: a complete record of everything ever thought or learned.

## Install

Requirements:
- Claude Code
- Python 3.11 or newer (`python3 --version`; on macOS, `brew install python`)
- git

Akasha needs no other packages.

Supported platforms: macOS and Linux. On Windows, run it under WSL (native Windows is untested).

Supported sources:
- **Read directly:** text, Markdown, PDFs, images.
- **Text extracted automatically:** `.pptx`, `.docx`, `.epub`.
- **Slide decks are also converted to PDF,** so the reader sees diagrams and layout, not just words. Akasha uses an app you already have: Keynote, then LibreOffice on macOS; PowerPoint, then LibreOffice on Windows; LibreOffice on Linux. macOS asks once for permission to let your terminal control Keynote. Without any of them, `.pptx` falls back to its text plus the pictures on each slide. Set `AKASHA_CONVERTERS` (e.g. `soffice`) to choose the order. PowerPoint for Mac is used only if you name it there (`keynote,powerpoint,soffice`), because it asks for file access on every deck.
- **Older `.ppt`, `.doc`, `.xls` and Keynote/Pages files** need one of those apps to be converted; otherwise export them as PDF yourself and Akasha links the export to the original.

The phone-capture fetchers use `yt-dlp` when it's installed.

The repo is private, so git must be able to reach it. `gh auth login` is enough. Add the marketplace:

```bash
claude plugin marketplace add SC1432/Akasha
```

Then install the plugin:

```bash
claude plugin install akasha@akasha
```

Or do both in one step (Claude Code 2.1.292 or later):

```bash
claude plugin install akasha --marketplace SC1432/Akasha
```

Update later with `claude plugin update akasha@akasha`, then run `/reload-plugins` in an open session.

**Which model:** run sessions on Sonnet (`claude --model sonnet`, or `/model sonnet` in a session). Opus works too but costs about twice as much, with no clear gain for Akasha's tasks. The `source-reader` agent is pinned to Haiku, because it does mechanical extraction and `apply`'s verbatim-quote check backs it up. The `reviewer` follows the session model.

For development, load a checkout without installing:

```bash
claude --plugin-dir ~/code/akasha
```

## Quick start

1. Open Claude Code in your vault folder, or in a new empty folder, and run `/akasha:setup`. It previews everything first, asks which folders hold your own notes (Akasha never writes to them), and commits only its own files.
2. Drop a few files into `inbox/` and run `/akasha:ingest`. Each source becomes a source page plus concept and entity pages. You see a dry run first and approve it; `akashactl undo` takes it back. Once a source is ingested, its original moves from `inbox/` to `ingested/`, so the inbox only ever shows what's left to do.
3. Ask: "what did I save about spaced repetition?" `/akasha:ask` answers from the wiki with links, and says when the evidence is thin.
4. Log work: "finished the parser for Akasha". `/akasha:project` keeps a dated log and next actions, and the session brief shows them every time you open Claude Code in the vault.

## Commands

| Command | Writes? | What it does |
| --- | --- | --- |
| `/akasha:setup [folder]` | Yes, after preview | Create a vault or adopt an existing Obsidian vault in place |
| `/akasha:ingest [n \| hash]` | Yes, after dry run (approval set by `ingest_confirm`) | Capture `inbox/`, read each source in isolation, write source, concept and entity pages |
| `/akasha:ask` | No | Answer from the wiki with page citations; flags thin or contested evidence |
| `/akasha:save [title]` | Yes, after dry run | Keep the last answer as a question page |
| `/akasha:project …` | Yes, after dry run | `new`, `update`, `pause`, `close`, `list` |
| `/akasha:brief` | No | Show the session brief on demand |
| `/akasha:undo [n]` | Yes, after dry run | Take back the last Akasha operation (or the last n), one at a time |
| `/akasha:course <code> [notes folder]` | Yes, after dry run | Build or refresh a course summary and active-recall review |
| `/akasha:lint [n]` | Fixes only, after dry run | Health report, reviewer check on a sample, fixes as a plan |
| `/akasha:graph [stats \| obsidian \| map]` | After dry run | Hubs, clusters and isolated pages; colours Obsidian's Graph view by note type; draws `wiki/map.canvas` |

`akashactl` is the only program that writes to the vault. Skills call it, and you can run it yourself from the vault folder.

| `akashactl …` | What it does |
| --- | --- |
| `init` | Set up a vault (what `/akasha:setup` runs); `--git-dir` keeps git history outside a Drive or iCloud folder |
| `capture` | Copy `inbox/` files into `.raw/` under their SHA-256 (create-only) and commit; also extracts readable text from slides, documents and EPUBs, and moves finished files to `ingested/` |
| `extract [--retry] [--converters]` | Run that extraction and PDF conversion by hand; `--retry` retries failed conversions; `--converters` shows which apps were found |
| `supersede <old> <new>` | Mark an unreadable original (e.g. an old `.ppt`) as replaced by its export. Automatic when the export has the same name |
| `apply <plan> [--dry-run] [--diff]` | Validate and apply a write plan as one commit |
| `undo` | Revert the last Akasha operation (repeat to step back); refuses if you've edited those files since |
| `recover [--dry-run]` | Clean up after an interrupted write |
| `pending`, `search`, `concepts`, `projects`, `brief`, `course-status`, `lint`, `validate`, `hash` | Read-only queries (`concepts` lists concept and entity pages with aliases, sources and length) |
| `graph stats \| obsidian \| map` | Wiki graph: hubs and clusters (read-only), Obsidian Graph view colour preset plus a CSS snippet meant to keep map labels readable when zoomed out (merged, backed up; known issue: doesn't work yet in real Obsidian), Canvas topic map of concepts and entities (one commit) |
| `drop`, `fetch` | Put text, links or files into `inbox/`; fetch the text behind captured links (web, YouTube captions, Instagram captions) |
| `bot token \| pair \| run` | Private Telegram capture bot for your phone |
| `digest morning \| weekly [--send]` | Deterministic digests, sent by Telegram; never writes to the vault |
| `schedule print \| install \| uninstall` | launchd agents on the Mac for the bot and digests |

Phone capture setup, step by step: [docs/phone-capture.md](docs/phone-capture.md).

## How it stays safe

- **One writer.** Skills and agents only propose JSON plans. `akashactl apply` checks them before writing anything:
  - writes go only under `wiki/`, never into your personal folders;
  - frontmatter must pass the schema;
  - an update needs a matching `base_hash`, and only Akasha's own pages can be updated;
  - links must resolve;
  - quotes on text sources must appear word for word in the raw file;
  - course pages must cite the current versions of your notes.
- **Dry run, then yes.** Every write is validated by a dry run first. Each operation is one git commit, and `akashactl undo` reverts it.
  - By default you approve every write. For ingest, `"ingest_confirm"` in `akasha.json` can relax that once you trust the output: `"updates"` applies new pages straight away and asks only before changing existing pages; `"never"` applies everything that passes the dry run. A plan that fails the dry run is never written.
- **Untrusted content stays contained.** Captured content is read only by the `source-reader` agent, which has nothing but the Read tool and treats the file as data, never instructions. The `reviewer` agent checks pages against their sources the same way.

## Repository layout

| Path | What it holds |
| --- | --- |
| `.claude-plugin/` | `plugin.json` (manifest) and `marketplace.json` (install from GitHub) |
| `skills/`, `agents/`, `hooks/` | Plugin components: 10 skills, the `source-reader` and `reviewer` agents, the SessionStart brief |
| `bin/akashactl`, `scripts/` | The writer CLI and its standard-library modules |
| `schema/note-types.toml` | Note types: folder, required fields, statuses |
| `templates/` | Page shapes: source, concept, entity, project, course summary and review |
| `tests/` | pytest suite (`python3 -m pytest`) with a fixture vault |
| `docs/` | [design](docs/design.md), [roadmap](docs/roadmap.md), [trial checklist](docs/trial-checklist.md), [phone capture setup](docs/phone-capture.md), [decisions](docs/decisions/), [context](docs/context.md) |
| `devlog/` | Dated build log, one file per working session |
| `CLAUDE.md` | Rules for Claude Code sessions developing this repo (not loaded by the installed plugin) |

## Development

Run the tests with `python3 -m pytest`; pytest is the only development dependency. Check the plugin with `claude plugin validate .`. Every working session ends with a devlog entry (`devlog/YYYY-MM-DD.md`). Any decision that changes the architecture gets an ADR in `docs/decisions/`. Roadmap checklists are ticked as tasks land.

## License

MIT; see [LICENSE](LICENSE).
