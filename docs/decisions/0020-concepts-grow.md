# ADR-0020: Fewer, fuller concept pages that grow with each source

**Date:** 2026-12-07
**Status:** accepted

## Context

After the trial's first ingests, Cheneral found most concept pages small, and wanted Akasha to keep building on a concept when later sources cover it. Three things kept pages thin:
- **Matching:** ingest found existing pages only through `akashactl search` on the reader's candidate name. A synonym ("littoral drift" for "longshore drift") made a new page.
- **Creation:** the reader returned a one-phrase `why` per concept and no sense of how much the source said, so ingest made a page for nearly every candidate (2 slides → 5 concepts).
- **Updates:** the rule was "add a bullet, never delete existing content", so a second source only appended a line; the explanation at the top never improved.

## Decision

- **`akashactl concepts`** (read-only, `--json`): every concept and entity page with its aliases, source count, word count, and a `thin` flag. Ingest runs it once per run and matches candidates by meaning against it, adding new names to `aliases`.
- **Reader output:** each concept and entity now has `depth` (`explains` or `mentions`), `says` (two to five specific sentences of what the source tells you about it) and an optional `quote`, replacing `why`. The reader prefers the broader idea and folds narrow details into it.
- **Creation rule:** a new page only for an `explains` candidate with enough to say (a definition plus a specific claim, step or example); narrow ideas go into an existing broader page; `mentions` get no page. About two or three concepts per source is typical.
- **Growth rule:** the concept template has an "In depth" section, one explanation drawn from every source with `[[source]]` citations. Each update rewrites the opening and "In depth" to fold the new source in, and adds its bullet and quote under "What the sources say". Rewording is allowed; source bullets, quotes and citations are never removed. This replaces "never delete existing content".
- **Lint:** `thin-page` (info: one source, under 120 words) and `similar-pages` (warning: two pages of the same type sharing a name once word order, plurals and small words are ignored). The lint skill merges look-alikes into the page with more sources; deleting the leftover is manual, since plans can't delete pages.

## Alternatives considered

- **Keep append-only updates:** safest, but pages become lists of bullets with a stale one-line definition, which is the problem reported.
- **Embedding similarity for matching:** a v1 non-goal; the listing plus Claude's judgement covers synonyms at this vault size.
- **A page-delete action for merges:** needed eventually for lint merges; left out to keep this change small and because deletion needs its own safety rules.

## Consequences

- Verified live (Sonnet + Haiku, `ingest_confirm: never`): a lecture note made 2 concepts (`longshore-drift`, `groynes`); a field-trip note calling it "littoral drift" updated both instead of duplicating, added the alias, rewrote "In depth" to combine both sources with citations, and created one new page (`spit-formation`). Longshore drift went from 123 to 228 words. Costs $0.19 and $0.30.
- Updates now rewrite text, so their dry-run diffs are larger; `ingest_confirm: updates` still asks before every one.
- A rewrite could drop a nuance from earlier sources. The per-source bullets and quotes stay as the record, and the reviewer (`/akasha:lint`) can check the explanation against them.
