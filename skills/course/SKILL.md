---
name: course
description: Build or refresh an Akasha course summary and active-recall review from the user's course notes.
disable-model-invocation: true
argument-hint: "<course-code> [notes folder]"
---

# Akasha course

Build or refresh `wiki/courses/<code>/summary.md` and `review.md` from the user's own notes for one course. Work from the vault root. The notes are the user's writing: read them, never edit them. Only `akashactl` writes to the vault. Templates: `${CLAUDE_PLUGIN_ROOT}/templates/course-summary.md` and `course-review.md`.

## 1. What needs doing

`$ARGUMENTS` is `<code> [notes folder]`. The code is lowercase letters and digits, like `comp4800`; the display name is like "COMP 4800".

Run `akashactl course-status <code> --hashes`, adding `--notes <folder>` the first time. If no folder is known, list the vault's top-level folders and ask which holds this course's notes.

- **missing:** build both pages from every note listed.
- **stale:** rebuild only the sections for `new` and `changed` notes, and delete the sections for `removed` notes. Keep every section whose note is `unchanged`, byte for byte.
- **current:** say so and stop, unless the user asked for a rebuild.

## 2. Read and write

1. **Read** each note you need (new and changed, or all of them on a first build). For a big course, do at most 8 notes per run and say what's left.
2. **Summary sections.** One `## <topic>` per note, starting with `<!-- akasha:from <note path> -->`. Give three to eight bullets of what matters for an exam, in plain words, ending with a link back to the note. Keep the note's own terms and examples, add nothing the note doesn't support, and mark any gap you notice as a question rather than filling it in.
3. **Review sections.** Same topics and markers. Write three to six questions per note that make the reader **produce** the idea: explain, compare, apply, or work an example. Avoid yes/no and recognition questions. Each question is a collapsed callout, `> [!question]- <question>`, with a short answer inside, then a link to the note. If the note says what the exam will ask, include that question.
4. **Concepts.** Run `akashactl concepts` once and match the course's main ideas against it by meaning (a synonym or plural is the same page).
   - **Existing generated concept page:** update it, with its `base_hash` from `akashactl hash`: add the summary page to `sources` and a bullet under "What the sources say", and rewrite the opening and "In depth" to fold in what the notes add, citing `[[wiki/courses/<code>/summary]]`. Keep every existing source bullet and quote.
   - **No page yet:** only for an idea the notes explain (a definition plus a specific claim, step or example); narrow details go into a broader page. Create it from `${CLAUDE_PLUGIN_ROOT}/templates/concept.md`, with `sources` set to `"[[wiki/courses/<code>/summary]]"`.

   Link concepts from the summary bullets.
5. **Frontmatter.** `built_from` lists every note the page now covers, using the exact values printed by `--hashes`. Entries for unchanged notes stay; changed ones get their new value; removed ones are dropped. `notes` is the folder. `status: current`; `updated` is today.

## 3. Plan, dry run, confirm, apply

Build one plan: `{"operation": "course", "log": "<COURSE>: built/refreshed from N notes", "pages": [...]}`. Updates to existing pages need `base_hash` (`akashactl hash <path>`).

Write it to a file **outside the vault** and run `akashactl apply --dry-run --diff <plan file>`. On `plan rejected`, fix every problem. A `built_from … has changed` error means a note was edited mid-run: re-read it and use the new hash.

Show the summary and, on a refresh, the diffs (only the rewritten sections should change). Ask for an explicit yes. Then run the same command without `--dry-run`, report the commit, and run `akashactl course-status <code>`, which should now say `current`.

Tell the user how to study: open `review.md` in Obsidian, answer each question before expanding it, and note the ones they missed.
