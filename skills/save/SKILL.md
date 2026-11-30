---
name: save
description: Save the latest /akasha:ask answer as a question page in the Akasha wiki.
disable-model-invocation: true
argument-hint: "[short title]"
---

# Akasha save

Save the most recent `/akasha:ask` answer in this conversation as a question page. If there isn't one, say so and stop. Only `akashactl` writes to the vault.

1. **Path.** Use `wiki/questions/<slug>.md`. The slug comes from `$ARGUMENTS` if given, otherwise from the question: lowercase words joined by hyphens. If `akashactl search` or the folder shows a question page on the same topic, offer to update it instead (with its `base_hash` from `akashactl hash <path>`).
2. **Frontmatter.**
   - `type: question`; `title` is the question; `created`, `updated` and `asked` are today; `tags` relevant; `generated: true`.
   - `status` is `answered`, or `open` if the vault couldn't answer it or the evidence was thin.
   - `sources` lists the cited wiki pages as quoted wikilinks.
3. **Body.**
   - `# <question>`
   - `## Answer`: the answer as given, with its `[[links]]`
   - `## Evidence`: one bullet per cited page with what it contributed
   - `## Gaps`: thin or contested points, or what to capture next
4. **Dry run and confirm.** Build the plan `{"operation": "save", "log": "Saved question: <title>", "pages": [...]}`. Write it to a file **outside the vault** (for example in the system temp folder) and run `akashactl apply --dry-run <plan file>`, fixing any listed problems. Stdin through a quoted heredoc (`<<'PLAN'`) to `akashactl apply --dry-run -` also works where heredocs are allowed. Show the result and ask for an explicit yes.
5. **Apply.** Run the same command without `--dry-run`, and report the commit. `akashactl undo` reverts it.
