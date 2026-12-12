# ADR-0011: Course summaries with provenance and incremental refresh

**Date:** 2026-12-02
**Status:** accepted

## Context

Phase 4 turns my own course notes into a summary and active-recall questions. The notes change through the term, so summaries go stale, and rebuilding everything on every change wastes tokens and churns pages I've already studied from. The design asked for `built_from` tracking, incremental refresh and stale detection, without saying how.

## Decision

- **Pages:** each course has `wiki/courses/<code>/summary.md` and `review.md`, both of type `course`, each with:
  - `notes`: the vault folder holding the course's notes; a new required field;
  - `built_from`: one entry per note used, written as `path#<first 12 hex of sha256>`.
- **`apply` enforces provenance.**
  - A course page must be named `summary.md` or `review.md`.
  - `notes` must be a real folder in the vault.
  - Every `built_from` entry must name an existing note inside that folder, with the hash of its **current** content.

  A page can't claim notes it didn't read, or an old version of a note.
- **`akashactl course-status [<code>] [--notes F] [--hashes] [--json]`** is read-only. It compares the notes on disk with `built_from` and reports each course as `missing`, `current` or `stale`, listing new, changed, removed and unchanged notes. `--hashes` prints the exact `built_from` values to use. Phase 5's lint uses the same function for stale-summary detection.
- **Incremental refresh by section markers.** Every topic section in both pages starts with `<!-- akasha:from <note path> -->`. `/akasha:course` rewrites only the sections for new and changed notes, deletes those for removed notes, and leaves the rest byte for byte.
- **Review questions are active recall.** Each one asks me to produce the idea (explain, compare, apply, work an example), with the answer hidden in a collapsed `> [!question]-` callout and a link back to the note.
- **No subagent.** The notes are my own writing, not untrusted captured content, so the main agent reads them directly. `personal/` stays read-only, and the course pages live in `wiki/`.
- `/akasha:course` is user-invoked; it handles at most 8 notes per run.

## Alternatives considered

- **Modification times for staleness.** Sync tools and git checkouts change mtimes without changing content. Content hashes don't lie.
- **One page per lecture.** More files, and it splits the review into fragments. Two pages per course, with marked sections, keep studying in one place and still refresh incrementally.
- **Rebuilding the whole course on any change.** Simpler, but it costs more tokens, and it rewrites questions I've already learned, so their wording shifts under me.

## Consequences

- **Section markers:** if I edit a generated course page by hand and move a marker, the next refresh may miss a section. Generated pages are Akasha's, so the expectation is to edit the notes and refresh, not edit the summary.
- **Notes edited mid-run:** an edit during a refresh makes the plan fail with "`built_from … has changed`". The fix is to re-read the note, which is the intended behaviour.
- **Real use still to come:** "Use it to prepare for one test" is a real-world item and stays open.
