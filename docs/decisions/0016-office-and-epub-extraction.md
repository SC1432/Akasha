# ADR-0016: Readable text for slides, documents and EPUBs

**Date:** 2026-12-06
**Status:** accepted

## Context

In the real-vault trial, `/akasha:ingest` hit three lecture decks (`CH04.pptx`, two `.ppt`), and `source-reader` couldn't read any of them: Claude's Read tool opens text, PDFs and images, not Office files. Course slides are a main source for Cheneral, so this blocks Phase 2 and Phase 4 in real use. Cheneral asked that extraction happen automatically during ingest, and whether users must install LibreOffice.

## Decision

- **`.pptx`, `.docx` and `.epub` are read with the standard library.**
  - **Slides:** text and speaker notes, slide by slide.
  - **Documents:** paragraphs, with headings marked.
  - **EPUBs:** chapters in spine order, using the web extractor.

  The text goes into a derived file next to the raw one (`.raw/<hash>.<ext>.txt`), create-only. Its path is recorded in the manifest entry as `text`.
- **Older formats are optional.** `.ppt`, `.doc`, `.xls`, `.rtf`, `.odp`, `.odt`, `.key` and `.pages` are converted to PDF with LibreOffice when it's installed; Read opens PDFs. Without it, the file is reported with how to export it (PowerPoint, Keynote, Word or Pages, then "Export as PDF"). **LibreOffice is not a requirement.**
- **Extraction runs automatically inside `akashactl capture`,** for new files and for earlier captures without a readable copy, as its own commit (`Akasha-Operation: extract`). The ingest skill runs `capture` on every ingest, even when nothing is new. `akashactl extract` still exists for running it by hand.
- **Ingest uses the readable copy.** `source-reader` reads the entry's `text` path. `apply`'s verbatim-quote check now also runs against `.txt` copies, so slides and documents get the same guarantee as articles. PDF conversions aren't quote-checked; the reviewer covers them.
- **Agents in the foreground.** The ingest and lint skills now say `run_in_background: false` for `source-reader` and the reviewer. In the trial, Claude Code backgrounded the reader despite "foreground", and background agents lose most of their tools.
- **`bin/akashactl` uses `${0%/*}`** instead of `dirname`, so it needs no external commands. This turned up when a test ran the wrapper with a minimal PATH.

- **Replacing unreadable originals** (added the same day, at Cheneral's request). When a new readable file has the same name as an unreadable original (`Topic 17.pdf` exported from `Topic 17.ppt`; case and extension ignored), `capture` links them in the same commit. The original gets `superseded_by` and the export gets `replaces`; the original stays in `.raw/` untouched. It's only linked when it has no readable copy yet, and only when the name matches exactly one original. `akashactl supersede <old> <new>` does the same by hand for renamed exports, as one undoable commit, and refuses originals that already have a source page. Replaced originals no longer count as waiting, and extraction stops retrying them.

## Alternatives considered

- **python-pptx, python-docx or ebooklib.** Better fidelity, but third-party packages, and Homebrew's Python refuses pip installs (PEP 668). The Office Open XML and EPUB formats are zip files of XML, readable with the stdlib.
- **Requiring LibreOffice.** It's a large install for a few legacy files that Keynote, which is free on Macs, can also export.
- **Extracting only when the ingest skill asks.** That depends on Claude following an instruction; the trial showed a skill instruction being ignored. Doing it in `capture` is mechanical.

## Consequences

- Slides made only of images give almost no text. Extraction reports that and suggests exporting to PDF, which Read can see.
- Undoing a capture now takes two steps when it extracted something: the extract commit first, then the capture.
- Verified: unit tests on hand-built files; a real legacy `.ppt` and a LibreOffice-written `.pptx` (`test_real_office_files`, run when LibreOffice is installed); and a live headless ingest of a real `.pptx` on Sonnet with the Haiku reader (all quotes verbatim and checked).
