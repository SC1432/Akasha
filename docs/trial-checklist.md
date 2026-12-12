# Trial checklist: testing Akasha on the Mac

Every feature, tested by hand on real notes, in three sittings:
- **Sitting 1 (1–2 h), sections 0–4:** setup, ingest, ask, and the safety checks. This closes the Phase 1 and Phase 2 gates.
- **Sitting 2 (about 1 h), sections 5–9:** projects and the session brief, courses, lint, the graph, and the installed plugin.
- **Sitting 3 (about 1 h), section 10:** phone capture and the digests.

After that comes real use: two weeks of daily project updates, and one course review used for a test.

Work only in a **copy** of the vault. Nothing here touches the original.

## Progress (updated 2026-12-12)

Done on the Mac, 2026-12-06 to 07: setup on the vault copy, the inbox ingested (lecture decks converted with Keynote Creator Studio), the changed-page block in section 4, the brief staying out of an empty folder in section 5, and a first look at the graph.

Next, in this order: section 6 (course summaries), section 3 (ask and save), the rest of section 4 (the undo checks), then the rest of section 5 (projects inside the vault), section 7 (lint) and section 9 (the installed plugin). Section 10 (phone capture) is set aside for now.

**Known issue, not blocking:** the Canvas map's link labels and topic names still don't scale with zoom, even with the CSS snippet from `/akasha:graph obsidian`. The map is a minor feature, so it's parked; use Obsidian's Graph view instead. Section 8 no longer checks the map.

Changes made during the trial that the steps below now reflect: ingest can apply without asking (`ingest_confirm` in `akasha.json`, ADR-0018); finished inbox files move to `ingested/` (ADR-0019); later sources grow existing concept pages (ADR-0020); `/akasha:undo` replaces asking Claude to run `akashactl undo`.

## 0. Prepare (10 min)

Check Python is 3.11 or newer (`brew install python` if it shows 3.9):

```bash
python3 --version
```

Get the latest Akasha. The first time:

```bash
gh repo clone SC1432/Akasha ~/code/akasha
```

If it's already cloned:

```bash
cd ~/code/akasha && git checkout main && git pull
```

Until the pull request is merged, the latest work is on the development branch:

```bash
cd ~/code/akasha && git fetch && git checkout claude/sweet-goodall-xrvrpi && git pull
```

Run the automated tests on the Mac first. macOS differs from the Linux container they were written in (case-insensitive file names, a different `/tmp`), so a failure here is worth reporting before anything else.

Homebrew's Python refuses `pip install` into itself (PEP 668), so pytest goes into a virtual environment inside the repo (`.venv/` is git-ignored):

```bash
cd ~/code/akasha && python3 -m venv .venv
```

```bash
~/code/akasha/.venv/bin/python -m pip install pytest
```

```bash
cd ~/code/akasha && .venv/bin/python -m pytest -q
```

```bash
claude plugin validate ~/code/akasha
```

- [ ] pytest reports all tests passed (498 at the time of writing).

`akashactl` is on Claude's PATH whenever the plugin is loaded, but not on your own terminal's. Add the clone's `bin/` folder to zsh's PATH, then open a new terminal:

```bash
echo 'export PATH="$HOME/code/akasha/bin:$PATH"' >> ~/.zshrc
```

Check it works:

```bash
akashactl --version
```

- [ ] `akashactl --version` prints `akashactl 0.1.0`.
- [ ] `validate` ends with "Validation passed". The warnings about `CLAUDE.md` and the missing icon are expected.

Copy the vault. Replace the first path with your vault's real path; quote it if it has spaces. `~/akasha-trial-vault` must not exist yet, or `cp` puts the copy inside it.

```bash
cp -R ~/Obsidian/MyVault ~/akasha-trial-vault
```

Collect about 10 real sources and put them somewhere handy (not in the vault yet). Aim for a mix:

- [ ] 3–4 web articles, saved as text or Markdown (for example with Obsidian Web Clipper, or copy-paste into a `.md` file)
- [ ] 2–3 PDFs (a paper, lecture slides, a short book chapter)
- [ ] 2–3 reel or post captions pasted into `.txt` files (the original problem)
- [ ] 1 screenshot (`.png`/`.jpg`) of a carousel slide or infographic
- [ ] At least two sources on the **same topic**, so ingest has to merge into an existing concept page
- [ ] Optionally one link-only file (a `.url` or a `.txt` with just a URL), to see it reported as "fetch pending"

## 1. Setup (Phase 1's last item)

Start Claude Code in the copy with the plugin loaded:

```bash
cd ~/akasha-trial-vault && claude --plugin-dir ~/code/akasha
```

Claude asks permission the first time it runs `akashactl`. Allowing `akashactl` commands for the session saves repeated prompts.

- [x] Run `/akasha:setup`. Check the dry run's folder survey matches your vault.
- [x] Pick your personal folders (coursework, honours research, personal: your call). Note which.
- [ ] If the copy is in Google Drive or iCloud, check that setup warns and offers `--git-dir`. Note what you chose.
- [x] After applying, confirm in Obsidian that none of your notes moved or changed, and that `inbox/`, `wiki/index.md`, `wiki/log.md` and `wiki/hot.md` exist.

## 2. Ingest 10 sources (Phase 2's gate)

Copy the sources into the vault's `inbox/` (in Finder or the terminal), then in Claude Code:

- [x] Run `/akasha:ingest`. It captures them, lists what's pending, and asks which to do (3 per run by default).
- [x] **Slide decks:** include your lecture decks (`.ppt`/`.pptx`). Capture converts them to PDF with Keynote; the first time, macOS asks whether Terminal (or Claude Code) may control Keynote: allow it. `akashactl pending` should show `pdf: …` and `text: …` for each deck, and the source page should have a "Figures and diagrams" section that matches the slides' diagrams.
- [ ] For each source, read the dry run before saying yes (with `ingest_confirm` set to `updates` or `never`, read the dry run Claude prints instead). Check:
  - the source page's summary is faithful and the quotes really are in the source
  - concept and entity pages are worth having: not too many, not too trivial
  - the second source on a shared topic **updates** the existing concept page rather than creating a duplicate: its opening and "In depth" section grow, and the first source's bullets and quotes stay
- [ ] Repeat `/akasha:ingest` until about 10 are done. Note roughly how long each source took and how many tokens or how much plan usage it seemed to use.
- [ ] In Obsidian, open `wiki/index.md` and `wiki/hot.md`, and follow a few links from concept pages back to sources.
- [ ] `inbox/` holds only files not yet ingested; the finished ones are in `ingested/`.

## 3. Ask and save

- [ ] Ask 5 questions the vault **should** answer, for example "What did I save about X?" or "How do A and B relate?". Check that each answer cites the right pages and that the quotes support the claims.
- [ ] Ask 1 question the vault **can't** answer. It should say so, and label any general knowledge as not from the vault.
- [ ] Ask 1 question where two sources disagree, if you have one. It should flag it as contested.
- [ ] Run `/akasha:save` on the best answer, then open the question page in Obsidian.

## 4. Safety checks (Phase 1's gate: blocks on a changed page, reverts cleanly)

- [x] **Changed page blocks apply.** Start `/akasha:ingest` on a source that will update an existing concept page. When the dry run asks "apply?", edit that concept page in Obsidian and save it, then say yes. Expected: `plan rejected … base_hash mismatch`, and your edit survives.
- [ ] **Undo refuses to discard your edit.** With that edit still in place, run `/akasha:undo`. Expected: the dry run refuses and names the page, and Claude stops to ask what to do.
- [ ] **Undo reverts cleanly.** Revert your own edit (or commit it), then run `/akasha:undo 2`. Expected: it shows each step's dry run and asks first; the last two operations disappear from `wiki/`, `index.md` and `log.md`, and an undone ingest's file moves from `ingested/` back to `inbox/`. Re-ingest afterwards if you want them back.
- [ ] **Personal untouched.** Run `git status` in the vault. Expected: nothing changed in your personal folders. Every Akasha commit (`git log --oneline`) is tagged `akasha:`.

## 5. Projects and the session brief (Phase 3)

- [ ] `/akasha:project new <name>` for 2–3 real projects, including Akasha itself. Each one shows a dry run, then creates `wiki/projects/<slug>.md`.
- [ ] Log progress in plain words, for example "finished the setup trial for Akasha". It should become an update with a short dry run: the new log line, the next action, and `last_touched`.
- [ ] Open `wiki/now.md` in Obsidian: active projects, most recent first, each with its next action.
- [ ] **The brief reaches Claude.** Quit Claude Code and start it again in the vault. Ask "What am I working on? Answer without using tools." It should list your projects from the injected brief.
- [x] **The brief stays out of other projects.** Start Claude Code in a folder that isn't a vault (for example an empty folder; `~/code/akasha` has its own docs, which Claude reads instead). It should know nothing about your projects.
- [ ] `/akasha:brief` shows the brief on demand. `akashactl projects` lists projects, and flags any untouched for 14 days or more as `STALE`.

## 6. Course summaries (Phase 4)

- [ ] `/akasha:course <code> <notes folder>` on one real course, for example `/akasha:course comp4800 Courses/COMP4800`. Read the dry run.
- [ ] Open `wiki/courses/<code>/summary.md`: faithful to your notes, nothing invented, and links back to each note.
- [ ] Open `review.md`. Questions should make you *produce* the answer, and each answer stays hidden until you click the callout.
- [ ] Edit one of the course's notes, then run `akashactl course-status <code>`. Expected: `stale`, with that note listed as `changed`.
- [ ] `/akasha:course <code>` again. Expected: only that note's sections change. Check with `git show --stat HEAD` and `git show HEAD`.

## 7. Lint and the reviewer (Phase 5)

- [ ] `/akasha:lint 3`. Read the report: dead links, orphans, empty sections, queues. Do the findings make sense for your vault?
- [ ] The reviewer checks 3 source pages against their originals. Are its findings real? Note any false alarms.
- [ ] Approve one proposed fix (dry run, then yes). Run `akashactl lint` again; that finding should be gone.

## 8. Wiki graph

- [ ] `akashactl graph stats`: do the hubs and isolated pages match your sense of the wiki?
- [ ] Close Obsidian's Graph view, then `/akasha:graph obsidian`. After the dry run and your yes, reopen Graph view. Note types should be coloured, your notes grey, and `index`/`log`/`hot`/`now` hidden. Your old settings are in `.obsidian/graph.json.akasha-backup`.
- Skip `/akasha:graph map` for now: the map's labels don't scale with zoom (see Progress). Optional if you're curious: it should draw concept and entity pages grouped by topic.

## 9. The installed plugin (Phase 6)

This needs the pull request merged into `main`. Quit any session started with `--plugin-dir` first; loading both copies at once gives duplicate commands.

```bash
claude plugin marketplace add SC1432/Akasha
```

```bash
claude plugin install akasha@akasha
```

- [ ] `claude plugin list` shows `akasha@akasha` enabled, at version 0.1.0.
- [ ] Start Claude Code in the vault without `--plugin-dir`. The brief appears, and `/akasha:` lists 10 skills.
- [ ] `akashactl --version` works from Claude's Bash tool. Ask Claude to run it.

## 10. Phone capture and digests (Phase 7)

Follow [phone-capture.md](phone-capture.md) for the bot token, pairing and the optional `yt-dlp`, cookies and Whisper. Then, with `akashactl bot run` going in a terminal in the vault:

- [ ] From the phone, share a **web article** link. The reply should say "Fetched: <title>".
- [ ] Share a **YouTube** link. Expected: fetched captions, or a clear reason (for example no English captions).
- [ ] Share an **Instagram reel** (the original problem), with a comment like "useful for exams". Expected: the caption is fetched, or "Couldn't fetch … send a screenshot".
- [ ] If it failed, send a **screenshot** of the post. It should be saved as an image.
- [ ] Send a **plain note** and a **PDF**. Both are saved.
- [ ] `/status` and `/digest` in the chat work. A message from any other account gets no reply.
- [ ] Back in Claude Code: `akashactl pending` lists the new items. `/akasha:ingest` them. Your comment should show up as "Your note when saving".
- [ ] `akashactl digest morning --send` and `akashactl digest weekly --send` arrive in Telegram, with tap-to-reveal answers.
- [ ] `akashactl schedule print`, then `akashactl schedule install`. Expected: `launchctl list | grep akasha` shows three jobs, the bot answers with the terminal closed, and the next morning's digest arrives at 07:40.
- [ ] **The Phase 7 "done when":** a reel sent from the phone becomes a wiki page after the next `/akasha:ingest`.

## 11. Log what happened

Paste this into a new session, or fill it into `devlog/YYYY-MM-DD.md`. Specifics beat impressions: exact error messages, page names, what you expected versus what happened.

```markdown
## Trial on real vault

- Vault size: N notes; personal folders chosen: ...; synced folder? Drive/iCloud/none; --git-dir used? yes/no
- Setup: worked / friction: ...
- Sources ingested: N (articles N, PDFs N, captions N, images N); time per source ~N min
- Ingest quality: summaries faithful? quotes real? concept pages useful or noisy? merges correct?
- Ask: N/5 answered with the right pages; unanswerable handled? contested flagged?
- Safety checks: base_hash block / undo refusal / undo revert / personal untouched: pass/fail each
- Automated tests on the Mac: N passed / failures (paste them)
- Projects and brief: brief reached Claude? silent outside the vault? updates easy enough for daily use?
- Course: summary faithful? questions good for active recall? refresh touched only the changed note?
- Lint and reviewer: useful findings? false alarms?
- Graph: colours applied? hubs sensible?
- Installed plugin: install worked? 10 skills? brief without --plugin-dir?
- Phone: web / YouTube / Instagram / screenshot / note / PDF: worked or the exact reply; digests arrived? launchd jobs running?
- Confusing or annoying moments: ...
- Bugs (exact messages): ...
- Would I use this daily? What would stop me?
```

## Pass criteria

- **Phase 1 gate:** setup worked on the real vault copy, a changed page blocked apply, and undo reverted cleanly. Tick "Load with `claude --plugin-dir` and run setup on a copy of the real vault" in `docs/roadmap.md`.
- **Phase 2 gate:** about 10 real sources ingested, and the answers cite the right pages. Tick "Ingest 10 real sources" in `docs/roadmap.md`.
- **Phase 3:** the brief reaches Claude in the vault and stays out of other projects. Then two weeks of daily updates; tick "Create pages for current projects" now, and "Two weeks of daily use" when it's done.
- **Phase 4:** after the course review has been used for a real test, tick "Use it to prepare for one test".
- **Phase 5:** lint findings on the real vault cleared. Tick "Run on the real vault and clear the findings".
- **Phase 6:** installed from GitHub without `--plugin-dir`, and working.
- **Phase 7:** a real reel sent from the phone became a wiki page. Tick the "Done when" item.
- If a check fails, it's a finding, not a failure of the trial: log it, and it gets fixed before relying on that part.
