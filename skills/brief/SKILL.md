---
name: brief
description: Show the Akasha session brief (active projects, next actions, waiting sources, recent work); read-only.
---

# Akasha brief

Run `akashactl brief` from the vault root and show its output. This skill never writes.

Then add at most three short suggestions drawn from the brief itself, for example:
- the stalest active project and its next action;
- "N sources waiting: /akasha:ingest";
- an interrupted-write warning: tell the user to run `akashactl recover --dry-run` first.

If the user wants detail on projects, run `akashactl projects`. For what they've been reading lately, read `wiki/hot.md`.

The same brief is injected automatically at the start of every Claude Code session opened in the vault (the plugin's SessionStart hook). This skill shows it on demand.
