"""Which version each model alias of the picker runs now: read from Claude Code's own transcripts, not kept by hand.

`--model opus` always runs the newest Opus; Claude Code writes the full id (claude-opus-5-6) in every reply it records.
The newest version seen per family in recent transcripts names the picker's entry ("Opus 5.6"), so a new model shows up
by itself, the first time a session runs it. Until a family is seen, its name is FALLBACK's. Read every ten minutes at
most, from the tail of the newest transcripts only.
"""
import re, threading, time
from pathlib import Path

from hub_base import HOME

FAMILIES = {"opus": "Opus", "fable": "Fable", "sonnet": "Sonnet", "haiku": "Haiku"}
FALLBACK = {"opus": "5.6", "fable": "5.2", "sonnet": "5.5", "haiku": "5.5"}  # what was newest when this was written
MODEL = re.compile(rb'"model"\s*:\s*"claude-(opus|fable|sonnet|haiku)-(\d{1,2})-(\d{1,2})(?![\d-]{2})')
EVERY, FILES, TAIL, DAYS = 600, 60, 256 * 1024, 14
_lock = threading.Lock()
_cache = {"at": 0.0, "versions": None}


def seen(root=None, now=None) -> dict:
    """{family: (major, minor)} of the newest version in the newest transcripts under `root`."""
    root = Path(root or HOME / ".claude" / "projects")
    now = now or time.time()
    files = []
    try:
        for path in root.glob("*/*.jsonl"):
            try:
                at = path.stat().st_mtime
            except OSError:
                continue
            if now - at < DAYS * 86400:
                files.append((at, path))
    except OSError:
        return {}
    newest = {}
    for _, path in sorted(files, reverse=True)[:FILES]:
        try:
            with open(path, "rb") as f:
                f.seek(max(0, f.seek(0, 2) - TAIL))
                chunk = f.read()
        except OSError:
            continue
        for family, major, minor in MODEL.findall(chunk):
            name, version = family.decode(), (int(major), int(minor))
            if version > newest.get(name, (0, 0)):
                newest[name] = version
    return newest


def versions() -> dict:
    """{alias: "5.6"}: the newest seen, never older than FALLBACK."""
    with _lock:
        if _cache["versions"] is not None and time.time() - _cache["at"] < EVERY:
            return _cache["versions"]
    found = seen()
    out = {}
    for alias, fallback in FALLBACK.items():
        known = tuple(int(x) for x in fallback.split("."))
        out[alias] = "%d.%d" % max(known, found.get(alias, (0, 0)))
    with _lock:
        _cache.update(at=time.time(), versions=out)
    return out


def ran(raw) -> str:
    """The model a transcript says it ran, named with its version ("claude-opus-5-5" is "Opus 5.5"), or "" when the id
    carries no version. A session keeps the name of what it ran, not of what its alias runs now."""
    match = re.search(r"(opus|fable|sonnet|haiku)-(\d{1,2})-(\d{1,2})(?!\d)", str(raw or ""))
    return f"{FAMILIES[match[1]]} {int(match[2])}.{int(match[3])}" if match else ""


def names() -> dict:
    """{alias: "Opus 5.6"}, as the picker shows them."""
    return {alias: f"{FAMILIES[alias]} {v}" for alias, v in versions().items()}
