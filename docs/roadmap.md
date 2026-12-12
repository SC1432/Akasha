# Roadmap

Seven phases. Each ends in a gate that must pass before the next starts. Gates measure use, not code written. Estimates assume evenings and weekends around classes.

```mermaid
flowchart TB
  P1["Phase 1 · Foundations"] -->|gate: plan applies, blocks on changed page, reverts cleanly| P2
  P2["Phase 2 · Knowledge loop"] -->|gate: 10 real sources ingested; answers cite the right pages| P3
  P3["Phase 3 · Projects + session brief (first daily loop)"] -->|gate: used every day for two weeks| P4
  P4["Phase 4 · Course summaries"] -->|gate: one course summarized and used for a test| P5
  P5["Phase 5 · Vault health"] -->|gate: lint clean; spot-checked summaries hold up| P6
  P6["Phase 6 · Packaging"] -->|gate: one-command install from GitHub works| P7
  P7["Phase 7 · Capture + automation"]
```

**Build status:** on 2026-12-02 Cheneral asked for all remaining phases to be built before the real-vault trial, overriding the usage gates for building only. Code items are ticked as they land; real-use items (trials, daily use, tests on real notes) stay open and are done by hand: see [trial-checklist.md](trial-checklist.md).

## Phase 1 · Foundations (estimate: 1–2 weekends)

- [x] Create the repo
- [x] Settle schema and frontmatter formats without third-party packages ([ADR-0004](decisions/0004-toml-schema-stdlib-frontmatter.md)): `schema/note-types.toml`, `scripts/lib/frontmatter.py`, `scripts/lib/schema.py`, tests
- [x] Scaffold `.claude-plugin/plugin.json`, `skills/`, `scripts/`, `schema/`, `tests/` (plus `bin/akashactl` and read-only `akashactl validate`)
- [x] Fixture vault in `tests/` with sample inbox files and a `personal/` note (`tests/fixtures/vault/`)
- [x] `akashactl capture`: SHA-256 hash, create-only copy to `.raw/`, manifest entry, duplicate skip (plus `--dry-run`, link files, one commit per run)
- [x] `akashactl apply`: parse plan, allow-list paths, validate frontmatter against `note-types.toml`, check `base_hash`, update `index.md` and `log.md`, commit ([ADR-0005](decisions/0005-apply-and-undo-semantics.md))
- [x] `akashactl apply --dry-run` and `akashactl undo`
- [x] `/akasha:setup`: preview, adopt existing vault, pick `personal/` folders, write `akasha.json`, `git init` ([ADR-0006](decisions/0006-setup-and-large-media.md); large raw files kept out of git)
- [x] pytest: writes outside `wiki/` refused, `personal/` untouched, changed page blocks apply, undo restores (`tests/test_apply.py`)
- [x] Load with `claude --plugin-dir` and run setup on a copy of the real vault (2026-12-06)
- [x] `akashactl recover` (+ `--dry-run`, [ADR-0008](decisions/0008-recover-interrupted-writes.md)): after a crash or power loss mid-write, restore uncommitted changes to the files the interrupted operation was writing (Akasha-managed paths only: `wiki/` pages, `index.md`, `log.md`, `.raw/` bookkeeping) to the last commit, delete partial `.raw/` copies that aren't in the manifest, then clear the stale `.akasha/lock`. Never touches `personal/`, `inbox/` or my own uncommitted edits elsewhere. Idea from claude-obsidian's `transaction recover`.

## Phase 2 · Knowledge loop (estimate: 1–2 weeks)

- [x] `source-reader` agent: read-only tools, returns a draft with key points and verbatim quotes ([ADR-0009](decisions/0009-knowledge-loop.md))
- [x] Templates for `source`, `concept`, `entity` (`templates/`)
- [x] `/akasha:ingest`: list unprocessed raw files, merge into existing concept pages, build plan, dry run, apply (`akashactl pending`; verbatim-quote check on text sources)
- [x] `hot.md` refresh after every apply
- [x] `/akasha:ask`: keyword search over `wiki/`, answer with page links, flag thin or contested evidence (`akashactl search`)
- [x] `/akasha:save`
- [x] Ingest 10 real sources (articles, PDFs, pasted reel captions) and check the answers (inbox ingested 2026-12-06, including lecture decks; answers checked by 2026-12-12)

## Phase 3 · Projects and session brief (estimate: 1 week)

- [x] `project` note type and template ([ADR-0010](decisions/0010-projects-and-session-brief.md))
- [x] `/akasha:project` with `new`, `update`, `pause`, `close`, `list` (+ `akashactl projects`)
- [x] `now.md` generation: active projects by last touched, 14-day stale flag
- [x] `akashactl brief` and the SessionStart entry in `hooks/hooks.json`, plus `/akasha:brief` (verified 2026-11-30: plain stdout is injected; output over 10,000 characters is cut to a 2 KB preview, so keep the brief ≤ 4,000 characters, most important first)
- [x] Create pages for current projects, including one for Akasha itself
- [ ] Two weeks of daily use; log friction on the Akasha project page

## Phase 4 · Course summaries (estimate: 1 week)

- [x] `course` note type with `built_from` tracking ([ADR-0011](decisions/0011-course-summaries.md); `path#hash12`, enforced by apply)
- [x] `/akasha:course`: read a course's notes in `personal/`, write `summary.md` and `review.md`, link concept pages
- [x] Incremental refresh that rebuilds only topics whose notes changed (`<!-- akasha:from … -->` section markers)
- [x] Stale detection when notes are newer than the summary (`akashactl course-status`, by content hash)
- [ ] Use it to prepare for one test

## Phase 5 · Vault health (estimate: 1 week)

- [x] `akashactl lint`: dead links, orphans, missing frontmatter, empty sections, stale summaries, inbox count ([ADR-0012](decisions/0012-vault-health.md); plus raw integrity, stale projects, queues)
- [x] `reviewer` agent: compare a sample of summaries against their raw sources (`lint --sample N`)
- [x] `/akasha:lint` report, with fixes proposed as normal plans
- [x] Wiki graph: `akashactl graph stats|obsidian|map` and `/akasha:graph` (added 2026-12-02 at Cheneral's request; [ADR-0015](decisions/0015-wiki-graph.md))
- [ ] Run on the real vault and clear the findings (run and one fix verified 2026-12-12; clearing the rest still to do)

## Phase 6 · Packaging (estimate: 1 weekend)

- [x] `.claude-plugin/marketplace.json`, README with install and command reference, `LICENSE` (MIT), version 0.1.0 ([ADR-0013](decisions/0013-packaging.md))
- [x] Tag `v0.1.0` on `main` after the development branch is merged (merged 2026-12-12 as `5dce8ed`, tagged from the Mac; the cloud session can't push tags)
- [x] Installed from GitHub on the Mac without `--plugin-dir`: trial section 9 passed 2026-12-12
- [x] One-line skill descriptions; `setup` and `lint` user-invoked only (also `ingest`, `save`, `course`; enforced by a test)
- [x] Install from GitHub on a second machine or a fresh user account (fresh `HOME` in the cloud container, 2026-12-02: marketplace add from the private repo, install, then the installed `akashactl` ran `init` and `brief`)

## Phase 7 · Capture and automation (estimate: 2–3 weeks)

- [x] Decide host: Mac only, launchd (2026-12-02). Vault sync method is still open (Drive vs iCloud vs git; see ADR-0007)
- [x] Telegram bot that writes links, text and screenshots into `inbox/` ([ADR-0014](decisions/0014-capture-and-automation.md); `akashactl drop`, `bot token|pair|run`)
- [x] Fetchers: YouTube captions (yt-dlp), web pages (trafilatura or stdlib), Instagram (yt-dlp + cookies, optional Whisper) with screenshot fallback (`akashactl fetch`; live YouTube/Instagram unverified until the Mac)
- [x] Scheduled jobs through launchd: morning brief and weekly digest. Deterministic `akashactl digest` sent by Telegram instead of `claude -p`, per Cheneral's choice (`akashactl schedule`; launchd itself unverified until the Mac)
- [ ] Done when a reel sent from my phone becomes a wiki page after the next ingest (simulated end to end 2026-12-02 with a fake Telegram API and `yt-dlp` plus a real headless ingest; the real phone test follows `docs/phone-capture.md`; skipped for now, 2026-12-12)

## Trial fixes (2026-12-06 to 07)

Changes made from what the Mac trial turned up, all on the development branch:
- [x] Text from `.pptx`/`.docx`/`.epub`, automatic during capture; mark unreadable originals as replaced ([ADR-0016](decisions/0016-office-and-epub-extraction.md))
- [x] Slide decks as PDF through apps already installed (Keynote, LibreOffice; PowerPoint opt-in on Mac), reader describes visuals ([ADR-0017](decisions/0017-slides-as-pdf.md))
- [x] Optional ingest approval, `ingest_confirm` ([ADR-0018](decisions/0018-ingest-confirmation-setting.md))
- [x] Finished inbox files move to `ingested/` ([ADR-0019](decisions/0019-ingested-folder.md))
- [x] Concept pages grow with each source; `akashactl concepts`; lint flags thin and look-alike pages ([ADR-0020](decisions/0020-concepts-grow.md))
- [x] `/akasha:undo`
- [x] Canvas map as topics ([ADR-0021](decisions/0021-topic-map.md))
- [ ] Known issue, parked 2026-12-12: map labels still don't scale with zoom in real Obsidian despite the CSS snippet (minor feature; fix only if the map is wanted)
- [ ] Optional: let `/akasha:course` draw on a course's ingested sources (decks), not only notes (offered, not asked for yet)
- [ ] Optional: a pass that re-reads the sources behind thin concept pages to fill them out (offered, not asked for yet)
