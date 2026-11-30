# Trial checklist: real vault, real sources

One sitting on the Mac, about 1–2 hours. It closes Phase 1's last item (setup on a copy of the real vault) and Phase 2's gate (10 real sources ingested; answers cite the right pages). Phase 3 doesn't start until both pass.

Work only in a **copy** of the vault. Nothing here touches the original.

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

- [ ] Run `/akasha:setup`. Check the dry run's folder survey matches your vault.
- [ ] Pick your personal folders (coursework, honours research, personal: your call). Note which.
- [ ] If the copy is in Google Drive or iCloud, check that setup warns and offers `--git-dir`. Note what you chose.
- [ ] After applying, confirm in Obsidian that none of your notes moved or changed, and that `inbox/`, `wiki/index.md`, `wiki/log.md` and `wiki/hot.md` exist.

## 2. Ingest 10 sources (Phase 2's gate)

Copy the sources into the vault's `inbox/` (in Finder or the terminal), then in Claude Code:

- [ ] Run `/akasha:ingest`. It captures them, lists what's pending, and asks which to do (3 per run by default).
- [ ] For each source, read the dry run before saying yes. Check:
  - the source page's summary is faithful and the quotes really are in the source
  - concept and entity pages are worth having: not too many, not too trivial
  - the second source on a shared topic **updates** the existing concept page rather than creating a duplicate
- [ ] Repeat `/akasha:ingest` until about 10 are done. Note roughly how long each source took and how many tokens or how much plan usage it seemed to use.
- [ ] In Obsidian, open `wiki/index.md` and `wiki/hot.md`, and follow a few links from concept pages back to sources.

## 3. Ask and save

- [ ] Ask 5 questions the vault **should** answer, for example "What did I save about X?" or "How do A and B relate?". Check that each answer cites the right pages and that the quotes support the claims.
- [ ] Ask 1 question the vault **can't** answer. It should say so, and label any general knowledge as not from the vault.
- [ ] Ask 1 question where two sources disagree, if you have one. It should flag it as contested.
- [ ] Run `/akasha:save` on the best answer, then open the question page in Obsidian.

## 4. Safety checks (Phase 1's gate: blocks on a changed page, reverts cleanly)

- [ ] **Changed page blocks apply.** Start `/akasha:ingest` on a source that will update an existing concept page. When the dry run asks "apply?", edit that concept page in Obsidian and save it, then say yes. Expected: `plan rejected … base_hash mismatch`, and your edit survives.
- [ ] **Undo refuses to discard your edit.** With that edit still in place, ask Claude to run `akashactl undo`. Expected: it refuses and names the page.
- [ ] **Undo reverts cleanly.** Revert your own edit (or commit it), then run `akashactl undo` twice. Expected: the last two operations disappear from `wiki/`, `index.md` and `log.md`. Re-ingest afterwards if you want them back.
- [ ] **Personal untouched.** Run `git status` in the vault. Expected: nothing changed in your personal folders. Every Akasha commit (`git log --oneline`) is tagged `akasha:`.

## 5. Log what happened

Paste this into a new session, or fill it into `devlog/YYYY-MM-DD.md`. Specifics beat impressions: exact error messages, page names, what you expected versus what happened.

```markdown
## Trial on real vault

- Vault size: N notes; personal folders chosen: ...; synced folder? Drive/iCloud/none; --git-dir used? yes/no
- Setup: worked / friction: ...
- Sources ingested: N (articles N, PDFs N, captions N, images N); time per source ~N min
- Ingest quality: summaries faithful? quotes real? concept pages useful or noisy? merges correct?
- Ask: N/5 answered with the right pages; unanswerable handled? contested flagged?
- Safety checks: base_hash block / undo refusal / undo revert / personal untouched: pass/fail each
- Confusing or annoying moments: ...
- Bugs (exact messages): ...
- Would I use this daily? What would stop me?
```

## Pass criteria

- **Phase 1 gate:** setup worked on the real vault copy, a changed page blocked apply, and undo reverted cleanly. Tick "Load with `claude --plugin-dir` and run setup on a copy of the real vault" in `docs/roadmap.md`.
- **Phase 2 gate:** about 10 real sources ingested, and the answers cite the right pages. Tick "Ingest 10 real sources" in `docs/roadmap.md`.
- If a check fails, it's a finding, not a failure of the trial: log it and fix it before Phase 3.
