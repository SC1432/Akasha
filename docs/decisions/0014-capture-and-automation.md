# ADR-0014: Phone capture, fetchers and deterministic scheduled digests

**Date:** 2026-12-02
**Status:** accepted

## Context

Phase 7 closes the original problem: saving from the phone must be one tap, and saved things must come back without effort. Cheneral decided on 2026-12-02:
- **Host:** Mac only, with launchd.
- **Scheduled jobs:** deterministic only, so no `claude -p` and no API key.

The planning notes already settled on a private Telegram bot, `yt-dlp` for YouTube and Instagram, a screenshot fallback, and a throwaway Instagram account. Vault sync (Drive, iCloud, git) remains open.

## Decision

- **`akashactl drop`** is the only way into `inbox/` for automation. It creates files only, never overwrites, sanitises names, caps size at 50 MB, and refuses a symlinked inbox. Nothing is committed until capture, so the single-writer rule holds.
- **`akashactl fetch`** turns links with `fetch: pending` into text in `inbox/`, then captures it.
  - **YouTube:** caption track via `yt-dlp -J --skip-download` (manual captions, then automatic), with rolling captions de-duplicated.
  - **Instagram:** the post's caption via `yt-dlp -J` with a throwaway account's cookies; an optional Whisper transcript of the audio when there's no caption.
  - **Other pages:** `trafilatura` if installed, else a stdlib HTML extractor that drops scripts and navigation and keeps code lines.
  - **Walls count as failures.** Bot checks and login walls ("Client Challenge", "Just a moment…", "verify you are human") are failed fetches. PyPI served one of these during a live test, and it would otherwise have been captured as content.
  - **Provenance.** Each fetched file starts with `<!-- akasha-origin: URL link=HASH -->`. Capture records the origin and marks the link `fetch: done`, and `waiting_hashes` stops counting that link as waiting.
  - **Comments.** A comment sent with a link is stored in the `.url` file (`[Akasha] Note=`) and carried into the fetched text, rather than becoming a separate, unreadable source.
- **`akashactl bot`** is a stdlib Telegram long-polling bot.
  - **Setup:** `token` reads the token from stdin into `~/.config/akasha/config.json` (mode 600, refused if readable by others; outside the vault, which may be synced). `pair` pairs one chat with a 6-digit one-time code.
  - **Messages:** `run` answers only the paired chat, saves links, photos, files and text, captures them, fetches new links immediately, and asks for a screenshot when a fetch fails. `/status` returns the brief and `/digest` this week's digest. The update offset is saved before handling, so a message that crashes the handler is never replayed forever.
- **`akashactl digest morning|weekly [--send]`** is deterministic and never writes to the vault.
  - **Morning:** active projects with next actions, the queues, and one review question.
  - **Weekly:** the week's operations; five pages not updated in 14 or more days, resurfaced by a seeded rotation that gives 90-day-old pages two chances; quiet projects; three review questions; the queues.

  Review answers go in Telegram spoilers, so the digest doubles as active recall. Choices are seeded by day or ISO week, so a rerun is identical.
- **`akashactl schedule print|install|uninstall`** generates launchd agents: the bot (KeepAlive), morning at 07:40, weekly on Sunday at 18:10. They use the installing Python (3.11+; launchd's `python3` is macOS's 3.9), run with `-I`, and set a PATH that includes Homebrew for `yt-dlp`. `print` is the dry run. `install` refuses on anything but macOS.

## Alternatives considered

- **Scheduled `claude -p` jobs, including nightly auto-ingest.** These would cost plan usage. Auto-ingest would also break "no writes without a dry run", and Cheneral chose deterministic jobs.
- **Writing digests into the vault as pages.** That's a write without a dry run, and it clutters the wiki; Telegram is where they're read.
- **A third-party Telegram library.** Akasha stays standard-library only; the Bot API needs only `getUpdates`, `sendMessage` and `getFile`.
- **Storing the token in `akasha.json`.** The vault may be synced to Google Drive or iCloud, and secrets don't belong there.

## Consequences

- **The Mac must be awake.** Telegram holds messages for about 24 hours, so a long sleep can lose captures. The Phase 7 host decision can revisit this.
- **Reinstall after updates.** Updating the plugin changes its install path, so `akashactl schedule install` must be re-run; it says so.
- **Live verification so far:**
  - **Verified in the container:**
    - a real web fetch through the proxy (PyPI);
    - a real bot-check page caught by the wall check;
    - real `yt-dlp` 2026.11.23 has all the flags used;
    - the full phone-to-wiki path, with the Telegram API and `yt-dlp` faked, ingested by a real headless Claude.
  - **Not verified:** real Telegram, YouTube and Instagram (not reachable from the container), Whisper, and launchd (no macOS). Those are first checked on the Mac (`docs/phone-capture.md`).
