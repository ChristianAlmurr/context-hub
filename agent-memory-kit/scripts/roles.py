#!/usr/bin/env python3
"""Which role a helper is, from the roles file Context Hub writes. Data only: nothing here writes the file or obeys it.

Context Hub starts an orchestrator session with HUB_ROLES_FILE set: a JSON file of the roles that session was given,
`{role id: {"version": n, "name": "...", "steps": ["id", …]}}`, kept by the hub as it was when the session started.
A helper's hook input names its role (`agent_type`) and itself (`agent_id`). With both, the kit:

- gives the helper a scratchpad of its own, `agents/<role>-<first 8 of its agent id>/` (memory_context.py), so two
  helpers of one role don't write one file;
- tells it the `--role <id>@<version>` that memwrite.py writes in each log row;
- remembers, at the helper's start, which role and version it was (remember()), so the session archive and the dream's
  batch can say so in the header of its run long after the variable is gone (recorded()).

Without the variable, with a file that can't be read, or for an agent type the file doesn't name, nothing changes.
The file is data and can be wrong: it is read only if it is a plain file under MAX_FILE bytes holding a JSON object,
and a role is taken only when its id is a slug, its version a whole number and its name plain text. A name with a
control character or a line break makes its role unknown; a long one is cut. What is printed is never more than that.
"""
import json, os, re, stat, time, unicodedata
from pathlib import Path

SLUG = r"[a-z0-9][a-z0-9-]{0,39}"  # a role id or a step id: lowercase, as the hub names a role in --agents
NUMBER = r"(?:0|[1-9][0-9]{0,5})"  # a role's version
ROLE_ARG = re.compile(rf"({SLUG})@({NUMBER})")  # memwrite.py --role
STEP_ARG = re.compile(SLUG)  # memwrite.py --step
AGENT_ID = re.compile(r"[0-9A-Za-z]{8,64}")  # Claude Code's agent ids are hex; the transcript is subagents/agent-<id>.jsonl
SESSION_ID = re.compile(r"[0-9A-Za-z][0-9A-Za-z_-]{0,99}")
MAX_FILE = 256_000  # bytes of a roles file: a few dozen roles are a few kilobytes
MAX_ROLES = 200
MAX_NAME = 60  # characters of a role's name as it is printed
UNPLAIN = re.compile(r"[\x00-\x1f\x7f-\x9f  ]")  # a line break or a control character: the file is wrong


def state() -> Path:
    """Where the kit remembers which role each helper was: one small file per helper, outside every repo and store."""
    return Path.home() / ".local" / "state" / "agent-memory" / "roles"


def shown(name: str) -> str:
    """A role's name as it may be printed into a session: no tag, no backtick, nothing invisible, MAX_NAME characters at most."""
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C")
    name = " ".join(name.replace("`", "'").replace("<", "‹").replace(">", "›").split())
    return name if len(name) <= MAX_NAME else name[:MAX_NAME - 1].rstrip() + "…"


def role_of(key, value):
    """One role of the file, checked: {"version", "name", "steps"}, or None when any part of it is not what the hub writes."""
    if not isinstance(key, str) or not re.fullmatch(SLUG, key) or not isinstance(value, dict):
        return None
    version, name, steps = value.get("version"), value.get("name", key), value.get("steps", [])
    if type(version) is not int or not re.fullmatch(NUMBER, str(version)):
        return None
    if not isinstance(name, str) or UNPLAIN.search(name) or len(name) > 4 * MAX_NAME or not shown(name):
        return None
    if not isinstance(steps, list) or len(steps) > 100 or not all(isinstance(step, str) and STEP_ARG.fullmatch(step) for step in steps):
        return None
    return {"version": version, "name": shown(name), "steps": list(steps)}


def table(path=None) -> dict:
    """The roles of the file HUB_ROLES_FILE names (or `path`): {id: {"version", "name", "steps"}}. Empty for no file, and for one
    that is not a plain file of at most MAX_FILE bytes holding a JSON object. A role that is wrong is left out."""
    path = path if path is not None else os.environ.get("HUB_ROLES_FILE", "")
    if not path:
        return {}
    try:
        found = os.stat(path)
        if not stat.S_ISREG(found.st_mode) or found.st_size > MAX_FILE:  # a fifo or a device would hang the hook
            return {}
        with open(path, "rb") as handle:
            raw = handle.read(MAX_FILE + 1)
        data = json.loads(raw.decode("utf-8")) if len(raw) <= MAX_FILE else None
    except Exception:  # whatever is wrong with it (not there, not UTF-8, not JSON, nested too deep), it names no role
        return {}
    if not isinstance(data, dict) or len(data) > MAX_ROLES:
        return {}
    roles = {}
    for key, value in data.items():
        role = role_of(key, value)
        if role:
            roles[key] = role
    return roles


def helper(event: dict, path=None):
    """The role of the helper a hook input is about, from the roles file: {"role", "version", "name", "memory"}, or None.

    None without the file, for a session's own start (no agent id) and for an agent type the file does not name.
    `memory` is the helper's memory name, so its scratchpad: the role and the first 8 characters of its agent id.
    """
    if not isinstance(event, dict):
        return None
    kind, agent = event.get("agent_type"), event.get("agent_id")
    if not isinstance(kind, str) or not isinstance(agent, str) or not AGENT_ID.fullmatch(agent) or not re.fullmatch(SLUG, kind):
        return None
    role = table(path).get(kind)
    if not role:
        return None
    return {"role": kind, "version": role["version"], "name": role["name"], "memory": f"{kind}-{agent[:8].lower()}"}


def tag(found: dict) -> str:
    """How a role is written in a log row and a header: <id>@<version>."""
    return f"{found['role']}@{found['version']}"


def line(found: dict) -> str:
    """The role as the header of a helper's run names it: `designer@3 (Designer)`."""
    return tag(found) + (f" ({found['name']})" if found.get("name") and found["name"] != found["role"] else "")


def record_of(session: str, agent: str) -> Path:
    """The file that remembers one helper's role. Named as the archive names the helper's run, with .json for .md."""
    return state() / f"{session}--agent-{agent}.json"


def remember(event: dict, found: dict):
    """Keep, at a helper's start, which role and version it was. Quietly nothing when that can't be done."""
    session, agent = event.get("session_id"), event.get("agent_id")
    if not isinstance(session, str) or not SESSION_ID.fullmatch(session) or not isinstance(agent, str) or not AGENT_ID.fullmatch(agent):
        return
    try:
        folder = state()
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = record_of(session, agent)
        tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as handle:
            json.dump({"role": found["role"], "version": found["version"], "name": found["name"]}, handle)
        os.replace(tmp, path)
    except OSError:
        pass


def recorded(transcript: Path):
    """The role a helper's run was, for its transcript (…/<session>/subagents/agent-<id>.jsonl): as remember() kept it, or None.

    None for a session's own transcript, a helper with no role, and a record that is not what remember() writes. When
    Claude Code's own note beside the transcript names another agent type, the record is not believed either.
    """
    transcript = Path(transcript)
    if transcript.parent.name != "subagents" or not transcript.stem.startswith("agent-"):
        return None
    session, agent = transcript.parent.parent.name, transcript.stem[len("agent-"):]
    if not SESSION_ID.fullmatch(session) or not AGENT_ID.fullmatch(agent):
        return None
    try:
        path = record_of(session, agent)
        if not stat.S_ISREG(path.stat().st_mode) or path.stat().st_size > 4000:
            return None
        kept = json.loads(path.read_text())
        role = role_of(kept.get("role"), {"version": kept.get("version"), "name": kept.get("name")})
    except Exception:
        return None
    if not role:
        return None
    try:
        kind = json.loads(transcript.with_name(transcript.stem + ".meta.json").read_text()).get("agentType")
    except Exception:
        kind = None
    if kind is not None and kind != kept["role"]:
        return None
    return {"role": kept["role"], "version": role["version"], "name": role["name"]}


def prune(days: int):
    """Forget the roles of helpers whose runs the archive no longer keeps."""
    try:
        cutoff = time.time() - days * 86400
        for path in state().glob("*.json"):
            if path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
    except OSError:
        pass
