#!/usr/bin/env python3
"""The Dream Catcher's verdicts: what it may say about each item, what it may never decide, the changes to ORG.md and
Steering it asks the hub to make, and the check its session runs before it is done. Standard library only, and nothing
of the hub is loaded, so a Claude session can run it:

  /usr/bin/python3 <hub>/catcher_verdicts.py check <run folder>

A run folder holds manifest.json (written by the hub: every item that waits, across the stores it was given), and what
the session writes: verdicts.jsonl, one verdict per line; changes.jsonl, the ORG.md and Steering changes it wants made
(optional); and report.md. The check names each problem on its own line and exits 1; when there are none it writes
finished.json, which is how the hub knows the run is over. The hub reads the same files with the same functions (parse,
parse_changes), so the two can't disagree.

A verdict line: {"key": "<an item's key>", "verdict": "approve" | "reject" | "done" | "leave", "reason": "<one line>",
"evidence": "<what was checked>"}. Every item of the manifest gets exactly one, and which verdicts an item takes depends
on its kind (allowed). What the catcher may never decide (held_back) is decided here, before the session sees the item:
such an item allows "leave" alone.

A change line: {"store": "<a store of the manifest>", "file": "ORG.md" | "STEERING.md", "action": "add" | "edit" |
"delete", "line": "<the entry to add, or what it becomes>", "old": "<for edit and delete: the entry as the file holds it,
word for word>", "after": "<optional, for add: the entry it goes under>", "reason": "<one line>", "evidence": "<one line>"}.
"""
import json, os, re, sys, time
from pathlib import Path

VERDICTS = ("approve", "reject", "done", "leave")
# What each kind of item may be told. A proposal item is ticked or left unticked; a need goes to the fixer, is rejected,
# or is done (the catcher put it right itself, or it is right already); an inbox file is accepted (the catcher wrote what
# it holds into memory) or rejected, and either way it leaves the inbox; an approved item an earlier proposal left
# waiting is carried out, or taken back.
BY_KIND = {"proposal": ("approve", "reject", "leave"), "need": ("approve", "reject", "done", "leave"), "inbox": ("approve", "reject", "leave"),
           "left": ("approve", "reject", "leave")}
REASON_MAX, EVIDENCE_MAX, REPORT_MAX, LINE_MAX = 240, 400, 40_000, 400
# Owner's rule (2026-12-11): the catcher works the queue to the end. It decides memory lines, decisions, preferences,
# deletions, unchecked facts, ORG.md and Steering, needs and the inbox itself. What stays with the person is what only a
# person can do: type a credential, make a payment, handle a real secret value. Words, not a classifier.
SENSITIVE = re.compile(r"(credential|password|passphrase|secret|\btoken|api[ _-]?key|private key|keychain|\blog ?in\b|\bsign ?in\b|2fa|\bmfa\b|"
                       r"\bmoney|payment|\bpay\b|\bbank|invoice|billing|subscription|\bcard\b|\bprice|budget|spend|[$€£])", re.I)
SECRET_VALUE = re.compile(r"(sk-[A-Za-z0-9_-]{16,}|eyJ[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abpr]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{12,}"
                          r"|-----BEGIN [A-Z ]*PRIVATE KEY)")
CHANGE_FILES = ("ORG.md", "STEERING.md")
CHANGE_ACTIONS = ("add", "edit", "delete")


def held_back(item: dict) -> str:
    """Why the catcher may only leave this item for the person, or empty when it may decide it. Read from the item as the
    hub lists it in the manifest: its kind, who can put it right, and its words."""
    words = " ".join([item.get("text", ""), item.get("quote", "") or "", *item.get("details", [])])
    if SECRET_VALUE.search(words):
        return "it holds what looks like a secret value"
    if item.get("kind") == "need" and item.get("who") == "you" and SENSITIVE.search(words):
        return "only you can: it needs a credential, a login or a payment"
    return ""


def allowed(item: dict) -> list:
    return ["leave"] if item.get("held") else list(BY_KIND.get(item.get("kind"), VERDICTS))


def one_line(value, most: int) -> bool:
    return isinstance(value, str) and value.strip() != "" and "\n" not in value and len(value) <= most


def parse(manifest: dict, text: str):
    """(verdicts by key, problems): every line of verdicts.jsonl read against the manifest. A problem is one sentence
    the session can act on. An item with no verdict, or a line that is wrong, is a problem; the hub never applies a
    run with problems, and leaves every item of such a run for the person."""
    items = {item["key"]: item for item in manifest.get("items", [])}
    found, problems = {}, []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            problems.append(f"line {number} isn't JSON")
            continue
        if not isinstance(row, dict):
            problems.append(f"line {number} isn't a JSON object")
            continue
        key = row.get("key")
        if key not in items:
            problems.append(f"line {number}: {key!r} isn't the key of an item in manifest.json")
            continue
        if key in found:
            problems.append(f"line {number}: {key} has a verdict already, on an earlier line. Give each item one")
            continue
        if row.get("verdict") not in allowed(items[key]):
            why = f" ({items[key]['held']}, so it can only be left for the person)" if items[key].get("held") else ""
            problems.append(f"line {number}: {key}: the verdict must be one of {', '.join(allowed(items[key]))}{why}")
            continue
        if not one_line(row.get("reason"), REASON_MAX):
            problems.append(f"line {number}: {key}: reason must be one line of at most {REASON_MAX} characters")
            continue
        if not one_line(row.get("evidence"), EVIDENCE_MAX):
            problems.append(f"line {number}: {key}: evidence must be one line of at most {EVIDENCE_MAX} characters, saying what you checked")
            continue
        found[key] = {"verdict": row["verdict"], "reason": row["reason"].strip(), "evidence": row["evidence"].strip()}
    missing = [key for key in items if key not in found]
    if missing:
        problems.append(f"{len(missing)} items have no verdict yet: {', '.join(missing[:12])}{' …' if len(missing) > 12 else ''}")
    return found, problems


def entry_problem(value, what: str) -> str:
    """What is wrong with an entry of ORG.md or STEERING.md as a change gives it, or empty."""
    if not isinstance(value, str) or not value.strip():
        return f"{what} is missing"
    if not value.startswith("- "):
        return f"{what} must be one entry, starting with \"- \""
    if any(row and not row.startswith(("- ", " ")) for row in value.split("\n")[1:]) or value.count("\n- ") or value.startswith("- \n"):
        return f"{what} must be one entry: a line that starts with \"- \", and lines indented under it"
    if len(value.split("\n")[0]) > LINE_MAX:
        return f"{what} is longer than {LINE_MAX} characters; say less"
    if SECRET_VALUE.search(value):
        return f"{what} holds what looks like a secret value. Never write one into memory"
    return ""


def parse_changes(manifest: dict, text: str):
    """(changes, problems): every line of changes.jsonl read against the manifest. Each change gets a key the hub writes
    its result under, c:<store>:<line number>."""
    stores = {store["name"] for store in manifest.get("stores", [])}
    found, problems = [], []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            problems.append(f"changes.jsonl line {number} isn't JSON")
            continue
        if not isinstance(row, dict):
            problems.append(f"changes.jsonl line {number} isn't a JSON object")
            continue
        where = f"changes.jsonl line {number}"
        if row.get("store") not in stores:
            problems.append(f"{where}: store must be the name of a store in manifest.json, and {row.get('store')!r} isn't")
            continue
        if row.get("file") not in CHANGE_FILES:
            problems.append(f"{where}: file must be one of {', '.join(CHANGE_FILES)}. Memory in project/ you write yourself, through amk")
            continue
        action = row.get("action")
        if action not in CHANGE_ACTIONS:
            problems.append(f"{where}: action must be one of {', '.join(CHANGE_ACTIONS)}")
            continue
        wrong = (entry_problem(row.get("line"), "line") if action in ("add", "edit") else "") or (entry_problem(row.get("old"), "old") if action in ("edit", "delete") else "")
        if not wrong and action == "add" and row.get("after") not in (None, ""):
            wrong = entry_problem(row.get("after"), "after")
        if wrong:
            problems.append(f"{where}: {wrong}")
            continue
        if not one_line(row.get("reason"), REASON_MAX):
            problems.append(f"{where}: reason must be one line of at most {REASON_MAX} characters")
            continue
        if not one_line(row.get("evidence"), EVIDENCE_MAX):
            problems.append(f"{where}: evidence must be one line of at most {EVIDENCE_MAX} characters, saying what you checked")
            continue
        found.append({"key": f"c:{row['store']}:{number}", "store": row["store"], "file": row["file"], "action": action, "line": row.get("line") or "",
                      "old": row.get("old") or "", "after": row.get("after") or "", "reason": row["reason"].strip(), "evidence": row["evidence"].strip()})
    return found, problems


def read(folder: Path, name: str) -> str:
    path = folder / name
    return path.read_text(errors="replace") if path.is_file() else ""


def check(folder: Path) -> list:
    """The problems with a run folder's verdicts, changes and report, or none. With none, finished.json is written."""
    try:
        manifest = json.loads((folder / "manifest.json").read_text())
    except (OSError, ValueError) as error:
        return [f"manifest.json can't be read ({error}). It is the hub's: don't write it"]
    found, problems = parse(manifest, read(folder, "verdicts.jsonl"))
    changes, wrong = parse_changes(manifest, read(folder, "changes.jsonl"))
    problems += wrong
    text = read(folder, "report.md").strip()
    if not text:
        problems.append("report.md is missing or empty")
    elif len(text) > REPORT_MAX:
        problems.append(f"report.md is longer than {REPORT_MAX} characters; say less")
    if not problems:
        done = folder / "finished.json"
        spare = folder / "finished.json.tmp"
        spare.write_text(json.dumps({"at": int(time.time()), "verdicts": len(found), "changes": len(changes)}))
        os.replace(spare, done)
    return problems


def main(argv: list) -> int:
    if len(argv) != 3 or argv[1] != "check":
        print("usage: catcher_verdicts.py check <run folder>", file=sys.stderr)
        return 2
    problems = check(Path(argv[2]))
    for problem in problems:
        print(f"- {problem}")
    if problems:
        print("Put each right in verdicts.jsonl, changes.jsonl or report.md and run the check again.")
        return 1
    print("finished: the hub will carry out the verdicts and changes now.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
