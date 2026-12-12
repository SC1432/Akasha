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


def fake_tool(bindir, name, body):
    tool = bindir / name
    tool.write_text(f"#!{sys.executable}\n" + body)
    tool.chmod(0o755)
    return tool


@pytest.fixture
def fake_bin(tmp_path, monkeypatch):
    """A PATH with python3 and git only, plus whatever fake converters a test adds."""
    d = Path(python_only_path(tmp_path))
    monkeypatch.setenv("PATH", str(d))
    monkeypatch.setattr("lib.convert.SOFFICE_PATHS", [])
    return d


SOFFICE = """import sys, pathlib
args = sys.argv[1:]
out = pathlib.Path(args[args.index("--outdir") + 1]); src = pathlib.Path(args[-1])
assert any(a.startswith("-env:UserInstallation=") for a in args)
(out / (src.stem + ".pdf")).write_bytes(b"%PDF-1.4 by soffice from " + src.suffix.encode())
"""


@pytest.fixture
def fake_soffice(fake_bin):
    fake_tool(fake_bin, "soffice", SOFFICE)
    return fake_bin


def test_legacy_with_libreoffice(tmp_path, fake_soffice):
    f = tmp_path / "Topic 18 Shorelines.ppt"
    f.write_bytes(b"\xd0\xcf\x11\xe0 old binary")
    d = ex.derive(f)
    assert d.text is None and d.pdf.startswith(b"%PDF-1.4 by soffice from .ppt") and d.converter == "soffice"


def test_pptx_gets_text_and_pdf(tmp_path, fake_soffice):
    f = tmp_path / "CH04.pptx"
    make_pptx(f, [["Wind and deserts", "Deflation removes fine particles"]])
    d = ex.derive(f)
    assert d.text.startswith(b"## Slide 1") and d.pdf.startswith(b"%PDF") and d.pictures == {}


def make_pptx_with_pictures(path):
    make_pptx(path, [["Dunes", "Barchan dunes form with limited sand"], ["Shorelines", "Wave refraction"]])
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("ppt/media/image1.png", b"\x89PNG dune photo")
        z.writestr("ppt/media/image2.emf", b"vector Read can't show")
        z.writestr("ppt/slides/_rels/slide1.xml.rels",
                   f'<Relationships><Relationship Id="rId2" Type="{rel}" Target="../media/image1.png"/>'
                   f'<Relationship Id="rId3" Type="{rel}" Target="../media/image2.emf"/></Relationships>')


def test_pptx_without_converter_gets_pictures(tmp_path, fake_bin):
    f = tmp_path / "deck.pptx"
    make_pptx_with_pictures(f)
    d = ex.derive(f)
    assert d.pdf is None and d.pdf_error is None  # "no app" isn't recorded as a failure, so it's retried later
    assert d.pictures == {".slide1-1.png": b"\x89PNG dune photo"}
    assert "## Slide 1\nPictures on this slide: {raw}.slide1-1.png\n" in d.text.decode()


# --- the conversion chain -------------------------------------------------------------------


def test_chain_order_and_fallthrough(tmp_path, fake_bin, monkeypatch):
    from lib import convert as cv

    monkeypatch.setattr(cv.sys, "platform", "darwin")
    app = tmp_path / "Keynote.app"
    app.mkdir()
    monkeypatch.setattr(cv, "KEYNOTE_APPS", [app])
    monkeypatch.setattr(cv, "POWERPOINT_MAC_APPS", [])
    fake_tool(fake_bin, "osascript", "import sys; sys.stderr.write('Not authorized to send Apple events to Keynote.'); sys.exit(1)")
    fake_tool(fake_bin, "soffice", SOFFICE)
    assert cv.available(".pptx") == ["keynote", "soffice"]
    f = tmp_path / "deck.pptx"
    make_pptx(f, [["x" * 30]])
    data, used = cv.to_pdf(f)
    assert used == "soffice" and data.startswith(b"%PDF")  # Keynote refused, LibreOffice took over
    monkeypatch.setenv("AKASHA_CONVERTERS", "keynote")
    with pytest.raises(cv.ConvertError, match="keynote: Not authorized to send Apple events"):
        cv.to_pdf(f)


def test_keynote_script(tmp_path, fake_bin, monkeypatch):
    from lib import convert as cv

    monkeypatch.setattr(cv.sys, "platform", "darwin")
    monkeypatch.setattr(cv, "KEYNOTE_APPS", [tmp_path])
    fake_tool(fake_bin, "osascript", """import sys, pathlib
args = sys.argv[1:]
script = "\\n".join(args[i + 1] for i, a in enumerate(args) if a == "-e")
assert 'tell application "' in script and "export d to dst as PDF" in script
src, dst = args[-2], args[-1]
assert pathlib.Path(src).name == "source.pptx"  # a plain copy, whatever the original was called
pathlib.Path(dst).write_bytes(b"%PDF-1.7 keynote")
""")
    f = tmp_path / "Topic 17 Wind & Deserts (final).pptx"
    make_pptx(f, [["x" * 30]])
    assert cv.to_pdf(f) == (b"%PDF-1.7 keynote", "keynote")


def test_powerpoint_on_windows(tmp_path, fake_bin, monkeypatch):
    from lib import convert as cv

    monkeypatch.setattr(cv.sys, "platform", "win32")
    # shutil.which switches to Windows-only code under win32, so point the lookup at the fake directly.
    monkeypatch.setattr(cv, "_powershell", lambda: str(fake_bin / "powershell"))
    monkeypatch.setattr(cv, "_soffice", lambda: None)
    fake_tool(fake_bin, "powershell", """import os, sys, pathlib
cmd = sys.argv[sys.argv.index("-Command") + 1]
assert "PowerPoint.Application" in cmd and "SaveAs($env:AKASHA_DST, 32)" in cmd
assert pathlib.Path(os.environ["AKASHA_SRC"]).is_file()
pathlib.Path(os.environ["AKASHA_DST"]).write_bytes(b"%PDF-1.5 powerpoint")
""")
    assert cv.available(".ppt") == ["powerpoint"]
    f = tmp_path / "old.ppt"
    f.write_bytes(b"\xd0\xcf\x11\xe0")
    assert cv.to_pdf(f) == (b"%PDF-1.5 powerpoint", "powerpoint")


def test_powerpoint_on_mac_only_by_request(tmp_path, fake_bin, monkeypatch):
    """PowerPoint for Mac asks "Grant File Access" per file, so it is opt-in and works inside its sandbox."""
    from lib import convert as cv

    monkeypatch.setattr(cv.sys, "platform", "darwin")
    monkeypatch.setattr(cv, "KEYNOTE_APPS", [])
    monkeypatch.setattr(cv, "POWERPOINT_MAC_APPS", [tmp_path])
    monkeypatch.setattr(cv, "_soffice", lambda: None)
    container = tmp_path / "com.microsoft.Powerpoint" / "Data" / "tmp"
    container.parent.mkdir(parents=True)
    monkeypatch.setattr(cv, "POWERPOINT_CONTAINER", container)
    fake_tool(fake_bin, "osascript", f"""import sys, pathlib
args = sys.argv[1:]
script = "\\n".join(args[i + 1] for i, a in enumerate(args) if a == "-e")
assert f'tell application "{tmp_path}"' in script
src, dst = pathlib.Path(args[-2]), pathlib.Path(args[-1])
assert src.is_relative_to({str(container)!r}) and dst.is_relative_to({str(container)!r})
dst.write_bytes(b"%PDF-1.4 powerpoint")
""")
    assert cv.available(".pptx") == []  # not in the default chain on a Mac
    monkeypatch.setenv("AKASHA_CONVERTERS", "keynote,powerpoint,soffice")
    assert cv.available(".pptx") == ["powerpoint"]
    f = tmp_path / "deck.pptx"
    make_pptx(f, [["x" * 30]])
    assert cv.to_pdf(f) == (b"%PDF-1.4 powerpoint", "powerpoint")
    assert list(container.iterdir()) == []  # the staging folder is cleaned up


def test_keynote_found_under_another_name(tmp_path, fake_bin, monkeypatch):
    """Real trial Mac: Keynote installed as "Keynote Creator Studio.app", invisible to Spotlight."""
    from lib import convert as cv

    monkeypatch.setattr(cv.sys, "platform", "darwin")
    apps = tmp_path / "Applications"
    (apps / "Keynote Creator Studio.app").mkdir(parents=True)
    monkeypatch.setattr(cv, "KEYNOTE_APPS", [apps / "Keynote.app"])
    monkeypatch.setattr(cv, "MAC_APP_DIRS", [tmp_path / "nothing", apps])
    monkeypatch.setattr(cv, "_soffice", lambda: None)
    app = str(apps / "Keynote Creator Studio.app")
    fake_tool(fake_bin, "mdfind", "pass")
    fake_tool(fake_bin, "osascript", f"""import sys, pathlib
args = sys.argv[1:]
script = "\\n".join(args[i + 1] for i, a in enumerate(args) if a == "-e")
assert 'tell application "{app}"' in script, script
pathlib.Path(args[-1]).write_bytes(b"%PDF-1.7 creator studio")
""")
    assert cv._keynote_app() == app
    f = tmp_path / "deck.pptx"
    make_pptx(f, [["x" * 30]])
    assert cv.to_pdf(f) == (b"%PDF-1.7 creator studio", "keynote")


def test_keynote_found_by_bundle_id(tmp_path, fake_bin, monkeypatch):
    """A Keynote that isn't at /Applications/Keynote.app is still found, through Spotlight."""
    from lib import convert as cv

    monkeypatch.setattr(cv.sys, "platform", "darwin")
    monkeypatch.setattr(cv, "KEYNOTE_APPS", [tmp_path / "missing.app"])
    monkeypatch.setattr(cv, "MAC_APP_DIRS", [])
    monkeypatch.setattr(cv, "_soffice", lambda: None)
    fake_tool(fake_bin, "osascript", "pass")
    fake_tool(fake_bin, "mdfind", """import sys
if "com.apple.iWork.Keynote" in sys.argv[1]:
    print("/Applications/Keynote Creator Studio.app")
""")
    assert cv._keynote_app() == "/Applications/Keynote Creator Studio.app"
    assert cv.available(".pptx") == ["keynote"]
    assert cv.report()[0] == "keynote: /Applications/Keynote Creator Studio.app (used, #1)"
    assert "soffice: not found" in cv.report()


def test_no_converter_message(tmp_path, fake_bin):
    f = tmp_path / "old.ppt"
    f.write_bytes(b"\xd0\xcf\x11\xe0")
    with pytest.raises(ex.ExtractError, match="Keynote, PowerPoint or LibreOffice.*export it as PDF"):
        ex.derive(f)


def test_converter_output_must_be_pdf(tmp_path, fake_bin):
    from lib import convert as cv

    fake_tool(fake_bin, "soffice", SOFFICE.replace('b"%PDF-1.4 by soffice from "', 'b"not a pdf "'))
    f = tmp_path / "x.ppt"
    f.write_bytes(b"\xd0\xcf\x11\xe0")
    with pytest.raises(cv.ConvertError, match="produced no PDF"):
        cv.to_pdf(f)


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


def entries(vault):
    return {e["name"]: e for e in json.loads((vault / ".raw/manifest.json").read_text())["files"].values()}


def test_capture_kinds(decks):
    e = entries(decks[0])
    assert e["CH04.pptx"]["kind"] == "slides" and e["Topic 17 Wind and Deserts.ppt"]["kind"] == "slides"
    assert e["lab.docx"]["kind"] == "document"


def test_extract_pending_commit_and_idempotent(decks):
    vault, v = decks
    dry = ex.extract_pending(v, dry_run=True)
    assert {(p["name"], p["how"]) for p in dry.planned} == {
        ("CH04.pptx", "text + PDF via soffice"), ("Topic 17 Wind and Deserts.ppt", "PDF via soffice"), ("lab.docx", "text")}
    res = ex.extract_pending(v)
    assert not res.failed and len(res.extracted) == 3
    e = entries(vault)
    deck = e["CH04.pptx"]
    assert deck["text"] == deck["file"] + ".txt" and deck["pdf"] == deck["file"] + ".pdf" and deck["pdf_by"] == "soffice"
    assert (vault / deck["text"]).read_text().startswith("## Slide 1")
    assert e["Topic 17 Wind and Deserts.ppt"]["pdf"].endswith(".ppt.pdf") and "text" not in e["Topic 17 Wind and Deserts.ppt"]
    assert "pdf" not in e["lab.docx"]  # documents: text only
    assert "Akasha-Operation: extract" in git(vault, "log", "-1", "--format=%B")
    assert git(vault, "status", "--porcelain", "--", ".raw") == ""
    again = ex.extract_pending(v)
    assert not (again.extracted or again.failed) and again.commit is None


def test_no_converter_then_converter_appears(fixture_vault, fake_bin):
    inbox = fixture_vault / "inbox"
    make_pptx_with_pictures(inbox / "CH04.pptx")
    (inbox / "Topic 17.ppt").write_bytes(b"\xd0\xcf\x11\xe0 old")
    v = vault_mod.open_vault(fixture_vault)
    first = cap.capture(v)
    assert [f["name"] for f in first.extract.failed] == ["Topic 17.ppt"]
    e = entries(fixture_vault)
    deck = e["CH04.pptx"]
    assert "pdf" not in deck and deck["pictures"] == [deck["file"] + ".slide1-1.png"]
    assert f"Pictures on this slide: {deck['file']}.slide1-1.png" in (fixture_vault / deck["text"]).read_text()
    assert "unreadable" not in e["Topic 17.ppt"] and e["Topic 17.ppt"]["extract_error"]
    quiet = cap.capture(v)  # reported once, not on every capture
    assert not quiet.extract.failed and not quiet.extract.extracted
    fake_tool(fake_bin, "soffice", SOFFICE)  # the user installs LibreOffice
    later = cap.capture(v)
    assert {x["name"] for x in later.extract.extracted} == {"CH04.pptx", "Topic 17.ppt"}
    e = entries(fixture_vault)
    assert e["CH04.pptx"]["pdf"] and e["Topic 17.ppt"]["pdf"] and "extract_error" not in e["Topic 17.ppt"]


def test_failed_conversion_recorded_and_retry(fixture_vault, fake_bin):
    fake_tool(fake_bin, "soffice", "import sys; sys.stderr.write('source file could not be loaded'); sys.exit(1)")
    make_pptx(fixture_vault / "inbox" / "CH04.pptx", [["Wind and deserts", "Deflation removes fine particles"]])
    v = vault_mod.open_vault(fixture_vault)
    cap.capture(v)
    deck = entries(fixture_vault)["CH04.pptx"]
    assert deck["text"] and "pdf" not in deck and "could not be loaded" in deck["pdf_error"]
    assert not cap.capture(v).extract.extracted  # not retried on every capture
    fake_tool(fake_bin, "soffice", SOFFICE)
    assert ex.extract_pending(v, retry=True).extracted
    assert entries(fixture_vault)["CH04.pptx"]["pdf"]


def test_old_manifest_pdf_in_text_field_migrated(decks):
    vault, v = decks
    path = vault / ".raw/manifest.json"
    data = json.loads(path.read_text())
    h, entry = next((h, e) for h, e in data["files"].items() if e["name"] == "Topic 17 Wind and Deserts.ppt")
    (vault / (entry["file"] + ".pdf")).write_bytes(b"%PDF old style")
    entry["text"] = entry["file"] + ".pdf"
    path.write_text(json.dumps(data))
    ex.extract_pending(v)
    e = entries(vault)["Topic 17 Wind and Deserts.ppt"]
    assert e["pdf"].endswith(".ppt.pdf") and "text" not in e


def test_quote_check_uses_extracted_text(decks):
    vault, v = decks
    ex.extract_pending(v)
    e = entries(vault)["CH04.pptx"]
    s = schema.load()

    def plan(quote, path="wiki/sources/ch04.md"):
        page = (f'---\ntype: source\ntitle: CH04\nstatus: ingested\ncreated: 2026-12-06\nupdated: 2026-12-06\ntags: []\n'
                f'generated: true\nraw: "{e["hash"]}"\norigin: "inbox:CH04.pptx"\nkind: slides\n---\n# CH04\n\n'
                f'- Point\n  > "{quote}"\n')
        return {"operation": "ingest", "log": "x", "pages": [{"action": "create", "path": path, "content": page}]}

    assert plan_mod.validate_plan(plan("Deflation removes fine particles"), v, s)
    with pytest.raises(plan_mod.PlanError, match="quote not found verbatim"):
        plan_mod.validate_plan(plan("Deflation removes all particles"), v, s)


def test_capture_extracts_automatically(fixture_vault, fake_soffice):
    inbox = fixture_vault / "inbox"
    make_pptx(inbox / "CH04.pptx", [["Wind and deserts", "Deflation removes fine particles"]])
    v = vault_mod.open_vault(fixture_vault)
    first = cap.capture(v)
    assert [x["name"] for x in first.extract.extracted] == ["CH04.pptx"] and first.extract.commit
    (inbox / "Topic 18 Shorelines.ppt").write_bytes(b"\xd0\xcf\x11\xe0 old binary 18")
    cap.capture(v, extract=False)
    nothing_new = cap.capture(v)
    assert nothing_new.new == [] and [x["name"] for x in nothing_new.extract.extracted] == ["Topic 18 Shorelines.ppt"]
    assert cap.capture(v).extract.extracted == []


def test_capture_cli_reports_extraction(fixture_vault, fake_soffice):
    make_pptx(fixture_vault / "inbox" / "CH04.pptx", [["Wind and deserts", "Deflation removes fine particles"]])
    env = {"PATH": os.environ["PATH"]}
    dry = run("capture", "--dry-run", cwd=fixture_vault, env=env)
    assert "text will also be extracted" in dry.stdout
    out = run("capture", cwd=fixture_vault, env=env)
    assert out.returncode == 0 and "readable copies of CH04.pptx: text, PDF via soffice" in out.stdout
    assert "extract commit " in out.stdout


def test_cli_extract_and_pending(decks, fake_bin):
    vault, _ = decks
    env = {"PATH": os.environ["PATH"]}
    out = run("pending", cwd=vault, env=env)
    assert "CH04.pptx)  (run akashactl extract)" in out.stdout
    (fake_bin / "soffice").unlink()  # no converter: the .ppt can't be read
    out = run("extract", cwd=vault, env=env)
    assert out.returncode == 1 and "failed" in out.stdout and "extracted" in out.stdout and "commit " in out.stdout
    assert "export it as PDF" in out.stdout
    pending = run("pending", cwd=vault, env=env).stdout
    assert "text: .raw/" in pending and "unreadable:" in pending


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
    d = ex.derive(pptx)  # a real .pptx through the real chain: exact text plus a rendered PDF
    assert b"Wave refraction concentrates energy on headlands" in d.text and d.pdf.startswith(b"%PDF")
    assert d.converter == "soffice"
    if shutil.which("pdftotext"):
        pdf = tmp_path / "out.pdf"
        pdf.write_bytes(data)
        words = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout
        assert "Wave refraction" in words
