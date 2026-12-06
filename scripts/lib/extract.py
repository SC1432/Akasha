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

TEXT_FORMATS = {".pptx", ".docx", ".epub"}
CONVERT_FORMATS = {".ppt", ".pps", ".pot", ".doc", ".rtf", ".xls", ".xlsx", ".odp", ".odt", ".key", ".pages"}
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


def _convert_with_libreoffice(path: Path, out_dir: Path) -> Path:
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if exe is None:
        raise ExtractError(
            f"{path.suffix} is an older or app-specific format. Open it in PowerPoint, Keynote, Word or Pages and "
            "export it as PDF (or .pptx/.docx), then drop that file into inbox/. "
            "Or install LibreOffice (brew install --cask libreoffice) and run akashactl extract again")
    try:
        done = subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(path)],
                              capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired as e:
        raise ExtractError("LibreOffice timed out converting the file") from e
    pdf = out_dir / f"{path.stem}.pdf"
    if done.returncode != 0 or not pdf.is_file():
        raise ExtractError(f"LibreOffice couldn't convert it: {(done.stderr or done.stdout).strip()[:200]}")
    return pdf


def extract_file(path: Path) -> tuple[bytes, str]:
    """(derived content, suffix of the derived file: '.txt' or '.pdf')."""
    ext = path.suffix.lower()
    try:
        if ext == ".pptx":
            text = pptx_text(path)
        elif ext == ".docx":
            text = docx_text(path)
        elif ext == ".epub":
            text = epub_text(path)
        elif ext in CONVERT_FORMATS:
            with tempfile.TemporaryDirectory() as tmp:
                pdf = _convert_with_libreoffice(path, Path(tmp))
                return pdf.read_bytes(), ".pdf"
        else:
            raise ExtractError(f"no extractor for {ext} files")
    except (KeyError, ET.ParseError) as e:
        raise ExtractError(f"couldn't read the file's contents ({e})") from e
    if len(text.strip()) < 20:
        raise ExtractError("the file has almost no text (slides made of images?); export it as PDF instead")
    return (text.strip() + "\n").encode("utf-8"), ".txt"


def extract_pending(vault: Vault, only: str | None = None, dry_run: bool = False) -> ExtractResult:
    """Make readable copies for captured files that need one and don't have it yet; one commit."""
    result = ExtractResult()
    manifest_path = vault.root / MANIFEST
    if not manifest_path.is_file():
        return result
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    todo = []
    for digest, entry in sorted(manifest["files"].items(), key=lambda kv: kv[1].get("captured", "")):
        ext = PurePosixPath(entry["file"]).suffix.lower()
        if (only and not digest.startswith(only)) or entry.get("text") or ext not in TEXT_FORMATS | CONVERT_FORMATS:
            continue
        how = "text" if ext in TEXT_FORMATS else "PDF via LibreOffice"
        if dry_run:
            result.planned.append({"hash": digest, "name": entry.get("name"), "how": how})
        else:
            todo.append((digest, entry))
    if dry_run or not todo:
        return result

    written = []
    with write_lock(vault, "extract", [MANIFEST] + [f"{e['file']}.txt" for _, e in todo] + [f"{e['file']}.pdf" for _, e in todo]):
        for digest, entry in todo:
            raw = vault.root / entry["file"]
            try:
                if hashlib.sha256(raw.read_bytes()).hexdigest() != digest:
                    raise ExtractError("the raw file doesn't match its hash; run akashactl lint")
                data, suffix = extract_file(raw)
            except (ExtractError, OSError) as e:
                result.failed.append({"hash": digest, "name": entry.get("name"), "reason": str(e)})
                continue
            rel = f"{entry['file']}{suffix}"
            target = vault.root / rel
            if not target.exists():
                with open(target, "xb") as f:  # .raw/ is create-only
                    f.write(data)
            entry["text"] = rel
            written.append(rel)
            result.extracted.append({"hash": digest, "name": entry.get("name"), "text": rel})
        if written:
            write_atomic(manifest_path, (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
            n = len(written)
            result.commit = gitops.commit_paths(vault.root, [*written, MANIFEST],
                                                f"akasha: extract text from {n} file{'s' * (n != 1)}", "extract",
                                                "\n".join(f"- {x['name']} -> {x['text']}" for x in result.extracted))
    return result
