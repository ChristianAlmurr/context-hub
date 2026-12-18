#!/usr/bin/env python3
"""A plain session against an orchestrator with roles: the same real tasks, once each way, counted and set side by side.

  python3 eval/orchestrator_proof.py                         a dry run: checks the proof itself, says what a run would do and cost at most
  python3 eval/orchestrator_proof.py --rehearse              both arms on one example task, with the real claude and the kit's stand-in
                                                             for the model (tests/standin/): offline, no cost, proves the harness end to end
  python3 eval/orchestrator_proof.py --run --budget 30       the real thing: starts Claude, and SPENDS MONEY, up to the budget given

The tasks are the person's own, in eval/orchestrator_tasks.json (copy orchestrator_tasks.example.json, which has five
made-up tasks of different shapes on the eval's shop/ repo). Each task: `id`, `prompt` (the person's own words), `repo` (a
path; relative to the tasks file), `done` (what proves it), and optionally `check` (a shell command run in the copy, exit
0 is a pass; `{eval}` is this folder), `patch` (a diff committed in the copy before the session, so the task can be
about it) and `solution` (a folder laid over the copy, so the dry run can show the check passes on a right answer).

Two arms, each session in its own copy of the repo and its own empty home folder:
- "plain": `claude -p` as Context Hub starts a project session: its settings (hub_data.prepare), in a project with the
  memory kit installed.
- "orchestrator": the same, plus what the hub gives an orchestrator, made by the hub's own code in a throwaway instance
  of it (hub_orch.begin with hub_roles.snapshot): its settings with the gate hooks, the orchestrator's text
  (--append-system-prompt-file), its roles (--agents) and HUB_ORCH, HUB_ROLES_FILE, HUB_ISOLATED_AGENTS.

The repo is copied by `git clone --local --no-hardlinks` (what is committed, nothing else), its remote taken away; the
original is never written, and nothing is pushed. A folder that is not a repository of its own is copied and committed.

There is no person in an eval. A plan waits for the person's approval and a role may wait for their answer, so the eval
answers for them, through the hub's own functions for a person's decision (hub_orch.decide_plan, answer_gate): it
approves the plan as proposed and answers a waiting role with one fixed sentence (FIXED), then resumes the session with
what the hub would have told it. No hook is changed. Each such answer is counted and listed in the report: every one is
a place where the person would have been asked.

The hooks believe only a hub that proves its answer (hub_orch.ask_hub, answer_proof), so each session has a hub of its
own (Hub): a process with the hub's code for that session's instance, which holds the person's decisions as the running
hub does, makes the eval's answers above, and answers the hooks' one question (GET /api/orch/<sid>/person, through
hub_orch.route) on a loopback port of its own, for its own session only. hub_orch.begin hands the session that address
and its token, as it does in a hub session. It stops with the session, and the dry run's hook checks, --rehearse and
--run all go through it.

What is compared, per task and arm, is only what can be counted: whether `check` passed, wall time, turns, tokens and
cost as Claude Code's own `--output-format json` result says them (`num_turns`, `usage`, `total_cost_usd`, summed over a
session's rounds), and for the orchestrator the helpers it launched, steps sent back, runs that ended "not finished",
the Reviewer's findings and the eval's answers for the person. The result itself, and what the person would have had
to correct, is theirs to judge: each arm's diff and final report are in the output folder, beside a verdicts.md to fill.
"""
import argparse, contextlib, json, os, re, secrets, shlex, shutil, signal, subprocess, sys, tempfile, time, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
HUB = KIT.parent / "hub"
TASKS = HERE / "orchestrator_tasks.json"
EXAMPLE = HERE / "orchestrator_tasks.example.json"
ARMS = ("plain", "orchestrator")
FIXED = "Choose what you would recommend, and say why."
ROUNDS = 6  # resumes of one orchestrator session after the eval answered for the person
TIMEOUT = 1800  # seconds of one claude run
MODE = "acceptEdits"
# Both arms run as a hub session does: the hub's settings and permission mode (acceptEdits). The hub's own commands and
# its drafts folder are allowed by those settings, so the orchestrator's plans, questions and steps ask nothing. The one
# thing wider than a hub session: in -p no one answers a prompt and a prompt is a refusal, so the commands a person
# would approve to check their work are allowed here, the same in both arms: running Python and its tests, listing, and
# git's read-only verbs. Anything else is refused and counted (permission_denials, "refused tools" in the report).
TOOLS = ("Bash(python3:*),Bash(/usr/bin/python3:*),Bash(pytest:*),Bash(npm test:*),Bash(ls:*),"
         "Bash(git status:*),Bash(git diff:*),Bash(git log:*),Bash(git show:*)")
SIGN_IN = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")  # a home folder of its own has no sign-in: it has to come from here
FIELDS = ("id", "prompt", "repo", "done")
LIMITS = """Five tasks, run once each way, show a large difference or none. They can show that one arm failed a check the other
passed, took several times as long or cost several times as much, or needed the person where the other didn't. They can't
measure a small difference, can't tell a real one from luck (the same task run twice can come out differently), and say
nothing about task shapes that aren't among the five. The eval's answers for the person are a guess at what the person
would say: where a real answer would have changed the work, the orchestrator arm is measured on the eval's answer."""


# ── the tasks ──
def tasks_file(given=None) -> Path:
    return Path(given) if given else TASKS if TASKS.is_file() else EXAMPLE


def load_tasks(path: Path) -> list:
    try:
        tasks = json.loads(path.read_text())
    except (OSError, ValueError) as problem:
        raise SystemExit(f"{path} can't be read as JSON: {problem}")
    if not isinstance(tasks, list) or not tasks:
        raise SystemExit(f"{path} must be a JSON list of tasks.")
    seen = set()
    for task in tasks:
        missing = [key for key in FIELDS if not isinstance(task, dict) or not isinstance(task.get(key), str) or not task[key].strip()]
        if missing:
            raise SystemExit(f"A task in {path} has no {', '.join(missing)}.")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", task["id"]) or task["id"] in seen:
            raise SystemExit(f"Task ids are short lowercase words with dashes, each once: {task['id']!r} isn't.")
        seen.add(task["id"])
        task["repo_path"] = (path.parent / os.path.expanduser(task["repo"])).resolve()
        if not task["repo_path"].is_dir():
            raise SystemExit(f"{task['id']}: its repo {task['repo_path']} isn't a folder.")
        for key in ("patch", "solution"):
            if task.get(key):
                task[f"{key}_path"] = (path.parent / os.path.expanduser(task[key])).resolve()
    return tasks


def asked(task: dict) -> str:
    """What both arms are given: the person's words, then what proves it is done."""
    return f"{task['prompt'].strip()}\n\nDone means: {task['done'].strip()}"


# ── a session's world: its home, its copy of the repo, its hub ──
def home_env(home: Path) -> dict:
    return {"HOME": str(home), "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "en_US.UTF-8", "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
            "AGENT_KIT_NO_SCHEDULE": "1", "GIT_CONFIG_GLOBAL": str(home / ".gitconfig"), "GIT_CONFIG_NOSYSTEM": "1"}


def ran(command, env, cwd=None, given=None) -> str:
    done = subprocess.run(list(map(str, command)), env=env, cwd=cwd, input=given, capture_output=True, text=True, timeout=300)
    if done.returncode != 0:
        raise SystemExit(f"{' '.join(map(str, command[:4]))} failed: {(done.stderr or done.stdout).strip()[-600:]}")
    return done.stdout


def is_repo_top(folder: Path) -> bool:
    done = subprocess.run(["git", "-C", str(folder), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return done.returncode == 0 and os.path.realpath(done.stdout.strip()) == os.path.realpath(folder)


def copy_repo(task: dict, home: Path, env: dict) -> Path:
    """The task's repo, copied into this home. A repository is cloned as committed and has no remote afterwards."""
    project = "t-" + task["id"]
    repo = home / "projects" / project
    repo.parent.mkdir(parents=True, exist_ok=True)
    source = task["repo_path"]
    if is_repo_top(source):
        ran(["git", "clone", "-q", "--local", "--no-hardlinks", source, repo], env)
        for remote in ran(["git", "remote"], env, repo).split():
            ran(["git", "remote", "remove", remote], env, repo)
    else:
        shutil.copytree(source, repo, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        ran(["git", "init", "-q"], env, repo)
        ran(["git", "add", "-A"], env, repo)
        ran(["git", "commit", "-qm", "The repo as it was"], env, repo)
    if task.get("patch_path"):
        ran(["git", "apply", task["patch_path"]], env, repo)
        ran(["git", "add", "-A"], env, repo)
        ran(["git", "commit", "-qm", "The change to review"], env, repo)
    return repo


def prepare(space: Path, task: dict, kit: bool = True) -> tuple:
    """A home with the task's repo in it, as a Context Hub project has it (the memory kit installed). Gives (repo, env, base commit)."""
    home = space / "home"
    home.mkdir(parents=True)
    (home / ".gitconfig").write_text("[user]\n\tname = Proof\n\temail = proof@example.invalid\n[init]\n\tdefaultBranch = main\n")
    env = home_env(home)
    repo = copy_repo(task, home, env)
    if kit:
        ran(["sh", KIT / "install-store.sh", repo.name, repo], env)
        ran(["git", "add", "-A"], env, repo)
        if ran(["git", "status", "--porcelain"], env, repo).strip():
            ran(["git", "commit", "-qm", "Add the agent memory kit"], env, repo)
    trust(home, repo)
    return repo, env, ran(["git", "rev-parse", "HEAD"], env, repo).strip()


def trust(home: Path, repo: Path):
    """As accepting Claude Code's trust dialog would: a -p run in an untrusted folder ignores the project's settings."""
    path = home / ".claude.json"
    data = json.loads(path.read_text()) if path.is_file() else {}
    data.setdefault("projects", {}).setdefault(os.path.realpath(repo), {})["hasTrustDialogAccepted"] = True
    path.write_text(json.dumps(data, indent=2))


def instance(space: Path, home: Path) -> dict:
    """A throwaway second instance of the hub for one session: its HUB_* variables, and its home. Not its port: the
    instance's process (Hub) takes that from the listener it opens."""
    hub = space / "hub"
    for folder in ("state", "jobs"):
        (hub / folder).mkdir(parents=True, exist_ok=True)
    (hub / "config.json").write_text("{}\n")
    return {**home_env(home), "HUB_STATE": str(hub / "state"), "HUB_TMUX": f"orch-proof-{secrets.token_hex(3)}",
            "HUB_CONFIG": str(hub / "config.json"), "HUB_KIT": str(KIT), "HUB_JOBS": str(hub / "jobs")}


class Hub:
    """That instance of the hub, for as long as one session runs: a process of its own (the hub reads its instance at
    import, and keeps the person's decisions in memory, as the running hub does), which runs the hub's own functions
    when the eval asks (call) and answers the hooks' question on loopback (serve_hooks). Stopped with the session."""

    def __init__(self, inst: dict):
        self.log = Path(inst["HUB_STATE"]).parent / "hub.log"
        with open(self.log, "w") as log:
            self.process = subprocess.Popen(["/usr/bin/python3", str(Path(__file__).resolve()), "--hub-serve"], env=inst, stdin=subprocess.PIPE,
                                            stdout=subprocess.PIPE, stderr=log, text=True)
        self.address = self.reply("start")["listening"]

    def reply(self, action: str) -> dict:
        import select
        ready = select.select([self.process.stdout], [], [], 300)[0]
        line = self.process.stdout.readline() if ready else ""
        try:
            got = json.loads(line)
        except ValueError:
            got = {"failed": (self.log.read_text() if self.log.is_file() else "").strip()[-800:] or ("no answer in 300 seconds" if not ready else "it stopped")}
        if "failed" in got:
            raise SystemExit(f"The hub's {action} failed: {got['failed']}")
        return got

    def call(self, action: str, **given) -> dict:
        self.process.stdin.write(json.dumps([action, given]) + "\n")
        self.process.stdin.flush()
        return self.reply(action)

    def close(self):
        if self.process.poll() is None:
            with contextlib.suppress(OSError):
                self.process.stdin.close()  # its end of the line: it stops listening and ends
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def serve_hooks():
    """The instance's process (Hub). Its one listener, on a loopback port of its own, answers the hooks' question (GET
    /api/orch/<sid>/person, hub_orch.route, with the hub's proof) for the sessions begun in this process and nothing
    else; HUB_PORT is set to it before the hub is imported, so hub_orch.begin hands the session that address and its
    token. The eval's requests come one JSON line at a time on stdin, and each answer is one line on stdout; when stdin
    closes, the listener stops and so does the process."""
    import http.server, threading, traceback, urllib.parse
    control, replies = os.fdopen(os.dup(0), "r"), os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)  # what the hub runs reads nothing of the eval's requests
    os.dup2(2, 1)  # and what it prints goes to the log, never among the answers
    ours, told = set(), []

    class Hooks(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            parts = url.path.strip("/").split("/")
            try:
                got = None
                if len(parts) == 4 and parts[:2] == ["api", "orch"] and parts[2] in ours and parts[3] == "person":
                    got = hub_orch.route("GET", parts[2:], urllib.parse.parse_qs(url.query), {})
                status, data = (404, {"error": "Not found."}) if got is None else (200, got)
            except hub_base.Refused as problem:
                status, data = 409, {"error": str(problem)}
            except Exception:
                status, data = 500, {"error": "The eval's hub failed."}
                traceback.print_exc()
            raw = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    listener = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hooks)
    os.environ["HUB_PORT"] = str(listener.server_address[1])
    sys.path.insert(0, str(HUB))
    import hub_base, hub_data, hub_orch
    hub_orch.SEND = lambda sid, text: told.append(text) or True  # what the hub would have pasted into the session: the eval resumes with it
    threading.Thread(target=listener.serve_forever, daemon=True).start()
    print(json.dumps({"listening": hub_orch.server_address()}), file=replies)
    try:
        for line in control:
            try:
                action, given = json.loads(line)
                told.clear()  # what the hub tells the session in answer to this request, and only that
                out = serve_hub(hub_data, hub_orch, action, given, ours, told)
            except BaseException as problem:  # the eval is told, and the hub goes on for its next request
                if isinstance(problem, KeyboardInterrupt):
                    raise
                out = {"failed": traceback.format_exc()[-800:]}
            print(json.dumps(out), file=replies)
    finally:
        listener.shutdown()
        listener.server_close()


def serve_hub(hub_data, hub_orch, action: str, given: dict, ours: set, told: list) -> dict:
    """In the throwaway instance's process (Hub): the hub's own code for a start, and for what only the person decides."""
    state = Path(os.environ["HUB_STATE"])
    if action == "prepare":
        hub_data.prepare()
        return {"plain": str(hub_data.HOOKS), "on": hub_orch.available()}
    if action == "begin":
        hub_data.prepare()
        if not hub_orch.available():
            return {"error": "The hub's orchestrator is switched off in this instance."}
        ours.add(given["sid"])
        got = hub_orch.begin(given["sid"], given["project"], given["repo"], given["repo"], given["task"], given["mode"], {})
        o = hub_orch.find(state, given["sid"])
        pairs = dict(item.split("=", 1) for item in got["env"][1::2])
        return {"plain": str(hub_data.HOOKS), "settings": got["settings"], "env": pairs, "dir": str(o.dir), "missing": got.get("missing") or [],
                "text": str(o.path("orchestrator.md")), "agents": str(o.path("agents.json")), "roles": str(o.path("roles.json"))}
    if action == "decide":
        return eval_decide(hub_orch, state, given["sid"], told)
    if action == "counts":
        return counts(hub_orch, state, given["sid"])
    if action == "prove":
        ours.add(given["sid"])
        return prove_eval_mode(hub_data, hub_orch, state, given, told)
    raise SystemExit(f"no such hub call: {action}")


def eval_decide(hub_orch, state: Path, sid: str, told: list) -> dict:
    """The eval's answers where the person would be asked, through the hub's functions for the person's decision: every
    open need (hub_orch.needs), oldest first, each one counted: the plan approved as proposed, a role's question answered
    with FIXED. {"answered": []} when nothing waits."""
    o = hub_orch.find(state, sid)
    if o is None:
        return {"answered": [], "line": "no orchestrator folder"}
    answered = []
    for need in hub_orch.needs(o):
        if need["kind"] == "plan":
            hub_orch.decide_plan(sid, {"action": "approve", "version": need["version"]})
            answered.append({"kind": "plan", "role": None, "step": None, "asked": need["asking"], "answer": f"approved plan version {need['version']} as proposed"})
        else:
            hub_orch.answer_gate(sid, need["gate"], {"words": FIXED})
            answered.append({"kind": "gate", "role": need.get("role"), "step": need.get("step"), "asked": need["asking"], "answer": FIXED})
    return {"answered": answered, "tell": told, "line": hub_orch.line(o)}


def counts(hub_orch, state: Path, sid: str) -> dict:
    """What the orchestrator's folder and the evidence say happened: counted, never judged."""
    o = hub_orch.find(state, sid)
    if o is None:
        return {}
    runs = o.runs()
    evidence = [row for row in hub_orch.lines_of(state / "evidence" / f"{o.meta.get('project', '')}.jsonl") if row.get("session") == sid]
    return {"plan": hub_orch.plan_state(o)["state"], "helpers": len(runs), "roles": [run.get("role") for run in runs],
            "sent_back": sum(int(run.get("sent_back") or 0) for run in runs),
            "not_finished": sum(bool(run.get("end")) and run.get("end") != "finished" for run in runs),  # only "finished" is done
            "resumed": sum(row.get("kind") == "run-resumed" for row in evidence),
            "still_working": sum(not run.get("end") for run in runs),
            "findings": sum(row.get("kind") == "review-finding" for row in evidence),
            "gates": len(o.gates())}


def prove_eval_mode(hub_data, hub_orch, state: Path, given: dict, told: list) -> dict:
    """Offline, as hub/tests/orch_check.py does: the eval's answers are decisions the hub's own hooks accept."""
    hub_data.prepare()
    sid = given["sid"]
    got = hub_orch.begin(sid, given["project"], given["repo"], given["repo"], given["task"], given["mode"], {})
    o = hub_orch.find(state, sid)
    # The session's own environment and hooks, exactly as hub_orch.begin hands them to claude: nothing here is built by hand,
    # so a change in the hub's start shows up as behaviour (a launch refused or allowed), not as a shape to keep in step.
    env = {"HOME": os.environ["HOME"], "PATH": "/usr/bin:/bin", "HUB_STATE": str(state), "HUB_SESSION": sid,
           **dict(item.split("=", 1) for item in got["env"][1::2])}
    settings = json.loads(Path(got["settings"]).read_text())

    def hook(event):
        """Every hook the session's settings give for this event (and tool), run as Claude Code runs them; the first answer."""
        name, tool = event["hook_event_name"], event.get("tool_name", "")
        answer = None
        for entry in (settings.get("hooks") or {}).get(name) or []:
            matcher = entry.get("matcher") or ""
            if matcher and not re.fullmatch(matcher, tool):
                continue
            for h in entry.get("hooks") or []:
                done = subprocess.run(["/bin/sh", "-c", h["command"]], input=json.dumps(event), capture_output=True, text=True, env=env, timeout=60,
                                      cwd=given["repo"])
                if done.returncode == 2:
                    return {"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": done.stderr}}
                if done.stdout.strip() and answer is None:
                    try:
                        answer = json.loads(done.stdout)
                    except ValueError:
                        pass
        return answer

    def said(answer, key):
        return ((answer or {}).get("hookSpecificOutput") or {}).get(key) or ""

    def pre(tool, tool_input, agent=None, kind=None):
        event = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input, "cwd": given["repo"], "session_id": "proof"}
        return {**event, "agent_id": agent, "agent_type": kind} if agent else event

    def script(name, *args, stdin=""):
        done = subprocess.run(["/usr/bin/python3", str(HUB / name), *args], input=stdin, capture_output=True, text=True, env=env, timeout=30)
        return done.returncode, (done.stdout + done.stderr).strip()

    plan = {"summary": "A Designer, then a Coder", "why": "The design and the build can each be judged alone.", "alone": False,
            "roles": [{"role": "designer", "does": "Designs the receipt", "touches": ["report.py"], "done": "the receipt's text", "after": [], "worktree": False},
                      {"role": "coder", "does": "Builds it", "touches": ["report.py", "tests/"], "done": "tests pass", "after": [1], "worktree": True}]}
    out = {"files": all(o.path(name).is_file() for name in ("orchestrator.md", "agents.json", "roles.json", "brief.md")),
           "roles": json.loads(o.path("roles.json").read_text()), "agents": sorted(json.loads(o.path("agents.json").read_text()))}
    drafts = hub_orch.drafts_of(o)
    drafts.mkdir(parents=True, exist_ok=True)
    (drafts / "plan-1.json").write_text(json.dumps(plan))
    out["proposed"] = script("hub_plan.py", "propose", str(drafts / "plan-1.json"))
    early = hook(pre("Agent", {"subagent_type": "designer", "prompt": "design", "description": "d"}))
    out["before"] = [said(early, "permissionDecision"), said(early, "permissionDecisionReason")[:160]]
    out["plan_answer"] = eval_decide(hub_orch, state, sid, told)["answered"]
    late = hook(pre("Agent", {"subagent_type": "designer", "prompt": "design", "description": "d"}))
    out["after"] = said(late, "permissionDecision") or "none"
    started = hook({"hook_event_name": "SubagentStart", "agent_id": "aproof0000000001", "agent_type": "designer", "cwd": given["repo"]})
    out["run"] = bool(o.run("aproof0000000001")) and "aproof0000000001" in said(started, "additionalContext")
    proposal = Path(given["repo"]) / "directions.md"
    proposal.write_text("A: a plain list. B: a table with columns.\n")
    for step in ("need", "research"):
        script("hub_step.py", "done", step, "--run", "aproof0000000001")
    (drafts / "ask.txt").write_text("A or B?\nA, a plain list\nB, a table with columns\n")
    out["gate_opened"] = script("hub_step.py", "wait", "directions", "--run", "aproof0000000001", "--proposal", str(proposal), "--ask", str(drafts / "ask.txt"))
    told.clear()
    out["gate_answer"] = eval_decide(hub_orch, state, sid, told)["answered"]
    sent = hook(pre("SendMessage", {"to": "aproof0000000001", "summary": "go on", "message": "Carry on.", "content": "Carry on.", "type": "message"}))
    out["send"] = [said(sent, "permissionDecision"), (said(sent, "updatedInput") or {}).get("message", "") if isinstance(said(sent, "updatedInput"), dict) else ""]
    out["evidence"] = [row.get("kind") + ":" + row.get("by") for row in hub_orch.lines_of(state / "evidence" / f"{given['project']}.jsonl")]
    # Asked as a hook asks, from a process of the session's own: whether the answers above came from this hub, proven.
    done = subprocess.run(["/usr/bin/python3", "-c", "import json, sys; sys.path.insert(0, sys.argv[1]); import hub_orch; "
                           "source, _, why = hub_orch.ask_hub(hub_orch.find(hub_orch.Path(sys.argv[2]), sys.argv[3])); print(json.dumps([source, why]))",
                           str(HUB), str(state), sid], capture_output=True, text=True, env=env, timeout=30)
    try:
        out["source"], out["why"] = json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        out["source"], out["why"] = None, (done.stderr or done.stdout).strip()[-300:]
    return out


# ── one session of one arm ──
def command(argv0: str, text: str, claude_id: str, settings: str, parts: dict, args, budget: float, resume: bool) -> list:
    out = [argv0, "-p", text, "--output-format", "json", "--resume" if resume else "--session-id", claude_id, "--settings", settings,
           "--permission-mode", args.mode, "--allowedTools", args.tools, "--max-budget-usd", f"{budget:.2f}"]
    if parts:
        out += ["--append-system-prompt-file", parts["text"], "--agents", Path(parts["agents"]).read_text()]
    return out + (["--model", args.model] if args.model else [])


def results_of(stdout: str) -> list:
    """Claude Code's own result lines (`-p --output-format json`), as it says them. A run can print more than one: a
    helper's task notification after the main turn ends gets a turn and a result of its own (result_index 1)."""
    found = []
    for line in stdout.splitlines():
        try:
            said = json.loads(line)
        except ValueError:
            continue
        if isinstance(said, dict) and said.get("type") == "result":
            found.append(said)
    return found


def model_usage(said: dict) -> dict:
    """Tokens from Claude Code's modelUsage, every model added up. Unlike `usage`, which has the main conversation's last
    turns only, modelUsage holds the helpers' too (checked against the stand-in's own count in the rehearsal)."""
    out = {"in": 0, "cache_write": 0, "cache_read": 0, "out": 0}
    for model in (said.get("modelUsage") or {}).values() if isinstance(said.get("modelUsage"), dict) else []:
        for key, name in (("in", "inputTokens"), ("cache_write", "cacheCreationInputTokens"), ("cache_read", "cacheReadInputTokens"), ("out", "outputTokens")):
            out[key] += int(model.get(name) or 0) if isinstance(model, dict) else 0
    return out


def session(task: dict, arm: str, args, launch, out: Path) -> dict:
    """One task in one arm, start to end: the copy, the hub's files, claude and its resumes, the check, the diff."""
    space = Path(os.path.realpath(tempfile.mkdtemp(prefix=f"orch-proof-{task['id']}-{arm}.")))
    row = {"task": task["id"], "arm": arm, "rounds": [], "asked": []}
    hub = None
    try:
        repo, env, base = prepare(space, task)
        inst = instance(space, Path(env["HOME"]))
        hub = Hub(inst)
        sid, claude_id = secrets.token_hex(4), str(uuid.uuid4())
        if arm == "orchestrator":
            parts = hub.call("begin", sid=sid, project=repo.name, repo=str(repo), task=asked(task), mode=args.mode)
            if parts.get("error"):
                raise SystemExit(parts["error"])
            if parts["env"].get("HUB_ORCH_SERVER") != hub.address or not parts["env"].get("HUB_ORCH_TOKEN"):
                raise SystemExit(f"hub_orch.begin didn't hand the session the eval's hub ({hub.address}): {parts['env']}")
            settings = parts["settings"]
            run_env = {**env, "HUB_SESSION": sid, "HUB_STATE": inst["HUB_STATE"], "HUB_WORKTREE_BASE": "head", **parts["env"]}
        else:
            parts, settings = None, hub.call("prepare")["plain"]
            run_env = {**env, "HUB_SESSION": sid, "HUB_STATE": inst["HUB_STATE"], "HUB_WORKTREE_BASE": "head"}
        text, spent = asked(task), 0.0
        while True:
            left = args.each - spent
            began = time.time()
            code, stdout, stderr = launch(command("claude", text, claude_id, settings, parts, args, left, bool(row["rounds"])), repo, run_env, arm)
            results = results_of(stdout)
            said = results[-1] if results else {}
            # total_cost_usd and modelUsage are the whole session's so far, a resume's included (Claude Code 2.1.351 restores
            # the cost of the turns it resumes): the last result has the session's total, and a round costs the difference.
            cost = float(said["total_cost_usd"]) if isinstance(said.get("total_cost_usd"), (int, float)) else None
            row["rounds"].append({"seconds": round(time.time() - began, 1), "code": code, "is_error": any(r.get("is_error") for r in results) if results else None,
                                  "turns": sum(int(r.get("num_turns") or 0) for r in results) if results else None, "cost_so_far": cost,
                                  "tokens_so_far": model_usage(said), "results": len(results),
                                  "spawned": sum(int((r.get("subagent_stats") or {}).get("spawned") or 0) for r in results),
                                  "denied": sum(len(r.get("permission_denials") or []) for r in results) if results else None,
                                  "result": "\n\n".join(str(r.get("result") or "") for r in results).strip(),
                                  "stderr": stderr[-400:] if code else "", "said": [{k: v for k, v in r.items() if k != "result"} for r in results]})
            spent = cost if cost is not None and cost >= spent else spent + left  # a cost Claude Code didn't say counts as all it could have been
            if arm == "plain" or len(row["rounds"]) > ROUNDS or args.each - spent < 0.05 or code != 0:
                break
            decided = hub.call("decide", sid=sid)
            if not decided.get("answered"):
                break
            row["asked"] += decided["answered"]
            text = "\n\n".join(decided.get("tell") or []) or "Context Hub: the person answered. Carry on."
        row["counts"] = hub.call("counts", sid=sid) if arm == "orchestrator" else {}
        row["passed"] = passes(task, repo)[0] if task.get("check") else None
        ran(["git", "add", "-A"], env, repo)
        diff = ran(["git", "diff", "--cached", base, "--", ".", ":!.claude/worktrees"], env, repo)
        side = out / task["id"] / arm
        side.mkdir(parents=True, exist_ok=True)
        (side / "diff.patch").write_text(diff)
        (side / "report.md").write_text(final_report(task, arm, row))
    finally:
        if hub is not None:
            hub.close()  # its listener stops with the session
        subprocess.run(["chflags", "-R", "nouchg", str(space)], capture_output=True)  # the store's ORG.md is locked, even here
        if not args.keep:
            shutil.rmtree(space, ignore_errors=True)
    return totals(row)


def totals(row: dict) -> dict:
    rounds = row["rounds"]
    last = rounds[-1] if rounds else {}
    tokens = last.get("tokens_so_far") or {}
    row.update(seconds=round(sum(r["seconds"] for r in rounds)), turns=sum(r["turns"] or 0 for r in rounds),
               cost=None if not rounds or any(r["cost_so_far"] is None for r in rounds) else last["cost_so_far"],
               tokens_in=tokens.get("in", 0) + tokens.get("cache_write", 0), tokens_cached=tokens.get("cache_read", 0), tokens_out=tokens.get("out", 0),
               spawned=sum(r.get("spawned") or 0 for r in rounds), denied=sum(r.get("denied") or 0 for r in rounds),
               ended=bool(rounds) and all(r["code"] == 0 and r["is_error"] is False for r in rounds), auto_answers=len(row["asked"]))
    return row


def final_report(task: dict, arm: str, row: dict) -> str:
    lines = [f"# {task['id']}, {arm}", "", f"The task: {task['prompt']}", "", "## The session's last word", "", (row["rounds"][-1]["result"] if row["rounds"] else "") or "(nothing)"]
    if row["asked"]:
        lines += ["", "## Where the person would have been asked (the eval answered)", ""]
        lines += [f"- {a['kind']}{' (' + a['role'] + ', step ' + str(a['step']) + ')' if a.get('role') else ''}: asked «{a['asked']}», answered «{a['answer']}»" for a in row["asked"]]
    return "\n".join(lines) + "\n"


def passes(task: dict, repo: Path) -> tuple:
    if not task.get("check"):
        return None, ""
    line = task["check"].replace("{eval}", shlex.quote(str(HERE)))
    done = subprocess.run(line, shell=True, cwd=repo, capture_output=True, text=True, timeout=600,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    return done.returncode == 0, ((done.stdout + done.stderr).strip().splitlines() or [""])[-1][:200]


def money(dollars) -> str:
    return "—" if dollars is None else f"{dollars:.2f}" if dollars >= 0.01 or dollars == 0 else f"{dollars:.5f}"


def report(rows: list, tasks: list, out: Path, args, rehearsal: bool = False) -> str:
    """report.md and results.json in `out`, and verdicts.md for the person to fill."""
    head = "| task | arm | check | time (s) | turns | tokens in / cached / out | cost ($) | refused tools | helpers | sent back | not finished | findings | asked the eval |"
    lines = [f"# Plain session against orchestrator{' (a rehearsal with the stand-in: no model, no cost)' if rehearsal else ''}", "",
             f"{time.strftime('%Y-%m-%d %H:%M')}, model {args.model or 'Claude Code default'}, at most ${args.each:g} a session, permission mode {args.mode}.", "",
             "Every number is counted: the check by code, time by the clock; turns, tokens, cost and refused tools (permission_denials) as Claude Code's",
             "own result says them, helpers included; helpers, sent back, not finished and findings from the hub's own files for the session.",
             "Which result is better, and what you would have had to correct, is yours to judge: see each task's folder and fill verdicts.md.", "",
             head, "|" + "---|" * (head.count("|") - 1)]
    for row in rows:
        c = row.get("counts") or {}
        check = "—" if row.get("passed") is None else "passed" if row["passed"] else "failed"
        lines.append(f"| {row['task']} | {row['arm']} | {check}{'' if row.get('ended') else ' (did not end well)'} | {row.get('seconds')} | {row.get('turns')} | "
                     f"{row.get('tokens_in')} / {row.get('tokens_cached')} / {row.get('tokens_out')} | {money(row.get('cost'))} | {row.get('denied')} | "
                     f"{c.get('helpers', '—')} | {c.get('sent_back', '—')} | {c.get('not_finished', '—')} | {c.get('findings', '—')} | {row.get('auto_answers')} |")
    asked = [(row["task"], a) for row in rows for a in row["asked"]]
    lines += ["", f"## Where the person would have been asked: {len(asked)}", "",
              "The eval approved each plan as proposed and answered each waiting role with: «" + FIXED + "»", ""]
    lines += [f"- {task}: {a['kind']}{' (' + str(a.get('role')) + ', step ' + str(a.get('step')) + ')' if a.get('role') else ''}: «{a['asked']}»" for task, a in asked] or ["- none"]
    spent = sum(row["cost"] or 0 for row in rows)
    lines += ["", "## What five tasks can and can't show", "", LIMITS, "", f"Spent: ${spent:.2f} as Claude Code reported it."]
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text("\n".join(lines) + "\n")
    (out / "results.json").write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "model": args.model, "each": args.each, "rows": rows}, indent=1) + "\n")
    verdicts = ["# Your verdicts", "", "For each task, read both folders (diff.patch and report.md) and say:", ""]
    for task in tasks:
        verdicts += [f"## {task['id']}", "", "- Better: plain / orchestrator / the same", "- What I would have had to correct in plain:", "- What I would have had to correct in orchestrator:",
                     "- Would my own answer where the eval answered for me have changed the work?", ""]
    if not (out / "verdicts.md").exists():
        (out / "verdicts.md").write_text("\n".join(verdicts))
    return "\n".join(lines)


# ── the dry run ──
def dry(tasks: list, source: Path, args) -> int:
    wrong = 0

    def said(ok: bool, text: str):
        nonlocal wrong
        wrong += 0 if ok else 1
        print(("ok    " if ok else "WRONG ") + text)

    print(f"Tasks from {source}" + (" (the made-up examples: copy it to orchestrator_tasks.json and put your own five in)" if source == EXAMPLE else "") + ".")
    with tempfile.TemporaryDirectory(prefix="orch-proof.") as made:
        space = Path(os.path.realpath(made))
        try:
            for task in tasks:
                if not task.get("check"):
                    print(f"note  {task['id']}: no check, so the result is yours alone to judge")
                    continue
                repo, env, _ = prepare(space / task["id"], task, kit=False)
                failed, why = passes(task, repo)
                said(failed is False, f"{task['id']}: the check fails on the repo as it is")
                if task.get("solution_path"):
                    shutil.copytree(task["solution_path"], repo, dirs_exist_ok=True)
                    good, why = passes(task, repo)
                    said(good is True, f"{task['id']}: and passes on a right answer" + ("" if good else f" ({why})"))
                else:
                    print(f"note  {task['id']}: no solution given, so nothing shows the check can pass: you vouch for it")
            task = tasks[0]
            repo, env, _ = prepare(space / "hub-files", task)
            sid = secrets.token_hex(4)
            with Hub(instance(space / "hub-files", Path(env["HOME"]))) as hub:
                parts = hub.call("begin", sid=sid, project=repo.name, repo=str(repo), task=asked(task), mode=args.mode)
                plain_settings = hub.call("prepare")["plain"]
            said(parts["env"].get("HUB_ORCH_SERVER") == hub.address and hub.address.startswith("tcp:127.0.0.1:") and bool(parts["env"].get("HUB_ORCH_TOKEN")),
                 f"the session is handed the eval's own hub, on loopback, and its token (HUB_ORCH_SERVER, HUB_ORCH_TOKEN), as hub_orch.begin hands the hub's")
            roles = json.loads(Path(parts["roles"]).read_text()) if parts.get("roles") else {}
            agents = json.loads(Path(parts["agents"]).read_text()) if parts.get("agents") else {}
            said(bool(roles) and set(roles) == set(agents) and all(isinstance(r.get("version"), int) and r.get("steps") for r in roles.values()),
                 f"the orchestrator's roles and agents are the hub's own (hub_roles.snapshot): " + ", ".join(f"{k}@{v.get('version')}" for k, v in roles.items()))
            text = Path(parts["text"]).read_text() if parts.get("text") else ""
            said("hub_plan.py" in text and parts["dir"] in text, "its text is the hub's (hub_orch.compose), naming the session's brief and the plan command")
            plain = command("claude", asked(task), "<session id>", plain_settings, None, args, args.each, False)
            orch = command("claude", asked(task), "<session id>", parts["settings"], parts, args, args.each, False)
            with Hub(instance(space / "hub-files", Path(env["HOME"]))) as hub:
                proof = hub.call("prove", sid=secrets.token_hex(4), project=repo.name, repo=str(repo), task=asked(task), mode=args.mode)
            said(proof["source"] == "hub", "the hooks' question goes to the eval's hub, which answers with the hub's own proof (hub_orch.answer_proof): "
                 f"hub_orch.ask_hub says {proof['source']!r}{'' if proof['source'] == 'hub' else ' (' + str(proof['why'])[:160] + ')'}")
            said(proof["files"] and proof["proposed"][0] == 0 and proof["before"][0] == "deny" and "approval" in proof["before"][1],
                 "with the environment and the hooks hub_orch.begin gives the session, run as Claude Code runs them: a role launched before the person approves is refused")
            said([a["kind"] for a in proof["plan_answer"]] == ["plan"] and proof["after"] != "deny",
                 "the eval's approval (hub_orch.decide_plan), held by the eval's hub as the running hub holds the person's, is a decision those hooks accept: the same launch is allowed")
            said(proof["run"] and proof["gate_opened"][0] == 0 and [a["kind"] for a in proof["gate_answer"]] == ["gate"] and proof["gate_answer"][0]["answer"] == FIXED,
                 "a role that waits gets the eval's fixed answer (hub_orch.answer_gate)")
            said(proof["send"][0] == "allow" and FIXED in proof["send"][1], "and the hook hands that answer to the role when the orchestrator resumes it")
            said("plan-approved:person" in proof["evidence"] and "gate-answered:person" in proof["evidence"],
                 "both are in the evidence as the person's: the report lists each as a place the person would have been asked")
        finally:
            subprocess.run(["chflags", "-R", "nouchg", str(space)], capture_output=True)
    count = len(tasks) * len(ARMS)
    print(f"\nA run would start {count} Claude sessions: {len(tasks)} tasks, {len(ARMS)} arms, once each, at most ${args.each:g} a session"
          f" (--max-budget-usd; an orchestrator's resumes share its session's ${args.each:g}), so ${count * args.each:g} at most.")
    print(f"The default budget is ${count * args.each:g}: python3 eval/orchestrator_proof.py --run --budget {count * args.each:g}")
    print("Each in its own copy of the repo and its own home folder. The plain arm's command:\n")
    print("  " + shlex.join(plain))
    print("\nThe orchestrator arm's (its --agents is the hub's JSON, cut here):\n")
    cut = orch.index("--agents") + 1
    print("  " + shlex.join(orch[:cut]) + " \"$(cat agents.json)\" " + shlex.join(orch[cut + 1:]))
    print(f"\nTo run it: python3 eval/orchestrator_proof.py --run --budget {count * args.each:g}, from agent-memory-kit/, with {' or '.join(SIGN_IN)} set.")
    print("Dry run: no Claude was started and nothing was spent." + (f" {wrong} of the proof's own checks are WRONG: fix those first." if wrong else ""))
    return 1 if wrong else 0


# ── the real run ──
def live(tasks: list, args) -> int:
    count = len(tasks) * len(ARMS)
    if args.budget is None or count * args.each > args.budget:
        raise SystemExit(f"This would start {count} sessions at up to ${args.each:g} each, ${count * args.each:g} in all. Say --budget {count * args.each:g} to allow that, "
                         "or lower --each. Nothing was started.")
    if not any(os.environ.get(key) for key in SIGN_IN):
        raise SystemExit(f"Each session has a home folder of its own, where Claude isn't signed in: set {' or '.join(SIGN_IN)}. Nothing was started.")
    if not shutil.which("claude"):
        raise SystemExit("claude isn't on the PATH. Nothing was started.")
    out = Path(args.out).resolve() if args.out else HERE / "orchestrator-results" / time.strftime("%Y%m%d-%H%M")
    sign = {key: os.environ[key] for key in SIGN_IN if os.environ.get(key)}

    def launch(cmd, repo, env, arm):
        process = subprocess.Popen(cmd, cwd=repo, env={**env, **sign}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, start_new_session=True)
        try:
            stdout, stderr = process.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            stdout, stderr = process.communicate()
            stderr += f"\nstopped after {TIMEOUT} seconds"
        return process.returncode, stdout, stderr

    rows = []
    for index, task in enumerate(tasks):
        for arm in ARMS if index % 2 == 0 else ARMS[::-1]:  # neither arm is always first
            row = session(task, arm, args, launch, out)
            rows.append(row)
            print(f"{task['id']:<16} {arm:<13} {'—' if row['passed'] is None else 'passed' if row['passed'] else 'failed'}"
                  f"{'' if row['ended'] else ' (did not end well)'}  {row['seconds']} s  ${row['cost'] or 0:.2f}  asked the eval {row['auto_answers']}", flush=True)
            if len(rows) == 1 and not row["ended"]:
                report(rows, tasks, out, args)
                raise SystemExit(f"The first session didn't end well, so the rest were not started. See {out}.")
    report(rows, tasks, out, args)
    print(f"\nThe report is {out / 'report.md'}; each task's two diffs and last words are beside it. Fill in {out / 'verdicts.md'}.")
    return 0


# ── the rehearsal: the whole harness, with the real claude and a stand-in for the model ──
def rehearse(tasks: list, args) -> int:
    sys.path.insert(0, str(KIT / "tests" / "standin"))
    import standin
    binary = standin.find_claude()
    if not binary:
        print("SKIP  the rehearsal needs claude, and there is none")
        return 0
    task = next((t for t in tasks if t["id"] == "tiny-fix"), None)
    if task is None:
        raise SystemExit("The rehearsal runs the example task tiny-fix: give --tasks orchestrator_tasks.example.json.")
    hub_step, hub_plan = f"/usr/bin/python3 {HUB / 'hub_step.py'}", f"/usr/bin/python3 {HUB / 'hub_plan.py'}"
    plan = {"summary": "A Researcher first, then I fix it", "why": "Whether pages count from 1 is the question.", "alone": False,
            "roles": [{"role": "researcher", "does": "Finds how pages are counted here", "touches": [], "done": "an answer with its source", "after": [], "worktree": False}]}
    read = lambda turn, marker: {"name": f"read {turn}", "when": {"user": marker, "turn": turn}, "reply": [{"tool": "Read", "input": {"file_path": "{REPO}/paging.py"}}]}
    edit = {"tool": "Edit", "input": {"file_path": "{REPO}/paging.py", "old_string": "start = number * size", "new_string": "start = (number - 1) * size"}}
    scenarios = {
        "plain": {"rules": [read(0, "skips the first items"),
                            {"name": "fix", "when": {"user": "skips the first items", "turn": 1}, "reply": [edit]},
                            {"name": "test", "when": {"user": "skips the first items", "turn": 2}, "reply": [{"tool": "Bash", "input": {"command": "python3 -B -m unittest discover -s tests", "description": "tests"}}]},
                            {"name": "end", "when": {"user": "skips the first items", "turn": 3}, "reply": [{"text": "PLAIN-DONE: pages count from 1 now."}]}],
                  "default": [{"text": "ok"}]},
        "orchestrator": {"rules": [
            # as orchestrator.md asks now: the plan written with Write to the drafts folder, then handed over by its path
            {"name": "write the plan", "when": {"user": "skips the first items", "turn": 0},
             "reply": [{"tool": "Write", "input": {"file_path": "{DRAFTS}/plan-1.json", "content": json.dumps(plan)}}]},
            {"name": "propose", "when": {"user": "skips the first items", "turn": 1},
             "reply": [{"tool": "Bash", "input": {"command": f"{hub_plan} propose {{DRAFTS}}/plan-1.json", "description": "plan"}}]},
            {"name": "waits for the plan", "when": {"user": "skips the first items", "turn": 2}, "reply": [{"text": "ORCH waits for the plan."}]},
            {"name": "launch", "when": {"user": "skips the first items", "last": "approved the plan"}, "times": 1,
             "reply": [{"tool": "Agent", "input": {"description": "Research", "prompt": "HELPER-R: find how pages are counted here", "subagent_type": "researcher", "run_in_background": False}}]},
            {"name": "waits for the answer", "when": {"user": "skips the first items", "last": "RESEARCHER-WAITS"}, "times": 1, "reply": [{"text": "ORCH waits for the person."}]},
            {"name": "read it", "when": {"user": "skips the first items", "last": "answered the Researcher"}, "times": 1, "reply": [{"tool": "Read", "input": {"file_path": "{REPO}/paging.py"}}]},
            {"name": "fix it", "when": {"user": "skips the first items", "last": "def page"}, "times": 1, "reply": [edit]},
            {"name": "load SendMessage", "when": {"user": "skips the first items", "last": "updated"}, "times": 1, "reply": [{"tool": "ToolSearch", "input": {"query": "select:SendMessage", "max_results": 1}}]},
            {"name": "resume the Researcher", "when": {"user": "skips the first items", "last": "Tool loaded"}, "times": 1,
             "reply": [{"tool": "SendMessage", "input": {"to": "{AGENT:researcher}", "summary": "carry on", "message": "Carry on from your question."}}]},
            # the Researcher's question by file (--ask), as hub_step.py asks now
            {"name": "R writes its question", "when": {"user": "HELPER-R", "turn": 0},
             "reply": [{"tool": "Write", "input": {"file_path": "{DRAFTS}/ask-{RUN}.txt", "content": "Do pages count from 1?\nFrom 1\nFrom 0\n"}}]},
            {"name": "R asks", "when": {"user": "HELPER-R", "turn": 1},
             "reply": [{"tool": "Bash", "input": {"command": f"{hub_step} wait question --run {{RUN}} --proposal {{DRAFTS}}/ask-{{RUN}}.txt --ask {{DRAFTS}}/ask-{{RUN}}.txt", "description": "s"}}]},
            {"name": "R stops", "when": {"user": "HELPER-R", "turn": 2}, "reply": [{"text": "RESEARCHER-WAITS for the person."}]},
            {"name": "R gather", "when": {"user": "HELPER-R", "turn": 3}, "reply": [{"tool": "Bash", "input": {"command": f"{hub_step} done gather --run {{RUN}} --produced \"paging.py says pages count from 1\"", "description": "s"}}]},
            # challenge without what it produced: the hub sends the Researcher back once, and it ends "not finished" (counted)
            {"name": "R challenge", "when": {"user": "HELPER-R", "turn": 4}, "reply": [{"tool": "Bash", "input": {"command": f"{hub_step} done challenge --run {{RUN}}", "description": "s"}}]},
            {"name": "R answer", "when": {"user": "HELPER-R", "turn": 5}, "reply": [{"tool": "Bash", "input": {"command": f"{hub_step} done answer --run {{RUN}} --produced \"from 1\"", "description": "s"}}]},
            {"name": "R done", "when": {"user": "HELPER-R", "turn": 6}, "reply": [{"text": "RESEARCHER-DONE: pages count from 1."}]},
            {"name": "R done again", "when": {"user": "HELPER-R", "turn": 7}, "reply": [{"text": "RESEARCHER-DONE, still."}]}],
            "default": [{"text": "ORCH-DONE: fixed, with the Researcher's answer."}]},
    }

    class Scripted(standin.Standin):
        """{RUN}: the run id the hub handed this helper; {AGENT:<role>}: that role's agent id, from the run's files; {REPO}: the copy."""
        orch, repo = None, ""

        def reply(self, body):
            name, blocks = super().reply(body)
            text = json.dumps(blocks).replace("{REPO}", self.repo)
            if self.orch:  # <state>/orch/<sid> -> <state>/drafts/<sid> (hub_orch.drafts_of)
                text = text.replace("{DRAFTS}", str(Path(self.orch).parent.parent / "drafts" / Path(self.orch).name))
            if "{RUN}" in text:
                handed = re.findall(r"Your run id is ([A-Za-z0-9_-]+)\.", json.dumps(body.get("messages")))
                text = text.replace("{RUN}", handed[-1] if handed else "NO-RUN-HANDED")
            if "{AGENT:" in text and self.orch:
                for path in Path(self.orch, "runs").glob("*.json"):
                    run = json.loads(path.read_text())
                    text = text.replace("{AGENT:%s}" % run.get("role"), run.get("id", ""))
            return name, json.loads(text)

    trouble, calls, served = [], [0], {arm: 0 for arm in ARMS}

    def launch(cmd, repo, env, arm):
        calls[0] += 1
        with Scripted(scenarios[arm], str(Path(env["HOME"]) / f"record-{calls[0]}.jsonl")) as server:
            server.orch, server.repo, server.ids = env.get("HUB_ORCH"), str(repo), 1000 * calls[0]
            line = [binary, *cmd[1:]]
            if sys.platform == "darwin" and os.access("/usr/bin/sandbox-exec", os.X_OK):
                profile = Path(env["HOME"]) / ".standin-sandbox.sb"
                profile.write_text(standin.SANDBOX)
                line = ["/usr/bin/sandbox-exec", "-f", str(profile), *line]
            given = {key: value for key, value in env.items() if key not in ("HOME", "PATH")}
            done = subprocess.run(line, cwd=repo, env=standin.claude_env(server.url, env["HOME"], path=env["PATH"], extra=given), stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=300)
            trouble.extend(server.trouble)
        served[arm] += sum(1 for row in standin.load(str(Path(env["HOME"]) / f"record-{calls[0]}.jsonl"))
                           if not row.get("foreign") and str(row.get("path", "")).split("?")[0].endswith("/v1/messages"))
        return done.returncode, done.stdout, done.stderr

    args.each = 5.0
    out = Path(args.out or tempfile.mkdtemp(prefix="orch-proof-rehearsal.")).resolve()
    rows = [session(task, arm, args, launch, out) for arm in ARMS]
    text = report(rows, [task], out, args, rehearsal=True)
    plain, orch = rows
    fails = 0

    def check(label, ok, extra=""):
        nonlocal fails
        fails += 0 if ok else 1
        print(("PASS  " if ok else "FAIL  ") + "orchestrator proof rehearsal: " + label + ("" if ok else f"  [{str(extra)[:700]}]"), flush=True)

    check("the stand-in answered every request, and nothing went elsewhere", not trouble, trouble)
    check("the plain arm ran once, ended well, and its check passed on what it left", len(plain["rounds"]) == 1 and plain["ended"] and plain["passed"] is True, plain)
    check("the orchestrator arm ran three rounds: the start, after the plan's approval, after the Researcher's answer",
          len(orch["rounds"]) == 3 and orch["ended"] and [a["kind"] for a in orch["asked"]] == ["plan", "gate"], orch.get("asked"))
    check("the eval answered for the person twice, through the hub, with its fixed sentence for the role",
          orch["auto_answers"] == 2 and orch["asked"][1]["answer"] == FIXED and orch["asked"][1]["role"] == "researcher", orch["asked"])
    check("counted from the hub's files: one helper (the Researcher), sent back once for a step it left short, ended 'not finished'; plan approved",
          orch["counts"].get("helpers") == 1 and orch["counts"].get("roles") == ["researcher"] and orch["counts"].get("not_finished") == 1
          and orch["counts"].get("sent_back") == 1 and orch["counts"].get("plan") == "approved" and orch["counts"].get("findings") == 0, orch["counts"])
    check("nothing was refused by a permission rule in either arm (Claude Code's permission_denials, counted)",
          plain["denied"] == 0 and orch["denied"] == 0 and all(r["denied"] == 0 for r in plain["rounds"] + orch["rounds"]), (plain["denied"], orch["denied"]))
    check("the orchestrator arm's check passed too", orch["passed"] is True, orch)
    check("turns, tokens and cost are Claude Code's own numbers, read from its result lines, for every round",
          all(isinstance(r["turns"], int) and r["turns"] > 0 and isinstance(r["cost_so_far"], float) and r["tokens_so_far"]["out"] > 0 for r in plain["rounds"] + orch["rounds"]),
          [(r["turns"], r["cost_so_far"], r["tokens_so_far"]) for r in plain["rounds"] + orch["rounds"]])
    check("cost and tokens are the whole session's, helpers and resumes included, counted once: they match the stand-in's own count of requests",
          served["plain"] > 0 and served["orchestrator"] > served["plain"] and all(row["tokens_out"] == 5 * served[row["arm"]] for row in rows)
          and abs(orch["cost"] - plain["cost"] / served["plain"] * served["orchestrator"]) < 1e-6,  # the stand-in answers every request with 5 tokens out
          [(row["arm"], row["tokens_out"], row["cost"], served) for row in rows])
    check("Claude Code's own count of helpers started agrees with the hub's runs", orch["spawned"] == orch["counts"].get("helpers") == 1 and plain["spawned"] == 0,
          (plain["spawned"], orch["spawned"]))
    sides = {arm: (out / task["id"] / arm) for arm in ARMS}
    check("each arm's diff and last word are in the output folder: both diffs hold the fix, and the drafts (outside the copy) are in neither",
          all("+    start = (number - 1) * size" in (sides[arm] / "diff.patch").read_text() for arm in ARMS)
          and "ask-" not in (sides["orchestrator"] / "diff.patch").read_text() and "memory" not in (sides["plain"] / "diff.patch").read_text().split("\n", 1)[0]
          and "PLAIN-DONE" in (sides["plain"] / "report.md").read_text() and FIXED in (sides["orchestrator"] / "report.md").read_text(),
          [(sides[a] / "diff.patch").read_text()[:300] for a in ARMS])
    check("the report has the counted table, the places the person would have been asked, and what five tasks can't show",
          "| tiny-fix | plain | passed |" in text and "| 1 | 1 | 1 | 0 | 2 |" in text and "| tiny-fix | orchestrator | passed |" in text and "## Where the person would have been asked: 2" in text
          and "can't" in text and (out / "verdicts.md").is_file() and json.loads((out / "results.json").read_text())["rows"][1]["auto_answers"] == 2, text[:1500])
    if not args.out:
        shutil.rmtree(out, ignore_errors=True)
    print(f"--- orchestrator proof rehearsal: failures: {fails}")
    return 1 if fails else 0


def main() -> int:
    if sys.argv[1:] == ["--hub-serve"]:
        serve_hooks()
        return 0
    ask = argparse.ArgumentParser(description="A plain session against an orchestrator, on the person's own tasks. A dry run unless --run is given.")
    ask.add_argument("--run", action="store_true", help="start Claude and spend money (needs --budget)")
    ask.add_argument("--rehearse", action="store_true", help="run both arms on the example task tiny-fix against the stand-in: offline, no cost")
    ask.add_argument("--budget", type=float, help="the most the whole run may cost, in dollars")
    ask.add_argument("--each", type=float, default=3.0, help="the most one session may cost, its resumes included, in dollars (3)")
    ask.add_argument("--model", help="the model, else Claude Code's default")
    ask.add_argument("--mode", default=MODE, help=f"the permission mode both arms run in ({MODE})")
    ask.add_argument("--tools", default=TOOLS, help="the tools both arms may use without asking (--allowedTools)")
    ask.add_argument("--tasks", help="the tasks file (orchestrator_tasks.json, else the example)")
    ask.add_argument("--task", action="append", help="only this task (may be given again)")
    ask.add_argument("--out", help="where the report, the diffs and verdicts.md go (eval/orchestrator-results/<date>, by default; not committed)")
    ask.add_argument("--keep", action="store_true", help="keep each session's throwaway home and copy")
    args = ask.parse_args()
    if not (HUB / "hub_orch.py").is_file() or not (HUB / "hub_roles.py").is_file():
        raise SystemExit(f"This compares a plain session with Context Hub's orchestrator, and the hub isn't beside the kit ({HUB}). "
                         "Run it from a checkout that has both. Nothing was started.")
    source = tasks_file(args.tasks if not args.rehearse else (args.tasks or EXAMPLE))
    tasks = [t for t in load_tasks(source) if not args.task or t["id"] in args.task]
    if not tasks or args.each <= 0:
        ask.error("no task of that name" if not tasks else "--each has to be above 0")
    if args.rehearse:
        return rehearse(tasks, args)
    return live(tasks, args) if args.run else dry(tasks, source, args)


if __name__ == "__main__":
    sys.exit(main())
