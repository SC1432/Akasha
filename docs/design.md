# Akasha: design

*Source of truth for design decisions until the code exists. Last updated 2026-11-25 (ADR-0004).*

## Overview

Akasha is a Claude Code plugin that turns an Obsidian vault into a personal assistant: one agent that keeps a linked wiki of everything I capture, tracks what I'm working on, and turns school notes into study material. It follows the inbox → raw → wiki pattern from [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian), rebuilt smaller so I own and understand every part.

**The problem.** Useful material (reels, videos, articles, lecture notes) gets saved and never revisited, and project context lives in my head. Saving is one tap; retrieving is real effort, so retrieval never happens.

**Design principles**

- **One agent, many skills.** A single main agent sees the whole vault. Areas of life (wiki, projects, courses) are skills and data schemas, not separate agents, so cross-area questions work without handoffs.
- **The data outlives the agent.** Everything is plain Markdown in a git repo. The vault, schemas and writer are the durable product; the agent on top is replaceable.
- **Raw is sacred.** Every source is kept as an immutable, hash-named copy. Every generated claim links back to it.
- **One writer.** Only `akashactl.py` writes to the vault. Skills and agents propose plans; the writer validates, writes and commits.
- **My writing is untouchable.** `personal/` is read-only to the system.
- **Start with one daily loop.** Each area is added only after the previous one is in daily use.

## What it does

| Capability | What I do | What I get |
| --- | --- | --- |
| Knowledge wiki | Drop a file or link into `inbox/` (or send it from my phone later) | A source page, linked concept and entity pages, citations back to the raw copy |
| Ask the vault | Ask a question in Claude Code | An answer citing vault pages, with gaps and weak evidence flagged; nothing changes unless I save it |
| Project tracker | Log progress in one line | Updated project page, next action, regenerated `now.md` dashboard |
| Course summaries | Point it at a course code | Summary, shared concept pages and active-recall questions, built from my lecture notes without touching them |
| Session brief | Start Claude Code in the vault | Recent context plus active projects and their next actions, already loaded |

Phase 7 adds phone capture through a private Telegram bot (Instagram, YouTube and web links fetched automatically) and deterministic morning and weekly digests on launchd. New areas come through the extension contract below.

## Architecture

One main agent reasons across every area; only `akashactl.py` touches the vault.

```mermaid
flowchart TB
  main["Main agent (Claude Code session)<br/>sees every area; plans, never writes"]
  skills["Skills /akasha:...<br/>wiki · projects · courses<br/>output write plans"]
  sub["Subagents<br/>source-reader (untrusted input, no write tools)<br/>reviewer (checks drafts vs raw)"]
  hook["SessionStart hook<br/>loads hot.md + active projects"]
  ctl["akashactl.py — the single writer<br/>schema validation · base_hash check · index/log · git commit"]
  subgraph vault["Vault (Obsidian folder + git repo)"]
    inbox["inbox/"] --> raw[".raw/ (SHA-256, immutable)"]
    wiki["wiki/"]
    personal["personal/ (read-only)"]
  end
  main --> skills
  main <-->|task / draft| sub
  hook -->|brief| main
  skills -->|write plan| ctl
  ctl -->|capture| raw
  ctl -->|writes| wiki
```

Subagents exist for task shape, not for areas: `source-reader` isolates untrusted content, and `reviewer` checks drafts with fresh context. See [ADR-0002](decisions/0002-one-agent-skills-per-area.md).

## Plugin structure

```
akasha/
  .claude-plugin/
    plugin.json          name, version, description
    marketplace.json     added in Phase 6 for one-command install
  skills/
    setup/SKILL.md       create or adopt a vault, write akasha.json
    capture/SKILL.md     inbox -> .raw
    ingest/SKILL.md      .raw -> wiki pages
    ask/SKILL.md         read-only answers with citations
    save/SKILL.md        keep an answer as a question page
    lint/SKILL.md        vault health report
    project/SKILL.md     create, update, pause, close projects
    course/SKILL.md      school notes -> study pages
    brief/SKILL.md       on-demand version of the session brief
    undo/SKILL.md        take back the last operation, dry run first
  agents/
    source-reader.md     reads one untrusted source, returns a draft
    reviewer.md          checks drafts and summaries against raw sources
  hooks/
    hooks.json           SessionStart -> akashactl brief
  bin/
    akashactl            wrapper on the Bash PATH: python3 -I scripts/akashactl.py
  scripts/
    akashactl.py          the only process that writes to the vault
    lib/                 frontmatter (strict YAML subset), schema, hashing, index, git helpers
  schema/
    note-types.toml      every note type, its folder, required fields (read with tomllib)
  templates/             source.md, concept.md, entity.md with {{placeholders}}
  tests/                 pytest suite run against a fixture vault
```

| Component | Role |
| --- | --- |
| Skills | Instructions Claude loads when relevant; each also runs as `/akasha:<name>`. They gather context and produce a write plan, never write files. |
| Agents | Subagents with isolated context and restricted tools, used only for untrusted input and independent review. |
| Hook | Runs `akashactl brief` at session start so Claude begins with recent context and active projects. |
| `akashactl.py` | Python CLI: `capture`, `apply`, `lint`, `brief`, `undo`, plus read-only `validate`. Validates plans, writes, updates index and log, commits. Needs Python 3.11+ and fails with a clear message otherwise (macOS ships 3.9; use Homebrew's). Called as `akashactl` through `bin/`, run with `python3 -I` so modules in the vault folder can't shadow its imports. |
| Schema | Single source of truth for note types. Adding an area starts here. |

Every auto-invocable skill costs context on every turn, so descriptions stay to one line and rarely used skills (`setup`, `lint`) are user-invoked only.

## Vault structure

```
vault/
  inbox/                  drop zone; holds only what still needs ingesting
  ingested/               originals of finished sources, moved out of inbox/ (outside git, ADR-0019)
  .raw/
    <sha256>.<ext>        immutable, create-only source copies
    manifest.json         original name, type, captured date, origin URL, in_git
    .gitignore            raw files over raw_git_max_mb (kept on disk, not in git)
  personal/               my own notes, read-only to Akasha
  wiki/
    index.md              catalog of canonical pages
    log.md                one entry per operation, newest first
    hot.md                generated: counts, sources waiting, recent log entries and pages
    sources/              one page per ingested source
    concepts/             ideas and techniques, shared across all areas
    entities/             people, tools, organizations
    questions/            saved answers
    courses/<code>/       summary.md, review.md per course
    projects/<slug>.md    one page per project
    now.md                generated dashboard of active work
  akasha.json              {"version": 1, "personal": [...], "raw_git_max_mb": 5, "ingest_confirm": "always"}
  .akasha/                 gitignored runtime state: locks, search index
```

| Type | Folder | Extra required fields | Statuses |
| --- | --- | --- | --- |
| `source` | `wiki/sources/` | `raw` (hash), `origin`, `kind` | `ingested` |
| `concept` | `wiki/concepts/` | `sources` | `seed`, `developing`, `evergreen`, `contested` |
| `entity` | `wiki/entities/` | `sources` | `seed`, `developing`, `evergreen` |
| `question` | `wiki/questions/` | `asked` | `answered`, `open` |
| `course` | `wiki/courses/<code>/` | `course`, `built_from`, `notes` | `current`, `stale` |
| `project` | `wiki/projects/` | `next_action`, `last_touched` | `active`, `paused`, `done` |

Common frontmatter on every generated page: `type`, `title`, `status`, `created`, `updated`, `tags`, `generated: true`. Dates are `YYYY-MM-DD`.

Frontmatter is read and written by a stdlib parser for a strict YAML subset: a flat mapping of strings, integers, booleans, null and lists of those. Anything richer is refused, not guessed, so hand-written notes with complex YAML are left alone. See [ADR-0004](decisions/0004-toml-schema-stdlib-frontmatter.md).

## Core mechanics

Every change follows one path: a skill drafts a plan, `akashactl apply` validates and writes it, git records it as one commit.

**Capture.** `akashactl capture` hashes each file in `inbox/` (recursively) with SHA-256; if `.raw/<hash>.<ext>` is new it copies the file create-only and adds a manifest entry, otherwise it skips the duplicate. Hidden files, symlinks and empty files are skipped. The inbox copy is never deleted by Akasha. A link file (`.url`, `.webloc`, or a small text file holding one URL) is stored like any other file, with `kind: link`, `origin: <url>` and `fetch: pending` until a fetcher (Phase 7) turns it into text. `.raw/manifest.json` is the one file in `.raw/` that changes; it is rewritten atomically. Each run that adds something is one commit; `--dry-run` writes nothing.

**Setup.** `/akasha:setup` drives `akashactl init`. It shows a dry run that surveys the existing folders, asks which are personal and whether the 5 MB git size limit is fine, then applies after a yes. Init creates only new files (`akasha.json`, `inbox/.gitkeep`, `wiki/index.md`, `wiki/log.md`, a default `personal/`) and appends a marked block to `.gitignore` (`.akasha/`, `inbox/*`). It runs `git init` if needed and commits only those files; existing notes are never moved, rewritten or committed. It refuses home folders, folders inside another repo, existing vaults, and existing reserved wiki files. Setup can't be undone. Captured files over `raw_git_max_mb` stay in `.raw/` but are listed in `.raw/.gitignore`. For a vault in Google Drive, iCloud or Dropbox, `--git-dir ~/.akasha-git/<name>` keeps git's history outside the synced folder; the vault holds only a one-line `.git` file, and setup warns when it detects a synced path. See [ADR-0006](decisions/0006-setup-and-large-media.md) and [ADR-0007](decisions/0007-git-history-outside-synced-vaults.md).

**Vault marker and commits.** `akashactl` only writes to a folder that has `akasha.json` (`{"version": 1, "personal": [...]}`) and is the root of a git repository. Every write is one commit authored as `Akasha <akasha@localhost>`, with an `Akasha-Operation: <name>` trailer that `undo` uses to find Akasha commits. Only the paths the operation wrote are committed, so anything I have staged stays staged. Vault git hooks are skipped (`--no-verify`).

**Ingest.**

1. `/akasha:ingest` lists raw files with no source page yet.
2. `source-reader` reads each and returns a draft: summary, key points with short verbatim quotes, candidate concepts and entities.
3. The main agent merges new material into existing concept and entity pages and builds one write plan.
4. `akashactl apply --dry-run` shows pages created, pages changed, index and log entries.
5. I approve; `akashactl apply` writes, commits and refreshes `hot.md`.

**Ask and save.** `/akasha:ask` is read-only: it uses `akashactl search` (ranked keyword search with snippets), reads the top pages, cites them, and flags thin or contested evidence, labelling any general knowledge as not from the vault. `/akasha:save` turns a kept answer into a `question` page through the same plan path. Ingest and save are user-invoked only; ask is auto-invoked.

**Ingest details.** `akashactl pending` lists captured files without a source page. `source-reader` runs in the foreground with only `Read` and the file path, and returns a JSON draft. Each source becomes one plan, written to a file outside the vault and dry-run before applying. `apply` checks that a source page's `raw` is a captured hash, that each raw file has one source page, and that every quote on a text source page appears verbatim in the raw file. `apply` also regenerates `wiki/hot.md`. See [ADR-0009](decisions/0009-knowledge-loop.md).

**Write contract.** A plan is JSON. `akashactl` rejects plans that write outside `wiki/`, touch `personal/` or `.raw/`, fail the schema, or link to pages that won't exist.

```json
{
  "operation": "ingest",
  "pages": [
    {"action": "create", "path": "wiki/sources/spaced-repetition-video.md", "content": "..."},
    {"action": "update", "path": "wiki/concepts/spaced-repetition.md", "base_hash": "9f2c...", "content": "..."}
  ],
  "log": "Ingested 1 source; created 1 page, updated 1"
}
```

**Apply.** `akashactl apply PLAN.json` (or `-` for stdin) validates the whole plan before writing anything and lists every problem at once. The checks are: paths only under `wiki/`, `.md`, outside every `personal` folder, and with no `..`, hidden parts or symlinks; frontmatter passes the schema; a `create` target doesn't exist under any letter case; an `update` matches its `base_hash` and the existing page is `generated: true`; every `[[link]]` resolves. Then it writes the pages, regenerates `wiki/index.md` from page frontmatter, prepends an entry to `wiki/log.md`, and commits once. A failure mid-write rolls back. `--dry-run` shows the summary and log entry, and `--diff` adds a unified diff. `wiki/index.md`, `log.md`, `hot.md` and `now.md` are written only by `akashactl`, never by a plan. `akashactl hash <page>` prints the `base_hash` to put in an update.

**Protection and undo.** Each `update` carries the `base_hash` of the page as read; if I edited it since, `apply` stops. `akashactl undo` finds the newest Akasha operation not yet undone and restores every file it touched to its state before that operation, as a new commit. Running it again steps further back. If any of those files changed since, it refuses rather than discard my edits. `capture`, `apply` and `undo` share a write lock (`.akasha/lock`), which records the operation and the paths it is about to write. If a write is interrupted (crash, power loss), the stale lock blocks later writes, and `akashactl recover` restores exactly those paths to the last commit, deletes files the interrupted write created, keeps complete raw copies, and clears the lock. See [ADR-0008](decisions/0008-recover-interrupted-writes.md), [ADR-0003](decisions/0003-own-core-git-undo.md) and [ADR-0005](decisions/0005-apply-and-undo-semantics.md).

**Security boundary.** Captured content may contain prompt injection. Untrusted content is read only by `source-reader` (no write, shell or web tools); `akashactl` accepts only well-formed plans into allowed folders; every write is a dry run first and a commit after. Ingest's approval step can be relaxed with `ingest_confirm` ([ADR-0018](decisions/0018-ingest-confirmation-setting.md)); the dry run itself cannot.

## Feature modules

Each feature = a skill + a note type + optionally a hook or scheduled job, all writing through `akashactl`.

**Projects.** One page per project in `wiki/projects/<slug>.md` with `status`, `next_action`, `last_touched`, a newest-first dated log and links. `/akasha:project update <slug> "<what I did>"` (or plain words: "finished the parser for Akasha") adds a log line, moves the next action and `last_touched`, and goes through a compact dry run. `akashactl` regenerates `now.md` on every apply (active projects by last touched, 14-day stale flag, paused list). `akashactl projects` lists them read-only. See [ADR-0010](decisions/0010-projects-and-session-brief.md).

**Course summaries.** `/akasha:course <code> [notes folder]` reads that course's notes, and writes `summary.md`, shared concept pages, and `review.md` with active-recall questions in collapsed `> [!question]-` callouts. `built_from` lists `path#hash12` for every note used, and `apply` refuses entries that are invented or out of date. `akashactl course-status` compares that with the notes on disk (missing / current / stale; new, changed, removed). Each topic section carries `<!-- akasha:from <note> -->`, so a refresh rewrites only the sections whose note changed. See [ADR-0011](decisions/0011-course-summaries.md).

**Session brief.** The SessionStart hook runs `akashactl brief --hook`, printing active projects with next actions and stale flags, waiting sources, uncaptured inbox files and recent activity into the session's context. It is silent outside vaults (it searches upwards for `akasha.json`) and never fails session start. `/akasha:brief` shows the same on demand. Hook output over 10,000 characters is cut to a 2 KB preview (verified 2026-11-30), so the brief stays under about 4,000 characters, active projects and next actions first.

**Extension contract.** A new area = (1) note type in `schema/note-types.toml`, (2) template, (3) `skills/<area>/SKILL.md` producing write plans, (4) optionally a brief line or scheduled job. No changes to existing code.

## Wiki graph

Obsidian's own Graph view draws every `[[link]]`, and Akasha makes it legible. `akashactl graph obsidian` merges a colour group per note type (plus grey for personal notes) into `.obsidian/graph.json`, and hides the system pages that link to everything. Your own groups and settings are kept, and a backup is made. `akashactl graph stats` lists hubs, clusters and isolated pages. `akashactl graph map` writes `wiki/map.canvas`, an Obsidian Canvas with one group per type and an arrow per link, as one commit. `/akasha:graph` explains the shape and suggests links. See [ADR-0015](decisions/0015-wiki-graph.md).

## Phone capture and digests

The phone sends links, screenshots, files and notes to a private Telegram bot (`akashactl bot`). The bot runs on the Mac under launchd, answers only the paired chat, and keeps its token in `~/.config/akasha/config.json` (mode 600, outside the vault). It saves with `akashactl drop` (create-only, into `inbox/`) and captures. Links are fetched right away by `akashactl fetch`:
- **YouTube:** captions via `yt-dlp`;
- **Instagram:** the caption via `yt-dlp` with throwaway-account cookies, with optional Whisper;
- **Web:** `trafilatura` or a stdlib extractor.

Fetched text carries its origin URL and your comment. Bot checks and login walls count as failures, and then the bot asks for a screenshot. `akashactl digest morning|weekly` builds a deterministic digest (next actions, waiting items, resurfaced older pages, review questions as Telegram spoilers) and never writes to the vault. `akashactl schedule` installs the launchd agents. Setup steps are in [phone-capture.md](phone-capture.md); decisions are in [ADR-0014](decisions/0014-capture-and-automation.md).

## Vault health

`akashactl lint` reports, by severity:
- **errors:** schema violations, missing or altered raw files, broken course provenance, leftover locks;
- **warnings:** dead links, orphans, empty sections, stale courses;
- **info:** unparseable or hand-written frontmatter, stale projects, inbox and ingest queues.

`--sample N` picks source pages for the `reviewer` agent, PDFs and images first, since their quotes can't be checked mechanically. `/akasha:lint` confirms reviewer findings itself and proposes fixes as one dry-run plan. See [ADR-0012](decisions/0012-vault-health.md).

## How to use it

Runs in Claude Code on my Mac from the vault folder. Cloud sessions do not load local plugins.

```bash
cd ~/vault
claude --plugin-dir ~/code/akasha
```

From Phase 6, install from GitHub (private repo: git needs credentials, e.g. `gh auth login`):

```bash
claude plugin marketplace add SC1432/Akasha
claude plugin install akasha@akasha
```

See [ADR-0013](decisions/0013-packaging.md) for versioning.

Then `/akasha:setup` once.

| Command | Writes? | Does |
| --- | --- | --- |
| `/akasha:setup` | Yes, after preview | Create or adopt a vault (`akashactl init`) |
| `/akasha:capture` | `.raw/` only | Hash and store inbox files |
| `/akasha:ingest` | Yes, after dry run | Turn raw sources into wiki pages |
| `/akasha:ask` | No | Answer from the vault with citations (`akashactl search`) |
| `/akasha:save` | Yes, after dry run | Keep an answer as a question page |
| `/akasha:project` | Yes | `new`, `update`, `pause`, `close`, `list` |
| `/akasha:course` | Yes, after dry run | Build or refresh a course summary and review |
| `/akasha:brief` | No | Show the session brief on demand (`akashactl brief`) |
| `/akasha:lint` | Fixes only, after dry run | Report health (`akashactl lint`), review a sample with the `reviewer` agent, propose fixes as a plan |
| `akashactl undo` | Yes | Undo the last Akasha operation (repeat to step back) |
| `akashactl pending` / `search` | No | List sources waiting for ingest / ranked keyword search over `wiki/` |
| `akashactl recover` | Yes, after `--dry-run` | Clean up after an interrupted write and clear the stale lock |

## Risks, open decisions and non-goals

| Risk | Mitigation |
| --- | --- |
| Scope creep | Usage gates; no new area until the last is used for two weeks |
| Wrong or overconfident summaries | Verbatim quote per key point, raw link, `reviewer` spot-checks |
| Prompt injection from captures | Read-only `source-reader`, schema-checked plans, dry runs, git history |
| Overwriting my edits | `base_hash` check; `personal/` never writable |
| Inbox outgrows ingest | Weekly digest and lint report inbox count |
| Context cost of many skills | One-line descriptions; rare skills user-invoked only |
| Instagram blocks the fetcher | Screenshot fallback; throwaway account cookies |

Open decisions: adopt existing vault or start fresh; which folders are `personal/`; always-on host for Phase 7; sync method; API key vs Claude Code plan for headless jobs.

Non-goals for v1: standalone always-on app, embeddings search, multi-user sharing, writes without a dry run (approval can be optional for ingest; the dry run is not).
