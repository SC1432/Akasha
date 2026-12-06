"""launchd agents for the Mac (Phase 7): the Telegram bot and the morning and weekly digests.

`akashactl schedule print` shows the plists; `install` writes them to ~/Library/LaunchAgents and loads
them with launchctl; `uninstall` reverses that. Jobs run the akashactl that installed them, with the
Python that installed them: launchd's default `python3` is macOS's 3.9, which can't run Akasha.
After a plugin update the install path changes, so run `akashactl schedule install` again.
"""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

__all__ = ["ScheduleError", "agents", "agents_dir", "install", "uninstall", "LABELS"]

LABELS = {"bot": "com.akasha.bot", "morning": "com.akasha.morning", "weekly": "com.akasha.weekly"}
PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
WEEKDAYS = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}


class ScheduleError(Exception):
    pass


def agents_dir() -> Path:
    return Path(os.environ.get("AKASHA_LAUNCH_AGENTS") or Path.home() / "Library" / "LaunchAgents")


def _hm(value: str) -> tuple[int, int]:
    try:
        hour, minute = (int(x) for x in value.split(":"))
        if 0 <= hour < 24 and 0 <= minute < 60:
            return hour, minute
    except ValueError:
        pass
    raise ScheduleError(f"time {value!r} must be HH:MM")


def agents(vault: Path, script: Path, morning: str = "07:40", weekly: str = "sun 18:10",
           include_bot: bool = True) -> dict[str, dict]:
    """label -> plist dict."""
    vault, script = Path(vault).resolve(), Path(script).resolve()
    logs = Path.home() / "Library" / "Logs" / "akasha"
    base = [sys.executable, "-I", str(script)]
    # ~/.local/bin is where pipx puts command-line tools such as Whisper (`pipx install openai-whisper`).
    env = {"PATH": f"{Path.home() / '.local' / 'bin'}:{PATH}", "PYTHONIOENCODING": "utf-8"}
    if os.environ.get("AKASHA_CONFIG"):
        env["AKASHA_CONFIG"] = os.environ["AKASHA_CONFIG"]

    def job(name: str, args: list[str], **extra) -> dict:
        return {"Label": LABELS[name], "ProgramArguments": [*base, *args, "--vault", str(vault)],
                "WorkingDirectory": str(vault), "EnvironmentVariables": env,
                "StandardOutPath": str(logs / f"{name}.log"), "StandardErrorPath": str(logs / f"{name}.log"), **extra}

    hour, minute = _hm(morning)
    day, _, at = weekly.partition(" ")
    if day.lower()[:3] not in WEEKDAYS:
        raise ScheduleError(f"weekly {weekly!r} must look like 'sun 18:10'")
    whour, wminute = _hm(at)
    out = {
        LABELS["morning"]: job("morning", ["digest", "morning", "--send"],
                               StartCalendarInterval={"Hour": hour, "Minute": minute}),
        LABELS["weekly"]: job("weekly", ["digest", "weekly", "--send"],
                              StartCalendarInterval={"Weekday": WEEKDAYS[day.lower()[:3]], "Hour": whour, "Minute": wminute}),
    }
    if include_bot:
        out[LABELS["bot"]] = job("bot", ["bot", "run"], RunAtLoad=True, KeepAlive=True, ThrottleInterval=30)
    return out


def _launchctl(*args: str) -> subprocess.CompletedProcess | None:
    if os.environ.get("AKASHA_NO_LAUNCHCTL"):
        return None
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def install(plists: dict[str, dict]) -> list[Path]:
    if sys.platform != "darwin" and not os.environ.get("AKASHA_LAUNCH_AGENTS"):
        raise ScheduleError("scheduling uses launchd, which is macOS only (ADR: Mac-only host)")
    folder = agents_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (Path.home() / "Library" / "Logs" / "akasha").mkdir(parents=True, exist_ok=True)
    written = []
    uid = str(os.getuid())
    for label, plist in plists.items():
        path = folder / f"{label}.plist"
        _launchctl("bootout", f"gui/{uid}/{label}")  # reload cleanly if an older version is loaded
        with open(path, "wb") as f:
            plistlib.dump(plist, f)
        done = _launchctl("bootstrap", f"gui/{uid}", str(path))
        if done is not None and done.returncode != 0:
            raise ScheduleError(f"launchctl couldn't load {label}: {done.stderr.strip()}")
        written.append(path)
    return written


def uninstall() -> list[Path]:
    removed = []
    uid = str(os.getuid())
    for label in LABELS.values():
        path = agents_dir() / f"{label}.plist"
        if path.exists():
            _launchctl("bootout", f"gui/{uid}/{label}")
            path.unlink()
            removed.append(path)
    return removed
