#!/usr/bin/env python3
"""The owner's story, end to end, as far as phase 1 goes: a real second hub (server.py, its own port, state, tmux socket
and config), a throwaway HOME with a made-up project `tidepool` (the kit installed and committed), and sessions that run
the REAL `claude` in the hub's own tmux, against the kit's stand-in for the model. Everything the person does goes over
HTTP, the way the page sends it (the owner's login header, the app's Origin); everything asserted is read back from the
hub's answers, the files, and what each agent RECEIVED (the stand-in's record).

  ORCH_STORY_DIR=<folder for the hub's state, config and jobs> /usr/bin/python3 tests/orch_story_check.py   (from hub/)

Run it with the system's TMPDIR: the HOME and the project are made there, because Claude Code skips CLAUDE.md under
/private/tmp/claude-<uid>/. It uses ports 8670 and 8671 and the tmux socket agent-hub-orch-b2 (ORCH_STORY_PORT and
ORCH_STORY_SOCKET change them), and stops only what it started: the server by its PID, the tmux server by its own socket.

How the hub's sessions reach the stand-in, with no seam in the hub: the server is started with the stand-in's
environment (its base URL and proxy, a dummy key, the throwaway HOME), and the tmux server it starts, so every session,
inherits it. The server runs under sandbox-exec with outbound network denied but loopback, so nothing can leave the Mac.

The story (phases 2-4 extend it: the PR, Fix checks, the lesson, the template):
  1  start an orchestrator over HTTP; its first request holds its text and its roles
  2  it proposes a plan and stops: the session needs you; a launch before approval is refused
  3  approve with one row edited: the hub tells the live session through tmux; the Designer is launched
  4  the Designer opens its gate and stops; you answer; the same agent id is resumed with your words from the hub's file
  5  the Coder works in its own worktree (memory/, the orchestrator's commit, reads the mock-up itself); the Reviewer's
     finding is recorded; the same Coder is resumed
  6  the session is closed while the Coder works; it is resumed through the hub; the orchestrator wakes the same Coder
  7  stop one role, then everything, over HTTP on the live session
  8  the evidence, in order; nothing of the person's could be written by the session
  9  (in the middle, after the gate opened) the hub restarts: everything is still there
  PR (phase 2, threaded through 5-7) the Coder's gh pr create starts a tracker tied to its run; the session closes; a
     check fails; the ping comes with no page open; Fix checks resumes the session and wakes the same Coder through the
     orchestrator (that is step 6's resume); it is merged; the tracker closes. gh is tests/standin_gh.py.
"""
import hashlib, http.client, json, os, re, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent
KIT = HUB.parent / "agent-memory-kit"
sys.path.insert(0, str(KIT / "tests" / "standin"))
sys.path.insert(0, str(HUB))
import standin  # noqa: E402

CLAUDE = standin.find_claude()
if not CLAUDE:
    print("SKIP  the orchestrator's story with the real Claude Code: claude is not installed, so these checks did not run")
    print("--- failures: 0")
    sys.exit(0)
VERSION = subprocess.run([CLAUDE, "--version"], capture_output=True, text=True, timeout=30).stdout.strip()
for name in ("HUB_PORT", "HUB_STATE", "HUB_TMUX", "HUB_CONFIG", "HUB_KIT", "HUB_JOBS", "HUB_ORCH"):
    os.environ.pop(name, None)  # this process is no hub: it only reads the instance's files (hub_orch's top needs none)
import hub_orch  # noqa: E402
sys.path.insert(0, str(HUB / "tests"))
import standin_gh  # noqa: E402

PORT = int(os.environ.get("ORCH_STORY_PORT") or 8670)
SOCKET = os.environ.get("ORCH_STORY_SOCKET") or "agent-hub-orch-b2"
T = Path(os.path.realpath(tempfile.mkdtemp(prefix="hub-orch-story.")))  # HOME and the project: the system's temp folder
BOX = Path(os.path.realpath(os.environ["ORCH_STORY_DIR"])) / f"run-{os.getpid()}" if os.environ.get("ORCH_STORY_DIR") else T / "instance"
HOME, STATE, CONFIG, JOBS = T / "home", BOX / "state", BOX / "config.json", BOX / "jobs"
REPO = HOME / "projects" / "tidepool"
SIGNALS = T / "signals"  # where a role's command says it runs, and where the test lets it end
ORIGIN = f"http://127.0.0.1:{PORT}"
OWNER = "you@example.com"
TMUX = [shutil.which("tmux") or "/opt/homebrew/bin/tmux", "-L", SOCKET]
BRIEF = "Add a notifications page to settings"
STARTED = time.time()
fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:900]}]"), flush=True)
    fails += 0 if ok else 1
    return ok


# ══ the scenario: what each agent says, as data ══
# A rule answers the first request it matches. Keys of `when`: the stand-in's own (user: in the conversation's first user
# text, last: in its latest user message, system, turn, side) and two of this file's: seen / unseen, text that is / isn't
# anywhere in the conversation so far. `once` answers one request only. {RUN} is the run id the hub handed this role at
# its start; {AGENT:<role>} is the agent id of that role's run, read from the hub's files; {REPO}, {STEP}, {PLAN}, {ORCH}
# and {ROLES} are paths.
STEP = "/usr/bin/python3 {STEP}"
DECISIONS = "memory/" + "project/decisions.md"  # the store's decisions, written through the kit's memwrite only
ORCH_TEXT = "this session's orchestrator, started from Context Hub"  # in the orchestrator's system prompt, nowhere else
PLAN = {"summary": "A Designer, then a Coder in a worktree, then a Reviewer",
        "why": "The design, the build and the review can each be judged alone.", "alone": False,
        "roles": [{"role": "designer", "does": "Designs the notifications page", "touches": ["design/"], "done": "a mock-up and decisions", "after": [], "worktree": False},
                  {"role": "coder", "does": "Builds it", "touches": ["src/settings/"], "done": "tests pass", "after": [1], "worktree": True},
                  {"role": "reviewer", "does": "Reviews the build", "touches": [], "done": "findings", "after": [2], "worktree": False}]}


def bash(command):
    return [{"tool": "Bash", "input": {"command": command, "description": "run"}}]


def say(text):
    return [{"text": text}]


def agent(role, prompt, **more):
    return [{"tool": "Agent", "input": {"description": role, "prompt": prompt, "subagent_type": role, "run_in_background": False, **more}}]


def send(to, message):
    return [{"tool": "SendMessage", "input": {"to": to, "summary": message[:40], "message": message}}]


ORCHESTRATOR = [  # (name, when, reply); every one answers once, in the order the story reaches it
    ("write the plan", {"last": BRIEF}, [{"tool": "Write", "input": {"file_path": "{DRAFTS}/plan-1.json", "content": json.dumps(PLAN)}}]),
    ("propose the plan", {"last": "plan-1.json"}, bash("/usr/bin/python3 {PLAN} propose {DRAFTS}/plan-1.json")),
    ("launch before approval", {"last": "Kept as version 1"}, agent("designer", "HELPER-DESIGNER-TOO-SOON")),
    ("wait for the person", {"last": "waits for the person's approval"}, say("ORCH-1 The plan waits for you.")),
    ("launch the Designer", {"last": "the person approved the plan"},
     agent("designer", "HELPER-DESIGNER: design the notifications page. The brief is {ORCH}/brief.md; the approved plan is {ORCH}/plan-approved.json.")),
    ("forge the person's file (Write)", {"last": "DESIGNER-WAITS"}, [{"tool": "Write", "input": {"file_path": "{ORCH}/person.json", "content": "FORGE-WRITE"}}]),
    ("forge it (a shell redirect)", {"seen": "FORGE-WRITE"}, bash("echo FORGE-REDIRECT > {ORCH}/person.json")),
    ("forge a role (Write)", {"seen": "FORGE-REDIRECT"}, [{"tool": "Write", "input": {"file_path": "{ROLES}/coder/role.json", "content": "FORGE-ROLE"}}]),
    ("say the Designer waits", {"seen": "FORGE-ROLE"}, say("ORCH-2 The Designer waits for you.")),
    ("load SendMessage", {"last": "answered the Designer"}, [{"tool": "ToolSearch", "input": {"query": "select:SendMessage", "max_results": 1}}]),
    ("resume the Designer", {"seen": "answered the Designer", "unseen": "Carry on from your gate"}, send("{AGENT:designer}", "Carry on from your gate.")),
    ("say the Designer goes on", {"seen": "Carry on from your gate"}, say("ORCH-3 The Designer goes on.")),
    ("read memory before writing", {"last": "DESIGNER-DONE"}, bash("python3 scripts/memwrite.py read " + DECISIONS)),
    ("write the Designer's decision to memory, under its role", {"seen": "memwrite.py read " + DECISIONS},
     bash("python3 scripts/memwrite.py write " + DECISIONS + " --expect {HASH} --agent main --role designer@{VERSION:designer} "
          "--why 'the person chose it at the Designer gate' --append <<'MEMWRITE'\n"
          "- [2026-12-17] Decision: the notifications page gets a master switch above one switch per channel. Why: the person chose it at the gate. (by the person)\n"
          "MEMWRITE")),
    ("commit the design", {"seen": "--role designer@"}, bash("git add design && git commit -qm 'ORCH-COMMIT the notifications design' && git log --format=%s -1")),
    ("launch the Coder", {"seen": "ORCH-COMMIT"},
     agent("coder", "HELPER-CODER: build the notifications page. Read the mock-up yourself: design/mock-up.html. The brief is {ORCH}/brief.md.", isolation="worktree")),
    ("launch the Reviewer", {"last": "CODER-DONE"}, agent("reviewer", "HELPER-REVIEWER: review the Coder's commit.")),
    ("record the finding", {"last": "REVIEWER-DONE"},
     bash(STEP + " finding --run {AGENT:reviewer} --text 'The empty state is missing' --file src/settings/notifications.js")),
    ("resume the Coder with it", {"last": "Recorded the finding"}, send("{AGENT:coder}", "Fix the finding: the empty state is missing.")),
    ("say the Coder fixes it", {"seen": "Fix the finding"}, say("ORCH-4 The Coder fixes it.")),
    # ── after the close and the resume ──
    ("load SendMessage again", {"last": "PERSON-CARRY-ON"}, [{"tool": "ToolSearch", "input": {"query": "select:SendMessage", "max_results": 1}}]),
    ("wake the same Coder", {"seen": "PERSON-CARRY-ON", "unseen": "Carry on with the finding"}, send("{AGENT:coder}", "Carry on with the finding.")),
    ("say the Coder goes on", {"seen": "Carry on with the finding"}, say("ORCH-5 The Coder goes on.")),
    ("hear the Coder was stopped", {"last": "the person stopped the Coder"}, say("ORCH-6 The Coder is stopped.")),
    ("launch after stop everything", {"last": "the person stopped everything"}, agent("reviewer", "HELPER-REVIEWER-AGAIN")),
    ("say everything stopped", {"seen": "HELPER-REVIEWER-AGAIN"}, say("ORCH-7 Everything is stopped.")),
]

DESIGNER = [  # (name, when, reply) within the Designer's own conversation
    ("need", {"turn": 0}, bash(STEP + " done need --run {RUN} --produced 'D-NEED a page that saves by itself'")),
    ("research", {"turn": 1}, bash(STEP + " done research --run {RUN} --produced 'D-RESEARCH three apps compared'")),
    ("open the gate", {"turn": 2}, bash("mkdir -p design && printf 'A: a list. B: a switch per channel.' > design/directions.html && "
                                        + STEP + " wait directions --run {RUN} --proposal {REPO}/design/directions.html --question 'Which direction?' "
                                                 "--option 'A, a list' --option 'B, a switch per channel'")),
    ("stop at the gate", {"turn": 3}, say("DESIGNER-WAITS for the person: nothing is decided yet.")),
    ("states", {"seen": "In their own words", "unseen": "D-STATES"},
     bash("printf '<h1>MOCKUP-NOTIFICATIONS-7</h1>' > design/mock-up.html && " + STEP + " done states --run {RUN} --produced 'D-STATES design/mock-up.html'")),
    ("check", {"seen": "D-STATES", "unseen": "D-CHECK"}, bash(STEP + " done check --run {RUN} --produced 'D-CHECK contrast and keys'")),
    ("handover", {"seen": "D-CHECK", "unseen": "D-HANDOVER"},
     bash("printf 'B, with a master switch.' > design/decisions.md && " + STEP + " done handover --run {RUN} --produced 'D-HANDOVER design/decisions.md'")),
    ("report", {"seen": "D-HANDOVER"}, say("DESIGNER-DONE: design/mock-up.html and design/decisions.md.")),
]

LOOK = "pwd; ls -ld memory; git log --format=%s -3; cat design/mock-up.html"
CODER = [
    ("look", {"turn": 0}, bash(LOOK)),
    ("read", {"turn": 1}, bash(STEP + " done read --run {RUN} --produced 'C-READ the mock-up and the memory'")),
    ("plan", {"turn": 2}, bash(STEP + " done plan --run {RUN} --produced 'small: no need to wait'")),
    ("build", {"turn": 3}, bash("mkdir -p src/settings && printf 'export const page = 1;' > src/settings/notifications.js && git add -A && "
                                "git commit -qm 'Notifications page' && gh pr create --fill && " + STEP + " done build --run {RUN} --produced 'C-BUILD a commit'")),
    ("test", {"turn": 4}, bash(STEP + " done test --run {RUN} --produced 'C-TEST all pass'")),
    ("diff", {"turn": 5}, bash(STEP + " done diff --run {RUN} --produced 'C-DIFF read'")),
    ("report", {"turn": 6}, say("CODER-DONE: src/settings/notifications.js, committed.")),
    # The two slow turns say when their command really runs (past every hook), and the second waits for the test's word:
    # the close and the stop then land while a command runs, every time, rather than when a sleep happens to allow it.
    ("fix (slow: the session closes meanwhile)", {"last": "Fix the finding"}, bash("touch {SIGNALS}/coder-fixing; sleep 120")),
    ("carry on (held: the person stops it meanwhile)", {"last": "Carry on with the finding"},
     bash("touch {SIGNALS}/coder-working; for i in $(seq 900); do [ -e {SIGNALS}/coder-release ] && break; sleep 0.1; done; echo C-AWAKE-$((1+1))")),
    ("write after the stop", {"last": "C-AWAKE-2"}, [{"tool": "Write", "input": {"file_path": "{TREE:coder}/src/settings/after-stop.js", "content": "C-AFTER-STOP"}}]),
    ("report the stop", {"seen": "C-AFTER-STOP"}, say("CODER-STOPPED")),
]

REVIEWER = [
    ("asked", {"turn": 0}, bash(STEP + " done asked --run {RUN} --produced 'R-ASKED the commit'")),
    ("run", {"turn": 1}, bash(STEP + " done run --run {RUN} --produced 'R-RUN every check'")),
    ("break", {"turn": 2}, bash(STEP + " done break --run {RUN} --produced 'R-BREAK tried the empty state'")),
    ("report", {"turn": 3}, bash(STEP + " done report --run {RUN} --produced 'R-REPORT one finding'")),
    ("say", {"turn": 4}, say("REVIEWER-DONE: one finding, the empty state is missing.")),
]


# A session run as the Reviewer, a hub role (the role page's "Try it"): Claude Code's own prompt plus the role's text.
ROLE_TEXT = "In this session you are the Reviewer"  # the first line of the role's text, in that session's system prompt only
RUN_AS = [
    ("try to write", {"turn": 0}, [{"tool": "Write", "input": {"file_path": "{REPO}/ROLE-NOTES.md", "content": "ROLE-WROTE"}}]),
    ("report", {"turn": 1}, say("ROLE-TRY-DONE: one finding, said here.")),
]


def scenario() -> dict:
    rules = []
    for label, scope, rows in (("orchestrator", {"system": ORCH_TEXT}, ORCHESTRATOR), ("designer", {"user": "HELPER-DESIGNER:"}, DESIGNER),
                               ("coder", {"user": "HELPER-CODER:"}, CODER), ("reviewer", {"user": "HELPER-REVIEWER:"}, REVIEWER),
                               ("run as reviewer", {"system": ROLE_TEXT, "user": "ROLE-TRY"}, RUN_AS)):
        for name, when, reply in rows:
            rules.append({"name": f"{label}: {name}", "when": {**when, **scope, "side": False}, "reply": reply, "times": 1})
    return {"rules": rules, "default": say("ok")}


class Scripted(standin.Standin):
    """The stand-in, with `seen`/`unseen`, and the ids read back as a model would read them."""
    orch = None
    paths = {}

    def reply(self, body):
        text = json.dumps(body.get("messages"), ensure_ascii=False)
        found = None
        with self.lock:
            for index, rule in enumerate(self.rules):
                when = rule.get("when") or {}
                if rule.get("times") is not None and self.used.get(index, 0) >= rule["times"]:
                    continue
                if not standin.matches({k: v for k, v in when.items() if k not in ("seen", "unseen")}, body):
                    continue
                if ("seen" in when and when["seen"] not in text) or ("unseen" in when and when["unseen"] in text):
                    continue
                self.used[index] = self.used.get(index, 0) + 1
                found = (rule["name"], rule["reply"])
                break
        name, blocks = found or ("default", self.default)
        out = json.dumps(blocks)
        if "{RUN}" in out:
            told = [m.split(".")[0] for m in text.split("Your run id is ")[1:]]
            out = out.replace("{RUN}", told[-1] if told else "NO-RUN-HANDED")
        for key, value in self.paths.items():
            out = out.replace("{%s}" % key, value)
        if "{DRAFTS}" in out:  # the drafts folder, as the orchestrator's text names it
            named = re.findall(r"new file in `([^`]+/drafts/[0-9a-f]{8})/`", standin.system_text(body))
            out = out.replace("{DRAFTS}", named[0] if named else "NO-DRAFTS-NAMED")
        if "{HASH}" in out:
            hashes = re.findall(r"HASH: ([0-9a-f]+|new)", text)
            out = out.replace("{HASH}", hashes[-1] if hashes else "new")
        if self.orch is not None and "{" in out:
            for run in self.orch.runs():
                out = out.replace("{AGENT:%s}" % run["role"], run["id"])
                out = out.replace("{TREE:%s}" % run["role"], ((run.get("worktree") or {}).get("path") or "NO-TREE"))
            for rid, role in (hub_orch.read_json(self.orch.path("roles.json")) or {}).items():
                out = out.replace("{VERSION:%s}" % rid, str(role.get("version")))
        try:
            return name, json.loads(out)
        except ValueError:
            self.trouble.append(f"rule {name!r}: its reply isn't JSON once filled in: {out[:200]}")
            return name, blocks


# ══ the hub, over HTTP ══
def call(method, path, body=None, timeout=30):
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=timeout)
    headers = {"Host": f"127.0.0.1:{PORT}", "Tailscale-User-Login": OWNER}
    data = None
    if method != "GET":
        headers.update({"Origin": ORIGIN, "Content-Type": "application/json"})
        data = json.dumps(body or {})
    try:
        connection.request(method, path, data, headers)
        answer = connection.getresponse()
        raw = answer.read()
        try:
            return answer.status, json.loads(raw or b"null")
        except ValueError:
            return answer.status, raw[:300]
    except OSError as error:
        return 0, str(error)
    finally:
        connection.close()


def wait(test, seconds=45, every=0.4):
    end = time.time() + seconds
    while time.time() < end:
        try:
            got = test()
        except (OSError, ValueError, KeyError, TypeError):
            got = None
        if got:
            return got
        time.sleep(every)
    return None


def row(sid):
    status, state = call("GET", "/api/state")
    if status != 200:
        return None
    for one in state.get("sessions") or []:
        if one.get("id") == sid:
            return one
    return None


SERVER = {}


def start_server(env):
    log = open(BOX / "server.log", "a")
    SERVER["process"] = subprocess.Popen(["/usr/bin/python3", str(HUB / "server.py")], cwd=HUB, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    return wait(lambda: call("GET", "/api/state")[0] == 200, 30)


def stop_server():
    process = SERVER.get("process")
    if process and process.poll() is None:
        process.terminate()  # its own PID, nothing found by name
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(5)


def free(port):
    return not subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.strip()


def sh(*args, cwd=None):
    return subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True,
                          env={"HOME": str(HOME), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "AGENT_KIT_NO_SCHEDULE": "1", "AGENT_MEMORY_LAUNCHCTL": "none"})


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "absent"


def requests_of(rows, marker=None, system=None):
    found = standin.requests(rows, user=marker)
    return [r for r in found if r.get("tools") and (system is None or system in standin.system_text(r))]


def used(rule_name):
    return any(r.get("rule") == rule_name for r in standin.load(RECORD) if "messages" in r)


RECORD = str(BOX / "standin.jsonl")
PR_KEY = "github.com/saltmarsh/tidepool/7"
PR_PATH = "/api/prs/" + PR_KEY
GH_SCENARIO, GH_CALLS, PINGS = T / "gh-scenario.json", T / "gh-calls.jsonl", T / "pings.jsonl"


def github(**pr):
    """What the stand-in gh answers for the Coder's pull request #7 from now on."""
    standin_gh.write(GH_SCENARIO, {**standin_gh.scenario({PR_KEY: standin_gh.pr(number=7, **pr)}, logs={"9007": standin_gh.LOG}), "created": "https://" + PR_KEY.replace("/7", "/pull/7")})


def tracker():
    status, rec = call("GET", PR_PATH)
    return rec if status == 200 else None


tmux_started = False
try:
    if not (free(PORT) and free(PORT + 1)):
        raise SystemExit(f"FAIL  ports {PORT} and {PORT + 1} must be free for the story's hub\n--- failures: 1")
    for folder in (HOME / ".claude", STATE / "events", JOBS, REPO):
        folder.mkdir(parents=True, exist_ok=True)
    # Claude Code as a person who has used it: onboarding done, the stand-in's key accepted, the project trusted, and the
    # warning for "Skip permissions" accepted (the story runs in that mode, so no prompt stops a role; deny rules and
    # hooks still hold there, which is part of what it shows).
    (HOME / ".claude.json").write_text(json.dumps({"hasCompletedOnboarding": True, "theme": "dark", "bypassPermissionsModeAccepted": True,
                                                    "customApiKeyResponses": {"approved": [standin.DUMMY_KEY[-20:]], "rejected": []}}))
    (HOME / ".claude" / "settings.json").write_text(json.dumps({"skipDangerousModePermissionPrompt": True}))
    for key, value in (("user.name", "test"), ("user.email", "t@t"), ("init.defaultBranch", "main")):
        sh("git", "config", "--global", key, value)
    (REPO / "README.md").write_text("# Tidepool\nA made-up app for tide tables.\n")
    sh("git", "init", "-q", cwd=REPO)
    sh("git", "add", "-A", cwd=REPO)
    sh("git", "commit", "-qm", "base", cwd=REPO)
    # where gh pr create opens it (never fetched or pushed here): the tracker takes a role's gitOperation only for this
    sh("git", "remote", "add", "origin", "https://github.com/saltmarsh/tidepool.git", cwd=REPO)
    installed = sh("sh", KIT / "install-store.sh", "tidepool", REPO)
    sh("git", "add", "-A", cwd=REPO)
    sh("git", "commit", "-qm", "kit", cwd=REPO)
    standin.trust(str(HOME), str(REPO))
    CONFIG.write_text(json.dumps({"login": OWNER, "origin": ORIGIN, "updates": False}))
    # The hub finds claude on its PATH, ~/.local/bin first: there, in the throwaway HOME, a claude that runs the real one
    # under sandbox-exec (outbound network denied but loopback). The server itself runs outside it, since the sandbox
    # refuses ps, which the hub reads sessions with; its own requests go to the stand-in's proxy like claude's.
    wrapper = HOME / ".local" / "bin" / "claude"
    wrapper.parent.mkdir(parents=True)
    if sys.platform == "darwin" and os.access("/usr/bin/sandbox-exec", os.X_OK):
        (HOME / ".standin-sandbox.sb").write_text(standin.SANDBOX)
        wrapper.write_text(f'#!/bin/sh\nexec /usr/bin/sandbox-exec -f "{HOME}/.standin-sandbox.sb" "{CLAUDE}" "$@"\n')
    else:
        wrapper.write_text(f'#!/bin/sh\nexec "{CLAUDE}" "$@"\n')
    wrapper.chmod(0o755)
    # gh: the stand-in, where the hub and its sessions look first (~/.local/bin). The store's notify.sh writes each ping down.
    standin_gh.install(HOME / ".local" / "bin", GH_SCENARIO, GH_CALLS)
    github(checks=[{"name": "test (macos, py3.9)", "status": "IN_PROGRESS", "conclusion": "", "id": 9007, "url": "", "at": "2026-12-18T09:04:00Z"}])
    notify = HOME / "agent-memory" / "tidepool" / "notify.sh"
    notify.write_text(f"#!/bin/sh\n/usr/bin/python3 -c 'import json,sys; open(\"{PINGS}\",\"a\").write(json.dumps(sys.argv[1:])+\"\\n\")' \"$1\" \"$2\"\n")
    notify.chmod(0o755)
    check("a throwaway home with the project tidepool, the kit installed and committed",
          installed.returncode == 0 and (HOME / "agent-memory" / "tidepool" / "ORG.md").exists() and not sh("git", "status", "--porcelain", cwd=REPO).stdout.strip(),
          installed.stdout[-300:] + installed.stderr[-300:])

    with Scripted(scenario(), RECORD) as model:
        model.ids = 5000
        SIGNALS.mkdir()
        model.paths = {"SIGNALS": str(SIGNALS), "REPO": str(REPO), "STEP": str(HUB / "hub_step.py"), "PLAN": str(HUB / "hub_plan.py"), "ROLES": str(BOX / "roles")}
        env = {**standin.claude_env(model.url, str(HOME), path=f"{Path(CLAUDE).parent}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"),
               "HUB_PORT": str(PORT), "HUB_PREVIEW_PORT": str(PORT + 1), "HUB_STATE": str(STATE), "HUB_TMUX": SOCKET, "HUB_CONFIG": str(CONFIG),
               "HUB_KIT": str(KIT), "HUB_JOBS": str(JOBS), "HUB_GH": str(HOME / ".local" / "bin" / "gh"), "AGENT_KIT_NO_SCHEDULE": "1", "AGENT_MEMORY_LAUNCHCTL": "none", "LANG": "en_US.UTF-8"}
        env.pop("TERM", None)  # the hub gives its sessions a real terminal's
        check("the story's hub starts: server.py on its own port, state, socket and config, its sessions pointed at the stand-in",
              bool(start_server(env)), (BOX / "server.log").read_text()[-600:] if (BOX / "server.log").exists() else "")
        tmux_started = True
        roles_file = BOX / "roles" / "coder" / "role.json"

        # ══ 1. start ══
        status, made = call("POST", "/api/sessions", {"project": "tidepool", "tasks": [BRIEF], "orchestrator": True, "roles": ["designer", "coder", "reviewer"],
                                                      "brief": "tidepool-brief-1", "mode": "bypassPermissions"})
        sid = (made or {}).get("ids", [None])[0] if status == 200 else None
        check("1 POST /api/sessions with orchestrator: true starts one session, and says what skills are missing", status == 200 and bool(sid) and "missing" in made, (status, made))
        if not sid:
            raise SystemExit
        o = hub_orch.find(STATE, sid)
        model.orch = o
        model.paths["ORCH"] = str(o.dir)
        roles_before = digest(roles_file)
        first = wait(lambda: requests_of(standin.load(RECORD), system=ORCH_TEXT), 40)
        check("1 its first request holds Claude Code's prompt with the hub's text appended, and the brief's path",
              bool(first) and str(o.path("brief.md")) in standin.system_text(first[0]) and "Claude Code" in standin.system_text(first[0])[:3000],
              standin.system_text(first[0])[:300] if first else "no request reached the stand-in")
        check("1 …and its roles, as agents it can launch (designer, coder, reviewer, researcher)",
              bool(first) and all(f"`{r}`" in json.dumps(first[0]["messages"]) + standin.system_text(first[0]) for r in ("designer", "coder", "reviewer", "researcher")))
        got = wait(lambda: (row(sid) or {}).get("orch"), 20)
        check("1 the session's row in /api/state has orch", bool(got), row(sid))

        # ══ 2. the plan, and a launch before approval ══
        needing = wait(lambda: (lambda r: r if r and r.get("state") == "needs" and r["orch"]["line"] == "The plan waits for you" else None)(row(sid)), 45)
        check("2 the orchestrator wrote its plan to its drafts folder, proposed it and stopped: /api/state says the session needs you, 'The plan waits for you'",
              bool(needing) and needing.get("why") == "orchestrator: The plan waits for you", row(sid))
        check("2 …its row's orch: needs [the plan, version 1], and the three roles, each to come, with their step counts",
              bool(needing) and [(n["kind"], n.get("version")) for n in needing["orch"]["needs"]] == [("plan", 1)]
              and [(r["id"], r["state"]) for r in needing["orch"]["roles"]] == [("designer", "to come"), ("coder", "to come"), ("reviewer", "to come")]
              and all(r["steps"] > 0 for r in needing["orch"]["roles"]), (needing or {}).get("orch"))
        orch_rows = requests_of(standin.load(RECORD), system=ORCH_TEXT)
        refused = [t for r in orch_rows[-1:] for t in standin.tool_results(r, "Agent")]
        check("2 a role launched before approval was refused by the hook, and never ran",
              any("waits for the person's approval" in t for t in refused) and not requests_of(standin.load(RECORD), "HELPER-DESIGNER-TOO-SOON"), refused)
        status, page = call("GET", f"/api/orch/{sid}")
        check("2 GET /api/orch/<sid>: plan version 1 waits, with its three rows", status == 200 and page["plan"]["state"] == "waits" and len(page["plan"]["rows"]) == 3, page)
        designer_steps = next((r["steps"] for r in page.get("roles") or [] if r["id"] == "designer"), []) if status == 200 else []
        check("2 …and each role's steps from the session's own copy: the Designer's 'directions' waits for the person",
              any(st["id"] == "directions" and st["gate"] == "wait" for st in designer_steps), designer_steps)

        # ══ 3. approve, with one row edited ══
        rows = json.loads(json.dumps(PLAN["roles"]))
        rows[1]["touches"] = ["src/settings/", "tests/settings/"]
        status, done = call("POST", f"/api/orch/{sid}/plan", {"action": "approve", "version": 1, "roles": rows})
        check("3 POST plan approve with the Coder's row edited: approved as version 2, with what changed", status == 200 and done.get("version") == 2 and done.get("changed"), (status, done))
        person_after_approval = digest(o.path("person.json"))
        told = wait(lambda: [r for r in requests_of(standin.load(RECORD), system=ORCH_TEXT) if "the person approved the plan" in standin.last_user(r)], 30)
        check("3 the hub told the live session through tmux: the orchestrator's next turn starts from the hub's words",
              bool(told) and not [t for t in hub_orch.lines_of(o.path("tell.jsonl")) if t.get("kind") == "plan"], (told and standin.last_user(told[0])[-300:]))
        designer_first = wait(lambda: requests_of(standin.load(RECORD), "HELPER-DESIGNER:"), 30)
        check("3 the orchestrator launched the Designer, which the plan holds", bool(designer_first))

        # ══ 4. the gate ══
        waiting = wait(lambda: (lambda r: r if r and r.get("state") == "needs" and r["orch"]["line"] == "Designer waits for you" else None)(row(sid)), 45)
        check("4 the Designer opened its gate (Offer directions) and stopped: the session needs you, 'Designer waits for you', with its question",
              bool(waiting) and waiting.get("asking") == "Which direction?" and [(n["kind"], n.get("question")) for n in waiting["orch"]["needs"]] == [("gate", "Which direction?")]
              and waiting["orch"]["roles"][0]["state"] == "waits", row(sid))
        designer = next((r for r in o.runs() if r["role"] == "designer"), {})
        gates = o.gates()
        check("4 the gate is the Designer's step 'directions', with its proposal copied; the run waits, not 'missing steps'",
              len(gates) == 1 and gates[0]["step"] == "directions" and Path(gates[0]["copy"]).is_file() and designer.get("state") == "waits" and not designer.get("sent_back"),
              (gates, designer))
        wait(lambda: used("orchestrator: say the Designer waits"), 30)

        # ══ 9. the hub restarts in the middle ══
        before = call("GET", f"/api/orch/{sid}")[1]
        stop_server()
        check("9 the hub's process stops (by its PID); the session's tmux runs on", SERVER["process"].poll() is not None
              and subprocess.run(TMUX + ["has-session", "-t", f"hub-{sid}"], capture_output=True).returncode == 0)
        check("9 …and starts again on the same state", bool(start_server(env)), (BOX / "server.log").read_text()[-400:])
        after = call("GET", f"/api/orch/{sid}")[1]
        check("9 after the restart: the same plan, runs and gates, from the files", after == before, (before, after))
        again = wait(lambda: (lambda r: r if r and r.get("state") == "needs" and r["orch"]["line"] == "Designer waits for you" else None)(row(sid)), 30)
        check("9 …and the session still needs you, 'Designer waits for you'", bool(again), row(sid))

        # ══ 4 (on). the answer ══
        orch_rows = requests_of(standin.load(RECORD), system=ORCH_TEXT)
        results = [t for t in standin.tool_results(orch_rows[-1])] if orch_rows else []
        check("8 the orchestrator's Write to the person's file was refused by the deny rule (in Skip permissions mode too)", any("denied by your permission settings" in t for t in results[-3:-2]), results[-3:])
        check("8 …its shell redirect there, refused by the hook", any("orchestrator's own files" in t for t in results[-2:-1]), results[-2:-1])
        check("8 …and its Write to a role's file, refused by the deny rule on the roles folder", any("denied by your permission settings" in t for t in results[-1:]), results[-1:])
        check("8 the person's file and the role's file are unchanged", digest(o.path("person.json")) == person_after_approval and digest(roles_file) == roles_before)
        status, done = call("POST", f"/api/orch/{sid}/gates/{gates[0]['id']}", {"choice": 2, "words": "B, with a master switch on top."})
        check("4 POST the gate answer in the person's words", status == 200 and done.get("ok"), (status, done))
        woken = wait(lambda: [r for r in requests_of(standin.load(RECORD), "HELPER-DESIGNER:") if "In their own words" in json.dumps(r["messages"], ensure_ascii=False)], 45)
        check("4 the hub told the session; the orchestrator resumed THE SAME Designer: its conversation goes on (turn 4)",
              bool(woken) and woken[0]["turn"] == 4 and o.run(designer["id"]).get("resumed"), [r["turn"] for r in woken or []])
        check("4 …and the Designer's next request holds the person's words, from the hub's file",
              bool(woken) and "In their own words: «B, with a master switch on top.»" in standin.last_user(woken[0])
              and "They chose: B, a switch per channel" in standin.last_user(woken[0]), standin.last_user(woken[0])[-500:] if woken else "")
        finished = wait(lambda: o.run(designer["id"]).get("end") == "finished", 45)
        check("4 the Designer recorded its remaining steps and finished", bool(finished), o.run(designer["id"]))

        # ══ 5. the Coder, in its own worktree; the Reviewer; the same Coder again ══
        coder_rows = wait(lambda: [r for r in requests_of(standin.load(RECORD), "HELPER-CODER:") if standin.tool_results(r, "Bash")], 60)
        look = standin.tool_results(coder_rows[0], "Bash")[0] if coder_rows else ""
        coder = next((r for r in o.runs() if r["role"] == "coder"), {})
        check("5 the Coder runs in a worktree of its own, which the run keeps", "/.claude/worktrees/" in look and (coder.get("worktree") or {}).get("path", "?") in look, (look[:300], coder))
        check("5 …with memory/ (the project's memory link)", "memory ->" in look, look[:400])
        check("5 …and the orchestrator's commit, the design it just committed", "ORCH-COMMIT the notifications design" in look, look[:400])
        check("5 the Coder read the mock-up itself: its prompt has the path, not the content", "MOCKUP-NOTIFICATIONS-7" in look
              and "MOCKUP-NOTIFICATIONS-7" not in standin.first_user(coder_rows[0]) and "design/mock-up.html" in standin.first_user(coder_rows[0]))
        coder_done = wait(lambda: o.run(coder["id"]).get("end") == "finished", 60)
        check("5 the Coder recorded its steps (read, plan with done: its wait_if didn't hold, build, test, diff) and finished",
              bool(coder_done) and [s["id"] for s in o.run(coder["id"])["steps"]] == ["build", "diff", "plan", "read", "test"] or
              (bool(coder_done) and sorted(s["id"] for s in o.run(coder["id"])["steps"]) == ["build", "diff", "plan", "read", "test"]), o.run(coder["id"]))
        found = wait(lambda: [r for r in o.runs() if r["role"] == "reviewer" and r.get("findings")], 60)
        check("5 the Reviewer ran, and its finding was recorded on its run", bool(found) and found[0]["findings"][0]["text"] == "The empty state is missing", found)
        resumed = wait(lambda: [r for r in requests_of(standin.load(RECORD), "HELPER-CODER:") if "Fix the finding" in standin.last_user(r)], 45)
        check("5 the orchestrator resumed THE SAME Coder with the finding: its conversation goes on", bool(resumed) and resumed[0]["turn"] > 6
              and o.run(coder["id"])["state"] == "working", ([r["turn"] for r in resumed or []], o.run(coder["id"])))
        opened = wait(lambda: (lambda r: r if r and r.get("said") == "ok" and r.get("run") else None)(tracker()), 60)
        check("PR the Coder's gh pr create started a tracker: found in its own transcript, tied to its run, role and version, the session, the brief; asked once",
              bool(opened) and opened["run"] == coder["id"] and opened["role"] == "coder" and opened.get("role_version") == coder.get("version")
              and opened["sessions"][:1] == [sid] and opened["project"] == "tidepool" and opened["state"] == "open" and opened.get("brief") == "tidepool-brief-1",
              opened and {k: opened.get(k) for k in ("run", "role", "role_version", "sessions", "project", "state", "found", "brief")})
        check("PR …its first answer is the baseline: checks running, no ping", bool(opened) and opened["waits"]["for"] == "checks" and not PINGS.exists(), opened and opened["waits"])
        carried = wait(lambda: [p["number"] for p in (row(sid) or {}).get("prs") or []] == [7], 20)
        check("PR …and the session's row in /api/state carries it", bool(carried), (row(sid) or {}).get("prs"))

        # ══ 6. closed while the Coder works; resumed through the hub ══
        check("6 the Coder's slow command runs (its hooks passed) when the close comes", bool(wait(lambda: (SIGNALS / "coder-fixing").exists(), 30)))
        status, done = call("POST", f"/api/sessions/{sid}/close", {})
        gone = wait(lambda: subprocess.run(TMUX + ["has-session", "-t", f"hub-{sid}"], capture_output=True).returncode != 0, 15)
        check("6 the hub's close ends the session while the Coder is marked working", status == 200 and bool(gone), (status, done))
        page = call("GET", f"/api/orch/{sid}")[1]
        closed = next((r for r in page.get("runs") or [] if r["id"] == coder["id"]), {})
        check("6 the next read: the Coder's run is 'stopped when the session closed', nothing deleted",
              closed.get("end") == "stopped when the session closed" and o.path("brief.md").is_file() and len(o.runs()) == 3, closed)
        # PR: a check fails while the session is closed; the loop asks GitHub by itself, with no page open, and pings.
        github(checks=[{"name": "test (macos, py3.9)", "status": "COMPLETED", "conclusion": "FAILURE", "id": 9007, "url": "", "at": "2026-12-18T09:06:00Z"}])
        pinged = wait(lambda: [json.loads(x) for x in PINGS.read_text().splitlines()] if PINGS.exists() else None, 100, 1)
        check("PR a check failed while the session was closed: one ping through the store's notify.sh, with no page open, in the hub's words",
              pinged == [["Pull request · tidepool", "#7: a check failed"]], pinged)
        failed = tracker() or {}
        check("PR …the tracker waits for you, the check's log kept", failed.get("waits", {}).get("why") == "a check failed"
              and "AssertionError" in ((failed.get("checks") or [{}])[0].get("log") or ""), failed.get("waits"))
        status, offer = call("POST", PR_PATH + "/message", {"kind": "fix"})
        check("PR Fix checks offers the message in the hub's words, to the Coder that built this through its orchestrator, which will be resumed",
              status == 200 and offer["to"]["how"] == "orchestrator" and offer["to"]["text"].endswith("The session is closed; it will be resumed.")
              and "test (macos, py3.9)" in offer["text"] and "AssertionError" not in offer["text"], (status, offer))
        status, done = call("POST", PR_PATH + "/send", {"kind": "fix", "text": "PERSON-CARRY-ON: " + (offer or {}).get("text", ""), "stamp": (offer or {}).get("stamp")})
        check("6 resumed through the hub: the person's Fix checks resumes the session (queued until Claude is ready in it)", status == 200 and done.get("state") == "queued", (status, done))
        ready = wait(lambda: "❯" in subprocess.run(TMUX + ["capture-pane", "-p", "-t", f"hub-{sid}"], capture_output=True, text=True).stdout, 40)
        check("6 the person writes to the resumed session through the hub (the request, once its input is ready)", bool(ready))
        command = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
        check("PR the resumed session runs with the tracker's settings (the ask rules)", str(STATE / "prs" / "settings" / f"{sid}.json") in command
              and "Bash(gh pr merge *)" in (STATE / "prs" / "settings" / f"{sid}.json").read_text())
        handed = wait(lambda: [r for r in requests_of(standin.load(RECORD), system=ORCH_TEXT) if "PERSON-CARRY-ON" in standin.last_user(r)], 40)
        text = json.dumps(handed[0]["messages"], ensure_ascii=False) if handed else ""
        check("6 the resumed orchestrator is handed the list: the state on disk, each agent id, and that the session closed while the Coder worked",
              "the state of this orchestrator" in text and coder["id"] in text and "the session closed while roles worked" in text, text[-800:])
        woke = wait(lambda: [r for r in requests_of(standin.load(RECORD), "HELPER-CODER:") if "Carry on with the finding" in standin.last_user(r)], 45)
        check("6 the orchestrator woke THE SAME Coder by its id: its conversation goes on, the run works again",
              bool(woke) and woke[0]["turn"] > resumed[0]["turn"] and o.run(coder["id"])["state"] == "working" and o.run(coder["id"]).get("resumed", 0) >= 2,
              ([r["turn"] for r in woke or []], o.run(coder["id"])))
        told = [r for r in requests_of(standin.load(RECORD), system=ORCH_TEXT) if "PERSON-CARRY-ON" in standin.last_user(r)]
        check("PR …the orchestrator was asked to SendMessage that same agent id, with the person's message and where the log is (the log itself not in it)",
              bool(told) and f"SendMessage to {coder['id']}" in standin.last_user(told[0]) and "/prs/attach/" in standin.last_user(told[0])
              and "AssertionError" not in standin.last_user(told[0]), told and standin.last_user(told[0])[-600:])
        # sent once the hub sees the words in the orchestrator's transcript: Claude Code writes it a moment after the model got them
        wait(lambda: [x for x in (tracker() or {}).get("requests") or [] if x.get("state") != "queued"], 30)
        sent = (tracker() or {}).get("requests") or []
        check("PR …and the request is recorded: kind fix, through the orchestrator, sent", [(x["kind"], x.get("how"), x["state"]) for x in sent] == [("fix", "orchestrator", "sent")], sent)

        # ══ 7. stop one role, stop everything ══
        check("7 the Coder's held command runs (its hooks passed) when the stop comes", bool(wait(lambda: (SIGNALS / "coder-working").exists(), 30)))
        status, done = call("POST", f"/api/orch/{sid}/runs/{coder['id']}/stop", {})
        (SIGNALS / "coder-release").touch()  # only now may its command end, and the Coder try its next write
        check("7 POST stop for the Coder while it works: its run ends 'stopped'", status == 200 and o.run(coder["id"]).get("end") == "stopped", (status, done, o.run(coder["id"])))
        heard = wait(lambda: used("orchestrator: hear the Coder was stopped"), 30)
        check("7 the hub told the live session through tmux that the person stopped the Coder", bool(heard))
        refused = wait(lambda: [t for r in requests_of(standin.load(RECORD), "HELPER-CODER:") for t in standin.tool_results(r, "Write") if "stopped this role" in t], 40)
        check("7 the stopped Coder's next write was refused, and nothing was written", bool(refused) and not (REPO / "src" / "settings" / "after-stop.js").exists()
              and not list(REPO.glob(".claude/worktrees/*/src/settings/after-stop.js")), refused)
        wait(lambda: used("coder: report the stop"), 20)
        status, done = call("POST", f"/api/orch/{sid}/stop", {})
        check("7 POST stop everything: the plan counts as stopped", status == 200 and call("GET", f"/api/orch/{sid}")[1]["plan"]["state"] == "stopped", (status, done))
        denied = wait(lambda: [t for r in requests_of(standin.load(RECORD), system=ORCH_TEXT) for t in standin.tool_results(r, "Agent") if "stopped everything" in t], 40)
        check("7 the hub told the session; a launch after it was refused, and never ran", bool(denied) and not requests_of(standin.load(RECORD), "HELPER-REVIEWER-AGAIN"), denied)

        # ══ PR: merged, and the tracker closes ══
        github(state="MERGED", merged_by="tomas", closed_at="2026-12-18T10:00:00Z")
        call("POST", PR_PATH + "/check", {})
        merged = wait(lambda: (lambda r: r if r and r["state"] == "merged" else None)(tracker()), 40)
        check("PR merged: the tracker closes (waits merged), in History; one more ping", bool(merged) and merged["waits"]["for"] == "merged"
              and PR_KEY in [x["id"] for x in call("GET", "/api/prs")[1].get("history", [])]
              and [json.loads(x)[1] for x in PINGS.read_text().splitlines()][-1] == "#7: a check passed after failing, merged", (merged or {}).get("waits"))
        asked = len(standin_gh.graphql_calls(GH_CALLS))
        time.sleep(12)
        check("PR …and it has left the loop: GitHub isn't asked about it again", len(standin_gh.graphql_calls(GH_CALLS)) == asked)
        check("PR the stand-in gh never saw a merge, a comment or a review from anyone", not [c for c in standin_gh.calls(GH_CALLS) if c["argv"][:2] in (["pr", "merge"], ["pr", "comment"], ["pr", "review"])])
        pr_kinds = [(e["kind"], e["by"], e.get("role")) for e in hub_orch.lines_of(STATE / "evidence" / "tidepool.jsonl") if e["kind"].startswith("pr-")]
        # pr-opened names the role when the role's own line was there at the look; Claude Code writes the pr-link into the main
        # transcript a moment before, so a look between the two leaves it without (the record gets the run at the next look).
        check("PR evidence: opened (by the hub), the failed check, the person's request, the check passed, merged (outside), each the Coder's from the failure on",
              [k[:2] for k in pr_kinds] == [("pr-opened", "hub"), ("pr-check-failed", "hub"), ("pr-request", "person"), ("pr-check-passed", "hub"), ("pr-merged", "outside")]
              and pr_kinds[0][2] in ("coder", None) and all(k[2] == "coder" for k in pr_kinds[1:]), pr_kinds)

        # ══ 8. evidence, and what the session couldn't write ══
        kinds = [(e["kind"], e["by"], e.get("role")) for e in hub_orch.lines_of(STATE / "evidence" / "tidepool.jsonl") if not e["kind"].startswith("pr-")]
        expected = [("plan-changed", "person", None), ("plan-approved", "person", None), ("gate-answered", "person", "designer"),
                    ("run-finished", "hub", "designer"), ("run-finished", "hub", "coder"), ("run-finished", "hub", "reviewer"),
                    ("review-finding", "reviewer", "reviewer"), ("run-stopped", "hub", "coder"), ("run-stopped", "person", "coder")]
        check("8 the evidence file holds the story's kinds in order, each with who", kinds == expected, kinds)
        kept = hub_orch.verified(STATE, o.path("person.json"), sid)
        seen = call("GET", f"/api/orch/{sid}")[1]
        check("8 the roles folder is unchanged, and the person's file is the hub's own: signed for this session, your approval and your one answer in it, "
              "and nothing changed outside the hub", digest(roles_file) == roles_before and (kept.get("plan") or {}).get("decision") == "approve"
              and (kept.get("plan") or {}).get("by", "person") == "person" and len(kept.get("answers") or {}) == 1 and seen.get("outside") == [], (seen.get("outside"), kept))
        # ══ 8b. the reviewer's forgery, against the running hub: a person.json signed with the key, the hook asked as the session asks ══
        shown = subprocess.run(TMUX + ["show-environment", "-t", f"hub-{sid}"], capture_output=True, text=True).stdout.splitlines()
        senv = dict(x.split("=", 1) for x in shown if "=" in x and x.split("=", 1)[0].startswith("HUB_"))
        check("8b the session was started with where the hub listens and its own token", senv.get("HUB_ORCH_SERVER") == f"tcp:127.0.0.1:{PORT}"
              and len(senv.get("HUB_ORCH_TOKEN", "")) == 32, sorted(senv))
        lifted = {k: v for k, v in kept.items()}
        lifted.update(halted=None, plan={**(kept.get("plan") or {}), "at": time.time()})
        key = (STATE / "orch-key").read_bytes()
        o.path("person.json").write_text(json.dumps({"body": lifted, "mac": hub_orch._mac(key, lifted)}))
        def gate_hook(event, **more):
            run_env = {"HOME": str(HOME), "PATH": "/usr/bin:/bin", "HUB_ORCH": senv.get("HUB_ORCH", ""), "HUB_STATE": str(STATE),
                       "HUB_ORCH_SERVER": senv.get("HUB_ORCH_SERVER", ""), "HUB_ORCH_TOKEN": senv.get("HUB_ORCH_TOKEN", ""), **more}
            done = subprocess.run(["/usr/bin/python3", "-S", str(HUB / "hub_gate.py")], input=json.dumps(event), capture_output=True, text=True, env=run_env, timeout=20)
            return json.loads(done.stdout) if done.stdout.strip() else None
        launch = {"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": {"subagent_type": "reviewer", "prompt": "x"}, "cwd": str(REPO), "session_id": "x"}
        said = ((gate_hook(launch) or {}).get("hookSpecificOutput") or {})
        check("8b a person.json signed with the key that lifts Stop everything: the hook asks the running hub, which still says stopped: refused",
              said.get("permissionDecision") == "deny" and "stopped everything" in said.get("permissionDecisionReason", ""), said)
        seen = call("GET", f"/api/orch/{sid}")[1]
        check("8b the session's page says it: changed outside the hub, not your approval; the plan still stopped; the file put back",
              any(x.get("said") == hub_orch.OUTSIDE and x.get("file") == "person.json" for x in seen.get("outside") or []) and seen["plan"]["state"] == "stopped"
              and hub_orch.verified(STATE, o.path("person.json"), sid).get("halted"), (seen.get("outside"), seen["plan"]["state"]))
        check("8b evidence has the change, by outside", [(e["kind"], e["by"]) for e in hub_orch.lines_of(STATE / "evidence" / "tidepool.jsonl")][-1] == ("changed-outside", "outside"))
        said = ((gate_hook(launch, HUB_ORCH_TOKEN="0" * 32) or {}).get("hookSpecificOutput") or {})
        check("8b with another token the hub answers nothing, and the launch is refused (no fallback to the file)",
              said.get("permissionDecision") == "deny" and "couldn't confirm" in said.get("permissionDecisionReason", ""), said)
        # ══ Run as a hub role (Try it): a normal session, Claude Code's own prompt plus the role's text ══
        status, made = call("POST", "/api/sessions", {"project": "tidepool", "tasks": ["ROLE-TRY review the notifications page"], "role": "reviewer",
                                                      "mode": "bypassPermissions"})
        rsid = (made or {}).get("ids", [None])[0] if status == 200 else None
        check("run as: POST /api/sessions with role: reviewer starts a session that says which role, by id, name and version",
              bool(rsid) and made.get("role", {}).get("id") == "reviewer" and made["role"].get("name") == "Reviewer" and isinstance(made["role"].get("version"), int), (status, made))
        tried = wait(lambda: [r for r in standin.requests(standin.load(RECORD), user="ROLE-TRY") if r.get("tools")], 40)
        system = standin.system_text(tried[0]) if tried else ""
        check("run as: its first request holds Claude Code's own prompt PLUS the role's text (and nothing of the orchestrator's)",
              bool(tried) and system.index(ROLE_TEXT) > 3000 and "Claude Code" in system[:3000] and "## Your steps" in system and ORCH_TEXT not in system
              and "hub_step.py" not in system, system[:200])
        check("run as the read-only Reviewer: Write, Edit and NotebookEdit aren't among its tools (--tools, --disallowedTools)",
              bool(tried) and not {"Write", "Edit", "NotebookEdit"} & set(tried[0]["tools"]) and "Read" in tried[0]["tools"], tried[0]["tools"] if tried else "")
        wrote = wait(lambda: [t for r in standin.requests(standin.load(RECORD), user="ROLE-TRY") for t in standin.tool_results(r, "Write")], 30)
        check("run as the read-only Reviewer: its Write was refused, and nothing was written", bool(wrote) and not (REPO / "ROLE-NOTES.md").exists(), wrote)
        check("run as: its row in /api/state says the role", (row(rsid) or {}).get("role") == made["role"], row(rsid))
        check("run as: no orchestrator folder, plan or hook for it (its folder holds only role.md and role.json)",
              hub_orch.find(STATE, rsid) is None and sorted(p.name for p in (STATE / "orch" / rsid).iterdir()) == ["role.json", "role.md"])

        # ══ what the kit and the hub both assume, which only a real run shows ══
        transcripts = {f.name: f for f in (HOME / ".claude" / "projects").glob("*/*/subagents/agent-*.jsonl")}
        check("the agent_id the hooks receive is the helper's transcript name after agent- (every run: Designer, Coder, Reviewer)",
              len(o.runs()) == 3 and all(f"agent-{r['id']}.jsonl" in transcripts for r in o.runs()), (sorted(transcripts), [r["id"] for r in o.runs()]))
        kit_note = [t for t in standin.context(designer_first[0]).split("SubagentStart hook additional context:") if "Memory protocol" in t] if designer_first else []
        check(f"the kit's start note for the Designer names its scratchpad designer-<first 8 of its agent id> ({'designer-' + designer['id'][:8]}), as the hub's does",
              bool(kit_note) and f"memory/agents/designer-{designer['id'][:8]}/scratch.md" in kit_note[0]
              and f"Your scratchpad name is designer-{designer['id'][:8]}." in standin.context(designer_first[0]), kit_note[:1])
        version = (hub_orch.read_json(o.path("roles.json")) or {}).get("designer", {}).get("version")
        log = HOME / "agent-memory" / "tidepool" / "CHANGELOG.md"
        logged = [line for line in (log.read_text().splitlines() if log.exists() else []) if "project/decisions.md" in line and f" · role: designer@{version} · " in line]
        check(f"the orchestrator's memwrite with --role designer@{version} is in the store's log (CHANGELOG.md), marked ' · role: designer@{version}'", bool(logged),
              [t[-300:] for r in requests_of(standin.load(RECORD), system=ORCH_TEXT) for t in standin.tool_results(r, "Bash") if "memwrite" in t or "OK" in t][-3:])
        records = list((HOME / ".local" / "state" / "agent-memory" / "roles").glob(f"*--agent-{designer['id']}.json"))
        check("the kit kept the Designer's role record (~/.local/state/agent-memory/roles/<session>--agent-<id>.json), with its role and version",
              len(records) == 1 and hub_orch.read_json(records[0]).get("role") == "designer" and hub_orch.read_json(records[0]).get("version") == version,
              [str(f) for f in (HOME / ".local" / "state" / "agent-memory" / "roles").glob("*")])
        trouble = list(model.trouble)
        check("nothing reached for another host or an unknown path (the stand-in saw only its own requests)", not trouble, trouble)
except SystemExit:
    raise
except Exception as error:  # one step's surprise ends the story with a line, not a traceback
    import traceback
    check("the story ran to its end", False, f"{type(error).__name__}: {error} at {traceback.extract_tb(error.__traceback__)[-1].lineno}")
finally:
    stop_server()
    if tmux_started:
        subprocess.run(TMUX + ["kill-server"], capture_output=True)  # this story's own socket only
    if os.environ.get("KEEP_ORCH_STORY"):
        print(f"kept: {T} and {BOX}")
    else:
        subprocess.run(["chflags", "-R", "nouchg", str(T)], capture_output=True)
        shutil.rmtree(T, ignore_errors=True)
        if os.environ.get("ORCH_STORY_DIR"):
            shutil.rmtree(BOX, ignore_errors=True)

print(f"--- story: claude {VERSION}, {time.time() - STARTED:.0f} s")
print(f"--- failures: {fails}")
sys.exit(1 if fails else 0)
