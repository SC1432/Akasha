"""akashactl extract: readable text for captured files that Claude's Read tool can't open.

Read handles text, PDFs and images, but not Office or EPUB files. For those, extract writes a
derived copy next to the raw file, create-only, and records it in the manifest as `text`:
- .pptx: slide text and speaker notes, slide by slide (stdlib zipfile + XML);
- .docx: paragraphs, with headings marked (stdlib);
- .epub: chapters in reading order, as plain text (stdlib, using the web extractor);
- .ppt, .doc, .xls, .odp, .key ...: converted to PDF with LibreOffice when it's installed; otherwise
  the error explains how to export the file by hand.
source-reader then reads `text` instead of the raw file, and apply checks quotes against it.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET

from . import gitops
from .fetch import extract_html
from .vault import Vault, write_atomic, write_lock

__all__ = ["ExtractError", "ExtractResult", "extract_file", "extract_pending", "TEXT_FORMATS", "CONVERT_FORMATS"]

from .formats import CONVERT_FORMATS, SLIDE_FORMATS, TEXT_FORMATS  # noqa: E402  (re-exported)

MANIFEST = ".raw/manifest.json"
MAX_UNZIPPED = 200 * 1024 * 1024  # refuse zip bombs
NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
}


class ExtractError(Exception):
    pass


@dataclass
class ExtractResult:
    extracted: list[dict] = field(default_factory=list)  # {hash, name, text}
    failed: list[dict] = field(default_factory=list)     # {hash, name, reason}
    planned: list[dict] = field(default_factory=list)    # dry run: {hash, name, how}
    commit: str | None = None


def _open_zip(path: Path) -> zipfile.ZipFile:
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise ExtractError("the file is damaged or not really this format (not a valid zip)") from e
    if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
        raise ExtractError("the file unpacks to more than 200 MB; refusing")
    return z


def _paragraphs(xml: bytes, para_tag: str, text_tag: str) -> list[str]:
    root = ET.fromstring(xml)
    out = []
    for p in root.iter(para_tag):
        text = "".join(t.text or "" for t in p.iter(text_tag)).strip()
        if text:
            out.append(text)
    return out


def _num(name: str) -> int:
    m = re.search(r"(\d+)\.xml$", name)
    return int(m.group(1)) if m else 0


def pptx_text(path: Path) -> str:
    z = _open_zip(path)
    names = z.namelist()
    slides = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=_num)
    if not slides:
        raise ExtractError("no slides found")
    a_p, a_t = f"{{{NS['a']}}}p", f"{{{NS['a']}}}t"
    out = []
    for name in slides:
        n = _num(name)
        lines = _paragraphs(z.read(name), a_p, a_t)
        notes_name = f"ppt/notesSlides/notesSlide{n}.xml"
        notes = _paragraphs(z.read(notes_name), a_p, a_t) if notes_name in names else []
        notes = [x for x in notes if not x.isdigit()]  # drop the slide-number placeholder
        block = [f"## Slide {n}", ""] + [f"- {x}" if i else x for i, x in enumerate(lines)]
        if notes:
            block += ["", "Speaker notes:", *notes]
        out.append("\n".join(block))
    return "\n\n".join(out)


def docx_text(path: Path) -> str:
    z = _open_zip(path)
    if "word/document.xml" not in z.namelist():
        raise ExtractError("no document body found")
    root = ET.fromstring(z.read("word/document.xml"))
    w = NS["w"]
    out = []
    for p in root.iter(f"{{{w}}}p"):
        text = "".join(t.text or "" for t in p.iter(f"{{{w}}}t")).strip()
        if not text:
            continue
        style = p.find(f"{{{w}}}pPr/{{{w}}}pStyle")
        level = re.match(r"Heading(\d)", style.get(f"{{{w}}}val", "")) if style is not None else None
        out.append(f"{'#' * (int(level.group(1)) + 1)} {text}" if level else text)
    return "\n\n".join(out)


def epub_text(path: Path) -> str:
    z = _open_zip(path)
    names = z.namelist()
    order: list[str] = []
    try:
        container = ET.fromstring(z.read("META-INF/container.xml"))
        opf_path = next(e.get("full-path") for e in container.iter() if e.tag.endswith("rootfile"))
        opf = ET.fromstring(z.read(opf_path))
        base = str(PurePosixPath(opf_path).parent)
        items = {e.get("id"): e.get("href") for e in opf.iter() if e.tag.endswith("item")}
        for ref in (e.get("idref") for e in opf.iter() if e.tag.endswith("itemref")):
            href = items.get(ref)
            if href:
                full = str(PurePosixPath(base) / href) if base not in ("", ".") else href
                if full in names:
                    order.append(full)
    except (KeyError, StopIteration, ET.ParseError):
        order = []
    if not order:
        order = sorted(n for n in names if n.lower().endswith((".xhtml", ".html", ".htm")))
    chapters = []
    for name in order:
        title, text = extract_html(z.read(name).decode("utf-8", errors="replace"))
        if text.strip():
            chapters.append((f"## {title}\n\n" if title else "") + text)
    if not chapters:
        raise ExtractError("no readable chapters found")
    return "\n\n".join(chapters)


PICTURE_TYPES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}  # what Claude's Read tool can view
MAX_PICTURES = 80


def pptx_pictures(path: Path) -> dict[int, list[tuple[str, bytes]]]:
    """Slide number -> [(media file name, bytes)] for pictures embedded on each slide."""
    z = _open_zip(path)
    names = set(z.namelist())
    out: dict[int, list[tuple[str, bytes]]] = {}
    total = 0
    for rels in sorted((n for n in names if re.fullmatch(r"ppt/slides/_rels/slide\d+\.xml\.rels", n)), key=lambda n: _num(n[:-5])):
        n = _num(rels[:-5])
        for rel in ET.fromstring(z.read(rels)).iter():
            if not str(rel.get("Type", "")).endswith("/image") or rel.get("TargetMode") == "External":
                continue
            target = "ppt/media/" + PurePosixPath(rel.get("Target", "")).name
            if target in names and PurePosixPath(target).suffix.lower() in PICTURE_TYPES and total < MAX_PICTURES:
                out.setdefault(n, []).append((PurePosixPath(target).name, z.read(target)))
                total += 1
    return out


@dataclass
class Derived:
    """What extraction made from one raw file."""
    text: bytes | None = None        # exact words (quote check)
    pdf: bytes | None = None         # every page as Claude sees it (text and visuals)
    converter: str | None = None
    pictures: dict[str, bytes] = field(default_factory=dict)  # suffix after the raw name -> bytes
    pdf_error: str | None = None


def derive(path: Path) -> Derived:
    """Readable forms of one captured file. Raises ExtractError when nothing readable can be made."""
    from .convert import ConvertError, available, to_pdf

    ext = path.suffix.lower()
    out = Derived()
    try:
        if ext == ".pptx":
            out.text = pptx_text(path).encode("utf-8")
        elif ext == ".docx":
            out.text = docx_text(path).encode("utf-8")
        elif ext == ".epub":
            out.text = epub_text(path).encode("utf-8")
        elif ext not in CONVERT_FORMATS:
            raise ExtractError(f"no extractor for {ext} files")
    except (KeyError, ET.ParseError) as e:
        raise ExtractError(f"couldn't read the file's contents ({e})") from e

    why_no_pdf = "no app found to render it as PDF (Keynote, PowerPoint or LibreOffice)"
    if ext in SLIDE_FORMATS or ext in CONVERT_FORMATS:
        if available(ext):
            try:
                out.pdf, out.converter = to_pdf(path)
            except ConvertError as e:
                out.pdf_error = why_no_pdf = str(e)  # a real failure: recorded, not retried every capture

    if ext == ".pptx" and out.pdf is None:  # no PDF: give the reader the slides' pictures instead
        listing = []
        for n, pictures in sorted(pptx_pictures(path).items()):
            names = []
            for k, (media, data) in enumerate(pictures, 1):
                suffix = f".slide{n}-{k}{PurePosixPath(media).suffix.lower()}"
                out.pictures[suffix] = data
                names.append(suffix)
            listing.append((n, names))
        if listing:
            text = out.text.decode("utf-8")
            for n, names in listing:
                marker = f"## Slide {n}\n"
                refs = "Pictures on this slide: " + ", ".join(f"{{raw}}{x}" for x in names) + "\n"
                text = text.replace(marker, marker + refs, 1) if marker in text else text
            out.text = text.encode("utf-8")

    if out.text is not None:
        body = out.text.decode("utf-8").strip()
        if len(body) < 20 and out.pdf is None and not out.pictures:
            raise ExtractError("the file has almost no text (slides made of images?); export it as PDF instead")
        out.text = (body + "\n").encode("utf-8")
    if out.text is None and out.pdf is None:
        raise ExtractError(
            f"{ext} needs an app to read it: {why_no_pdf}. Open it in Keynote, PowerPoint, Word or Pages and "
            "export it as PDF, then drop the PDF into inbox/ (capture links it to this file). Or install "
            "LibreOffice (brew install --cask libreoffice, or your Linux package manager) and capture again")
    return out


def extract_file(path: Path) -> tuple[bytes, str]:
    """Back-compatible single result: the PDF when one was made, else the text."""
    d = derive(path)
    return (d.pdf, ".pdf") if d.pdf is not None else (d.text, ".txt")


def _needs_work(entry: dict, ext: str, converters_here: bool) -> bool:
    if entry.get("superseded_by"):
        return False
    if ext in TEXT_FORMATS and not entry.get("text"):
        return True
    if (ext in SLIDE_FORMATS or ext in CONVERT_FORMATS) and not entry.get("pdf"):
        # Retry a missing PDF only when a converter exists here now and hasn't already failed on this file.
        if ext in CONVERT_FORMATS and not converters_here:
            return not entry.get("extract_error")  # report once that it can't be read
        return converters_here and not entry.get("pdf_error")
    return False


def extract_pending(vault: Vault, only: str | None = None, dry_run: bool = False,
                    retry: bool = False) -> ExtractResult:
    """Readable copies for captured files that need them (text and, for decks, a PDF); one commit."""
    from .convert import available

    result = ExtractResult()
    manifest_path = vault.root / MANIFEST
    if not manifest_path.is_file():
        return result
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest["files"]
    changed = False
    for entry in files.values():  # earlier versions stored a converted PDF under `text`
        if str(entry.get("text", "")).endswith(".pdf"):
            entry["pdf"] = entry.pop("text")
            changed = True
    todo = []
    for digest, entry in sorted(files.items(), key=lambda kv: kv[1].get("captured", "")):
        ext = PurePosixPath(entry["file"]).suffix.lower()
        if only and not digest.startswith(only):
            continue
        if retry:
            entry.pop("pdf_error", None)
            entry.pop("extract_error", None)
        if ext not in TEXT_FORMATS | CONVERT_FORMATS or not _needs_work(entry, ext, bool(available(ext))):
            continue
        how = ("text" if ext in TEXT_FORMATS else "") + (
            (" + PDF via " + available(ext)[0]) if available(ext) and (ext in SLIDE_FORMATS or ext in CONVERT_FORMATS)
            else (" + pictures" if ext == ".pptx" else ""))
        if dry_run:
            result.planned.append({"hash": digest, "name": entry.get("name"), "how": how.strip(" +") or "check"})
        else:
            todo.append((digest, entry))
    if dry_run or not (todo or changed):
        return result

    written = []
    lock_paths = [MANIFEST] + [f"{e['file']}{x}" for _, e in todo for x in (".txt", ".pdf")]
    with write_lock(vault, "extract", lock_paths):
        for digest, entry in todo:
            raw = vault.root / entry["file"]
            try:
                if hashlib.sha256(raw.read_bytes()).hexdigest() != digest:
                    raise ExtractError("the raw file doesn't match its hash; run akashactl lint")
                d = derive(raw)
            except (ExtractError, OSError) as e:
                entry["extract_error"] = str(e)
                changed = True
                result.failed.append({"hash": digest, "name": entry.get("name"), "reason": str(e)})
                continue
            entry.pop("extract_error", None)
            made = {}
            if d.text is not None:
                made[".txt"] = d.text.replace(b"{raw}", entry["file"].encode())
            if d.pdf is not None:
                made[".pdf"] = d.pdf
            made.update(d.pictures)
            for suffix, data in made.items():
                rel = f"{entry['file']}{suffix}"
                target = vault.root / rel
                if not target.exists():
                    with open(target, "xb") as f:  # .raw/ is create-only
                        f.write(data)
                written.append(rel)
            if ".txt" in made:
                entry["text"] = f"{entry['file']}.txt"
            if ".pdf" in made:
                entry["pdf"] = f"{entry['file']}.pdf"
                entry["pdf_by"] = d.converter
                entry.pop("pdf_error", None)
            elif d.pdf_error:
                entry["pdf_error"] = d.pdf_error
            if d.pictures:
                entry["pictures"] = [f"{entry['file']}{x}" for x in d.pictures]
            changed = True
            result.extracted.append({"hash": digest, "name": entry.get("name"),
                                     "text": entry.get("pdf") or entry.get("text"),
                                     "how": ", ".join(k for k, v in (("text", ".txt" in made), (f"PDF via {d.converter}", ".pdf" in made),
                                                                     (f"{len(d.pictures)} pictures", bool(d.pictures))) if v)})
        if changed:
            write_atomic(manifest_path, (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
            n = len(result.extracted)
            result.commit = gitops.commit_paths(
                vault.root, [*written, MANIFEST],
                f"akasha: extract readable copies of {n} file{'s' * (n != 1)}" if n else "akasha: extract: record problems",
                "extract", "\n".join(f"- {x['name']}: {x['how']}" for x in result.extracted)
                + "".join(f"\n- {f['name']}: {f['reason']}" for f in result.failed))
    return result
