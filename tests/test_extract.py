"""akashactl extract: readable text from slides, documents and EPUBs (and PDFs via LibreOffice)."""

import hashlib
import json
import os
import subprocess
import sys
import zipfile

import shutil
from pathlib import Path

import pytest

from conftest import ROOT, git
from lib import apply as apply_mod
from lib import capture as cap
from lib import extract as ex
from lib import schema
from lib import plan as plan_mod
from lib import vault as vault_mod

WRAPPER = ROOT / "bin" / "akashactl"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def python_only_path(tmp_path):
    """A PATH with python3 and git but without LibreOffice (which this container does have)."""
    d = tmp_path / "py-only-bin"
    d.mkdir(exist_ok=True)
    for tool in ("python3", "git"):
        target = d / tool
        if not target.exists():
            target.symlink_to(shutil.which(tool) if tool == "git" else sys.executable)
    return str(d)


def run(*args, cwd=None, env=None):
    return subprocess.run([str(WRAPPER), *args], cwd=cwd, capture_output=True, text=True, env={**os.environ, **(env or {})})


def slide(*paragraphs):
    body = "".join(f"<a:p><a:r><a:t>{t}</a:t></a:r></a:p>" for t in paragraphs)
    return (f'<?xml version="1.0"?><p:sld xmlns:a="{A}" xmlns:p="{P}"><p:cSld><p:spTree><p:sp><p:txBody>'
            f"{body}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>")


def make_pptx(path, slides, notes=None):
    """Real PowerPoint structure: ppt/slides/slideN.xml (DrawingML text), optional notesSlides."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        for i, paras in enumerate(slides, 1):
            z.writestr(f"ppt/slides/slide{i}.xml", slide(*paras))
        for i, text in (notes or {}).items():
            z.writestr(f"ppt/notesSlides/notesSlide{i}.xml", slide(text, str(i)))  # number placeholder dropped


def make_docx(path):
    body = (f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Plate tectonics</w:t></w:r></w:p>'
            f"<w:p><w:r><w:t>Plates move a few </w:t></w:r><w:r><w:t>centimetres per year.</w:t></w:r></w:p>"
            f"<w:p/>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>')


def make_epub(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf", '<package><manifest><item id="c2" href="ch2.xhtml"/><item id="c1" href="ch1.xhtml"/></manifest>'
                   '<spine><itemref idref="c1"/><itemref idref="c2"/></spine></package>')
        z.writestr("OEBPS/ch1.xhtml", "<html><head><title>Chapter One</title></head><body><p>First chapter text about memory.</p></body></html>")
        z.writestr("OEBPS/ch2.xhtml", "<html><head><title>Chapter Two</title></head><body><p>Second chapter text about forgetting.</p></body></html>")


# --- extractors ---------------------------------------------------------------------------


def test_pptx_slides_and_notes(tmp_path):
    f = tmp_path / "CH04.pptx"
    make_pptx(f, [["Wind and deserts", "Deflation removes fine particles", "Abrasion shapes rocks"],
                  ["Dunes", "Barchan dunes form with limited sand"]] + [[f"Slide {i}"] for i in range(3, 11)],
              notes={1: "Ask the class about the Sahara"})
    text = ex.pptx_text(f)
    assert text.startswith("## Slide 1\n\nWind and deserts\n- Deflation removes fine particles\n- Abrasion shapes rocks")
    assert "Speaker notes:\nAsk the class about the Sahara" in text and "\n1\n" not in text
    assert text.index("## Slide 2") < text.index("## Slide 10")  # numeric, not alphabetical, order


def test_docx_headings_and_runs(tmp_path):
    f = tmp_path / "notes.docx"
    make_docx(f)
    assert ex.docx_text(f) == "## Plate tectonics\n\nPlates move a few centimetres per year."


def test_epub_spine_order(tmp_path):
    f = tmp_path / "book.epub"
    make_epub(f)
    text = ex.epub_text(f)
    assert text.index("First chapter") < text.index("Second chapter") and "## Chapter One" in text


def test_bad_and_empty_files(tmp_path):
    bad = tmp_path / "x.pptx"
    bad.write_bytes(b"not a zip")
    with pytest.raises(ex.ExtractError, match="not a valid zip"):
        ex.extract_file(bad)
    empty = tmp_path / "pics.pptx"
    make_pptx(empty, [[]])
    with pytest.raises(ex.ExtractError, match="almost no text"):
        ex.extract_file(empty)


def test_legacy_without_libreoffice(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent")
    f = tmp_path / "Topic 17.ppt"
    f.write_bytes(b"\xd0\xcf\x11\xe0 old binary")
    with pytest.raises(ex.ExtractError, match="export it as PDF.*brew install --cask libreoffice"):
        ex.extract_file(f)


@pytest.fixture
def fake_soffice(tmp_path, monkeypatch):
    bindir = tmp_path / "soffice-bin"
    bindir.mkdir()
    (bindir / "soffice").write_text(f"""#!{sys.executable}
import sys, pathlib
args = sys.argv[1:]
out = pathlib.Path(args[args.index("--outdir") + 1]); src = pathlib.Path(args[-1])
(out / (src.stem + ".pdf")).write_bytes(b"%PDF-1.4 converted " + src.name.encode())
""")
    (bindir / "soffice").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")


def test_legacy_with_libreoffice(tmp_path, fake_soffice):
    f = tmp_path / "Topic 18 Shorelines.ppt"
    f.write_bytes(b"\xd0\xcf\x11\xe0 old binary")
    data, suffix = ex.extract_file(f)
    assert suffix == ".pdf" and data.startswith(b"%PDF-1.4 converted Topic 18 Shorelines.ppt")


# --- extract in a vault ---------------------------------------------------------------------


@pytest.fixture
def decks(fixture_vault, fake_soffice):
    """Captured with extract=False, like files captured before automatic extraction existed."""
    inbox = fixture_vault / "inbox"
    make_pptx(inbox / "CH04.pptx", [["Wind and deserts", "Deflation removes fine particles"]])
    (inbox / "Topic 17 Wind and Deserts.ppt").write_bytes(b"\xd0\xcf\x11\xe0 old binary 17")
    make_docx(inbox / "lab.docx")
    v = vault_mod.open_vault(fixture_vault)
    cap.capture(v, extract=False)
    return fixture_vault, v


def test_capture_extracts_automatically(fixture_vault, fake_soffice):
    """New slides get text in the same capture run; earlier captures without text are caught up too."""
    inbox = fixture_vault / "inbox"
    make_pptx(inbox / "CH04.pptx", [["Wind and deserts", "Deflation removes fine particles"]])
    v = vault_mod.open_vault(fixture_vault)
    first = cap.capture(v)
    assert [x["name"] for x in first.extract.extracted] == ["CH04.pptx"] and first.extract.commit
    (inbox / "Topic 18 Shorelines.ppt").write_bytes(b"\xd0\xcf\x11\xe0 old binary 18")
    cap.capture(v, extract=False)  # captured without text, as by an older akashactl
    nothing_new = cap.capture(v)
    assert nothing_new.new == [] and [x["name"] for x in nothing_new.extract.extracted] == ["Topic 18 Shorelines.ppt"]
    assert cap.capture(v).extract.extracted == []  # idempotent


def test_capture_cli_reports_extraction(fixture_vault, fake_soffice, tmp_path):
    make_pptx(fixture_vault / "inbox" / "CH04.pptx", [["Wind and deserts", "Deflation removes fine particles"]])
    dry = run("capture", "--dry-run", cwd=fixture_vault)
    assert "text will also be extracted" in dry.stdout
    out = run("capture", cwd=fixture_vault)
    assert out.returncode == 0 and "extracted text: CH04.pptx -> .raw/" in out.stdout and "extract commit " in out.stdout


def entries(vault):
    return {e["name"]: e for e in json.loads((vault / ".raw/manifest.json").read_text())["files"].values()}


def test_capture_kinds(decks):
    e = entries(decks[0])
    assert e["CH04.pptx"]["kind"] == "slides" and e["Topic 17 Wind and Deserts.ppt"]["kind"] == "slides"
    assert e["lab.docx"]["kind"] == "document"


def test_extract_pending_commit_and_idempotent(decks):
    vault, v = decks
    dry = ex.extract_pending(v, dry_run=True)
    assert {p["name"] for p in dry.planned} == {"CH04.pptx", "Topic 17 Wind and Deserts.ppt", "lab.docx"}
    res = ex.extract_pending(v)
    assert not res.failed and len(res.extracted) == 3
    e = entries(vault)
    assert e["CH04.pptx"]["text"] == e["CH04.pptx"]["file"] + ".txt"
    assert e["Topic 17 Wind and Deserts.ppt"]["text"].endswith(".ppt.pdf")
    assert (vault / e["CH04.pptx"]["text"]).read_text().startswith("## Slide 1")
    assert "Akasha-Operation: extract" in git(vault, "log", "-1", "--format=%B")
    assert git(vault, "status", "--porcelain", "--", ".raw") == ""
    again = ex.extract_pending(v)
    assert not (again.extracted or again.failed) and again.commit is None


def test_extract_failure_leaves_others(decks, monkeypatch, tmp_path):
    vault, v = decks
    monkeypatch.setenv("PATH", python_only_path(tmp_path))  # no soffice: the .ppt fails, the rest succeed
    res = ex.extract_pending(v)
    assert [f["name"] for f in res.failed] == ["Topic 17 Wind and Deserts.ppt"]
    assert {x["name"] for x in res.extracted} == {"CH04.pptx", "lab.docx"}


def test_quote_check_uses_extracted_text(decks):
    vault, v = decks
    ex.extract_pending(v)
    e = entries(vault)["CH04.pptx"]
    s = schema.load()

    def plan(quote):
        page = (f'---\ntype: source\ntitle: CH04\nstatus: ingested\ncreated: 2026-12-06\nupdated: 2026-12-06\ntags: []\n'
                f'generated: true\nraw: "{e["hash"]}"\norigin: "inbox:CH04.pptx"\nkind: slides\n---\n# CH04\n\n'
                f'- Point\n  > "{quote}"\n')
        return {"operation": "ingest", "log": "x", "pages": [{"action": "create", "path": "wiki/sources/ch04.md", "content": page}]}

    apply_mod.apply_plan(plan_mod.validate_plan(plan("Deflation removes fine particles"), v, s), v, s)
    v2 = vault_mod.open_vault(vault)
    with pytest.raises(plan_mod.PlanError, match="quote not found verbatim"):
        bad = plan("Deflation removes all particles")
        bad["pages"][0]["path"] = "wiki/sources/ch04-again.md"
        apply_mod_undo = __import__("lib.undo", fromlist=["undo"]).undo
        apply_mod_undo(v2)
        plan_mod.validate_plan(bad, v2, s)


def test_cli_extract_and_pending(decks, tmp_path):
    vault, _ = decks
    out = run("pending", cwd=vault)
    assert "CH04.pptx)  (run akashactl extract)" in out.stdout
    no_office = {"PATH": python_only_path(tmp_path)}
    out = run("extract", cwd=vault, env=no_office)
    assert out.returncode == 1 and "failed" in out.stdout and "extracted" in out.stdout and "commit " in out.stdout
    assert "brew install --cask libreoffice" in out.stdout
    assert "text: .raw/" in run("pending", cwd=vault).stdout
    assert run("extract", cwd=vault, env=no_office).returncode == 1  # the .ppt still fails, honestly


def fodp(path, slides):
    """A minimal flat OpenDocument presentation, which LibreOffice opens and can save as real .ppt/.pptx."""
    pages = "".join(
        f'<draw:page draw:name="s{i}"><draw:frame svg:width="20cm" svg:height="10cm" svg:x="1cm" svg:y="1cm">'
        f'<draw:text-box>{"".join(f"<text:p>{t}</text:p>" for t in texts)}</draw:text-box></draw:frame></draw:page>'
        for i, texts in enumerate(slides, 1))
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?><office:document '
        'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
        'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
        'office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.presentation">'
        f'<office:body><office:presentation>{pages}</office:presentation></office:body></office:document>')


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice not installed")
def test_real_office_files(tmp_path):
    """Real files written by LibreOffice: a legacy .ppt (converted to PDF) and a .pptx (text extracted)."""
    src = tmp_path / "shorelines.fodp"
    fodp(src, [["Topic 18: Shorelines", "Wave refraction concentrates energy on headlands"], ["Spits and bars"]])
    env = {**os.environ, "HOME": str(tmp_path)}
    for fmt in ("ppt", 'pptx:Impress MS PowerPoint 2007 XML'):
        subprocess.run(["soffice", "--headless", "--convert-to", fmt, "--outdir", str(tmp_path), str(src)],
                       capture_output=True, timeout=240, env=env)
    pptx, ppt = tmp_path / "shorelines.pptx", tmp_path / "shorelines.ppt"
    assert pptx.is_file() and ppt.is_file(), "LibreOffice didn't write the test files"
    assert ppt.read_bytes()[:4] == b"\xd0\xcf\x11\xe0"  # genuine legacy binary format
    text = ex.pptx_text(pptx)
    assert "Topic 18: Shorelines" in text and "Wave refraction concentrates energy on headlands" in text
    assert text.index("Spits and bars") > text.index("Topic 18")
    data, suffix = ex.extract_file(ppt)
    assert suffix == ".pdf" and data.startswith(b"%PDF")
    if shutil.which("pdftotext"):
        pdf = tmp_path / "out.pdf"
        pdf.write_bytes(data)
        words = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout
        assert "Wave refraction" in words
