# Templates

Page shapes for `/akasha:ingest`: Claude fills the `{{placeholders}}`, removes sections that have nothing to say, and sends the result through `akashactl apply`, which checks it against `schema/note-types.toml`.

- Status rules: a concept or entity starts at `seed`; with two or more sources it becomes `developing`; when sources disagree, `contested`.
- `sources` lists source pages as quoted wikilinks (`"[[slug]]"`); every key point carries a verbatim quote from the raw file.
- Slugs are lowercase words joined by hyphens, and match the file name.
