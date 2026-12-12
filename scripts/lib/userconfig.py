"""Per-user settings for capture and automation (Phase 7), kept OUTSIDE the vault.

The vault may be synced (Google Drive, iCloud), so secrets never go in akasha.json. They live in
~/.config/akasha/config.json (override with AKASHA_CONFIG), which must not be readable by other users:

    {
      "vault": "/Users/me/Vault",              # used by the bot and scheduled jobs
      "telegram": {"token": "123:abc", "chat_id": 42},
      "instagram_cookies": "/Users/me/.config/akasha/instagram-cookies.txt",
      "whisper_model": "base"                  # optional: transcribe reel audio when there is no caption
    }
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

__all__ = ["ConfigError", "config_path", "load", "save"]


class ConfigError(Exception):
    pass


def config_path() -> Path:
    override = os.environ.get("AKASHA_CONFIG")
    return Path(override).expanduser() if override else Path.home() / ".config" / "akasha" / "config.json"


def load() -> dict:
    path = config_path()
    if not path.is_file():
        return {}
    mode = path.stat().st_mode
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise ConfigError(f"{path} is readable by other users; run: chmod 600 {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise ConfigError(f"{path}: {e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: expected a JSON object")
    return data


def save(data: dict) -> Path:
    """Write the config with owner-only permissions (0600), creating ~/.config/akasha (0700)."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return path
