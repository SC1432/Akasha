# ADR-0015: Wiki graph: stats, Obsidian Graph view preset and Canvas map

**Date:** 2026-12-02
**Status:** accepted

## Context

Cheneral asked whether Akasha has a graph view like claude-obsidian's, and to build one if not. claude-obsidian has no graph code of its own. It relies on Obsidian's built-in Graph view, ships a static `.obsidian/graph.json` that only filters to `wiki/` (no colours), and has a hand-driven Canvas skill. Akasha's pages are ordinary `[[wikilinks]]`, so Obsidian's Graph view already showed them. What was missing was a way to read the graph's shape, a preset that makes the view legible, and a map.

## Decision

- **Reuse Obsidian's Graph view** rather than building a renderer. `akashactl graph obsidian [--dry-run]` merges a preset into `.obsidian/graph.json`:
  - one colour group per note type (sources blue, concepts green, entities orange, questions purple, courses red, projects yellow), plus personal folders in grey;
  - a search filter hiding `index`, `log`, `hot` and `now`, which link to everything and would sit at the centre of the graph.

  It **merges, never overwrites**:
  - the user's own colour groups stay, after Akasha's;
  - an existing search filter is kept, with a hint for how to add Akasha's;
  - all other settings stay;
  - a `graph.json.akasha-backup` is made the first time;
  - a symlinked `.obsidian` is refused.

  `.obsidian` isn't committed (it's Obsidian's config, not wiki content), so there's no undo commit; the backup covers it.
- **`akashactl graph stats [--json]`** (read-only): pages by type, links between wiki pages, hubs (most inbound links), clusters (connected components) with the largest cluster's share, and isolated pages. Links resolve the way Obsidian resolves them: full path, trailing path or file name, ignoring case. Same-page `[[#heading]]` links and system pages are ignored.
- **`akashactl graph map [--dry-run]`** writes `wiki/map.canvas` (JSON Canvas 1.0): one coloured group per note type plus "Your pages", file nodes in a grid, and an arrow per link. Output is deterministic, so a rerun with no changes makes no commit. It's one commit with `Akasha-Operation: graph`, so `undo` removes it. It isn't regenerated on every apply, which would create large diffs; `lint` reports `map-stale` instead.
- **`/akasha:graph`** (user-invoked) explains the shape, suggests links for isolated pages and stray clusters, and applies the preset or the map after a dry run and an explicit yes.

## Alternatives considered

- **A custom HTML/D3 graph.** It duplicates what Obsidian already does well, and needs a third-party script.
- **Regenerating `map.canvas` on every apply.** Always current, but every ingest would also rewrite a large JSON file.
- **Replacing `graph.json` wholesale, as claude-obsidian's template does.** That would lose the user's own Graph view settings.

## Consequences

- Obsidian keeps Graph view settings in memory and writes them back when it closes. The preset only sticks if Graph view is closed and reopened (or Obsidian reloaded) after writing; the command says so.
- The Canvas map gets crowded past a few hundred pages, with many arrows. `graph stats` and Obsidian's Graph view scale better; the map is for small and medium wikis or for one moment in time.
