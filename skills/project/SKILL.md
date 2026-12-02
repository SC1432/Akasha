---
name: project
description: Track the user's projects in the Akasha vault (new, update, pause, close, list) through a dry-run plan.
argument-hint: "new <name> | update <slug> <what I did> | pause <slug> | close <slug> | list"
---

# Akasha project

Work from the vault root (the folder with `akasha.json`). Only `akashactl` writes to the vault: never edit vault files yourself. The page shape is `${CLAUDE_PLUGIN_ROOT}/templates/project.md`; pages live at `wiki/projects/<slug>.md`. Today's date comes from the system clock (`date +%F`).

Read `$ARGUMENTS`. If the user just described progress in plain words ("finished the parser for Akasha"), treat it as `update`. To find the project, run `akashactl projects` and match the name; ask if it's ambiguous.

## Subcommands

- **`list`**: run `akashactl projects` (`--all` includes done projects). Show it as a short list, stale ones flagged. No writes.
- **`new <name>`**: ask for anything missing: one or two sentences on what the project is and what "done" means, the first next action, and tags. Create `wiki/projects/<slug>.md` from the template, with `status: active`, `last_touched` today, and a first log line (`- <today>: Started.` or what the user said). Drop the `## Links` section if there's nothing to link yet.
- **`update <slug> <what I did>`**:
  1. Read the page and get `base_hash` with `akashactl hash <path>`.
  2. Add `- <today>: <what I did>` as the **first** line under `## Log`, keeping the user's words, lightly tidied.
  3. Set `last_touched` and `updated` to today.
  4. If the user gave a new next action, set `next_action`. If not, ask whether the current one still stands, and suggest one based on the update.
  5. If the project was `paused`, ask whether it's active again.
- **`pause <slug>` / `close <slug>`**: set `status` to `paused` or `done`, and add a log line with the reason if the user gave one. Closing keeps the page; it just leaves `wiki/now.md` and the brief.

## Plan, dry run, confirm, apply

Build `{"operation": "project", "log": "<Project>: <short summary>", "pages": [...]}`, with one page per plan unless the user asked for more.

Write the plan JSON to a file **outside the vault** (for example in the system temp folder) and run `akashactl apply --dry-run <plan file>`. If it prints `plan rejected`, fix every listed problem and dry run again.

Updates are daily and small, so show only what changes: the new log line, `next_action`, `status`. Then ask "apply?". Only on an explicit yes, run the same command without `--dry-run`. Report the commit, and the project's place in `wiki/now.md` (for example "Akasha: active, next: …"). `akashactl undo` reverts it.
