# ADR-0021: The Canvas map shows topics, not note types

**Date:** 2026-12-07
**Status:** accepted (replaces the map layout in ADR-0015)

## Context

In the trial, Cheneral compared `wiki/map.canvas` with claude-obsidian's hand-made "Wiki Map" canvas (about a dozen key pages around a centre card, labelled arrows) and found Akasha's too clustered to learn anything from. ADR-0015's map put every wiki page in a grid inside one group per note type and drew an arrow for every link. With dozens of sources each linking to several concepts, that is a tangle, and grouping by type says nothing about what the knowledge is about.

## Decision

`akashactl graph map` now draws a topic map:
- **Cards:** generated concept and entity pages only, as text cards (`[[page|Title]]`, sources and status). Sources, questions, courses and the user's own notes are left out of the picture; the title card gives the counts.
- **Topics:** pages are grouped by deterministic label propagation over direct links (weight 3) and shared sources (1 per shared source). Unlike connected components, one broad source citing many pages doesn't merge everything into one blob.
- **Layout:** each topic is a group named after its hub (most sources plus links), drawn large in the middle with the others in rings around it (6, then 12; further pages listed in a card). Topics of up to three pages sit in a row. Pages in no topic share one "Not linked to a topic yet" group. Groups are packed in rows.
- **Arrows:** only direct links between drawn pages, one per pair (both ends when the link runs both ways), labelled with the page's own note from a bullet like `- [[groynes]]: walls that trap sediment` (up to 40 characters). In topics of more than 8 pages, each card keeps only its 2 strongest links.
- Still deterministic, still one commit, still flagged by lint when stale.

Checked by rendering a 35-page demo wiki (4 topics, random links) to an image: separate topic boxes with readable hubs; the 14-page topic is still busy with random links, which real "Related" links should be less than.

## Readable labels at any zoom (same day)

Cheneral found the arrow labels unreadable unless zoomed far in. JSON Canvas has no label size, so the fix lives in Obsidian: `akashactl graph obsidian` now also writes `.obsidian/snippets/akasha-canvas.css` and adds it to `enabledCssSnippets` in `.obsidian/appearance.json` (merged, backed up once). Obsidian 1.15.1's `app.css` (read from the release archive) sizes `.canvas-path-label` as `--font-ui-large × --zoom-multiplier`, with `--zoom-multiplier = sqrt(1/zoom)`, so labels shrink with sqrt(zoom). The snippet multiplies by it twice, cancelling the zoom, and does the same for `.canvas-group-label`. Measured in Chromium with Obsidian's own rules: from 2× to 0.1× zoom, default labels go from 127 to 28 px tall; with the snippet they stay 70.5 px, and topic names stay 32 px. It uses `--font-ui-medium` (15 px), a bit smaller than Obsidian's default, so labels crowd less when zoomed out. Card text still scales with zoom (Obsidian hides card content when far out); the snippet doesn't change cards.

**Result on the Mac (2026-12-12):** in Cheneral's Obsidian the labels still didn't scale properly; the map stayed unreadable. Not investigated further: the map is a minor feature, so it is parked as a known issue and the trial skips it. Graph view is the way to look at the wiki for now. The snippet stays in place (it's harmless). If the map comes back, the likely causes to check first are a different Obsidian version's canvas CSS, or the snippet not being enabled after `graph obsidian`.

## Alternatives considered

- **Keep the type grid and hide sources:** fewer arrows, but still no sense of topic.
- **Force-directed layout:** looks organic but changes with every page added, so the map would move around between runs and diffs would be noise.
- **Hand-curated canvas like claude-obsidian's:** that screenshot is drawn by hand; Akasha's map must regenerate from the wiki.

## Consequences

- The map answers "what topics does my wiki cover, and what is central in each".
- Obsidian's own Graph view is unchanged; with sources shown it stays dense. Its filter can hide them (`-path:"wiki/sources/"`).
- Edge labels depend on concept pages' "Related" bullets having a note after the link, which the concept template already asks for.
