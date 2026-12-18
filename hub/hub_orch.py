"""An orchestrator's plan, runs and gates. See docs/design/orchestrator-prs-templates.md, phase 1.

Claude Code runs the agents; this module only holds files. Everything of one orchestrator session is in
<state>/orch/<sid>/:

  brief.md            the person's own words, the source of truth handed to every role
  roles.json          {id: {version, name, steps: [ids]}}: what the kit reads (HUB_ROLES_FILE)
  team.json           the roles as they were at the start, whole: steps, gates, proof, mark (hooks check against these)
  agents.json         the compiled --agents JSON, passed again on every resume
  orchestrator.md     the orchestrator's text (--append-system-prompt-file)
  meta.json           the session, its project, folder, brief id, missing skills and roles left out
  plan.json           each version of the plan, as proposed (hub_plan.py) or as the person changed it
  person.json         a signed copy of the person's decisions (the approved plan, gate answers, what they stopped), bound
                      to this session. The hub server's own record is <state>/orch-ledger/<sid>.json and its memory;
                      this copy is what the hooks read only while the hub isn't running
  plan-approved.json  a readable copy of the approved plan, for the orchestrator
  settings.json       the session's own --settings: the orchestrator hooks and rules, and its own drafts folder
  runs/<agent-id>.json each role run: role, version, plan row, worktree, steps with what each produced, how it ended
  gates/<gate>.json   a role's question, opened by hub_step.py wait; its answer is in person.json
  launches.jsonl      role launches the Agent hook let through, matched to a run by SubagentStart
  tell.jsonl          what the hub has to tell the orchestrator, handed over by its next hook

The top of this module needs nothing of the hub's server: the hooks (hub_gate.py) and the scripts sessions run
(hub_plan.py, hub_step.py) import it in a session's environment, where hub_base can't be imported. What only the
server does imports the hub lazily, further down.
"""
import contextlib, fcntl, hashlib, hmac, json, os, re, shlex, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SID = re.compile(r"^[a-f0-9]{8}\Z")
RUN = re.compile(r"^[A-Za-z0-9_-]{4,64}\Z")
GATE = re.compile(r"^[a-z0-9][a-z0-9-]{2,90}\Z")
ENDED = ("finished", "not finished", "stopped", "stopped when the session closed")
WORDS = 4000  # the most of the person's words a gate answer keeps
MOST_VERSIONS = 50  # the versions of one plan a session keeps
AGENTS_MOST = 200_000  # the compiled --agents JSON goes on Claude Code's command line: bytes at most
OUTSIDE = "Changed outside the hub: not your approval"

# Seams for the tests, and for the parts built beside this one: the roles module (hub_roles: on(), snapshot(project,
# mode), wish(ids)), how text reaches a running session, and a setting's value.
ROLES = None
SEND = None
SETTING = None


# ── files ──

def read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    spare = path.parent / f".{path.name}.{os.getpid()}"
    with open(spare, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(spare, path)


def append_line(path, row: dict):
    """One JSON row on a line of its own: a file cut off mid-line (no newline at its end) gets one first, so this row and
    every one after it stay readable."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "ab") as f:
        lead = b""
        if f.tell():
            with open(path, "rb") as r:
                r.seek(-1, os.SEEK_END)
                lead = b"" if r.read(1) == b"\n" else b"\n"
        f.write(lead + (json.dumps(row) + "\n").encode())


def lines_of(path) -> list:
    """Each JSON line of a file. A bad line is skipped on its own, so one cut-off row never hides the rest."""
    out = []
    try:
        with open(path, errors="replace") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        return []
    return out


def now_iso(at: float = None) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at if at is not None else time.time()))


class Orch:
    """One orchestrator session's folder."""

    def __init__(self, folder):
        self.dir = Path(folder)
        self.state = self.dir.parent.parent
        self._meta = None

    def __repr__(self):
        return f"Orch({self.dir})"

    @property
    def sid(self) -> str:
        return self.dir.name

    def path(self, *parts) -> Path:
        return self.dir.joinpath(*parts)

    @contextlib.contextmanager
    def lock(self):
        """One writer at a time: hooks run side by side for parallel tool calls and parallel helpers."""
        with open(self.dir / ".lock", "a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    @property
    def meta(self) -> dict:
        if self._meta is None:
            self._meta = read_json(self.dir / "meta.json", {}) or {}
        return self._meta

    def team(self) -> dict:
        return read_json(self.dir / "team.json", {}) or {}

    def roles(self) -> dict:
        """{id: role} as the session started with them."""
        return {r["id"]: r for r in self.team().get("roles", []) if isinstance(r, dict) and r.get("id")}

    def plan_file(self) -> dict:
        return read_json(self.dir / "plan.json", {"versions": []}) or {"versions": []}

    def person(self) -> dict:
        """The person's decisions: in the hub server, its own record (record()); in a hook or a script, the signed copy,
        only if the signature holds and names this session. Anything else counts as no decision at all."""
        return decisions(self)

    def runs(self) -> list:
        folder = self.dir / "runs"
        out = [read_json(p) for p in sorted(folder.glob("*.json"))] if folder.is_dir() else []
        return sorted((r for r in out if isinstance(r, dict) and r.get("id")), key=lambda r: r.get("started") or 0)

    def run(self, rid: str):
        return read_json(self.dir / "runs" / f"{rid}.json") if RUN.match(rid or "") else None

    def save_run(self, run: dict):
        write_json(self.dir / "runs" / f"{run['id']}.json", run)

    def gates(self) -> list:
        folder = self.dir / "gates"
        out = [read_json(p) for p in sorted(folder.glob("*.json"))] if folder.is_dir() else []
        return sorted((g for g in out if isinstance(g, dict) and g.get("id")), key=lambda g: g.get("opened") or 0)

    def gate(self, gid: str):
        return read_json(self.dir / "gates" / f"{gid}.json") if GATE.match(gid or "") else None

    def save_gate(self, gate: dict):
        write_json(self.dir / "gates" / f"{gate['id']}.json", gate)


def find(state, sid: str):
    """The orchestrator folder of a session, or None."""
    if not SID.match(sid or ""):
        return None
    folder = Path(state) / "orch" / sid
    return Orch(folder) if (folder / "meta.json").is_file() else None


def drafts_of(o: Orch) -> Path:
    """<state>/drafts/<sid>/: the one folder outside a checkout that this session and its roles may write without being
    asked (an allow rule in session_settings). A plan, a sentence or a question goes there as a file, so the command that
    hands it over carries only a path: Claude Code checks a command's quoting before it runs, and asks (or, for a role,
    refuses) when it can't, e.g. a quote after a brace in a heredoc."""
    return o.state / "drafts" / o.sid


class Unreadable(ValueError):
    pass


def read_text_file(o: Orch, path: str, most: int) -> str:
    """A file a session hands a script (--produced-file, --text-file, --ask, a plan): text, at most `most` bytes, and
    never one of the hub's own files under the state folder (its drafts folder aside), whatever link leads there."""
    real = own_file(o, path)
    if not os.path.isfile(real):
        raise Unreadable(f"{path} isn't a file. Write it first, with the Write tool.")
    if os.path.getsize(real) > most:
        raise Unreadable(f"{path} is too long: keep it under {most // 1000} KB.")
    try:
        with open(real, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError as error:
        raise Unreadable(f"Can't read {path}: {error.strerror}.")


def from_env():
    """The orchestrator folder a hook or a script runs for: HUB_ORCH, which the hub put in the session's environment."""
    folder = os.environ.get("HUB_ORCH", "")
    if not folder or not os.path.isabs(folder) or not os.path.isfile(os.path.join(folder, "meta.json")):
        return None
    return Orch(folder)


def own_file(o: Orch, path: str) -> str:
    """The real path of a file a session hands a script, if it is one of its own: in the session's checkout (its
    worktrees are inside it) or its own drafts folder, and never one of the hub's files under the state folder."""
    real = os.path.realpath(path or "")
    state = os.path.realpath(o.state)
    drafts = os.path.realpath(drafts_of(o))
    inside = lambda root: bool(root) and (real == root or real.startswith(root.rstrip("/") + "/"))
    if inside(drafts):
        return real
    if inside(state):
        raise Unreadable(f"{path} is one of Context Hub's own files: hand over a file of yours.")
    roots = [os.path.realpath(r) for r in (o.meta.get("folder"), o.meta.get("repo")) if isinstance(r, str) and r]
    if not any(inside(r) for r in roots):
        raise Unreadable(f"{path} isn't in this session's checkout or its drafts folder ({drafts_of(o)}/): hand over a file of yours.")
    return real


def switched_on(o: Orch) -> bool:
    """For the scripts (hub_plan.py, hub_step.py): the feature switch as the hub's config says now (feature_orchestrator,
    on by default), read from the config the hub named at the start. It can only make them record less. The hooks never
    read it: a session could write that file; they take the switch from the hub's proven answer (ask_hub, "on")."""
    config = o.meta.get("config")
    if not config:
        return True
    settings = (read_json(config, {}) or {}).get("settings")
    return not (isinstance(settings, dict) and settings.get("feature_orchestrator") is False)


SWITCHED_OFF = "Context Hub: the Orchestrator is switched off, so nothing can answer its questions or approve its plan. Turn it on in Settings › Features to answer; until then no role starts or is woken."


# ── the person's decisions ──
# The hub server is their source of truth: it keeps its own record of every decision it made, in memory and in
# <state>/orch-ledger/<sid>.json (signed), and the pages, the state row and evidence are read from that. person.json is
# a signed copy, bound to the session, which the hooks ask the running hub instead of (ask_hub); while the hub isn't
# running they read only what in it can refuse (a stop), and refuse whatever needs the person's yes. A program that runs
# as the person (a session's own Bash among them, when it may run commands without asking) can read the key and write
# both files: while the hub runs that is seen, put back and said as "Changed outside the hub" (audit); while it doesn't,
# nothing is let through on the strength of them (hub/README.md, Orchestrator, what this can't prevent).

def key_path(state) -> Path:
    return Path(state) / "orch-key"


def _key(state, make: bool = False) -> bytes:
    path = key_path(state)
    try:
        return path.read_bytes()
    except OSError:
        if not make:
            return b""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(os.urandom(32).hex().encode())
    return path.read_bytes()


def _mac(key: bytes, body: dict) -> str:
    return hmac.new(key, json.dumps(body, sort_keys=True, separators=(",", ":")).encode(), hashlib.sha256).hexdigest()


def verified(state, path, sid: str = None) -> dict:
    """The signed body of a file, if the hub's signature holds and (given `sid`) it names that session; else {}."""
    raw = read_json(path)
    key = _key(state)
    if not isinstance(raw, dict) or not key or not isinstance(raw.get("body"), dict):
        return {}
    if sid is not None and raw["body"].get("sid") != sid:
        return {}
    return raw["body"] if hmac.compare_digest(str(raw.get("mac", "")), _mac(key, raw["body"])) else {}


def ledger_path(state, sid: str) -> Path:
    return Path(state) / "orch-ledger" / f"{sid}.json"


def _server() -> bool:
    """In the hub server's process (it imports hub_base), not in a hook or a script a session runs."""
    return "hub_base" in sys.modules


def decisions(o: Orch) -> dict:
    """The person's decisions. In the server: its own record. Elsewhere: the signed copy bound to this session."""
    if _server():
        return record(o)["person"]
    body = verified(o.state, o.dir / "person.json", o.sid)
    return {k: v for k, v in body.items() if k != "sid"}


def person_now(o: Orch) -> dict:
    """The person's decisions as ask_hub has them: from the hub; with the hub down, only what refuses (refusing_only);
    {} (nothing decided) when the hub is there but couldn't confirm."""
    source, person, _ = ask_hub(o)
    return person if source in ("hub", "down") else {}


def refusing_only(person: dict) -> dict:
    """Of the signed copy, only what can refuse: the person's stops (a role's, and stop everything). Their approval,
    answers and resumes are left out, so nothing read from it lets a role start, wake or finish past a gate; a stop
    in it holds, and an unanswered gate stays shut."""
    return {k: person[k] for k in ("stopped", "halted") if k in person}


HUB_DOWN = "The hub isn't running, so it can't confirm your yes. Start the hub and try again."
NO_ADDRESS = ("This session wasn't given the hub's address, so the hub can't confirm your yes. Start the session again from "
              "the hub.")
PATIENCE = 3.0  # seconds a hook waits for a hub that is restarting (its address answers nothing) before it refuses


NONCE = re.compile(r"^[a-f0-9]{32,128}\Z")


def answer_proof(key: bytes, sid: str, nonce: str, answer: str) -> str:
    """The hub's proof that an answer to a hook's question is its own: an HMAC, with the key the signed copy uses, over
    the session, the hook's fresh nonce and the exact text of the answer. Without the key nothing else can make one, and
    an answer kept from an earlier question carries an old nonce."""
    return hmac.new(key, b"\n".join((b"context-hub orchestrator answer", sid.encode(), nonce.encode(), answer.encode())), hashlib.sha256).hexdigest()


def ask_hub(o: Orch, timeout: float = 4.0, patience: float = None):
    """For a hook or a script: the person's decisions as the running hub holds them. Returns (source, person, why):
    ("hub", {...}) from the hub, proven; ("down", {...}, why) when nothing listens at the hub's address after waiting
    `patience` seconds for a restart (or the session was given no address): then the person is only what of the signed
    copy can refuse (refusing_only), and the hooks refuse whatever needs a yes; (None, None, why) when the hub is there
    but couldn't confirm (a wrong token, an error, too slow), or what answered couldn't prove it is the hub: then nothing
    is let through. The signed copy never lets anything through: a session that read the key can sign one, and an
    older one put back (with the hub's socket moved aside) carries an older yes. The question carries the session's
    own token (HUB_ORCH_TOKEN), which the session can read too: replayed, it gets that session's decisions and nothing
    else. And a fresh nonce: the hub's answer comes with answer_proof over it, checked here with the key before a word
    of it is believed, so a listener the session started at the hub's address (its socket file deleted and bound
    again, or its port while the hub is down) or an answer played back is refused."""
    if _server():
        return "hub", server_person(o), ""
    where, token = os.environ.get("HUB_ORCH_SERVER", ""), os.environ.get("HUB_ORCH_TOKEN", "")
    if not where:
        return "down", refusing_only(decisions(o)), NO_ADDRESS
    import socket
    config = read_json(o.meta.get("config") or "", {}) or {}
    origin = str(config.get("origin") or "")
    host = origin.split("://", 1)[-1].split("/", 1)[0]
    head = [None, f"Host: {host}", "Connection: close"]
    if config.get("login"):
        head.append(f"Tailscale-User-Login: {config['login']}")
    elif config.get("key"):
        head.append(f"Cookie: hub_key={config['key']}")
    until = time.time() + (PATIENCE if patience is None else patience)
    while True:
        nonce = os.urandom(16).hex()
        head[0] = f"GET /api/orch/{o.sid}/person?token={token}&nonce={nonce} HTTP/1.1"
        raw = b""
        try:
            if where.startswith("unix:"):
                conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                conn.settimeout(timeout)
                try:
                    conn.connect(where[5:])
                except OSError:
                    conn.close()
                    raise
            else:
                addr, _, port = where[4:].rpartition(":")
                conn = socket.create_connection((addr, int(port)), timeout=timeout)
        except (ConnectionRefusedError, FileNotFoundError, ConnectionResetError):
            raw = None  # nothing listens there: the hub isn't running, or is restarting
        except (OSError, ValueError) as error:
            return None, None, f"the hub didn't answer ({type(error).__name__})"
        if raw is not None:
            try:
                with conn:
                    conn.sendall(("\r\n".join(head) + "\r\n\r\n").encode())
                    while len(raw) < 2_000_000:
                        got = conn.recv(65536)
                        if not got:
                            break
                        raw += got
            except (ConnectionResetError, BrokenPipeError):
                raw = b""
            except OSError as error:
                return None, None, f"the hub didn't answer ({type(error).__name__})"
            if raw:
                break
            raw = None  # it closed without a word: a hub going down
        if time.time() >= until:
            return "down", refusing_only(decisions(o)), HUB_DOWN
        time.sleep(0.2)
    top, _, body = raw.partition(b"\r\n\r\n")
    status = top.split(b" ", 2)[1:2]
    try:
        data = json.loads(body.decode() or "null")
    except ValueError:
        data = None
    if status != [b"200"] or not isinstance(data, dict) or not ({"answer", "proof"} <= set(data) or isinstance(data.get("person"), dict)):
        said = (data or {}).get("error") if isinstance(data, dict) else ""
        return None, None, f"the hub answered {(status or [b'nothing'])[0].decode()}" + (f": {said}" if said else "")
    answer, proof, key = data.get("answer"), data.get("proof"), _key(o.state)
    if not (key and isinstance(answer, str) and isinstance(proof, str) and hmac.compare_digest(proof, answer_proof(key, o.sid, nonce, answer))):
        return None, None, "what answered at the hub's address couldn't prove it is the hub"
    try:
        data = json.loads(answer)
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("person"), dict):
        return None, None, "the hub's answer couldn't be read"
    person = data["person"]
    if isinstance(data.get("gates"), list):
        person["_gates"] = [g for g in data["gates"] if isinstance(g, dict) and g.get("id")]  # the open questions as the hub holds them
    person["_runs"] = [r for r in data.get("runs") or [] if isinstance(r, dict) and isinstance(r.get("id"), str)]  # the runs the hub knows
    person["_on"] = data.get("on") is not False  # the feature switch, as the hub holds it (Settings), never as a file says
    return "hub", person, ""


def stop_holds(person: dict, rid: str) -> bool:
    """The person's stop of a role holds, in their own decisions (the hub's record, or its signed copy): stopped, and
    neither resumed by them since nor lifted by their approval of a plan after it. What a run file says doesn't count."""
    stopped = (person.get("stopped") or {}).get(rid) if isinstance(person.get("stopped"), dict) else None
    if not isinstance(stopped, (int, float)) or not stopped:
        return False
    plan = person.get("plan") if isinstance(person.get("plan"), dict) else {}
    approved = (plan.get("at") or 0) if plan.get("decision") == "approve" else 0
    lifted = (person.get("resumed") or {}).get(rid) if isinstance(person.get("resumed"), dict) else 0
    return stopped > approved and not (isinstance(lifted, (int, float)) and lifted > stopped)


# ── the team ──

def gate_of(step: dict) -> str:
    gate = step.get("gate")
    if isinstance(gate, dict):
        gate = gate.get("kind") or gate.get("type")
    return gate if gate in ("go", "check", "wait") else "go"


def steps_of(role: dict) -> list:
    return [s for s in role.get("steps") or [] if isinstance(s, dict) and isinstance(s.get("id"), str) and s["id"]]


def role_name(o: Orch, rid: str) -> str:
    role = o.roles().get(rid) or {}
    return str(role.get("name") or rid or "A role")


def is_reviewer(role: dict) -> bool:
    return str(role.get("id", "")).lower() == "reviewer" or str(role.get("name", "")).lower() == "reviewer"


# ── the plan ──

def plan_state(o: Orch, person: dict = None) -> dict:
    """Where the plan stands: none (nothing proposed), alone (working alone, recorded), waits (for the person, also
    after they asked for a change), approved (by the person, or by the hub for a small plan, which only the hub server
    decides, from its own setting), refused (the person said to work alone), stopped (the person stopped everything).
    With the version and rows in force. `person`: the decisions to judge by (default: decisions(o))."""
    versions = o.plan_file().get("versions") or []
    person = decisions(o) if person is None else person
    decided = person.get("plan") if isinstance(person.get("plan"), dict) else {}
    out = {"state": "none", "version": 0, "plan": None, "by": "", "at": None, "changed": [], "halted": person.get("halted")}
    if not versions:
        return out
    latest = versions[-1]
    out.update(version=latest.get("n"), plan=latest.get("plan"))
    if (latest.get("plan") or {}).get("alone"):
        out.update(state="alone", by="orchestrator", at=latest.get("at"))
    elif decided and decided.get("proposed") == latest.get("n") and decided.get("decision") in ("approve", "alone"):
        state = "approved" if decided.get("decision") == "approve" else "refused"
        out.update(state=state, by=decided.get("by") or "person", at=decided.get("at"), changed=decided.get("changed") or [],
                   plan=decided.get("plan") if state == "approved" else latest.get("plan"), version=decided.get("version") or latest.get("n"))
        if decided.get("small"):
            out["small"] = True
    else:
        out.update(state="waits", at=latest.get("at"))
        if decided and decided.get("proposed") == latest.get("n") and decided.get("decision") == "say":
            out["asked"] = decided.get("words") or ""
    if person.get("halted") and out["state"] == "approved" and (decided.get("at") or 0) < person["halted"]:
        out["state"] = "stopped"
    return out


def gates_of(o: Orch, person: dict) -> list:
    """The gates as the running hub holds them, when the decisions came from it (ask_hub); else as on disk."""
    return person["_gates"] if isinstance(person.get("_gates"), list) else o.gates()


def open_gates(o: Orch, person: dict, rid: str = None, gates: list = None) -> list:
    """The gates still waiting for the person's answer (of one run, given `rid`)."""
    answers = person.get("answers") or {}
    return [g for g in (gates_of(o, person) if gates is None else gates) if g["id"] not in answers and (rid is None or g.get("run") == rid)]


# ── evidence for learning (phase 3 reads it) ──

KINDS = ("plan-approved", "plan-changed", "plan-refused", "gate-answered", "step-sent-back", "run-not-finished",
         "run-finished", "run-stopped", "run-resumed", "review-finding", "changed-outside",
         # pull requests (hub_prs.py): what happened to one, and what the person asked of an agent for it
         "pr-opened", "pr-check-failed", "pr-check-passed", "pr-comment", "pr-review", "pr-conflict", "pr-request", "pr-merged",
         "pr-closed", "pr-closed-why")
BY = ("person", "hub", "reviewer", "outside")


def evidence(state, project: str, kind: str, session: str, by: str, text: str = None, brief: str = None, role: str = None,
             version=None, step: str = None, run: str = None, pr: str = None, more: dict = None) -> dict:
    """One line in <state>/evidence/<project>.jsonl: {at, kind, project, session, brief?, role?, version?, step?, run?, pr?,
    by, text?, more?}. The only writer of that file. by "outside" marks words the person didn't write."""
    if kind not in KINDS or by not in BY or not re.match(r"^[A-Za-z0-9@][A-Za-z0-9._@-]{0,80}\Z", project or ""):
        raise ValueError(f"not evidence: {kind} by {by} for {project!r}")
    row = {"at": now_iso(), "kind": kind, "project": project, "session": session}
    for name, value in (("brief", brief), ("role", role), ("version", version), ("step", step), ("run", run), ("pr", pr)):
        if value not in (None, ""):
            row[name] = value
    row["by"] = by
    if text not in (None, ""):
        row["text"] = str(text)[:WORDS]
    if more:
        row["more"] = more
    append_line(Path(state) / "evidence" / f"{project}.jsonl", row)
    return row


def evidence_for(o: Orch, kind: str, by: str, run: dict = None, **fields) -> dict:
    role = (run or {}).get("role") or fields.pop("role", None)
    version = (run or {}).get("version") if run else fields.pop("version", None)
    return evidence(o.state, o.meta.get("project", ""), kind, o.sid, by, brief=o.meta.get("brief") or None, role=role,
                    version=version, run=(run or {}).get("id") or fields.pop("run", None), **fields)


# ── telling the orchestrator ──

def queue_tell(o: Orch, text: str, kind: str = "note"):
    """Something the orchestrator must hear: its next hook (a prompt, an agent's return, a resume) hands it over."""
    append_line(o.dir / "tell.jsonl", {"at": time.time(), "kind": kind, "text": text})


def take_tells(o: Orch) -> str:
    """What waits to be told, once. Under the lock, so two hooks never hand the same note twice."""
    with o.lock():
        rows = lines_of(o.dir / "tell.jsonl")
        undelivered = [r for r in rows if not r.get("delivered")]
        if not undelivered:
            return ""
        now = time.time()
        for r in rows:
            r.setdefault("delivered", now)
        tmp = o.dir / ".tell.tmp"
        tmp.write_text("".join(json.dumps(r) + "\n" for r in rows))
        os.replace(tmp, o.dir / "tell.jsonl")
    return "\n".join(r["text"] for r in undelivered)


# ── what the pages read ──

def step_in_hand(o: Orch, run: dict):
    role = o.roles().get(run.get("role")) or {}
    done = {s.get("id") for s in run.get("steps") or []}
    for index, step in enumerate(steps_of(role)):
        if step["id"] not in done:
            return {"id": step["id"], "name": step.get("name") or step["id"], "n": index + 1, "of": len(steps_of(role))}
    return None


def run_view(o: Orch, run: dict, gates: dict) -> dict:
    roles = o.roles()
    role = roles.get(run.get("role")) or {}
    steps = {s["id"]: s for s in steps_of(role)}
    done = [{"id": s.get("id"), "name": (steps.get(s.get("id")) or {}).get("name") or s.get("id"), "at": s.get("at"),
             "produced": s.get("produced")} for s in run.get("steps") or []]
    waits = gates.get(run.get("waits")) if run.get("state") == "waits" else None
    handed = [s["produced"] for s in run.get("steps") or [] if isinstance(s.get("produced"), str) and ("/" in s["produced"] or "." in s["produced"]) and " " not in s["produced"].strip()]
    tree = run.get("worktree") if isinstance(run.get("worktree"), dict) else None
    if tree:
        tree = {**tree, "gone": not os.path.isdir(tree.get("path") or "")}
    return {"id": run["id"], "agent": run["id"], "role": run.get("role"), "name": role.get("name") or run.get("role"), "mark": role.get("mark"),
            "version": run.get("version"), "row": run.get("row"), "state": run.get("state"), "end": run.get("end"),
            "started": run.get("started"), "ended": run.get("ended"), "step": step_in_hand(o, run), "steps": done,
            "of": len(steps), "waits": {"gate": waits["id"], "question": waits.get("question")} if waits else None, "handed": handed,
            "touched": run.get("touched") or [], "worktree": tree, "sent_back": run.get("sent_back") or 0, "missing": run.get("missing") or [],
            "report": run.get("report"), "stopped_by": run.get("stopped_by")}


def gate_view(o: Orch, gate: dict, answers: dict) -> dict:
    answer = answers.get(gate["id"])
    return {"id": gate["id"], "run": gate.get("run"), "role": gate.get("role"), "name": role_name(o, gate.get("role")),
            "step": gate.get("step"), "step_name": gate.get("step_name"), "question": gate.get("question"), "options": gate.get("options") or [],
            "proposal": gate.get("proposal"), "copy": gate.get("copy"), "opened": gate.get("opened"),
            "answer": {"words": answer.get("words"), "choice": answer.get("choice"), "at": answer.get("at")} if answer else None,
            "delivered": gate.get("delivered")}


def line(o: Orch, plan: dict = None, runs: list = None, gates: list = None) -> str:
    """The quiet line under the session in the sidebar and on Home: 'Designer waits for you · 2 working'."""
    plan = plan or plan_state(o)
    runs = o.runs() if runs is None else runs
    gates = o.gates() if gates is None else gates
    waiting = open_gates(o, o.person(), gates=gates)
    parts = []
    if plan["state"] == "waits":
        parts.append("The plan waits for you")
    names = list(dict.fromkeys(role_name(o, g.get("role")) for g in waiting))
    if names:
        parts.append(f"{' and '.join(names)} {'waits' if len(names) == 1 else 'wait'} for you")
    working = [r for r in runs if r.get("state") == "working"]
    if len(working) == 1:
        parts.append(f"{role_name(o, working[0].get('role'))} working")
    elif working:
        parts.append(f"{len(working)} working")
    if not parts:
        if plan["state"] == "none":
            return "Planning"
        if plan["state"] in ("alone", "refused"):
            return "Working alone"
        if plan["state"] == "stopped":
            return "Stopped"
        # How the runs ended, each kind said for what it is: only "finished" is done. A run that ended not finished,
        # was stopped, or stopped when the session closed is never counted or worded as done.
        ended = []
        for word, ends in (("not finished", ("not finished",)), ("stopped", ("stopped", "stopped when the session closed")), ("done", ("finished",))):
            group = [r for r in runs if r.get("end") in ends]
            if group:
                ended.append(f"{len(group)} {word}" if len(group) > 1 else f"{role_name(o, group[-1].get('role'))} {word}")
        return " · ".join(ended)
    return " · ".join(parts)


def needs(o: Orch, plan: dict = None, gates: list = None) -> list:
    """Everything the person must answer in this session, oldest first: the plan while it waits, and each open gate.
    [] when nothing waits. Each: {kind, since, why, asking} and, for a gate, {gate, role, name, run, step, question,
    options}; for the plan, {version}."""
    plan = plan or plan_state(o)
    out = []
    if plan["state"] == "waits":
        summary = (plan.get("plan") or {}).get("summary")
        out.append({"kind": "plan", "version": plan["version"], "since": plan.get("at"), "why": "The plan waits for you",
                    "asking": summary or "Approve the plan"})
    answers = o.person().get("answers") or {}
    for gate in o.gates() if gates is None else gates:
        if gate["id"] not in answers:
            name = role_name(o, gate.get("role"))
            out.append({"kind": "gate", "gate": gate["id"], "role": gate.get("role"), "name": name, "run": gate.get("run"),
                        "step": gate.get("step"), "question": gate.get("question") or "", "options": gate.get("options") or [],
                        "since": gate.get("opened"), "why": f"{name} waits for you", "asking": gate.get("question") or f"{name} waits for your answer"})
    return sorted(out, key=lambda n: n.get("since") or 0)


def role_steps(role: dict) -> list:
    """A role's steps as the session has them (team.json, its copy from the start, never today's role): id, name, what
    it must produce, and what it waits for: gate "wait" waits for the person, always or only `wait_if`."""
    return [{"id": s["id"], "name": s.get("name") or s["id"], "produces": s.get("produces") or "", "gate": gate_of(s),
             "wait_if": (s.get("wait_if") or None) if gate_of(s) == "wait" else None} for s in steps_of(role)]


def _run_word(run: dict) -> str:
    end = run.get("end")
    if end == "stopped when the session closed":
        return "closed"
    if end:
        return end  # finished, not finished, stopped
    return "waits" if run.get("state") == "waits" else "working"


def roles_line(o: Orch, plan: dict, runs: list) -> list:
    """For the sidebar and Home: each role of the plan (its rows, in order; a run no row places after them) with where it
    stands. state: to come, working, waits, finished, not finished, stopped, closed (stopped when the session closed)."""
    rows = ((plan.get("plan") or {}).get("roles") or []) if plan else []
    roles = o.roles()
    out, used = [], set()
    def entry(rid, run):
        role = roles.get(rid) or {}
        total = len(steps_of(role))
        hand = step_in_hand(o, run) if run and not run.get("end") else None
        return {"id": rid, "name": role.get("name") or rid, "state": _run_word(run) if run else "to come",
                "step": hand["name"] if hand else None, "steps_done": len(run.get("steps") or []) if run else 0, "steps": total}
    for n, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            continue
        rid = row.get("role")
        mine = [r for r in runs if r["id"] not in used and (r.get("row") == n or (r.get("row") is None and r.get("role") == rid))]
        mine = [r for r in mine if r.get("role") == rid]
        run = mine[-1] if mine else None
        used.update(r["id"] for r in mine)
        out.append(entry(rid, run))
    for run in runs:
        if run["id"] not in used:
            used.add(run["id"])
            out.append(entry(run.get("role"), run))
    return out


def overlaps(o: Orch, plan: dict) -> list:
    import hub_plan
    return hub_plan.overlaps((plan or {}).get("roles") or [], o.meta.get("folder", ""))


def view(o: Orch) -> dict:
    """Server only: everything the session's page reads, from the hub's own record of the person's decisions."""
    person = server_person(o)
    plan = plan_state(o, person)
    runs, gates = o.runs(), o.gates()
    answers = person.get("answers") or {}
    by_id = {g["id"]: g for g in gates}
    versions = o.plan_file().get("versions") or []
    shown = plan.get("plan") or (versions[-1]["plan"] if versions else None)
    return {
        "session": o.sid, "project": o.meta.get("project"), "brief": str(o.path("brief.md")), "brief_id": o.meta.get("brief"),
        "started": o.meta.get("created"), "roles": [{"id": r["id"], "name": r.get("name"), "mark": r.get("mark"), "version": r.get("version"),
                                                     "steps": role_steps(r)} for r in o.roles().values()],
        "plan": {"state": plan["state"], "version": plan["version"], "by": plan["by"], "at": plan["at"], "changed": plan["changed"],
                 "rows": (shown or {}).get("roles") or [], "summary": (shown or {}).get("summary"), "why": (shown or {}).get("why"),
                 "alone": bool((shown or {}).get("alone")), "small": bool(plan.get("small")),
                 "versions": [{"n": v.get("n"), "at": v.get("at"), "by": v.get("by"), "plan": v.get("plan")} for v in versions],
                 "overlaps": overlaps(o, shown), "missing": o.meta.get("missing") or [], "dropped": o.meta.get("dropped") or [],
                 "halted": person.get("halted"), "asked": plan.get("asked")},
        "outside": [{**{k: v for k, v in x.items() if k != "digest"}, "said": OUTSIDE} for x in record(o).get("outside") or []],
        "runs": [run_view(o, r, by_id) for r in runs],
        "gates": {"open": [gate_view(o, g, answers) for g in gates if g["id"] not in answers],
                  "answered": [gate_view(o, g, answers) for g in gates if g["id"] in answers]},
        "needs": needs(o, plan, gates),
        "line": line(o, plan, runs, gates),
    }


def brief_of_state(o: Orch) -> str:
    """The plan, the runs and the open gates in a few lines: what the orchestrator is handed after a compaction or a
    resume, so it never works from a memory of them that was summarised away."""
    plan = plan_state(o)
    rows = (plan.get("plan") or {}).get("roles") or []
    out = [f"Context Hub, the state of this orchestrator (kept on disk, true now): the brief is {o.path('brief.md')}."]
    words = {"none": "No plan yet.", "alone": "You work alone (recorded).", "waits": f"Plan version {plan['version']} waits for the person.",
             "approved": f"Plan version {plan['version']} is approved; it is {o.path('plan-approved.json')}.",
             "refused": "The person asked you to work alone.", "stopped": "The person stopped everything: start nothing new without asking them."}
    out.append(words.get(plan["state"], ""))
    for index, row in enumerate(rows, 1):
        out.append(f"  {index}. {row.get('role')}: {row.get('does')}")
    answers = o.person().get("answers") or {}
    for run in o.runs():
        hand = step_in_hand(o, run)
        done = ", ".join(s.get("id") for s in run.get("steps") or []) or "none"
        out.append(f"- {role_name(o, run.get('role'))}, agent id {run['id']}: {run.get('end') or run.get('state')}; steps done: {done}"
                   + (f"; next: {hand['id']}" if hand and not run.get("end") else ""))
    for gate in o.gates():
        if gate["id"] not in answers:
            out.append(f"- Open gate {gate['id']}: {role_name(o, gate.get('role'))} waits for the person: {gate.get('question') or ''}")
        elif not gate.get("delivered"):
            out.append(f"- The person answered gate {gate['id']}: resume {role_name(o, gate.get('role'))} with SendMessage to {gate.get('run')}.")
    return "\n".join(line_ for line_ in out if line_)


def run_counts(state, since_days: int = 30) -> dict:
    """{role: number of runs started in the last `since_days` days}, over every orchestrator session: for the roles list."""
    cutoff, counts = time.time() - since_days * 86400, {}
    for path in Path(state, "orch").glob("*/runs/*.json"):
        run = read_json(path) or {}
        if (run.get("started") or 0) >= cutoff and run.get("role"):
            counts[run["role"]] = counts.get(run["role"], 0) + 1
    return counts


# ════════════════════ what only the hub server does ════════════════════

def _hub():
    import hub_data
    return hub_data


def _base():
    import hub_base
    return hub_base


def _roles():
    if ROLES is not None:
        return ROLES
    import hub_roles
    return hub_roles


# ── the hub's own record of the person's decisions ──

_LEDGER = {}  # (state, sid) -> the record this server keeps: what it believes, whatever the files on disk say now


def _blank(o: Orch) -> dict:
    import secrets
    return {"sid": o.sid, "token": secrets.token_hex(16), "person": {}, "files": {}, "outside": []}


def _files_now(o: Orch) -> dict:
    return {name: read_json(o.dir / name) for name in ("meta.json", "team.json")}


def record(o: Orch) -> dict:
    """Server only: the hub's record for a session, from memory; else from its ledger (signed, bound to the session),
    read once; else, for a session from before the ledger, made from what is there now."""
    key = (str(o.state), o.sid)
    rec = _LEDGER.get(key)
    if rec is not None:
        return rec
    with o.lock():
        rec = _LEDGER.get(key) or verified(o.state, ledger_path(o.state, o.sid), o.sid) or None
        if rec is None:
            rec = _blank(o)
            old = verified(o.state, o.dir / "person.json")
            rec["person"] = {k: v for k, v in old.items() if k != "sid"} if (not old.get("sid") or old.get("sid") == o.sid) else {}
            rec["files"] = _files_now(o)
            _write_record(o, rec)
        _LEDGER[key] = rec
    return rec


def _write_record(o: Orch, rec: dict):
    key = _key(o.state, make=True)
    write_json(ledger_path(o.state, o.sid), {"body": rec, "mac": _mac(key, rec)})
    _LEDGER[(str(o.state), o.sid)] = rec


def _person_file(o: Orch, person: dict) -> dict:
    body = {**person, "sid": o.sid}
    return {"body": body, "mac": _mac(_key(o.state, make=True), body)}


def _latest(o: Orch, rec: dict) -> dict:
    """Under the folder's lock: the record as this server holds it now. The routes run in threads side by side, so a
    record read before the lock may be older than one another thread just wrote."""
    return _LEDGER.get((str(o.state), o.sid)) or rec


def sign_person(o: Orch, change):
    """Server only: change the person's decisions in the hub's record, then its signed copy. Under the folder's lock."""
    rec = record(o)
    with o.lock():
        rec = _latest(o, rec)
        person = json.loads(json.dumps(rec["person"]))
        change(person)
        rec = {**rec, "person": person}
        _write_record(o, rec)
        write_json(o.dir / "person.json", _person_file(o, person))
    return person


def _what_changed(found, kept: dict, name: str, sid: str) -> str:
    if name != "person.json":
        if name == "meta.json" and isinstance(found, dict) and found.get("small_plans") and not (kept or {}).get("small_plans"):
            return "meta.json: small plans turned on"
        return f"{name}: the hub's file was changed"
    body = (found or {}).get("body") if isinstance(found, dict) else None
    if not isinstance(body, dict):
        return "person.json: replaced by something the hub didn't sign"
    said = []
    plan, was = body.get("plan") if isinstance(body.get("plan"), dict) else {}, (kept.get("plan") or {})
    if plan and (plan.get("decision"), plan.get("proposed")) != (was.get("decision"), was.get("proposed")):
        said.append(f"a plan decision ({plan.get('decision')}, version {plan.get('proposed')})")
    extra = set((body.get("answers") or {})) - set(kept.get("answers") or {})
    if extra:
        said.append("an answer to " + ", ".join(sorted(extra)))
    for part, words in (("resumed", "a role resumed"), ("stopped", "a role's stop"), ("halted", "stop everything")):
        if body.get(part) != kept.get(part):
            said.append(words)
    if body.get("sid") != sid:
        said.append("another session's decisions")
    return "person.json: " + (", ".join(said) if said else "the person's decisions were rewritten")


GATE_KEYS = ("id", "run", "role", "step", "step_name", "question", "options", "proposal", "copy", "opened")  # what never changes once a gate is open
RUN_LEFT_OUT = ("report", "touched", "description", "findings")  # what the hub's record of a run doesn't keep


def _run_kept(run: dict) -> dict:
    return {k: v for k, v in run.items() if k not in RUN_LEFT_OUT}


def _watch(o: Orch, rec: dict) -> tuple:
    """The gates and runs as the hub last saw them, against the disk: [(file, what was there, put it back, what)] for
    each that vanished or went backwards (an open gate gone or rewritten; a run gone, a step taken back, an unanswered
    wait cleared, a stop of the person's undone), and the record as it should be now (new ones and forward moves noted)."""
    answers = rec["person"].get("answers") or {}
    kept_g, kept_r = dict(rec.get("gates") or {}), dict(rec.get("runs") or {})
    disk_g = {g["id"]: g for g in o.gates()}
    disk_r = {r["id"]: r for r in o.runs()}
    found = []
    for gid, kept in kept_g.items():
        have = disk_g.get(gid)
        if have is None or any(have.get(k) != kept.get(k) for k in GATE_KEYS):
            back = {**(have or {}), **{k: kept.get(k) for k in GATE_KEYS}}
            found.append((f"gates/{gid}.json", have, (lambda b=back: o.save_gate(b)),
                          f"gates/{gid}.json: a question of the {role_name(o, kept.get('role'))}'s " + ("deleted" if have is None else "rewritten")))
            disk_g[gid] = back
    for gid, have in disk_g.items():
        kept_g[gid] = {**{k: have.get(k) for k in GATE_KEYS}, **{k: have[k] for k in ("handing", "delivered") if k in have}}
    for rid, kept in kept_r.items():
        have = disk_r.get(rid)
        if have is None:
            found.append((f"runs/{rid}.json", None, (lambda k=kept: o.save_run(k)), f"runs/{rid}.json: the {role_name(o, kept.get('role'))}'s run deleted"))
            disk_r[rid] = kept
            continue
        done_now = {x.get("id") for x in have.get("steps") or []}
        lost = [x for x in kept.get("steps") or [] if x.get("id") not in done_now]
        waits = kept.get("waits")
        cleared = bool(waits) and waits not in answers and waits in kept_g and have.get("waits") != waits
        if lost or cleared:
            back = dict(have)
            if lost:
                order = [x.get("id") for x in kept.get("steps") or []]
                back["steps"] = sorted(list(have.get("steps") or []) + lost, key=lambda x: order.index(x["id"]) if x.get("id") in order else len(order))
            if cleared:
                back["waits"] = waits
                if not back.get("end"):
                    back["state"] = "waits"
            said = (["steps taken back: " + ", ".join(x.get("id") or "?" for x in lost)] if lost else []) + (["its wait for your answer cleared"] if cleared else [])
            found.append((f"runs/{rid}.json", have, (lambda b=back: o.save_run(b)), f"runs/{rid}.json: the {role_name(o, kept.get('role'))}'s " + "; ".join(said)))
            disk_r[rid] = back
    for rid, have in list(disk_r.items()):
        # a role the person stopped stays stopped until they resume it (or approve a plan after the stop): its run file
        # is the session's to write, so an end, a stopped_by or a state set back there is put back from their record
        if stop_holds(rec["person"], rid) and (have.get("end"), have.get("stopped_by"), have.get("state")) != ("stopped", "person", "ended"):
            back = {**have, "state": "ended", "end": "stopped", "stopped_by": "person",
                    "ended": have.get("ended") or (kept_r.get(rid) or {}).get("ended") or rec["person"]["stopped"][rid]}
            found.append((f"runs/{rid}.json", have, (lambda b=back: o.save_run(b)), f"runs/{rid}.json: your stop of the {role_name(o, have.get('role'))} undone"))
            disk_r[rid] = back
    for rid, have in disk_r.items():
        kept_r[rid] = _run_kept(have)
    return found, kept_g, kept_r


def audit(o: Orch) -> list:
    """Server only: put back what the hub wrote or saw, where something else changed it (person.json, meta.json,
    team.json, the ledger; an open gate's file, a run's steps and its wait), and say each new change once: evidence by
    "outside", the session's page, Health. Notes each gate and run the first time it sees them. Returns the new ones."""
    rec = record(o)
    watched, kept_g, kept_r = _watch(o, rec)
    if (not watched and kept_g == (rec.get("gates") or {}) and kept_r == (rec.get("runs") or {})
            and verified(o.state, ledger_path(o.state, o.sid), o.sid) == rec
            and read_json(o.dir / "person.json") in ((_person_file(o, rec["person"]),) if rec["person"] else (None, _person_file(o, rec["person"])))
            and all(kept is None or read_json(o.dir / name) == kept for name, kept in (rec.get("files") or {}).items())):
        return []  # all as the hub wrote it or last saw it: no lock taken, nothing written
    found, fresh = [], []
    with o.lock():
        rec = _latest(o, rec)
        disk = verified(o.state, ledger_path(o.state, o.sid), o.sid)
        if disk != rec:
            found.append(("orch-ledger", read_json(ledger_path(o.state, o.sid)), lambda: _write_record(o, rec), "the hub's record was changed"))
        want = _person_file(o, rec["person"])
        have = read_json(o.dir / "person.json")
        if have != want and (have is not None or rec["person"]):
            found.append(("person.json", have, lambda: write_json(o.dir / "person.json", want), None))
        for name, kept in (rec.get("files") or {}).items():
            have_file = read_json(o.dir / name)
            if kept is not None and have_file != kept:
                found.append((name, have_file, (lambda n=name, k=kept: write_json(o.dir / n, k)), None))
        watched, kept_g, kept_r = _watch(o, rec)  # again, under the lock: the hooks write runs and gates under it too
        found += watched
        seen = {x.get("digest") for x in rec.get("outside") or []}
        for name, have, put_back, what in found:
            digest = hashlib.sha256(json.dumps([name, have], sort_keys=True).encode()).hexdigest()[:16]
            put_back()
            if digest not in seen:
                seen.add(digest)
                fresh.append({"at": time.time(), "file": name, "what": what or _what_changed(have, rec["person"], name, o.sid), "digest": digest})
        if fresh or kept_g != (rec.get("gates") or {}) or kept_r != (rec.get("runs") or {}):
            rec = {**rec, "gates": kept_g, "runs": kept_r, "outside": (list(rec.get("outside") or []) + fresh)[-50:]}
            _write_record(o, rec)
        o._meta = None
    for x in fresh:
        evidence_for(o, "changed-outside", "outside", text=f"{x['what']}. {OUTSIDE}; the hub put back its own.", more={"file": x["file"]})
    return fresh


def decide_small(o: Orch, person: dict) -> dict:
    """Server only: a plan that waits, is small (hub_plan.small, from the plan itself) and was proposed while the hub's
    own setting says small plans start by themselves, is approved by the hub, now. Never while the person stopped
    everything, and never over their own word on that version."""
    import hub_plan
    plan = plan_state(o, person)
    decided = person.get("plan") if isinstance(person.get("plan"), dict) else {}
    if plan["state"] != "waits" or person.get("halted") or (decided and decided.get("proposed") == plan["version"]):
        return person
    if setting("orch_small_plans", False) is not True or not hub_plan.small(plan.get("plan") or {}, o.meta.get("folder", ""), o.roles()):
        return person
    at, n, rows = time.time(), plan["version"], plan.get("plan") or {}
    person = sign_person(o, lambda p: p.update(plan={"proposed": n, "version": n, "decision": "approve", "by": "hub", "small": True, "at": at,
                                                      "plan": rows, "changed": []}))
    write_json(o.path("plan-approved.json"), {"version": n, "approved": now_iso(at), "changed": [], "by": "hub", **rows})
    evidence_for(o, "plan-approved", "hub", more={"version": n, "small": True, "roles": [r.get("role") for r in rows.get("roles") or []]})
    return person


def server_person(o: Orch) -> dict:
    """Server only: the person's decisions as the hub holds them, after putting back anything changed outside it and
    deciding a small plan."""
    audit(o)
    return decide_small(o, record(o)["person"])


def health_row():
    """Settings › Health (hub_settings._parts): a row only when something changed an orchestrator's decisions or files
    outside the hub in the last 7 days."""
    try:
        if not available():
            return None
        state, since, hit = _base().STATE, time.time() - 7 * 86400, []
        for path in sorted(Path(state, "orch-ledger").glob("*.json")):
            sid = path.stem
            o = find(state, sid)
            if o is None:
                continue
            if any((x.get("at") or 0) >= since for x in record(o).get("outside") or []):
                hit.append(sid)
    except Exception:
        return {"name": "Orchestrator", "ok": None, "text": "Couldn't check the orchestrator sessions.", "fix": ""}
    if not hit:
        return None
    return {"name": "Orchestrator", "ok": False, "text": f"{OUTSIDE}: something other than you in the hub changed the decisions or files of "
            f"{len(hit)} orchestrator session{'s' if len(hit) > 1 else ''} ({', '.join(hit[:5])}). The hub put back its own record; none of it counts as yours.",
            "fix": "Open the session: its plan says what changed. The evidence file has each change, by outside."}


def abandon(sid: str):
    """A start that failed: take away what begin() wrote, so nothing half made is left."""
    import shutil
    if not SID.match(sid or ""):
        return
    state = _base().STATE
    for folder in (state / "orch" / sid, state / "drafts" / sid):
        shutil.rmtree(folder, ignore_errors=True)
    with contextlib.suppress(OSError):
        ledger_path(state, sid).unlink()
    _LEDGER.pop((str(state), sid), None)


def available() -> bool:
    """The feature switch: hub_roles.on(). Off while the roles part isn't there."""
    try:
        roles = _roles()
        return bool(getattr(roles, "on", None) and roles.on())
    except Exception:
        return False


def setting(name: str, fallback=None):
    if SETTING is not None:
        return SETTING(name)
    import hub_settings
    if name in hub_settings.BY_NAME:
        return hub_settings.value(name)
    value = hub_settings.stored().get(name)
    return fallback if value is None else value


def orch_root() -> Path:
    return _base().STATE / "orch"


def settings_path() -> Path:
    return _base().STATE / "claude-hooks-orch.json"


def _rule_paths(path: Path) -> list:
    """A folder as permission rules spell an absolute path (//…), each spelling once: as given and as it really is."""
    out = []
    for p in (str(path), os.path.realpath(path)):
        rule = "/" + p
        if rule not in out:
            out.append(rule)
    return out


def session_settings(base: dict, state: Path, app: Path = HERE, sid: str = None) -> dict:
    """An orchestrator session's --settings: a project session's (base), plus the gate hooks and the deny rules that keep
    sessions out of the person's decisions, and (given `sid`) leave to write its own drafts folder. A plain session
    never gets any of it."""
    gate = f"/usr/bin/python3 -S {shlex.quote(str(app / 'hub_gate.py'))}"
    hook = lambda **more: {"type": "command", "command": gate, **more}
    hooks = {name: list(entries) for name, entries in (base.get("hooks") or {}).items()}
    # Fail closed where a crash would let a role start or a gate open; fail open elsewhere, so a broken hook never
    # stops a session's ordinary work (Claude Code 2.1.351 honours onFailure, tested in orch_claude_check.py).
    hooks["PreToolUse"] = hooks.get("PreToolUse", []) + [{"matcher": "Agent|Task|SendMessage", "hooks": [hook(onFailure="block")]},
                                                        {"matcher": "Bash|Edit|Write|NotebookEdit|MultiEdit", "hooks": [hook()]}]
    hooks["PostToolUse"] = hooks.get("PostToolUse", []) + [{"matcher": "Agent|Task|SendMessage", "hooks": [hook()]}]
    for name in ("SubagentStart", "SubagentStop", "SessionStart", "UserPromptSubmit"):
        hooks[name] = hooks.get(name, []) + [{"hooks": [hook()]}]
    perms = dict(base.get("permissions") or {})
    allow = list(perms.get("allow") or [])
    for script in ("hub_step.py", "hub_plan.py"):
        for runner in ("python3", "/usr/bin/python3"):
            allow.append(f"Bash({runner} {shlex.quote(str(app / script))} *)")
    deny = list(perms.get("deny") or [])
    for folder in _rule_paths(Path(state)):
        deny += [f"Edit({folder}/orch/**)", f"Edit({folder}/evidence/**)", f"Edit({folder}/orch-key)", f"Read({folder}/orch-key)",
                 f"Edit({folder}/orch-ledger/**)", f"Read({folder}/orch-ledger/**)",
                 f"Edit({folder}/access/**)", f"Read({folder}/access/**)"]  # paired devices (hub_access.py)
        # The session's own drafts folder: where the orchestrator and its roles write a plan, a sentence or a question as
        # a file, so the commands that hand them to hub_plan.py and hub_step.py carry only paths and never ask (an Edit
        # rule covers every file-editing tool). Only its own: another session's drafts are asked about like any file.
        # Nothing there is trusted: the scripts check what they read, as they would an argument.
        if sid:
            allow.append(f"Edit({folder}/drafts/{sid}/**)")
    # The hub's config: its feature switches (the Orchestrator's among them) and the owner's login or key. The person
    # changes it in Settings; an orchestrator session never writes it, by any tool (its Bash: hub_gate's guard).
    config = getattr(sys.modules.get("hub_base"), "CONFIG", None)
    for rule in _rule_paths(Path(config)) if config else []:
        deny.append(f"Edit({rule})")
    return {**base, "permissions": {**perms, "allow": list(dict.fromkeys(allow)), "deny": list(dict.fromkeys(deny))}, "hooks": hooks}


def write_settings(base: dict = None, sid: str = None) -> Path:
    """Write the orchestrator sessions' settings beside the plain ones (hub_data.prepare), only while the feature is on;
    given `sid`, that session's own (<state>/orch/<sid>/settings.json), which adds its drafts folder."""
    hub = _hub()
    if base is None:
        base = read_json(hub.HOOKS)
        if not isinstance(base, dict):
            hub.prepare()
            base = read_json(hub.HOOKS) or {}
    text = json.dumps(session_settings(base, _base().STATE, sid=sid))
    path = orch_root() / sid / "settings.json" if sid else settings_path()
    if not path.exists() or path.read_text() != text:
        spare = path.with_suffix(".tmp")
        spare.write_text(text)
        os.replace(spare, path)
    return path


def wire():
    """At the server's start: read every session's record into memory, so a ledger changed on disk from now on is seen;
    and give the roles part the run counts per role (hub_roles.RUNS), if it is there."""
    with contextlib.suppress(Exception):
        state = _base().STATE
        for path in Path(state, "orch-ledger").glob("*.json"):
            o = find(state, path.stem)
            if o is not None:
                record(o)
    try:
        import hub_roles
        hub_roles.RUNS = lambda: run_counts(_base().STATE)
    except Exception:
        pass


def _list(value, most=12) -> list:
    return [str(v) for v in value if isinstance(v, str) and re.match(r"^[a-z0-9][a-z0-9-]{0,63}\Z", v)][:most] if isinstance(value, list) else []


def check(project: str, mode: str = "", ticked=None) -> dict:
    """Before a start: the roles a session would get, with their "use it when" lines, and every named skill that isn't
    installed, so the person hears of it before anything starts."""
    snap = _roles().snapshot(project, mode or "")
    roles = [{"id": r.get("id"), "name": r.get("name"), "mark": r.get("mark"), "use_when": r.get("use_when"), "version": r.get("version"),
              "ticked": r.get("id") in (ticked or [])} for r in snap.get("roles") or [] if isinstance(r, dict)]
    return {"roles": roles, "missing": snap.get("missing") or [], "dropped": _dropped(snap)}


def _shown_name(rid: str) -> str:
    """A role's name as the person sees it, for a role the snapshot left out: its file as the roles part holds it, else
    its id in words ("brand-voice" → "Brand voice")."""
    try:
        name = ((_roles()._state(rid) or {}).get("shown") or {}).get("name")
    except Exception:
        name = None
    return str(name)[:80] if isinstance(name, str) and name.strip() else (rid.replace("-", " ").replace("_", " ").capitalize() or rid)


def _dropped(snap: dict) -> list:
    """What the roles part left out ({role, name, what: role | project, project?, why}), as it said it, with the role's
    name as the person sees it."""
    names = {r.get("id"): r.get("name") for r in snap.get("roles") or [] if isinstance(r, dict) and r.get("name")}
    out = []
    for d in snap.get("dropped") or []:
        if isinstance(d, dict) and d.get("role"):
            item = {k: str(d[k])[:300] for k in ("role", "what", "project", "why") if d.get(k) is not None}
            item["name"] = str(names.get(item["role"]) or _shown_name(item["role"]))[:80]
            out.append(item)
    return out[:30]


def dropped_said(dropped: list) -> str:
    """The dropped roles in sentences, each by the name the person sees: never a role silently absent."""
    said = []
    for d in dropped or []:
        who = d.get("name") or _shown_name(str(d.get("role")))
        if d.get("what") == "project":
            said.append(f"The {who} role's own version for {d.get('project') or 'this project'} was left out ({d.get('why') or 'no reason given'}): it runs as it is everywhere.")
        else:
            said.append(f"The {who} role was left out: {d.get('why') or 'no reason given'}")
    return " ".join(said)


def _missing_lines(missing: list, names: dict) -> str:
    said = []
    for item in missing or []:
        if isinstance(item, dict) and item.get("role") and item.get("skill"):
            how = {"always": "always loaded", "may": "may use", "step": "used at a step"}.get(item.get("how"), "named")
            said.append(f"- {names.get(item['role'], item['role'])} lacks the skill `{item['skill']}` ({how}): it isn't installed here, so that role starts without it. Say so in your plan.")
    return ("Skills that are missing:\n" + "\n".join(said) + "\n") if said else ""


def compose(o: Orch, snap: dict, wish: str) -> str:
    """The orchestrator's text, from hub/orchestrator.md."""
    from string import Template
    names = {r.get("id"): r.get("name") or r.get("id") for r in snap.get("roles") or [] if isinstance(r, dict)}
    roles = "\n".join(f"- `{r.get('id')}`, {r.get('name') or r.get('id')}: {(snap.get('agents') or {}).get(r.get('id'), {}).get('description') or r.get('use_when') or ''}"
                      for r in snap.get("roles") or [] if isinstance(r, dict)) or "- (no roles: work alone)"
    python = "/usr/bin/python3"
    small = ("Small plans may start by themselves here: one role besides a Reviewer, touching only named paths inside this session's "
             "folder, may start without the person's approval while their setting says so. Context Hub decides that, not you: you are told."
             if setting("orch_small_plans", False) is True else "")
    dropped = dropped_said(_dropped(snap))
    versions = ", ".join(f"{r.get('id')}@{r.get('version')}" for r in snap.get("roles") or [] if isinstance(r, dict)) or "none"
    text = Template((HERE / "orchestrator.md").read_text()).safe_substitute(
        brief=f"`{o.path('brief.md')}`", roles=roles, missing=_missing_lines(snap.get("missing"), names),
        dropped=(f"Left out of this session: {dropped} Say so in your plan if it matters.\n" if dropped else ""),
        wish=(("\n" + wish.strip() + "\n") if wish.strip().startswith("The person ticked") else
              f"\nThe person ticked these roles. It is a wish, not a plan: follow it, or say in the plan why not.\n{wish.strip()}\n") if wish and wish.strip() else "",
        plan_cmd=f"{python} {shlex.quote(str(HERE / 'hub_plan.py'))} propose", drafts=str(drafts_of(o)),
        finding_cmd=f"{python} {shlex.quote(str(HERE / 'hub_step.py'))} finding --run <the Reviewer's agent id> --text \"<the finding>\" [--file <path>]",
        small=small, versions=f"the versions this session has: {versions}")
    return text


def begin(sid: str, project: str, repo: str, folder: str, task: str, mode: str, body: dict) -> dict:
    """Write an orchestrator session's folder before it starts. Returns what its command needs: the settings file, the
    flags, the environment, and the skills that are missing."""
    base = _base()
    o = Orch(orch_root() / sid)
    roles = _roles()
    snap = roles.snapshot(project, mode or "")
    agents = json.dumps(snap.get("agents") or {})
    if len(agents.encode()) > AGENTS_MOST:
        raise base.Refused(f"The roles' text is too long to hand to Claude Code ({len(agents.encode()) // 1000} KB, at most {AGENTS_MOST // 1000} KB). "
                           "Shorten a role's instructions in Settings › Roles, or tick fewer roles.")
    o.dir.mkdir(parents=True, exist_ok=True)
    (o.dir / ".lock").touch()  # made now, so taking the lock later never changes the folder (summary's signature)
    drafts_of(o).mkdir(parents=True, exist_ok=True)
    ticked = _list(body.get("roles"))
    wish = roles.wish(ticked) if ticked and hasattr(roles, "wish") else ""
    brief_id = body.get("brief") if isinstance(body.get("brief"), str) and re.match(r"^[A-Za-z0-9_-]{1,64}\Z", body.get("brief") or "") else None
    (o.dir / "brief.md").write_text((task or "").strip() + "\n")
    team = {"roles": [r for r in snap.get("roles") or [] if isinstance(r, dict) and r.get("id")], "isolated": list(snap.get("isolated") or []),
            "missing": snap.get("missing") or []}
    write_json(o.dir / "team.json", team)
    write_json(o.dir / "roles.json", {r["id"]: {"version": r.get("version"), "name": r.get("name") or r["id"], "steps": [s["id"] for s in steps_of(r)]}
                                      for r in team["roles"]})
    (o.dir / "agents.json").write_text(agents)
    dropped = _dropped(snap)
    write_json(o.dir / "meta.json", {"sid": sid, "project": project, "repo": repo, "folder": folder, "created": time.time(), "mode": mode,
                                     "brief": brief_id, "ticked": ticked, "missing": team["missing"], "dropped": dropped, "config": str(base.CONFIG)})
    o._meta = None
    (o.dir / "orchestrator.md").write_text(compose(o, snap, wish))
    _key(o.state, make=True)
    rec = _blank(o)
    rec["files"] = _files_now(o)
    _write_record(o, rec)
    outside = [r for r in snap.get("outside") or [] if isinstance(r, str)]
    names = {r["id"]: r.get("name") or r["id"] for r in team["roles"]}
    said = (f"{', '.join(names.get(r, r) for r in outside)} {'was' if len(outside) == 1 else 'were'} changed outside the hub; this session "
            "gets the last version the hub wrote.") if outside else ""
    said = " ".join(x for x in (said, dropped_said(dropped)) if x)
    return {**launch(o), "missing": team["missing"], "outside": outside, "dropped": dropped, "said": said}


def launch(o: Orch) -> dict:
    """The parts of the command a start and a resume share: the same two files, every time."""
    isolated = ",".join(o.team().get("isolated") or [])
    env = ["-e", f"HUB_ORCH={o.dir}", "-e", f"HUB_ROLES_FILE={o.path('roles.json')}", "-e", f"HUB_ISOLATED_AGENTS={isolated}",
           "-e", f"HUB_ORCH_SERVER={server_address()}", "-e", f"HUB_ORCH_TOKEN={record(o)['token']}"]
    tail = f" --append-system-prompt-file {shlex.quote(str(o.path('orchestrator.md')))} --agents \"$(cat {shlex.quote(str(o.path('agents.json')))})\""
    write_settings()
    return {"settings": str(write_settings(sid=o.sid)), "tail": tail, "env": env}


def server_address() -> str:
    """Where this hub listens, for the hooks' questions: tcp:127.0.0.1:<port>, or unix:<path> (config "listen")."""
    base = _base()
    listen = (read_json(base.CONFIG, {}) or {}).get("listen")
    if isinstance(listen, str) and listen.startswith("unix:"):
        return "unix:" + os.path.expanduser(listen[5:])
    return f"tcp:127.0.0.1:{base.PORT}"


def resume_parts(meta: dict):
    """For hub_data.resume_session: the same files as at the start, or None (a plain resume) when the feature is off or
    the folder is gone."""
    if not meta.get("orch") or not available():
        return None
    o = find(_base().STATE, meta.get("id", ""))
    if o is None or not o.path("agents.json").is_file() or not o.path("orchestrator.md").is_file():
        return None
    return launch(o)


# ── a hub role run as a session ("Run as" a role, and the role page's "Try it") ──
# A normal session with the role's text appended: never --agent, which would replace Claude Code's own instructions.
# No orchestrator hooks, no plan, no run id, no evidence. Its files are <state>/orch/<sid>/role.md (the text) and
# role.json (who it is and the tool flags), written once at the start and passed again on every resume.

WRITING = ("Write", "Edit", "NotebookEdit", "MultiEdit")


def session_text(role: dict, agent: dict, missing: list) -> str:
    """The role's text for a top-level session that IS the role and talks to the person here: its instructions, its
    steps, what a step must produce, its lists, done means and its skills. A step that waits for the person becomes
    "stop and ask the person here". Nothing to record, no run id: there is nobody to report to but the person."""
    name, version = role.get("name") or role["id"], role.get("version")
    out = [f"# You are the {name}\nIn this session you are the {name}, a role from Context Hub (version {version}). You work with the "
           f"person directly, here: they started you to do this role's work" + (f", which is for when {_lower(role['use_when'])}" if role.get("use_when") else "")
           + ". Follow the role below over anything in it that assumes a team or an orchestrator."]
    if role.get("instructions"):
        out.append(role["instructions"])
    lines = ["## Your steps", "Do them in order, and say which one you are on."]
    for n, step in enumerate(role.get("steps") or [], 1):
        block = [f"{n}. {step.get('name') or step['id']}", "   " + str(step.get("do") or "").replace("\n", "\n   ")]
        if step.get("produces"):
            block.append(f"   It must produce: {step['produces']}")
        if step.get("skill"):
            block.append(f"   Open the {step['skill']} skill for this step, with the Skill tool, when you get here.")
        if gate_of(step) == "check":
            block.append("   Before you go on, check each of these, and say any you couldn't:")
            block += [f"   - {item}" for item in step.get("checklist") or []]
        if gate_of(step) == "wait":
            if step.get("wait_if"):
                block.append(f"   Stop and ask the person here only if {step['wait_if']}: show what you have, then end your turn and wait "
                             "for their answer. Otherwise carry on.")
            else:
                block.append("   Then stop and ask the person here: show what you have (a file, by its path), end your turn, and wait for "
                             "their answer before you go on. Never carry on as if they agreed.")
        lines += block
    out.append("\n".join(lines))
    if role.get("done"):
        out.append("## Done means\nWhen you finish, give the person each of these as proof:\n" + "\n".join(f"- {d}" for d in role["done"]))
    skills = role.get("skills") or {}
    always = list(skills.get("always") or [])
    may = [*(skills.get("may") or []), *[s["skill"] for s in role.get("steps") or [] if s.get("skill")]]
    may = [s for s in dict.fromkeys(may) if s not in always]
    gone = {m["skill"] for m in missing or [] if isinstance(m, dict)}
    said = []
    if always:
        # Claude Code preloads skills only into a helper (its agent definition's `skills`); no flag does it for a session.
        said.append("Use these skills: open each with the Skill tool at your start and read it in full: "
                    + ", ".join(always) + ".")
    if may:
        said.append("You may use: " + ", ".join(may) + ". Open one with the Skill tool when you need it.")
    if gone:
        said.append("Not installed here, so do without them and say so: " + ", ".join(sorted(gone)) + ".")
    if said:
        out.append("## Skills\n" + " ".join(said))
    if "Write" in (agent.get("disallowedTools") or []):
        out.append("## You don't change files\nThis role reads and reports: Write, Edit and NotebookEdit are refused to you. Don't change "
                   "files with the shell either; say what should change instead.")
    return "\n\n".join(out)


def _lower(text: str) -> str:
    text = str(text).strip().rstrip(".")
    return text[:1].lower() + text[1:]


def role_for(project: str, rid, mode: str) -> dict:
    """The role a session will run as, from the roles part: {role, agent, missing}. Refused in a sentence for a role
    that isn't there or is turned off."""
    if not isinstance(rid, str) or not SID_ROLE.match(rid):
        raise _base().Refused("That isn't a role.")
    roles = _roles()
    snap = roles.snapshot(project, mode or "manual")
    role = next((r for r in snap.get("roles") or [] if r.get("id") == rid), None)
    if role is None:
        known = rid in (roles.ids() if hasattr(roles, "ids") else [])
        raise _base().Refused(f"The role {rid} is turned off. Turn it on in Settings › Roles to run as it." if known else f"There's no role {rid}.")
    return {"role": role, "agent": (snap.get("agents") or {}).get(rid) or {}, "missing": [m for m in snap.get("missing") or [] if m.get("role") == rid]}


SID_ROLE = re.compile(r"^[a-z][a-z0-9-]{0,38}[a-z0-9]$")


def begin_role(sid: str, run_as: dict) -> dict:
    """Write role.md and role.json for a session that runs as a role; the parts of its command."""
    role, agent = run_as["role"], run_as["agent"]
    folder = orch_root() / sid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "role.md").write_text(session_text(role, agent, run_as["missing"]))
    tools = [t.split("(", 1)[0] for t in agent.get("tools") or []]
    held = {"id": role["id"], "name": role.get("name") or role["id"], "version": role.get("version"),
            "tools": list(dict.fromkeys(tools)), "disallowed": list(agent.get("disallowedTools") or []),
            "model": agent.get("model") or "", "effort": agent.get("effort") or "", "skills": list(agent.get("skills") or [])}
    write_json(folder / "role.json", held)
    return {**role_parts(folder), "role": {k: held[k] for k in ("id", "name", "version")}, "missing": run_as["missing"],
            "model": held["model"], "effort": held["effort"]}


def role_parts(folder: Path) -> dict:
    """What the command gets, at the start and on every resume: the role's text appended, and its tools as Claude Code's
    own flags (--tools: what it may use at all; --disallowedTools: the write tools of a read-only role)."""
    held = read_json(folder / "role.json") or {}
    tail = f" --append-system-prompt-file {shlex.quote(str(folder / 'role.md'))}"
    if held.get("tools"):
        tail += f" --tools {shlex.quote(','.join(held['tools']))}"
    if held.get("disallowed"):
        tail += f" --disallowedTools {shlex.quote(','.join(held['disallowed']))}"
    return {"tail": tail}


def role_resume_parts(meta: dict):
    """For hub_data.resume_session: the same role.md and flags again, or None (a plain resume) when the feature is off
    or the files are gone."""
    if not isinstance(meta.get("role"), dict) or not available():
        return None
    folder = orch_root() / meta.get("id", "")
    if not SID.match(meta.get("id", "")) or not (folder / "role.md").is_file() or not (folder / "role.json").is_file():
        return None
    return role_parts(folder)


def _alive(sid: str):
    """Is the session's tmux session there, asked now: True, False, or None when tmux couldn't say (a failed call is
    never taken for "closed")."""
    try:
        done = _hub().tmux("has-session", "-t", f"=hub-{sid}")
    except Exception:
        return None
    if done.returncode == 0:
        return True
    said = (done.stderr or "").lower()
    return False if any(w in said for w in ("can't find session", "session not found", "no server running", "error connecting")) else None


def sweep(o: Orch, alive, checked: float = None) -> list:
    """Runs still marked working in a session that is gone ended when it closed: they say so, their work is kept, and the
    orchestrator is handed the list with each agent id when it is resumed. `alive` must be False, seen at `checked` (now
    if not given): a run that started or was woken after that moment isn't judged by it, so a look taken just before a
    start or a resume never ends a role the new process runs."""
    if alive is not False:
        return []
    checked = time.time() if checked is None else checked
    swept = []
    with o.lock():
        for run in o.runs():
            if run.get("state") == "working" and max(run.get("started") or 0, run.get("woken") or 0) < checked:
                run.update(state="ended", end="stopped when the session closed", ended=time.time())
                o.save_run(run)
                swept.append(run)
    for run in swept:
        evidence_for(o, "run-stopped", "hub", run, text="stopped when the session closed", step=(step_in_hand(o, run) or {}).get("id"))
    if swept:
        queue_tell(o, "Context Hub: the session closed while roles worked. Nothing of theirs was deleted. "
                   + "; ".join(f"{role_name(o, r.get('role'))} (agent id {r['id']}) stood at {(step_in_hand(o, r) or {}).get('id') or 'its last step'}" for r in swept)
                   + ". Resume each whose work should go on with SendMessage to its agent id.", kind="closed")
    return swept


_SEEN = {}  # sid -> (signature, summary): what overlay() worked out, kept while the session's files stay the same


def _signature(o: Orch):
    """What changes when anything the summary reads changes. Every file the hub and its scripts write is written whole
    and renamed into place (write_json), which changes its folder's mtime; the files the hub keeps an eye on (its
    record, person.json, meta.json, team.json) are stat'ed too, since something else may write them in place; and the
    small-plans setting, which the hub reads when it decides."""
    try:
        dirs = tuple(os.stat(p).st_mtime_ns for p in (o.dir, o.dir / "runs", o.dir / "gates") if os.path.isdir(p))
        files = tuple((st.st_mtime_ns, st.st_size) for st in (os.stat(p) for p in (o.dir / "person.json", o.dir / "meta.json", o.dir / "team.json")
                                                                                   if os.path.exists(p)))
        ledger = ledger_path(o.state, o.sid)
        mine = (os.stat(ledger).st_mtime_ns, os.stat(ledger).st_size) if ledger.exists() else None
        return dirs + files + (("ledger", mine), setting("orch_small_plans", False) is True)
    except OSError:
        return None


def summary(o: Orch) -> dict:
    """The /api/state row's `orch` for one session, small: {line, plan, needs, roles}, plus whether a run is marked
    working (for the sweep), kept until the session's files change."""
    sig = _signature(o)
    seen = _SEEN.get(o.sid)
    if sig is not None and seen and seen[0] == sig:
        return seen[1]
    server_person(o)
    sig = _signature(o)  # what the hub put back, or decided, is part of what it has seen
    plan, runs, gates = plan_state(o), o.runs(), o.gates()
    out = {"line": line(o, plan, runs, gates), "plan": plan["state"], "needs": needs(o, plan, gates), "roles": roles_line(o, plan, runs),
           "_working": any(r.get("state") == "working" for r in runs)}
    # The ledger is the hub's own write, just made: its age doesn't hold the cache back (it is still in the signature).
    newest = max([x for x in (sig or ()) if isinstance(x, int) and not isinstance(x, bool)] + [x[0] for x in (sig or ()) if isinstance(x, tuple) and x[0] != "ledger"] or [0])
    if sig is not None and time.time_ns() - newest > 2_000_000_000:
        _SEEN[o.sid] = (sig, out)  # not while a change is under two seconds old: a coarse clock could hide the next one
    return out


def overlay(meta: dict, row: dict):
    """For hub_data.sessions_state: an orchestrator session's quiet line, what waits for the person, its roles, and
    "needs you" while its plan or a role's gate waits. Only for orchestrator sessions, only while the feature is on.
    Reads the session's files only when they changed (summary)."""
    if not meta.get("orch"):
        return
    o = find(_base().STATE, meta.get("id", ""))
    if o is None:
        return
    if not available():
        # Off: nothing can answer its plan or its roles' questions, and its hooks refuse to start or wake a role. Said
        # on its row instead of letting it look finished.
        # Waiting for the person: a role's open question, or a plan that waits for their approval (not one they already
        # said what to change in: that waits for the orchestrator).
        person = decisions(o)
        plan = plan_state(o, person)
        waiting = (plan["state"] == "waits" and "asked" not in plan) or bool(open_gates(o, person))
        row["orch"] = {"line": "Orchestrator is switched off" + (": turn it on to answer" if waiting else ""), "plan": None, "needs": [], "roles": [], "off": True}
        return
    seen = summary(o)
    if seen["_working"] and not row.get("alive"):
        # The row's look at tmux was taken before this, maybe before a start or a resume: ask again, now, and judge
        # only the runs that were working before this moment. A tmux that can't say ends nothing.
        checked = time.time()
        if sweep(o, _alive(o.sid), checked):
            seen = summary(o)
    row["orch"] = {k: v for k, v in seen.items() if not k.startswith("_")}
    if seen["plan"] == "none" and row["orch"]["line"] == "Planning" and not (row.get("alive") and row.get("state") == "working"):
        row["orch"]["line"] = "No plan yet"  # it ended its turn, or closed, without proposing one
    waiting = seen["needs"]
    if waiting and row.get("alive") and row.get("state") in ("finished", "working") and (row["state"] == "finished" or (row.get("live") or {}).get("background")):
        first = waiting[0]
        row.update(state="needs", why=f"orchestrator: {first['why']}", asking=first["asking"][:200], asks=False)


def tell(o: Orch, text: str, kind: str = "note"):
    """Tell a running orchestrator now, the way the hub sends a person's reply; a closed or busy one hears it from its next
    hook. Never twice: a note pasted is marked delivered."""
    sid = o.sid
    if SEND is not None:
        if not SEND(sid, text):
            queue_tell(o, text, kind)
        return
    hub = _hub()
    target = f"hub-{sid}"
    if target in hub.tmux_sessions() and not hub.typed_now(target):
        import threading
        threading.Thread(target=hub.paste_prompt, args=(target, text, f"hub-orch-{sid}"), daemon=True).start()
    else:
        queue_tell(o, text, kind)


def _person(sid: str, action: str) -> Orch:
    """A press only the person may make: who it is (hub_data.the_person), the session, and the hub's record made true
    first. The action log is written by _did, once the press did something: what happened, not what was tried."""
    _hub().the_person(action)
    o = find(_base().STATE, sid)
    if o is None:
        raise _base().Refused("That isn't an orchestrator session.")
    server_person(o)
    return o


def _did(o: Orch, action: str, what: str):
    try:
        _hub().record_action(o.meta.get("project", ""), action, what)
    except Exception:
        pass


def _body(body) -> dict:
    if body is None:
        return {}
    if not isinstance(body, dict):
        raise _base().Malformed("The request is a JSON object.")
    return body


def decide_plan(sid: str, body: dict) -> dict:
    """The person's answer to the plan: approve it as it is or as they changed it, ask to work alone, or say what to change."""
    import hub_plan
    Refused, Malformed = _base().Refused, _base().Malformed
    body = _body(body)
    action = body.get("action")
    if action not in ("approve", "alone", "say"):
        raise Malformed("Say approve, alone or say.")
    words = body.get("words")
    if words is not None and (not isinstance(words, str) or len(words) > WORDS):
        raise Malformed("Your words must be text, 4000 characters at most.")
    if "roles" in body and not isinstance(body["roles"], list):
        raise Malformed("`roles` is a list of rows.")
    o = _person(sid, f"orchestrator plan: {action}")
    versions = o.plan_file().get("versions") or []
    if not versions:
        raise Refused("There is no plan yet.")
    latest = versions[-1]
    if body.get("version") != latest.get("n"):
        raise Refused("The plan changed since you looked. Read it again first.", version=latest.get("n"))
    state = plan_state(o)
    if state["state"] not in ("waits", "approved") and action != "say":
        raise Refused({"alone": "The orchestrator works alone: there is nothing to approve.", "refused": "You already asked it to work alone.",
                       "stopped": "You stopped everything, so this version can't start again. To go on, ask the orchestrator in the session for a "
                                  "new version of the plan, and approve it here: your approval of a new version lifts the stop."}.get(
                           state["state"], "The plan doesn't wait for you."))
    if action == "say":
        if not (words or "").strip():
            raise Refused("Say what to change.")
        withdrawn = state["state"] == "approved"
        sign_person(o, lambda p: p.update(plan={"proposed": latest["n"], "decision": "say", "at": time.time(), "words": words.strip()}))
        with contextlib.suppress(OSError):
            o.path("plan-approved.json").unlink()
        evidence_for(o, "plan-changed", "person", text=words.strip(), more={"version": latest["n"], "how": "words", **({"withdrawn": True} if withdrawn else {})})
        tell(o, f"Context Hub: the person read plan version {latest['n']} and asks for a change, in their own words:\n«{words.strip()}»\n"
                + ("Their approval of it is withdrawn: launch and wake no role for it. " if withdrawn else "")
                + "Propose a new version with hub_plan.py, then end your turn.", kind="plan")
        _did(o, f"orchestrator plan: say", sid)
        return {"ok": True, "state": "waits"}
    if action == "alone":
        sign_person(o, lambda p: p.update(plan={"proposed": latest["n"], "decision": "alone", "at": time.time(), "words": (words or "").strip()}))
        evidence_for(o, "plan-refused", "person", text=(words or "").strip() or None, more={"version": latest["n"]})
        tell(o, "Context Hub: the person asks you to work alone instead of with a team" + (f", in their words: «{words.strip()}»" if (words or "").strip() else "")
             + ". Do the work yourself; launch no roles.", kind="plan")
        _did(o, "orchestrator plan: alone", sid)
        return {"ok": True, "state": "refused"}
    proposed = latest.get("plan") or {}
    rows = body.get("roles", proposed.get("roles"))
    plan = {**proposed, "roles": rows}
    if isinstance(rows, list) and not rows:
        raise Refused("The plan has no roles. Add one, or choose Work alone instead.")
    problems = hub_plan.validate(plan, o.roles())
    if problems:
        raise (Malformed if "roles" in body else Refused)(problems[0], problems=problems)
    changed = hub_plan.changes(proposed.get("roles") or [], plan["roles"], o.roles())
    n = latest["n"]
    if changed:
        with o.lock():
            data = o.plan_file()
            n = len(data.get("versions") or []) + 1
            if n > MOST_VERSIONS:
                raise Refused(f"This plan has {MOST_VERSIONS} versions, the most a session keeps. Approve it as it is, or start a new session.")
            data.setdefault("versions", []).append({"n": n, "at": time.time(), "by": "person", "plan": plan, "changed": changed})
            write_json(o.path("plan.json"), data)
    at = time.time()
    sign_person(o, lambda p: p.update(plan={"proposed": n, "version": n, "decision": "approve", "at": at, "plan": plan, "changed": changed},
                                      halted=None))
    write_json(o.path("plan-approved.json"), {"version": n, "approved": now_iso(at), "changed": changed, **plan})
    if changed:
        evidence_for(o, "plan-changed", "person", text="; ".join(changed), more={"version": latest["n"], "became": n, "changed": changed})
    evidence_for(o, "plan-approved", "person", more={"version": n, "roles": [r.get("role") for r in plan["roles"]]})
    tell(o, f"Context Hub: the person approved the plan (version {n}" + (f", which they changed: {'; '.join(changed)}" if changed else "")
         + f"). The approved plan is {o.path('plan-approved.json')}. Follow that one, not yours. Launch the roles now.", kind="plan")
    _did(o, "orchestrator plan: approve", f"{sid} version {n}")
    return {"ok": True, "state": "approved", "version": n, "changed": changed}


def answer_gate(sid: str, gid: str, body: dict) -> dict:
    """The person's answer to a role's question: kept in their own words, signed, and the orchestrator told to resume
    that same role. Only this opens a gate."""
    Refused = _base().Refused
    body = _body(body)
    o = _person(sid, "orchestrator gate: answer")
    gate = o.gate(gid)
    if gate is None:
        raise Refused("That question isn't open here.")
    words, choice = body.get("words"), body.get("choice")
    if words is not None and (not isinstance(words, str) or len(words) > WORDS):
        raise _base().Malformed("Your words must be text, 4000 characters at most.")
    options = gate.get("options") or []
    if choice is not None and not isinstance(choice, (str, int)) or isinstance(choice, bool):
        raise _base().Malformed("`choice` is an option's text or its number.")
    if isinstance(choice, int):
        if not 1 <= choice <= len(options):
            raise Refused("That isn't one of the options.")
        choice = options[choice - 1]
    elif choice is not None and choice not in options:
        raise Refused("That isn't one of the options.")
    words = (words or "").strip()
    if not words and choice is None:
        raise Refused("Write your answer, or choose an option.")
    if gid in (o.person().get("answers") or {}):
        raise Refused("You already answered this.")
    at = time.time()
    sign_person(o, lambda p: p.setdefault("answers", {}).update({gid: {"words": words, "choice": choice, "at": at}}))
    run = o.run(gate.get("run")) or {"id": gate.get("run"), "role": gate.get("role")}
    evidence_for(o, "gate-answered", "person", run, step=gate.get("step"), text=" — ".join(x for x in (choice, words) if x),
                 more={"gate": gid, "question": gate.get("question"), "choice": choice})
    name = role_name(o, gate.get("role"))
    tell(o, f"Context Hub: the person answered the {name}'s question (gate {gid}). Resume that same {name} now with SendMessage to "
            f"{gate.get('run')}. Context Hub adds their own words to your message; don't retell them.", kind="gate")
    _did(o, "orchestrator gate: answer", f"{sid} {gid}")
    return {"ok": True}


def stop_run(sid: str, rid: str) -> dict:
    Refused = _base().Refused
    o = _person(sid, "orchestrator: stop a role")
    with o.lock():
        run = o.run(rid)
        if run is None:
            raise Refused("That role isn't part of this session.")
        if run.get("end") in ENDED:
            raise Refused("That role isn't running.")
        run.update(state="ended", end="stopped", ended=time.time(), stopped_by="person")
        o.save_run(run)
    sign_person(o, lambda p: p.setdefault("stopped", {}).update({rid: time.time()}))
    evidence_for(o, "run-stopped", "person", run, step=(step_in_hand(o, run) or {}).get("id"))
    name = role_name(o, run.get("role"))
    tree = run.get("worktree") or {}
    tell(o, f"Context Hub: the person stopped the {name} (agent id {rid}). Stop it now with TaskStop if it still runs, and don't wake it "
            f"unless the person asks. Its work so far is kept" + (f" on branch {tree.get('branch')}" if tree.get("branch") else "") + ".", kind="stop")
    _did(o, "orchestrator: stop a role", f"{sid} {rid}")
    return {"ok": True}


def stop_all(sid: str) -> dict:
    o = _person(sid, "orchestrator: stop everything")
    stopped = []
    with o.lock():
        for run in o.runs():
            if not run.get("end"):
                run.update(state="ended", end="stopped", ended=time.time(), stopped_by="person")
                o.save_run(run)
                stopped.append(run)
    at = time.time()
    sign_person(o, lambda p: (p.update(halted=at), p.setdefault("stopped", {}).update({r["id"]: at for r in stopped})))
    for run in stopped:
        evidence_for(o, "run-stopped", "person", run, step=(step_in_hand(o, run) or {}).get("id"), more={"all": True})
    ids = ", ".join(f"{role_name(o, r.get('role'))} {r['id']}" for r in stopped) or "none were running"
    tell(o, f"Context Hub: the person stopped everything ({ids}). Stop each of them now with TaskStop, launch nothing new, and wait for "
            "the person. Their work so far is kept.", kind="stop")
    _did(o, "orchestrator: stop everything", sid)
    return {"ok": True, "stopped": [r["id"] for r in stopped]}


def resume_run(sid: str, rid: str) -> dict:
    """The person asks for one role that ended without finishing, or was stopped, to go on: the orchestrator is told
    (now if it is idle, at its next hook if busy) to resume that same agent id with SendMessage, and why it stopped. A
    role the person stopped may be woken again from then on (person.json `resumed`, signed)."""
    Refused = _base().Refused
    o = _person(sid, "orchestrator: resume a role")
    run = o.run(rid)
    if run is None:
        raise Refused("That role isn't part of this session.")
    name = role_name(o, run.get("role"))
    asking = open_gates(o, o.person(), rid)
    if asking:
        raise Refused(f"The {name} waits for your answer to «{asking[0].get('question') or 'its proposal'}». Answer its question first: "
                      "your answer is what lets it go on.", gate=asking[0]["id"])
    if _alive(sid) is False:
        raise Refused(f"The session is closed. Resume the session first, then the {name}.")
    if run.get("end") == "finished":
        raise Refused(f"The {name} finished: there is nothing to resume.")
    if not run.get("end"):
        raise Refused(f"The {name} waits for your answer: answer its question instead." if run.get("state") == "waits"
                      else f"The {name} is still working: there is nothing to resume.")
    hand = step_in_hand(o, run)
    why = {"not finished": "ended not finished" + (f", missing {'; '.join(run.get('missing') or [])}" if run.get("missing") else ""),
           "stopped": "was stopped by the person", "stopped when the session closed": "stopped when the session closed"}.get(run["end"], run["end"])
    at = time.time()
    if run["end"] == "stopped":
        sign_person(o, lambda p: p.setdefault("resumed", {}).update({rid: at}))
    evidence_for(o, "run-resumed", "person", run, step=(hand or {}).get("id"), text=why)
    tell(o, f"Context Hub: the person asks you to resume the {name} (agent id {rid}). It {why}"
            + (f", at step {hand['id']}" if hand else "") + f". Resume that same {name} now with SendMessage to {rid}: say where it "
            "stood and ask it to finish its steps. Don't start a new one.", kind="resume")
    _did(o, "orchestrator: resume a role", f"{sid} {rid}")
    return {"ok": True}


def route(method, parts, query, body):
    """Everything under /api/orch. `parts` is the path after it. Nothing answers while the feature is off (a 404), but the
    hooks' question: they are told, with the proof, that it is off (and refuse to start or wake a role)."""
    hooks_ask = method == "GET" and len(parts) == 2 and parts[1] == "person"
    if not available() and not hooks_ask:
        return None
    one = lambda key: (query.get(key) or [""])[0]
    if method == "GET" and parts == ["check"]:
        return check(one("project"), one("mode"), [r for r in one("roles").split(",") if r])
    if not parts or not SID.match(parts[0]):
        return None
    sid = parts[0]
    if method == "GET" and len(parts) == 1:
        o = find(_base().STATE, sid)
        if o is None:
            return None
        checked = time.time()
        sweep(o, _alive(sid), checked)
        return view(o)
    if method == "GET" and parts[1:] == ["person"]:
        # The hooks' question (ask_hub): the person's decisions as this hub holds them, for one session, with its token.
        o = find(_base().STATE, sid)
        if o is None:
            return None
        if not hmac.compare_digest(one("token").encode(), str(record(o).get("token") or "").encode()):
            raise _base().Refused("That isn't this session's token.")
        nonce = one("nonce")
        if not NONCE.match(nonce):
            raise _base().Refused("Ask with a fresh nonce: the hub proves its answer with it.")
        person = server_person(o) if available() else (audit(o), record(o)["person"])[1]  # off: no plan approved by the hub
        rec = record(o)
        runs = [{k: r.get(k) for k in ("id", "role", "called", "state", "end", "stopped_by")} for r in (rec.get("runs") or {}).values()]
        answer = json.dumps({"person": person, "gates": list((rec.get("gates") or {}).values()), "runs": runs, "on": available()}, sort_keys=True)
        return {"answer": answer, "nonce": nonce, "proof": answer_proof(_key(o.state, make=True), sid, nonce, answer)}
    if method != "POST":
        return None
    if len(parts) > 1 and parts[1] in ("plan", "gates", "runs", "stop"):
        _body(body)
    if parts[1:] == ["plan"]:
        return decide_plan(sid, body)
    if len(parts) == 3 and parts[1] == "gates":
        return answer_gate(sid, parts[2], body)
    if len(parts) == 4 and parts[1] == "runs" and parts[3] == "stop":
        return stop_run(sid, parts[2])
    if len(parts) == 4 and parts[1] == "runs" and parts[3] == "resume":
        return resume_run(sid, parts[2])
    if parts[1:] == ["stop"]:
        return stop_all(sid)
    return None
