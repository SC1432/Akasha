---
name: undo
description: Take back the last Akasha operation (or the last N), showing a dry run before each.
disable-model-invocation: true
argument-hint: "[how many, default 1]"
---

# Akasha undo

Work from the vault root (the folder with `akasha.json`). Only `akashactl` writes to the vault: never edit files or run git yourself to undo something.

`$ARGUMENTS` may be a count; with none, undo one operation. Each undo is its own step, because the next one can only be previewed after the previous is done. For each step:

1. Run `akashactl undo --dry-run` and show what it would undo: the operation (for example `ingest: Ingested Topic 18`), and the files it would restore or delete.
2. Ask: undo this? Only on an explicit yes, run `akashactl undo`. Report the commit it made, and any `moved back to the inbox` lines: those sources are waiting again.
3. If it refuses, show its message and stop. The usual cause is a page the user edited after that operation; undoing would lose the edit. Offer the user's choices: keep the edit and skip the undo, or revert the edit in Obsidian (or commit it) and run `/akasha:undo` again. Never discard their edit for them.

Undo works newest first, one Akasha operation (one commit) at a time. Running it again steps further back. To redo an undone ingest, run `/akasha:ingest` again.

Afterwards, remind the user that `akashactl pending` shows any sources waiting again.
