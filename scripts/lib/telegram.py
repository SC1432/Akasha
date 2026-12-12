"""Telegram capture bot (Phase 7): phone share sheet -> private bot -> inbox/ -> capture (-> fetch).

Standard library only; long-polls the Bot API. It answers exactly one chat, the one paired with a
one-time code, and ignores everyone else. The token and chat id live in the user config
(~/.config/akasha/config.json, mode 0600), never in the vault.

Messages:
- links: saved as .url, captured, then fetched right away; on failure the bot asks for a screenshot
- photos and files: saved as-is (with any caption as a note), captured
- plain text: saved as a note, captured
- /status: the session brief; /digest: this week's digest; /help
Nothing here writes wiki pages: ingest still happens in Claude Code with a dry run.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import capture as capture_mod
from . import userconfig
from .drop import DropError, drop_bytes, drop_text, drop_url
from .fetch import fetch_pending
from .vault import Vault, VaultError

__all__ = ["TelegramError", "Telegram", "Bot", "pair", "chunks", "OFFSET_FILE"]

API_BASE = "https://api.telegram.org"
URL_RE = re.compile(r"https?://[^\s<>\"']+")
OFFSET_FILE = ".akasha/telegram-offset"
MAX_MESSAGE = 4096
MAX_DOWNLOAD = 20 * 1024 * 1024  # Bot API limit for getFile downloads
HELP = ("Send me links, photos, screenshots, files or notes and I'll put them in your Akasha inbox.\n"
        "Links are fetched right away; if a fetch fails, send a screenshot instead.\n"
        "/status shows your brief, /digest this week's digest.")


class TelegramError(Exception):
    pass


def chunks(text: str, size: int = MAX_MESSAGE) -> list[str]:
    """Split on line breaks so each piece fits in one Telegram message."""
    out, current = [], ""
    for line in text.splitlines(keepends=True):
        while len(line) > size:
            out.append(line[:size])
            line = line[size:]
        if len(current) + len(line) > size:
            out.append(current)
            current = ""
        current += line
    if current.strip():
        out.append(current)
    return out or [""]


class Telegram:
    def __init__(self, token: str, base: str | None = None):
        if not token or not re.fullmatch(r"\d+:[\w-]{20,}", token):
            raise TelegramError("the bot token looks wrong (expected '<digits>:<letters>' from @BotFather)")
        self.token = token
        self.base = (base or os.environ.get("AKASHA_TELEGRAM_API") or API_BASE).rstrip("/")

    def call(self, method: str, params: dict | None = None, timeout: float = 70):
        body = json.dumps(params or {}).encode("utf-8")
        req = urllib.request.Request(f"{self.base}/bot{self.token}/{method}", data=body,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read().decode("utf-8")).get("description", "")
            except (ValueError, OSError):
                detail = ""
            raise TelegramError(f"Telegram {method} failed: HTTP {e.code} {detail}".strip()) from e
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            raise TelegramError(f"Telegram {method} failed: {getattr(e, 'reason', e)}") from e
        if not data.get("ok"):
            raise TelegramError(f"Telegram {method} failed: {data.get('description', 'unknown error')}")
        return data.get("result")

    def send(self, chat_id: int, text: str, html: bool = False) -> None:
        for piece in chunks(text):
            params = {"chat_id": chat_id, "text": piece, "disable_web_page_preview": True}
            if html:
                params["parse_mode"] = "HTML"
            self.call("sendMessage", params)

    def download(self, file_id: str) -> tuple[bytes, str]:
        info = self.call("getFile", {"file_id": file_id})
        size, path = info.get("file_size", 0), info.get("file_path")
        if not path or size > MAX_DOWNLOAD:
            raise TelegramError("the file is too large for a bot to download (20 MB limit); save it on a computer instead")
        req = urllib.request.Request(f"{self.base}/file/bot{self.token}/{path}")
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return resp.read(MAX_DOWNLOAD + 1), path
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise TelegramError(f"couldn't download the file: {getattr(e, 'reason', e)}") from e


class Bot:
    def __init__(self, vault: Vault, tg: Telegram, chat_id: int, settings: dict | None = None, log=print):
        self.vault, self.tg, self.chat_id, self.settings, self.log = vault, tg, int(chat_id), settings or {}, log

    # --- polling ---------------------------------------------------------------------

    def _offset_path(self) -> Path:
        return self.vault.root / OFFSET_FILE

    def _load_offset(self) -> int | None:
        try:
            return int(self._offset_path().read_text().strip())
        except (OSError, ValueError):
            return None

    def _save_offset(self, offset: int) -> None:
        path = self._offset_path()
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"{offset}\n")

    def poll_once(self, timeout: int = 50) -> int:
        params = {"timeout": timeout, "allowed_updates": ["message"]}
        offset = self._load_offset()
        if offset is not None:
            params["offset"] = offset
        updates = self.tg.call("getUpdates", params, timeout=timeout + 20) or []
        for update in updates:
            self._save_offset(update["update_id"] + 1)  # saved first: a crashing message is never retried forever
            message = update.get("message")
            if message:
                try:
                    self.handle(message)
                except Exception as e:  # keep the bot alive; tell the user
                    self.log(f"error handling message: {e}")
                    self._reply(f"Something went wrong saving that: {e}")
        return len(updates)

    def run(self) -> None:
        delay = 5
        while True:
            try:
                self.poll_once()
                delay = 5
            except TelegramError as e:
                self.log(f"{e}; retrying in {delay}s")
                time.sleep(delay)
                delay = min(delay * 2, 300)

    # --- messages --------------------------------------------------------------------

    def _reply(self, text: str, html: bool = False) -> None:
        self.tg.send(self.chat_id, text, html=html)

    def handle(self, message: dict) -> None:
        if message.get("chat", {}).get("id") != self.chat_id:
            self.log(f"ignored a message from chat {message.get('chat', {}).get('id')}")
            return
        text = (message.get("text") or "").strip()
        if text.startswith("/"):
            return self._command(text.split()[0].split("@")[0].lower())
        saved: list[str] = []
        if message.get("photo"):
            photo = max(message["photo"], key=lambda p: p.get("file_size", 0) or p.get("width", 0))
            data, path = self.tg.download(photo["file_id"])
            saved.append(drop_bytes(self.vault, data, Path(path).name or "photo.jpg").name)
        if message.get("document"):
            doc = message["document"]
            data, path = self.tg.download(doc["file_id"])
            saved.append(drop_bytes(self.vault, data, doc.get("file_name") or Path(path).name).name)
        caption = (message.get("caption") or "").strip()
        body = text or caption
        urls = URL_RE.findall(body)
        leftover = " ".join(URL_RE.sub(" ", body).split())
        for url in urls:  # a comment sent with links travels inside each link file, not as its own source
            saved.append(drop_url(self.vault, url.rstrip(".,;)"), note=leftover or None).name)
        if leftover and not urls:
            saved.append(drop_text(self.vault, leftover, hint=leftover[:40]).name)
        if not saved:
            return self._reply("I can save links, photos, files and text. That message had none of those.")
        self._after_save(saved, bool(urls))

    def _after_save(self, saved: list[str], has_links: bool) -> None:
        try:
            result = capture_mod.capture(self.vault)
        except (VaultError, capture_mod.CaptureError) as e:
            return self._reply(f"Saved to your inbox ({len(saved)} item{'s' * (len(saved) != 1)}). "
                               f"Capture will happen later ({e}).")
        new_links = [e["hash"] for e in result.new if e.get("fetch") == "pending"]
        lines = [f"Saved {len(saved)} item{'s' * (len(saved) != 1)} to your inbox."]
        for link in new_links:
            fetched = fetch_pending(self.vault, only=link, settings=self.settings)
            for f in fetched.fetched:
                lines.append(f"Fetched: {f['title']} ({f['via']}).")
            for f in fetched.failed:
                lines.append(f"Couldn't fetch {f['url']}: {f['reason']}. "
                             "Send a screenshot (or paste the text) and I'll save that instead.")
        if has_links and not new_links:
            lines.append("That link was already saved.")
        lines.append("Run /akasha:ingest in Claude Code to turn it into wiki pages.")
        self._reply("\n".join(lines))

    def _command(self, cmd: str) -> None:
        from .digest import weekly
        from .pages import load_pages
        from .projects import render_brief
        import datetime

        if cmd in ("/start", "/help"):
            return self._reply(HELP)
        if cmd == "/status":
            log_path = self.vault.root / "wiki" / "log.md"
            log_text = log_path.read_text(encoding="utf-8") if log_path.is_file() else ""
            return self._reply(render_brief(self.vault, load_pages(self.vault), log_text,
                                            datetime.datetime.now().astimezone()))
        if cmd == "/digest":
            return self._reply(weekly(self.vault, datetime.datetime.now().astimezone(), html=True), html=True)
        return self._reply(f"Unknown command {cmd}. " + HELP)


def pair(tg: Telegram, settings: dict, wait_seconds: int = 300, log=print, code: str | None = None) -> int:
    """Print a one-time code; the first chat that sends `/pair CODE` becomes the only allowed chat."""
    code = code or f"{secrets.randbelow(10**6):06d}"
    log(f"Send this to your bot from your phone:  /pair {code}   (waiting up to {wait_seconds // 60} min)")
    deadline = time.monotonic() + wait_seconds
    offset = None
    while time.monotonic() < deadline:
        params = {"timeout": 20, "allowed_updates": ["message"]}
        if offset is not None:
            params["offset"] = offset
        for update in tg.call("getUpdates", params, timeout=40) or []:
            offset = update["update_id"] + 1
            msg = update.get("message") or {}
            if (msg.get("text") or "").strip() == f"/pair {code}":
                chat_id = msg["chat"]["id"]
                tg.call("getUpdates", {"offset": offset, "timeout": 0})  # acknowledge, so the bot won't replay it
                settings.setdefault("telegram", {})["chat_id"] = chat_id
                userconfig.save(settings)
                tg.send(chat_id, "Paired with Akasha. " + HELP)
                return chat_id
    raise TelegramError("no matching /pair message arrived in time; run `akashactl bot pair` again")
