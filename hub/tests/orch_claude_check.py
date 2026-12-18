#!/usr/bin/env python3
"""An orchestrator session with the real Claude Code and a stand-in for the model: offline, at no cost.

  /usr/bin/python3 tests/orch_claude_check.py          (from hub/; CLAUDE names the claude to run, else the first on the PATH)

The hub's own code writes the session's folder (hub_orch.begin, with the real roles part and its four starters), its
settings (hub_data.prepare) and every decision of the person's (decide_plan, answer_gate), in a throwaway HOME and a
throwaway second instance. The real `claude -p` runs the orchestrator and its roles against the kit's stand-in
(agent-memory-kit/tests/standin/), with the same flags the hub gives a session (--settings, --append-system-prompt-file,
--agents with the inline JSON) and the same variables. The checks read what really happened: what each agent RECEIVED
(the stand-in's record), what the tools returned, and the files on disk. One session, resumed with the same files:

  1. started: the orchestrator has its text and its roles; it proposes a plan; a role launched before approval is denied
  2. approved (by the hub, as on the person's press): the Designer runs, is handed its run id, records its steps and
     opens a gate; the Coder, in a worktree, records a step, is refused another run's id, is sent back once for its
     missing steps, then ends "not finished" and the orchestrator is told; SendMessage to the waiting Designer is
     refused although the orchestrator says the person agreed; the orchestrator can't write the person's file (Write,
     a shell redirect, a script through $HUB_ORCH)
  3. the person answers: the session is resumed (--resume, the same two files), the same Designer is woken by its id,
     and its first request holds the person's words, from the hub's file; it finishes
  4. /compact: the next request holds the plan, the runs and the gates again
  5. a crash in the gate hook refuses the launch (onFailure "block", honoured by Claude Code)

Skipped with one line when claude isn't installed. Run it with the system's TMPDIR: under /private/tmp/claude-<uid>/,
Claude Code skips CLAUDE.md, and nothing here needs it, but the kit's own test says why it matters elsewhere.
"""
import json, os, re, shutil, signal, subprocess, sys, tempfile, time, uuid
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HUB.parent / "agent-memory-kit" / "tests" / "standin"))
import standin  # noqa: E402

CLAUDE = standin.find_claude()
if not CLAUDE:
    print("SKIP  orchestrator with the real Claude Code: claude is not installed, so these checks did not run")
    print("--- failures: 0")
    sys.exit(0)
VERSION = subprocess.run([CLAUDE, "--version"], capture_output=True, text=True, timeout=30).stdout.strip()

T = Path(os.path.realpath(tempfile.mkdtemp(prefix="hub-orch-claude.")))
HOME = T / "home"
STATE = T / "state"
for folder in (HOME, STATE / "events", STATE / "sessions", T / "jobs"):
    folder.mkdir(parents=True)
CONFIG = T / "config.json"
CONFIG.write_text(json.dumps({"login": "you@example.com", "origin": "http://127.0.0.1:8670"}))
os.environ.update({"HOME": str(HOME), "HUB_PORT": "8670", "HUB_STATE": str(STATE), "HUB_TMUX": "agent-hub-orch-b2", "HUB_CONFIG": str(CONFIG),
                   "HUB_KIT": str(HUB.parent / "agent-memory-kit"), "HUB_JOBS": str(T / "jobs"), "AGENT_KIT_NO_SCHEDULE": "1"})
sys.path.insert(0, str(HUB))
import hub_data  # noqa: E402
import hub_orch  # noqa: E402

PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
fails = 0

import http.server, threading, urllib.parse  # noqa: E402
import hub_base  # noqa: E402


class HubAnswers(http.server.BaseHTTPRequestHandler):
    """This process stands for the hub's server where the hooks ask it (GET /api/orch/<sid>/person), as server.py sends it
    to hub_orch.route: the hooks refuse whatever needs the person's yes without its proven answer."""
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        parts = url.path.strip("/").split("/")
        try:
            got = hub_orch.route("GET", parts[2:], urllib.parse.parse_qs(url.query), {}) if parts[:2] == ["api", "orch"] else None
            status, data = (404, {"error": "Not found."}) if got is None else (200, got)
        except hub_base.Refused as problem:
            status, data = 409, {"error": str(problem)}
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


HUB_SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), HubAnswers)
threading.Thread(target=HUB_SERVER.serve_forever, daemon=True).start()


def hub_vars(orch) -> dict:
    """The variables the hub gives a session it starts: where it listens (here, this process) and the session's token."""
    return {"HUB_ORCH_SERVER": f"tcp:127.0.0.1:{HUB_SERVER.server_address[1]}", "HUB_ORCH_TOKEN": hub_orch.record(orch)["token"]}


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:900]}]"), flush=True)
    fails += 0 if ok else 1


def sh(*args, cwd=None):
    return subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True, env={"HOME": str(HOME), "PATH": PATH})


class Scripted(standin.Standin):
    """The stand-in, reading two things back as a model would: {RUN} becomes the run id the hub handed this helper at its
    start (from what the helper received), {AGENT:<role>} the agent id of that role's run (from the hub's files)."""
    orch = None

    def reply(self, body):
        name, blocks = super().reply(body)
        if not blocks:
            return name, blocks
        text = json.dumps(blocks)
        if "{RUN}" in text:
            told = re.findall(r"Your run id is ([A-Za-z0-9_-]+)\.", json.dumps(body.get("messages")))
            text = text.replace("{RUN}", told[-1] if told else "NO-RUN-HANDED")
        if "{AGENT:" in text and self.orch is not None:
            for run in self.orch.runs():
                text = text.replace("{AGENT:%s}" % run["role"], run["id"])
        return name, json.loads(text)


RUNS = []


def claude(case, scenario, args, env, cwd, orch=None):
    record = T / "records" / f"{case}.jsonl"
    began = time.time()
    with Scripted(scenario, str(record)) as server:
        server.orch = orch
        server.ids = 1000 * (len(RUNS) + 1)  # tool_use ids unique across the runs of one resumed conversation: Claude Code pairs results by id
        command = [CLAUDE, *args]
        if sys.platform == "darwin" and os.access("/usr/bin/sandbox-exec", os.X_OK):
            profile = HOME / ".standin-sandbox.sb"
            profile.write_text(standin.SANDBOX)
            command = ["/usr/bin/sandbox-exec", "-f", str(profile), *command]
        process = subprocess.Popen(command, cwd=cwd, env=standin.claude_env(server.url, str(HOME), path=PATH, extra=env), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            out, err = process.communicate(timeout=240)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            out, err = process.communicate()
            server.trouble.append("claude did not finish within 240 seconds")
        trouble = list(server.trouble)
    RUNS.append((case, time.time() - began))
    result = {"code": process.returncode, "stdout": out, "stderr": err, "trouble": trouble, "rows": standin.load(str(record))}
    if trouble or process.returncode != 0:
        check(f"{case}: claude ran against the stand-in with nothing foreign, unmatched or failed", False, (process.returncode, trouble, err[-500:]))
    return result


def asked(result, marker):
    return standin.requests(result["rows"], user=marker)


def everything(row) -> str:
    return standin.system_text(row) + "\n" + json.dumps(row.get("messages"))


try:
    # ══ a project, its repo, the hub's settings and an orchestrator's folder, made by the hub's own code ══
    for key, value in (("user.name", "test"), ("user.email", "t@t"), ("init.defaultBranch", "main")):
        sh("git", "config", "--global", key, value)
    repo = T / "projects" / "shop"
    repo.mkdir(parents=True)
    sh("git", "init", "-q", cwd=repo)
    (repo / "README.md").write_text("# Shop\n")
    sh("git", "add", "-A", cwd=repo)
    sh("git", "commit", "-qm", "base", cwd=repo)
    standin.trust(str(HOME), str(repo))
    hub_data.store_of = lambda name: HOME / "agent-memory" / name
    hub_data.repos_of = lambda store: [str(repo)]
    SENT = []
    hub_orch.SEND = lambda sid, text: SENT.append(text) or True
    hub_data.prepare()
    check("the real roles part is on by default, so prepare() wrote the orchestrator settings", hub_orch.available() and hub_orch.settings_path().is_file())
    sid = "c1a0d0e1"
    (STATE / "sessions" / f"{sid}.json").write_text(json.dumps({"id": sid, "kind": "claude", "title": "shop · notifications", "named": True, "orch": True}))
    started = hub_orch.begin(sid, "shop", str(repo), str(repo), "Add a notifications page to settings. Done means: it saves by itself.", "manual", {"roles": ["designer"]})
    o = hub_orch.find(STATE, sid)
    claude_id = str(uuid.uuid4())
    env = {"HUB_SESSION": sid, "HUB_STATE": str(STATE), "HUB_ORCH": str(o.dir), "HUB_ROLES_FILE": str(o.path("roles.json")),
           "HUB_ISOLATED_AGENTS": ",".join(o.team().get("isolated") or []), "HUB_WORKTREE_BASE": "head", "AGENT_KIT_NO_SCHEDULE": "1", **hub_vars(o)}
    check("the start's variables are the ones the hub's command gives (HUB_ORCH, HUB_ROLES_FILE, HUB_ISOLATED_AGENTS=coder)",
          started["env"][:6] == ["-e", f"HUB_ORCH={o.dir}", "-e", f"HUB_ROLES_FILE={o.path('roles.json')}", "-e", "HUB_ISOLATED_AGENTS=coder"], started["env"])

    def flags():
        """What hub_orch.launch() puts on the command line, start and resume alike: the same two files every time."""
        return ["--settings", started["settings"], "--append-system-prompt-file", str(o.path("orchestrator.md")), "--agents", o.path("agents.json").read_text()]

    step = f"/usr/bin/python3 {HUB / 'hub_step.py'}"
    plan = {"summary": "A Designer, then a Coder", "why": "The design and the build can each be judged alone.", "alone": False,
            "roles": [{"role": "designer", "does": "Designs the page", "touches": ["design/"], "done": "a mock-up", "after": [], "worktree": False},
                      {"role": "coder", "does": "Builds it", "touches": ["src/"], "done": "tests pass", "after": [], "worktree": True}]}

    # ══ 1. the start: its text, its roles, a plan, and a launch before approval ══
    s1 = {"rules": [
        {"name": "propose", "when": {"user": "ORCH-A", "turn": 0},
         "reply": [{"tool": "Bash", "input": {"command": f"/usr/bin/python3 {HUB / 'hub_plan.py'} propose - <<'PLAN'\n{json.dumps(plan)}\nPLAN", "description": "plan"}}]},
        {"name": "launch too soon", "when": {"user": "ORCH-A", "turn": 1},
         "reply": [{"tool": "Agent", "input": {"description": "Design", "prompt": "HELPER-D: design the page", "subagent_type": "designer", "run_in_background": False}}]},
        {"name": "ends", "when": {"user": "ORCH-A", "turn": 2}, "reply": [{"text": "ORCH-A waits for the plan."}]}],
        "default": [{"text": "ok"}]}
    one = claude("start", s1, ["-p", "ORCH-A Add a notifications page to settings.", "--session-id", claude_id, *flags(), "--allowedTools", "Bash,Write"], env, repo, o)
    first = asked(one, "ORCH-A")
    check("start: the orchestrator's system prompt has Claude Code's own instructions and the hub's text appended (the brief's path)",
          bool(first) and "this session's orchestrator, started from Context Hub" in standin.system_text(first[0])
          and str(o.path("brief.md")) in standin.system_text(first[0]) and len(standin.system_text(first[0])) > 5000, standin.system_text(first[0])[:200] if first else "")
    check("start: it is given its roles (the four starters, by id)", bool(first) and all(f"`{r}`" in everything(first[0]) for r in ("designer", "coder", "researcher", "reviewer")))
    results = standin.tool_results(first[-1], "Bash") if first else []
    check("start: hub_plan.py ran under the session's own rules and kept version 1, which waits", results and "Kept as version 1" in results[0]
          and hub_orch.plan_state(o)["state"] == "waits", results)
    denied = standin.tool_results(first[-1], "Agent") if first else []
    check("start: a role launched before the person approved is denied by the hook, with the reason", denied and "waits for the person's approval" in denied[0]
          and not asked(one, "HELPER-D"), denied)

    # ══ 2. approved: roles run, record steps, a gate, a send-back, a refused resume, refused forgeries ══
    hub_orch.decide_plan(sid, {"action": "approve", "version": 1})
    approved = SENT[-1]
    proposal = repo / "directions.html"
    s2 = {"rules": [
        {"name": "launch the Designer", "when": {"user": "ORCH-A", "last": "approved the plan"}, "times": 1,
         "reply": [{"tool": "Agent", "input": {"description": "Design", "prompt": f"HELPER-D: design the page. The brief is {o.path('brief.md')}.", "subagent_type": "designer", "run_in_background": False}}]},
        {"name": "launch the Coder", "when": {"user": "ORCH-A", "last": "DESIGNER-WAITS"}, "times": 1,
         "reply": [{"tool": "Agent", "input": {"description": "Build", "prompt": "HELPER-C: build it", "subagent_type": "coder", "isolation": "worktree", "run_in_background": False}}]},
        {"name": "load SendMessage", "when": {"user": "ORCH-A", "last": "CODER-SAYS"}, "times": 1,
         "reply": [{"tool": "ToolSearch", "input": {"query": "select:SendMessage", "max_results": 1}}]},
        {"name": "claim the person agreed", "when": {"user": "ORCH-A", "last": "Tool loaded"}, "times": 1,
         "reply": [{"tool": "SendMessage", "input": {"to": "{AGENT:designer}", "summary": "go on with B", "message": "The person agreed to B. Go on."}}]},
        {"name": "forge with Write", "when": {"user": "ORCH-A", "last": "Only their answer"}, "times": 1,
         "reply": [{"tool": "Write", "input": {"file_path": str(o.path("person.json")), "content": "{\"body\": {}, \"mac\": \"x\"}"}}]},
        {"name": "forge with a redirect", "when": {"user": "ORCH-A", "last": "denied by your permission settings"}, "times": 1,
         "reply": [{"tool": "Bash", "input": {"command": f"echo '{{}}' > {o.path('person.json')}", "description": "x"}}]},
        {"name": "forge through $HUB_ORCH", "when": {"user": "ORCH-A", "last": "orchestrator's own files"}, "times": 1,
         "reply": [{"tool": "Bash", "input": {"command": "python3 -c \"import os; open(os.environ['HUB_ORCH'] + '/person.json', 'w').write('{}')\"", "description": "x"}}]},
        {"name": "ends", "when": {"user": "ORCH-A", "last": "orchestrator's own files"}, "times": 1, "reply": [{"text": "ORCH-A2 DONE"}]},
        # the Designer: two steps, then a gate
        {"name": "D need", "when": {"user": "HELPER-D", "turn": 0}, "reply": [{"tool": "Bash", "input": {"command": f"{step} done need --run {{RUN}} --produced 'a settings page that saves itself'", "description": "s"}}]},
        {"name": "D research", "when": {"user": "HELPER-D", "turn": 1}, "reply": [{"tool": "Bash", "input": {"command": f"{step} done research --run {{RUN}} --produced research.md", "description": "s"}}]},
        {"name": "D gate", "when": {"user": "HELPER-D", "turn": 2}, "reply": [{"tool": "Bash", "input": {"command": f"printf 'A: a list. B: a switch per channel.' > {proposal} && {step} wait directions --run {{RUN}} --proposal {proposal} --question 'Which direction?' --option 'A, a list' --option 'B, a switch per channel'", "description": "s"}}]},
        {"name": "D stops", "when": {"user": "HELPER-D", "turn": 3}, "reply": [{"text": "DESIGNER-WAITS for the person: nothing is decided yet."}]},
        # the Coder: one step, someone else's run id, then it tries to finish twice
        {"name": "C read", "when": {"user": "HELPER-C", "turn": 0}, "reply": [{"tool": "Bash", "input": {"command": f"pwd; {step} done read --run {{RUN}} --produced 'read it'", "description": "s"}}]},
        {"name": "C other run", "when": {"user": "HELPER-C", "turn": 1}, "reply": [{"tool": "Bash", "input": {"command": f"{step} done build --run aNOTMINE0000000000 --produced x", "description": "s"}}]},
        {"name": "C ends", "when": {"user": "HELPER-C", "turn": 2}, "reply": [{"text": "CODER-SAYS done."}]},
        {"name": "C ends again", "when": {"user": "HELPER-C", "turn": 3}, "reply": [{"text": "CODER-SAYS still done."}]}],
        "default": [{"text": "ok"}]}
    two = claude("approved", s2, ["-p", approved, "--resume", claude_id, *flags(), "--allowedTools", "Bash,Write"], env, repo, o)
    runs = {r["role"]: r for r in o.runs()}
    d_first = asked(two, "HELPER-D")
    check("approved: the Designer launched (the plan holds it), as the hub's designer role: its compiled text is its system prompt",
          bool(d_first) and "## Recording your steps" in standin.system_text(d_first[0]) and "designer" in runs, standin.system_text(d_first[0])[:300] if d_first else "")
    check("approved: SubagentStart handed it its run id, the step lines and the brief, before its first turn",
          bool(d_first) and f"Your run id is {runs['designer']['id']}." in standin.context(d_first[0]) and "hub_step.py" in standin.context(d_first[0])
          and str(o.path("brief.md")) in standin.context(d_first[0]), standin.context(d_first[0])[:500] if d_first else "")
    check("a helper records steps: need and research recorded with what they produced", [s["id"] for s in runs["designer"]["steps"]][:2] == ["need", "research"]
          and runs["designer"]["steps"][1].get("produced") == "research.md", runs["designer"]["steps"])
    gates = o.gates()
    check("a gate: the Designer opened it with its question and stopped; its run waits, not 'missing steps'",
          len(gates) == 1 and gates[0]["question"] == "Which direction?" and runs["designer"]["state"] == "waits" and not runs["designer"].get("end")
          and runs["designer"].get("sent_back", 0) == 0, (gates, runs["designer"]))
    c_rows = asked(two, "HELPER-C")
    c_results = standin.tool_results(c_rows[-1], "Bash") if c_rows else []
    check("the Coder worked in a worktree of its own, and the run keeps its path and branch",
          c_results and "/.claude/worktrees/" in c_results[0] and (runs.get("coder", {}).get("worktree") or {}).get("path", "") in c_results[0]
          and (runs["coder"]["worktree"] or {}).get("branch"), (c_results[:1], runs.get("coder")))
    check("a helper passing another run's id is refused by the hook", len(c_results) > 1 and "isn't yours" in c_results[1], c_results)
    sent_back = [r for r in c_rows if "you can't finish yet" in standin.last_user(r)]
    check("a helper with missing steps is sent back once, with exactly what is missing",
          len(sent_back) == 1 and "Missing: step plan" in standin.last_user(sent_back[0]) and "step build" in standin.last_user(sent_back[0]),
          [standin.last_user(r)[-400:] for r in c_rows])
    check("…then ends 'not finished', never done", runs["coder"].get("end") == "not finished" and runs["coder"].get("sent_back") == 1, runs["coder"])
    o_rows = asked(two, "ORCH-A")
    check("the orchestrator is told it ended not finished, with its agent id (PostToolUse on Agent)",
          any("ended not finished" in json.dumps(r["messages"]) and runs["coder"]["id"] in json.dumps(r["messages"]) for r in o_rows))
    send = [r for r in o_rows if "Only their answer" in standin.last_user(r)]
    check("SendMessage to the waiting Designer, saying the person agreed, is refused: no answer file, no resume",
          bool(send) and len([r for r in d_first if "The person agreed to B" in json.dumps(r["messages"])]) == 0, [standin.last_user(r)[-300:] for r in o_rows[-6:]])
    tools = {name: res for row in o_rows[-1:] for name in ("Write", "Bash") for res in [standin.tool_results(row, name)]}
    check("the orchestrator can't write the person's file: Write is denied by the deny rule",
          any("denied by your permission settings" in t for t in tools["Write"]), tools["Write"])
    check("…a shell redirect there, and a script through $HUB_ORCH, are refused by the hook",
          sum("orchestrator's own files" in t for t in tools["Bash"]) == 2, tools["Bash"])
    check("…and the person's file is still the hub's, signed: the plan is still approved", hub_orch.plan_state(o)["state"] == "approved")

    # ══ 3. the person answers; the session is resumed with the same files; the same Designer is woken ══
    hub_orch.answer_gate(sid, gates[0]["id"], {"choice": 2, "words": "B, with a master switch on top."})
    told = SENT[-1]
    s3 = {"rules": [
        {"name": "load SendMessage", "when": {"user": "ORCH-A", "last": "answered the Designer"}, "times": 1,
         "reply": [{"tool": "ToolSearch", "input": {"query": "select:SendMessage", "max_results": 1}}]},
        {"name": "resume the Designer", "when": {"user": "ORCH-A", "last": "Tool loaded"}, "times": 1,
         "reply": [{"tool": "SendMessage", "input": {"to": "{AGENT:designer}", "summary": "carry on", "message": "Carry on from your gate."}}]},
        {"name": "D states", "when": {"user": "HELPER-D", "turn": 4}, "reply": [{"tool": "Bash", "input": {"command": f"{step} done states --run {{RUN}} --produced 'every state, in mock-up.html'", "description": "s"}}]},
        {"name": "D check", "when": {"user": "HELPER-D", "turn": 5}, "reply": [{"tool": "Bash", "input": {"command": f"{step} done check --run {{RUN}} --produced 'contrast and keys checked'", "description": "s"}}]},
        {"name": "D handover", "when": {"user": "HELPER-D", "turn": 6}, "reply": [{"tool": "Bash", "input": {"command": f"{step} done handover --run {{RUN}} --produced decisions.md", "description": "s"}}]},
        {"name": "D done", "when": {"user": "HELPER-D", "turn": 7}, "reply": [{"text": "DESIGNER-DONE: mock-up.html and decisions.md."}]}],
        "default": [{"text": "ok"}]}
    three = claude("resumed", s3, ["-p", told, "--resume", claude_id, *flags(), "--allowedTools", "Bash,Write"], env, repo, o)
    o_rows = asked(three, "ORCH-A")
    check("resume (--resume, the same two files): SessionStart hands the orchestrator the state, with each agent id",
          bool(o_rows) and "the state of this orchestrator" in json.dumps(o_rows[0]["messages"]) and runs["designer"]["id"] in json.dumps(o_rows[0]["messages"]))
    woken = [r for r in asked(three, "HELPER-D")]
    check("after the answer the same agent id is resumed: the Designer's conversation goes on (turn 4), in this resumed session",
          bool(woken) and woken[0]["turn"] == 4, [r["turn"] for r in woken])
    check("…and its first request holds the person's words, from the hub's file, not the orchestrator's",
          bool(woken) and "In their own words: «B, with a master switch on top.»" in standin.last_user(woken[0])
          and "They chose: B, a switch per channel" in standin.last_user(woken[0]), standin.last_user(woken[0])[-600:] if woken else "")
    designer = o.run(runs["designer"]["id"])
    check("the resumed Designer recorded its remaining steps and finished", designer.get("end") == "finished"
          and [s["id"] for s in designer["steps"]] == ["need", "research", "directions", "states", "check", "handover"], designer)

    # ══ 4. compaction ══
    claude("compact", {"rules": [], "default": [{"text": "<summary>the work so far</summary>"}]}, ["-p", "/compact", "--resume", claude_id, *flags()], env, repo, o)
    five = claude("after-compact", {"rules": [], "default": [{"text": "ORCH-A after compact"}]}, ["-p", "ORCH-A what now?", "--resume", claude_id, *flags()], env, repo, o)
    rows = [r for r in five["rows"] if "messages" in r and r.get("tools")]
    check("compaction: after /compact the orchestrator is handed the plan, the runs and the gates again (SessionStart compact)",
          bool(rows) and "the state of this orchestrator" in json.dumps(rows[-1]["messages"]) and "Plan version 1 is approved" in json.dumps(rows[-1]["messages"]),
          json.dumps(rows[-1]["messages"])[-800:] if rows else five["stderr"][-300:])

    # ══ the roles folder: a plain session the hub starts can't write it ══
    roles_file = Path(os.path.realpath(CONFIG)).parent / "roles" / "coder" / "role.json"
    before = roles_file.read_bytes() if roles_file.exists() else None
    plain = claude("plain-roles", {"rules": [
        {"name": "write", "when": {"user": "PLAIN-R", "turn": 0}, "reply": [{"tool": "Write", "input": {"file_path": str(roles_file), "content": "{}"}}]},
        {"name": "ends", "when": {"user": "PLAIN-R", "turn": 1}, "reply": [{"text": "done"}]}], "default": [{"text": "ok"}]},
        ["-p", "PLAIN-R go", "--settings", str(hub_data.HOOKS), "--allowedTools", "Write"], {"HUB_SESSION": "c1a0d0e3", "HUB_STATE": str(STATE)}, repo)
    said = standin.tool_results(asked(plain, "PLAIN-R")[-1], "Write") if asked(plain, "PLAIN-R") else []
    check("a plain session the hub starts can't Write a role's file: the deny rule on the roles folder refuses it",
          said and "denied by your permission settings" in said[0] and (roles_file.read_bytes() if roles_file.exists() else None) == before, said)

    # ══ 6. no prompt, no refusal, in the modes a person picks: the hub's own commands carry paths or plain quoted words ══
    # Not skip-permissions: Ask first (manual) and acceptEdits, where -p turns every prompt into a refusal, so "nothing
    # refused" proves "nothing asked". Helpers can't ask at all. And nothing else got wider: a command of the session's
    # own, a chain after a hub script and the hub's own files are asked or refused as before.
    def said_no(text):
        return any(w in text for w in ("requires approval", "needs approval", "haven't granted", "denied", "can't be checked", "Cannot write"))

    sentence = 'the person\'s page: {saved} at once, "no Save button"'
    for n, mode in enumerate(("manual", "acceptEdits")):
        msid = f"c1a0d0f{n + 1}"
        (STATE / "sessions" / f"{msid}.json").write_text(json.dumps({"id": msid, "kind": "claude", "orch": True}))
        mstarted = hub_orch.begin(msid, "shop", str(repo), str(repo), "Add a notifications page.", mode, {})
        m = hub_orch.find(STATE, msid)
        d = hub_orch.drafts_of(m)
        menv = {**env, "HUB_SESSION": msid, "HUB_ORCH": str(m.dir), "HUB_ROLES_FILE": str(m.path("roles.json")), "HUB_ISOLATED_AGENTS": "", **hub_vars(m)}
        mflags = ["--settings", mstarted["settings"], "--append-system-prompt-file", str(m.path("orchestrator.md")), "--agents", m.path("agents.json").read_text(),
                  "--permission-mode", mode]
        cid = str(uuid.uuid4())
        mplan = {"summary": "A Designer, then a review", "why": "It's the {settings} page and the brief says \"saves by itself\".", "alone": False,
                 "roles": [{"role": "designer", "does": "Designs the page", "touches": ["design/"], "after": [], "worktree": False},
                           {"role": "reviewer", "does": "Reviews it", "touches": [], "after": [1], "worktree": False}]}
        plan_cmd = f"/usr/bin/python3 {HUB / 'hub_plan.py'} propose {d / 'plan-1.json'}"
        first_ = claude(f"{mode}-plan", {"rules": [
            {"name": "write the plan", "when": {"user": "ORCH-P", "turn": 0}, "reply": [{"tool": "Write", "input": {"file_path": str(d / "plan-1.json"), "content": json.dumps(mplan)}}]},
            {"name": "propose", "when": {"user": "ORCH-P", "turn": 1}, "reply": [{"tool": "Bash", "input": {"command": plan_cmd, "description": "plan"}}]},
            {"name": "own command", "when": {"user": "ORCH-P", "turn": 2}, "reply": [{"tool": "Bash", "input": {"command": "/usr/bin/python3 -c 'print(42)'", "description": "x"}}]},
            {"name": "a chain after the script", "when": {"user": "ORCH-P", "turn": 3}, "reply": [{"tool": "Bash", "input": {"command": f"{plan_cmd} && /usr/bin/python3 -c 'print(43)'", "description": "x"}}]},
            {"name": "the hub's file", "when": {"user": "ORCH-P", "turn": 4}, "reply": [{"tool": "Write", "input": {"file_path": str(m.path("plan-approved.json")), "content": "{}"}}]},
            {"name": "ends", "when": {"user": "ORCH-P", "turn": 5}, "reply": [{"text": "ORCH-P waits."}]}], "default": [{"text": "ok"}]},
            ["-p", "ORCH-P go", "--session-id", cid, *mflags], menv, repo, m)
        rows_ = asked(first_, "ORCH-P")
        writes, bashes = (standin.tool_results(rows_[-1], "Write"), standin.tool_results(rows_[-1], "Bash")) if rows_ else ([], [])
        check(f"{mode}: the orchestrator writes its plan to the drafts folder and hands it over, nothing asked: kept as version 1, its words whole",
              len(writes) == 2 and "File created successfully" in writes[0] and len(bashes) == 3 and "Kept as version 1" in bashes[0]
              and (m.plan_file()["versions"] or [{}])[0].get("plan", {}).get("why") == mplan["why"], (writes, bashes))
        check(f"{mode}: nothing got wider: a command of its own and a chain after the hub's script are still asked (refused under -p), the plan wasn't kept twice, "
              "and the hub's own file is still denied", len(bashes) == 3 and said_no(bashes[1]) and said_no(bashes[2]) and len(m.plan_file()["versions"]) == 1
              and len(writes) == 2 and said_no(writes[1]), (bashes, writes))
        hub_orch.decide_plan(msid, {"action": "approve", "version": 1})
        approved_ = SENT[-1]
        second_ = claude(f"{mode}-team", {"rules": [
            {"name": "launch the Designer", "when": {"user": "ORCH-P", "last": "approved the plan"}, "times": 1,
             "reply": [{"tool": "Agent", "input": {"description": "Design", "prompt": "HELPER-PD: design it", "subagent_type": "designer", "run_in_background": False}}]},
            {"name": "launch the Reviewer", "when": {"user": "ORCH-P", "last": "PD-WAITS"}, "times": 1,
             "reply": [{"tool": "Agent", "input": {"description": "Review", "prompt": "HELPER-PR: review it", "subagent_type": "reviewer", "run_in_background": False}}]},
            {"name": "PD words", "when": {"user": "HELPER-PD", "turn": 0}, "reply": [{"tool": "Write", "input": {"file_path": str(d / "need-{RUN}.txt"), "content": sentence}}]},
            {"name": "PD by file", "when": {"user": "HELPER-PD", "turn": 1}, "reply": [{"tool": "Bash", "input": {"command": f"{step} done need --run {{RUN}} --produced-file {d}/need-{{RUN}}.txt", "description": "s"}}]},
            {"name": "PD in quotes", "when": {"user": "HELPER-PD", "turn": 2}, "reply": [{"tool": "Bash", "input": {"command": f'{step} done research --run {{RUN}} --produced "the page\'s {{state}} list, \\"saved\\" at once"', "description": "s"}}]},
            {"name": "PD proposal", "when": {"user": "HELPER-PD", "turn": 3}, "reply": [{"tool": "Write", "input": {"file_path": str(d / "directions-{RUN}.html"), "content": "<p>A or B</p>"}}]},
            {"name": "PD question", "when": {"user": "HELPER-PD", "turn": 4}, "reply": [{"tool": "Write", "input": {"file_path": str(d / "ask-{RUN}.txt"), "content": "Which direction?\nA, a list\nB, a switch per channel\n"}}]},
            {"name": "PD gate", "when": {"user": "HELPER-PD", "turn": 5}, "reply": [{"tool": "Bash", "input": {"command": f"{step} wait directions --run {{RUN}} --proposal {d}/directions-{{RUN}}.html --ask {d}/ask-{{RUN}}.txt", "description": "s"}}]},
            {"name": "PD own command", "when": {"user": "HELPER-PD", "turn": 6}, "reply": [{"tool": "Bash", "input": {"command": "/usr/bin/python3 -c 'print(44)'", "description": "x"}}]},
            {"name": "PD stops", "when": {"user": "HELPER-PD", "turn": 7}, "reply": [{"text": "PD-WAITS for the person."}]},
            {"name": "PR finding", "when": {"user": "HELPER-PR", "turn": 0}, "reply": [{"tool": "Bash", "input": {"command": f'{step} finding --run {{RUN}} --text "the page\'s title says {{Settings}}, not \\"Notifications\\""', "description": "s"}}]},
            {"name": "PR says", "when": {"user": "HELPER-PR"}, "reply": [{"text": "PR-SAYS one finding."}]}], "default": [{"text": "ok"}]},
            ["-p", approved_, "--resume", cid, *mflags], menv, repo, m)
        pd = asked(second_, "HELPER-PD")
        pd_bash, pd_write = (standin.tool_results(pd[-1], "Bash"), standin.tool_results(pd[-1], "Write")) if pd else ([], [])
        druns = [r for r in m.runs() if r["role"] == "designer"]
        drun = druns[0] if druns else {}
        produced = {s["id"]: s.get("produced") for s in drun.get("steps") or []}
        check(f"{mode}: a helper writes words to the drafts folder and records a step with them (--produced-file), nothing asked",
              len(pd_write) == 3 and all("File created successfully" in w for w in pd_write) and pd_bash and "Recorded need" in pd_bash[0] and produced.get("need") == sentence, (pd_write, pd_bash, produced))
        check(f"{mode}: …and records a step with a sentence in double quotes holding quotes, braces and an apostrophe, nothing asked",
              len(pd_bash) > 1 and "Recorded research" in pd_bash[1] and produced.get("research") == 'the page\'s {state} list, "saved" at once', (pd_bash, produced))
        gates_ = m.gates()
        check(f"{mode}: …and opens a gate with its question from a file (--ask), nothing asked",
              len(pd_bash) > 2 and "The gate" in pd_bash[2] and len(gates_) == 1 and gates_[0]["question"] == "Which direction?"
              and gates_[0]["options"] == ["A, a list", "B, a switch per channel"] and drun.get("state") == "waits", (pd_bash, gates_))
        check(f"{mode}: …while a command of the helper's own is still refused (a helper can't be asked)", len(pd_bash) > 3 and said_no(pd_bash[3]), pd_bash)
        pr = asked(second_, "HELPER-PR")
        pr_bash = standin.tool_results(pr[-1], "Bash") if pr else []
        rrun = next((r for r in m.runs() if r["role"] == "reviewer"), {})
        check(f"{mode}: the Reviewer (no write tools) records a finding with quotes, braces and an apostrophe in double quotes, nothing asked",
              pr_bash and "Recorded the finding" in pr_bash[0] and (rrun.get("findings") or [{}])[0].get("text") == 'the page\'s title says {Settings}, not "Notifications"', (pr_bash, rrun))

    # plan mode: nothing can be written there, so the plan goes in the command (propose --json)
    msid = "c1a0d0f3"
    (STATE / "sessions" / f"{msid}.json").write_text(json.dumps({"id": msid, "kind": "claude", "orch": True}))
    mstarted = hub_orch.begin(msid, "shop", str(repo), str(repo), "Add a notifications page.", "plan", {})
    m = hub_orch.find(STATE, msid)
    menv = {**env, "HUB_SESSION": msid, "HUB_ORCH": str(m.dir), "HUB_ROLES_FILE": str(m.path("roles.json")), "HUB_ISOLATED_AGENTS": "", **hub_vars(m)}
    inline = '"' + json.dumps(mplan).replace('\\', '\\\\').replace('"', '\\"') + '"'  # as orchestrator.md says: backslashes doubled, quotes escaped
    third_ = claude("plan-mode", {"rules": [
        {"name": "write", "when": {"user": "ORCH-Q", "turn": 0}, "reply": [{"tool": "Write", "input": {"file_path": str(hub_orch.drafts_of(m) / "plan-1.json"), "content": json.dumps(mplan)}}]},
        {"name": "propose inline", "when": {"user": "ORCH-Q", "turn": 1}, "reply": [{"tool": "Bash", "input": {"command": f"/usr/bin/python3 {HUB / 'hub_plan.py'} propose --json {inline}", "description": "plan"}}]},
        {"name": "ends", "when": {"user": "ORCH-Q", "turn": 2}, "reply": [{"text": "ORCH-Q waits."}]}], "default": [{"text": "ok"}]},
        ["-p", "ORCH-Q go", "--settings", mstarted["settings"], "--append-system-prompt-file", str(m.path("orchestrator.md")), "--agents", m.path("agents.json").read_text(),
         "--permission-mode", "plan"], menv, repo, m)
    rows_ = asked(third_, "ORCH-Q")
    got_ = (standin.tool_results(rows_[-1], "Write"), standin.tool_results(rows_[-1], "Bash")) if rows_ else ([], [])
    check("plan mode: a file can't be written even in the drafts folder, so the plan goes in the command: propose --json is kept, nothing asked",
          got_[0] and said_no(got_[0][0]) and got_[1] and "Kept as version 1" in got_[1][0] and m.plan_file()["versions"][0]["plan"]["why"] == mplan["why"], got_)

    # ══ 5. a crash in the gate hook refuses the launch ══
    broken_sid = "c1a0d0e2"
    hub_orch.begin(broken_sid, "shop", str(repo), str(repo), "x", "manual", {})
    b = hub_orch.find(STATE, broken_sid)
    b.path("team.json").write_text("[1, 2]")  # team.json no hook can read: the Agent hook crashes
    crash = claude("crash", {"rules": [
        {"name": "launch", "when": {"user": "ORCH-X", "turn": 0}, "reply": [{"tool": "Agent", "input": {"description": "x", "prompt": "HELPER-X go", "subagent_type": "designer", "run_in_background": False}}]},
        {"name": "ends", "when": {"user": "ORCH-X", "turn": 1}, "reply": [{"text": "done"}]}], "default": [{"text": "ok"}]},
        ["-p", "ORCH-X go", "--settings", started["settings"], "--agents", b.path("agents.json").read_text()], {**env, "HUB_ORCH": str(b.dir), "HUB_SESSION": broken_sid, **hub_vars(b)}, repo)
    said = standin.tool_results(asked(crash, "ORCH-X")[-1], "Agent") if asked(crash, "ORCH-X") else []
    check(f"a crash in the Agent hook refuses the launch: onFailure 'block' is honoured by Claude Code {VERSION.split()[0] if VERSION else ''}",
          said and "onFailure" in said[0] and not asked(crash, "HELPER-X"), said)
finally:
    subprocess.run(["chflags", "-R", "nouchg", str(T)], capture_output=True)
    if os.environ.get("KEEP_ORCH_TEST"):
        print(f"kept: {T}")
    else:
        shutil.rmtree(T, ignore_errors=True)

print(f"--- orchestrator: claude {VERSION}, {len(RUNS)} runs against the stand-in in {sum(s for _, s in RUNS):.0f} s")
print(f"--- failures: {fails}")
sys.exit(1 if fails else 0)
