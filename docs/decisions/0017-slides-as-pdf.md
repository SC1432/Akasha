# ADR-0017: Slides as PDF, with a per-OS conversion chain

**Date:** 2026-12-06
**Status:** accepted (extends ADR-0016)

## Context

ADR-0016 gives `source-reader` the text of a `.pptx`, which loses everything visual: diagrams, charts, photos, layout and emphasis. Lecture decks carry much of their meaning in diagrams. Claude reads a PDF page as an image plus its text, so a PDF of the deck shows Haiku both. Cheneral wanted every `.ppt`/`.pptx` converted to PDF without making users install extra tools, and asked about Linux and Windows users, who don't have Keynote.

## Decision

- **`scripts/lib/convert.py` converts with whatever the computer already has,** first success wins:
  - **macOS:** Keynote (free on every Mac) via `osascript`, then LibreOffice. Microsoft PowerPoint via `osascript` only when `AKASHA_CONVERTERS` names it (see the amendment below);
  - **Windows:** PowerPoint via a PowerShell COM script (`SaveAs(..., 32)`), then LibreOffice;
  - **Linux:** LibreOffice (`soffice --headless`, private profile).
  - `AKASHA_CONVERTERS` (e.g. `soffice` or `keynote,soffice`) picks or reorders them. Output must start with `%PDF`; failures list every attempt.
- **Decks get both copies:** `.raw/<hash>.<ext>.pdf` (manifest `pdf`, `pdf_by`) for reading, and `.raw/<hash>.<ext>.txt` (`text`) for exact wording, which `apply`'s quote check uses. Legacy formats get the PDF only.
- **Fallback for `.pptx` without any converter:** the slide pictures are copied out (`.raw/<hash>.pptx.slideN-K.png`, manifest `pictures`, at most 80), and the text copy says which pictures belong to each slide.
- **Retries:** a missing converter isn't recorded, so the next `capture` tries again once one is installed. A real conversion failure is recorded as `pdf_error` and retried only with `akashactl extract --retry`. Older entries whose `text` was a PDF are migrated to `pdf`.
- **Reading:** the ingest skill tells the reader `Read <pdf>. Exact wording: <text>.` `source-reader` reads PDFs in 20-page chunks (Read's limit), quotes from the text copy, and returns a new `visuals` list (`where`, `description`) for figures that carry meaning. The source template has a "Figures and diagrams" section for it. Describing visuals is the reader's job; the user is never asked.

## Alternatives considered

- **Text only (ADR-0016 as it stood):** loses diagrams, which are often the point of a slide.
- **Render slides ourselves in Python:** impossible with the standard library; a real layout engine is needed.
- **Require LibreOffice everywhere:** a 300 MB install for something Macs already do with Keynote.
- **Ask the user to describe visuals:** rejected by Cheneral; capture must stay cheap.

## Consequences

- Haiku sees the slides as they look. Verified live: a LibreOffice-made `.pptx` with a five-box flow diagram (Crack → Cave → Arch → Stack → Stump) was converted, and the ingest page's "Figures and diagrams" described the diagram correctly; quotes passed the verbatim check. Cost $0.20 (Sonnet session, Haiku reader).
- PDF pages cost more tokens than text. Watch costs on long decks in the trial.
- Keynote and PowerPoint open briefly during conversion, and macOS asks once for permission to let the terminal control them.
- **Unverified:** Keynote on a real Mac (tested with fakes only), and Windows as a whole. Supported platforms are macOS and Linux; Windows users should run Akasha under WSL.

## Amendment (2026-12-06, same day): PowerPoint for Mac is opt-in

In the Mac trial, Keynote was not used and PowerPoint for Mac opened and asked for permission file by file. PowerPoint for Mac is sandboxed: every file sent to it by AppleScript outside its sandbox brings up "Grant File Access", and Akasha's fresh temporary folder per deck meant a new dialog every time. Conversion is meant to run unattended, so PowerPoint is out of the default Mac chain (now Keynote → LibreOffice). When `AKASHA_CONVERTERS` names it, files are staged in its own container (`~/Library/Containers/com.microsoft.Powerpoint/Data/tmp`), where a sandboxed app may read and write without asking; whether macOS then asks once to let the terminal write into another app's container is unverified. Windows keeps PowerPoint first: COM automation has no such sandbox.

Also from the trial: Keynote was installed but not at `/Applications/Keynote.app`, so the path check missed it. Mac apps are now found by bundle id as well (`mdfind kMDItemCFBundleIdentifier == 'com.apple.iWork.Keynote'`), and the AppleScript addresses them with `tell application id …`, so a renamed or moved app still works. `akashactl extract --converters` prints what was found and the order used.

Then the real reason: the app is named `Keynote Creator Studio.app`, and Spotlight didn't return it by `com.apple.iWork.Keynote` either. Any `Keynote*.app` in `/Applications` or `~/Applications` now counts, and AppleScript addresses the app by its path.
