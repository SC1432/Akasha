# Templates

Page shapes for `/akasha:ingest` (source, concept, entity) and `/akasha:project` (project): Claude fills the `{{placeholders}}`, removes sections that have nothing to say, and sends the result through `akashactl apply`, which checks it against `schema/note-types.toml`.

- Status rules: a concept or entity starts at `seed`; with two or more sources it becomes `developing`; when sources disagree, `contested`.
- `sources` lists source pages as quoted wikilinks (`"[[slug]]"`); every key point carries a verbatim quote from the raw file.
- Slugs are lowercase words joined by hyphens, and match the file name.
- Projects: the log is newest first, one line per entry (`- YYYY-MM-DD: what happened`). `next_action` is one concrete step. `last_touched` is the date of the latest log entry, and drives the 14-day stale flag in `wiki/now.md` and the session brief.
- Courses: `wiki/courses/<code>/summary.md` and `review.md`. Every topic section starts with `<!-- akasha:from <note path> -->` so a refresh can rewrite just the sections whose note changed. `built_from` lists the exact versions used (`path#hash12`, from `akashactl course-status <code> --hashes`); `apply` refuses stale or invented entries. Review questions ask the reader to produce the answer (not recognise it), with the answer hidden in a collapsed `> [!question]-` callout.
