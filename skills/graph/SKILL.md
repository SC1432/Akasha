---
name: graph
description: Show the Akasha wiki as a graph (hubs, clusters, isolated pages), colour Obsidian's Graph view, and draw a Canvas map.
disable-model-invocation: true
argument-hint: "[stats | obsidian | map]"
---

# Akasha graph

Work from the vault root. Obsidian already draws a graph of every `[[link]]`. This skill explains the shape of the wiki, and sets Obsidian up to show it well.

1. **Read the shape.** Run `akashactl graph stats` and explain it in plain words:
   - **Hubs:** pages many others link to. Usually the core concepts; worth keeping strong.
   - **Clusters:** linked groups of pages. A wiki split into many small clusters means sources aren't being connected to shared concepts. Suggest the concept pages that could join them, using `akashactl search`.
   - **Isolated pages:** no links in or out. Suggest where each belongs; `/akasha:lint` can propose the links as a plan.
2. **Colour Obsidian's Graph view** (if `$ARGUMENTS` is `obsidian`, or the user agrees).
   - Run `akashactl graph obsidian --dry-run` and show what changes. It gives one colour per note type, grey for the user's personal notes, and hides `index`, `log`, `hot` and `now`, which link to everything. It also adds and turns on a CSS snippet (`.obsidian/snippets/akasha-canvas.css`) meant to keep the map's arrow labels and topic names readable when zoomed out. It merges: the user's own colour groups and settings stay, a backup is made the first time, and a search filter the user already set is left alone.
   - Ask for an explicit yes, then run it without `--dry-run`. Tell the user to close and reopen Graph view (or reload Obsidian), because Obsidian overwrites the file from memory when it closes.
3. **Draw a map** (if `$ARGUMENTS` is `map`, or the user agrees).
   - Run `akashactl graph map --dry-run` and say how many pages, topic groups and links it will show.
   - After an explicit yes, run it without `--dry-run`. It writes `wiki/map.canvas` as one commit; `akashactl undo` removes it. The map shows concepts and entities only, one box per topic (pages that share sources or link to each other), with the most-cited page large in the middle and labelled arrows where pages link. Busy topics show each page's two strongest links; pages with no topic yet are grouped together. Sources and questions are left out: they're what makes Obsidian's own graph a tangle.
   - If the user finds the arrow labels or topic names too small: this is a known issue (the snippet from step 2 doesn't fix it in every Obsidian). Say so, and suggest Obsidian's Graph view instead.
   - The map doesn't update itself. `akashactl lint` says when it's out of date, and the user can rerun `akashactl graph map`.

The legend for both views: sources blue, concepts green, entities orange, questions purple, courses red, projects yellow, the user's own notes grey.
