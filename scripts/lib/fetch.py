"""akashactl fetch: turn captured links (fetch: pending) into text files in inbox/, then capture them.

Fetchers, chosen by URL:
- YouTube: caption track (manual first, then automatic) via `yt-dlp -J`, downloaded as VTT, flattened.
- Instagram: post caption via `yt-dlp -J` with a throwaway account's cookies; optional Whisper
  transcript of the audio when there is no caption.
- Anything else: the page's readable text, via trafilatura when installed, else a stdlib extractor.

Fetched text is untrusted content like any capture: it only enters the wiki through source-reader,
a plan and a dry run. Each file starts with `<!-- akasha-origin: URL link=HASH -->` so capture records
where it came from and marks the link done. A failure leaves the link pending; the Telegram bot then
asks for a screenshot.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

from . import capture as capture_mod
from .drop import drop_bytes
from .pages import load_manifest
from .vault import Vault

__all__ = ["FetchError", "FetchResult", "classify", "fetch_url", "fetch_pending", "vtt_to_text", "extract_html"]

USER_AGENT = "Mozilla/5.0 (compatible; akasha-fetch/0.1; personal knowledge capture)"
MAX_PAGE_BYTES = 5 * 1024 * 1024
MIN_TEXT_CHARS = 200
# Bot checks and login walls that some sites serve to scripts instead of the page (seen live: PyPI's
# "Client Challenge"). Saving one would capture junk, so they count as a failed fetch.
WALL_RE = re.compile(
    r"client challenge|just a moment|attention required|verify (that )?you are (a )?human|are you a robot|"
    r"captcha|enable javascript|javascript is (disabled|required)|access denied|request blocked|"
    r"checking your browser|log in to (see|continue)|sign in to continue|unusual traffic", re.I)
WALL_CHECK_CHARS = 3000  # a real article is longer; only short pages are judged by these phrases
TIMEOUT = 30
YTDLP_TIMEOUT = 180


class FetchError(Exception):
    pass


@dataclass
class FetchResult:
    fetched: list[dict] = field(default_factory=list)  # {link, url, via, title, inbox}
    failed: list[dict] = field(default_factory=list)   # {link, url, via, reason}
    planned: list[dict] = field(default_factory=list)  # dry run: {link, url, via}
    capture: object | None = None


def classify(url: str) -> str:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.").removeprefix("m.")
    if host in ("youtube.com", "youtu.be", "music.youtube.com") or host.endswith(".youtube.com"):
        return "youtube"
    if host in ("instagram.com", "instagr.am"):
        return "instagram"
    return "web"


# --- web ------------------------------------------------------------------------------------


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg", "button", "iframe"}
    BLOCK = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre", "td", "dd", "dt", "figcaption"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.title = ""
        self.og_title = ""
        self.in_title = False
        self.blocks: list[str] = []
        self.current: list[str] = []
        self.in_pre = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "title":
            self.in_title = True
        elif tag == "meta":
            a = dict(attrs)
            if a.get("property") == "og:title" and a.get("content"):
                self.og_title = a["content"].strip()
        elif tag == "pre":
            self._flush()
            self.in_pre += 1
        elif tag == "br" and self.in_pre:
            self.current.append("\n")
        elif tag in self.BLOCK or tag == "br":
            self._flush()

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag == "title":
            self.in_title = False
        elif tag == "pre" and self.in_pre:
            self._flush()
            self.in_pre -= 1
        elif tag in self.BLOCK:
            self._flush()

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self.current.append(data)

    def _flush(self):
        if self.in_pre:  # code and preformatted text keep their line breaks
            text = "\n".join(line.rstrip() for line in "".join(self.current).splitlines()).strip("\n")
        else:
            text = " ".join("".join(self.current).split())
        if text:
            self.blocks.append(text)
        self.current = []


def extract_html(raw: str) -> tuple[str, str]:
    parser = _TextExtractor()
    parser.feed(raw)
    parser.close()
    parser._flush()
    title = (parser.og_title or " ".join(parser.title.split())).strip()
    blocks = [b for b in parser.blocks if len(b) > 1]
    return title, "\n\n".join(blocks)


def _http_get(url: str, limit: int = MAX_PAGE_BYTES) -> tuple[bytes, str]:
    if urlparse(url).scheme not in ("http", "https"):
        raise FetchError(f"only http(s) links can be fetched: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = resp.read(limit + 1)
            ctype = resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        raise FetchError(f"the site answered HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise FetchError(f"couldn't reach the site ({getattr(e, 'reason', e)})") from e
    if len(data) > limit:
        raise FetchError("the page is larger than 5 MB")
    return data, ctype


def _decode(data: bytes, ctype: str) -> str:
    m = re.search(r"charset=([\w-]+)", ctype or "", re.I) or re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', data[:4096], re.I)
    charset = m.group(1) if m else "utf-8"
    if isinstance(charset, bytes):
        charset = charset.decode("ascii", "ignore")
    try:
        return data.decode(charset, errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


def fetch_web(url: str) -> tuple[str, str, str]:
    try:
        import trafilatura  # optional; better extraction of the main article
    except ImportError:
        trafilatura = None
    data, ctype = _http_get(url)
    if ctype and not re.search(r"text/html|application/xhtml|text/plain", ctype, re.I):
        raise FetchError(f"not a web page ({ctype.split(';')[0]}); download it and send the file instead")
    raw = _decode(data, ctype)
    if "text/plain" in (ctype or ""):
        title, text, via = urlparse(url).path.rsplit("/", 1)[-1] or url, raw, "web (plain text)"
    elif trafilatura is not None:
        text = trafilatura.extract(raw, url=url) or ""
        title = extract_html(raw)[0]
        via = "web (trafilatura)"
    else:
        title, text = extract_html(raw)
        via = "web"
    if WALL_RE.search(title or "") or (len(text) < WALL_CHECK_CHARS and WALL_RE.search(text)):
        raise FetchError("the site showed a bot check or login wall instead of the page")
    if len(text.strip()) < MIN_TEXT_CHARS:
        raise FetchError("the page had almost no readable text (it may need JavaScript or a login)")
    return title or url, text.strip(), via


# --- yt-dlp based ---------------------------------------------------------------------------


def _ytdlp_info(url: str, cookies: str | None = None) -> dict:
    exe = shutil.which("yt-dlp")
    if exe is None:
        raise FetchError("yt-dlp isn't installed (brew install yt-dlp)")
    cmd = [exe, "-J", "--skip-download", "--no-warnings", "--no-playlist"]
    if cookies:
        if not Path(cookies).expanduser().is_file():
            raise FetchError(f"cookies file {cookies} not found")
        cmd += ["--cookies", str(Path(cookies).expanduser())]
    try:
        out = subprocess.run([*cmd, url], capture_output=True, text=True, timeout=YTDLP_TIMEOUT)
    except subprocess.TimeoutExpired as e:
        raise FetchError("yt-dlp timed out") from e
    if out.returncode != 0:
        last = (out.stderr.strip().splitlines() or ["unknown error"])[-1]
        raise FetchError(f"yt-dlp failed: {last[:200]}")
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError as e:
        raise FetchError("yt-dlp returned no usable data") from e


def vtt_to_text(vtt: str) -> str:
    """Flatten WebVTT captions: drop headers, timings and tags, and the repeats that auto-captions roll."""
    lines, seen_last = [], None
    for line in vtt.splitlines():
        line = line.strip()
        if not line or line == "WEBVTT" or "-->" in line or line.isdigit() or line.startswith(("Kind:", "Language:", "NOTE")):
            continue
        line = html.unescape(re.sub(r"<[^>]+>", "", line)).strip()
        if line and line != seen_last:
            lines.append(line)
            seen_last = line
    # Auto-captions repeat the previous line as the start of the next cue; keep each sentence once.
    out: list[str] = []
    for line in lines:
        if out and line.startswith(out[-1]):
            out[-1] = line
        elif not out or not out[-1].endswith(line):
            out.append(line)
    return " ".join(out)


def _pick_track(info: dict) -> str | None:
    for key in ("subtitles", "automatic_captions"):
        tracks = info.get(key) or {}
        for lang in sorted(tracks, key=lambda l: (l != "en", not l.startswith("en"), l)):
            if not lang.startswith("en"):
                continue
            for fmt in tracks[lang]:
                if fmt.get("ext") == "vtt" and fmt.get("url"):
                    return fmt["url"]
    return None


def fetch_youtube(url: str) -> tuple[str, str, str]:
    info = _ytdlp_info(url)
    track = _pick_track(info)
    if track is None:
        raise FetchError("the video has no English captions")
    data, _ = _http_get(track)
    text = vtt_to_text(data.decode("utf-8", errors="replace"))
    if len(text) < 50:
        raise FetchError("the captions were empty")
    header = f"Channel: {info.get('channel') or info.get('uploader') or 'unknown'}"
    desc = (info.get("description") or "").strip()
    body = header + ("\n\nDescription:\n" + desc if desc else "") + "\n\nTranscript (captions):\n" + text
    return info.get("title") or url, body, "youtube captions (yt-dlp)"


def _whisper(url: str, cookies: str | None, model: str) -> str:
    ytdlp, whisper = shutil.which("yt-dlp"), shutil.which("whisper")
    if not (ytdlp and whisper):
        raise FetchError("Whisper fallback needs yt-dlp and openai-whisper installed")
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [ytdlp, "-x", "--audio-format", "m4a", "-o", f"{tmp}/audio.%(ext)s", "--no-playlist"]
        if cookies:
            cmd += ["--cookies", str(Path(cookies).expanduser())]
        if subprocess.run([*cmd, url], capture_output=True, timeout=YTDLP_TIMEOUT).returncode != 0:
            raise FetchError("couldn't download the audio for transcription")
        audio = next(Path(tmp).glob("audio.*"), None)
        if audio is None:
            raise FetchError("no audio downloaded")
        done = subprocess.run([whisper, str(audio), "--model", model, "--output_format", "txt", "--output_dir", tmp,
                               "--fp16", "False"], capture_output=True, timeout=1800)
        txt = Path(tmp) / f"{audio.stem}.txt"
        if done.returncode != 0 or not txt.is_file():
            raise FetchError("Whisper couldn't transcribe the audio")
        return txt.read_text(encoding="utf-8").strip()


def fetch_instagram(url: str, cookies: str | None = None, whisper_model: str | None = None) -> tuple[str, str, str]:
    info = _ytdlp_info(url, cookies)
    caption = (info.get("description") or "").strip()
    author = info.get("uploader") or info.get("channel") or "unknown"
    if caption:
        return info.get("title") or f"Instagram post by {author}", f"Author: {author}\n\nCaption:\n{caption}", "instagram caption (yt-dlp)"
    if whisper_model:
        transcript = _whisper(url, cookies, whisper_model)
        if transcript:
            return info.get("title") or f"Instagram reel by {author}", f"Author: {author}\n\nTranscript (Whisper {whisper_model}):\n{transcript}", "instagram audio (whisper)"
    raise FetchError("the post has no caption to save")


def fetch_url(url: str, settings: dict | None = None) -> tuple[str, str, str]:
    """(title, text, via) or FetchError."""
    settings = settings or {}
    kind = classify(url)
    if kind == "youtube":
        return fetch_youtube(url)
    if kind == "instagram":
        return fetch_instagram(url, settings.get("instagram_cookies"), settings.get("whisper_model"))
    return fetch_web(url)


def _render(url: str, link: str, title: str, text: str, via: str, today: str, note: str = "") -> bytes:
    title = " ".join(title.split())[:200]
    note_line = f"Your note when saving: {note}\n" if note else ""
    return (f"<!-- akasha-origin: {url} link={link} -->\n# {title}\n\nSource: {url}\nFetched: {today} via {via}\n"
            f"{note_line}\n{text.strip()}\n").encode("utf-8")


def _link_note(vault: Vault, entry: dict) -> str:
    """The comment saved with a link by `drop_url` (an [Akasha] Note= line in the .url file), if any."""
    import configparser

    path = vault.root / entry.get("file", "")
    if path.suffix != ".url" or not path.is_file():
        return ""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(path.read_text(encoding="utf-8-sig", errors="replace"))
    except configparser.Error:
        return ""
    return parser.get("Akasha", "Note", fallback="").replace("%%", "%").strip()


def fetch_pending(vault: Vault, only: str | None = None, dry_run: bool = False, capture_after: bool = True,
                  settings: dict | None = None, today: str | None = None) -> FetchResult:
    import datetime

    today = today or datetime.date.today().isoformat()
    result = FetchResult()
    for digest, entry in sorted(load_manifest(vault).items(), key=lambda kv: kv[1].get("captured", "")):
        if entry.get("fetch") != "pending" or (only and not digest.startswith(only)):
            continue
        url = entry.get("origin") or ""
        via = classify(url)
        if dry_run:
            result.planned.append({"link": digest, "url": url, "via": via})
            continue
        try:
            title, text, how = fetch_url(url, settings)
        except FetchError as e:
            result.failed.append({"link": digest, "url": url, "via": via, "reason": str(e)})
            continue
        path = drop_bytes(vault, _render(url, digest, title, text, how, today, _link_note(vault, entry)), f"{title[:40]}.md")
        result.fetched.append({"link": digest, "url": url, "via": how, "title": title,
                               "inbox": path.relative_to(vault.root).as_posix()})
    if result.fetched and capture_after:
        result.capture = capture_mod.capture(vault)
    return result
