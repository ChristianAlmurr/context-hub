"""A memory's history and its audit, for the Memory page (feature_memory_history).

History is what the kit already records, never a log of the hub's own: every accepted write is a row in the store's
CHANGELOG.md (when, file, who, why, and the line before and after) and a git commit there. The list is those rows,
newest first (hub_kit.log_rows). A row's diff is the commit that wrote it: the log only grows, so `git blame` of the
row's line in CHANGELOG.md names that commit, and `git show` of it for the row's file is the change as git holds it.
A store outside git, or a row git can't place, shows the log's own before and after instead.

Undo is the kit's own (memwrite.undo, through hub_kit.undo): a new guarded write as the person, under the store's lock,
with every check a write has. It is offered only where the kit can do it and its result would mean something: a line
of project/ that was added, edited or removed and is still as that write left it. Your principles (ORG.md, Steering)
and agents' scratchpads show their history with no Undo; the kit refuses them too.

The audit runs the kit's checks of a store, read-only, on demand (hub_kit.audit); nothing is changed by it.
"""
import re, subprocess
from datetime import datetime
from pathlib import Path

import hub_data as hub
import hub_kit as kit
from hub_base import Refused, run

LISTED = 300  # rows the page is sent, newest first: a store's busiest month is well under this
NOT_REPEATED = "[content this store refuses, not repeated]"  # memwrite.NOT_REPEATED: the log keeps no copy of such text
DISTINCT = re.compile(r' · distinct: "(?:[^"\\]|\\.)*"')
WHO = hub.WHO_NAMES


def kind_of(row: dict) -> str:
    """What one write did, by what the kit kept of it."""
    if row.get("retired"):
        return "retire"
    if row.get("added"):
        return "add"
    if row.get("was") is not None and row.get("now") is not None:
        return "edit"
    if row.get("was") is not None:
        return "remove"
    if row.get("now") is not None:
        return "restore"
    return "file"


def undoable(row: dict, kind: str, texts: dict) -> bool:
    """Whether the kit's undo of this row would do what it says: a line of project/, its text kept, and the file still
    as this write left it (the added or new line there, a removed one not back). Anything else the kit would refuse
    or has nothing to turn round."""
    file = row["file"]
    if not file.startswith("project/") or file not in texts or NOT_REPEATED in (row.get("was"), row.get("now"), row.get("added")):
        return False
    text = texts[file]
    if kind == "add":
        return row["added"] in text
    if kind in ("edit", "restore"):
        return row["now"] in text
    if kind == "remove":
        return row["was"] not in text
    return False


def history(name: str) -> dict:
    """The store's writes, newest first: {"rows": [...], "total"}. Each row: {"row", "when", "file", "agent", "who",
    "why", "kind", "was", "now", "added", "undo"}."""
    store = hub.store_of(name)
    rows = kit.log_rows(store)
    texts = {}
    for path in (store / "project").glob("*.md"):
        texts[f"project/{path.name}"] = path.read_text(errors="ignore")
    out = []
    for row in reversed(rows[-LISTED:]):
        kind = kind_of(row)
        out.append({"row": row.get("row"), "when": row["when"], "file": row["file"], "agent": row["agent"], "who": WHO.get(row["agent"], row["agent"]),
                    "why": DISTINCT.sub("", row.get("why") or "").strip(), "kind": kind,
                    "was": row.get("was"), "now": row.get("now"), "added": row.get("added"),
                    "undo": bool(row.get("row")) and undoable(row, kind, texts)})
    return {"rows": out, "total": len(rows)}


def row_of(store: Path, number) -> dict:
    try:
        number = int(number)
    except (TypeError, ValueError):
        raise Refused("That isn't a change of this memory.")
    found = next((row for row in kit.log_rows(store) if row.get("row") == number), None)
    if not found:
        raise Refused("That change isn't in this memory's log.")
    return found


def git_diff(store: Path, number: int, file: str):
    """The change one log row's commit made to its file, as [[sign, text]], sign one of "@" (a hunk: its first line in
    the new file), " ", "+", "-". None when git can't place the row."""
    try:
        return _git_diff(store, number, file)
    except (OSError, subprocess.TimeoutExpired):  # no git here, or it hung: the log's own before and after stand in
        return None, ""


def _git_diff(store: Path, number: int, file: str):
    blamed = run("git", "-C", store, "blame", "--porcelain", "-L", f"{number},{number}", "--", "CHANGELOG.md")
    commit = blamed.stdout.split(" ", 1)[0] if blamed.returncode == 0 else ""
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or set(commit) == {"0"}:
        return None, ""
    shown = run("git", "-C", store, "show", "--format=", "--no-color", "--no-ext-diff", "-U2", commit, "--", file)
    if shown.returncode != 0:
        return None, ""
    out, inside = [], False
    for line in shown.stdout.split("\n"):
        if line.startswith("@@"):
            inside = True
            start = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)", line)
            out.append(["@", start[1] if start else ""])
        elif inside and line[:1] in (" ", "+", "-"):
            out.append([line[0], line[1:]])
        elif inside and line.startswith("\\"):
            continue
    return out, commit[:9]


def log_diff(row: dict) -> list:
    """The same from what the log kept: the line before and the line after."""
    lines = lambda sign, text: [[sign, part] for part in text.split("\n")] if text else []
    if row.get("added"):
        return lines("+", row["added"])
    return lines("-", row.get("was")) + lines("+", row.get("now"))


def change(name: str, number) -> dict:
    """One write's diff: {"diff": [[sign, text]], "commit", "from": "git" | "log"}."""
    store = hub.store_of(name)
    row = row_of(store, number)
    diff, commit = git_diff(store, row["row"], row["file"])
    if diff:
        return {"diff": diff[:400], "commit": commit, "from": "git", "cut": len(diff) > 400}
    return {"diff": log_diff(row), "commit": "", "from": "log", "cut": False}


def audit(name: str) -> dict:
    """The kit's checks of the store, with what every session starts with: {"start": {"limit", "wanted"} or None, and hub_kit.audit's answer}."""
    store = hub.store_of(name)
    start = kit.start_of(store, hub.repos_of(store))
    found = kit.audit(store)
    return {**found, "start": {"limit": start["limit"], "wanted": start["wanted"]} if start else None}


def undo_reason(row: dict, today=None) -> str:
    """What the undo's own log row says: "Undid reviewer's edit from 12:43", with the day when it wasn't today."""
    who = WHO.get(row["agent"], row["agent"])
    whose = "your" if who == "you" else f"{who}'" if who.endswith("s") else f"{who}'s"
    when = str(row.get("when") or "")
    day, clock = when[:10], when[11:16]
    today = today or datetime.now().strftime("%Y-%m-%d")
    return f"Undid {whose} edit from {clock}" + ("" if day == today or not day else f" on {day}")


def undo(name: str, body: dict) -> dict:
    """The person undoes one write, through the kit's own guarded undo."""
    store = hub.store_of(name)
    hub.the_person("undo a memory write")
    row = row_of(store, body.get("row"))
    if not row["file"].startswith("project/"):
        raise Refused("Only a line of the project's lessons is undone here. Your principles and agents' notes keep their history as it is.")
    held = kit.dreamer(store)
    if held:
        raise Refused(f"A dream is working on this memory, so nothing is changed now. {held}")
    with hub.write_lock:
        done = kit.undo(store, row["file"], row["row"], undo_reason(row))
    hub.record_action(name, "undo", f"Undid a write to {row['file']}")
    return {"ok": True, "commit": done.get("commit", "")}
