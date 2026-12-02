# ADR-0013: Packaging, versioning and license

**Date:** 2026-12-02
**Status:** accepted

## Context

Phase 6 makes Akasha installable with one command from GitHub. The repo is private; the plugin lives at the repo root next to its docs. Cheneral chose the MIT license on 2026-12-02.

## Decision

- **Marketplace in the same repo.** `.claude-plugin/marketplace.json` names the marketplace `akasha` (owner Cheneral) and lists one plugin, `akasha`, with `"source": "./"`. Install with `claude plugin marketplace add SC1432/Akasha`, then `claude plugin install akasha@akasha`.
- **The version lives only in `plugin.json`** (now `0.1.0`, mirrored in `pyproject.toml`; a test checks they match). A pinned version keeps installs on the cached copy until it changes, so updates are deliberate: bump the version, merge, then `claude plugin update akasha@akasha`. The marketplace entry has no `version`, because setting both makes `validate` warn and `plugin.json` wins anyway.
- **MIT `LICENSE`**, plus `"license": "MIT"` in `plugin.json`. The README credits claude-obsidian (MIT) for the pattern.
- **The whole repo installs as-is** (docs, devlog, tests included). The installed copy ignores `CLAUDE.md`, which is the one intended `validate` warning.
- **Version tags wait for the merge.** A `v0.1.0` tag is made on `main` after the development branch is merged, not on the branch.
- **No icon for now.** One is only needed for a submission to the plugin directory, which isn't planned.

## Alternatives considered

- **No `version`, so every commit is an update.** Simpler, but a half-finished push would reach the Mac on the next update. Pinning matches the dry-run-first habit.
- **A separate marketplace repo.** Unnecessary for one plugin; one repo keeps code, docs and install together.

## Consequences

- Every release needs a version bump. Forgetting it means `claude plugin update` does nothing.
- A private repo needs git credentials on each machine (`gh auth login`). Claude Code disables git prompts, so a missing credential fails instead of asking.
