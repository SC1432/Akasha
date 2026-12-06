# ADR-0019: Move finished inbox files to ingested/

**Date:** 2026-12-06
**Status:** accepted

## Context

Capture copied inbox files into `.raw/` and left the originals where they were, by design ("the inbox is never modified"). Ingestion was tracked only in `.raw/manifest.json` and by source pages citing a raw hash, so after the trial's first ingest Cheneral's `inbox/` still held every file and gave no sign of what was done. Cheneral asked for ingested files to move to a separate folder so the inbox holds only what's left.

## Decision

- **`scripts/lib/tidy.py`** moves an inbox file to `ingested/<same subpath>` when its SHA-256 is in the manifest and no longer waiting (`pages.waiting_hashes`): a source page cites it, it was replaced by a readable export, or it's a link whose text was fetched. Exact duplicates of a finished file move too.
- **It runs automatically** after `capture` (which every `/akasha:ingest` starts with), after each applied ingest plan, and after `undo`. If an undo makes a source waiting again, its file moves back to `inbox/`. `capture --dry-run` shows the moves it would make.
- **Nothing is deleted.** `.raw/` already has an identical copy; `ingested/` keeps the original name. A name clash gets ` (2)`. Subfolders a move empties are removed.
- **Outside git.** `inbox/` is gitignored by setup, and `ingested/` gets its own `.gitignore` containing `*`, so existing vaults need no change to the root `.gitignore`. Moves aren't commits; the tidy after `undo` keeps the two in step instead.
- **Refusals:** an existing `ingested/` folder that isn't Akasha's (no `.gitignore` of `*`), or `ingested` listed as a personal folder. Then the file stays put and a note is printed; the ingest itself still succeeds.

## Alternatives considered

- **Delete the inbox copy after capture:** `.raw/` has the bytes, but the original name and folder would be gone from view, and deleting user files is the kind of step Cheneral wants warned about.
- **Move at capture time (to "captured"):** the inbox would empty before ingesting, hiding what's still to do. The request was about ingestion.
- **`inbox/ingested/` or a hidden folder:** a subfolder still sits inside the inbox, and Obsidian hides dot-folders, so the files would seem to vanish.
- **Record moves in git:** would put every original into git history, against the 5 MB raw limit's intent (ADR-0006).

## Consequences

- The inbox shows only unfinished work; `ingested/` is an ordinary folder you can browse or empty yourself (Akasha never needs it again).
- Markdown files in `ingested/` show up in Obsidian search and the graph. Add `ingested/` under Obsidian's Settings → Files and links → Excluded files to hide them.
- The bot's `drop` and capture still only write into `inbox/`; `.raw/` stays create-only.
