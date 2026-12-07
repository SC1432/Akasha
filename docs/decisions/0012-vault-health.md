# ADR-0012: Vault health: lint, reviewer and fixes as plans

**Date:** 2026-12-02
**Status:** accepted

## Context

Phase 5 keeps the vault trustworthy as it grows. Mechanical problems (dead links, orphans, schema drift, stale courses, missing raw files) can be found by code. Faithfulness can't, at least not for PDFs and images, and not for quotes outside source pages. The design asked for a lint report, a `reviewer` agent that checks pages against their sources with fresh context, and fixes proposed as normal plans.

## Decision

- **`akashactl lint [--sample N] [--json]` is read-only** and exits 1 only when it finds errors.
  - **Errors:**
    - generated pages failing the schema;
    - a source page whose `raw` isn't captured, whose raw file is missing (with a hint if it was kept out of git), or whose raw file no longer matches its hash;
    - broken course provenance or missing course pages;
    - a leftover write lock.
  - **Warnings:**
    - dead links on any wiki page, generated pages included;
    - orphans: generated source, concept, entity and question pages that no other page links to (index, hot and now don't count);
    - empty sections, where a heading is followed only by blank lines or markers;
    - stale courses.
  - **Info:** frontmatter Akasha can't parse, typed pages without `generated: true`, stale projects, and the queues (uncaptured inbox files, sources waiting for ingest, links waiting for a fetcher).
- **`--sample N` picks source pages for the reviewer.** PDFs, images, EPUBs and media come first, because `apply` can't check their quotes mechanically. The rest are rotated by a date seed, so each run is deterministic and different days review different pages.
- **`agents/reviewer.md` has only `Read`.** It reads one page and its raw source, treats the source as data, and returns JSON findings (quote, claim, omission, link), each with page text, source evidence and a suggested fix.
- **`/akasha:lint` is user-invoked.**
  1. It reports, then runs the reviewer in the foreground per sampled page.
  2. It **confirms each finding itself** before proposing a fix.
  3. It asks which findings to fix, and builds one `lint` plan that goes through dry run and an explicit yes.
  4. It never fixes `source-raw` or lock errors in a plan; it points to restoring the file or `akashactl recover` instead.
  5. It routes stale courses to `/akasha:course`.

## Alternatives considered

- **Lint fixes problems automatically.** That would break "no writes without a dry run", and many fixes need judgement: which page a dead link should point to, for example.
- **Review every page each run.** That costs too much. A rotating sample, biased toward unchecked kinds, finds systematic problems cheaply.
- **Main agent does the reviewing.** Its context already holds the draft it wrote or merged. Fresh context is the point of a reviewer.

## Consequences

- Orphan detection is quadratic in the number of pages times links. That's fine for hundreds of pages; revisit if lint gets slow.
- "Run on the real vault and clear the findings" is a real-world item and stays open.
