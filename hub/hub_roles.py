"""Roles: what an orchestrator's helpers run by. See docs/design/orchestrator-prs-templates.md, phase 1.

A role is a way of working: what it cares about, its steps in order (each with what it must produce, and after it a
gate: carry on, check a list, or wait for the person), what done means, the skills it brings, and its model, effort and
tools. One set of roles serves the whole hub; a project may have its own version of one, holding only what differs.

Where they live: beside the instance's config.json, so they are the person's settings and a second instance has its own.

    <config dir>/roles/<id>/role.json              the role as it is now
    <config dir>/roles/<id>/versions/<n>.json      every version whole, with when, why and where it came from
    <config dir>/roles/<id>/projects/<project>.json a project's own version: only the parts that differ
    <config dir>/roles/removed/<id>~<ms>/          a deleted role, kept so it can be brought back

The first use seeds the four starters shipped in hub/roles/ (drafts). Roles are the person's tier: every write is one
of the person's presses, asked of hub_data.the_person and written down in person-actions.jsonl, and each write makes a
new version, so nothing is ever lost. role.json is always written as the same bytes as its latest version; when they
differ, something outside the hub changed it, and that is said (here and in Health), never quietly put right. A session
running as you can still write these files, as it can any file of yours: it is detected, not prevented.

For the run (hub_orch.py): on(), snapshot(project, mode) and wish(ids), as the design's "Interfaces between the parts"
fixes them. A role compiles to one Claude Code agent definition for --agents. The compiled text names the run's
scripts (hub_step.py) by absolute path, with {run} where the run id goes: the run's SubagentStart hook hands it over.

Also here: every skill installed on this Mac (the person's, a project's and plugins'), which Brief's playbook reads
too, the agent files Claude Code already has (read only, never written), and what a role receives at its start.
Text read from skills and agent files is data: shown and counted, never run, and capped in size.
"""
import hashlib, hmac, json, os, re, shlex, shutil, subprocess, sys, threading, time
from pathlib import Path

import hub_base as base
import hub_data as hub
from hub_base import APP, HUB_PROJECT, Malformed, Refused, pasteable

SEEDS = APP / "roles"  # the four starters, shipped with the hub
LIMIT = 8000  # characters of a role's own text, by default
RUNS = None  # set by the run's module (hub_orch.py): a function () -> {role id: runs started in the last 30 days}
_lock = threading.RLock()

ID = re.compile(r"^[a-z][a-z0-9-]{0,38}[a-z0-9]$")
SKILL = re.compile(r"^[A-Za-z0-9][\w.-]{0,63}(?::[A-Za-z0-9][\w.-]{0,63})?$")
TOOL = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,79}(?:\([^()\n]{0,200}\))?$")
MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-\[\]]{0,63}$")
PROJECT = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
SAFE = re.compile(r"^[A-Za-z0-9][\w.+-]{0,99}$")  # a folder name read from a plugin list: never a path
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
GATES = ("go", "check", "wait")
MODES = ("plan", "manual", "default", "acceptEdits", "auto", "bypassPermissions", "dontAsk")
WRITE_TOOLS = ["Write", "Edit", "NotebookEdit"]  # what a read-only role is refused, since a missing tools list means "all"
WRITING = {"Write", "Edit", "NotebookEdit", "MultiEdit"}
# Ids a role can't have: the folders and routes beside the roles, the orchestrator, and Claude Code's built-in agents.
RESERVED = {"removed", "skills", "agents", "starters", "copy", "new", "orchestrator", "general-purpose", "explore", "plan",
            "statusline-setup", "claude-code-guide", "output-style-setup"}
EDITABLE = ["id", "name", "mark", "use_when", "draft", "off", "instructions", "steps", "done", "skills", "model", "effort",
            "tools", "worktree", "limit"]
META = ["version", "changed", "why", "source"]
STEP = ["id", "name", "do", "skill", "produces", "gate", "checklist", "wait_if"]
LABELS = {"name": "Name", "mark": "Mark", "use_when": "Use when", "draft": "Draft", "off": "Turned off",
          "instructions": "What it cares about", "steps": "Steps", "done": "Done means", "skills": "Skills", "model": "Model",
          "effort": "Effort", "tools": "Tools", "worktree": "Its own worktree", "limit": "Limit"}
STEP_LABELS = {"name": "name", "do": "what to do", "skill": "skill", "produces": "what it produces", "gate": "what happens after it",
               "checklist": "the list it checks", "wait_if": "when it waits"}
READ_CAP = 512 * 1024  # the most of one skill or agent file read


class NotHere(Refused):
    """The feature is off: the address answers as one that doesn't exist."""
    status = "404 Not Found"


def on() -> bool:
    """The feature switch, Settings › Features › Orchestrator and roles."""
    import hub_settings
    return bool(hub_settings.value("feature_orchestrator"))


def root() -> Path:
    return Path(os.path.realpath(base.CONFIG)).parent / "roles"


def home() -> Path:
    """The home folder as it is now, so a test can give the skills and agent files a home of their own."""
    return Path(os.environ.get("HOME") or str(Path.home()))


# ── files ──
def _dump(role: dict) -> bytes:
    """A role as it is written: its parts in one order, so the same role is always the same bytes."""
    ordered = {k: role[k] for k in [*EDITABLE, *META] if k in role}
    ordered["steps"] = [{k: s[k] for k in STEP if k in s} for s in role.get("steps", [])]
    return (json.dumps(ordered, indent=2, ensure_ascii=False) + "\n").encode()


def _write(path: Path, data: bytes):
    """Write a file whole: a temporary file beside it, then a rename, so it is never seen half written."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    spare = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    fd = os.open(spare, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(spare, path)
    except BaseException:
        spare.unlink(missing_ok=True)
        raise


def _load(path: Path):
    """(the object, why it can't be used): ("", None) for a file that isn't there."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None, ""
    except OSError as error:
        return None, f"it can't be read ({error.strerror})"
    try:
        found = json.loads(data)
    except ValueError as error:
        return None, f"it isn't valid JSON (line {getattr(error, 'lineno', '?')})"
    return (found, "") if isinstance(found, dict) else (None, "it isn't a JSON object")


def _log(action: str, what: str, by: str = ""):
    """Write down a change to a role, as the person's other actions through the hub are (person-actions.jsonl)."""
    row = {"at": int(time.time()), "project": HUB_PROJECT, "action": action, "what": what[:300], **({"by": by} if by else {})}
    hub.ACTIONS.parent.mkdir(parents=True, exist_ok=True)
    with hub.write_lock, open(hub.ACTIONS, "a") as log:
        log.write(json.dumps(row) + "\n")


def _numbers(folder: Path) -> list:
    """The version numbers kept in a folder of versions (<n>.json)."""
    try:
        return sorted(int(p.stem) for p in folder.glob("*.json") if p.stem.isdigit() and not p.stem.startswith("0"))
    except OSError:
        return []


def _versions(folder: Path) -> list:
    return _numbers(folder / "versions")


def ids() -> list:
    """Every role's id, from its folder."""
    try:
        return sorted(p.name for p in root().iterdir() if p.is_dir() and ID.match(p.name) and p.name not in RESERVED
                      and ((p / "role.json").exists() or (p / "versions").is_dir()))
    except OSError:
        return []


# ── the hub's own record of every version it wrote ──
# A version file is the hub's only when the ledger in the state folder holds its MAC, made with a key kept beside it
# that sessions are denied (hub_data.prepare's deny rules). Anything else in the roles folder, however it looks, was
# changed outside the hub. A program running as you can read the key and sign a file of its own, or remove the key and
# the ledger together: this catches ordinary outside edits, a session's or a person's by hand, and doesn't prevent
# those two.
def _key_path() -> Path:
    return base.STATE / "roles-key"


def _ledger_path() -> Path:
    return base.STATE / "roles-ledger.json"


def _key(make: bool = False) -> bytes:
    try:
        return _key_path().read_bytes()
    except OSError:
        if not make:
            return b""
    _key_path().parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(_key_path(), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(os.urandom(32).hex().encode())
    except FileExistsError:
        pass
    return _key_path().read_bytes()


def _ledger() -> dict:
    found, _ = _load(_ledger_path())
    return {k: v for k, v in (found or {}).items() if isinstance(k, str) and isinstance(v, str)}


def _mac(key: bytes, rel: str, data: bytes) -> str:
    """A version's MAC names its place too, so a version the hub wrote can't be copied into another role's history."""
    return hmac.new(key, rel.encode() + b"\0" + data, hashlib.sha256).hexdigest()


def _trusted(rel: str, data: bytes, key: bytes, ledger: dict) -> bool:
    want = ledger.get(rel)
    return bool(key) and isinstance(want, str) and hmac.compare_digest(want, _mac(key, rel, data))


def _sign(signed: dict):
    """Record versions the hub just wrote: {place under roles/: bytes}."""
    with _lock:
        key, ledger = _key(make=True), _ledger()
        ledger.update({rel: _mac(key, rel, data) for rel, data in signed.items()})
        _write(_ledger_path(), (json.dumps(ledger, indent=1, sort_keys=True) + "\n").encode())


def _resign(old: str, new: str):
    """A role's folder moved (deleted, brought back): what the hub wrote stays the hub's at its new place, and only that."""
    with _lock:
        key, ledger = _key(), _ledger()
        moved = {}
        for rel in [r for r in ledger if r.startswith(old)]:
            mac = ledger.pop(rel)
            try:
                data = (root() / (new + rel[len(old):])).read_bytes()
            except OSError:
                continue
            if key and hmac.compare_digest(mac, _mac(key, rel, data)):
                moved[new + rel[len(old):]] = _mac(key, new + rel[len(old):], data)
        ledger.update(moved)
        _write(_ledger_path(), (json.dumps(ledger, indent=1, sort_keys=True) + "\n").encode())


def _forget(prefix: str):
    """A new role takes an id: nothing recorded under that id before counts for it."""
    with _lock:
        ledger = _ledger()
        if any(r.startswith(prefix) for r in ledger):
            _write(_ledger_path(), (json.dumps({k: v for k, v in ledger.items() if not k.startswith(prefix)}, indent=1, sort_keys=True) + "\n").encode())


def _start_ledger():
    """The first time this hub keeps the record, the versions already on disk are taken as the hub's, once, and that is
    written down. Never again: with the record gone later, nothing on disk is taken as the hub's."""
    if _key_path().exists() or _ledger_path().exists():
        return
    started = False
    try:
        started = any('"action": "role-ledger"' in line for line in hub.ACTIONS.read_text().splitlines())
    except OSError:
        pass
    _key(make=True)
    found = {}
    if not started and root().is_dir():
        for path in sorted(root().rglob("*.json")):
            rel = str(path.relative_to(root()))
            if re.match(r"^(removed/[^/]+/)?[^/]+/(versions/\d+|projects/[^/]+/\d+)\.json$", rel):
                found[rel] = path.read_bytes()
    _sign(found)
    _log("role-ledger", "The hub keeps its own record of the role versions it writes" + (f"; {len(found)} versions already here were taken as its own" if found else "")
         + ("" if not started else "; it was kept before and is gone, so nothing on disk is taken as the hub's"), by="hub")


def _track(current: Path, folder: Path, rel: str, absent_ok=None) -> dict:
    """One file and its versions: the latest version the hub wrote, the file as it is, and what was changed outside the
    hub. `absent_ok(latest)` says when a missing current file is as the hub left it."""
    numbers = _numbers(folder)
    key, ledger = _key(), _ledger()
    trusted, hub_n, hub_bytes = {}, 0, None
    for n in numbers:
        try:
            data = (folder / f"{n}.json").read_bytes()
        except OSError:
            trusted[n] = False
            continue
        trusted[n] = _trusted(f"{rel}/{n}.json", data, key, ledger)
        if trusted[n]:
            hub_n, hub_bytes = n, data
    latest, why = (None, "")
    if hub_bytes is not None:
        try:
            latest = json.loads(hub_bytes)
            latest = latest if isinstance(latest, dict) else None
        except ValueError:
            latest = None
        why = "" if latest is not None else "the last version the hub wrote can't be read"
    try:
        current_bytes = current.read_bytes()
    except OSError:
        current_bytes = None
    current, bad = _load(current)
    if current_bytes is not None and current is None and not bad:
        bad = "it can't be read"
    outside = ""
    if any(not ok for n, ok in trusted.items() if n > hub_n):
        outside = f"version {max(n for n, ok in trusted.items() if not ok and n > hub_n)} wasn't written by the hub"
    elif hub_bytes is None and (numbers or current_bytes is not None):
        outside = "none of its versions was written by the hub"
    elif current_bytes is None and not (absent_ok and absent_ok(latest)):
        outside = "its file is gone"
    elif current_bytes is not None and current_bytes != hub_bytes:
        outside = "its file isn't the last version the hub wrote"
    return {"numbers": numbers, "trusted": trusted, "version": hub_n, "next": (numbers or [0])[-1] + 1, "latest": latest, "why": why,
            "current": current, "current_bytes": current_bytes, "bad": bad, "outside": outside}


def _state(rid: str) -> dict:
    """What is on disk for one role: the latest version the hub wrote, role.json as it is, and whether anything of it
    was changed outside the hub."""
    folder = root() / rid
    t = _track(folder / "role.json", folder / "versions", f"{rid}/versions", absent_ok=lambda latest: latest is None and not _versions(folder))
    outside = ""
    if t["outside"]:
        outside = (f"This role's file was changed outside the hub ({t['outside']})."
                   + (f" It can't be used: {t['bad']}." if t["bad"] else " What you see is the file as it is now." if t["current"] is not None else ""))
    return {"id": rid, "version": t["version"], "next": t["next"], "latest": t["latest"], "current": t["current"], "trusted": t["trusted"],
            "broken": "" if t["latest"] is not None or t["current"] is not None else (t["why"] or t["bad"] or "it can't be read"),
            "outside": outside, "shown": t["current"] if t["current"] is not None else t["latest"]}


def _usable(held: dict) -> tuple:
    """(the role a session may run by: the last version the hub wrote, checked again as it is read; or None, why not)."""
    role = held["latest"]
    if role is None:
        return None, ("None of its versions was written by the hub, so it is left out." if held["outside"] else f"It can't be read: {held['broken'] or 'it has no versions'}.")
    try:
        checked, _ = check({k: role[k] for k in EDITABLE if k in role}, rid=held["id"])
    except Refused as error:
        return None, f"Its version {held['version']} breaks a rule ({error}), so it is left out."
    return {**checked, **{k: role[k] for k in META if k in role}}, ""


def _seeds() -> dict:
    found = {}
    for path in sorted(SEEDS.glob("*.json")):
        raw, why = _load(path)
        if raw is not None and ID.match(path.stem):
            found[path.stem] = raw
    return found


def _ensure():
    """The hub's record of what it wrote, started once; and the first use of roles on this hub seeds the four
    starters. Once only: a starter you delete stays deleted."""
    with _lock:
        _start_ledger()
        folder = root()
        mark = folder / ".seeded"
        if mark.exists():
            return
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        added = []
        for rid, raw in _seeds().items():
            if not (folder / rid).exists():
                role, _ = check(raw, rid=rid)
                _forget(f"{rid}/")
                _commit(rid, role, "Came with the hub", "seed")
                added.append(rid)
        _write(mark, (json.dumps({"at": int(time.time()), "seeded": added}) + "\n").encode())
        if added:
            _log("role-seed", "The starter roles: " + ", ".join(added), by="hub")


def _commit(rid: str, content: dict, why: str, source: str) -> dict:
    """One new version: written whole as versions/<n>.json and recorded as the hub's, then role.json as the same bytes."""
    with _lock:
        folder = root() / rid
        n = (_versions(folder) or [0])[-1] + 1
        role = {**{k: content[k] for k in EDITABLE if k in content}, "id": rid, "version": n, "changed": int(time.time()),
                "why": (why or "")[:200], "source": source}
        data = _dump(role)
        _write(folder / "versions" / f"{n}.json", data)
        _sign({f"{rid}/versions/{n}.json": data})
        _write(folder / "role.json", data)
        return role


# ── checking a role ──
def _text(raw: dict, key: str, label: str, most: int, lines=False, need=True) -> str:
    value = raw.get(key, "")
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise Malformed(f"{label} must be text.", field=key)
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    if CONTROL.search(value.replace("\t", " ")):
        raise Refused(f"{label} has a character that can't be shown. Type it again.", field=key)
    value = "\n".join(line.rstrip() for line in value.strip().split("\n")) if lines else " ".join(value.split())
    if need and not value:
        raise Refused(f"{label} is empty. Say it in a few words.", field=key)
    if len(value) > most:
        raise Refused(f"{label} is {len(value):,} characters. Keep it to {most:,}.", field=key)
    return value


def _names(raw, key: str, label: str, pattern, most: int, what: str) -> list:
    value = raw.get(key, []) if isinstance(raw, dict) else raw
    if value is None:
        value = []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise Malformed(f"{label} must be a list of names.", field=key)
    out = []
    for v in (v.strip() for v in value):
        if not pattern.match(v):
            raise Refused(f"“{v[:60]}” in {label} isn't {what}.", field=key)
        if v in out:
            raise Refused(f"{v} is in {label} twice.", field=key)
        out.append(v)
    if len(out) > most:
        raise Refused(f"{label} holds up to {most}.", field=key)
    return out


def _switch(raw: dict, key: str, label: str, default=False) -> bool:
    value = raw.get(key, default)
    if not isinstance(value, bool):
        raise Malformed(f"{label} is on or off (true or false).", field=key)
    return value


def check(raw, rid: str = None) -> tuple:
    """(the role as it is kept, notes on what was kept in step), or Refused / Malformed with a sentence a person can act
    on and the part (`field`) it is about. `rid` is the id it has, for a role that exists."""
    if not isinstance(raw, dict):
        raise Malformed("Send the role as an object.")
    for key in raw:
        if key not in EDITABLE and key not in META:
            raise Malformed(f"A role has no part called {key}.", field=key)
    notes = []
    role = {}
    role["id"] = rid or raw.get("id")
    if not isinstance(role["id"], str) or not ID.match(role["id"]):
        raise Refused("Its id must be 2 to 40 lowercase letters, numbers and dashes, starting with a letter, such as designer.", field="id")
    if rid and raw.get("id") not in (None, rid):
        raise Refused(f"A role's id doesn't change. Duplicate {rid} to give it another.", field="id")
    if role["id"] in RESERVED:
        raise Refused(f"{role['id']} is a name the hub or Claude Code uses already. Choose another id.", field="id")
    role["name"] = _text(raw, "name", "Its name", 40)
    role["mark"] = _text(raw, "mark", "Its mark", 40, need=False) or role["id"]
    if not ID.match(role["mark"]):
        raise Refused("Its mark is the name of a small drawing: lowercase letters, numbers and dashes.", field="mark")
    role["use_when"] = _text(raw, "use_when", "“Use when”", 300)
    role["draft"] = _switch(raw, "draft", "Draft")
    role["off"] = _switch(raw, "off", "Turned off")
    role["instructions"] = _text(raw, "instructions", "What it cares about", 6000, lines=True, need=False)
    steps = raw.get("steps")
    if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
        raise Malformed("Its steps must be a list of steps.", field="steps")
    if not steps:
        raise Refused("A role needs at least one step.", field="steps")
    if len(steps) > 20:
        raise Refused(f"It has {len(steps)} steps. Keep it to 20: a role that long does several jobs.", field="steps")
    role["steps"], seen = [], set()
    for n, s in enumerate(steps, 1):
        for key in s:
            if key not in STEP:
                raise Malformed(f"Step {n} has no part called {key}.", field="steps")
        name = _text(s, "name", f"Step {n}'s name", 80)
        where = f"Step {n}, {name}"
        sid = s.get("id")
        if not isinstance(sid, str) or not ID.match(sid):
            raise Refused(f"{where}: its id must be 2 to 40 lowercase letters, numbers and dashes, such as plan.", field="steps", step=n)
        if sid in seen:
            raise Refused(f"Two steps have the id {sid}. Give each its own.", field="steps", step=n)
        seen.add(sid)
        step = {"id": sid, "name": name, "do": _text(s, "do", f"{where}: what to do", 1500, lines=True)}
        if s.get("skill") not in (None, ""):
            if not isinstance(s["skill"], str) or not SKILL.match(s["skill"].strip()):
                raise Refused(f"{where}: its skill must be a skill's name, such as interface-craft.", field="steps", step=n)
            step["skill"] = s["skill"].strip()
        step["produces"] = _text(s, "produces", f"{where}: what it produces", 300)
        gate = s.get("gate", "go")
        if gate not in GATES:
            raise Refused(f"{where}: after it, it carries on (go), checks a list (check) or waits for you (wait).", field="steps", step=n)
        step["gate"] = gate
        if gate == "check":
            items = s.get("checklist")
            if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
                raise Refused(f"{where} checks a list: give the list, one item each.", field="steps", step=n)
            items = [" ".join(i.split()) for i in items if i.strip()]
            if not items:
                raise Refused(f"{where} checks a list, and the list is empty. Add what it checks, or let it carry on.", field="steps", step=n)
            if len(items) > 20 or any(len(i) > 160 for i in items):
                raise Refused(f"{where}: its list holds up to 20 items of up to 160 characters.", field="steps", step=n)
            step["checklist"] = items
        elif s.get("checklist"):
            raise Refused(f"{where} has a list but doesn't check it. Choose “Check the list”, or take the list out.", field="steps", step=n)
        if gate == "wait":
            cond = _text(s, "wait_if", f"{where}: when it waits", 300, need=False)
            if cond:
                step["wait_if"] = cond
        elif s.get("wait_if"):
            raise Refused(f"{where} says when it waits, but doesn't wait. Choose “Wait for me”, or take the condition out.", field="steps", step=n)
        role["steps"].append(step)
    done = raw.get("done")
    if not isinstance(done, list) or not all(isinstance(d, str) for d in done):
        raise Malformed("Done means must be a list of proofs.", field="done")
    role["done"] = [" ".join(d.split()) for d in done if d.strip()]
    if not role["done"]:
        raise Refused("Say what done means: the proof it must give, at least one.", field="done")
    if len(role["done"]) > 12 or any(len(d) > 300 for d in role["done"]):
        raise Refused("Done means holds up to 12 proofs of up to 300 characters.", field="done")
    held = raw.get("skills", {})
    if held is None:
        held = {}
    if not isinstance(held, dict) or any(k not in ("always", "may") for k in held):
        raise Malformed("Its skills are {always: [...], may: [...]}.", field="skills")
    always = _names(held, "always", "Always", SKILL, 20, "a skill's name")
    may = _names(held, "may", "May use", SKILL, 20, "a skill's name")
    both = [s for s in always if s in may]
    if both:
        raise Refused(f"{both[0]} is both Always and May use. Choose one.", field="skills")
    role["skills"] = {"always": always, "may": may}
    model = raw.get("model", "") or ""
    if not isinstance(model, str) or (model and not MODEL.match(model.strip())):
        raise Refused("Its model must be one Claude Code knows, such as opus or sonnet, or empty for the session's.", field="model")
    role["model"] = model.strip()
    effort = raw.get("effort", "") or ""
    if effort not in ("", *EFFORTS):
        raise Refused(f"Its effort must be one of {', '.join(EFFORTS)}, or empty for the default.", field="effort")
    role["effort"] = effort
    role["tools"] = _names(raw, "tools", "Tools", TOOL, 40, "a tool's name, such as Read or Bash(git *)")
    role["worktree"] = _switch(raw, "worktree", "Its own worktree")
    limit = raw.get("limit", LIMIT)
    if not base.whole(limit) or not 1000 <= limit <= 20000:
        raise Refused("Its limit must be a whole number of characters from 1,000 to 20,000.", field="limit")
    role["limit"] = limit
    # A role opens its "may use" and step skills with the Skill tool: a list of tools without it would leave them shut.
    wants = bool(may) or any(s.get("skill") for s in role["steps"])
    if wants and role["tools"] and "Skill" not in role["tools"]:
        role["tools"].append("Skill")
        notes.append("Skill was added to its tools: it opens the skills it may use with it.")
    used = size(role)
    if used > limit:
        raise Refused(f"Its own text is {used:,} characters, over its limit of {limit:,}. Take something out, or raise the limit.",
                      field="limit", used=used, limit=limit)
    return role, notes


# ── compiling: a role as Claude Code's agent definition ──
def _cmd(*words) -> str:
    return " ".join(words)


def render(role: dict, hub: bool = True, skills: bool = True) -> str:
    """The text a role runs by. Without `hub` and `skills` it is the role's own text alone (what its limit counts):
    what it cares about, its steps and what each must produce, the lists it checks, when it waits, and done means."""
    step_py = shlex.quote(str(APP / "hub_step.py"))
    out = []
    if role.get("instructions"):
        out.append(role["instructions"])
    if hub:
        out.append("## Recording your steps\nRecord each step as you finish it, with what it produced, by running the command under it. "
                   "Your run id is given to you at your start: put it where a command says {run}. A step you didn't record isn't done, "
                   "and you can't finish while a step or a proof is missing.")
    lines = ["## Your steps", "Do them in order."]
    for n, step in enumerate(role["steps"], 1):
        block = [f"{n}. {step['name']} (step {step['id']})", f"   {step['do']}".replace("\n", "\n   "), f"   It must produce: {step['produces']}"]
        if step.get("skill"):
            block.append(f"   Open the {step['skill']} skill for this step, with the Skill tool, when you get here.")
        if step["gate"] == "check":
            block.append("   Before you record it, check each of these, and say in what it produced any you couldn't:")
            block += [f"   - {item}" for item in step["checklist"]]
        if step["gate"] == "wait":
            if step.get("wait_if"):
                block.append(f"   Wait for the person only if {step['wait_if']}. Otherwise record it as done and carry on.")
            else:
                block.append("   Then wait for the person.")
            if hub:
                block.append("   To wait: put your proposal in a file, record the gate with "
                             + _cmd("python3", step_py, "wait", step["id"], "--run", "{run}", "--proposal", "<file>", '[--question "<text>"]', '[--option "<text>"]…')
                             + ", then end your turn and say that nothing is decided yet. Only the person's answer decides it, and it reaches "
                             "you when you are resumed. Never carry on as if they agreed.")
        if hub:
            after = " (after the person's answer, if you waited)" if step["gate"] == "wait" else ""
            block.append(f"   When it is done{after}: " + _cmd("python3", step_py, "done", step["id"], "--run", "{run}", "--produced", '"<a path, or a few words>"'))
        lines += block
    out.append("\n".join(lines))
    out.append("## Done means\nYour final message gives each of these as proof:\n" + "\n".join(f"- {d}" for d in role["done"]))
    if skills:
        always = role["skills"]["always"]
        may = [*role["skills"]["may"], *[s["skill"] for s in role["steps"] if s.get("skill") and s["skill"] not in always and s["skill"] not in role["skills"]["may"]]]
        said = []
        if always:
            said.append("Read in full at your start: " + ", ".join(always) + ".")
        if may:
            said.append("You may use: " + ", ".join(dict.fromkeys(may)) + ". Open one with the Skill tool when you need it.")
        if said:
            out.append("## Skills\n" + " ".join(said))
    if hub:
        out.append("## Handing over\nHand over files, not summaries: a design as its mock-up file and a short list of decisions, research as a "
                   "file with its sources. Whoever comes next reads the original. Your final message names the files you made, by path, "
                   "and the checks you ran with their output, and says what you didn't do.")
    return "\n\n".join(out)


def size(role: dict) -> int:
    """The characters of a role's own text, which its limit counts. Skills aren't counted, nor the hub's own lines."""
    return len(render(role, hub=False, skills=False))


def _mode(mode) -> str:
    mode = mode or "manual"
    if mode not in MODES:
        raise Malformed(f"A session's mode is one of {', '.join(MODES)}.")
    return "manual" if mode == "default" else mode


def agent_of(role: dict, mode: str = "manual", installed=None) -> dict:
    """One role as Claude Code's agent definition, for --agents. Its tools are cut to what the session's mode allows; a
    role with no write tools is refused them outright. Claude Code's own `memory` is never set: memory is the kit's."""
    mode = _mode(mode)
    agent = {"description": role["use_when"], "prompt": render(role)}
    tools = list(role["tools"])
    bare = lambda t: t.split("(", 1)[0]
    deny = []
    if tools:
        if mode == "plan":
            tools = [t for t in tools if bare(t) not in WRITING] or ["Read", "Grep", "Glob"]
        if not any(bare(t) in WRITING for t in tools):
            deny = list(WRITE_TOOLS)
        agent["tools"] = tools
    elif mode == "plan":
        deny = list(WRITE_TOOLS)
    if deny:
        agent["disallowedTools"] = deny
    if role.get("model"):
        agent["model"] = role["model"]
    if role.get("effort"):
        agent["effort"] = role["effort"]
    always = [s for s in role["skills"]["always"] if installed is None or s in installed]
    if always:
        agent["skills"] = always
    if role.get("worktree"):
        agent["isolation"] = "worktree"
    return agent


def missing(role: dict, installed: set) -> list:
    """The skills a role names that aren't installed: [{role, skill, how: always|may|step}]."""
    out = []
    for how, names in (("always", role["skills"]["always"]), ("may", role["skills"]["may"]), ("step", [s["skill"] for s in role["steps"] if s.get("skill")])):
        for name in names:
            if name not in installed and not any(m["skill"] == name and m["how"] == how for m in out):
                out.append({"role": role["id"], "skill": name, "how": how})
    return out


def snapshot(project: str = None, mode: str = "manual") -> dict:
    """The roles as a session starts with them: each as the last version the hub wrote holds it (never a file changed
    outside it), checked again as it is read, with the project's own version over it when that is the hub's and keeps
    the rules, compiled for --agents. Roles changed outside the hub are named in "outside", named skills that aren't
    installed in "missing", and every role or project version left out, for any reason, in "dropped":
    [{role, what: "role" | "project", project?, why}]. With "project" the role is in the team, as it is everywhere."""
    mode = _mode(mode)
    out = {"roles": [], "agents": {}, "isolated": [], "missing": [], "outside": [], "dropped": []}
    if not on():
        return out
    _ensure()
    installed = {s["name"] for s in skills(project, every=not project)}
    for rid in ids():
        held = _state(rid)
        role, why = _usable(held)
        if role is None:
            out["dropped"].append({"role": rid, "what": "role", "why": why})
            continue
        if held["outside"]:
            out["outside"].append(rid)
        if project:
            role, problem = _project_view(role, project)
            if problem:
                out["dropped"].append({"role": rid, "what": "project", "project": project, "why": problem})
        if role.get("off"):
            out["dropped"].append({"role": rid, "what": "role", "why": "It is turned off."})
            continue
        out["roles"].append(role)
        out["agents"][rid] = agent_of(role, mode, installed)
        if role.get("worktree"):
            out["isolated"].append(rid)
        out["missing"] += missing(role, installed)
    return out


def wish(role_ids) -> str:
    """The roles the person ticked in Brief, with their "use it when" lines, for the orchestrator's text."""
    lines = []
    for rid in role_ids or []:
        role = _usable(_state(rid))[0] if isinstance(rid, str) and ID.match(rid) and rid in ids() else None
        lines.append(f"- {role['name']} ({rid}): use it when {role['use_when'][0].lower() + role['use_when'][1:]}" if role else f"- {rid}: there's no role by that name now.")
    if not lines:
        return ""
    return "The person ticked these roles for this job. It is a wish, not a plan: follow it, or say why not.\n" + "\n".join(lines)


# ── a project's own version: only the parts that differ, with versions of its own ──
PROJECT_PARTS = [k for k in EDITABLE if k not in ("id", "draft")]


def _project_path(rid: str, project: str) -> Path:
    if not isinstance(project, str) or not PROJECT.match(project):
        raise Malformed("Say which project, by its name.")
    return root() / rid / "projects" / f"{project}.json"


def _project_state(rid: str, project: str) -> dict:
    """projects/<project>.json is the parts as they apply now, the same bytes as the last version the hub wrote in
    projects/<project>/<n>.json; none while the last version cleared them."""
    current = _project_path(rid, project)
    return _track(current, current.parent / project, f"{rid}/projects/{project}",
                  absent_ok=lambda latest: isinstance(latest, dict) and not latest.get("parts"))


def _parts_of(held: dict):
    """The parts of a project's version, or None for a shape the hub doesn't write."""
    parts = (held or {}).get("parts")
    return parts if isinstance(parts, dict) and all(k in PROJECT_PARTS for k in parts) else None


def _project_view(role: dict, project: str) -> tuple:
    """(the role as it runs in one project, what was wrong with the project's version or ""). The project's parts are
    taken only from the last version the hub wrote, and only when the role with them keeps every rule; otherwise the
    role is as it is everywhere, and the reason is said."""
    held = _project_state(role["id"], project)
    if not held["numbers"] and held["current_bytes"] is None:
        return role, ""
    problem = f"{project}'s own version was changed outside the hub ({held['outside']})" if held["outside"] else ""
    if held["latest"] is None:
        return role, (problem or f"{project}'s own version can't be read") + ", so it is left out."
    parts = _parts_of(held["latest"])
    if parts is None:
        return role, f"{project}'s own version can't be read, so it is left out."
    if not parts:
        return role, (problem + ", so it is left out.") if problem else ""
    try:
        checked, _ = check({**{k: role[k] for k in EDITABLE if k in role}, **parts}, rid=role["id"])
    except Refused as error:
        return role, f"{project}'s own version breaks a rule ({error}), so it is left out."
    return {**checked, **{k: role[k] for k in META if k in role}}, (problem + "; the last version the hub wrote is used.") if problem else ""


def project_parts(rid: str, project: str) -> dict:
    """The parts a project's own version changes, as a session gets them: {} when it has none, or when it is left out."""
    held = _state(rid)
    role, _ = _usable(held)
    if role is None:
        return {}
    here, problem = _project_view(role, project)
    return {k: here[k] for k in PROJECT_PARTS if here.get(k) != role.get(k)}


def with_project(role: dict, project: str) -> dict:
    """The role as it runs in one project."""
    return _project_view(role, project)[0]


def own_versions(rid: str) -> list:
    """The projects that have their own version of a role, or had one changed outside the hub."""
    names = set()
    try:
        for p in (root() / rid / "projects").iterdir():
            name = p.stem if p.suffix == ".json" else p.name if p.is_dir() else ""
            if PROJECT.match(name):
                names.add(name)
    except OSError:
        return []
    out = []
    for name in sorted(names):
        held = _project_state(rid, name)
        if held["outside"] or _parts_of(held["latest"]):
            out.append(name)
    return out


def project_history(rid: str, project: str) -> list:
    held = _project_state(rid, project)
    folder = _project_path(rid, project).parent / project
    rows = []
    for n in held["numbers"]:
        found, why = _load(folder / f"{n}.json")
        parts = _parts_of(found)
        mine = held["trusted"].get(n)
        rows.append({"version": n, "changed": (found or {}).get("changed"), "why": str((found or {}).get("why", ""))[:200],
                     "from": said_source(str((found or {}).get("source", ""))) if mine else "Changed outside the hub", "outside": not mine,
                     "parts": [LABELS[k] for k in parts] if parts else [], "cleared": parts == {}, "in_use": n == held["version"], **({"broken": why or "it can't be read"} if parts is None else {})})
    return list(reversed(rows))


def differences(was: dict, now: dict) -> list:
    """What differs between two versions of a role, part by part, steps by their ids."""
    out = []
    for key in EDITABLE[1:]:
        if key == "steps":
            out += _step_differences(was.get("steps") or [], now.get("steps") or [])
        elif was.get(key) != now.get(key):
            out.append({"part": key, "label": LABELS[key], "was": was.get(key), "now": now.get(key)})
    return out


def _step_differences(was: list, now: list) -> list:
    out = []
    old = {s["id"]: s for s in was}
    new = {s["id"]: s for s in now}
    for s in was:
        if s["id"] not in new:
            out.append({"part": f"steps.{s['id']}", "label": f"Step “{s['name']}” taken out", "was": s, "now": None})
    for s in now:
        if s["id"] not in old:
            out.append({"part": f"steps.{s['id']}", "label": f"Step “{s['name']}” added", "was": None, "now": s})
            continue
        for key in STEP[1:]:
            if old[s["id"]].get(key) != s.get(key):
                out.append({"part": f"steps.{s['id']}.{key}", "label": f"Step “{s['name']}”: {STEP_LABELS[key]}", "was": old[s["id"]].get(key), "now": s.get(key)})
    kept = [s["id"] for s in was if s["id"] in new]
    if kept != [s["id"] for s in now if s["id"] in old]:
        out.append({"part": "steps.order", "label": "The order of the steps", "was": [s["id"] for s in was], "now": [s["id"] for s in now]})
    return out


# ── skills: everything installed on this Mac ──
_words = {}


def _about_skill(text: str) -> str:
    """What a skill says it is for: the description in its frontmatter."""
    if not text.startswith("---"):
        return ""
    head = text[3:6000].split("\n---", 1)[0]
    found = re.search(r"^description:[ \t]*(.*(?:\n[ \t]+.*)*)", head, re.M)
    return " ".join(re.sub(r"^[>|][-+]?\s", "", found[1]).split()).strip("\"'")[:300] if found else ""


def _read_capped(path: Path) -> str:
    with open(path, "rb") as f:
        return f.read(READ_CAP).decode("utf-8", errors="replace")


def about(words: int) -> str:
    """A count of words as the page says it: to the nearest ten under 1,000, the nearest hundred above."""
    rounded = round(words, -1) if words < 1000 else round(words, -2)
    return f"about {max(rounded, 10 if words else 0):,} words"


def _skill_row(name: str, origin: str, where: str, path: Path, **more):
    try:
        seen = path.stat()
        stamp = (str(path), seen.st_mtime_ns, seen.st_size)
        if _words.get(str(path), (None,))[0] != stamp:
            text = _read_capped(path)
            _words[str(path)] = (stamp, len(text.split()), _about_skill(text))
        _, words, said = _words[str(path)]
    except OSError:
        return None
    return {"name": name, "from": origin, "where": where, "about": said, "words": words, "about_words": about(words), "path": pasteable(path),
            "file": str(path), **more}


def _folders_of(base_dir: Path):
    try:
        return sorted(p for p in base_dir.iterdir() if (p / "SKILL.md").is_file())[:300]
    except OSError:
        return []


def _project_repos(project: str = None, every: bool = False) -> list:
    """[(project, repo folder)]: one project's repos, or every project's."""
    if project:
        store = hub.store_of(project)
        return [(project, r) for r in hub.repos_of(store)]
    if every:
        return [(s.name, r) for s in hub.stores() for r in hub.repos_of(s)]
    return []


def skills(project: str = None, repos=None, every: bool = False, home_dir: Path = None) -> list:
    """Every skill installed: yours (~/.claude/skills), a project's (.claude/skills in its repos; every project's with
    `every`), and plugins' (from ~/.claude/plugins/installed_plugins.json, named plugin:skill). Each with where it comes
    from, what it says it is for, and its words. Only those folders are read, each skill's SKILL.md and nothing else."""
    h = home_dir or home()
    found = {}
    for folder in _folders_of(h / ".claude" / "skills"):
        if SKILL.match(folder.name):
            row = _skill_row(folder.name, "yours", "Yours", folder / "SKILL.md")
            if row:
                found[folder.name] = row
    pairs = [("", r) for r in repos] if repos is not None else _project_repos(project, every)
    for name, repo in pairs:
        for folder in _folders_of(Path(repo) / ".claude" / "skills"):
            if SKILL.match(folder.name):
                row = _skill_row(folder.name, "project", name or "This project", folder / "SKILL.md", **({"project": name} if name else {}))
                if row:
                    found[folder.name] = row
    for row in _plugin_skills(h, [r for _, r in pairs]):
        found[row["name"]] = row
    return sorted(found.values(), key=lambda s: s["name"])


def _plugin_skills(h: Path, repos: list) -> list:
    plugins = h / ".claude" / "plugins"
    cache = Path(os.path.realpath(plugins / "cache"))
    try:
        with open(plugins / "installed_plugins.json", "rb") as f:
            listed = json.loads(f.read(2_000_000) or b"{}")
    except (OSError, ValueError):
        return []
    rows = []
    entries = listed.get("plugins") if isinstance(listed, dict) else None
    for key, installs in (entries.items() if isinstance(entries, dict) else []):
        plugin, _, market = str(key).partition("@")
        if not SAFE.match(plugin) or not SAFE.match(market) or not isinstance(installs, list):
            continue
        for one in installs:
            if not isinstance(one, dict):
                continue
            if one.get("scope") in ("project", "local") and not any(os.path.realpath(str(one.get("projectPath") or "")) == os.path.realpath(r) for r in repos):
                continue
            folder = None
            named = one.get("installPath")
            if isinstance(named, str) and os.path.realpath(named).startswith(str(cache) + os.sep):
                folder = Path(os.path.realpath(named))
            elif isinstance(one.get("version"), str) and SAFE.match(one["version"]):
                folder = cache / market / plugin / one["version"]
            if folder is None:
                continue
            for skill in _folders_of(folder / "skills"):
                if SKILL.match(skill.name):
                    row = _skill_row(f"{plugin}:{skill.name}", "plugin", f"Plugins: {plugin}", skill / "SKILL.md", plugin=plugin)
                    if row:
                        rows.append(row)
            break  # one install of a plugin is the one Claude Code uses
    return rows


def skill_text(name: str, project: str = None) -> dict:
    """One skill's text, found by its name in the inventory: never a path from the request."""
    if not isinstance(name, str) or not SKILL.match(name):
        raise Malformed("Say which skill, by its name.")
    row = next((s for s in skills(project, every=not project) if s["name"] == name), None)
    if row is None:
        raise Refused(f"There's no skill called {name} on this Mac.", reason="missing")
    try:
        text = _read_capped(Path(row["file"]))
    except OSError:
        raise Refused("Its file couldn't be read.", reason="unreadable")
    return {**row, "text": text}


# ── agent files Claude Code already has: read only ──
def _frontmatter(text: str) -> tuple:
    """(the fields of a Markdown file's frontmatter, its body). Lists may be written `a, b` or as `- a` lines."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, text
    try:
        end = next(i for i, line in enumerate(lines[1:], 1) if line.strip() == "---")
    except StopIteration:
        return {}, text
    fields, last = {}, None
    for line in lines[1:end]:
        item = re.match(r"^\s+-\s+(.*)$", line)
        if item and last:
            fields[last] = ([] if not isinstance(fields.get(last), list) else fields[last]) + [item[1].strip().strip("\"'")]
            continue
        pair = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", line)
        if pair:
            last = pair[1]
            fields[last] = pair[2].strip().strip("\"'")
    return fields, "\n".join(lines[end + 1:]).strip()


def _listed(value) -> list:
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str) and v.strip()]
    return [v.strip() for v in str(value or "").split(",") if v.strip()]


def agent_files(project: str = None, every: bool = True) -> list:
    """The agents in ~/.claude/agents and in a project's .claude/agents (every project's by default), as they are."""
    rows = []
    places = [("yours", home() / ".claude" / "agents", False)] + [(name, Path(repo) / ".claude" / "agents", True) for name, repo in _project_repos(project, every)]
    for origin, folder, deep in places:
        try:
            files = sorted(folder.rglob("*.md") if deep else folder.glob("*.md"))[:200]
        except OSError:
            continue
        for path in files:
            try:
                text = _read_capped(path)
            except OSError:
                continue
            fields, body = _frontmatter(text)
            name = str(fields.get("name") or path.stem)
            rows.append({"name": name, "file": str(path), "shown": pasteable(path), "from": origin,
                         "description": " ".join(str(fields.get("description") or "").split())[:400],
                         "model": str(fields.get("model") or ""), "tools": _listed(fields.get("tools")), "skills": _listed(fields.get("skills")),
                         "words": len(body.split())})
    return rows


def agent_text(path: str) -> dict:
    row = next((a for a in agent_files() if a["file"] == path), None) if isinstance(path, str) else None
    if row is None:
        raise Refused("That isn't one of the agent files Claude Code has here.", reason="missing")
    try:
        return {**row, "text": _read_capped(Path(row["file"]))}
    except OSError:
        raise Refused("Its file couldn't be read.", reason="unreadable")


def _clash(rid: str):
    """An agent file whose name a new role's id would take: Claude Code would see two agents by one name."""
    for a in agent_files():
        if a["name"] == rid:
            raise Refused(f"There's already an agent file called {rid} ({a['shown']}). Give the role another id, so the two don't clash.", field="id")


# ── what the page shows ──
SOURCES = {"you": "You", "reset": "Reset to the starter", "seed": "Came with the hub", "dream": "A dream's proposal you said yes to"}


def said_source(source: str) -> str:
    if source in SOURCES:
        return SOURCES[source]
    if source.startswith("proposal:"):
        return "A proposal you said yes to"
    if source.startswith("copy:"):
        return f"Copied from {source[5:]}"
    return source


def _runs() -> dict:
    """How often each role ran lately, when the run's module has said how to count: {} until then, or if it fails."""
    if not callable(RUNS):
        return {}
    try:
        counts = RUNS()
    except Exception:  # the list still shows the roles
        return {}
    return counts if isinstance(counts, dict) else {}


def _summary(rid: str, installed: set, runs: dict = None) -> dict:
    held = _state(rid)
    role = held["shown"]
    if role is None:
        return {"id": rid, "broken": f"{rid} couldn't be read: {held['broken']}. Its last good version is in its history.", "version": held["version"], "outside": held["outside"]}
    try:
        steps = [s for s in role.get("steps") or [] if isinstance(s, dict)]
        row = {"id": rid, "name": str(role.get("name", rid)), "mark": str(role.get("mark", rid)), "use_when": str(role.get("use_when", "")),
               "draft": role.get("draft") is True, "off": role.get("off") is True, "version": held["version"],
               "steps": len(steps), "gates": [s.get("gate", "go") for s in steps], "waits": sum(1 for s in steps if s.get("gate") == "wait"),
               "missing": [], "outside": held["outside"], "projects": own_versions(rid), "starter": (SEEDS / f"{rid}.json").exists()}
        usable, _ = _usable(held)
        row["missing"] = missing(usable, installed) if usable else []
    except (AttributeError, TypeError, KeyError) as error:  # a role.json changed outside the hub into a shape the hub doesn't write
        return {"id": rid, "broken": f"{rid} couldn't be read ({type(error).__name__}). Its last good version is in its history.", "version": held["version"], "outside": held["outside"]}
    if held["outside"] and held["current"] is None and held["latest"] is not None:
        row["broken"] = held["outside"]
    if runs is not None and callable(RUNS):
        row["runs"] = runs.get(rid, 0) if base.whole(runs.get(rid, 0)) else 0
    return row


def listing() -> dict:
    """GET /api/roles: every role with its mark, use_when, draft, version and what is wrong with it; the agent files
    Claude Code already has; and the roles deleted lately, which can be brought back."""
    installed = {s["name"] for s in skills(every=True)}
    removed = []
    try:
        for p in sorted((root() / "removed").iterdir(), reverse=True):
            rid, _, ms = p.name.partition("~")
            role, _ = _load(p / "role.json")
            if ID.match(rid) and ms.isdigit():
                removed.append({"id": rid, "name": (role or {}).get("name", rid), "at": int(ms) // 1000})
    except OSError:
        pass
    runs = _runs()
    return {"roles": [_summary(rid, installed, runs) for rid in ids()], "agents": agent_files(), "removed": removed[:20], "limit": LIMIT}


def _role_or_refuse(rid: str) -> dict:
    if not isinstance(rid, str) or not ID.match(rid) or rid in RESERVED:
        raise NotHere("There's no role called that.")
    if rid not in ids():
        raise NotHere(f"There's no role called {rid}.")
    held = _state(rid)
    if held["shown"] is None and not held["broken"]:
        raise NotHere(f"There's no role called {rid}.")
    return held


def history(rid: str) -> list:
    """Every version, newest first. One the hub didn't write says so."""
    folder = root() / rid
    held = _state(rid)
    rows, before = [], None
    for n in _versions(folder):
        role, why = _load(folder / "versions" / f"{n}.json")
        mine = held["trusted"].get(n, False)
        if role is None:
            rows.append({"version": n, "broken": why, "outside": not mine, "from": "Changed outside the hub" if not mine else "", "in_use": n == held["version"]})
            continue
        try:
            changes = [d["label"] for d in differences(before, role)] if before else []
        except (AttributeError, TypeError, KeyError):
            changes = ["A shape the hub doesn't write"]
        rows.append({"version": n, "changed": role.get("changed"), "why": str(role.get("why", ""))[:200], "source": str(role.get("source", "")),
                     "from": said_source(str(role.get("source", ""))) if mine else "Changed outside the hub", "outside": not mine,
                     "changes": changes, "in_use": n == held["version"]})
        before = role
    return list(reversed(rows))


def _outside_can(held: dict) -> dict:
    """What the page may offer for a role changed outside the hub, so it never reads the sentence: keep (the file is there
    and keeps every rule) and back (the last version the hub wrote, or None). None when nothing was changed outside."""
    if not held["outside"]:
        return None
    keep = held["current"] is not None
    if keep:
        try:
            check({k: held["current"][k] for k in EDITABLE if k in held["current"]}, rid=held["id"])
        except (Refused, TypeError, AttributeError):
            keep = False
    return {"keep": keep, "back": held["version"] or None}


def one(rid: str, project: str = None) -> dict:
    """GET /api/roles/<id>: the role, its history, each project's own version (what differs, its history, and what was
    wrong with it), its room, its missing skills, and whether anything of it was changed outside the hub."""
    held = _role_or_refuse(rid)
    role = held["shown"]
    out = {"id": rid, "version": held["version"], "role": role, "history": history(rid), "outside": held["outside"],
           "outside_can": _outside_can(held), "broken": held["broken"], "starter": (SEEDS / f"{rid}.json").exists()}
    if role is None:
        return out
    usable, why = _usable(held)
    if usable is None:
        out["unusable"] = why
    installed = {s["name"] for s in skills(project, every=not project)}
    try:
        used = size(role)
    except (KeyError, TypeError, AttributeError):
        used = None
    limit = role.get("limit", LIMIT) if base.whole(role.get("limit", LIMIT)) else LIMIT
    out["size"] = {"used": used, "limit": limit, "text": f"{used:,} of {limit:,} characters" if used is not None else "",
                   "nearly_full": used is not None and used > limit * 0.9}
    out["missing"] = missing(usable, installed) if usable else []
    out["projects"] = {}
    for p in own_versions(rid):
        ph = _project_state(rid, p)
        here, problem = _project_view(usable, p) if usable else (None, "")
        out["projects"][p] = {"differences": differences(usable, here) if usable else [], "version": ph["version"],
                              "outside": ph["outside"] and f"{p}'s own version was changed outside the hub ({ph['outside']}).", "problem": problem,
                              "outside_can": {"keep": False, "back": ph["version"] or None} if ph["outside"] else None,
                              "base": (ph["latest"] or {}).get("base"), "changed": (ph["latest"] or {}).get("changed"),
                              "why": str((ph["latest"] or {}).get("why", "")), "history": project_history(rid, p)}
    if project and usable:
        here, problem = _project_view(usable, project)
        out["project"] = project
        out["here"] = here
        out["differs"] = differences(usable, here)
        out["project_problem"] = problem
    if callable(RUNS):
        count = _runs().get(rid, 0)
        out["runs"] = count if base.whole(count) else 0
    return out


# ── writes: each the person's, each one new version ──
def _base_of(body: dict, held: dict):
    """Refuse a change made on an older version than the one in use now, or on a role changed outside the hub."""
    base_version = body.get("base") if isinstance(body, dict) else None
    if not base.whole(base_version):
        raise Malformed("Say which version the change was made on (base).")
    if held["outside"]:
        raise Refused(held["outside"] + " Keep it as a new version, or go back to a version, before you change it.", reason="outside")
    if base_version != held["version"]:
        raise Refused(f"This role changed since you opened it: it is at version {held['version']} now, and your changes were made on "
                      f"version {base_version}. Open it again to see what changed.", reason="stale", version=held["version"])


def _why(body: dict) -> str:
    why = body.get("why", "") if isinstance(body, dict) else ""
    if not isinstance(why, str):
        raise Malformed("What changed must be text.")
    return " ".join(why.split())[:200]


def _opt(body: dict, key: str, label: str):
    """An optional text field of a request: None when it isn't given, refused when it isn't text."""
    value = body.get(key) if isinstance(body, dict) else None
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise Malformed(f"{label} must be text.", field=key)
    return value


def _answer(rid: str, said: str, notes=(), **more) -> dict:
    return {**one(rid), "said": said, "notes": list(notes), **more}


def save(rid: str, body: dict, source: str = "you") -> dict:
    """PUT /api/roles/<id>: the page's gathered edits, made one new version. `source` "dream": the person's yes to a
    dream's proposal (hub_learn.py), the same press through the same path, recorded as where the version came from."""
    hub.the_person("change a role")
    with _lock:
        held = _role_or_refuse(rid)
        _base_of(body, held)
        role, notes = check(body.get("role"), rid=rid)
        why = _why(body)
        if not [d for d in differences(held["latest"], role) if d["part"] != "draft"]:
            return _answer(rid, "Nothing changed.", notes)
        role["draft"] = False  # a change the person made: it is theirs now, no longer the starter's draft. A reset brings it back.
        made = _commit(rid, role, why, source)
        _log("role-save", f"{rid} version {made['version']}" + (" (a dream's proposal)" if source == "dream" else "") + (f": {made['why']}" if made["why"] else ""))
    return _answer(rid, f"{role['name']}: a new version is in use. New sessions get it; running ones keep theirs.", notes)


def create(body: dict) -> dict:
    """POST /api/roles: a new role, from nothing."""
    hub.the_person("make a role")
    raw = body.get("role") if isinstance(body, dict) else None
    with _lock:
        role, notes = check(raw)
        rid = role["id"]
        if (root() / rid).exists():
            raise Refused(f"There's a role called {rid} already. Choose another id.", field="id")
        _clash(rid)
        why = _why(body) or "Made"
        _forget(f"{rid}/")
        _commit(rid, role, why, "you")
        _log("role-create", rid)
    return _answer(rid, f"{role['name']} is made. An orchestrator can pick it now.", notes)


def _free_id(start: str) -> str:
    taken = set(ids()) | {a["name"] for a in agent_files()} | RESERVED
    stem = start[:34].rstrip("-") or "role"
    candidate, n = stem, 2
    while candidate in taken or (root() / candidate).exists():
        candidate, n = f"{stem}-{n}", n + 1
    return candidate


def duplicate(rid: str, body: dict) -> dict:
    """POST /api/roles/<id>/duplicate: a copy under a new id, as a draft."""
    hub.the_person("make a role")
    with _lock:
        held = _role_or_refuse(rid)
        if held["latest"] is None:
            raise Refused(held["broken"] or "It can't be read.")
        new = _opt(body, "id", "Its id") or _free_id(f"{rid}-copy")
        name = _opt(body, "name", "Its name") or f"{held['latest']['name']} copy"
        role, notes = check({**{k: held["latest"][k] for k in EDITABLE if k in held["latest"]}, "id": new, "name": name[:40], "draft": True,
                             "mark": held["latest"].get("mark", rid)})
        if (root() / role["id"]).exists():
            raise Refused(f"There's a role called {role['id']} already. Choose another id.", field="id")
        _clash(role["id"])
        _forget(f"{role['id']}/")
        _commit(role["id"], role, f"A copy of {held['latest']['name']}", f"copy:roles/{rid}/versions/{held['version']}.json")
        _log("role-duplicate", f"{rid} version {held['version']} as {role['id']}")
    return _answer(role["id"], f"{role['name']} is a copy of {held['latest']['name']}, as a draft.", notes)


def delete(rid: str, body: dict = None) -> dict:
    """POST /api/roles/<id>/delete: the role's folder, with all its versions, is kept in removed/, so it can be undone."""
    hub.the_person("delete a role")
    with _lock:
        held = _role_or_refuse(rid)
        kept = root() / "removed" / f"{rid}~{int(time.time() * 1000)}"
        kept.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.rename(root() / rid, kept)
        _resign(f"{rid}/", f"removed/{kept.name}/")
        _log("role-delete", f"{rid} at version {held['version']}")
    name = (held["shown"] or {}).get("name", rid)
    return {"deleted": rid, "said": f"{name} is deleted. It is kept with its history, so Undo brings it back. Sessions already running keep it.",
            "undo": f"/api/roles/{rid}/restore"}


def restore(rid: str, body: dict = None) -> dict:
    """POST /api/roles/<id>/restore: bring back the role deleted last under this id."""
    hub.the_person("bring back a role")
    with _lock:
        if not ID.match(rid or "") or rid in RESERVED:
            raise NotHere("There's no role called that.")
        try:
            kept = sorted((p for p in (root() / "removed").iterdir() if p.name.partition("~")[0] == rid and p.name.partition("~")[2].isdigit()),
                          key=lambda p: int(p.name.partition("~")[2]))
        except OSError:
            kept = []
        if not kept:
            raise Refused(f"No deleted role called {rid} is kept.", reason="missing")
        if (root() / rid).exists():
            raise Refused(f"There's a role called {rid} again, so the deleted one can't come back under that id. Rename or delete the new one first.")
        os.rename(kept[-1], root() / rid)
        _resign(f"removed/{kept[-1].name}/", f"{rid}/")
        _log("role-restore", rid)
    return _answer(rid, "It is back, with its history.")


def reset(rid: str, body: dict) -> dict:
    """POST /api/roles/<id>/reset: the starter as it shipped, as a new version. Nothing is lost."""
    hub.the_person("change a role")
    with _lock:
        held = _role_or_refuse(rid)
        seed = _seeds().get(rid)
        if seed is None:
            raise Refused(f"{rid} didn't come with the hub, so there's no starter to reset it to. Go back to a version instead.")
        _base_of(body, held)
        role, notes = check(seed, rid=rid)
        made = _commit(rid, role, "Reset to the starter", "reset")
        _log("role-reset", f"{rid} version {made['version']}")
    return _answer(rid, f"{role['name']} is the starter again, as version {made['version']}. Nothing is lost.", notes)


def back(rid: str, body: dict) -> dict:
    """POST /api/roles/<id>/back: version n's content, as a new version. Also the way out of a change made outside."""
    hub.the_person("change a role")
    with _lock:
        held = _role_or_refuse(rid)
        n = body.get("version") if isinstance(body, dict) else None
        if not base.whole(n):
            raise Malformed("Say which version to go back to.")
        if not base.whole(body.get("base")) or body["base"] != held["version"]:
            raise Refused(f"This role changed since you opened it: it is at version {held['version']} now. Open it again.", reason="stale", version=held["version"])
        old, why = _load(root() / rid / "versions" / f"{n}.json")
        if old is None:
            raise Refused(f"There's no version {n} of {rid}" + (f": {why}." if why else "."))
        role, notes = check({k: old[k] for k in EDITABLE if k in old}, rid=rid)
        made = _commit(rid, role, f"Back to version {n}", "you")
        _log("role-back", f"{rid} version {made['version']} from version {n}")
    return _answer(rid, f"Back to version {n}, as version {made['version']}. Nothing is lost.", notes)


def keep(rid: str, body: dict = None) -> dict:
    """POST /api/roles/<id>/keep: a role.json changed outside the hub, checked and kept as a new version."""
    hub.the_person("change a role")
    with _lock:
        held = _role_or_refuse(rid)
        if not held["outside"]:
            raise Refused("Its file is as the hub wrote it: there's nothing to keep.")
        if held["current"] is None:
            raise Refused(held["outside"] + " Go back to a version instead.")
        role, notes = check({k: held["current"][k] for k in EDITABLE if k in held["current"]}, rid=rid)
        made = _commit(rid, role, "Kept a change made outside the hub", "you")
        _log("role-keep", f"{rid} version {made['version']}, changed outside the hub")
    return _answer(rid, f"Kept as version {made['version']}.", notes)


def _project_commit(rid: str, project: str, parts: dict, held: dict, why: str, source: str) -> int:
    """One new version of a project's own version, recorded as the hub's; the current file is its bytes, or gone when
    the version clears every part."""
    with _lock:
        path = _project_path(rid, project)
        n = _project_state(rid, project)["next"]
        data = (json.dumps({"project": project, "version": n, "base": held["version"], "changed": int(time.time()), "why": why[:200], "source": source,
                            "parts": parts}, indent=2, ensure_ascii=False) + "\n").encode()
        _write(path.parent / project / f"{n}.json", data)
        _sign({f"{rid}/projects/{project}/{n}.json": data})
        if parts:
            _write(path, data)
        else:
            path.unlink(missing_ok=True)
        _log("role-project", f"{rid} in {project}, version {n}: " + (", ".join(LABELS[k] for k in parts) if parts else "as everywhere"))
        return n


def _project_start(rid: str, body: dict) -> tuple:
    """The person's request about a project's own version: (project, the role's state, the project's state), refused on
    a role that can't be used, a project that doesn't exist, or a change made on an older version."""
    project = body.get("project") if isinstance(body, dict) else None
    held = _role_or_refuse(rid)
    _project_path(rid, project)
    hub.store_of(project)
    if _usable(held)[0] is None:
        raise Refused(_usable(held)[1])
    ph = _project_state(rid, project)
    if "base" in body and (not base.whole(body["base"]) or body["base"] != ph["version"]):
        raise Refused(f"{project}'s own version changed since you opened it: it is at version {ph['version']} now. Open it again.", reason="stale", version=ph["version"])
    return project, held, ph


def _project_said(rid: str, project: str, role: dict, parts: dict, notes=()) -> dict:
    differs = differences(role, {**role, **parts})
    if not differs:
        return _answer(rid, f"In {project} it is the same as everywhere.", notes, differs=[])
    return _answer(rid, f"In {project} this role differs in {len(differs)} place{'s' if len(differs) != 1 else ''}. Everywhere else it is as before.", notes, differs=differs)


def set_project(rid: str, body: dict, source: str = "you") -> dict:
    """POST /api/roles/<id>/project: a project's own version, kept as only the parts that differ, as a new version of
    it. The same as everywhere clears it, as a version too."""
    hub.the_person("change a role")
    with _lock:
        project, held, ph = _project_start(rid, body)
        role, _ = _usable(held)
        if held["outside"]:
            raise Refused(held["outside"] + " Keep it as a new version, or go back to a version, first.", reason="outside")
        mine, notes = check(body.get("role"), rid=rid)
        why = _why(body)
        parts = {k: mine[k] for k in PROJECT_PARTS if mine[k] != role.get(k)}
        if not parts and not _parts_of(ph["latest"]) and ph["current_bytes"] is None:
            return _project_said(rid, project, role, {}, notes)
        _project_commit(rid, project, parts, held, why, source)
    return _project_said(rid, project, role, parts, notes)


def clear_project(rid: str, body: dict) -> dict:
    """POST /api/roles/<id>/project/clear: the project uses the role as it is everywhere, as a new version of its own
    version, so it can be undone."""
    hub.the_person("change a role")
    with _lock:
        project, held, ph = _project_start(rid, body)
        if not _parts_of(ph["latest"]) and ph["current_bytes"] is None:
            raise Refused(f"{project} has no own version of this role.")
        _project_commit(rid, project, {}, held, "Cleared", "you")
    return _answer(rid, f"In {project} it is the same as everywhere now.", differs=[])


def project_back(rid: str, body: dict) -> dict:
    """POST /api/roles/<id>/project/back: a project's own version as it was at version n, as a new version."""
    hub.the_person("change a role")
    with _lock:
        project, held, ph = _project_start(rid, body)
        n = body.get("version")
        if not base.whole(n):
            raise Malformed("Say which version to go back to.")
        old, why = _load(_project_path(rid, project).parent / project / f"{n}.json")
        parts = _parts_of(old)
        if parts is None:
            raise Refused(f"There's no version {n} of {project}'s own version" + (f": {why}." if why else "."))
        role, _ = _usable(held)
        if parts:
            check({**{k: role[k] for k in EDITABLE if k in role}, **parts}, rid=rid)
        _project_commit(rid, project, parts, held, f"Back to version {n}", "you")
    return _project_said(rid, project, role, parts)


def starters(body: dict = None) -> dict:
    """POST /api/roles/starters: the starters that aren't here, added as they shipped."""
    hub.the_person("make a role")
    added = []
    with _lock:
        for rid, raw in _seeds().items():
            if not (root() / rid).exists():
                role, _ = check(raw, rid=rid)
                _forget(f"{rid}/")
                _commit(rid, role, "Came with the hub", "seed")
                added.append(rid)
        if added:
            _log("role-seed", "The starter roles: " + ", ".join(added))
    return {**listing(), "said": f"Added {len(added)} starter role{'s' if len(added) != 1 else ''}." if added else "Every starter role is here already.", "added": added}


def copy_agent(body: dict) -> dict:
    """POST /api/roles/copy: an agent file Claude Code already has, copied into a new role. The file is never changed."""
    hub.the_person("make a role")
    path = body.get("path") if isinstance(body, dict) else None
    row = agent_text(path)
    fields, text = _frontmatter(row["text"])
    with _lock:
        rid = _opt(body, "id", "Its id") or _free_id(re.sub(r"[^a-z0-9-]+", "-", row["name"].lower()).strip("-") + "-role")
        instructions = text.strip()
        own_limit = max(LIMIT, min(20000, len(instructions) + 1500))
        model = row["model"] if row["model"] and row["model"] != "inherit" and MODEL.match(row["model"]) else ""
        raw = {"id": rid, "name": (_opt(body, "name", "Its name") or row["name"].replace("-", " ").capitalize())[:40], "mark": "plain", "draft": True,
               "use_when": row["description"][:300] or f"As the agent file {row['name']} says.", "instructions": instructions[:6000],
               "steps": [{"id": "work", "name": "Do the work", "do": "Follow what it cares about, above.", "produces": "what the instructions ask for", "gate": "go"}],
               "done": ["What the instructions ask for, with how you checked it"],
               "skills": {"always": [s for s in row["skills"] if SKILL.match(s)][:20], "may": []},
               "model": model, "tools": [t for t in row["tools"] if TOOL.match(t)][:40], "limit": own_limit}
        role, notes = check(raw)
        if (root() / role["id"]).exists():
            raise Refused(f"There's a role called {role['id']} already. Choose another id.", field="id")
        _clash(role["id"])
        if len(instructions) > 6000:
            notes.append(f"Its text was cut to 6,000 characters: the file has {len(instructions):,}.")
        if own_limit > LIMIT:
            notes.append(f"Its limit is {own_limit:,} characters, to hold the file's text.")
        _forget(f"{role['id']}/")
        _commit(role["id"], role, f"Copied from {row['shown']}", f"copy:{row['shown']}")
        _log("role-copy", f"{row['shown']} as {role['id']}")
    return _answer(role["id"], f"{row['name']} is a role now, as a draft with one step. The file is as it was.", notes)


# ── what a role receives at its start ──
def _memory(project: str, rid: str) -> dict:
    """What the kit's SubagentStart hook prints for this project: its own script, run the way the hook runs it."""
    part = {"key": "memory", "label": "Principles and memory"}
    if not project:
        return {**part, "text": None, "about": "Pick a project to see the principles and memory this role gets there."}
    repos = hub.repos_of(hub.store_of(project))
    script = next((Path(r) / "scripts" / "memory_context.py" for r in repos if (Path(r) / "scripts" / "memory_context.py").is_file()), None)
    if script is None:
        return {**part, "text": None, "about": "This project has no memory kit, so a role starts there with no principles and no memory."}
    repo = str(script.parent.parent)
    # The kit's own script, in the project's own checkout, and nothing else: a file inside the repo (a link out of it
    # is refused), started by the hub's own interpreter, never one found on PATH, with no PYTHON* variables and no user site.
    real = os.path.realpath(script)
    if not real.startswith(os.path.realpath(repo) + os.sep) or not os.path.isfile(real):
        return {**part, "text": None, "about": "The kit's start script in this project isn't a file inside it, so it isn't run."}
    env = {k: v for k, v in base.ENV.items() if not k.startswith(("CLAUDE", "AGENT_MEMORY", "HUB_", "PYTHON"))}
    env.update(CLAUDE_PROJECT_DIR=repo, GIT_OPTIONAL_LOCKS="0")
    event = {"hook_event_name": "SubagentStart", "agent_type": rid, "cwd": repo, "session_id": "what-it-receives"}
    try:
        done = subprocess.run([sys.executable, "-E", "-s", real], input=json.dumps(event), cwd=repo, env=env, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as error:
        return {**part, "text": None, "about": f"The kit's start script didn't answer ({type(error).__name__}), so this can't be shown."}
    if done.returncode != 0:
        return {**part, "text": None, "about": "The kit's start script failed: " + (done.stderr.strip().splitlines() or ["no reason given"])[-1][:300]}
    if not done.stdout.strip():
        return {**part, "text": "", "about": "The kit prints nothing here: this checkout has no memory linked."}
    try:
        text = json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
    except (ValueError, KeyError, TypeError):
        return {**part, "text": None, "about": "The kit's start script answered in a shape the hub doesn't read."}
    return {**part, "text": text, "about": "What the kit's SubagentStart hook gives every helper in this project.", "chars": len(text), "words": len(text.split())}


def receives(rid: str, project: str = None, mode: str = "manual") -> dict:
    """GET /api/roles/<id>/receives: the exact text this role gets at its start, in labelled parts. Nothing is hidden;
    Claude Code's own system prompt is named, not shown, since the hub doesn't change it."""
    held = _role_or_refuse(rid)
    role, why = _usable(held)
    if role is None:
        raise Refused(why)
    role, problem = _project_view(role, project) if project else (role, "")
    found = {s["name"]: s for s in skills(project, every=not project)}
    agent = agent_of(role, mode, set(found))
    prompt = agent["prompt"]
    items = []
    for name in role["skills"]["always"]:
        if name not in found:
            items.append({"name": name, "missing": True, "text": "", "about": "Not installed: the role would start without it, and nothing says so."})
            continue
        try:
            text = skill_text(name, project)["text"]
        except Refused as gone:
            text = ""
            items.append({"name": name, "missing": True, "text": "", "about": str(gone)})
            continue
        items.append({"name": name, "from": found[name]["where"], "text": text, "words": len(text.split()), "about_words": about(len(text.split()))})
    total = sum(i.get("words", 0) for i in items)
    parts = [
        {"key": "role", "label": "The role", "text": prompt, "chars": len(prompt), "words": len(prompt.split()),
         "about": f"Version {held['version']}" + (f", with {project}'s own parts" if project and not problem and project_parts(rid, project) else "") + ": what it cares about, its steps and gates, done means, and how to record a step."
         + (f" {problem}" if problem else "") + (f" {held['outside']} This is the last version the hub wrote." if held["outside"] else "")},
        {"key": "skills", "label": "Skills read at its start", "items": items, "words": total,
         "about": "Read whole at every start." if items else "No skill is read at its start. Only the role's own text is."},
        _memory(project, rid),
        {"key": "claude", "label": "Claude Code's own system prompt, which the hub doesn't change", "text": None, "shown": False},
        {"key": "task", "label": "The task", "text": None,
         "about": "Not part of the role. The orchestrator writes it at launch: the brief, word for word, as a file, and this role's row of the approved plan."},
    ]
    return {"id": rid, "version": held["version"], "project": project or "", "mode": _mode(mode), "parts": parts,
            "agent": {k: v for k, v in agent.items() if k != "prompt"}, "missing": missing(role, set(found)), "outside": held["outside"], "project_problem": problem}


# ── Health ──
def health_row():
    """Settings › Health: a row only when something is wrong. A role, or a project's own version of one, changed outside
    the hub or unusable is a cross; a skill a role names that isn't installed is a note."""
    try:
        if not on() or not root().is_dir():
            return None
        outside, broken, lacking = [], [], []
        installed = {s["name"] for s in skills(every=True)}
        for rid in ids():
            held = _state(rid)
            role, why = _usable(held)
            name = (role or (held["shown"] if isinstance(held["shown"], dict) else {}) or {}).get("name", rid)
            if role is None:
                broken.append(name)
            elif held["outside"]:
                outside.append(name)
            for p in own_versions(rid) if role else []:
                if _project_view(role, p)[1]:
                    outside.append(f"{name} in {p}")
            if role and not role.get("off"):
                lacking += [f"{name} ({m['skill']})" for m in missing(role, installed)]
    except Exception:
        return {"name": "Roles", "ok": None, "text": "Couldn't check the roles.", "fix": ""}
    if outside or broken:
        said = []
        if outside:
            said.append(f"{', '.join(outside)}: changed outside the hub, or can't be used.")
        if broken:
            said.append(f"{', '.join(broken)}: no version the hub wrote can be used.")
        return {"name": "Roles", "ok": False, "text": " ".join(said) + " Settings › Roles shows each, with Keep and Go back. Sessions get the last version the hub wrote.", "fix": ""}
    if lacking:
        return {"name": "Roles", "ok": None, "text": f"A skill a role names isn't installed: {', '.join(lacking[:3])}" + (f" and {len(lacking) - 3} more" if len(lacking) > 3 else "")
                + ". The role would start without it.", "fix": ""}
    return None


# ── /api/roles ──
def route(method, parts, query, body):
    """Everything under /api/roles. `parts` is the path after it. Off, every address is one that doesn't exist, and
    nothing is read, seeded or written."""
    if not on():
        raise NotHere("Not found")
    one_of = lambda key: (query.get(key) or [""])[0] or None
    project, mode = one_of("project"), one_of("mode") or "manual"
    if project is not None and not PROJECT.match(project):
        raise Malformed("Say which project, by its name.")
    _ensure()
    body = body if isinstance(body, dict) else {}
    if method == "GET":
        if parts == []:
            return listing()
        if parts == ["skills"]:
            return {"skills": skills(project, every=not project)}
        if parts == ["skills", "read"]:
            return skill_text(one_of("name"), project)
        if parts == ["agents"]:
            return {"agents": agent_files(project, every=not project)}
        if parts == ["agents", "read"]:
            return agent_text(one_of("path"))
        if len(parts) == 1:
            return one(parts[0], project)
        if len(parts) == 2 and parts[1] == "receives":
            return receives(parts[0], project, mode)
        if len(parts) == 2 and parts[1] == "compiled":
            snap = snapshot(project, mode)
            if parts[0] not in snap["agents"]:
                _role_or_refuse(parts[0])
                raise Refused("It is turned off, or can't be read, so an orchestrator can't pick it.")
            return {"id": parts[0], "agent": snap["agents"][parts[0]], "missing": [m for m in snap["missing"] if m["role"] == parts[0]]}
    if method == "POST":
        if parts == []:
            return create(body)
        if parts == ["starters"]:
            return starters(body)
        if parts == ["copy"]:
            return copy_agent(body)
        if len(parts) == 2:
            act = {"duplicate": duplicate, "delete": delete, "restore": restore, "reset": reset, "back": back, "keep": keep,
                   "project": set_project}.get(parts[1])
            if act:
                return act(parts[0], body)
        if len(parts) == 3 and parts[1:] == ["project", "clear"]:
            return clear_project(parts[0], body)
        if len(parts) == 3 and parts[1:] == ["project", "back"]:
            return project_back(parts[0], body)
    if method == "PUT" and len(parts) == 1:
        return save(parts[0], body)
    raise NotHere("Not found")
