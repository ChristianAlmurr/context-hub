"""What each prompt changed, read from the transcript and nothing else: the files Claude edited between one prompt and
the next, with +/- line counts, and each edit's diff when asked (feature_prompt_changes).

An edit is an Edit, MultiEdit, Write or NotebookEdit tool call whose result came back without an error. Claude Code
puts the exact change in that result (toolUseResult.structuredPatch: hunks with line numbers, as the file was at that
moment); a Write that made a file has all of its lines added. When a result has neither, the change is rebuilt from
what Claude sent (old_string and new_string), with no line numbers, and the diff says so.

The reader (hub_agents) keeps only counts and where in the transcript each edit's two lines are, never the text: the
diff is read again from those lines when someone opens it. A shell command can change files too, but which ones the
transcript can't tell; a turn that ran one that isn't plainly read-only says "and commands", and nothing is guessed.
The hub never writes, reverts or snapshots anything here.
"""
import difflib, json, re, shlex
from pathlib import Path

EDITS = ("Edit", "MultiEdit", "Write", "NotebookEdit")
FILE_ROWS, TURN_ROWS = 3000, 12000  # the most diff rows one file, and one prompt, are sent
# Commands that only read. Anything else may write; so does any of these with a redirect into a file.
READS = {"ls", "cat", "head", "tail", "grep", "rg", "egrep", "fgrep", "wc", "pwd", "echo", "printf", "which", "type", "file", "stat", "du", "df",
         "tree", "less", "more", "diff", "cmp", "sort", "uniq", "cut", "tr", "jq", "date", "env", "printenv", "whoami", "uname", "true", "false",
         "test", "[", "sleep", "basename", "dirname", "realpath", "readlink", "id", "hostname", "ps", "pgrep", "lsof"}
GIT_READS = {"status", "log", "diff", "show", "blame", "branch", "rev-parse", "ls-files", "grep", "remote", "describe", "shortlog", "config"}
SPLIT = re.compile(r"&&|\|\||;|\||\n")
REDIRECT = re.compile(r"(?<![0-9&])>{1,2}\s*(?!&|/dev/null)\S")


def may_write(command: str) -> bool:
    """Whether a shell command could have changed a file: false only when every part of it is plainly a read."""
    text = str(command or "")
    if REDIRECT.search(text) or "tee " in text or "-delete" in text or "-exec" in text:
        return True
    for part in SPLIT.split(text):
        try:
            words = shlex.split(part.strip())
        except ValueError:
            return True
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):  # VAR=value before the command
            words.pop(0)
        if not words:
            continue
        cmd = Path(words[0]).name
        if cmd == "cd":
            continue
        if cmd == "git":
            rest = words[1:]
            while rest and rest[0] in ("-C", "-c"):  # git -C folder, git -c key=value
                rest = rest[2:]
            rest = [w for w in rest if not w.startswith("-")]
            if not rest or rest[0] not in GIT_READS:
                return True
            continue
        if cmd in ("sed",) and any(w.startswith("-i") for w in words[1:]):
            return True
        if cmd == "sed":
            continue
        if cmd == "find":
            continue
        if cmd not in READS:
            return True
    return False


def target(tool: str, given: dict) -> str:
    return str(given.get("file_path") or given.get("notebook_path") or "")


def _lines(text) -> list:
    return str(text or "").splitlines()


def _patch_counts(patch) -> tuple:
    added = removed = 0
    for hunk in patch if isinstance(patch, list) else []:
        for line in hunk.get("lines", []) if isinstance(hunk, dict) else []:
            if line[:1] == "+":
                added += 1
            elif line[:1] == "-":
                removed += 1
    return added, removed


def _pair_counts(old, new) -> tuple:
    added = removed = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, _lines(old), _lines(new), autojunk=False).get_opcodes():
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1
    return added, removed


def _pairs(tool: str, given: dict) -> list:
    """[(old, new)] the call asked for, by its inputs."""
    if tool == "Edit":
        return [(given.get("old_string", ""), given.get("new_string", ""))]
    if tool == "MultiEdit":
        return [(e.get("old_string", ""), e.get("new_string", "")) for e in given.get("edits") or [] if isinstance(e, dict)]
    if tool == "NotebookEdit":
        return [("", "")] if given.get("edit_mode") == "delete" else [("", given.get("new_source", ""))]
    return [("", given.get("content", ""))]


def counts(tool: str, given: dict, outcome) -> tuple:
    """(added, removed, exact) for one edit that went through."""
    outcome = outcome if isinstance(outcome, dict) else {}
    patch = outcome.get("structuredPatch")
    if isinstance(patch, list) and patch:
        return (*_patch_counts(patch), True)
    if tool == "Write" and (outcome.get("type") == "create" or isinstance(patch, list)):
        content = outcome.get("content") if outcome.get("content") is not None else given.get("content", "")
        if outcome.get("type") == "create" or outcome.get("originalFile") in (None, ""):
            return len(_lines(content)), 0, outcome.get("type") == "create"
        return (*_pair_counts(outcome.get("originalFile"), content), True)
    added = removed = 0
    for old, new in _pairs(tool, given):
        a, r = _pair_counts(old, new)
        added, removed = added + a, removed + r
    return added, removed, False


def hunks(tool: str, given: dict, outcome) -> tuple:
    """([hunk], exact): the edit as the Changes view draws it, each hunk {"old", "new", "head", "rows": [[sign, old_no, new_no, text]]}."""
    outcome = outcome if isinstance(outcome, dict) else {}
    patch = outcome.get("structuredPatch")
    if isinstance(patch, list) and patch:
        out = []
        for one in patch:
            if not isinstance(one, dict):
                continue
            old, new, rows = int(one.get("oldStart") or 1), int(one.get("newStart") or 1), []
            o, n = old, new
            for line in one.get("lines", []):
                sign, text = line[:1], line[1:]
                if sign == "+":
                    rows.append(["+", None, n, text]); n += 1
                elif sign == "-":
                    rows.append(["-", o, None, text]); o += 1
                elif sign == "\\":
                    rows.append(["\\", None, None, text.strip()])
                else:
                    rows.append([" ", o, n, text]); o += 1; n += 1
            out.append({"old": old, "new": new, "head": "", "rows": rows})
        return out, True
    if tool == "Write":
        content = outcome.get("content") if outcome.get("content") is not None else given.get("content", "")
        before = outcome.get("originalFile")
        if outcome.get("type") != "create" and isinstance(before, str) and before:
            return _unified(before, content), True
        if outcome.get("type") == "create":
            return [{"old": 0, "new": 1, "head": "", "rows": [["+", None, i + 1, line] for i, line in enumerate(_lines(content))]}], True
        return [{"old": 0, "new": 1, "head": "", "rows": [["+", None, None, line] for line in _lines(content)]}], False
    out = []
    for old, new in _pairs(tool, given):
        out.append({"old": 0, "new": 0, "head": "", "rows": [["-", None, None, line] for line in _lines(old)] + [["+", None, None, line] for line in _lines(new)]})
    return out, False


def _unified(before: str, after: str) -> list:
    out, cur = [], None
    for line in difflib.unified_diff(_lines(before), _lines(after), lineterm="", n=3):
        if line.startswith(("---", "+++")):
            continue
        found = re.match(r"^@@ -(\d+)(?:,\d+)? \+(\d+)", line)
        if found:
            cur = {"old": int(found[1]), "new": int(found[2]), "head": "", "rows": []}
            out.append(cur)
            o, n = cur["old"], cur["new"]
            continue
        if cur is None:
            continue
        sign, text = line[:1], line[1:]
        if sign == "+":
            cur["rows"].append(["+", None, n, text]); n += 1
        elif sign == "-":
            cur["rows"].append(["-", o, None, text]); o += 1
        else:
            cur["rows"].append([" ", o, n, text]); o += 1; n += 1
    return out


def read_line(path, offset: int):
    """One transcript line, read again from where the reader saw it."""
    try:
        with open(path, "rb") as handle:
            handle.seek(offset)
            return json.loads(handle.readline())
    except (OSError, ValueError):
        return None


def _use_of(entry, tool_id) -> dict:
    for block in ((entry or {}).get("message") or {}).get("content") or []:
        if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("id") == tool_id:
            return block.get("input") or {}
    return {}


def diff_of(edits: list, root: str, hidden) -> dict:
    """The files a prompt's edits touched, in the order first touched, each with its counts and every edit's hunks."""
    files, budget = {}, TURN_ROWS
    for edit in edits:
        path = edit["path"]
        rel = path
        if root and path.startswith(root.rstrip("/") + "/"):
            rel = path[len(root.rstrip("/")) + 1:]
        one = files.setdefault(path, {"path": rel, "full": path, "added": 0, "removed": 0, "edits": 0, "status": "changed", "hidden": bool(hidden(rel)),
                                      "exact": True, "hunks": [], "cut": False, "helper": False})
        one["added"] += edit["added"]; one["removed"] += edit["removed"]; one["edits"] += 1
        one["helper"] = one["helper"] or bool(edit.get("helper"))
        if edit.get("made") and one["edits"] == 1:
            one["status"] = "added"
        if one["hidden"] or one["cut"]:
            continue
        use, res = read_line(edit["file"], edit["use"]), read_line(edit["file"], edit["res"])
        given = _use_of(use, edit["id"])
        if not given:
            one["exact"] = False
            continue
        got, exact = hunks(edit["tool"], given, (res or {}).get("toolUseResult"))
        one["exact"] = one["exact"] and exact
        for hunk in got:
            rows = sum(len(h["rows"]) for h in one["hunks"])
            room = min(FILE_ROWS - rows, budget)
            if room <= 0:
                one["cut"] = True
                break
            if len(hunk["rows"]) > room:
                hunk["rows"] = hunk["rows"][:room]
                one["cut"] = True
            budget -= len(hunk["rows"])
            hunk["edit"] = one["edits"]  # which of this file's edits it came from: each one's line numbers are the file's at that moment
            one["hunks"].append(hunk)
    return list(files.values())
