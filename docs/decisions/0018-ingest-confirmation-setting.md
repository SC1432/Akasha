# ADR-0018: Optional confirmation for ingest

**Date:** 2026-12-06
**Status:** accepted (amends decision 4 in `docs/context.md` and the v1 non-goal "writes without a dry run")

## Context

Every `/akasha:ingest` plan was dry-run, shown, and applied only after the user said yes. In the trial Cheneral found the wait slow: the dry run looked like an extra step. It does two jobs. The validation pass (paths, schema, `base_hash`, links, verbatim quotes) is fast and catches bad plans before they're written. The pause for a yes is the human check on what the models wrote, which matters while output quality is unknown but costs time on every source once it's trusted. Each ingest is one git commit, and `akashactl undo` reverts it cleanly.

## Decision

- **New vault setting `ingest_confirm`** in `akasha.json`: `"always"` (default; setup writes it), `"updates"` or `"never"`. A missing key means `"always"`; any other value makes `open_vault` refuse the vault.
- **The dry run always runs.** `akashactl apply --dry-run` ends with `confirm: yes|no (<reason>)`, decided by `apply.needs_confirmation()`:
  - `always`: yes;
  - `updates`: yes only when the plan updates an existing page, because merges into existing pages are where mistakes are likeliest and an undo there is easiest to miss;
  - `never`: no.
  - Only `ingest` plans follow the setting; every other operation (save, project, course, lint, graph) always says yes.
- **The ingest skill follows that line.** On `confirm: no` it applies right away and reports one line per source with the commit. A rejected dry run is never applied, in any mode.
- The decision is made by `akashactl`, not by the skill reading `akasha.json`, so the rule is deterministic and tested.

## Alternatives considered

- **Drop the dry run entirely:** loses validation-before-write, and failed plans would surface as errors after a partial run. The dry run costs seconds; the wait is what's slow.
- **A command-line flag per run (`/akasha:ingest --yes`):** easy to forget, and the right default depends on how far the user trusts the output, which changes slowly. A vault setting fits better; a flag could be added later.
- **Batch approval (one yes for all sources in a run):** still a wait, and makes one bad source hold up the others. Could still be added on top.

## Consequences

- During the trial the default stays `"always"`, since the checklist relies on reading each dry run. After about 10 good sources, `"updates"` is the suggested setting.
- With `"never"`, quality problems are found by reading pages afterwards, by `/akasha:lint`'s reviewer sample, or not at all. Undo stays one command per operation.
- To change the setting, edit `akasha.json` (`"ingest_confirm": "updates"`) and commit it in the vault.
