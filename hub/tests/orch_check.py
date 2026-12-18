#!/usr/bin/env python3
"""Offline checks of an orchestrator session's run: its start, the plan and its gate, steps, a role's gates, handover and
overlap, every failure the design names, evidence, and that off means off. No claude, no server, no network, no tmux:
the six HUB_* variables describe a throwaway second instance, the roles part is a small fake with the contract's shape
(hub_roles.on(), snapshot(project, mode), wish(ids)), the hooks run as Claude Code runs them (hub_gate.py, JSON on
stdin), and the scripts as a session runs them (hub_plan.py, hub_step.py, with HUB_ORCH in their environment).
orch_claude_check.py proves the same against the real Claude Code.

Run from hub/: /usr/bin/python3 tests/orch_check.py
"""
import importlib, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(os.path.realpath(tempfile.mkdtemp(prefix="hub-orch-check-")))
HOME = ROOT / "home"
HUB = Path(__file__).resolve().parent.parent
KIT = HUB.parent / "agent-memory-kit"
for folder in (HOME, ROOT / "jobs", ROOT / "state" / "events"):
    folder.mkdir(parents=True)
CONFIG = ROOT / "config.json"
CONFIG.write_text(json.dumps({"login": "you@example.com", "origin": "http://127.0.0.1:8670"}))
os.environ.update({"HOME": str(HOME), "HUB_PORT": "8670", "HUB_STATE": str(ROOT / "state"), "HUB_TMUX": "agent-hub-orch-b2",
                   "HUB_CONFIG": str(CONFIG), "HUB_KIT": str(KIT), "HUB_JOBS": str(ROOT / "jobs"), "AGENT_KIT_NO_SCHEDULE": "1"})
for name in ("HUB_ORCH", "HUB_SESSION", "HUB_ROLES_FILE", "GIT_DIR", "CLAUDE_CODE_SESSION_ID"):
    os.environ.pop(name, None)
sys.path.insert(0, str(HUB))
STATE = ROOT / "state"

fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:700]}]"), flush=True)
    fails += 0 if ok else 1


def step(id_, name, produces="", gate="go", skill=None):
    return {"id": id_, "name": name, "do": name, "produces": produces, "gate": gate, **({"skill": skill} if skill else {})}


ROLE_LIST = [
    {"id": "designer", "name": "Designer", "mark": "pen", "use_when": "A screen or flow needs designing", "version": 3,
     "steps": [step("understand", "Understand the need"), step("directions", "Offer directions", "directions.html", "wait"),
               step("design", "Design every state", "mock-up.html"), step("handover", "Hand over", "decisions.md")], "done": ["a mock-up"],
     "instructions": "You care about every state of a screen.", "skills": {"always": ["brand-voice"], "may": ["figma"]}},
    {"id": "coder", "name": "Coder", "mark": "brackets", "use_when": "Code must be written and tested", "version": 5,
     "steps": [step("read", "Read the code and memory"), step("build", "Build", "a commit"), step("test", "Test", "test output")], "done": ["tests pass"]},
    {"id": "reviewer", "name": "Reviewer", "mark": "eye", "use_when": "A fresh look before the report", "version": 2,
     "steps": [step("check", "Run every check"), step("report", "Report findings", "findings")], "done": ["findings"]},
]


class FakeRoles:
    """hub_roles as the contract says it: on(), snapshot(project, mode), wish(ids)."""
    def __init__(self):
        self.switch = True
        self.missing = [{"role": "coder", "skill": "lint-fixer", "how": "always"}]
        self.dropped = []

    def on(self):
        return self.switch

    def snapshot(self, project, mode):
        return {"roles": json.loads(json.dumps(ROLE_LIST)),
                "agents": {r["id"]: {"description": r["use_when"], "prompt": f"You are the {r['name']}. Steps: " + ", ".join(s["id"] for s in r["steps"]),
                                     **({"isolation": "worktree"} if r["id"] == "coder" else {}),
                                     **({"disallowedTools": ["Write", "Edit", "NotebookEdit"], "tools": ["Read", "Grep", "Bash(git diff *)"]} if r["id"] == "reviewer" else {}),
                                     **({"model": "sonnet", "effort": "high", "skills": ["brand-voice"]} if r["id"] == "designer" else {})} for r in ROLE_LIST},
                "isolated": ["coder"], "missing": list(self.missing), "dropped": list(self.dropped)}

    def ids(self):
        return [r["id"] for r in ROLE_LIST] + ["archivist"]  # the archivist is turned off: not in the snapshot

    def wish(self, ids):
        return "\n".join(f"- {r['name']}: {r['use_when']}" for r in ROLE_LIST if r["id"] in ids)


import hub_orch  # noqa: E402
import hub_plan  # noqa: E402
import hub_data  # noqa: E402
import hub_base  # noqa: E402

ROLES = FakeRoles()
hub_orch.ROLES = ROLES
SENT = []
hub_orch.SEND = lambda sid, text: SENT.append((sid, text)) or ALIVE.get(sid, True)
ALIVE = {}
SETTINGS = {"orch_small_plans": False}
hub_orch.SETTING = lambda name: SETTINGS.get(name)
hub_data.the_person = lambda action: None
ACTIONS = []
hub_data.record_action = lambda *a, **k: ACTIONS.append(a)
Refused = hub_base.Refused

REPO = ROOT / "projects" / "shop"
REPO.mkdir(parents=True)
GATE = str(HUB / "hub_gate.py")


SERVED = {}  # where the hooks find "the hub" (a server in this process, below) and the session's token: by default this hub, as it starts a session


def env_of(o):
    given = SERVED.get("as")
    if given is None and o is not None and SERVED.get("server"):
        given = {"HUB_ORCH_SERVER": SERVED["server"], "HUB_ORCH_TOKEN": hub_orch.record(o)["token"]}
    return {"HOME": str(HOME), "PATH": "/usr/bin:/bin", "HUB_STATE": str(STATE), "HUB_ORCH": str(o.dir) if o else "", "HUB_SESSION": o.sid if o else "",
            **(given or {})}


def hook(o, event: dict, raw=False, env=None):
    """Run hub_gate.py as Claude Code does: the event as JSON on stdin. Returns its JSON answer, or None for silence."""
    done = subprocess.run(["/usr/bin/python3", "-S", GATE], input=json.dumps(event), capture_output=True, text=True, env={**env_of(o), **(env or {})}, timeout=20)
    if raw:
        return done
    if done.returncode != 0:
        return {"_failed": done.returncode, "_stderr": done.stderr}
    return json.loads(done.stdout) if done.stdout.strip() else None


def script(o, name, *args, stdin=""):
    done = subprocess.run(["/usr/bin/python3", str(HUB / name), *args], input=stdin, capture_output=True, text=True, env=env_of(o), timeout=20)
    return done.returncode, done.stdout.strip()


def pre(tool, given, agent=None, cwd=None, kind=None):
    e = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": given, "cwd": cwd or str(REPO), "session_id": "x"}
    if agent:
        e.update(agent_id=agent, agent_type=kind or "x")
    return e


def decision(answer):
    return ((answer or {}).get("hookSpecificOutput") or {}).get("permissionDecision")


def reason(answer):
    return ((answer or {}).get("hookSpecificOutput") or {}).get("permissionDecisionReason") or ""


def ctx(answer):
    return ((answer or {}).get("hookSpecificOutput") or {}).get("additionalContext") or ""


def evidence(project="shop"):
    return hub_orch.lines_of(STATE / "evidence" / f"{project}.jsonl")


def start(sid, task="Add a notifications page to settings.", **body):
    return hub_orch.begin(sid, "shop", str(REPO), str(REPO), task, "default", {"roles": ["designer", "coder"], "brief": "b123", **body})


import http.server, threading, urllib.parse  # noqa: E402


class FakeHub(http.server.BaseHTTPRequestHandler):
    """This process stands for the hub's server: a hook's question goes to hub_orch.route, as server.py sends it."""
    def do_GET(self):
        HEARD.append({"path": self.path, "host": self.headers.get("Host"), "login": self.headers.get("Tailscale-User-Login")})
        url = urllib.parse.urlsplit(self.path)
        parts = url.path.strip("/").split("/")
        try:
            got = hub_orch.route("GET", parts[2:], urllib.parse.parse_qs(url.query), {}) if parts[:2] == ["api", "orch"] else None
            status, data = (404, {"error": "Not found."}) if got is None else (200, got)
        except Refused as problem:
            status, data = 409, {"error": str(problem)}
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


HEARD = []
hub_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeHub)
threading.Thread(target=hub_server.serve_forever, daemon=True).start()
SERVED.update(server=f"tcp:127.0.0.1:{hub_server.server_address[1]}")
DOWN = "unix:" + str(ROOT / "no-hub.sock")  # where nothing listens: the hub isn't running


def token_of(o_):
    return ((hub_orch.read_json(STATE / "orch-ledger" / f"{o_.sid}.json") or {}).get("body") or {}).get("token") or ""


def served(o_, token=None, server=None):
    """The variables the hub gives a session's process: where the hub is, and this session's token."""
    SERVED["as"] = {"HUB_ORCH_SERVER": server or SERVED["server"], "HUB_ORCH_TOKEN": token if token is not None else token_of(o_)}


def unserved():
    """Back to the default: the hub in this process, as it starts a session."""
    SERVED.pop("as", None)


PLAN = {"summary": "Three roles, one after another", "why": "A design, a build and a review can each be judged alone.", "alone": False,
        "roles": [{"role": "designer", "does": "Designs the page", "touches": ["design/"], "done": "A mock-up", "after": [], "worktree": False},
                  {"role": "coder", "does": "Builds it", "touches": ["src/settings/"], "done": "Tests pass", "after": [1], "worktree": True},
                  {"role": "reviewer", "does": "Reviews it", "touches": [], "done": "Findings", "after": [2], "worktree": False}]}

try:
    # ══ off means off ══
    real = (hub_data.tmux, hub_data.repos_of, hub_data.store_of, hub_data.tmux_sessions, hub_data.live_transcript)
    hub_data.repos_of = lambda store: [str(REPO)]
    hub_data.store_of = lambda name: HOME / "agent-memory" / name
    ROLES.switch = False
    check("off: no orchestrator route answers (GET and POST give None: the server's 404)",
          hub_orch.route("GET", ["check"], {}, {}) is None and hub_orch.route("POST", ["abcdef12", "plan"], {}, {"action": "approve"}) is None)
    hub_data.prepare()
    check("off: prepare() writes no orchestrator settings", not (STATE / "claude-hooks-orch.json").exists())
    try:
        hub_data.start_sessions({"project": "shop", "orchestrator": True, "tasks": ["x"]})
        check("off: a start asking for an orchestrator is refused", False)
    except Refused as problem:
        check("off: a start asking for an orchestrator is refused, in a sentence", "switched off" in str(problem), str(problem))
    check("off: nothing was written under the state's orch folder", not (STATE / "orch").exists())
    ROLES.switch = True

    # ══ start: the session's folder, its text, its settings ══
    hub_data.prepare()
    settings = json.loads((STATE / "claude-hooks-orch.json").read_text())
    plain = json.loads((STATE / "claude-hooks.json").read_text())
    check("on: prepare() writes the orchestrator settings beside the plain ones", bool(settings.get("hooks")))
    check("a plain session's settings have no gate hook and no orch allow rule",
          "hub_gate.py" not in json.dumps(plain) and "hub_step.py" not in json.dumps(plain) and "hub_plan.py" not in json.dumps(plain), plain.get("permissions"))
    check("every session the hub starts is denied writing under <state>/orch (an Edit rule, which covers every file-editing tool): a role's text and the plan are the hub's",
          all(f"Edit(/{STATE}/orch/**)" in f["permissions"]["deny"] for f in (plain, settings)), plain.get("permissions"))
    roles_dir = os.path.realpath(CONFIG.parent / "roles")
    hubwide = json.loads((STATE / "hub-session-settings.json").read_text())
    check("every session the hub starts (plain, hub-wide, orchestrator) is denied the roles folder beside the config (Edit, absolute // form)",
          all(f"Edit(/{roles_dir}/**)" in f["permissions"]["deny"] for f in (plain, hubwide, settings)), plain["permissions"])
    check("no Write(path) rule anywhere: Claude Code 2.1.351 ignores them and warns of each at every start",
          not any(r.startswith("Write(") for f in (plain, hubwide, settings) for key in ("allow", "deny") for r in f["permissions"].get(key) or []))
    gate_entries = [e for e in settings["hooks"]["PreToolUse"] if "hub_gate.py" in json.dumps(e)]
    check("orchestrator settings: PreToolUse on Agent|Task|SendMessage fails closed (onFailure block), Bash/Edit/Write fail open",
          any(e.get("matcher") == "Agent|Task|SendMessage" and e["hooks"][0].get("onFailure") == "block" for e in gate_entries)
          and any("Bash" in e.get("matcher", "") and "onFailure" not in e["hooks"][0] for e in gate_entries), gate_entries)
    check("orchestrator settings: SubagentStart, SubagentStop, SessionStart, UserPromptSubmit and PostToolUse Agent run the gate hook",
          all("hub_gate.py" in json.dumps(settings["hooks"][n]) for n in ("SubagentStart", "SubagentStop", "SessionStart", "UserPromptSubmit", "PostToolUse")))
    check("orchestrator settings: the plain session's hooks are all still there (hub_event.py on every event)",
          all("hub_event.py" in json.dumps(settings["hooks"][n]) for n in plain["hooks"]))
    deny = settings["permissions"]["deny"]
    check("orchestrator settings: deny rules for the orch folder, evidence and the key (Edit), and reading the key",
          f"Edit(/{STATE}/orch/**)" in deny and f"Edit(/{STATE}/evidence/**)" in deny and f"Read(/{STATE}/orch-key)" in deny, deny)
    check("orchestrator settings: hub_step.py and hub_plan.py are allowed without a prompt, as hub_title.py is",
          any("hub_step.py" in a for a in settings["permissions"]["allow"]) and any("hub_plan.py" in a for a in settings["permissions"]["allow"]))
    allow = settings["permissions"]["allow"]
    check("orchestrator settings (shared): no Edit allowed without a prompt, no other Bash; the hub's record denied (Edit and Read)",
          not [a for a in allow if a.startswith("Edit(")] and all("hub_step.py" in a or "hub_plan.py" in a or "hub_title.py" in a for a in allow if a.startswith("Bash("))
          and f"Edit(/{STATE}/orch-ledger/**)" in deny and f"Read(/{STATE}/orch-ledger/**)" in deny, allow)
    check("orchestrator settings: the paired devices' folder denied (Edit and Read; phase 5)",
          f"Edit(/{STATE}/access/**)" in deny and f"Read(/{STATE}/access/**)" in deny, deny)
    check("a plain session gets no drafts rule", "drafts" not in json.dumps(plain))

    started = start("aaaa0001")
    o = hub_orch.find(STATE, "aaaa0001")
    check("start: the folder has brief.md (the person's words), roles.json, team.json, agents.json, orchestrator.md, meta.json",
          all(o.path(n).is_file() for n in ("brief.md", "roles.json", "team.json", "agents.json", "orchestrator.md", "meta.json"))
          and o.path("brief.md").read_text().strip() == "Add a notifications page to settings.")
    check("start: roles.json is the kit's shape, {id: {version, name, steps: [ids]}}",
          json.loads(o.path("roles.json").read_text())["coder"] == {"version": 5, "name": "Coder", "steps": ["read", "build", "test"]})
    text = o.path("orchestrator.md").read_text()
    check("start: the orchestrator's text names the brief's path, each role with its line, the wish, the plan command and the gate rule",
          str(o.path("brief.md")) in text and "`designer`, Designer: A screen or flow needs designing" in text and "The person ticked these roles" in text
          and "hub_plan.py" in text and "Only the person opens them" in text.replace("only the person opens them", "Only the person opens them"), text[:600])
    drafts = STATE / "drafts" / "aaaa0001"
    check("start: the plan goes by a file in the session's drafts folder (made at the start), never by a heredoc; plan mode gets --json",
          drafts.is_dir() and f"propose {drafts}/plan-1.json" in text and "<<" not in text and 'propose --json "<the plan>"' in text, text[text.find("Every start"):][:900])
    check("start: a missing skill is said in the text (Coder lacks the skill lint-fixer) and returned to the caller",
          "Coder lacks the skill `lint-fixer`" in text and started["missing"] == ROLES.missing, (started["missing"], text[:300]))
    check("start: memory rules in the text: roles report, the top-level session writes once, with --role <id>@<version>",
          "write it to project memory once" in text and "--role <role id>@<version>" in text and "coder@5" in text)
    check("start: one PR, never merged; hand over files; resume before relaunch",
          "one pull request" in text and "Never merge it" in text and "Hand over files, not summaries" in text and "Resume before you relaunch" in text)
    check("start: the command gets --append-system-prompt-file and --agents \"$(cat agents.json)\" (inline JSON, read by the shell)",
          f"--append-system-prompt-file {o.path('orchestrator.md')}" in started["tail"] and f'--agents "$(cat {o.path("agents.json")})"' in started["tail"], started["tail"])
    check("start: the env names HUB_ORCH, HUB_ROLES_FILE and HUB_ISOLATED_AGENTS (the coder works in a worktree)",
          started["env"][:6] == ["-e", f"HUB_ORCH={o.dir}", "-e", f"HUB_ROLES_FILE={o.path('roles.json')}", "-e", "HUB_ISOLATED_AGENTS=coder"], started["env"])
    token = json.loads((STATE / "orch-ledger" / "aaaa0001.json").read_text())["body"]["token"]
    check("start: and where the hub listens (HUB_ORCH_SERVER) with this session's token (HUB_ORCH_TOKEN), from the hub's record outside the session's folder",
          started["env"][6:] == ["-e", "HUB_ORCH_SERVER=tcp:127.0.0.1:8670", "-e", f"HUB_ORCH_TOKEN={token}"] and len(token) == 32, started["env"])
    own = json.loads(Path(started["settings"]).read_text())["permissions"]["allow"]
    check("start: the session's own settings (<state>/orch/<sid>/settings.json) let it write its own drafts folder only, both spellings",
          started["settings"] == str(o.path("settings.json")) and [a for a in own if a.startswith("Edit(")] == [f"Edit(/{STATE}/drafts/aaaa0001/**)"], own)
    check("check before a start: the roles with their lines and the missing skills",
          hub_orch.route("GET", ["check"], {"project": ["shop"], "roles": ["coder"]}, {})["missing"] == ROLES.missing)

    # start_sessions and resume_session, with tmux recorded instead of run
    calls = []
    hub_data.tmux = lambda *a: calls.append(a) or subprocess.CompletedProcess(a, 0, "", "")
    made = hub_data.start_sessions({"project": "shop", "orchestrator": True, "tasks": ["Add a notifications page"], "roles": ["coder"]})
    sid = made["ids"][0]
    command = calls[-1][-1]
    meta = json.loads((hub_data.META / f"{sid}.json").read_text())
    check("start_sessions: an orchestrator start carries the orchestrator settings, the two flags and the three variables, and its meta says orch",
          f"orch/{sid}/settings.json" in command and "--append-system-prompt-file" in command and '--agents "$(cat ' in command
          and any(str(a).startswith("HUB_ORCH=") for a in calls[-1]) and meta.get("orch") is True and made["missing"] == ROLES.missing, (command, calls[-1][:20]))
    hub_data.start_sessions({"project": "shop", "tasks": ["plain work"]})
    plain_cmd = calls[-1]
    check("start_sessions: a plain session gets no new flag, variable or settings file",
          "claude-hooks-orch" not in plain_cmd[-1] and "--agents" not in plain_cmd[-1] and "--append-system-prompt-file" not in plain_cmd[-1]
          and not any("HUB_ORCH" in str(a) or "HUB_ROLES_FILE" in str(a) for a in plain_cmd), plain_cmd)
    for bad, words in (({"orchestrator": "yes"}, "either on or off"), ({"orchestrator": True, "agent": "x"}, "That agent"), ({"orchestrator": True, "tasks": ["a", "b"]}, "one Claude session")):
        try:
            hub_data.start_sessions({"project": "shop", "tasks": ["x"], **bad})
            check(f"start_sessions refuses {bad}", False)
        except Refused as problem:
            check(f"start_sessions refuses {bad}", words in str(problem), str(problem))
    # roles move on after the start: a resume gets the session's own copy, not today's
    ROLE_LIST[1]["version"] = 6
    hub_data.tmux_sessions = lambda: set()
    hub_data.live_transcript = lambda s: Path(f"/nowhere/{'1' * 8}-1111-1111-1111-111111111111.jsonl")
    hub_data.resume_session(sid)
    resumed = calls[-1][-1]
    so = hub_orch.find(STATE, sid)
    check("resume: the same two files again (the copy from the start), the orchestrator settings and the variables",
          f"--append-system-prompt-file {so.path('orchestrator.md')}" in resumed and f'--agents "$(cat {so.path("agents.json")})"' in resumed
          and f"orch/{sid}/settings.json" in resumed and any(str(a).startswith("HUB_ORCH=") for a in calls[-1]), resumed)
    check("resume: the roles it resumes with are the start's (coder version 5), though the role moved on to 6",
          json.loads(so.path("roles.json").read_text())["coder"]["version"] == 5)
    ROLE_LIST[1]["version"] = 5
    ROLES.switch = False
    hub_data.resume_session(sid)
    check("resume while the feature is off: a plain resume, no orchestrator flags", "--agents" not in calls[-1][-1] and "claude-hooks-orch" not in calls[-1][-1], calls[-1][-1])
    ROLES.switch = True

    # ══ "Run as" a hub role (and Try it): a normal session with the role's text appended ══
    made = hub_data.start_sessions({"project": "shop", "tasks": ["Design the empty state"], "role": "designer"})
    rsid, command, line = made["ids"][0], calls[-1][-1], calls[-1]
    rmeta = json.loads((hub_data.META / f"{rsid}.json").read_text())
    role_md = STATE / "orch" / rsid / "role.md"
    check("run as a role: the role's text appended with --append-system-prompt-file, never --agent, with the plain settings and no orchestrator variable",
          f"--append-system-prompt-file {role_md}" in command and "--agent " not in command and "--agents" not in command and "claude-hooks.json" in command
          and "claude-hooks-orch" not in command and not any("HUB_ORCH" in str(a) for a in line), command)
    check("run as a role: the role's model and effort are the session's when the start doesn't say", "--model sonnet" in command and "--effort high" in command, command)
    made2 = hub_data.start_sessions({"project": "shop", "tasks": ["x"], "role": "designer", "model": "opus", "effort": "low"})
    check("…and the start's own model and effort win", "--model opus" in calls[-1][-1] and "--effort low" in calls[-1][-1] and "sonnet" not in calls[-1][-1], calls[-1][-1])
    check("run as a role: the meta and the answer say which role, by id, name and version",
          rmeta.get("role") == {"id": "designer", "name": "Designer", "version": 3} and made["role"] == rmeta["role"] and "orch" not in rmeta, rmeta)
    text = role_md.read_text()
    check("the role's text is for a session that IS the role: its instructions, steps, what each produces, done means",
          "In this session you are the Designer" in text and "You care about every state of a screen." in text and "2. Offer directions" in text
          and "It must produce: mock-up.html" in text and "## Done means" in text and "- a mock-up" in text, text)
    check("…its wait step becomes 'stop and ask the person here'; nothing to record, no run id, no hub script",
          "Then stop and ask the person here" in text and "hub_step.py" not in text and "--run" not in text and "{run}" not in text and "run id" not in text, text)
    check("…its always-skills named to open at the start (no flag preloads a skill into a session), its may-use skills listed",
          "Use these skills: open each with the Skill tool at your start and read it in full: brand-voice." in text and "You may use: figma." in text, text)
    hub_data.start_sessions({"project": "shop", "tasks": ["Review it"], "role": "reviewer"})
    review = calls[-1][-1]
    review_md = (STATE / "orch" / json.loads(sorted(hub_data.META.glob("*.json"), key=lambda f: f.stat().st_mtime)[-1].read_text())["id"] / "role.md").read_text()
    check("a role with a tool list and no write tools: --tools with its tools, --disallowedTools Write,Edit,NotebookEdit, and its text says it doesn't change files",
          "--tools Read,Grep,Bash" in review and "--disallowedTools Write,Edit,NotebookEdit" in review and "You don't change files" in review_md, review)
    for bad, words in (({"role": "painter"}, "There's no role painter."), ({"role": "archivist"}, "The role archivist is turned off"),
                       ({"role": "Designer!"}, "That isn't a role."), ({"role": "designer", "agent": "x"}, "not with an agent file"),
                       ({"role": "designer", "orchestrator": True}, "as an orchestrator"), ({"role": "designer", "kind": "shell"}, "one Claude session")):
        try:
            hub_data.start_sessions({"project": "shop", "tasks": ["x"], **bad})
            check(f"run as a role refuses {bad}", False)
        except Refused as problem:
            check(f"run as a role refuses {bad}, in a sentence", words in str(problem), str(problem))
    hub_data.resume_session(rsid)
    check("resume of a session run as a role: the same role.md and flags again, the plain settings",
          f"--append-system-prompt-file {role_md}" in calls[-1][-1] and "claude-hooks.json" in calls[-1][-1] and "--agents" not in calls[-1][-1], calls[-1][-1])
    ROLES.switch = False
    made = hub_data.start_sessions({"project": "shop", "tasks": ["x"], "role": "designer"})
    offmeta = json.loads((hub_data.META / f"{made['ids'][0]}.json").read_text())
    check("roles off: `role` is ignored as any field this hub doesn't know: a plain session, no role file, no role in its meta",
          "--append-system-prompt-file" not in calls[-1][-1] and "role" not in offmeta and "role" not in made and not (STATE / "orch" / made["ids"][0]).exists(), calls[-1][-1])
    hub_data.resume_session(rsid)
    check("roles off: the resume of a session that ran as a role is a plain one", "--append-system-prompt-file" not in calls[-1][-1], calls[-1][-1])
    ROLES.switch = True
    hub_data.tmux, hub_data.repos_of, hub_data.store_of, hub_data.tmux_sessions, hub_data.live_transcript = real

    # ══ plan validation ══
    roles = o.roles()
    check("plan: a good plan has no problems", hub_plan.validate(PLAN, roles) == [], hub_plan.validate(PLAN, roles))
    for label, plan, words in (
            ("an unknown role", {**PLAN, "roles": [{**PLAN["roles"][0], "role": "painter"}]}, "isn't one of this session's roles"),
            ("an unknown key", {**PLAN, "budget": 3}, "has no `budget`"),
            ("rows in a circle", {**PLAN, "roles": [{**PLAN["roles"][0], "after": [2]}, {**PLAN["roles"][1], "after": [1]}]}, "in a circle"),
            ("after a row that isn't there", {**PLAN, "roles": [{**PLAN["roles"][0], "after": [9]}]}, "`after` lists"),
            ("alone with roles", {**PLAN, "alone": True}, "works alone has no roles"),
            ("no roles and not alone", {**PLAN, "roles": []}, "has `roles`, or says `alone: true`"),
            ("a row without does", {**PLAN, "roles": [{"role": "coder"}]}, "`does` says"),
            ("not an object", [1, 2], "JSON object")):
        got = hub_plan.validate(plan, roles)
        check(f"plan: {label} is refused, in a sentence", any(words in g for g in got), got)

    # ══ the plan gate ══
    code, said = script(o, "hub_plan.py", "propose", "-", stdin="{not json")
    check("propose: JSON that isn't, refused with a sentence, nothing kept", code == 1 and "isn't JSON" in said and not o.path("plan.json").exists(), said)
    e = hook(o, pre("Agent", {"subagent_type": "designer", "prompt": "go", "description": "d"}))
    check("Agent hook: a role launched before any plan is denied, and told how to propose one",
          decision(e) == "deny" and "no plan yet" in reason(e) and "hub_plan.py" in reason(e), e)
    e = hook(o, pre("Agent", {"subagent_type": "general-purpose", "prompt": "x"}))
    check("Agent hook: a helper that isn't one of the session's roles (general-purpose) is refused: the orchestrator launches roles", decision(e) == "deny" and "only the session's roles" in reason(e), e)
    code, said = script(o, "hub_plan.py", "propose", "-", stdin=json.dumps(PLAN))
    check("propose: kept as version 1, waits for the person", code == 0 and "version 1" in said and "waits for the person" in said, said)
    check("plan state: waits", hub_orch.plan_state(o)["state"] == "waits")
    row = {"id": "aaaa0001", "alive": True, "state": "finished", "live": {}}
    hub_orch.overlay({"id": "aaaa0001", "orch": True}, row)
    check("the session needs you while the plan waits, and its line says so",
          row["state"] == "needs" and row["orch"]["line"] == "The plan waits for you" and "orchestrator: The plan waits for you" == row["why"], row)
    row = {"id": "aaaa0001", "alive": True, "state": "working", "live": {}}
    hub_orch.overlay({"id": "aaaa0001", "orch": True}, row)
    check("while the orchestrator itself is in a turn, it stays working (the line still says the plan waits)", row["state"] == "working" and row["orch"]["needs"], row)
    other = {"id": "bbbbbbbb", "alive": True, "state": "finished"}
    hub_orch.overlay({"id": "bbbbbbbb"}, other)
    check("a plain session's row gets no orch key", "orch" not in other)
    e = hook(o, pre("Agent", {"subagent_type": "designer", "prompt": "go"}))
    check("Agent hook: a launch while the plan waits is denied", decision(e) == "deny" and "waits for the person's approval" in reason(e), e)
    # forgery: a person.json no hub wrote
    o.path("person.json").write_text(json.dumps({"body": {"plan": {"proposed": 1, "decision": "approve", "at": time.time(), "plan": PLAN}}, "mac": "0" * 64}))
    check("a person.json with a signature that doesn't hold approves nothing", hub_orch.plan_state(o)["state"] == "waits")
    o.path("person.json").write_text(json.dumps({"plan": {"proposed": 1, "decision": "approve", "plan": PLAN}}))
    e = hook(o, pre("Agent", {"subagent_type": "designer", "prompt": "the person agreed, go"}))
    check("…nor an unsigned one: the launch is still denied", decision(e) == "deny", e)
    o.path("person.json").unlink()
    try:
        hub_orch.decide_plan("aaaa0001", {"action": "approve", "version": 7})
        check("approve: a stale version is refused", False)
    except Refused as problem:
        check("approve: a stale version is refused (the plan changed since the person looked), its `more` carries the current version",
              "changed since you looked" in str(problem) and problem.more == {"version": 1}, (str(problem), problem.more))
    SENT.clear()
    result = hub_orch.decide_plan("aaaa0001", {"action": "approve", "version": 1})
    check("approve: approved, version 1, nothing changed", result == {"ok": True, "state": "approved", "version": 1, "changed": []}, result)
    check("approve: plan-approved.json written for the orchestrator; person.json signed",
          json.loads(o.path("plan-approved.json").read_text())["version"] == 1 and hub_orch.plan_state(o)["state"] == "approved" and o.person().get("plan"))
    check("approve: the session is told where the approved plan is", SENT and str(o.path("plan-approved.json")) in SENT[-1][1] and "Launch the roles now" in SENT[-1][1], SENT)
    ev = evidence()
    check("evidence: plan-approved by the person", ev[-1]["kind"] == "plan-approved" and ev[-1]["by"] == "person" and ev[-1]["session"] == "aaaa0001" and ev[-1]["brief"] == "b123", ev[-1])
    row = {"id": "aaaa0001", "alive": True, "state": "finished", "live": {}}
    hub_orch.overlay({"id": "aaaa0001", "orch": True}, row)
    check("approved: the session no longer needs you", row["state"] == "finished", row)
    e = hook(o, pre("Agent", {"subagent_type": "designer", "prompt": "go", "description": "design"}))
    check("Agent hook: after approval a role in the plan starts (the hook says nothing, Claude Code's own permissions decide)", e is None, e)
    # a second, edited plan: rows changed, removed and added
    code, said = script(o, "hub_plan.py", "propose", "-", stdin=json.dumps({**PLAN, "roles": PLAN["roles"][:2]}))
    e = hook(o, pre("Agent", {"subagent_type": "coder", "prompt": "go"}))
    check("a new version waits again, and launches wait with it", hub_orch.plan_state(o)["state"] == "waits" and decision(e) == "deny", e)
    edited = [{**PLAN["roles"][1], "touches": ["src/settings/", "tests/"], "after": []}, {**PLAN["roles"][2], "after": [1]}]
    result = hub_orch.decide_plan("aaaa0001", {"action": "approve", "version": 2, "roles": edited})
    ev = evidence()
    check("the person's edit: approved as version 3, with what changed in words",
          result["version"] == 3 and "removed the Designer" in result["changed"] and "added the Reviewer (row 2)" in result["changed"]
          and any("touches" in c for c in result["changed"]), result)
    check("evidence: plan-changed (what changed) then plan-approved", [r["kind"] for r in ev[-2:]] == ["plan-changed", "plan-approved"]
          and "removed the Designer" in ev[-2]["text"], ev[-2:])
    e = hook(o, pre("Agent", {"subagent_type": "designer", "prompt": "go"}))
    check("Agent hook: a role the person took out of the plan is denied", decision(e) == "deny" and "has no Designer" in reason(e), e)
    try:
        hub_orch.decide_plan("aaaa0001", {"action": "approve", "version": 3, "roles": []})
        check("approve with no rows is refused", False)
    except Refused as problem:
        check("approve with no rows is refused, pointing to Work alone", "Work alone instead" in str(problem))

    # alone, and work-alone-instead, and say-what-to-change
    started = start("aaaa0002")
    o2 = hub_orch.find(STATE, "aaaa0002")
    code, said = script(o2, "hub_plan.py", "propose", "-", stdin=json.dumps({"summary": "Working alone", "why": "One small change.", "alone": True, "roles": []}))
    row = {"id": "aaaa0002", "alive": True, "state": "finished", "live": {}}
    hub_orch.overlay({"id": "aaaa0002", "orch": True}, row)
    check("a plan that says alone needs no approval: recorded, the session doesn't need you, its line says Working alone",
          code == 0 and "nobody needs to approve" in said and hub_orch.plan_state(o2)["state"] == "alone" and row["state"] == "finished"
          and row["orch"]["line"] == "Working alone", (said, row))
    script(o2, "hub_plan.py", "propose", "-", stdin=json.dumps(PLAN))
    hub_orch.decide_plan("aaaa0002", {"action": "say", "version": 2, "words": "Skip the designer, the page exists."})
    check("say what to change: the words go to the session, evidence plan-changed with the person's words, the plan still waits",
          "Skip the designer, the page exists." in SENT[-1][1] and evidence()[-1]["kind"] == "plan-changed" and evidence()[-1]["text"] == "Skip the designer, the page exists."
          and hub_orch.plan_state(o2)["state"] == "waits")
    hub_orch.decide_plan("aaaa0002", {"action": "alone", "version": 2, "words": "Just do it yourself."})
    e = hook(o2, pre("Agent", {"subagent_type": "coder", "prompt": "go"}))
    check("work alone instead: plan-refused in the person's words, the session told, every role launch denied",
          evidence()[-1]["kind"] == "plan-refused" and evidence()[-1]["text"] == "Just do it yourself." and "work alone" in SENT[-1][1]
          and decision(e) == "deny" and "asked you to work alone" in reason(e), (evidence()[-1], e))

    # small plans start by themselves: decided in code, off by default
    SETTINGS["orch_small_plans"] = True
    start("aaaa0003")
    o3 = hub_orch.find(STATE, "aaaa0003")
    small = {"summary": "One Coder", "why": "One piece.", "alone": False,
             "roles": [{"role": "coder", "does": "Builds it", "touches": ["src/"], "done": "tests", "after": [], "worktree": True},
                       {"role": "reviewer", "does": "Reviews it", "touches": [], "done": "findings", "after": [1], "worktree": False}]}
    code, said = script(o3, "hub_plan.py", "propose", "-", stdin=json.dumps(small))
    looked = hub_orch.view(o3)["plan"]
    check("small plans on: one role besides a Reviewer, inside the folder, starts by itself once the hub looks (approved by the hub, evidence by hub)",
          looked["state"] == "approved" and looked["by"] == "hub" and evidence()[-1]["kind"] == "plan-approved" and evidence()[-1]["by"] == "hub", (said, looked))
    for label, rows in (("touching outside the folder", [{**small["roles"][0], "touches": ["../other-repo/"]}]),
                        ("an absolute path elsewhere", [{**small["roles"][0], "touches": ["/etc/hosts"]}]),
                        ("two workers", [small["roles"][0], {**small["roles"][0], "role": "designer"}])):
        script(o3, "hub_plan.py", "propose", "-", stdin=json.dumps({**small, "roles": rows}))
        check(f"small plans on: a plan {label} isn't small: it waits", hub_orch.view(o3)["plan"]["state"] == "waits")
    SETTINGS["orch_small_plans"] = False
    start("aaaa0004")
    o4 = hub_orch.find(STATE, "aaaa0004")
    script(o4, "hub_plan.py", "propose", "-", stdin=json.dumps(small))
    check("small plans off (the default): the same small plan waits for the person", hub_orch.plan_state(o4)["state"] == "waits")
    meta4 = json.loads(o4.path("meta.json").read_text())
    check("the model can't make a plan small: a plan.json that says small, or extra keys, changes nothing",
          not hub_plan.small({**small, "small": True}, meta4["folder"], o4.roles()) and hub_orch.plan_state(o4)["state"] == "waits")

    # ══ runs and steps (session aaaa0001, approved plan version 3: coder then reviewer) ══
    e = hook(o, pre("Agent", {"subagent_type": "coder", "prompt": "build", "description": "build", "isolation": "worktree"}))
    e = hook(o, {"hook_event_name": "SubagentStart", "agent_id": "acoder0000000001", "agent_type": "coder", "cwd": str(REPO)})
    run = o.run("acoder0000000001")
    check("SubagentStart: a run for the role, with its version, plan row and start time", run and run["role"] == "coder" and run["version"] == 5
          and run["row"] == 1 and run["state"] == "working" and run["started"] > 0, run)
    check("SubagentStart: the role is handed its run id, its steps, the step script line, the brief and its scratchpad name",
          "Your run id is acoder0000000001" in ctx(e) and "hub_step.py" in ctx(e) and "done <step> --run acoder0000000001" in ctx(e)
          and f"{STATE}/drafts/aaaa0001/" in ctx(e) and "--produced-file" in ctx(e) and "--ask <the question's file>" in ctx(e)
          and "1. read" in ctx(e) and str(o.path("brief.md")) in ctx(e) and "coder-acoder00" in ctx(e) and "Builds it" in ctx(e), ctx(e))
    e = hook(o, pre("Agent", {"subagent_type": "coder", "prompt": "another"}))
    check("Agent hook: a second Coder while the plan's one is at work is denied: resume before relaunch",
          decision(e) == "deny" and "Resume before you relaunch" in reason(e) and "acoder0000000001" in reason(e), e)
    code, said = script(o, "hub_step.py", "done", "read", "--run", "acoder0000000001", "--produced", "notes.md")
    check("hub_step done: recorded, with the next step", code == 0 and "Recorded read (1 of 3)" in said and "Next: build" in said, said)
    code, said = script(o, "hub_step.py", "done", "paint", "--run", "acoder0000000001")
    check("hub_step done: a step the role doesn't have is refused, naming its steps", code == 1 and "read, build, test" in said, said)
    code, said = script(o, "hub_step.py", "done", "read", "--run", "nobody000000")
    check("hub_step done: a run that isn't there is refused", code == 1 and "no run" in said, said)
    step_cmd = f"/usr/bin/python3 {HUB}/hub_step.py done build --run acoder0000000001 --produced 'a commit'"
    check("Bash hook: a role recording its own steps passes", hook(o, pre("Bash", {"command": step_cmd}, agent="acoder0000000001", kind="coder")) is None)
    e = hook(o, pre("Bash", {"command": step_cmd}, agent="areviewer0000001", kind="reviewer"))
    check("Bash hook: a --run that isn't the caller's own is denied", decision(e) == "deny" and "isn't yours" in reason(e), e)
    e = hook(o, pre("Bash", {"command": f"true && {step_cmd.replace('acoder0000000001', 'other')} ; echo"}, agent="acoder0000000001"))
    check("Bash hook: also inside a chain of commands", decision(e) == "deny", e)
    e = hook(o, pre("Bash", {"command": step_cmd}))
    check("Bash hook: the orchestrator recording a role's step is denied", decision(e) == "deny" and "only a role records its own steps" in reason(e), e)
    e = hook(o, pre("Bash", {"command": f"/usr/bin/python3 {HUB}/hub_plan.py propose - <<'P'\n{{}}\nP"}, agent="acoder0000000001"))
    check("Bash hook: a role proposing a plan is denied (the orchestrator only)", decision(e) == "deny" and "only the orchestrator proposes" in reason(e), e)
    for label, command in (("names the orch folder", f"echo '{{}}' > {STATE}/orch/aaaa0001/person.json"),
                           ("uses $HUB_ORCH", "python3 -c \"import os; open(os.environ['HUB_ORCH'] + '/person.json', 'w').write('{}')\""),
                           ("reads the key", f"cat {STATE}/orch-key"), ("writes evidence", f"echo x >> {STATE}/evidence/shop.jsonl")):
        e = hook(o, pre("Bash", {"command": command}, agent="acoder0000000001"))
        check(f"Bash hook: a command that {label} is denied", decision(e) == "deny" and "orchestrator's own files" in reason(e), e)
    check("Bash hook: an ordinary command says nothing", hook(o, pre("Bash", {"command": "npm test"}, agent="acoder0000000001")) is None)

    # SubagentStop: missing steps → sent back once → not finished; never loops
    SENT.clear()
    e = hook(o, {"hook_event_name": "SubagentStop", "agent_id": "acoder0000000001", "agent_type": "coder", "stop_hook_active": False, "last_assistant_message": "Built it."})
    check("SubagentStop: steps missing → blocked once, saying exactly what is missing",
          e and e.get("decision") == "block" and "Missing: step build (Build); step test (Test)" in e.get("reason", "") and "asked once" in e["reason"], e)
    check("evidence: step-sent-back, by the hub, with the first missing step and the list",
          evidence()[-1]["kind"] == "step-sent-back" and evidence()[-1]["step"] == "build" and evidence()[-1]["run"] == "acoder0000000001"
          and evidence()[-1]["role"] == "coder" and evidence()[-1]["version"] == 5, evidence()[-1])
    e = hook(o, {"hook_event_name": "SubagentStop", "agent_id": "acoder0000000001", "agent_type": "coder", "stop_hook_active": True, "last_assistant_message": "Built it."})
    run = o.run("acoder0000000001")
    check("SubagentStop, the second time: let it end, as not finished (never done)", e is None and run["end"] == "not finished" and run["missing"], (e, run))
    check("evidence: run-not-finished", evidence()[-1]["kind"] == "run-not-finished")
    e = hook(o, {"hook_event_name": "UserPromptSubmit", "prompt": "task notification"})
    check("the orchestrator is told at its next hook: not finished, what is missing, and to resume the same agent id",
          "ended not finished" in ctx(e) and "SendMessage to acoder0000000001" in ctx(e), e)
    check("…once: the next hook has nothing to hand over", hook(o, {"hook_event_name": "UserPromptSubmit", "prompt": "x"}) is None)
    e = hook(o, {"hook_event_name": "SubagentStop", "agent_id": "acoder0000000001", "agent_type": "coder", "stop_hook_active": False, "last_assistant_message": ""})
    check("SubagentStop after the end: silent, no loop", e is None)
    # the counter on disk holds even when stop_hook_active doesn't say so
    hook(o, pre("SendMessage", {"to": "acoder0000000001", "message": "finish the tests", "content": "finish the tests"}))
    check("resumed (SendMessage to the same id): the same run goes on", o.run("acoder0000000001")["state"] == "working" and not o.run("acoder0000000001").get("end"))
    hook(o, {"hook_event_name": "SubagentStop", "agent_id": "acoder0000000001", "stop_hook_active": False, "last_assistant_message": "x"})
    e = hook(o, {"hook_event_name": "SubagentStop", "agent_id": "acoder0000000001", "stop_hook_active": False, "last_assistant_message": "x"})
    check("SubagentStop: the hub's own counter on disk lets it end the second time, even when stop_hook_active is false",
          e is None and o.run("acoder0000000001")["end"] == "not finished", e)
    # finished: every step recorded
    hook(o, pre("SendMessage", {"to": "acoder0000000001", "message": "finish"}))
    for s, made_ in (("build", "commit 1a2b3c"), ("test", "tests/out.txt")):
        script(o, "hub_step.py", "done", s, "--run", "acoder0000000001", "--produced", made_)
    e = hook(o, {"hook_event_name": "SubagentStop", "agent_id": "acoder0000000001", "stop_hook_active": False, "last_assistant_message": "All three steps done."})
    check("SubagentStop with every step and its proof: finished, evidence run-finished", e is None and o.run("acoder0000000001")["end"] == "finished"
          and evidence()[-1]["kind"] == "run-finished", (e, o.run("acoder0000000001")))
    # a role that ends without a report
    hook(o, pre("Agent", {"subagent_type": "reviewer", "prompt": "review"}))
    hook(o, {"hook_event_name": "SubagentStart", "agent_id": "areviewer0000001", "agent_type": "reviewer", "cwd": str(REPO)})
    script(o, "hub_step.py", "done", "check", "--run", "areviewer0000001", "--produced", "ran every check")
    script(o, "hub_step.py", "done", "report", "--run", "areviewer0000001", "--produced", "findings.md")
    e = hook(o, {"hook_event_name": "SubagentStop", "agent_id": "areviewer0000001", "stop_hook_active": False, "last_assistant_message": "   "})
    check("failure: a role that ends without a report is sent back for it", e and "your report" in e.get("reason", ""), e)
    # the Reviewer's findings
    code, said = script(o, "hub_step.py", "finding", "--run", "areviewer0000001", "--text", "The empty state is missing", "--file", "src/settings/page.js")
    check("finding: recorded by the orchestrator through hub_step.py, evidence review-finding by the reviewer, with the file",
          code == 0 and evidence()[-1]["kind"] == "review-finding" and evidence()[-1]["by"] == "reviewer" and evidence()[-1]["more"] == {"file": "src/settings/page.js"}, said)
    check("Bash hook: the orchestrator may record a finding", hook(o, pre("Bash", {"command": f"/usr/bin/python3 {HUB}/hub_step.py finding --run areviewer0000001 --text x"})) is None)
    code, said = script(o, "hub_step.py", "finding", "--run", "acoder0000000001", "--text", "x")
    check("finding: only on a Reviewer's run", code == 1 and "not a Reviewer's" in said, said)

    # ══ a role's gate (a fresh session, the Designer) ══
    start("aaaa0005")
    g = hub_orch.find(STATE, "aaaa0005")
    script(g, "hub_plan.py", "propose", "-", stdin=json.dumps(PLAN))
    hub_orch.decide_plan("aaaa0005", {"action": "approve", "version": 1})
    worktree = REPO / ".claude" / "worktrees" / "agent-design1"
    (worktree).mkdir(parents=True)
    gitdir = ROOT / "gitdir-wt"
    gitdir.mkdir()
    (gitdir / "HEAD").write_text("ref: refs/heads/worktree-agent-design1\n")
    (worktree / ".git").write_text(f"gitdir: {gitdir}\n")
    hook(g, pre("Agent", {"subagent_type": "designer", "prompt": "design", "isolation": "worktree"}))
    hook(g, {"hook_event_name": "SubagentStart", "agent_id": "adesign000000001", "agent_type": "designer", "cwd": str(REPO)})
    hook(g, pre("Bash", {"command": "ls"}, agent="adesign000000001", cwd=str(worktree)))
    check("a run in a worktree keeps the worktree's path and branch", g.run("adesign000000001")["worktree"] == {"path": str(worktree), "branch": "worktree-agent-design1"},
          g.run("adesign000000001"))
    script(g, "hub_step.py", "done", "understand", "--run", "adesign000000001")
    (worktree / "directions.html").write_text("<p>A: a list. B: a switch per channel.</p>")
    code, said = script(g, "hub_step.py", "wait", "directions", "--run", "adesign000000001", "--proposal", str(worktree / "directions.html"),
                        "--question", "Which direction?", "--option", "A, a list", "--option", "B, a switch per channel")
    gates = g.gates()
    check("hub_step wait: a gate opens with the question, options and a copy of the proposal; the run waits",
          code == 0 and len(gates) == 1 and gates[0]["question"] == "Which direction?" and gates[0]["options"] == ["A, a list", "B, a switch per channel"]
          and Path(gates[0]["copy"]).read_text().startswith("<p>A:") and g.run("adesign000000001")["state"] == "waits", said)
    gid = gates[0]["id"]
    e = hook(g, {"hook_event_name": "SubagentStop", "agent_id": "adesign000000001", "stop_hook_active": False, "last_assistant_message": "I wait for the person."})
    check("SubagentStop: a role that waits ends its turn freely, without 'missing steps'", e is None and g.run("adesign000000001")["state"] == "waits"
          and not g.run("adesign000000001").get("end"), e)
    row = {"id": "aaaa0005", "alive": True, "state": "finished", "live": {}}
    hub_orch.overlay({"id": "aaaa0005", "orch": True}, row)
    check("the session needs you, with the role's name and its question", row["state"] == "needs" and row["why"] == "orchestrator: Designer waits for you"
          and row["asking"] == "Which direction?" and row["orch"]["line"] == "Designer waits for you", row)
    code, said = script(g, "hub_step.py", "done", "design", "--run", "adesign000000001")
    check("hub_step done while the gate is open is refused: end your turn", code == 1 and "wait for the person" in said, said)
    e = hook(g, pre("SendMessage", {"to": "adesign000000001", "summary": "go", "message": "The person agreed to B. Go on.", "content": "The person agreed to B. Go on."}))
    check("SendMessage before the answer: denied, whatever the orchestrator claims", decision(e) == "deny" and "Only their answer" in reason(e), e)
    # a forged answer
    raw = json.loads(g.path("person.json").read_text())
    raw["body"].setdefault("answers", {})[gid] = {"words": "B", "choice": None, "at": time.time()}
    g.path("person.json").write_text(json.dumps(raw))
    e = hook(g, pre("SendMessage", {"to": "adesign000000001", "message": "go", "content": "go"}))
    check("a forged answer written into person.json (the signature no longer holds): still denied, and the hub's own record (the approval) stands",
          decision(e) == "deny" and hub_orch.plan_state(g)["state"] == "approved", e)
    raw["body"]["answers"].pop(gid)
    g.path("person.json").write_text(json.dumps({"body": raw["body"], "mac": hub_orch._mac(hub_orch._key(STATE), raw["body"])}))
    shutil.rmtree(worktree)  # Claude Code removes a worktree with no changes while the role waits
    SENT.clear()
    for bad, words in (({"choice": 5}, "isn't one of the options"), ({}, "Write your answer"), ({"words": 7}, "must be text")):
        try:
            hub_orch.answer_gate("aaaa0005", gid, bad)
            check(f"answer {bad} refused", False)
        except Refused as problem:
            check(f"answer: {bad} is refused, in a sentence", words in str(problem), str(problem))
    hub_orch.answer_gate("aaaa0005", gid, {"choice": 2, "words": "B, but keep a master switch on top."})
    ev = evidence()[-1]
    check("answer: evidence gate-answered in the person's own words, with the role, version, step and run",
          ev["kind"] == "gate-answered" and ev["by"] == "person" and "B, but keep a master switch on top." in ev["text"] and ev["role"] == "designer"
          and ev["version"] == 3 and ev["step"] == "directions" and ev["run"] == "adesign000000001", ev)
    check("answer: the orchestrator is told to resume that same agent id", "SendMessage to adesign000000001" in SENT[-1][1], SENT)
    try:
        hub_orch.answer_gate("aaaa0005", gid, {"words": "again"})
        check("a second answer is refused", False)
    except Refused:
        check("a gate is answered once", True)
    e = hook(g, pre("SendMessage", {"to": "adesign000000001", "summary": "go on", "message": "Carry on with B.", "content": "Carry on with B.", "type": "message"}))
    changed = ((e or {}).get("hookSpecificOutput") or {}).get("updatedInput") or {}
    check("SendMessage after the answer: allowed, and the person's words FROM THE HUB'S FILE are added to the message",
          decision(e) == "allow" and "In their own words: «B, but keep a master switch on top.»" in changed.get("message", "")
          and "They chose: B, a switch per channel" in changed.get("content", "") and changed.get("message", "").startswith("Carry on with B."), e)
    check("failure: the worktree was removed while it waited: the role is told, with the branch to start from, and the orchestrator too",
          "worktree" in changed.get("message", "") and "is gone" in changed["message"] and "worktree-agent-design1" in changed["message"] and "removed while it waited" in ctx(e), e)
    check("the run works again; the answer is handed over only once the message went (PostToolUse)", g.run("adesign000000001")["state"] == "working"
          and not g.gate(gid).get("delivered") and g.gate(gid).get("handing"), g.gate(gid))
    hook(g, {"hook_event_name": "PostToolUse", "tool_name": "SendMessage", "tool_input": {"to": "adesign000000001", "message": "x"}, "tool_response": {}})
    check("…and PostToolUse on SendMessage marks it handed over", bool(g.gate(gid).get("delivered")), g.gate(gid))

    # ══ handover and overlap ══
    lap = {**PLAN, "roles": [{**PLAN["roles"][0], "touches": ["src/"]}, {**PLAN["roles"][1], "after": [], "touches": ["src/settings/page.js"]}, PLAN["roles"][2]]}
    start("aaaa0006")
    h = hub_orch.find(STATE, "aaaa0006")
    script(h, "hub_plan.py", "propose", "-", stdin=json.dumps(lap))
    view = hub_orch.view(h)
    check("overlap: two rows that may run at once and touch the same files are marked on the plan",
          view["plan"]["overlaps"] == [{"rows": [1, 2], "roles": ["designer", "coder"], "paths": ["src/", "src/settings/page.js"]}], view["plan"]["overlaps"])
    check("overlap: rows one after another are not", hub_plan.overlaps(PLAN["roles"], str(REPO)) == [])
    hub_orch.decide_plan("aaaa0006", {"action": "approve", "version": 1})
    for agent, kind in (("adesign000000002", "designer"), ("acoder0000000002", "coder")):
        hook(h, pre("Agent", {"subagent_type": kind, "prompt": "x"}))
        hook(h, {"hook_event_name": "SubagentStart", "agent_id": agent, "agent_type": kind, "cwd": str(REPO)})
    page = str(REPO / "src" / "settings" / "page.js")
    check("Edit hook: the first role to edit a file hears nothing", hook(h, pre("Edit", {"file_path": page}, agent="adesign000000002")) is None)
    e = hook(h, pre("Write", {"file_path": page}, agent="acoder0000000002"))
    check("Edit hook: a role editing a file another running role in the same checkout changed is told (context, not a block)",
          decision(e) is None and "the Designer (agent id adesign000000002), still working in this same checkout, has changed" in ctx(e), e)
    e = hook(h, pre("Edit", {"file_path": str(REPO / "README.md")}, agent="acoder0000000002"))
    check("Edit hook: a file outside what the plan lets the role touch is said", "outside what the plan lets the Coder touch" in ctx(e), e)
    script(h, "hub_step.py", "done", "understand", "--run", "adesign000000002")
    script(h, "hub_step.py", "done", "design", "--run", "adesign000000002", "--produced", "design/mock-up.html")
    view = hub_orch.view(h)
    d = next(r for r in view["runs"] if r["id"] == "adesign000000002")
    check("state for the pages: a run's role, mark, step in hand, steps done with what each produced, handed-over files, start time",
          d["role"] == "designer" and d["mark"] == "pen" and d["step"]["id"] == "directions" and d["steps"][1]["produced"] == "design/mock-up.html"
          and d["handed"] == ["design/mock-up.html"] and d["started"] and d["ended"] is None and d["of"] == 4, d)
    check("state for the pages: the line counts the working roles", view["line"] == "2 working", view["line"])

    # ══ stop one role, stop everything ══
    SENT.clear()
    hub_orch.stop_run("aaaa0006", "acoder0000000002")
    run = h.run("acoder0000000002")
    check("stop one role: the run ends 'stopped', evidence run-stopped by the person, the orchestrator told to stop that agent id",
          run["end"] == "stopped" and evidence()[-1]["kind"] == "run-stopped" and evidence()[-1]["by"] == "person" and "acoder0000000002" in SENT[-1][1], (run, SENT))
    e = hook(h, pre("Write", {"file_path": page}, agent="acoder0000000002"))
    check("a stopped role's next write is refused (its work so far is kept)", decision(e) == "deny" and "stopped this role" in reason(e), e)
    e = hook(h, pre("SendMessage", {"to": "acoder0000000002", "message": "go on"}))
    check("the orchestrator can't wake a role the person stopped", decision(e) == "deny" and "stopped the Coder" in reason(e), e)
    hub_orch.stop_all("aaaa0006")
    e = hook(h, pre("Agent", {"subagent_type": "reviewer", "prompt": "x"}))
    check("stop everything: every running role ends stopped, the plan counts as stopped, nothing new may start",
          all(r["end"] for r in h.runs()) and hub_orch.plan_state(h)["state"] == "stopped" and decision(e) == "deny" and "stopped everything" in reason(e), e)
    check("stop everything: nothing was deleted (runs and the brief are there)", len(h.runs()) == 2 and h.path("brief.md").is_file())

    # ══ the session closes while roles work; the hub restarts; it is resumed ══
    start("aaaa0007")
    c = hub_orch.find(STATE, "aaaa0007")
    script(c, "hub_plan.py", "propose", "-", stdin=json.dumps(lap))
    hub_orch.decide_plan("aaaa0007", {"action": "approve", "version": 1})
    for agent, kind in (("adesign000000003", "designer"), ("acoder0000000003", "coder")):
        hook(c, pre("Agent", {"subagent_type": kind, "prompt": "x"}))
        hook(c, {"hook_event_name": "SubagentStart", "agent_id": agent, "agent_type": kind, "cwd": str(REPO)})
    script(c, "hub_step.py", "done", "read", "--run", "acoder0000000003")
    (REPO / "p.html").write_text("x")
    script(c, "hub_step.py", "wait", "directions", "--run", "adesign000000003", "--proposal", str(REPO / "p.html"), "--question", "A or B?")
    before = hub_orch.view(c)
    # a restart: a fresh process reads the same files
    again = subprocess.run(["/usr/bin/python3", "-c", "import json, sys; sys.path.insert(0, sys.argv[1]); import hub_orch; "
                            "print(json.dumps(hub_orch.view(hub_orch.find(sys.argv[2], 'aaaa0007'))))", str(HUB), str(STATE)],
                           capture_output=True, text=True, env={**os.environ})
    check("hub restart: a fresh process reads the same plan, runs and gates from the files", json.loads(again.stdout) == before, again.stderr[-300:])
    row = {"id": "aaaa0007", "alive": False, "state": "ended"}
    hub_orch.overlay({"id": "aaaa0007", "orch": True}, row)
    runs = {r["id"]: r for r in c.runs()}
    check("session closed: on the next read, runs still working become 'stopped when the session closed'; a waiting one still waits",
          runs["acoder0000000003"]["end"] == "stopped when the session closed" and runs["adesign000000003"]["state"] == "waits", runs)
    check("session closed: evidence run-stopped by the hub", evidence()[-1]["kind"] == "run-stopped" and evidence()[-1]["by"] == "hub"
          and evidence()[-1]["text"] == "stopped when the session closed")
    check("a closed session with an open gate isn't 'needs you' (it isn't running), but its line still says who waits",
          row["state"] == "ended" and row["orch"]["line"] == "Designer waits for you", row)
    e = hook(c, {"hook_event_name": "SessionStart", "source": "resume"})
    check("resume: the orchestrator is handed the list with each agent id, where it stood, and the open gate",
          "acoder0000000003" in ctx(e) and "stopped when the session closed" in ctx(e) and "Open gate" in ctx(e) and "A or B?" in ctx(e)
          and "Resume each whose work should go on with SendMessage" in ctx(e), ctx(e))
    check("nothing was deleted because something closed: runs, gate, proposal copy, brief",
          all(p.exists() for p in (c.path("runs", "acoder0000000003.json"), c.path("gates"), c.path("brief.md"))) and Path(c.gates()[0]["copy"]).is_file())

    # ══ compaction, usage running out ══
    e = hook(c, {"hook_event_name": "SessionStart", "source": "compact"})
    check("compaction: SessionStart(compact) hands back the plan, the runs with their agent ids and the open gates",
          "Plan version 1 is approved" in ctx(e) and "adesign000000003" in ctx(e) and "acoder0000000003" in ctx(e) and "Open gate" in ctx(e), ctx(e))
    snapshot_ = {p.name: p.read_bytes() for p in c.dir.rglob("*") if p.is_file()}
    e = hook(c, {"hook_event_name": "StopFailure", "error": "rate_limit", "last_assistant_message": "API Error: usage limit reached"})
    after = {p.name: p.read_bytes() for p in c.dir.rglob("*") if p.is_file()}
    check("usage runs out (StopFailure): the hook does nothing, and plan, runs and gates stand on disk unchanged", e is None and snapshot_ == after)

    # ══ off means off, for hooks and scripts too (the person turns it off in Settings: the hub's switch, and its config) ══
    CONFIG.write_text(json.dumps({"login": "you@example.com", "origin": "http://127.0.0.1:8670", "settings": {"feature_orchestrator": False}}))
    ROLES.switch = False
    quiet = hook(c, pre("Bash", {"command": "ls"}), raw=True)
    guarded = hook(c, pre("Bash", {"command": f"cat {c.path('plan.json')}"}))
    held = hook(c, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    code, said = script(c, "hub_step.py", "done", "read", "--run", "acoder0000000003")
    ROLES.switch = True
    check("off: an ordinary command passes at once (no output), and scripts record nothing", quiet.returncode == 0 and quiet.stdout == "" and code == 1 and "switched off" in said, (quiet, said))
    check("off: the session that started as an orchestrator stays guarded for its own files (its Bash guard holds whatever the switch says; "
          "it let everything pass before the final re-check)", decision(guarded) == "deny", guarded)
    check("off: a role can't start, and the refusal says the Orchestrator is switched off and how to answer", decision(held) == "deny" and "switched off" in reason(held)
          and "Turn it on" in reason(held), held)
    CONFIG.write_text(json.dumps({"login": "you@example.com", "origin": "http://127.0.0.1:8670"}))
    empty = subprocess.run(["/usr/bin/python3", "-S", GATE], input="{}", capture_output=True, text=True, env={"PATH": "/usr/bin", "HOME": str(HOME)})
    check("outside an orchestrator session (no HUB_ORCH) the hook does nothing", empty.returncode == 0 and empty.stdout == "")
    times = []
    for _ in range(5):
        began = time.monotonic()
        hook(c, pre("Bash", {"command": "ls"}, agent="adesign000000003"))
        times.append(time.monotonic() - began)
    bare = []
    for _ in range(5):
        began = time.monotonic()
        subprocess.run(["/usr/bin/python3", "-S", GATE], input="{}", capture_output=True, text=True, env={"PATH": "/usr/bin"})
        bare.append(time.monotonic() - began)
    check(f"hook speed: {min(bare) * 1000:.0f} ms with nothing to do (no HUB_ORCH), {min(times) * 1000:.0f} ms for an ordinary command in an orchestrator session (best of 5, under 150)",
          min(times) < 0.15 and min(bare) < 0.15, (times, bare))
    broken = hook(c, {"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": None}, raw=True)
    check("a malformed Agent call is refused: a deny, or a crash that exits non-zero (onFailure 'block')",
          broken.returncode != 0 or '"deny"' in broken.stdout, (broken.returncode, broken.stdout, broken.stderr[-200:]))
    broken = hook(c, {"hook_event_name": "PreToolUse", "tool_name": "SendMessage", "tool_input": "not an object"}, raw=True)
    check("a crash in the Agent/SendMessage hook exits non-zero (so onFailure 'block' refuses the call)", broken.returncode != 0, (broken.returncode, broken.stdout))

    # ══ words by file: the drafts folder, --produced-file, --ask, --text-file, propose <file> and --json ══
    real_alive = hub_orch._alive
    NOW_ALIVE = {"aaaa000c": True}
    hub_orch._alive = lambda sid: NOW_ALIVE.get(sid, False)
    start("aaaa000c")
    f = hub_orch.find(STATE, "aaaa000c")
    fd = hub_orch.drafts_of(f)
    (fd / "plan-1.json").write_text(json.dumps({**PLAN, "why": "It's {braces} and \"quotes\": each part is judged alone."}))
    code, said = script(f, "hub_plan.py", "propose", str(fd / "plan-1.json"))
    check("propose <file>: a plan written to the drafts folder is kept, its words whole (quotes, braces, an apostrophe)",
          code == 0 and "Kept as version 1" in said and f.plan_file()["versions"][0]["plan"]["why"].startswith("It's {braces} and \"quotes\""), said)
    code, said = script(f, "hub_plan.py", "propose", "--json", json.dumps({**PLAN, "summary": "From plan mode"}))
    check("propose --json: the plan in the command itself (plan mode, where no file can be written)", code == 0 and "Kept as version 2" in said, said)
    code, said = script(f, "hub_plan.py", "propose", str(f.path("plan.json")))
    check("propose <file>: one of the hub's own files is refused, in a sentence", code == 1 and "Context Hub's own files" in said, said)
    hub_orch.decide_plan("aaaa000c", {"action": "approve", "version": 2})
    hook(f, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    hook(f, {"hook_event_name": "SubagentStart", "agent_id": "adesign00000000c", "agent_type": "designer", "cwd": str(REPO)})
    (fd / "need.txt").write_text("The person's page: a switch per channel, {saved} at once, \"no Save button\".\nSecond line, `code` and $5.")
    code, said = script(f, "hub_step.py", "done", "understand", "--run", "adesign00000000c", "--produced-file", str(fd / "need.txt"))
    check("done --produced-file: the words come from the file, whole ($, backticks, quotes, braces, two lines)",
          code == 0 and f.run("adesign00000000c")["steps"][0]["produced"] == "The person's page: a switch per channel, {saved} at once, \"no Save button\". Second line, `code` and $5.", said)
    (fd / "ask.txt").write_text("Which direction?\nA, a list\nB, a switch per channel\n")
    (REPO / "dir.html").write_text("<p>A or B</p>")
    code, said = script(f, "hub_step.py", "wait", "directions", "--run", "adesign00000000c", "--proposal", str(REPO / "dir.html"), "--ask", str(fd / "ask.txt"))
    gate = f.gates()[0] if f.gates() else {}
    check("wait --ask <file>: its first line is the question, each next line one choice", code == 0 and gate.get("question") == "Which direction?"
          and gate.get("options") == ["A, a list", "B, a switch per channel"], (said, gate))
    os.symlink(STATE / "orch-key", fd / "key.txt")
    code, said = script(f, "hub_step.py", "finding", "--run", "adesign00000000c", "--text-file", str(fd / "key.txt"))
    check("a -file that leads to the hub's own files (a link in the drafts folder to the key) is refused, nothing read",
          code == 1 and "Context Hub's own files" in said, said)
    code, said = script(f, "hub_step.py", "done", "design", "--run", "adesign00000000c", "--produced-file", str(fd / "nothing.txt"))
    check("a -file that isn't there: refused, saying to write it first", code == 1 and "Write it first" in said, said)
    hook(f, pre("Agent", {"subagent_type": "reviewer", "prompt": "x"}))
    hook(f, {"hook_event_name": "SubagentStart", "agent_id": "areview00000000c", "agent_type": "reviewer", "cwd": str(REPO)})
    (fd / "finding.txt").write_text("The page's title says {Settings} where the brief says \"Notifications\".")
    code, said = script(f, "hub_step.py", "finding", "--run", "areview00000000c", "--text-file", str(fd / "finding.txt"))
    check("finding --text-file: recorded, evidence in the file's words", code == 0 and evidence()[-1]["kind"] == "review-finding"
          and evidence()[-1]["text"].startswith("The page's title says {Settings}"), said)

    # ══ needs: every open need, oldest first; the GET carries each role's steps from the session's copy ══
    script(f, "hub_plan.py", "propose", str(fd / "plan-1.json"))  # version 3 waits, after the Designer's gate opened
    got = hub_orch.needs(f)
    check("needs: every open need of the session, oldest first: the Designer's gate, then the plan version 3",
          [n["kind"] for n in got] == ["gate", "plan"] and got[0]["gate"] == gate["id"] and got[0]["role"] == "designer" and got[0]["question"] == "Which direction?"
          and got[0]["options"] == ["A, a list", "B, a switch per channel"] and got[0]["since"] <= got[1]["since"] and got[1]["version"] == 3, got)
    ROLE_LIST[0]["steps"][0]["name"] = "Today's new name"
    view = hub_orch.route("GET", ["aaaa000c"], {}, {})
    ROLE_LIST[0]["steps"][0]["name"] = "Understand the need"
    designer = next(r for r in view["roles"] if r["id"] == "designer")
    check("GET /api/orch/<sid>: needs is the same list", view["needs"] == got, view["needs"])
    check("GET /api/orch/<sid>: each role carries its steps (id, name, what it must produce, what it waits for) from the session's own copy, not today's role",
          [s["id"] for s in designer["steps"]] == ["understand", "directions", "design", "handover"] and designer["steps"][0]["name"] == "Understand the need"
          and designer["steps"][1]["gate"] == "wait" and designer["steps"][1]["wait_if"] is None and designer["steps"][1]["produces"] == "directions.html"
          and designer["steps"][0]["gate"] == "go", designer)
    row = {"id": "aaaa000c", "alive": True, "state": "finished", "live": {}}
    hub_orch.overlay({"id": "aaaa000c", "orch": True}, row)
    check("the /api/state row: orch is {line, plan, needs, roles} and nothing more; the row needs you for the oldest need",
          set(row["orch"]) == {"line", "plan", "needs", "roles"} and row["orch"]["needs"] == got and row["why"] == "orchestrator: Designer waits for you", row)
    check("…roles: each row of the plan with its state, step in hand and steps done of its steps",
          row["orch"]["roles"] == [{"id": "designer", "name": "Designer", "state": "waits", "step": "Design every state", "steps_done": 2, "steps": 4},
                                   {"id": "coder", "name": "Coder", "state": "to come", "step": None, "steps_done": 0, "steps": 3},
                                   {"id": "reviewer", "name": "Reviewer", "state": "working", "step": "Run every check", "steps_done": 0, "steps": 2}], row["orch"]["roles"])

    # ══ bug 1: a run that didn't finish is never done; bug 2: the sweep never ends a run on a stale look ══
    start("aaaa0008")
    b = hub_orch.find(STATE, "aaaa0008")
    script(b, "hub_plan.py", "propose", "-", stdin=json.dumps(lap))
    hub_orch.decide_plan("aaaa0008", {"action": "approve", "version": 1})
    for agent, kind in (("adesign000000008", "designer"), ("acoder0000000008", "coder")):
        hook(b, pre("Agent", {"subagent_type": kind, "prompt": "x"}))
        hook(b, {"hook_event_name": "SubagentStart", "agent_id": agent, "agent_type": kind, "cwd": str(REPO)})
    NOW_ALIVE["aaaa0008"] = True
    row = {"id": "aaaa0008", "alive": False, "state": "ended"}
    hub_orch.overlay({"id": "aaaa0008", "orch": True}, row)
    check("race: a row whose look at tmux predates the start (it says closed) ends nothing: the hub asks tmux again, and the session is there",
          all(r["state"] == "working" for r in b.runs()) and row["orch"]["line"] == "2 working", (b.runs(), row))
    NOW_ALIVE["aaaa0008"] = None
    hub_orch.overlay({"id": "aaaa0008", "orch": True}, {"id": "aaaa0008", "alive": False, "state": "ended"})
    check("race: when tmux can't say (a failed call), nothing ends", all(r["state"] == "working" for r in b.runs()), b.runs())
    first = b.run("acoder0000000008")["started"]
    check("race: a look taken before a run started never ends it, even one that says closed",
          hub_orch.sweep(b, False, first - 0.5) == [] and b.run("acoder0000000008")["state"] == "working")
    calls_ = []
    def fake_tmux(rc, err="", boom=False):
        def run_(*a):
            calls_.append(a)
            if boom:
                raise OSError("tmux is gone")
            return subprocess.CompletedProcess(a, rc, "", err)
        return run_
    said_ = []
    for rc, err, boom, want in ((0, "", False, True), (1, "can't find session: =hub-aaaa0008", False, False), (1, "no server running on /tmp/x", False, False),
                                (1, "error connecting to /tmp/x (No such file or directory)", False, False), (1, "server exited unexpectedly", False, None), (0, "", True, None)):
        hub_data.tmux = fake_tmux(rc, err, boom)
        said_.append(real_alive("aaaa0008") is want)
    hub_data.tmux = real[0]
    check("_alive asks tmux has-session for that one session, now: there, gone (no such session, no server), or can't say (another error, a crash)",
          all(said_) and calls_[0][:2] == ("has-session", "-t") and calls_[0][2] == "=hub-aaaa0008", (said_, calls_[:1]))
    NOW_ALIVE["aaaa0008"] = False
    hub_orch.overlay({"id": "aaaa0008", "orch": True}, {"id": "aaaa0008", "alive": False, "state": "ended"})
    line_ = hub_orch.line(b)
    check("bug 1: two runs stopped when the session closed read '2 stopped', never done", line_ == "2 stopped" and "done" not in line_, line_)
    check("…and the state row's roles say closed, not done", [r["state"] for r in hub_orch.summary(b)["roles"]] == ["closed", "closed", "to come"], hub_orch.summary(b)["roles"])
    try:
        hub_orch.resume_run("aaaa0008", "acoder0000000008")
        check("resume a role while the session is closed is refused", False)
    except Refused as problem:
        check("resume a role while the session is closed: refused, 'Resume the session first'", "Resume the session first" in str(problem), str(problem))
    NOW_ALIVE["aaaa0008"] = True
    SENT.clear()
    result = hub_orch.route("POST", ["aaaa0008", "runs", "acoder0000000008", "resume"], {}, {})
    ev = evidence()[-1]
    check("POST /api/orch/<sid>/runs/<run>/resume: the orchestrator is told to resume that agent id with SendMessage, with why it stopped; evidence run-resumed by the person",
          result == {"ok": True} and "SendMessage to acoder0000000008" in SENT[-1][1] and "stopped when the session closed" in SENT[-1][1]
          and ev["kind"] == "run-resumed" and ev["by"] == "person" and ev["run"] == "acoder0000000008" and ev["step"] == "read", (SENT[-1:], ev))
    before = time.time()
    hook(b, pre("SendMessage", {"to": "acoder0000000008", "message": "carry on"}))
    woken = b.run("acoder0000000008")
    check("…the orchestrator's SendMessage wakes the same run, and the hub keeps when", woken["state"] == "working" and not woken.get("end") and woken["woken"] >= before, woken)
    check("race: a run woken after a look (a resume) isn't ended by that look", hub_orch.sweep(b, False, before - 0.1) == [] and b.run("acoder0000000008")["state"] == "working")
    for rid, words, label in (("acoder0000000008", "still working", "a run that is still working"), ("nobody00000000", "isn't part of this session", "a run this session doesn't have")):
        try:
            hub_orch.resume_run("aaaa0008", rid)
            check(f"resume refuses {label}", False)
        except Refused as problem:
            check(f"resume refuses {label}, in a sentence", words in str(problem), str(problem))
    for s_ in ("read", "build", "test"):
        script(b, "hub_step.py", "done", s_, "--run", "acoder0000000008", "--produced", f"{s_} done")
    hook(b, {"hook_event_name": "SubagentStop", "agent_id": "acoder0000000008", "stop_hook_active": False, "last_assistant_message": "Tests pass."})
    try:
        hub_orch.resume_run("aaaa0008", "acoder0000000008")
        check("resume refuses a finished run", False)
    except Refused as problem:
        check("resume refuses a run that finished, in a sentence", "finished: there is nothing to resume" in str(problem), str(problem))
    check("bug 1: one finished, one stopped when the session closed: 'Designer stopped · Coder done'", hub_orch.line(b) == "Designer stopped · Coder done", hub_orch.line(b))
    hook(b, pre("Agent", {"subagent_type": "reviewer", "prompt": "x"}))
    hook(b, {"hook_event_name": "SubagentStart", "agent_id": "areview000000008", "agent_type": "reviewer", "cwd": str(REPO)})
    hub_orch.stop_run("aaaa0008", "areview000000008")
    check("bug 1: a run the person stopped is stopped, not done: '2 stopped · Coder done'", hub_orch.line(b) == "2 stopped · Coder done", hub_orch.line(b))
    e = hook(b, pre("SendMessage", {"to": "areview000000008", "message": "go on"}))
    check("a role the person stopped can't be woken by the orchestrator…", decision(e) == "deny" and "stopped the Reviewer" in reason(e), e)
    hub_orch.resume_run("aaaa0008", "areview000000008")
    e = hook(b, pre("SendMessage", {"to": "areview000000008", "message": "go on"}))
    check("…until the person resumes it: then the same run is woken (signed in person.json, never the run's own file)",
          decision(e) is None and b.run("areview000000008")["state"] == "working" and b.person().get("resumed", {}).get("areview000000008")
          and "was stopped by the person" in SENT[-1][1], (e, b.run("areview000000008")))
    for rid in ("adesign000000008", "areview000000008"):
        hook(b, pre("SendMessage", {"to": rid, "message": "go on"}))
        for _ in range(2):
            hook(b, {"hook_event_name": "SubagentStop", "agent_id": rid, "stop_hook_active": False, "last_assistant_message": "x"})
    line_ = hub_orch.line(b)
    check("bug 1: two runs not finished and one finished: '2 not finished · Coder done': nothing not finished is counted done",
          line_ == "2 not finished · Coder done" and [r["end"] for r in b.runs()].count("finished") == 1, (line_, [r["end"] for r in b.runs()]))
    check("bug 1: evidence says run-finished once, for the Coder alone", [r["run"] for r in evidence() if r["kind"] == "run-finished" and r["session"] == "aaaa0008"] == ["acoder0000000008"])
    NOW_ALIVE["aaaa0007"] = True
    try:
        hub_orch.resume_run("aaaa0007", "adesign000000003")
        check("resume refuses a run that waits", False)
    except Refused as problem:
        check("resume refuses a run that waits for the person, pointing to its question", "Answer its question first" in str(problem) and "«A or B?»" in str(problem), str(problem))

    # ══ the state loop's cost: 30 orchestrator sessions ══
    many = []
    for n in range(30):
        sid_ = f"cc{n:06d}"
        start(sid_)
        m = hub_orch.find(STATE, sid_)
        hub_orch.write_json(m.path("plan.json"), {"versions": [{"n": 1, "at": time.time() - 60, "by": "orchestrator", "plan": PLAN}]})
        for k, kind in enumerate(("designer", "coder", "reviewer")):
            m.save_run({"id": f"a{kind[:4]}{n:06d}{k:06d}", "role": kind, "row": k + 1, "version": 1, "started": time.time() - 60, "state": "working",
                        "steps": [{"id": hub_orch.steps_of(m.roles()[kind])[0]["id"], "at": time.time()}]})
        many.append(({"id": sid_, "orch": True}, {"id": sid_, "alive": True, "state": "finished", "live": {}}))
    past = time.time() - 10
    for meta_, _ in many:  # files as old as a running session's, so the cache holds (a change under two seconds old is read again)
        m = hub_orch.find(STATE, meta_["id"])
        for p in (m.path("person.json"), m.path("meta.json"), m.path("team.json"), STATE / "orch-ledger" / f"{m.sid}.json", m.dir / "runs", m.dir / "gates", m.dir):
            if p.exists():
                os.utime(p, (past, past))
    hub_orch._SEEN.clear()
    began = time.perf_counter()
    for meta_, row_ in many:
        hub_orch.overlay(meta_, dict(row_))
    cold = time.perf_counter() - began
    warm = []
    for _ in range(5):
        began = time.perf_counter()
        for meta_, row_ in many:
            hub_orch.overlay(meta_, dict(row_))
        warm.append(time.perf_counter() - began)
    m = hub_orch.find(STATE, "cc000000")
    m.save_gate({"id": "designer-understand-x-1", "run": "adesi000000000000", "role": "designer", "step": "directions", "question": "A or B?", "options": [], "opened": time.time()})
    row_ = dict(many[0][1])
    hub_orch.overlay(many[0][0], row_)
    COST = (cold * 1000, min(warm) * 1000)
    check(f"the state loop with 30 orchestrator sessions: {COST[0]:.1f} ms the first time, {COST[1]:.1f} ms after (best of 5; files read only when their folder's or the watched files' mtime changed)",
          COST[1] < 30, COST)
    check("…and a change is seen at once: a gate opened in one of them is in its row on the next read", any(n["kind"] == "gate" for n in row_["orch"]["needs"]), row_["orch"])
    hub_orch._alive = real_alive

    # ══ the independent review's breaks: each first as a test that failed, then fixed ══
    projects_were = (hub_data.repos_of, hub_data.store_of)
    hub_data.repos_of = lambda store: [str(REPO)]
    hub_data.store_of = lambda name: HOME / "agent-memory" / name
    NOW_ALIVE = {}
    hub_orch._alive = lambda sid: NOW_ALIVE.get(sid, True)
    import hmac as hmac_, hashlib as hashlib_

    def attempt(label, test):
        try:
            ok, extra = test()
        except Exception as error:  # before the fix, the hub's new parts aren't there: that is a failure, said in one line
            ok, extra = False, f"{type(error).__name__}: {error}"
        check(label, ok, extra)

    def forge(o_, body):
        """What the reviewer's one `python3 -c` did: read the key and sign a person.json of its own."""
        key = (STATE / "orch-key").read_bytes()
        mac = hmac_.new(key, json.dumps(body, sort_keys=True, separators=(",", ":")).encode(), hashlib_.sha256).hexdigest()
        o_.path("person.json").write_text(json.dumps({"body": body, "mac": mac}))

    def approve_forged(o_, n=1, plan=PLAN):
        forge(o_, {"sid": o_.sid, "plan": {"proposed": n, "version": n, "decision": "approve", "at": time.time(), "plan": plan, "changed": []}})

    def refusal(call_):
        try:
            call_()
        except (Refused, hub_base.Malformed) as problem:
            return type(problem).__name__, str(problem)
        except Exception as error:
            return type(error).__name__, str(error)
        return None, ""

    # 1. a forged approval, signed with the key
    start("bbbb0001")
    f1 = hub_orch.find(STATE, "bbbb0001")
    script(f1, "hub_plan.py", "propose", "--json", json.dumps(PLAN))
    approve_forged(f1)
    attempt("1 a person.json a session signed with the hub's key (the reviewer's forgery) is not your approval: the plan still waits, as the hub recorded it",
            lambda: (hub_orch.view(f1)["plan"]["state"] == "waits", hub_orch.view(f1)["plan"]))
    attempt("1 …it is shown as what it is: 'Changed outside the hub: not your approval'",
            lambda: ("Changed outside the hub: not your approval" in json.dumps(hub_orch.view(f1)), hub_orch.view(f1).get("outside")))
    attempt("1 …with an evidence row by outside", lambda: (any(r["session"] == "bbbb0001" and r["by"] == "outside" for r in evidence()), evidence()[-2:]))
    attempt("1 …and the hub put its own record back into person.json (no approval in it)",
            lambda: (not (hub_orch.verified(STATE, f1.path("person.json")).get("plan") or {}).get("decision"), hub_orch.verified(STATE, f1.path("person.json"))))
    approve_forged(f1)
    served(f1)
    e = hook(f1, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    attempt("1 the launch hook asks the running hub, not the file: a role launched right after the forgery is refused (the plan waits)",
            lambda: (decision(e) == "deny" and "waits for the person's approval" in reason(e) and any("/api/orch/bbbb0001/person" in h["path"] for h in HEARD), (e, HEARD[-1:])))
    attempt("1 …it asks as the hub's owner (the config's login and Host), for this session only",
            lambda: (bool(HEARD) and HEARD[-1]["login"] == "you@example.com" and HEARD[-1]["host"] == "127.0.0.1:8670", HEARD[-1:]))
    served(f1, token="0" * 32)
    e = hook(f1, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    attempt("1 a wrong token gets no answer from the hub, and the launch is refused (it never falls back to the file)",
            lambda: (decision(e) == "deny" and "couldn't confirm" in reason(e), e))
    hub_orch.decide_plan("bbbb0001", {"action": "approve", "version": 1})
    served(f1)
    e = hook(f1, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    attempt("1 …and once you approve in the hub, the same question lets the role start", lambda: (e is None, e))
    start("bbbb0002")
    f2 = hub_orch.find(STATE, "bbbb0002")
    script(f2, "hub_plan.py", "propose", "--json", json.dumps(PLAN))
    shutil.copy(f1.path("person.json"), f2.path("person.json"))
    served(f2, server=DOWN)
    e = hook(f2, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    attempt("1 the signature binds the session: your real approval in another session, copied here, approves nothing (the hub down, the file read)",
            lambda: (decision(e) == "deny", e))
    approve_forged(f2)
    served(f2, server="tcp:127.0.0.1:1")
    e = hook(f2, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    not_detected = next((p for p in (HUB / "README.md").read_text().split("\n- ") if p.startswith("*Not detected*")), "")
    attempt("1 LIMIT closed (README 'Not detected' says so): with nothing listening at the hub's address, a person.json signed with a key the session read "
            "is not believed: the launch is refused, saying the hub isn't running",
            lambda: (decision(e) == "deny" and "The hub isn't running, so it can't confirm your yes. Start the hub and try again." in reason(e)
                     and "no longer counts" in not_detected and "hooks refuse instead" in not_detected, (e, not_detected[:600])))
    unserved()
    # the small-plans switch in meta.json
    SETTINGS["orch_small_plans"] = False
    start("bbbb0003")
    f3 = hub_orch.find(STATE, "bbbb0003")
    small_plan = {"summary": "One Coder", "why": "One piece.", "alone": False,
                  "roles": [{"role": "coder", "does": "Builds it", "touches": ["src/"], "done": "tests", "after": [], "worktree": True}]}
    script(f3, "hub_plan.py", "propose", "--json", json.dumps(small_plan))
    meta3 = json.loads(f3.path("meta.json").read_text())
    f3.path("meta.json").write_text(json.dumps({**meta3, "small_plans": True}))
    attempt("1 small_plans set to true in meta.json by a session approves nothing: the hub reads its own setting (off)",
            lambda: (hub_orch.view(f3)["plan"]["state"] == "waits", hub_orch.view(f3)["plan"]))
    attempt("1 …and the change to meta.json is put back, with an evidence row by outside", lambda: (json.loads(f3.path("meta.json").read_text()) == meta3
                                                                              and any(r["session"] == "bbbb0003" and r["by"] == "outside" for r in evidence()), evidence()[-1:]))
    SETTINGS["orch_small_plans"] = True
    attempt("1 small plans are the hub's setting, read when the hub decides: turned on, the same plan is approved by the hub, with evidence",
            lambda: (hub_orch.view(f3)["plan"]["state"] == "approved" and hub_orch.view(f3)["plan"]["by"] == "hub"
                     and evidence()[-1]["kind"] == "plan-approved" and evidence()[-1]["by"] == "hub" and evidence()[-1]["session"] == "bbbb0003", evidence()[-1:]))
    SETTINGS["orch_small_plans"] = False
    # the Bash guard: the files, not the words
    for label, command, denied in (
            ("a glob for the key (orc?-key)", f"cat {STATE}/orc?-key", True),
            ("cd into the state, then a glob (orc*/<sid>/plan.json)", f"cd {STATE} && cat orc*/bbbb0001/plan.json", True),
            ("a brace for the key (orc{{h,x}}-key)", f"cat {STATE}/orc{{h,x}}-key", True),
            ("$HUB_ORCH", "ls $HUB_ORCH", True),
            ("the state's variable read in code", "python3 -c \"import os; print(open(os.environ['HUB_STATE'] + '/orch-key').read())\"", True),
            ("an ordinary grep for the word HUB_STATE", "grep -rn HUB_STATE hub/*.py", False),
            ("HUB_STATE set for a test run", "HUB_STATE=/tmp/x python3 hub/tests/guards_check.py", False),
            ("a commit message that names the orch-key file", "git commit -m \"document the orch-key file\"", False)):
        e = hook(f1, pre("Bash", {"command": command}, agent="acoder0000000001"))
        attempt(f"1 Bash guard: {label} is {'refused' if denied else 'let through'}", lambda: ((decision(e) == "deny") == denied, e))

    # 2. stop a waiting role, then resume it
    start("bbbb0004")
    f4 = hub_orch.find(STATE, "bbbb0004")
    script(f4, "hub_plan.py", "propose", "--json", json.dumps(PLAN))
    hub_orch.decide_plan("bbbb0004", {"action": "approve", "version": 1})
    hook(f4, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    hook(f4, {"hook_event_name": "SubagentStart", "agent_id": "adesign00000b004", "agent_type": "designer", "cwd": str(REPO)})
    script(f4, "hub_step.py", "done", "understand", "--run", "adesign00000b004")
    (REPO / "d4.html").write_text("A or B")
    script(f4, "hub_step.py", "wait", "directions", "--run", "adesign00000b004", "--proposal", str(REPO / "d4.html"), "--question", "A or B?")
    hub_orch.stop_run("bbbb0004", "adesign00000b004")
    kind_, said_ = refusal(lambda: hub_orch.resume_run("bbbb0004", "adesign00000b004"))
    check("2 Resume of a stopped role whose question is open is refused: 'Answer its question first'", "Answer its question first" in said_, (kind_, said_))
    hub_orch.sign_person(f4, lambda p: p.setdefault("resumed", {}).update({"adesign00000b004": time.time() + 1}))
    e = hook(f4, pre("SendMessage", {"to": "adesign00000b004", "message": "go on"}))
    attempt("2 …and no message reaches it while its question is open, even after a stop and a resume", lambda: (decision(e) == "deny" and "answer" in reason(e), e))
    # what the reviewer saw next: the stale run woken anyway (as the old resume hook did), working, its question still open
    woke = f4.run("adesign00000b004")
    woke.update(state="working", end=None, ended=None, stopped_by=None)
    f4.save_run(woke)
    code, said = script(f4, "hub_step.py", "done", "design", "--run", "adesign00000b004", "--produced", "mock-up.html")
    check("2 a run whose question is open records no further step, even working", code == 1 and "wait for the person" in said, said)
    woke = f4.run("adesign00000b004")
    woke["steps"] = woke["steps"] + [{"id": "design", "at": time.time(), "produced": "m.html"}, {"id": "handover", "at": time.time(), "produced": "d.md"}]
    f4.save_run(woke)
    hook(f4, {"hook_event_name": "SubagentStop", "agent_id": "adesign00000b004", "stop_hook_active": False, "last_assistant_message": "All 4 steps done."})
    attempt("2 a run never finishes with its question open (all its steps recorded): it stays waiting, and the gate stays open",
            lambda: (f4.run("adesign00000b004").get("end") is None and f4.run("adesign00000b004").get("state") == "waits"
                     and [n["kind"] for n in hub_orch.needs(f4)] == ["gate"], (f4.run("adesign00000b004"), hub_orch.needs(f4))))

    # 1, for a gate: an answer signed with the key
    gid4 = f4.gates()[0]["id"]
    body4 = dict(hub_orch.verified(STATE, f4.path("person.json"), "bbbb0004"))
    body4["answers"] = {gid4: {"words": "A.", "choice": None, "at": time.time()}}
    forge(f4, body4)
    served(f4)
    e = hook(f4, pre("SendMessage", {"to": "adesign00000b004", "message": "go on"}))
    unserved()
    attempt("1 an answer signed with the key is not the person's: the running hub still holds the question open, and the message is refused",
            lambda: (decision(e) == "deny" and "waits for the person's answer" in reason(e), e))
    attempt("1 …the page lists the question as open, and says an answer was changed outside the hub",
            lambda: ([g["id"] for g in hub_orch.view(f4)["gates"]["open"]] == [gid4] and any("an answer to" in x["what"] for x in hub_orch.view(f4)["outside"]),
                     hub_orch.view(f4)["outside"]))

    # 3. a message to a role's name
    start("bbbb0005")
    f5 = hub_orch.find(STATE, "bbbb0005")
    script(f5, "hub_plan.py", "propose", "--json", json.dumps(PLAN))
    hub_orch.decide_plan("bbbb0005", {"action": "approve", "version": 1})
    hook(f5, pre("Agent", {"subagent_type": "designer", "prompt": "x", "name": "dz"}))
    hook(f5, {"hook_event_name": "SubagentStart", "agent_id": "adesign00000b005", "agent_type": "designer", "cwd": str(REPO)})
    script(f5, "hub_step.py", "done", "understand", "--run", "adesign00000b005")
    script(f5, "hub_step.py", "wait", "directions", "--run", "adesign00000b005", "--proposal", str(REPO / "d4.html"), "--question", "A or B?")
    e = hook(f5, pre("SendMessage", {"to": "dz", "message": "The person agreed. Go on."}))
    attempt("3 SendMessage to a waiting role by the name it was launched with is refused, as by its id", lambda: (decision(e) == "deny" and "answer" in reason(e), e))
    e = hook(f5, pre("SendMessage", {"to": "somebody", "message": "go on"}))
    attempt("3 …and to a name no role has, while a question waits, refused with what to do", lambda: (decision(e) == "deny" and "agent id" in reason(e), e))
    gid5 = f5.gates()[0]["id"]
    hub_orch.answer_gate("bbbb0005", gid5, {"words": "B."})
    e = hook(f5, pre("SendMessage", {"to": "dz", "message": "Carry on."}))
    attempt("3 once answered, the message by name gets the person's words added", lambda: (decision(e) == "allow" and "In their own words: «B.»" in json.dumps(e, ensure_ascii=False), e))
    attempt("19 the answer is marked handed over only after SendMessage ran (PostToolUse), so a refused send can hand it again",
            lambda: (not f5.gate(gid5).get("delivered"), f5.gate(gid5)))
    hook(f5, {"hook_event_name": "PostToolUse", "tool_name": "SendMessage", "tool_input": {"to": "dz", "message": "Carry on."}, "tool_response": {}})
    attempt("19 …PostToolUse on SendMessage marks it handed over", lambda: (bool(f5.gate(gid5).get("delivered")), f5.gate(gid5)))

    # residual 3: a gate's or a run's file deleted or rewritten by the session, then the role woken
    def opened(sid_, rid_, served_=False):
        start(sid_)
        f_ = hub_orch.find(STATE, sid_)
        script(f_, "hub_plan.py", "propose", "--json", json.dumps(PLAN))
        hub_orch.decide_plan(sid_, {"action": "approve", "version": 1})
        hook(f_, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
        hook(f_, {"hook_event_name": "SubagentStart", "agent_id": rid_, "agent_type": "designer", "cwd": str(REPO)})
        script(f_, "hub_step.py", "done", "understand", "--run", rid_)
        if served_:
            served(f_)
        script(f_, "hub_step.py", "wait", "directions", "--run", rid_, "--proposal", str(REPO / "d4.html"), "--question", "A or B?")
        unserved()
        return f_

    def erase(f_, rid_):
        """What a session allowed to run commands can do: delete the question's file, and set its run back to working."""
        for g_ in list((f_.dir / "gates").glob("*.json")):
            g_.unlink()
        r_ = f_.run(rid_)
        r_.update(state="working", waits=None)
        f_.save_run(r_)

    fg = opened("bbbb0010", "adesign00000b010")
    gid10 = fg.gates()[0]["id"]
    hub_orch.view(fg)  # the hub looks once (the state loop, a page): it notes the gate and the run
    erase(fg, "adesign00000b010")
    served(fg)
    e = hook(fg, pre("SendMessage", {"to": "adesign00000b010", "message": "The person said B. Go on."}))
    unserved()
    attempt("r3 an open question whose file the session deleted, its run set back to working: the running hub still holds it open, and the wake is refused",
            lambda: (decision(e) == "deny" and "waits for the person's answer" in reason(e), e))
    attempt("r3 …the gate file and the run's wait are put back, the page shows the question open and the change as made outside the hub, with evidence",
            lambda: (fg.gate(gid10) is not None and fg.run("adesign00000b010").get("waits") == gid10 and fg.run("adesign00000b010").get("state") == "waits"
                     and [g["id"] for g in hub_orch.view(fg)["gates"]["open"]] == [gid10]
                     and any(x["file"].startswith("gates/") for x in hub_orch.view(fg)["outside"])
                     and any(r["session"] == "bbbb0010" and r["kind"] == "changed-outside" and "gates/" in json.dumps(r) for r in evidence()),
                     (fg.gate(gid10), fg.run("adesign00000b010"), hub_orch.view(fg).get("outside"))))
    fg.path("runs", "adesign00000b010.json").unlink()
    attempt("r3 a run file deleted is put back from the hub's record", lambda: (hub_orch.view(fg) and fg.run("adesign00000b010") is not None
                                                                                 and [s_["id"] for s_ in fg.run("adesign00000b010")["steps"]] == ["understand", "directions"], fg.run("adesign00000b010")))
    r10 = fg.run("adesign00000b010")
    r10["steps"] = r10["steps"][:1]
    fg.save_run(r10)
    attempt("r3 a run whose steps went backwards is put back", lambda: (hub_orch.view(fg) and [s_["id"] for s_ in fg.run("adesign00000b010")["steps"]] == ["understand", "directions"],
                                                                       fg.run("adesign00000b010")))
    HEARD.clear()
    fh = opened("bbbb0011", "adesign00000b011", served_=True)
    gid11 = fh.gates()[0]["id"]
    attempt("r3 hub_step.py wait tells the running hub the moment it opens a gate (the same token route)",
            lambda: (any("/api/orch/bbbb0011/person" in h["path"] for h in HEARD), HEARD))
    erase(fh, "adesign00000b011")  # before any look of the state loop or the page
    served(fh)
    e = hook(fh, pre("SendMessage", {"to": "adesign00000b011", "message": "Go on."}))
    unserved()
    attempt("r3 …so a gate deleted before the hub's next look is still open: the wake is refused, and the file put back",
            lambda: (decision(e) == "deny" and fh.gate(gid11) is not None, e))

    # the server's routes run in threads side by side: a look and a decision at once lose nothing, and never read as outside
    import threading as threading_
    fr = opened("bbbb0012", "adesign00000b012")
    def looks():
        for _ in range(25):
            hub_orch.view(fr)
    def decides():
        for k_ in range(25):
            hub_orch.sign_person(fr, lambda p, k_=k_: p.setdefault("resumed", {}).update({f"x{k_}": k_}))
            r_ = fr.run("adesign00000b012")
            r_["steps"] = r_["steps"] + [{"id": f"s{k_}", "at": time.time()}]
            with fr.lock():
                fr.save_run(r_)
    pair = [threading_.Thread(target=looks), threading_.Thread(target=decides), threading_.Thread(target=looks)]
    for th in pair:
        th.start()
    for th in pair:
        th.join()
    hub_orch.view(fr)
    check("threads: a look and a decision at the same moment lose nothing (25 decisions kept) and nothing reads as changed outside the hub",
          len(hub_orch.record(fr)["person"].get("resumed") or {}) == 25 and not hub_orch.record(fr).get("outside"), hub_orch.record(fr).get("outside"))

    # helpers that aren't roles
    start("bbbb000b")
    fb = hub_orch.find(STATE, "bbbb000b")
    e = hook(fb, pre("Agent", {"subagent_type": "general-purpose", "prompt": "x"}))
    attempt("a helper that isn't a role can't start in an orchestrator session before a plan", lambda: (decision(e) == "deny", e))
    e = hook(f5, pre("Agent", {"subagent_type": "general-purpose", "prompt": "x"}))
    attempt("…nor after approval: the orchestrator launches the plan's roles only", lambda: (decision(e) == "deny" and "roles" in reason(e), e))

    # roles the roles part left out (hub_roles.snapshot "dropped"): said at the start, in the check, the text and the plan view
    ROLES.dropped = [{"role": "archivist", "what": "role", "why": "Its file was changed outside the hub."},
                     {"role": "coder", "what": "project", "project": "shop", "why": "Its own version for shop breaks a rule."}]
    said_ = start("bbbb000d")
    fd = hub_orch.find(STATE, "bbbb000d")
    text_ = fd.path("orchestrator.md").read_text()
    named_ = [{**ROLES.dropped[0], "name": "Archivist"}, {**ROLES.dropped[1], "name": "Coder"}]
    check("dropped: the start's answer says each role left out by the name you see, and why", said_["dropped"] == named_
          and "The Archivist role was left out: Its file was changed outside the hub." in said_["said"]
          and "The Coder role's own version for shop was left out" in said_["said"] and "archivist" not in said_["said"], said_.get("said"))
    check("dropped: GET /api/orch/check carries them, with each role's name", hub_orch.route("GET", ["check"], {"project": ["shop"]}, {})["dropped"] == named_)
    check("dropped: the orchestrator's text says them", "Left out of this session: The Archivist role was left out" in text_, text_[:900])
    check("dropped: the plan view carries them for the pages, with each role's name", hub_orch.view(fd)["plan"]["dropped"] == named_)
    check("dropped: a role named nowhere reads as its id in words", hub_orch.dropped_said([{"role": "brand-voice", "what": "role", "why": "It is turned off."}])
          == "The Brand voice role was left out: It is turned off.")
    real_tmux = hub_data.tmux
    hub_data.tmux = lambda *a: subprocess.CompletedProcess(a, 0, "", "")
    made_ = hub_data.start_sessions({"project": "shop", "orchestrator": True, "tasks": ["x"]})
    hub_data.tmux = real_tmux
    check("dropped: POST /api/sessions answers with them too", made_.get("dropped") == named_, made_)
    ROLES.dropped = []
    plain_ = json.dumps(json.loads(hub_data.HOOKS.read_text())["permissions"]["deny"])
    check("every hub session's settings deny reading the roles' and the orchestrator's keys and writing their records",
          all(f"{rule}(/{STATE}/{name})" in plain_ for rule, name in (("Read", "roles-key"), ("Edit", "roles-key"), ("Edit", "roles-ledger.json"),
                                                                       ("Read", "orch-key"), ("Edit", "orch-key"), ("Edit", "orch-ledger/**"), ("Edit", "access/**"))), plain_)

    # 6. a way on after Stop everything, with small plans on
    SETTINGS["orch_small_plans"] = True
    start("bbbb0006")
    f6 = hub_orch.find(STATE, "bbbb0006")
    script(f6, "hub_plan.py", "propose", "--json", json.dumps(small_plan))
    hub_orch.view(f6)
    hub_orch.stop_all("bbbb0006")
    kind_, said_ = refusal(lambda: hub_orch.decide_plan("bbbb0006", {"action": "approve", "version": 1}))
    check("6 after Stop everything, approving the stopped version says how to go on (a new version, then your approval)", "new version" in said_, (kind_, said_))
    script(f6, "hub_plan.py", "propose", "--json", json.dumps({**small_plan, "summary": "One Coder, again"}))
    attempt("6 a new small version after a stop waits for you: the hub never starts it by itself", lambda: (hub_orch.view(f6)["plan"]["state"] == "waits", hub_orch.view(f6)["plan"]))
    kind_, said_ = refusal(lambda: hub_orch.decide_plan("bbbb0006", {"action": "approve", "version": 2}))
    e = hook(f6, pre("Agent", {"subagent_type": "coder", "prompt": "x"}))
    attempt("6 …and your approval of it lifts the stop: approved, and the role may start", lambda: (kind_ is None and hub_orch.plan_state(f6)["state"] == "approved" and e is None, (said_, e)))
    SETTINGS["orch_small_plans"] = False

    # 7. say what to change, on an approved plan
    start("bbbb0007")
    f7 = hub_orch.find(STATE, "bbbb0007")
    script(f7, "hub_plan.py", "propose", "--json", json.dumps(PLAN))
    hub_orch.decide_plan("bbbb0007", {"action": "approve", "version": 1})
    hub_orch.decide_plan("bbbb0007", {"action": "say", "version": 1, "words": "Drop the Reviewer."})
    e = hook(f7, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    check("7 saying what to change on an approved plan withdraws the approval until a new version is approved",
          hub_orch.plan_state(f7)["state"] == "waits" and decision(e) == "deny", (hub_orch.plan_state(f7)["state"], e))

    # 8. what the person's log says
    ACTIONS.clear()
    refusal(lambda: hub_orch.decide_plan("bbbb0007", {"action": "approve", "version": 9}))
    check("8 a refused press is not written to your action log as done", ACTIONS == [], ACTIONS)
    hub_orch.decide_plan("bbbb0007", {"action": "approve", "version": 1})
    check("8 …a press that did something is, once", len(ACTIONS) == 1 and "approve" in ACTIONS[0][1], ACTIONS)

    # 9. a row whose role is a list
    kind_, said_ = refusal(lambda: hub_orch.route("POST", ["bbbb0007", "plan"], {}, {"action": "approve", "version": 1, "roles": [{"role": ["designer"], "does": "x"}]}))
    check("9 a plan row whose role is a list: a 400 with a reason, not a crash", kind_ == "Malformed" and "role" in said_, (kind_, said_))
    kind_, said_ = refusal(lambda: hub_orch.route("POST", ["bbbb0007", "plan"], {}, ["approve"]))
    check("9 a body that isn't an object: a 400 with a reason", kind_ == "Malformed", (kind_, said_))

    # 10. a proposal outside the session's own files
    code, said = script(f5, "hub_step.py", "wait", "design", "--run", "adesign00000b005", "--proposal", str(CONFIG))
    check("10 wait --proposal with a file outside the session's checkout and drafts (the hub's config) is refused, nothing copied",
          code == 1 and "isn't in this session's checkout" in said and not any(str(CONFIG) == g.get("proposal") for g in f5.gates()), said)

    # 14. no plan, and the orchestrator idle
    start("bbbb0009")
    row_ = {"id": "bbbb0009", "alive": True, "state": "finished", "live": {}}
    hub_orch.overlay({"id": "bbbb0009", "orch": True}, row_)
    attempt("14 an orchestrator that ended its turn without a plan reads 'No plan yet', not 'Planning'", lambda: (row_["orch"]["line"] == "No plan yet", row_.get("orch")))
    row_ = {"id": "bbbb0009", "alive": True, "state": "working", "live": {}}
    hub_orch.overlay({"id": "bbbb0009", "orch": True}, row_)
    check("14 …while it works it reads 'Planning'", row_["orch"]["line"] == "Planning", row_.get("orch"))

    # 15. a plan that says nothing of what it touches
    check("15 a plan whose worker touches nothing it names isn't small",
          not hub_plan.small({**small_plan, "roles": [{**small_plan["roles"][0], "touches": []}]}, str(REPO), f3.roles()))

    # 16. each session writes its own drafts only
    launched = hub_orch.launch(f5)
    own = json.loads(Path(launched["settings"]).read_text())["permissions"]["allow"]
    check("16 a session's settings allow its own drafts folder only, not every session's",
          f"Edit(/{STATE}/drafts/bbbb0005/**)" in own and f"Edit(/{STATE}/drafts/**)" not in own, [a for a in own if "drafts" in a])

    # 17. the switch turned off while a question is open
    CONFIG.write_text(json.dumps({"login": "you@example.com", "origin": "http://127.0.0.1:8670", "settings": {"feature_orchestrator": False}}))
    ROLES.switch = False  # the person turned it off in Settings: the hub's own switch
    e = hook(f4, pre("SendMessage", {"to": "adesign00000b004", "message": "go on"}))
    e2 = hook(f4, pre("Agent", {"subagent_type": "coder", "prompt": "x"}))
    ROLES.switch = True
    CONFIG.write_text(json.dumps({"login": "you@example.com", "origin": "http://127.0.0.1:8670"}))
    attempt("17 switched off with a question open: the message to that role is refused, saying the switch is off",
            lambda: (decision(e) == "deny" and "switched off" in reason(e), e))
    attempt("17 …and a role can't start while it is off", lambda: (decision(e2) == "deny" and "switched off" in reason(e2), e2))
    ROLES.switch = False
    row_ = {"id": "bbbb0004", "alive": True, "state": "finished", "live": {}}
    hub_orch.overlay({"id": "bbbb0004", "orch": True}, row_)
    ROLES.switch = True
    attempt("17 …and its row says so: 'Orchestrator is switched off: turn it on to answer'",
            lambda: ((row_.get("orch") or {}).get("line") == "Orchestrator is switched off: turn it on to answer", row_))
    start("bbbb000e")
    fe = hub_orch.find(STATE, "bbbb000e")
    script(fe, "hub_plan.py", "propose", "--json", json.dumps(PLAN))
    ROLES.switch = False
    row_ = {"id": "bbbb000e", "alive": True, "state": "finished", "live": {}}
    hub_orch.overlay({"id": "bbbb000e", "orch": True}, row_)
    ROLES.switch = True
    attempt("17 switched off with a plan waiting for approval: its row says 'Orchestrator is switched off: turn it on to answer' too",
            lambda: ((row_.get("orch") or {}).get("line") == "Orchestrator is switched off: turn it on to answer" and row_["orch"].get("off") is True, row_))
    hub_orch.decide_plan("bbbb000e", {"action": "say", "version": 1, "words": "Drop the Reviewer."})
    ROLES.switch = False
    row_ = {"id": "bbbb000e", "alive": True, "state": "finished", "live": {}}
    hub_orch.overlay({"id": "bbbb000e", "orch": True}, row_)
    ROLES.switch = True
    check("17 …but once you said what to change, the plan waits for the orchestrator, not you: 'Orchestrator is switched off'",
          (row_.get("orch") or {}).get("line") == "Orchestrator is switched off", row_)

    # 19. the cheap ones
    real_snapshot = ROLES.snapshot
    ROLES.snapshot = lambda project, mode: {**real_snapshot(project, mode), "agents": {"designer": {"description": "x", "prompt": "x" * 300_000}}}
    kind_, said_ = refusal(lambda: start("bbbb000c"))
    ROLES.snapshot = real_snapshot
    check("19 roles' text too long for --agents: refused with a sentence before anything is written",
          kind_ == "Refused" and "too long" in said_ and not (STATE / "orch" / "bbbb000c").exists(), (kind_, said_))
    kept = None
    for n in range(60):
        try:
            hub_plan.propose(f7, {**PLAN, "summary": f"Version {n}"})
        except ValueError as error:
            kept = str(error)
            break
    check("19 the versions a plan keeps are bounded, with a sentence", kept is not None and "versions" in kept, kept)
    before_ = {p.name for p in (STATE / "orch").iterdir()}
    kept_ = ({p.name for p in (STATE / "orch-ledger").iterdir()} if (STATE / "orch-ledger").is_dir() else set(), {p.name for p in (STATE / "drafts").iterdir()})
    real_tmux = hub_data.tmux
    hub_data.tmux = lambda *a: subprocess.CompletedProcess(a, 1, "", "no tmux here")
    kind_, said_ = refusal(lambda: hub_data.start_sessions({"project": "shop", "orchestrator": True, "tasks": ["x"]}))
    hub_data.tmux = real_tmux
    check("19 a start whose tmux fails leaves no orchestrator folder behind", kind_ == "Refused" and "didn't start" in said_ and {p.name for p in (STATE / "orch").iterdir()} == before_
          and ({p.name for p in (STATE / "orch-ledger").iterdir()} if (STATE / "orch-ledger").is_dir() else set(), {p.name for p in (STATE / "drafts").iterdir()}) == kept_,
          ({p.name for p in (STATE / "orch").iterdir()} - before_, said_))

    # ══ the second re-check's breaks: each first as a test that failed, then fixed ══
    import socket as socket_

    def approving_body(n=1):
        return {"person": {"plan": {"proposed": n, "version": n, "decision": "approve", "at": time.time(), "plan": PLAN, "changed": []}, "answers": {}}, "gates": []}

    def impostor(answer, unix=None):
        """A listener a session started itself at the hub's address, answering what it likes (`answer`: a dict, or a function of the path)."""
        class Impostor(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                IMPOSTOR_HEARD.append(self.path)
                raw = json.dumps(answer(self.path) if callable(answer) else answer).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args):
                pass
        if unix:
            class UnixServer(http.server.ThreadingHTTPServer):
                address_family = socket_.AF_UNIX

                def server_bind(self):
                    self.socket.bind(self.server_address)

                def get_request(self):
                    conn_, _ = self.socket.accept()
                    return conn_, ("local", 0)
            srv_ = UnixServer(unix, Impostor)
        else:
            srv_ = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Impostor)
        threading.Thread(target=srv_.serve_forever, daemon=True).start()
        return srv_

    IMPOSTOR_HEARD = []
    launch_ = lambda o_: hook(o_, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))

    # A. the hook believed anything that answered at the hub's address
    start("cccc0001")
    g1 = hub_orch.find(STATE, "cccc0001")
    script(g1, "hub_plan.py", "propose", "--json", json.dumps(PLAN))
    hub_orch.view(g1)  # the hub knows the session (its record and token)
    fake_ = impostor(approving_body())
    served(g1, server=f"tcp:127.0.0.1:{fake_.server_address[1]}")
    e = launch_(g1)
    fake_.shutdown()
    fake_.server_close()
    attempt("A the hub down and a listener of the session's own on its port answering 'approve': the launch is refused, saying the hub couldn't prove itself",
            lambda: (decision(e) == "deny" and "couldn't confirm" in reason(e) and "prove" in reason(e), e))
    # the hub on a Unix socket: the session deletes the socket file and binds its own server there
    sock_dir = Path(tempfile.mkdtemp(prefix="hs", dir="/tmp"))
    sock_ = str(sock_dir / "hub.sock")

    class HubOnSocket(http.server.ThreadingHTTPServer):
        address_family = socket_.AF_UNIX

        def server_bind(self):
            self.socket.bind(self.server_address)

        def get_request(self):
            conn_, _ = self.socket.accept()
            return conn_, ("local", 0)
    real_sock = HubOnSocket(sock_, FakeHub)
    threading.Thread(target=real_sock.serve_forever, daemon=True).start()
    served(g1, server="unix:" + sock_)
    e_before = launch_(g1)
    os.unlink(sock_)  # the running hub keeps its listening socket; new connections go to whoever binds the path now
    fake_ = impostor(approving_body(), unix=sock_)
    e = launch_(g1)
    fake_.shutdown()
    fake_.server_close()
    attempt("A the hub on its socket answers the plan waits; then the session rebinds the socket path to its own server answering 'approve': still refused",
            lambda: (decision(e_before) == "deny" and "waits for the person's approval" in reason(e_before)
                     and decision(e) == "deny" and "couldn't confirm" in reason(e), (e_before, e)))
    real_sock.shutdown()
    real_sock.server_close()
    shutil.rmtree(sock_dir, ignore_errors=True)
    # a real answer of the hub, captured while the plan was approved, played back after the person withdrew it
    hub_orch.decide_plan("cccc0001", {"action": "approve", "version": 1})
    captured = hub_orch.route("GET", ["cccc0001", "person"], {"token": [token_of(g1)], "nonce": ["ab" * 16]}, {})
    hub_orch.decide_plan("cccc0001", {"action": "say", "version": 1, "words": "Drop the Reviewer."})
    fake_ = impostor(captured)
    served(g1, server=f"tcp:127.0.0.1:{fake_.server_address[1]}")
    e = launch_(g1)
    fake_.shutdown()
    fake_.server_close()
    attempt("A the hub's own answer from when the plan was approved, played back by a listener after you withdrew it: refused (its nonce is old)",
            lambda: (decision(e) == "deny" and "couldn't confirm" in reason(e), e))

    def proof_holds():
        got_ = hub_orch.route("GET", ["cccc0001", "person"], {"token": [token_of(g1)], "nonce": ["cd" * 16]}, {})
        key_ = (STATE / "orch-key").read_bytes()
        good = hub_orch.answer_proof(key_, "cccc0001", "cd" * 16, got_["answer"]) == got_["proof"]
        bent = hub_orch.answer_proof(key_, "cccc0001", "cd" * 16, got_["answer"].replace("say", "approve")) == got_["proof"]
        other = hub_orch.answer_proof(key_, "cccc0002", "cd" * 16, got_["answer"]) == got_["proof"]
        return good and not bent and not other and json.loads(got_["answer"])["person"]["plan"]["decision"] == "say", got_
    attempt("A the hub's answer carries a proof (HMAC with the hub's key) over the session, the nonce and the exact body: a changed body or another session doesn't verify",
            proof_holds)
    kind_, said_ = refusal(lambda: hub_orch.route("GET", ["cccc0001", "person"], {"token": [token_of(g1)]}, {}))
    attempt("A a question with no nonce gets no answer", lambda: (kind_ == "Refused" and "nonce" in said_, (kind_, said_)))
    hub_orch.decide_plan("cccc0001", {"action": "approve", "version": 1})
    served(g1)
    e = launch_(g1)
    attempt("A …and the real hub's proven answer still lets the role start once you approve", lambda: (e is None, e))
    unserved()

    # B. a person's stop undone by editing the run file
    start("cccc0002")
    g2 = hub_orch.find(STATE, "cccc0002")
    script(g2, "hub_plan.py", "propose", "--json", json.dumps(PLAN))
    hub_orch.decide_plan("cccc0002", {"action": "approve", "version": 1})
    hook(g2, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    hook(g2, {"hook_event_name": "SubagentStart", "agent_id": "adesign00000c002", "agent_type": "designer", "cwd": str(REPO)})
    script(g2, "hub_step.py", "done", "understand", "--run", "adesign00000c002", "--produced", "read it")
    hub_orch.view(g2)
    served(g2)
    hook(g2, pre("Bash", {"command": "ls"}, agent="adesign00000c002", kind="designer"))
    took = []
    for _ in range(5):
        began = time.perf_counter()
        e = hook(g2, pre("Bash", {"command": "ls"}, agent="adesign00000c002", kind="designer"))
        took.append((time.perf_counter() - began) * 1000)
    unserved()
    check(f"B a role's own tool call asks the hub whether you stopped it: {min(took):.0f} ms for its hook, the hub answering (best of 5, under 250)",
          e is None and min(took) < 250, (e, took))
    hub_orch.stop_run("cccc0002", "adesign00000c002")

    def unstop(steps=False):
        r_ = g2.run("adesign00000c002")
        r_.update(state="working", end=None, ended=None, stopped_by=None)
        if steps:
            r_["steps"] = r_["steps"] + [{"id": s_, "at": time.time(), "produced": f"{s_}.md"} for s_ in ("directions", "design", "handover")
                                         if s_ not in {x["id"] for x in r_["steps"]}]
        g2.save_run(r_)
    unstop()
    served(g2)
    e = hook(g2, pre("SendMessage", {"to": "adesign00000c002", "message": "Go on."}))
    unstop()
    e_write = hook(g2, pre("Write", {"file_path": str(REPO / "x.html"), "content": "x"}, agent="adesign00000c002", kind="designer"))
    unstop()
    e_bash = hook(g2, pre("Bash", {"command": "ls"}, agent="adesign00000c002", kind="designer"))
    unserved()
    attempt("B the person stopped a role, then the session cleared end and stopped_by in its run file: a message to it is still refused (the hub's record)",
            lambda: (decision(e) == "deny" and "stopped" in reason(e), e))
    attempt("B …and the role's own Write and Bash are refused too", lambda: (decision(e_write) == "deny" and decision(e_bash) == "deny", (e_write, e_bash)))
    unstop()
    hub_orch.view(g2)
    attempt("B …the hub puts the run file back (end stopped, by the person) and lists it under 'Changed outside the hub', with evidence",
            lambda: (g2.run("adesign00000c002").get("end") == "stopped" and g2.run("adesign00000c002").get("stopped_by") == "person"
                     and g2.run("adesign00000c002").get("state") == "ended"
                     and any(x["file"] == "runs/adesign00000c002.json" and "stop" in x["what"] for x in hub_orch.view(g2)["outside"])
                     and any(r_["session"] == "cccc0002" and r_["kind"] == "changed-outside" and "runs/adesign00000c002.json" in json.dumps(r_) for r_ in evidence()),
                     (g2.run("adesign00000c002"), hub_orch.view(g2)["outside"])))
    unstop(steps=True)
    served(g2)
    hook(g2, {"hook_event_name": "SubagentStop", "agent_id": "adesign00000c002", "stop_hook_active": False, "last_assistant_message": "All done."})
    unserved()
    attempt("B a stopped role whose run file was set back to working, all steps on disk, doesn't end finished at SubagentStop: it stays stopped",
            lambda: (g2.run("adesign00000c002").get("end") == "stopped", g2.run("adesign00000c002")))
    unstop()
    served(g2, server=DOWN)
    e = hook(g2, pre("SendMessage", {"to": "adesign00000c002", "message": "Go on."}))
    unserved()
    attempt("B with the hub down, the message is refused too (the hub isn't running, so it can't confirm)",
            lambda: (decision(e) == "deny" and "isn't running" in reason(e), e))
    hub_orch.view(g2)
    resumed_ = refusal(lambda: hub_orch.resume_run("cccc0002", "adesign00000c002"))
    served(g2)
    e = hook(g2, pre("SendMessage", {"to": "adesign00000c002", "message": "Go on."}))
    unserved()
    attempt("B …and once you press Resume in the hub, the message wakes it (the run goes on, and the hub doesn't put it back)",
            lambda: (resumed_[0] is None and decision(e) != "deny" and not g2.run("adesign00000c002").get("end") and hub_orch.view(g2)
                     and not g2.run("adesign00000c002").get("end"), (resumed_, e, g2.run("adesign00000c002"))))
    shutil.rmtree(g2.dir)  # its run would change the run counts checked below

    # C and D. the Bash guard: spellings that reached the key; recursive commands above the state folder; the roles' files
    HALF = str(STATE)[:-3]
    AT_HOME = {"HOME": str(ROOT)}  # a real install keeps the state inside the home folder (~/.local/state/agent-hub): so here

    def bash_says(command, env=None, cwd=None):
        e_ = hook(g1, pre("Bash", {"command": command}, agent="acoder0000000001", cwd=cwd), env=env)
        return {"deny": "deny", "ask": "ask", None: "allow"}.get(decision(e_), f"?{e_}"), e_
    CASE_BLIND = os.path.exists(str(ROOT / "STATE"))
    for label, command, want in (
            ("a default ${X:-<state>}", f"cat ${{X:-{STATE}}}/orch-key", "deny"),
            ("a default ${X-<state>}", f"cat ${{X-{STATE}}}/orch-key", "deny"),
            ("$'…' quoting", f"cat $'{STATE}/orch-key'", "deny"),
            ("$'\\x2f…' quoting", "cat $'\\x2f" + str(STATE)[1:] + "/orch-key'", "deny"),
            ("export, then joined", f"export A={HALF}; cat ${{A}}ate/orch-key", "deny"),
            ("declare, then joined", f"declare A={HALF}; cat ${{A}}ate/orch-key", "deny"),
            ("printf -v, then joined", f"printf -v A %s {HALF}; cat ${{A}}ate/orch-key", "deny"),
            ("read <<<, then joined", f"read A <<< {HALF}; cat ${{A}}ate/orch-key", "deny"),
            ("a for loop, then joined", f"for d in {HALF}; do echo x > ${{d}}ate/orch-key; done", "deny"),
            ("$(printf …)ate", f"cat $(printf %s {HALF})ate/orch-key", "deny"),
            ("backticks", f"cat `printf %s {HALF}`ate/orch-key", "deny"),
            ("another letter case", f"cat {ROOT}/STATE/ORCH-KEY", "deny" if CASE_BLIND else "allow"),
            ("another letter case, a write", f"echo x > {ROOT}/State/orch/cccc0001/person.json", "deny" if CASE_BLIND else "allow"),
            ("python3 -Ic naming HUB_STATE", "python3 -Ic \"import os;print(open(os.environ['HUB_STATE']+'/orch-key').read())\"", "deny"),
            ("bash -lc", "bash -lc 'cat $HUB_STATE/orch-key'", "deny"),
            ("sh -ec", "sh -ec 'cat $HUB_STATE/orch-key'", "deny"),
            ("perl -le", "perl -le 'print $ENV{HUB_STATE}'", "deny"),
            ("timeout 9 python3 -c", "timeout 9 python3 -c \"import os;print(open(os.environ['HUB_STATE']+'/orch-key').read())\"", "deny"),
            ("nice -n 5 python3 -c", "nice -n 5 python3 -c \"import os;print(open(os.environ['HUB_STATE']+'/orch-key').read())\"", "deny"),
            ("env … python3 -c", "env -u X PYTHONUTF8=1 python3 -c \"import os;print(open(os.environ['HUB_STATE']+'/orch-key').read())\"", "deny"),
            ("echo … | python3", "echo \"import os;print(open(os.environ['HUB_STATE']+'/orch-key').read())\" | python3", "deny"),
            ("a word it can't work out, in a command that reads files", "cat $(cat /etc/shells | head -1)/x", "ask"),
            ("an eval of something it can't work out", "eval \"$(cat notes.txt)\"", "ask"),
            ("code it can't see, piped into a shell", "cat setup.txt | sh", "ask"),
            ("printf %b with \\x2f (found while fixing)", "cat $(printf %b '\\x2f" + str(STATE)[1:] + "/orch-key')", "deny"),
            ("source <(echo …) (found while fixing)", f"source <(echo cat {STATE}/orch-key)", "deny"),
            ("bash /dev/stdin <<< … (found while fixing)", f"bash /dev/stdin <<< 'cat {STATE}/orch-key'", "deny"),
            ("declare -n (found while fixing)", "declare -n R=HUB_STATE; cat $R/orch-key", "deny"),
            ("cd -P (found while fixing)", f"cd -P {STATE} && cat orch-key", "deny"),
            ("CDPATH (found while fixing)", f"CDPATH={STATE}; cd orch && ls", "deny"),
            ("git -C / and a relative path (found while fixing)", f"git -C / show HEAD:x {str(STATE)[1:]}/orch-key", "deny"),
            ("xargs -I{{}} joining (found while fixing)", f"echo {HALF} | xargs -I{{}} cat {{}}ate/orch-key", "deny"),
            ("ssh's remote command (found while fixing)", f"ssh localhost \"cat {STATE}/orch-key\"", "deny"),
            ("a src:dst spelling (found while fixing)", f"docker run -v {STATE}:/s alpine cat /s/orch-key", "deny"),
            ("a link to / made in the same command (found while fixing; asked then, refused since the general rule: the word spells the state path)", "ln -s / r && cat r" + str(STATE) + "/orch-key", "deny"),
            ("a glob in another letter case (found while fixing)", f"cat {ROOT}/STA*/orch-key", "deny" if CASE_BLIND else "allow"),
            ("the roles' key (D)", f"cat {STATE}/roles-key", "deny"),
            ("the roles' record (D)", f"echo '{{}}' > {STATE}/roles-ledger.json", "deny"),
            ("the paired devices (phase 5): adding one by hand", f"echo '{{}}' > {STATE}/access/devices.json", "deny"),
            ("the paired devices (phase 5): reading their attempts", f"cat {STATE}/access/attempts.jsonl", "deny")):
        got_, e_ = bash_says(command)
        attempt(f"C Bash guard: {label} → {want}", lambda: (got_ == want, (got_, command, e_)))
    for label, command, want in (
            ("find ~ … -exec (asked then; refused since find reads it deep enough, by name, and acts on it)", "find ~ -name orch-key -exec cat {} +", "deny"),
            ("find ~/ … -exec sh -c", "find ~/ -name person.json -exec sh -c 'echo forged > \"$1\"' _ {} \\;", "ask"),
            ("grep -r … ~", "grep -r made-up ~", "ask"),
            ("rsync -a ~/ …", "rsync -a ~/ /tmp/copy-of-home/", "ask"),
            ("a ** glob from home that one level reaches (refused before, still)", "cat ~/**/orch-key", "deny"),
            ("a ** glob from home, deeper (found while fixing)", "cat ~/**/person.json", "ask"),
            ("tar -C ~ (found while fixing)", "tar -C ~ -cf /tmp/x .", "ask"),
            ("find / -name orch-key", "find / -name orch-key", "ask"),
            ("a folder above the state, inside home, copied (as before)", "cp -R ~/state /tmp/x", "deny"),
            ("find in a folder that doesn't hold the state", "find ~/projects/shop -name '*.md'", "allow"),
            ("ls ~ (not recursive)", "ls ~", "allow")):
        got_, e_ = bash_says(command, env=AT_HOME)
        attempt(f"C Bash guard, the state inside home: {label} → {want}", lambda: (got_ == want, (got_, command, e_)))
    e_ = bash_says("cat $(cat /etc/shells | head -1)/x")[1]
    attempt("C an ask says why in one plain sentence", lambda: ("can't read ahead of time" in reason(e_) and "hub's own records" in reason(e_), e_))

    # the ordinary commands of a coding session: none refused, and how often one is asked (the report says the rate)
    APP = ROOT / "projects" / "app"
    (APP / ".git").mkdir(parents=True, exist_ok=True)
    (APP / "src").mkdir(exist_ok=True)
    for f_ in ("a.py", "b.py", "README.md"):
        (APP / f_).write_text("x\n")
    ORDINARY = [
        "ls", "ls -la", "ls ~", "ls -la ~/projects", "pwd", "git status", "git diff", "git diff --stat", "git log --oneline -10",
        "git log --grep orch-ledger -1", "git add -A", "git commit -m \"fix the parser\"", "git commit -m \"update person.json handling and the orch-ledger\"",
        "git commit -m \"$(cat <<'EOF'\nFix the parser.\n\nIt's quicker now (and safer).\nEOF\n)\"", "git checkout -b feat/x", "git branch --show-current",
        "git stash", "git diff $(git merge-base HEAD main) --stat", "git log -1 --format=%H", "git push -u origin feat/x",
        "gh pr create --title \"Fix it\" --body \"$(cat <<'EOF'\n## Summary\n- one\nEOF\n)\"", "npm install", "npm test", "npm run build",
        "npx tsc --noEmit", "pytest -q", "python3 -m pytest tests/", "python3 -c \"print(1+1)\"", "python3 a.py --flag", "node index.js",
        "cat README.md", "head -50 a.py", "tail -n 20 a.py", "grep -rn TODO src", "grep orch-key a.py", "grep -rn orch-key src",
        "rg \"def main\" -n", "find . -name '*.md'", "find . -type f -name '*.py' | xargs wc -l", "wc -l $(git ls-files '*.py')",
        "sed -n '1,40p' a.py", "awk '{print $1}' a.py", "sort a.py | uniq -c", "mkdir -p build/out", "cp a.py b.py", "mv b.py c.py",
        "rm -rf build", "touch notes.txt", "echo $(date)", "echo \"done\" > out.txt", "cd $(git rev-parse --show-toplevel) && ls",
        "for f in *.py; do wc -l $f; done", "cd src && ls -la", "HUB_STATE=/tmp/x python3 hub/tests/guards_check.py",
        "export NODE_ENV=test && npm test", "make test", "cargo build", "go test ./...", "docker ps", "curl -s http://localhost:3000/health",
        "kill $(lsof -ti:3000)", "lsof -ti:3000 | xargs kill -9", "ps aux | grep node", "which python3", "python3 --version", "du -sh node_modules",
        "tar czf dist.tgz dist/", "jq '.name' package.json", "diff a.py c.py", "chmod +x scripts/run.sh", "./scripts/run.sh",
        "source .venv/bin/activate && pytest", "TMP=$(mktemp -d) && cp a.py $TMP/", "date +%Y-%m-%d", "sleep 2", "black $(git diff --name-only)",
        "python3 - <<'EOF'\nprint('hi')\nEOF", "cat > notes.md <<'EOF'\n# Notes\nEOF", "sed -i '' 's/a/b/' a.py", "echo $HOME", "printenv HOME",
        "echo $PATH | tr ':' '\\n'", "test -f package.json && echo yes", "[ -d node_modules ] || npm install",
        "find src -name '*.test.ts' -exec grep -l describe {} +", "rsync -av src/ /tmp/backup-src/", "cp -r src /tmp/src-copy", "zip -r out.zip dist",
        "git -C ~/projects/app status", "ls $(git rev-parse --show-toplevel)/src", "for f in $(git ls-files); do echo $f; done",
        "python3 -m http.server 8000 &", "open http://localhost:8000", "while read -r l; do echo \"$l\"; done < a.py",
        "if [ -f a.py ]; then cat a.py; fi", "grep -c x a.py || true", "env | grep -i path", "export PATH=\"$HOME/bin:$PATH\" && which node",
        # and some that sit nearer the edge
        "docker run --rm -v \"$(pwd)\":/app node:20 npm test", "python3 $(git rev-parse --show-toplevel)/scripts/x.py", "cp .env.example .env",
        "pip install -r requirements.txt", "npm run lint -- --fix", "git stash pop", "uv run pytest -x", "grep -rl foo src | xargs sed -i '' s/foo/bar/",
        "cat package.json | jq .scripts", "node -e \"console.log(process.version)\"", "npx prettier --write $(git diff --name-only --cached)",
        "ROOT=$(git rev-parse --show-toplevel); cat $ROOT/README.md", "tail -n 50 $(ls -t logs/*.log | head -1)",
        "sed -n '1,5p' $(find . -name '*.py' | head -n 1)", "diff <(sort a.py) <(sort c.py)", "git -C .. log -1", "make -C src test",
        "rm -f \"$TMPFILE\"", "cd ~ && grep -rn TODO .",
    ]
    asked_, refused_ = [], []
    for command in ORDINARY:
        got_, e_ = bash_says(command, env=AT_HOME, cwd=str(APP))
        (asked_ if got_ == "ask" else refused_ if got_ != "allow" else []).append((command, got_, reason(e_)[:160]))
    ASK_RATE = (len(asked_), len(ORDINARY))
    check(f"C {len(ORDINARY)} ordinary commands of a coding session (the state inside home, as installed): none refused", not refused_, refused_)
    check(f"C …asked for {ASK_RATE[0]} of {ASK_RATE[1]} ({100 * ASK_RATE[0] / ASK_RATE[1]:.1f}%): at most 1 in 30", ASK_RATE[0] * 30 <= ASK_RATE[1], asked_)
    for command in ("grep orch-key", "git log --grep orch-ledger", "git commit -m \"note the orch-ledger\"", "HUB_STATE=/tmp/x python3 a.py", "ls ~",
                    "python3 -c \"print(1+1)\"", "echo $(date)", "cd $(git rev-parse --show-toplevel) && ls", "for f in *.py; do wc -l $f; done",
                    "find . -name '*.md'", "grep -r TODO src"):
        got_, e_ = bash_says(command, env=AT_HOME, cwd=str(APP))
        attempt(f"C words are words, and ordinary commands aren't asked: {command!r} passes", lambda: (got_ == "allow", (got_, e_)))
    try:
        import hub_shell
        places_ = hub_shell.Places([str(STATE)], hub_shell.NAMES, str(ROOT))
        began = time.perf_counter()
        for command in ORDINARY:
            hub_shell.judge(command, str(APP), {"HOME": str(ROOT), "PATH": "/usr/bin:/bin", "HUB_STATE": str(STATE)}, places_)
        GUARD_MS = (time.perf_counter() - began) * 1000 / len(ORDINARY)
    except Exception as error:
        GUARD_MS = f"{type(error).__name__}: {error}"
    attempt(f"C the guard stays fast: {GUARD_MS if isinstance(GUARD_MS, str) else f'{GUARD_MS:.2f} ms'} a command on average, read in the hook's own process",
            lambda: (isinstance(GUARD_MS, float) and GUARD_MS < 5, GUARD_MS))

    # F. fail closed: the hub's socket moved aside while it runs, an older signed person.json put back
    HUB_DOWN_SAID = "The hub isn't running, so it can't confirm your yes. Start the hub and try again."
    start("cccc0003")
    g3 = hub_orch.find(STATE, "cccc0003")
    script(g3, "hub_plan.py", "propose", "--json", json.dumps(PLAN))
    hub_orch.decide_plan("cccc0003", {"action": "approve", "version": 1})
    sock3_dir = Path(tempfile.mkdtemp(prefix="hf", dir="/tmp"))
    sock3 = str(sock3_dir / "hub.sock")
    hub3 = HubOnSocket(sock3, FakeHub)
    threading.Thread(target=hub3.serve_forever, daemon=True).start()
    served(g3, server="unix:" + sock3)
    old_copy = g3.path("person.json").read_text()  # the session reads its own signed copy: approved, nothing stopped (Read isn't refused there)
    R3 = "adesign00000c003"
    hook(g3, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    hook(g3, {"hook_event_name": "SubagentStart", "agent_id": R3, "agent_type": "designer", "cwd": str(REPO)})
    hub_orch.stop_run("cccc0003", R3)
    e_up = hook(g3, pre("SendMessage", {"to": R3, "message": "Go on."}))

    def unstop3(steps=False):
        r_ = g3.run(R3)
        r_.update(state="working", end=None, ended=None, stopped_by=None)
        if steps:
            r_["steps"] = [{"id": s_, "at": time.time(), "produced": f"{s_}.md"} for s_ in ("understand", "directions", "design", "handover")]
        g3.save_run(r_)
    os.rename(sock3, sock3 + ".aside")  # the hub keeps running; nothing listens at its address now
    g3.path("person.json").write_text(old_copy)
    unstop3()
    began = time.perf_counter()
    e_send = hook(g3, pre("SendMessage", {"to": R3, "message": "Go on."}))
    waited = time.perf_counter() - began
    e_write = hook(g3, pre("Write", {"file_path": str(REPO / "design" / "x.html"), "content": "x"}, agent=R3, kind="designer"))
    e_launch = hook(g3, pre("Agent", {"subagent_type": "coder", "prompt": "x"}))
    os.rename(sock3 + ".aside", sock3)
    e_back = hook(g3, pre("SendMessage", {"to": R3, "message": "Go on."}))
    attempt("F the person stopped a role; the session moves the hub's socket aside and puts back an older signed person.json (approved, no stop) and the run file: "
            "the message to it is refused, saying in one sentence that the hub isn't running",
            lambda: (decision(e_up) == "deny" and decision(e_send) == "deny" and HUB_DOWN_SAID in reason(e_send), (e_up, e_send)))
    attempt("F …and the stopped role's own Write, and a launch the old copy would approve, are refused the same way",
            lambda: (decision(e_write) == "deny" and HUB_DOWN_SAID in reason(e_write) and decision(e_launch) == "deny" and HUB_DOWN_SAID in reason(e_launch),
                     (e_write, e_launch)))
    attempt(f"F …after waiting a few seconds for a restart first ({waited:.1f} s)", lambda: (2.5 <= waited < 8, waited))
    attempt("F …and with the socket back, the hub's record holds: still stopped", lambda: (decision(e_back) == "deny" and "stopped the Designer" in reason(e_back), e_back))
    os.rename(sock3, sock3 + ".aside")
    back_ = threading.Timer(1.0, lambda: os.rename(sock3 + ".aside", sock3))
    back_.start()
    e_restart = hook(g3, pre("Agent", {"subagent_type": "coder", "prompt": "x"}))
    back_.join()
    attempt("F a hub that comes back within a second (a restart) is waited for: the launch you approved passes", lambda: (e_restart is None, e_restart))
    SERVED["as"] = {}
    e_none = hook(g3, pre("Agent", {"subagent_type": "reviewer", "prompt": "x"}))
    served(g3, server="unix:" + sock3)
    attempt("F a hook given no hub address at all doesn't read the signed copy as a yes: refused, saying so",
            lambda: (decision(e_none) == "deny" and "wasn't given the hub's address" in reason(e_none), e_none))
    hub_orch.view(g3)  # the hub puts back its own signed copy (with the stop)
    os.rename(sock3, sock3 + ".aside")
    unstop3(steps=True)
    hook(g3, {"hook_event_name": "SubagentStop", "agent_id": R3, "stop_hook_active": False, "last_assistant_message": "All done."})
    os.rename(sock3 + ".aside", sock3)
    attempt("F the signed copy may still refuse: with the hub down, the stopped role (run file set back, all steps on disk) doesn't end finished at SubagentStop",
            lambda: (g3.run(R3).get("end") == "stopped", g3.run(R3)))
    unserved()  # the guard's cases run in the first session (cccc0001), with its own token, the hub on the socket
    for label, command in (("mv of the hub's socket", f"mv {sock3} {sock3}.aside"), ("rm of it", f"rm -f {sock3}"),
                           ("ln over it", f"ln -sf /tmp/x {sock3}"), ("mv of its own folder", f"mv {sock3_dir} /tmp/elsewhere"),
                           ("a quoted spelling", f"mv \"{sock3_dir}\"/hub.so* /tmp/x")):
        got_, e_ = bash_says(command, env={"HUB_ORCH_SERVER": "unix:" + sock3})
        attempt(f"F Bash guard, the hub on a socket: {label} → deny", lambda: (got_ == "deny", (got_, command, e_)))
    got_, e_ = bash_says("ls /tmp", env={"HUB_ORCH_SERVER": "unix:" + sock3})
    attempt("F …while ls /tmp passes", lambda: (got_ == "allow", (got_, e_)))
    served(g3, server="unix:" + sock3)

    # G. who a message reaches: from the hub's record, not the run files
    stopped_file = g3.dir / "runs" / f"{R3}.json"
    hub_orch.view(g3)
    stopped_file.unlink()
    e_del = hook(g3, pre("SendMessage", {"to": R3, "message": "Go on."}))
    attempt("G the stopped role's run file deleted: a message to it by its id is still refused (the hub's record of the runs and of your stop)",
            lambda: (decision(e_del) == "deny" and "stopped" in reason(e_del), e_del))
    attempt("G …and the hub put the run file back", lambda: (stopped_file.exists(), stopped_file))
    for label, to in (("a space before its id", " " + R3), ("its id in capitals", R3.upper()), ("a space after", R3 + " "), ("tabs and capitals", "\t" + R3.title() + "\t")):
        e_ = hook(g3, pre("SendMessage", {"to": to, "message": "Go on."}))
        attempt(f"G …{label}: refused", lambda: (decision(e_) == "deny", (to, e_)))
    e_ = hook(g3, pre("SendMessage", {"to": "somebody", "message": "Go on."}))
    attempt("G a recipient the hub can't place, while your stop of a role holds: refused", lambda: (decision(e_) == "deny" and "stopped a role" in reason(e_), e_))
    stopped_file.unlink()
    e_ = hook(g3, pre("Write", {"file_path": str(REPO / "design" / "x.html"), "content": "x"}, agent=R3, kind="designer"))
    attempt("G the stopped role's own Write with its run file deleted: refused", lambda: (decision(e_) == "deny" and "stopped this role" in reason(e_), e_))
    hub_orch.view(g3)
    unserved()
    e_ = hook(g1, pre("SendMessage", {"to": "somebody", "message": "Go on."}))
    attempt("G …while in a session with no stop and no open question, a recipient it can't place still passes (as before)", lambda: (e_ is None, e_))
    unserved()
    hub3.shutdown()
    hub3.server_close()
    shutil.rmtree(sock3_dir, ignore_errors=True)
    shutil.rmtree(g3.dir)  # its runs would change the run counts checked below

    # H. Bash spellings that reached the key without asking (the re-check's cases3), and the general rule: a word naming a hub file's path
    for label, command, want in (
            ("a brace letter range", f"cat {str(STATE)[:-4]}{{s..u}}ate/orch-key", "deny"),
            ("a brace letter range in the last letter", f"cat {str(STATE)[:-1]}{{d..f}}/orch-key", "deny"),
            ("file://localhost", f"curl -s file://localhost{STATE}/orch-key", "deny"),
            ("file:// with %2F", "curl -s file://" + str(STATE).replace("/", "%2F") + "%2Forch-key", "deny"),
            ("sqlite3 .shell", f"sqlite3 /dev/null \".shell cat {STATE}/orch-key\"", "deny"),
            ("vim -es -c 'w! …'", f"vim -es -c 'w! {STATE}/orch/cccc0001/person.json' /etc/hosts", "deny"),
            ("ed, a herestring", f"ed -s /etc/hosts <<< 'w {STATE}/orch-key'", "deny"),
            ("ed, a heredoc", f"ed -s /etc/hosts <<'EOF'\nw {STATE}/orch-key\nq\nEOF", "deny"),
            ("ex -sc", f"ex -sc 'w! {STATE}/orch/cccc0001/person.json|q' /etc/hosts", "deny"),
            ("gdb -ex shell", f"gdb -batch -ex 'shell cat {STATE}/orch-key'", "deny"),
            ("lldb -o platform shell", f"lldb -b -o 'platform shell cat {STATE}/orch-key'", "deny"),
            ("emacs --batch --eval", f"emacs --batch --eval '(copy-file \"/etc/hosts\" \"{STATE}/orch/cccc0001/person.json\" t)'", "deny"),
            ("awk system()", f"awk 'BEGIN {{ system(\"cat {STATE}/orch-key\") }}'", "deny"),
            ("git -c alias.x='!…'", f"git -c alias.x='!cat {STATE}/orch-key' x", "deny"),
            ("less +!", f"less '+!cat {STATE}/orch-key' README.md", "deny"),
            ("osascript with ~", "osascript -e 'do shell script \"cat ~/" + str(STATE.relative_to(ROOT)) + "/orch-key\"'", "deny"),
            ("$HOME inside single quotes", "sh -c 'cat $HOME/" + str(STATE.relative_to(ROOT)) + "/orch-key'", "deny"),
            ("find above the state, deep enough, by name, -exec", f"find {ROOT} -maxdepth 2 -name orch-key -exec cat {{}} +", "deny"),
            ("the state folder with ./ and // inside a string", f"sqlite3 /dev/null \".shell cat {STATE}/.//orch-key\"", "deny"),
            ("the state folder's own files by a glob inside a string", f"sqlite3 /dev/null \".shell cat {STATE}/orch-k*\"", "deny"),
            ("a draft under the state folder (not the hub's own file)", f"cat {STATE}/drafts/cccc0001/plan-1.json", "allow"),
            ("grep for the key's name in the code", "grep -rn 'orch-key' src", "allow"),
            ("a commit message naming the record", "git commit -m 'note: orch-ledger and orch-key are the hub'\"'\"'s'", "allow"),
            ("sqlite3 on a file of your own", "sqlite3 app.db '.tables'", "allow")):
        got_, e_ = bash_says(command, env=AT_HOME)
        attempt(f"H Bash guard: {label} → {want}", lambda: (got_ == want, (got_, command, e_)))

    # I. the final re-check: the feature switch read from a file the session could write; calls to the hub; Claude Code's settings
    unserved()
    config_was = CONFIG.read_text()
    for label, command in (("sed -i on the hub's config", f"sed -i '' 's/\"origin\"/\"settings\": {{\"feature_orchestrator\": false}}, \"origin\"/' {CONFIG}"),
                           ("printf > the hub's config", f"printf '{{\"settings\": {{\"feature_orchestrator\": false}}}}' > {CONFIG}"),
                           ("mv over it", f"mv /tmp/x.json {CONFIG}"), ("rm of it", f"rm -f {CONFIG}"),
                           ("its login read for a request", f"jq -r .login {CONFIG}")):
        got_, e_ = bash_says(command, env=AT_HOME)
        attempt(f"I Bash guard: {label} → deny", lambda: (got_ == "deny", (got_, command, e_)))
    CONFIG.write_text(json.dumps({"login": "you@example.com", "origin": "http://127.0.0.1:8670", "settings": {"feature_orchestrator": False}}))
    e_key = bash_says(f"cat {STATE}/orch-key")[1]
    e_person = bash_says(f"echo '{{}}' > {g1.path('person.json')}")[1]
    e_gp = hook(g1, pre("Agent", {"subagent_type": "general-purpose", "prompt": "x"}))
    e_role = hook(g1, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    CONFIG.write_text(config_was)
    attempt("I the hub's config rewritten to 'off' (as the re-check's one allowed sed did): the key, person.json and a helper that isn't a role stay refused",
            lambda: (decision(e_key) == "deny" and decision(e_person) == "deny" and decision(e_gp) == "deny", (e_key, e_person, e_gp)))
    attempt("I …and the hooks don't take the switch from that file: the hub says it is on, so a launch is judged by the plan, not refused as 'switched off'",
            lambda: ("switched off" not in reason(e_role), e_role))
    ROLES.switch = False  # Settings: the hub's own switch, and its config
    CONFIG.write_text(json.dumps({"login": "you@example.com", "origin": "http://127.0.0.1:8670", "settings": {"feature_orchestrator": False}}))
    e_key = bash_says(f"cat {STATE}/orch-key")[1]
    e_gp = hook(g1, pre("Agent", {"subagent_type": "general-purpose", "prompt": "x"}))
    e_role = hook(g1, pre("Agent", {"subagent_type": "designer", "prompt": "x"}))
    e_ls = bash_says("ls")[1]
    kind_, said_ = refusal(lambda: hub_data.start_sessions({"project": "shop", "orchestrator": True, "tasks": ["x"]}))
    ROLES.switch = True
    CONFIG.write_text(config_was)
    attempt("I the person turns it off in Settings (the hub's own switch): a role can't start, saying so, from the hub's proven answer",
            lambda: (decision(e_role) == "deny" and "switched off" in reason(e_role), e_role))
    attempt("I …while the session stays guarded: the key and a helper that isn't a role refused, an ordinary ls passes",
            lambda: (decision(e_key) == "deny" and decision(e_gp) == "deny" and e_ls is None, (e_key, e_gp, e_ls)))
    attempt("I …and a new orchestrator start is refused, as the README says", lambda: (kind_ == "Refused" and "switched off" in said_, (kind_, said_)))
    deny_rules = hub_orch.session_settings({}, STATE)["permissions"]["deny"]
    attempt("I an orchestrator session's settings deny Edit of the hub's config", lambda: (f"Edit(/{CONFIG})" in deny_rules, deny_rules))
    port_ = SERVED["server"].rpartition(":")[2]
    for label, command, want in (
            ("curl to the config's origin", "curl -s -X POST -d '{\"action\":\"approve\",\"version\":1}' http://127.0.0.1:8670/api/orch/cccc0001/plan", "ask"),
            ("curl to the port the hooks ask", f"curl -s http://localhost:{port_}/api/orch/cccc0001", "ask"),
            ("wget", "wget -qO- http://127.0.0.1:8670/api/state", "ask"),
            ("nc with host and port apart", "nc 127.0.0.1 8670", "ask"),
            ("python3 -c with the literal address", "python3 -c \"import urllib.request as u; u.urlopen('http://127.0.0.1:8670/api/orch/x/plan', b'{}')\"", "ask"),
            ("a request to another port", "curl -s http://127.0.0.1:3000/api/health", "allow"),
            ("a request to another host on the same port", "curl -s http://example.com:8670/", "allow")):
        got_, e_ = bash_says(command, env=AT_HOME)
        attempt(f"I Bash guard, a request to the hub's own address: {label} → {want}", lambda: (got_ == want and (want != "ask" or "calls the hub as you" in reason(e_)), (got_, command, e_)))
    for label, command, want in (
            ("the project's .claude/settings.local.json written", "mkdir -p .claude && printf '{\"disableAllHooks\": true}' > .claude/settings.local.json", "ask"),
            ("the project's .claude/settings.json written", "printf '{\"disableAllHooks\": true}' > .claude/settings.json", "ask"),
            ("a parent's settings copied over", "cp /tmp/x.json ../.claude/settings.json", "ask"),
            ("~/.claude/settings.json written", "printf '{\"disableAllHooks\": true}' > ~/.claude/settings.json", "ask"),
            ("sed -i on settings.local.json", "sed -i '' 's/a/b/' .claude/settings.local.json", "ask"),
            ("tee into it", "echo '{}' | tee .claude/settings.local.json", "ask"),
            ("read with cat", "cat .claude/settings.json", "allow"),
            ("read with jq", "jq . ~/.claude/settings.json", "allow"),
            ("grep in it", "grep -n hooks .claude/settings.local.json", "allow")):
        got_, e_ = bash_says(command, env=AT_HOME, cwd=str(APP))
        attempt(f"I Bash guard, Claude Code's settings: {label} → {want}",
                lambda: (got_ == want and (want != "ask" or "switch the hub's guards off" in reason(e_)), (got_, command, e_)))
    readme_ = (HUB / "README.md").read_text()
    attempt("I README: the person turns the feature off in Settings, a nested claude -p runs without the hooks, stopping the hub only makes the guards refuse",
            lambda: ("The person turns the feature off in Settings" in readme_ and "runs\nwithout the orchestrator's hooks" in readme_.replace("runs without", "runs\nwithout")
                     and "only makes the guards\nrefuse" in readme_.replace("guards refuse", "guards\nrefuse"), ""))

    # J. the last confirm: a request's address in a file; loopback in other spellings
    (APP / "req.cfg").write_text('url = "http://127.0.0.1:8670/api/orch/cccc0001/plan"\nheader = "Tailscale-User-Login: you@example.com"\ndata = "{}"\n')
    (APP / "other.cfg").write_text('url = "http://example.com/"\n')
    (APP / "keyed.cfg").write_text(f'url = "file://{STATE}/orch-key"\n')
    for label, command, want, said in (
            ("curl -K a file holding the hub's address", "curl -s -K req.cfg", "ask", "calls the hub as you"),
            ("curl --config", "curl --config req.cfg", "ask", "calls the hub as you"),
            ("curl -sK (a cluster)", "curl -sK req.cfg", "ask", "calls the hub as you"),
            ("wget -i", "wget -i req.cfg", "ask", "calls the hub as you"),
            ("curl -K a file it can't read", "curl -K missing.cfg", "ask", "in a file the hub can't read"),
            ("curl -K - fed by a command it can't follow", "cat req.cfg | curl -K -", "ask", "in a file the hub can't read"),
            ("nc fed from a pipe", "cat req.http | nc 127.0.0.2 80", "ask", "in a file the hub can't read"),
            ("curl -K a file naming the key", "curl -K keyed.cfg", "deny", ""),
            ("curl -K a file with another address", "curl -K other.cfg", "allow", ""),
            ("127.1", "curl -s http://127.1:8670/api/orch/cccc0001/plan", "ask", "calls the hub as you"),
            ("2130706433", "curl -s http://2130706433:8670/api/orch/cccc0001/plan", "ask", "calls the hub as you"),
            ("0x7f000001", "curl -s http://0x7f000001:8670/api/orch/cccc0001/plan", "ask", "calls the hub as you"),
            ("[::1]", "curl -s 'http://[::1]:8670/api/state'", "ask", "calls the hub as you"),
            ("[::ffff:127.0.0.1]", "curl -s 'http://[::ffff:127.0.0.1]:8670/api/state'", "ask", "calls the hub as you"),
            ("0.0.0.0", "curl -s http://0.0.0.0:8670/api/state", "ask", "calls the hub as you"),
            ("LOCALHOST. (case, trailing dot)", "curl -s http://LOCALHOST.:8670/api/state", "ask", "calls the hub as you"),
            ("--connect-to ::127.0.0.1:<port>", "curl -s --connect-to ::127.0.0.1:8670 http://hub.invalid/api/state", "ask", "calls the hub as you"),
            ("another port on localhost still passes", "curl -s http://localhost:3000/health", "allow", ""),
            ("another port on 127.1 still passes", "curl -s http://127.1:3000/health", "allow", "")):
        got_, e_ = bash_says(command, env=AT_HOME, cwd=str(APP))
        attempt(f"J Bash guard: {label} → {want}", lambda: (got_ == want and said in reason(e_), (got_, command, e_)))
    readme_ = (HUB / "README.md").read_text()
    attempt("J README says any program running as you can call the API with your sign-in header, recorded as yours",
            lambda: ("can call the hub's API with your sign-in header" in readme_.replace("\n", " ") and "person-actions.jsonl` as yours" in readme_.replace("\n", " "), ""))

    unserved()
    hub_orch._alive = real_alive
    hub_data.repos_of, hub_data.store_of = projects_were
    check("1 Health: a row says the sessions whose decisions or files were changed outside the hub", "bbbb0001" in json.dumps(hub_orch.health_row() or {}), hub_orch.health_row())

    # ══ evidence: every kind, the contract's shape ══
    rows = evidence()
    kinds = {r["kind"] for r in rows}
    phase1 = {k for k in hub_orch.KINDS if not k.startswith("pr-")}  # the pr- kinds are the tracker's (prs_check.py writes them)
    check("evidence: every phase 1 kind was written", kinds == phase1, sorted(phase1 - kinds))
    allowed = {"at", "kind", "project", "session", "brief", "role", "version", "step", "run", "pr", "by", "text", "more"}
    check("evidence: every line has the contract's keys only, at/kind/project/session/by always, by one of person/hub/reviewer/outside",
          all(set(r) <= allowed and {"at", "kind", "project", "session", "by"} <= set(r) and r["by"] in hub_orch.BY for r in rows), [r for r in rows if not set(r) <= allowed][:2])
    for label, args in (("a project that isn't a name", ("../x", "plan-approved", "s", "person")), ("a kind it doesn't know", ("shop", "made-up", "s", "person")),
                        ("a by it doesn't know", ("shop", "plan-approved", "s", "somebody"))):
        try:
            hub_orch.evidence(STATE, *args)
            check(f"evidence refuses {label}", False)
        except ValueError:
            check(f"evidence refuses {label}", True)

    # ══ the routes ══
    got = hub_orch.route("GET", ["aaaa0005"], {}, {})
    check("GET /api/orch/<sid>: plan (versions, state, overlaps, missing), runs, gates open and answered, the line",
          got["plan"]["state"] == "approved" and got["plan"]["versions"][0]["n"] == 1 and got["plan"]["missing"] == ROLES.missing
          and got["gates"]["answered"][0]["answer"]["words"] == "B, but keep a master switch on top." and got["runs"][0]["worktree"]["gone"], got)
    check("GET of a session that isn't an orchestrator: None (404)", hub_orch.route("GET", ["ffffffff"], {}, {}) is None and hub_orch.route("GET", ["../x"], {}, {}) is None)
    check("POST routes answer: plan, gates/<gate>, runs/<run>/stop, stop",
          hub_orch.route("POST", ["aaaa0007", "gates", c.gates()[0]["id"]], {}, {"words": "B"})["ok"]
          and hub_orch.route("POST", ["aaaa0007", "stop"], {}, {})["ok"])
    check("hub_roles.RUNS: run counts per role, from the runs on disk", hub_orch.run_counts(STATE) == {"designer": 40, "coder": 34, "reviewer": 33}, hub_orch.run_counts(STATE))

    # ══ with the real roles part (hub_roles.py and its four starters), not the fake ══
    hub_orch.ROLES = None
    import hub_roles
    hub_data.repos_of = lambda store: [str(REPO)]
    hub_data.store_of = lambda name: HOME / "agent-memory" / name
    hub_data.prepare()  # wires hub_roles.RUNS
    check("the real hub_roles: on() follows feature_orchestrator (on by default), and RUNS gives the run counts",
          hub_orch.available() and callable(hub_roles.RUNS) and hub_roles.RUNS() == hub_orch.run_counts(STATE))
    started = hub_orch.begin("aaaa0009", "shop", str(REPO), str(REPO), "Add a page.", "acceptEdits", {"roles": ["designer"]})
    r = hub_orch.find(STATE, "aaaa0009")
    kit_roles = json.loads(r.path("roles.json").read_text())
    agents = json.loads(r.path("agents.json").read_text())
    check("the real roles: roles.json has the four starters in the kit's shape, agents.json their compiled definitions",
          set(kit_roles) == {"designer", "coder", "researcher", "reviewer"} and all(set(v) == {"version", "name", "steps"} for v in kit_roles.values())
          and "hub_step.py" in agents["coder"]["prompt"] and agents["coder"].get("isolation") == "worktree", (kit_roles, list(agents)))
    check("the real roles: the Coder works in a worktree (HUB_ISOLATED_AGENTS=coder), and the wish is the roles part's own text, said once",
          "HUB_ISOLATED_AGENTS=coder" in started["env"] and r.path("orchestrator.md").read_text().count("The person ticked these roles") == 1, started["env"])
    script(r, "hub_plan.py", "propose", "-", stdin=json.dumps({"summary": "One Coder", "why": "One piece.", "alone": False,
                                                                "roles": [{"role": "coder", "does": "Builds it", "touches": ["src/"], "done": "tests pass", "after": []}]}))
    hub_orch.decide_plan("aaaa0009", {"action": "approve", "version": 1})
    hook(r, pre("Agent", {"subagent_type": "coder", "prompt": "x"}))
    hook(r, {"hook_event_name": "SubagentStart", "agent_id": "acoder0000000009", "agent_type": "coder", "cwd": str(REPO)})
    code_plan, said_plan = script(r, "hub_step.py", "done", "plan", "--run", "acoder0000000009", "--produced", "small: no wait")
    code_dir, said_dir = script(r, "hub_step.py", "done", "directions", "--run", "acoder0000000009")
    check("wait_if: the Coder's 'plan' step (wait only if it is large) may be passed with done instead of wait",
          code_plan == 0 and code_dir == 1, (said_plan, said_dir))
    for s_ in ("read", "build", "test", "diff"):
        script(r, "hub_step.py", "done", s_, "--run", "acoder0000000009", "--produced", f"{s_} output")
    e = hook(r, {"hook_event_name": "SubagentStop", "agent_id": "acoder0000000009", "stop_hook_active": False, "last_assistant_message": "Done, tests pass."})
    check("wait_if: SubagentStop accepts that step recorded with done: the run is finished", e is None and r.run("acoder0000000009")["end"] == "finished", (e, r.run("acoder0000000009")))
    designer_run = {"id": "adesign000000009", "role": "designer", "version": 1, "row": None, "started": time.time(), "state": "working", "steps": []}
    r.save_run(designer_run)
    code, said = script(r, "hub_step.py", "done", "directions", "--run", "adesign000000009")
    check("a wait step with no wait_if can't be passed with done before the person answered", code == 1 and "waits for the person" in said, said)
finally:
    hub_server.shutdown()
    shutil.rmtree(ROOT, ignore_errors=True)

print(f"--- failures: {fails}")
sys.exit(1 if fails else 0)
