# Project context (handoff from claude.ai planning sessions)

This file carries the context from the planning conversations (2026-11-24 to 2026-11-25) that produced this repo, so work can continue in Claude Code without re-deriving it. `CLAUDE.md` imports it. Update it when the facts below change; record history in `devlog/` and decisions in `docs/decisions/`, not here.

## Who I'm working with

- **Cheneral** (GitHub `SC1432`), fourth-year Computer Science student at Brandon University, Manitoba. Timezone America/Winnipeg.
- Machine: 2020 M1 MacBook Air, 8 GB RAM, macOS, Homebrew, `gh` installed. Keep local processes light (no large local models; Whisper `base`/`small` at most).
- Already keeps an **Obsidian vault** with coursework, honours research notes and personal items. Akasha will eventually adopt it.
- Comfortable with Python, git and the terminal; wants to understand and own every part of the system, so explain non-obvious choices briefly in commits and devlog entries.

## How Cheneral wants me to work

- **Warn before anything destructive.** Before stopping, removing, recreating, overwriting or changing ports on anything that exists, say so explicitly and get a yes. This includes `git push --force`, deleting files in the real vault, and history rewrites.
- **One plan, then a checkpoint for big calls.** Decide the approach before answering; give one linear plan, no mid-answer pivots. For destructive actions, new architecture or infrastructure, spending money, or genuinely ambiguous asks: present the plan with tradeoffs and wait. Below that threshold: just do it, end to end.
- **Finish the whole ask.** Do every item in a list. "Done" means committed, pushed and visible, not just written. Partial work gets flagged as partial; never present a stub as finished.
- **Disagree directly.** If an idea or instruction is wrong, say so and why. Add real risks or a better approach briefly after the main answer, not as a detour.
- **Code blocks are copy-paste only.** No commentary inside them.
- **Style:** no filler ("Great question!"), don't restate the prompt, stay on topic, minimal disclaimers, no generic advice, depth over breadth, don't invent facts. Prose over heavy bullet lists in written explanations.
- **Capture decisions.** When a session produces real decisions, record them (devlog + ADR per `CLAUDE.md`).
- **"Wrap up" means the full end-of-session routine** (said 2026-12-07): log everything in the devlog, tick the roadmap, update this file, record ADRs, then commit and push all changes. No need to ask first.

## What Akasha is

A **Claude Code plugin** that turns an Obsidian vault into a personal assistant ("second brain"). The originating problem: useful Instagram posts/reels (and other resources) get saved or DM'd to self and never revisited, because saving is one tap and retrieval is effort. Akasha makes capture cheap and has Claude extract, organize, link and resurface the content.

Scope, in build order: knowledge wiki from captured sources → project tracker with a session brief → course summaries with active-recall questions from school notes → vault health/lint → packaging → phone capture (Instagram, YouTube, web) and scheduled jobs. Later areas are added through the extension contract (schema entry + template + skill).

Name: from *akasha* (Sanskrit ākāśa, "aether/sky"), root of the Akashic records. Chosen 2026-11-25 over Muninn, Mimir, Hippo, Memex, Loci and others. Command prefix `/akasha:`, writer `scripts/akashactl.py`, vault settings `akasha.json`, runtime state `.akasha/`.

Full design: `docs/design.md`. Roadmap with task checklists: `docs/roadmap.md`. Decisions: `docs/decisions/`.

## Decisions already made (do not reopen without a reason)

1. **Claude Code plugin, not an Agent SDK app** (ADR-0001). Unattended work later runs as scheduled `claude -p` jobs via launchd. The vault and `akashactl` are runtime-independent, so an SDK move later loses nothing.
2. **One main agent; areas are skills + note types; subagents only by task shape** (ADR-0002). Cheneral originally proposed one subagent per life area; rejected because cross-area questions need lossy handoffs, each spawn adds cost/latency, and routing grows with every area. Subagents: `source-reader` (reads untrusted captured content, no write/shell/web tools, returns a draft) and `reviewer` (checks drafts against raw sources with fresh context).
3. **Own small core, not a fork of claude-obsidian** (ADR-0003). Pattern borrowed from [claude-obsidian](https://github.com/AgriciDaniel/claude-obsidian) (MIT): inbox → hash-named immutable `.raw/` → `wiki/`, index/log/hot cache, single writer. Replaced its journal/fingerprint/ledger subsystem with: `base_hash` check per updated page + one git commit per operation + `akashactl undo` = `git revert` of the last Akasha commit. No claim ledger in v1. Credit claude-obsidian in the README.
4. **Single writer.** Only `akashactl.py` writes to a vault. Skills and agents produce JSON write plans; `akashactl apply` validates (path allow-list, schema, `base_hash`, links resolve), writes, updates `wiki/index.md` and `wiki/log.md`, refreshes `wiki/hot.md`, commits. Every apply supports `--dry-run`, and skills show the dry run before applying. Exception (ADR-0018): `ingest_confirm` in `akasha.json` (`always` default, `updates`, `never`) lets ingest apply without asking; the dry run still runs and prints `confirm: yes|no`.
5. **`personal/` is read-only to Akasha; `.raw/` is create-only.** Generated pages carry `generated: true` in frontmatter.
6. **Security boundary for prompt injection** from captured content: only `source-reader` touches untrusted text; `akashactl` only accepts well-formed plans into allowed folders; everything is dry-run then committed.
7. **Usage gates between phases.** No new area until the previous one has been used (Phase 3 gate: two weeks of daily use).
8. **Non-goals for v1:** standalone always-on app, embeddings search (keyword + links until a few hundred notes), multi-user, writes without a dry run (approval is optional for ingest, ADR-0018).

## Facts verified during planning

- A Claude Code plugin is a directory with a manifest at `.claude-plugin/plugin.json` plus components: `skills/<name>/SKILL.md` (each also runs as `/<plugin>:<name>`), `agents/*.md`, `hooks/hooks.json`, `.mcp.json`. Source: https://code.claude.com/docs/en/plugins/overview
- During development, load without a marketplace: `claude --plugin-dir <path>`.
- Plugin manifest: only `name` is required; everything except `plugin.json` goes at the plugin root, not inside `.claude-plugin/`. Files in `bin/` are added to the Bash tool's PATH while the plugin is enabled, so skills call `akashactl` directly. `${CLAUDE_PLUGIN_ROOT}` is substituted inline in skill/agent Markdown and exported to hooks, but is **not** set in the Bash tool's environment. `${CLAUDE_PLUGIN_DATA}` persists across updates. Source: https://code.claude.com/docs/en/plugins-reference (read 2026-11-25).
- Skill frontmatter: `disable-model-invocation: true` makes a skill user-invoked only (`/name`); `user-invocable: false` is the opposite. `argument-hint`, `allowed-tools`, `$ARGUMENTS` / `$0` substitution. Source: https://code.claude.com/docs/en/skills.
- `claude plugin validate <dir>` checks the manifest and layout; `claude --plugin-dir <dir> plugin details akasha` shows the component inventory and always-on token cost. The `claude` CLI exists in cloud containers, so both run in CI-style tests. Publishing to the plugin directory requires a `LICENSE` file or `license` in `plugin.json` (Phase 6).
- Distribution (verified 2026-12-02, https://code.claude.com/docs/en/plugin-marketplaces): `.claude-plugin/marketplace.json` needs `name`, `owner.name`, `plugins` (each with `name` and `source`; `"./"` for a plugin at the repo root). Install with `claude plugin marketplace add SC1432/Akasha` then `claude plugin install akasha@akasha`. Private repos work through git credentials (`gh auth login`); git prompts are disabled. `version` in `plugin.json` pins installs until bumped. Tested: install into a fresh `HOME` from the private repo branch worked.
- Every skill/agent Claude can invoke on its own costs context on every turn (name + description), so keep descriptions to one line and make rarely used skills user-invoked only. Measured: about 40 always-on tokens per skill or agent, even with `disable-model-invocation` (presumably the `/` menu entry); the whole plugin is about 195.
- Subagents (https://code.claude.com/docs/en/sub-agents, read 2026-11-30): `tools` is an exact allowlist; plugin agents ignore `hooks`, `mcpServers` and `permissionMode`; background subagents lose most tools, so call `source-reader` in the foreground; a subagent starts with a fresh context (only its prompt and CLAUDE.md) and returns its final reply; there is no per-path restriction on Read.
- Headless testing works in the cloud container: `claude -p --plugin-dir <repo> --allowedTools "Bash(akashactl *)" Read Agent "/akasha:ask ..."`; `-c` continues the last conversation, as in ask then save. In that sandbox a multi-line heredoc was blocked, so skills pass plans as a file outside the vault.
- **SessionStart hook stdout reaches Claude's context** (verified 2026-11-30, docs + live probe). https://code.claude.com/docs/en/hooks-guide: "Claude Code adds plain text your command writes to stdout to Claude's context."
  - **Live probe:** a throwaway plugin's `hooks/hooks.json` ran a SessionStart command; under `claude -p`, Claude quoted the output after the prefix `SessionStart:startup hook success:`. The hook gets JSON on stdin with `source` (`startup`, `resume`, `clear`, `compact`, `fork`) and `cwd` equal to `CLAUDE_PROJECT_DIR`. `CLAUDE_PLUGIN_ROOT` is exported to hook commands.
  - **Size limit:** 11.8 KB of output was truncated to a 2 KB preview, and the rest went to a file Claude didn't read. **Keep `akashactl brief` well under 10,000 characters (target ≤ 4,000), most important lines first.**
  - Default timeout for command hooks is 600 s. A failing hook doesn't stop the session.
- **Models (2026-12-06):** recommended session model is Sonnet 5.5. `source-reader` is pinned with `model: haiku` in its frontmatter (Haiku 5.5 is about 1/40 of Opus 5.5's price per token, Sonnet about 1/2). The reviewer inherits the session model. Verified live on Sonnet with Haiku as reader: the injection was flagged, quotes were verbatim on 2 sources, and a full `/akasha:ingest` produced a clean commit at $0.18 API cost. All earlier live tests ran on Opus 5.5.
- **Office/EPUB sources (2026-12-06, ADR-0016):** Read can't open Office files. `akashactl capture` now extracts `.pptx`/`.docx`/`.epub` text with the stdlib automatically (manifest `text`), and converts legacy `.ppt`/`.doc`/`.xls`/Keynote to PDF. **Slides as PDF (ADR-0017):** every deck also gets a PDF through a per-OS chain of apps already installed (macOS Keynote → LibreOffice, PowerPoint for Mac opt-in only because its sandbox asks "Grant File Access" per file; Windows PowerPoint → LibreOffice; Linux LibreOffice; `AKASHA_CONVERTERS` overrides). `source-reader` reads the PDF in 20-page chunks, quotes from the text copy and returns `visuals`; pptx without a converter falls back to slide pictures. Verified live with LibreOffice; Keynote/PowerPoint only with fakes. Platforms: macOS and Linux; Windows via WSL. **Concepts grow (ADR-0020):** ingest matches candidates against `akashactl concepts` by meaning, creates pages only for ideas the source explains, and rewrites a concept's opening and "In depth" on each update (keeping every source bullet and quote); lint flags `thin-page` and `similar-pages`. **Inbox tidy (ADR-0019):** finished inbox files move to `ingested/` (outside git) after capture, ingest and undo; undo moves them back. Claude Code backgrounds custom agents by default: skills must say `run_in_background: false`.
- Cloud sessions (claude.ai/code) do not load local plugins; vault work happens in local Claude Code.
- claude-obsidian does no PDF/EPUB text extraction and needs a separate runner for web/YouTube; capture is a separate problem from organizing.

## Not yet verified (check docs before relying on them)

- Nothing open from planning; check docs again before relying on fast-moving features.

## Schema and frontmatter formats (resolved, ADR-0004)

The schema is `schema/note-types.toml`, read with `tomllib`. Frontmatter goes through `scripts/lib/frontmatter.py`, a stdlib parser and emitter for a strict YAML subset (flat mapping; strings, ints, bools, null, lists of those). It raises `FrontmatterError` with a line number on anything else rather than guessing. `scripts/lib/schema.py` validates a page's frontmatter and path against the schema. Both were cross-checked against PyYAML: no mismatches over 20,000 random scalars and 12,174 accepted flow lists. PyYAML is not a dependency; it was only used for that check.

## Current state (2026-12-07)

- Repo: https://github.com/SC1432/Akasha (private, default branch `main`). Docs (`README.md`, `CLAUDE.md`, `docs/design.md`, `docs/roadmap.md`, `docs/decisions/0000–0021`, `devlog/`) plus `schema/note-types.toml`, `.claude-plugin/plugin.json`, `bin/akashactl`, `scripts/akashactl.py` (`init`, `capture`, `apply`, `undo`, `recover`, `extract`, `supersede`, read-only `pending`, `search`, `concepts`, `projects`, `brief`, `course-status`, `lint`, `validate`, `hash`; Phase 7 `drop`, `fetch`, `bot`, `digest`, `schedule`; `graph`), `scripts/lib/{frontmatter,schema,vault,gitops,capture,plan,apply,undo,setup_vault,recover,pages,search,hot,projects,courses,lint,userconfig,drop,fetch,telegram,digest,schedule,graph,extract,convert,formats,supersede,tidy,concepts}.py`, `skills/{setup,ingest,ask,save,project,brief,course,lint,graph,undo}/SKILL.md`, `hooks/hooks.json`, `agents/{source-reader,reviewer}.md`, `templates/{source,concept,entity,project,course-summary,course-review}.md`, `tests/` with the fixture vault in `tests/fixtures/vault/` (498 passing, `python3 -m pytest`), `LICENSE` (MIT), `.claude-plugin/marketplace.json`, version 0.1.0 and `pyproject.toml` (pytest config only, no runtime dependencies).
- A design doc also exists as a claude.ai artifact ("Akasha: Personal AI Assistant Plugin for Claude Code", https://claude.ai/artifact/UfVbKLAz7CaYgrhs3xSHZx). The repo's `docs/design.md` is now the source of truth; the artifact is not kept in sync.
- **Build override (2026-12-02):** Cheneral asked for all remaining phases to be built before the trial, on the session branch, not merged to `main`. Code items are ticked as they land; real-use items stay open.
- **Wiki graph** (ADR-0015, added 2026-12-02; map redone as a topic map in ADR-0021): `akashactl graph stats|obsidian|map`, `/akasha:graph`. claude-obsidian has no graph code of its own (Obsidian's Graph view, a static graph.json, a manual canvas skill); Akasha adds hubs, clusters, a merged colour preset and a generated Canvas map. Verified live: `/akasha:graph map` drew the map of the course vault as one commit.
- **Phase 7 built** (ADR-0014, setup guide `docs/phone-capture.md`): `drop`, `fetch` (web/YouTube/Instagram, wall detection, origin + comment provenance), Telegram `bot` (token, pair, run), deterministic `digest`, launchd `schedule`. Verified: live web fetch via the proxy (PyPI), real bot-check page caught, real yt-dlp flags; phone-to-wiki path simulated (fake Telegram and yt-dlp) and ingested by real headless Claude. Unverified until the Mac: real Telegram, YouTube, Instagram, Whisper, launchd.
- **Phase 6 built** (ADR-0013): marketplace.json, MIT license, README with install and command reference, version 0.1.0; install verified into a fresh HOME from GitHub. Merged and tagged `v0.1.0` 2026-12-12; installed on the Mac (trial section 9).
- **Phase 5 built** (ADR-0012): `akashactl lint` (+ `--sample` for the reviewer), `reviewer` agent, `/akasha:lint`. Verified live: on a planted image source with an invented quote and claims, the reviewer flagged all 4 problems and a fix was applied through a dry-run plan.
- **Phase 4 built** (ADR-0011): course pages with `built_from` provenance enforced by apply, `akashactl course-status`, `/akasha:course` with incremental refresh. Verified live: built COMP 4800 from the fixture's 2 notes; after editing week 2, a refresh rewrote only week 2's sections (week 1 identical).
- **Phase 3 built** (ADR-0010): project template, `/akasha:project`, generated `now.md`, `akashactl projects`/`brief`, SessionStart hook, `/akasha:brief`. Verified live: `/akasha:project new` created a page; a fresh session quoted the project from the injected brief.
- **Phase 2 built** (ADR-0009): `source-reader`, templates, `/akasha:ingest`, generated `hot.md`, `/akasha:ask`, `/akasha:save`. Each was run for real with headless `claude -p` on a fixture-vault copy (see devlog 2026-11-30). Remaining Phase 2 item: ingest 10 real sources on the Mac and check the answers.
- **Phase 1:** done except the last item. That is: ADR-0004 and its code; plugin scaffold; fixture vault; `akashactl capture`, `apply` (+ `--dry-run`/`--diff`), `undo` (ADR-0005); `akashactl init` + `/akasha:setup` (ADR-0006; git size limit default 5 MB), `--git-dir` for cloud-synced vaults (ADR-0007); `akashactl recover` for interrupted writes (ADR-0008). Last Phase 1 item: the trial with `claude --plugin-dir` on a copy of the real vault, which needs Cheneral's Mac. The setup skill's conversational flow has not been run by Claude yet; only `akashactl init` is tested.

## Open decisions (ask Cheneral when they block work)

- Adopt the existing Obsidian vault in place, or start a new vault and migrate gradually. `akashactl init` supports both. Until decided, develop against the fixture vault in `tests/` and a **copy** of the real vault, never the original.
- Which existing vault folders count as `personal/` (coursework, honours research, personal items are candidates).
- Host decided 2026-12-02: Mac only, launchd; scheduled jobs deterministic (no `claude -p`, no API key). Still open: vault sync (Obsidian Sync vs git + Syncthing vs Google Drive). Cheneral is considering keeping the vault in Google Drive. Sync or backup must cover `.raw/` files over `raw_git_max_mb`, which git does not store (ADR-0006). With the git history outside a synced vault, only the computer holding the history can write to the vault (ADR-0007).

- **Trial on the Mac (2026-12-06 to 12), in progress.** Sections 0–9 of `docs/trial-checklist.md` done (Cheneral, 2026-12-12): setup, ingest of the inbox including lecture decks via Keynote Creator Studio, ask and save, the safety and undo checks, projects and the brief, a course summary with refresh, lint and the reviewer, graph stats and colours, and the plugin installed from GitHub (`akasha@akasha` 0.1.0). The Canvas map was skipped: its labels don't scale with zoom in real Obsidian, parked as a minor feature. Trial-driven changes: ADR-0016 to 0021 and `/akasha:undo`. Skipped for now (2026-12-12): phone capture (section 10). Not yet done: and the real-use gates (two weeks of daily use, a course review used for a test, lint findings cleared).

## Next steps

1. On the Mac, following `docs/trial-checklist.md` (now covering every feature, in three sittings): copy the real vault, run `claude --plugin-dir <akasha checkout>` in the copy, run `/akasha:setup` (Phase 1's last item). Then drop 10 real sources into `inbox/` (articles, PDFs, pasted reel captions), run `/akasha:ingest`, and ask questions with `/akasha:ask` (Phase 2's gate). Log friction in the devlog.
2. All seven phases are merged into `main` (PR #3, `5dce8ed`) and tagged `v0.1.0` (2026-12-12). The Mac now runs the installed plugin; a change reaches it only after merging to `main` with a version bump in `plugin.json`, so test unmerged work with `--plugin-dir`. Cloud sessions can't push tags: Cheneral tags from the Mac.
3. Real-use items still open, all on the Mac:
   - the Phase 1 trial on a copy of the real vault, then 10 real sources (`docs/trial-checklist.md`);
   - project pages for current projects, then two weeks of daily use;
   - a course summary used to prepare for one test;
   - lint run on the real vault and its findings cleared;
   - phone capture set up with `docs/phone-capture.md`, then a real reel sent from the phone ingested (skipped for now, 2026-12-12; don't bring it up until Cheneral does).

   Untested until then: real Telegram, YouTube and Instagram fetches, Whisper, and launchd.
4. End the session per `CLAUDE.md`: devlog entry, tick roadmap, commit and push.

## Later-phase notes worth keeping

- Phone capture plan (Phase 7): Instagram share sheet → private Telegram bot → fetch (yt-dlp / instaloader for media and caption, Whisper for reel audio, Claude vision for carousel text) → text file into `inbox/`. Instagram actively blocks scrapers: use a throwaway account's cookies, never the main account, and build the screenshot fallback (bot asks for a screenshot when a fetch fails) from the start.
- YouTube: captions first (yt-dlp / youtube-transcript-api), Whisper only as fallback. Web: trafilatura or Obsidian Web Clipper. PDFs/EPUBs: pymupdf / ebooklib, chunked by chapter. Books: highlights and own reflections, not full text.
- Instagram "Download your information" export gives saved-post links for a one-time backlog import.
- Course summaries: `review.md` uses active-recall questions with answers hidden in Obsidian callouts; Cheneral studies with active recall, blurting, quizzing and spaced repetition.
