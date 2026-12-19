#!/usr/bin/env python3
"""New session's suggested setup in a browser (hub/ui/newsession.js, docs/design/new-session/spec.md): every state of
spec section 3, the run picture as the parts change, the evidence column, the foot and Start, and the shared checks of
tests/browser_kit.py at 1440, 1024, 900, 390 and 320 in both themes. Runs on a clean lab only: a second instance under
a throwaway HOME, made-up projects and names, and a stand-in claude that answers the Brief's writer from
<lab>/advise-claude.json (no Claude, no network, no cost).

    /usr/bin/python3 tests/advise_browser_check.py [--lab <folder>] [--shots <folder>]   the suite; refuses an unclean lab
    /usr/bin/python3 tests/advise_browser_check.py --seed [no-roles|orch-off] [--lab <folder>]   a gallery; prints the addresses
    /usr/bin/python3 tests/advise_browser_check.py --clear [--lab <folder>]  stop the lab hub and take its state away

The suite starts the lab hub when it isn't running, and at the end stops what it started (Chrome, the hub) and clears
what it wrote. --seed leaves the lab hub running with the gallery. Ports: 8830 (hub), 9381 (Chrome), socket agent-hub-ns.
"""
import http.client, json, re, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import browser_kit as kit

ARGV = sys.argv[1:]
def opt(name, default):
    return ARGV[ARGV.index(name) + 1] if name in ARGV and ARGV.index(name) + 1 < len(ARGV) else default

LAB = kit.Lab(opt("--lab", "/private/tmp/claude-502/s/508013870554/scratchpad/ns"), int(opt("--port", "8830")), int(opt("--cdp", "9381")), opt("--socket", "agent-hub-ns"))
SHOTS = Path(opt("--shots", str(LAB.dir / "suite-shots")))
H = {"Host": f"127.0.0.1:{LAB.port}", "Tailscale-User-Login": kit.LOGIN}
W = {**H, "Origin": LAB.origin, "Content-Type": "application/json"}
SCENARIO, CALLS, HOLD = LAB.dir / "advise-claude.json", LAB.dir / "advise-calls.jsonl", LAB.dir / "advise-hold"
failures = 0


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:600]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1
    return ok


def api(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", LAB.port, timeout=60)
    c.request(method, path, json.dumps(body) if body is not None else None, W if body is not None else H)
    r = c.getresponse()
    raw = r.read()
    try:
        return r.status, json.loads(raw or b"{}")
    except ValueError:
        return r.status, {"raw": raw[:200].decode("utf-8", "replace")}


def put(values):
    s, _ = api("PUT", "/api/settings", values)
    time.sleep(0.4)
    return s


# ══ the stand-in claude ══
# A session (no -p) prints its arguments and waits, as the lab's own stand-in does. The writer (-p) answers as
# advise-claude.json says: mode ok (its "answer"), question (its "question" first; the call that carries the answer gets
# "answer"), fail (not signed in), budget (over the cap); "delay" seconds first, and it waits while advise-hold exists.
STANDIN = f"""#!/usr/bin/python3
import json, sys, time
from pathlib import Path
args = sys.argv[1:]
if "-p" not in args:
    print("stand-in claude: " + " ".join(args))
    print("> ", flush=True)
    time.sleep(3600)
    sys.exit(0)
said = sys.stdin.read()
path = Path({str(SCENARIO)!r})
sc = json.loads(path.read_text()) if path.exists() else {{"mode": "ok", "answer": {{}}}}
answered = "<your_question_and_my_answer>" in said
with open({str(CALLS)!r}, "a") as f:
    f.write(json.dumps({{"at": time.time(), "answered": answered, "mode": sc.get("mode"), "length": len(said), "digest": said.count("<project_digest>\\n"), "tools": args[args.index("--tools") + 1] if "--tools" in args else None}}) + "\\n")
while Path({str(HOLD)!r}).exists():
    time.sleep(0.05)
time.sleep(sc.get("delay", 0))
mode = sc.get("mode", "ok")
if mode == "fail":
    print(json.dumps({{"type": "result", "is_error": True, "result": "Not logged in · Please run /login", "total_cost_usd": 0}}))
    sys.exit(1)
if mode == "budget":
    print(json.dumps({{"type": "result", "subtype": "error_max_budget_usd", "is_error": True, "result": "", "total_cost_usd": 1.0}}))
    sys.exit(1)
out = {{"question": sc["question"]}} if mode == "question" and not answered else sc["answer"]
print(json.dumps({{"type": "result", "is_error": False, "result": "", "total_cost_usd": sc.get("cost", 0.031), "structured_output": out}}))
"""


def scenario(mode="ok", answer=None, question=None, delay=0, cost=0.031):
    SCENARIO.write_text(json.dumps({"mode": mode, "answer": answer or setup(), "question": question, "delay": delay, "cost": cost}))


# ══ the data: made-up projects, roles and skills ══
def setup(**over):
    """A writer's answer: a goal on the settings suite, Plan, its own worktree, /code-review afterwards, one skill."""
    base = {
        "question": None,
        "outcome": "A page in Settings where a sailor chooses which tide alerts reach them, saved as they change it.",
        "done": "`npm run test:settings` passes, with a new test for the alerts page",
        "limits": "Only the settings pages and their tests. No new dependency.",
        "report": "What changed, which test proves it, and anything you couldn't check.",
        "blanks": [], "left_out": [], "lessons": {},
        "techniques": [{"id": "code-review", "text": "", "on": True, "why": "A second read catches what the first misses."}],
        "model": "opus", "effort": "high", "mode": "plan",
        "model_why": "A new page with states: worth the stronger model.", "effort_why": "Settings saves by itself, and a wrong guess there is costly.", "mode_why": "You said “don't change the other pages”, so agree the plan first.",
        "start": "plain", "why": "One page and its tests: one session holds it.", "roles": [],
        "ask": "goal", "ask_why": "Settings has its own suite, so done is something a command can prove.", "ask_source": "tests", "ask_text": "",
        "skills": [{"id": "skill:tide-check", "text": "Use the /tide-check skill on the alert times."}], "skills_why": "The alerts lean on tide times.", "skills_source": "team",
        "worktree": True, "worktree_why": "Another session is running here, on main.", "worktree_source": "sessions",
        "took": [{"source": "tests", "line": "npm run test:settings runs the settings suite."}, {"source": "notes", "line": "Settings pages save by themselves: no Save button."},
                 {"source": "sessions", "line": "One other session works on main."}],
        "model_source": "your_words", "effort_source": "notes", "mode_source": "your_words", "start_source": "team", "roles_why": "", "roles_source": "",
    }
    base.update(over)
    return base


ORCH = dict(start="orchestrator", why="A page, its states and a review: parts that can be judged apart.", roles=["designer", "coder", "reviewer"], roles_why="A page people see, code with tests, and a second read.",
            roles_source="team", ask="one", ask_source="your_words", ask_why="The orchestrator plans the steps itself.", worktree=False, worktree_why="Nothing else runs in atlas-notes.", worktree_source="sessions")
# harbor-api as the lab makes it: notes (README, CLAUDE.md), two folders, git on main with nothing uncommitted, your roles
# and skills; no test command, no memory, no other session. Every reason leans on what is there, and every part has a source.
HARBOR = dict(
    done="The alerts page saves a choice, and the choice is still there after a reload",
    ask_why="No test command was found, so the finish line is one you can see: the choice kept after a reload.", ask_source="your_words",
    worktree_why="git is on main with nothing uncommitted, so a branch of its own starts clean and main stays as it is.", worktree_source="git",
    effort_why="CLAUDE.md sets 47 lines of the project's own rules: worth the extra thought to keep to them.", effort_source="notes",
    why="Four roles are there, but one page and its check are one session's work.", start_source="team",
    skills_why="The alerts lean on tide times, and /tide-check is your skill for them.", skills_source="team",
    took=[{"source": "notes", "line": "CLAUDE.md holds the project's own rules for agents."}, {"source": "git", "line": "On main, nothing uncommitted."},
          {"source": "team", "line": "Four roles, and /tide-check for tide times."}],
)
QUESTION = {"ask": "Which alerts do you mean?", "why": "“Alerts” could be the tide warnings or the e-mails, and the setup differs.", "answers": ["The tide warnings on the page", "The e-mails", "Both"]}
LONG_WORDS = ("Add a notifications page to settings, so a sailor can choose which alerts reach them " + "and how often they come, by tide, by harbour and by the time of day, " * 14).strip()
GALLERY_PROJECTS = {  # name → what its folder holds (beyond the lab's own README), for the states that need their own project
    "reef-log": {}, "kelp-api": {}, "buoy-map": {}, "gull-notes": {}, "lantern-app": {}, "quay-tools": {}, "mooring-desk-and-its-very-long-names": {}, "pier-relay": {}, "wave-watch": {},
}


def files(repo, more):
    for rel, body in more.items():
        f = repo / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(body) if isinstance(body, bytes) else f.write_text(body)


def add_project(name, git=True, empty=False):
    """A made-up project with the kit installed, as the lab makes its own (browser_kit.Lab.setup)."""
    env, repo = LAB.env(), LAB.home / "projects" / name
    if (LAB.home / "agent-memory" / name).exists():
        return repo
    repo.mkdir(parents=True, exist_ok=True)
    if not empty:
        (repo / "README.md").write_text(f"# {name}\nA made-up project for the lab.\n")
    if git:
        subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)
    made = subprocess.run(["sh", str(kit.KIT / "install-store.sh"), name, str(repo)], env=env, capture_output=True, text=True)
    if made.returncode:
        raise SystemExit(f"The kit didn't install a store for {name}: {made.stderr[-300:]}")
    if git:
        subprocess.run(["git", "add", "-A"], cwd=repo, env=env, check=True)
        subprocess.run(["git", "commit", "-qm", "base"], cwd=repo, env=env, check=True)
    (LAB.home / "agent-memory" / name / "notify.sh").write_text(f"#!/bin/sh\nprintf '%s\\t%s\\n' \"$1\" \"$2\" >> \"{LAB.dir}/pings.log\"\n")
    return repo


def projects():
    """tidepool: everything the hub can read. atlas-notes: what can't be read. harbor-api: as the lab makes it. The
    gallery's own projects, and empty-dock: a folder with nothing in it, not a repository."""
    tide = LAB.home / "projects" / "tidepool"
    files(tide, {
        "README.md": "# tidepool\n\nTide tables for sailors: a web page per harbour, alerts before the tide turns.\n\n" + "## Harbours\nEach harbour has its own page.\n" * 30,
        "CLAUDE.md": "# How to work here\n\n## Tests\nRun `npm run test:settings` for the settings pages.\n\n## Style\nSettings pages save by themselves: no Save button.\n",
        "package.json": json.dumps({"name": "tidepool", "scripts": {"test": "node test/all.js", "test:settings": "node test/settings.js", "build": "node build.js", "dev": "node dev.js"}}),
        "web/index.html": "<!doctype html>", "api/server.js": "//", "docs/guide.md": "#", "scripts/build.sh": "#", "test/settings.js": "//",
        ".env": "TIDE_TOKEN=made-up-and-never-read\n",
    })
    store = LAB.home / "agent-memory" / "tidepool" / "project"
    store.mkdir(parents=True, exist_ok=True)
    (store / "decisions.md").write_text("# Decisions\n- [2026-12-01] Decision: settings save by themselves. Why: people forget Save. (by the owner)\n")
    (store / "gotchas.md").write_text("# Gotchas\n- [2026-12-03] The tide cache keeps yesterday → clear it on a new day (checked: a test)\n")
    env = LAB.env()
    subprocess.run(["git", "add", "README.md", "CLAUDE.md", "package.json"], cwd=tide, env=env, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "tide tables"], cwd=tide, env=env, capture_output=True)
    atlas = LAB.home / "projects" / "atlas-notes"
    (LAB.home / ".ssh").mkdir(exist_ok=True)
    (LAB.home / ".ssh" / "made-up-key").write_text("not a key: a made-up file outside the project")
    readme = atlas / "README.md"
    if not readme.is_symlink():
        readme.unlink(missing_ok=True)
        readme.symlink_to(LAB.home / ".ssh" / "made-up-key")
    files(atlas, {"package.json": b"\x00\x01 a binary file, not JSON"})
    for name in GALLERY_PROJECTS:
        add_project(name)
    files(LAB.home / "projects" / "mooring-desk-and-its-very-long-names", {"src/a-folder-whose-name-is-much-longer-than-a-phone-is-wide_and_more/x.txt": "x", "package.json": json.dumps({"scripts": {"test:the-whole-harbour-office-and-its-many-berths": "x"}})})
    dock = add_project("empty-dock", empty=True)
    for f in list(dock.iterdir()):  # what git and the kit left there: to the hub the folder is empty, and not a repository
        f.unlink() if f.is_symlink() or f.is_file() else shutil.rmtree(f, ignore_errors=True)
    roots = LAB.home / "agent-memory" / "empty-dock" / "roots.txt"
    if not roots.exists():
        roots.write_text(f"{dock}\n")
    skills = LAB.home / ".claude" / "skills"
    for name, what in (("tide-check", "Checks a tide table against the harbour's own."), ("release-notes", "Writes release notes from the commits."),
                       ("harbour-master-of-ceremonies-and-every-berth-in-between", "A skill with a very long made-up name.")):
        (skills / name).mkdir(parents=True, exist_ok=True)
        (skills / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {what}\n---\nbody\n")


def no_roles():
    for r in api("GET", "/api/roles")[1].get("roles", []):
        api("POST", f"/api/roles/{r['id']}/delete", {})


# ══ seeding: each state a setup the hub made for real through the stand-in, or fed where real would take minutes ══
def suggest(project, task, mode="ok", answer=None, question=None, answer_with=None, seconds=20):
    scenario(mode, answer, question)
    s, got = api("POST", "/api/advise/start", {"project": project, "task": task})
    if s != 200:
        raise SystemExit(f"{project}: the setup didn't start: {got}")
    jid = got["id"]
    if not kit.waited(lambda: api("GET", f"/api/advise/job/{jid}")[1].get("state") not in ("reading", "writing"), seconds):
        raise SystemExit(f"{project}: the setup didn't finish")
    if answer_with:
        s, got = api("POST", "/api/advise/start", {"project": project, "task": task, "question": question["ask"], "answer": answer_with})
        jid = got["id"]
        kit.waited(lambda: api("GET", f"/api/advise/job/{jid}")[1].get("state") not in ("reading", "writing"), seconds)
    return jid


def feed(jid, **values):
    path = LAB.state / "advise" / "jobs" / f"{jid}.json"
    job = json.loads(path.read_text())
    job.update(values)
    path.write_text(json.dumps(job))


TASK = "Add a notifications page to settings, so a sailor can choose which tide alerts reach them. Don't change the other pages."
GALLERY = [  # name, hash, what the page shows
    ("Nothing typed", "#/p/tidepool/new", "the evidence filled; both buttons wait for words; Not sure how to begin?"),
    ("A setup: one session, a goal, Plan, worktree", "#/p/harbor-api/new", "five steps; Your setup; the request folded; the foot"),
    ("A setup with an orchestrator; unreadable sources", "#/p/atlas-notes/new", "the team as one step; README and package.json couldn't be read"),
    ("A question first", "#/p/reef-log/new", "three answers, Or say it yourself, Skip the question"),
    ("Claude failed (not signed in)", "#/p/kelp-api/new", "the fail line with Try again"),
    ("Ran out of time", "#/p/buoy-map/new", "fed: three minutes would be a long seed"),
    ("Over the cap", "#/p/gull-notes/new", "It would have cost more than $1.00"),
    ("Stale: the project changed", "#/p/lantern-app/new", "Git now reads differently; the advice on Where may be out of date"),
    ("Stale: old", "#/p/quay-tools/new", "fed: read 42 minutes ago"),
    ("Long words and long names", "#/p/mooring-desk-and-its-very-long-names/new", "You wrote, two lines and Show all; long chips"),
    ("Every source missing", "#/p/empty-dock/new", "The hub found little to read"),
    ("Cancelled by a restart", "#/p/pier-relay/new", "The hub restarted before Claude answered"),
    ("Claude reading (held 3 minutes)", "#/p/wave-watch/new", "the wait line, Stop; after 3 minutes it turns to Ran out of time"),
    ("The full form (feature on), and off", "#/p/tidepool/new", "Set it up myself; Back to the setup"),
]


def seed_all(variant=""):
    projects()
    if variant == "no-roles":
        no_roles()
    if variant == "orch-off":
        put({"feature_orchestrator": False})
    suggest("harbor-api", TASK, answer=setup(**HARBOR))
    if variant:
        suggest("tidepool", TASK, answer=setup(**ORCH) if variant == "no-roles" else None)
        return
    suggest("atlas-notes", "Make the notes page show who changed a note last, and when.", answer=setup(**ORCH, took=[{"source": "team", "line": "A designer, a coder and a reviewer fit."}]))
    suggest("reef-log", TASK, "question", question=QUESTION)
    suggest("kelp-api", TASK, "fail")
    jid = suggest("buoy-map", TASK, "fail")
    feed(jid, fail="time", error="Claude took longer than 3 minutes, so the hub stopped it.")
    suggest("gull-notes", TASK, "budget")
    suggest("lantern-app", TASK, answer=setup(worktree=False, worktree_why="Nothing else is uncommitted here.", worktree_source="git", took=[{"source": "git", "line": "On main, nothing uncommitted."}]))
    (LAB.home / "projects" / "lantern-app" / f"half-done-{int(time.time())}.txt").write_text("a change made after the setup was read\n")
    jid = suggest("quay-tools", TASK)
    feed(jid, at=time.time() - 42 * 60)
    suggest("mooring-desk-and-its-very-long-names", LONG_WORDS, answer=setup(start="orchestrator", roles=["designer", "coder", "reviewer", "researcher"],
            skills=[{"id": "skill:harbour-master-of-ceremonies-and-every-berth-in-between", "text": "Use it."}, {"id": "skill:release-notes", "text": "Use /release-notes at the end."}]))
    suggest("empty-dock", "Start a small page that lists the berths.", answer=setup(worktree=False, ask="one", ask_source="your_words", took=[], skills=[]))
    scenario("ok", setup())
    HOLD.write_text("held")
    s, got = api("POST", "/api/advise/start", {"project": "pier-relay", "task": TASK})
    kit.waited(lambda: api("GET", f"/api/advise/job/{got['id']}")[1].get("state") == "writing", 10)
    LAB.stop()
    HOLD.unlink(missing_ok=True)
    print(LAB.start())
    api("GET", f"/api/advise/job/{got['id']}")  # read once: cancelled by the restart
    HOLD.write_text("held")
    api("POST", "/api/advise/start", {"project": "wave-watch", "task": TASK})


def gallery_lines():
    return [f"  {name:50} {LAB.origin}/{hash_}   ({what})" for name, hash_, what in GALLERY]


def fresh_lab():
    LAB.setup()
    LAB.stop()
    LAB.clear()
    HOLD.unlink(missing_ok=True)
    CALLS.unlink(missing_ok=True)
    (LAB.home / ".local" / "bin" / "claude").write_text(STANDIN)
    LAB.state.mkdir(parents=True, exist_ok=True)
    print(LAB.start())
    api("POST", "/api/settings/tour", {})  # the first-run tour would sit over the pages


if "--clear" in ARGV:
    LAB.setup()
    print(LAB.stop())
    print(LAB.clear())
    HOLD.unlink(missing_ok=True)
    sys.exit(0)

if "--seed" in ARGV:
    variant = next((a for a in ARGV[ARGV.index("--seed") + 1:ARGV.index("--seed") + 2] if not a.startswith("--")), "")
    fresh_lab()
    seed_all(variant)
    print(f"Seeded the New session gallery{f' ({variant})' if variant else ''}. The addresses (sign-in header Tailscale-User-Login: {kit.LOGIN}):")
    if variant:
        print(f"  {'A setup with ' + ('no roles' if variant == 'no-roles' else 'the orchestrator off'):50} {LAB.origin}/#/p/tidepool/new")
        print(f"  {'A setup, one session':50} {LAB.origin}/#/p/harbor-api/new")
    else:
        print("\n".join(gallery_lines()))
    sys.exit(0)


# ══ the suite ══
LAB.setup()
held = LAB.holds()
if held:
    raise SystemExit(f"The lab isn't clean ({', '.join(held[:5])}). Run --clear first: this suite runs only on a clean instance.")
started = not LAB.pid()
SHOTS.mkdir(parents=True, exist_ok=True)
fresh_lab()
projects()
br = kit.Browser(LAB.cdp, LAB.origin, kit.LOGIN)
REGION = ".ns"
READY = "document.querySelector('.ns-src li:not(.reading)') && document.querySelector('.ns-src li.ns-row')"
SETUP_READY = "document.querySelector('.ns-run .ns-step') && document.querySelector('.ns-foot:not([hidden])')"


def tab(width=1440, mobile=False, **kw):
    return br.tab(width, 844 if mobile else 900, mobile=mobile, **kw)


def look(hash_, ready=READY, width=1440, mobile=False, **kw):
    c = tab(width, mobile, **kw)
    br.load(c, hash_, ready)
    time.sleep(0.5)
    return c


def shot(c, name):
    c.shot(SHOTS / f"{name}.png")


def text(c, sel):
    return c.js(f"(document.querySelector({json.dumps(sel)}) || {{}}).innerText || ''") or ""


def shared(c, label, region=REGION, light_too=True):
    errs = kit.page_errors(c, allow_bad=[r"/api/advise/job/"])
    check(f"{label}: no error, exception, CSP violation or failed request", not errs, errs)
    check(f"{label}: nothing scrolls sideways", not kit.sideways(c), c.js("[document.documentElement.scrollWidth, innerWidth]"))
    for light in ((False, True) if light_too else (False,)):
        kit.set_theme(c, light)
        miss = kit.contrast(c, region)
        check(f"{label}: text is 4.5:1 or more ({'light' if light else 'dark'})", not miss, miss)
    kit.set_theme(c, False)


def steps(c):
    return c.js("[...document.querySelectorAll('.ns-run > .ns-step:not(.ns-out)')].map(li => li.dataset.step)") or []


def calls():
    return [json.loads(x) for x in CALLS.read_text().splitlines()] if CALLS.exists() else []


def type_in(c, sel, words):
    c.click(sel)
    c.js(f"(() => {{ const f = document.querySelector({json.dumps(sel)}); f.focus(); f.select && f.select(); }})()")
    c.type(words)


# Text nodes on the page with a straight apostrophe between letters, the person's own words (You wrote, the fields) aside.
APOS = """(() => { const out = [], t = document.createTreeWalker(document.querySelector('.ns'), NodeFilter.SHOW_TEXT); let n;
  while ((n = t.nextNode())) { if (n.parentElement.closest('.ns-wroteline, textarea, input, .ns-box')) continue; if (/\\w'\\w/.test(n.nodeValue)) out.push(n.nodeValue.slice(0, 60)); }
  return out.length ? out : null; })()"""


def location_is(c, tail):
    return (c.js("location.hash") or "").endswith(tail)


def wait_setup(c, seconds=20):
    return c.wait(f"!!({SETUP_READY})", seconds)


try:
    # ── nothing typed: the evidence at once, both buttons wait for words, no call ──
    c = look("#/p/tidepool/new")
    rows = c.js("[...document.querySelectorAll('.ns-src > li')].map(li => [li.dataset.src, li.className.replace('ns-row ', ''), li.querySelector('.ns-fact').innerText])") or []
    check("the evidence: eight rows, in the spec's order", [r[0] for r in rows] == ["notes", "memory", "tests", "folders", "git", "sessions", "prs", "team"], rows)
    check("…what the hub read, true to the project: notes, tests as typed, folders, git", any(r[0] == "tests" and "npm test" in r[2] and "npm run test:settings" in r[2] for r in rows)
          and any(r[0] == "notes" and "README.md" in r[2] and "CLAUDE.md" in r[2] for r in rows) and any(r[0] == "git" and r[2].startswith("On main") for r in rows), rows)
    check("…a secret file is never named", ".env" not in text(c, ".ns-read"), text(c, ".ns-read"))
    check("…missing rows are marked so", any(r[1].startswith("missing") and r[0] == "prs" for r in rows), rows)
    check("…the footer says what leaves the Mac", "Nothing else leaves this Mac." in text(c, ".ns-read"))
    check("the question is the h1, the box is labelled by it", text(c, "h1#ns-h1") == "What do you want to do in tidepool?" and c.js("document.querySelector('#ns-task').getAttribute('aria-labelledby')") == "ns-h1")
    check("both buttons are aria-disabled with nothing typed", c.js("document.querySelector('[data-key=ns-plain]').getAttribute('aria-disabled') === 'true' && document.querySelector('[data-key=ns-suggest]').getAttribute('aria-disabled') === 'true'"))
    check("the cost line before a press: the cap, and Nothing starts until you press Start", text(c, ".ns-cost") == "One call on your Claude plan, stopped at $1.00 or three minutes. Nothing starts until you press Start.", text(c, ".ns-cost"))
    check("Not sure how to begin? with the Brief's five rows and their drawings", c.js("document.querySelectorAll('.ns-begin .ns-beginrow').length") == 5 and c.js("document.querySelectorAll('.ns-begin .br-draw').length") == 5)
    check("Improve it first is gone from this page", "Improve it first" not in text(c, "#view"))
    c.click("[data-key=ns-suggest]")
    check("Suggest with nothing typed: focus goes to the box, nothing is asked", c.wait("document.activeElement?.id === 'ns-task'", 3) and not calls(), calls())
    shot(c, "nothing-typed-1440")
    shared(c, "nothing typed at 1440")
    c.click(".ns-beginrow")
    check("a Begin row puts its words in the box, the first … selected; the rows go", c.wait("document.querySelector('#ns-task').value.length > 10 && document.querySelector('.ns-begin').hidden", 3)
          and c.js("(() => { const f = document.querySelector('#ns-task'); return f.value.slice(f.selectionStart, f.selectionEnd) === '…'; })()"), c.js("document.querySelector('#ns-task').value"))
    got = kit.poll_keeps(c, "#ns-task", "window.dispatchEvent(new Event('focus'))")
    check("a poll of the sources never moves the words typed or the focus", got is None, got)
    br.close(c)

    # ── a press: the wait line, the setup, the run, the parts ──
    scenario("ok", setup(), delay=1.2)
    c = look("#/p/tidepool/new")
    type_in(c, "#ns-task", TASK)
    check("typed: both buttons can be pressed; Start without it shows your defaults", c.js("!document.querySelector('[data-key=ns-suggest]').hasAttribute('aria-disabled')") and "Opus 5.5" in (c.js("document.querySelector('[data-key=ns-plain]').title") or ""), c.js("document.querySelector('[data-key=ns-plain]').title"))
    c.click("[data-key=ns-suggest]")
    check("Suggest: You wrote, the wait line with Stop, and nothing else on the right", c.wait("!!document.querySelector('.ns-wait[role=status]') && !!document.querySelector('[data-key=ns-stop]')", 4)
          and text(c, ".ns-said").startswith("You wrote:") and not c.js("!!document.querySelector('.ns-run')") and c.js("document.querySelector('.ns-ask').hidden"), text(c, ".ns-main")[:300])
    shot(c, "reading-1440")
    check("…the evidence doesn't move while Claude works", c.js("document.querySelectorAll('.ns-src li.reading').length") == 0)
    check("the setup arrives: focus on its heading, said in a status", wait_setup(c) and c.wait("document.activeElement?.id === 'ns-setup-h'", 4), c.js("document.activeElement && document.activeElement.outerHTML.slice(0, 80)"))
    check("one call, with no tools, and the digest fenced once", len(calls()) == 1 and calls()[0]["tools"] == "" and calls()[0]["digest"] == 1, calls())
    check("the run: worktree · you approve · Claude works until · reports · /code-review afterwards", steps(c) == ["tree", "gate", "work", "report", "after:code-review"], steps(c))
    check("…the goal's step says its finish line", "Until: npm run test:settings passes" in text(c, "[data-step=work]"), text(c, "[data-step=work]"))
    check("…Afterwards is dashed, You is rose", c.js("document.querySelector('[data-step^=\"after:\"]').classList.contains('after') && document.querySelector('[data-step=gate]').classList.contains('you')"))
    check("…the sentence under the picture says the steps", text(c, ".ns-runsay").startswith("Five steps: the hub makes a copy of the project, you approve a plan, Claude works until npm run test:settings passes"), text(c, ".ns-runsay"))
    check("…the list is named The run, 5 steps", c.js("document.querySelector('.ns-run').getAttribute('aria-label')") == "The run, 5 steps")
    parts = c.js("[...document.querySelectorAll('.ns-part')].map(p => p.dataset.part)") or []
    check("the parts: how it starts, how to ask, skills, where, model, effort, mode", parts == ["start", "ask", "skills", "where", "model", "effort", "mode"], parts)
    check("…each says why, with its source", "Why: Settings has its own suite" in text(c, "[data-part=ask]") and "from Tests" in text(c, "[data-part=ask]") and "from what you wrote" in text(c, "[data-part=mode]"), text(c, "[data-part=ask]"))
    check("…Skip permissions is never offered", "Skip permissions" not in text(c, ".ns-parts") and not c.js("!!document.querySelector('[data-key=ns-mode-bypassPermissions]')"))
    check("…the suggested choice carries Suggested", "Suggested" in text(c, "[data-key=ns-ask-goal]") and "Suggested" not in text(c, "[data-key=ns-ask-loop]"))
    check("what Claude took, on the rows it used", "npm run test:settings runs the settings suite." in text(c, "[data-src=tests] .ns-took") and not c.js("!!document.querySelector('[data-src=folders] .ns-took')"))
    check("the request is folded, its summary the outcome's first line", c.js("!document.querySelector('.ns-req').open") and text(c, ".ns-sumline").startswith("Outcome: A page in Settings"), text(c, ".ns-sumline"))
    check("the foot: the summary and Start", text(c, ".ns-summary") == "One session · a goal · Opus 5.5 · High · Plan · its own worktree" and text(c, "[data-key=ns-start]").startswith("Start"), text(c, ".ns-foot"))
    check("the cost and time of this advice", re.search(r"This advice cost 3¢ of your plan and took \d+ s\.", text(c, ".ns-spent")) is not None, text(c, ".ns-spent"))
    check("the orchestrator-free run at 1440: every step's title on one line across", c.js("(() => { const run = document.querySelector('.ns-run'); if (getComputedStyle(run).flexDirection !== 'row') return true; const ys = [...run.querySelectorAll('.ns-step:not(.ns-out) .ns-stepbtn > b')].map(b => Math.round(b.getBoundingClientRect().top)); return ys.every(y => y === ys[0]); })()"))
    check("the finish line: its command in mono, no backticks, in the step and the sentence under the picture",
          text(c, "[data-step=work] .ns-line code.ns-code") == "npm run test:settings" and "`" not in text(c, ".ns-run") and text(c, ".ns-runsay code.ns-code") == "npm run test:settings" and "`" not in text(c, ".ns-runsay"),
          [text(c, "[data-step=work]"), text(c, ".ns-runsay")])
    check("…and in the Until field, without backticks", (c.js("document.querySelector('#ns-until').value") or "").startswith("npm run test:settings passes"), c.js("document.querySelector('#ns-until').value"))
    check("every apostrophe the hub or Claude writes is ’ (your own words aside)", not c.js(APOS),
          c.js(APOS))
    check("More sits at the right of the reason line", c.js("(() => { const m = document.querySelector('[data-part=ask] .ns-morebtn'), r = m.closest('.ns-whyrow'); const a = m.getBoundingClientRect(), b = r.getBoundingClientRect(); return Math.abs(a.right - b.right) < 2 && a.top < b.top + 12; })()"))
    check("Your roles and skills has its icon", c.js("(document.querySelector('[data-src=team] svg.ns-ic')?.innerHTML || '').length > 20"))
    shot(c, "setup-1440")
    shared(c, "a setup at 1440")

    # selecting a part marks its source row and its step
    c.js("document.querySelector('[data-key=ns-ask-goal]').focus()")
    check("selecting How to ask marks the Tests row and the Claude step", c.wait("document.querySelector('[data-src=tests]').getAttribute('aria-current') === 'true' && document.querySelector('[data-step=work]').classList.contains('sel')", 3))
    # change every part once; only the steps that part owns change, focus stays on the choice
    nodes = c.js("window._steps = Object.fromEntries([...document.querySelectorAll('.ns-run > .ns-step')].map(li => [li.dataset.step, li])); true")
    c.click("[data-key=ns-ask-loop]")
    check("a loop: step 5 says it repeats, every interval; focus stays on A loop", c.wait("(document.querySelector('[data-step=work]')?.innerText || '').includes('Claude repeats it')", 3) and c.js("document.activeElement?.dataset?.key") == "ns-ask-loop", text(c, "[data-step=work]"))
    check("…the steps that stay are the same nodes", c.js("['tree', 'gate', 'report'].every(k => document.querySelector(`[data-step=${k}]`) === _steps[k])"))
    check("…the reason reads Claude suggested … and You chose a loop", "Claude suggested a goal" in text(c, "[data-part=ask]") and "You chose a loop:" in text(c, "[data-part=ask]"), text(c, "[data-part=ask]"))
    check("…1 changed · Back to the suggestion; the step carries the changed mark", "1 changed" in text(c, ".ns-partsec .ns-head") and c.js("document.querySelector('[data-step=work]').classList.contains('chg')"))
    c.js("(() => { const f = document.querySelector('#ns-every'); f.value = ''; f.dispatchEvent(new Event('input', { bubbles: true })); })()")
    check("…no interval: the step reads On a timer, until you stop it; the field says Every, 10 minutes", c.wait("(document.querySelector('[data-step=work] .ns-line')?.innerText || '') === 'On a timer, until you stop it'", 3)
          and text(c, "label[for=ns-every]") == "Every" and c.js("document.querySelector('#ns-every').placeholder") == "10 minutes", text(c, "[data-step=work]"))
    type_in(c, "#ns-every", "15m")
    check("…the interval field: Every 15 minutes", c.wait("(document.querySelector('[data-step=work]')?.innerText || '').includes('Every 15 minutes')", 3), text(c, "[data-step=work]"))
    check("…and the request leads with /loop 15m", c.js("hubBrief.promptOf ? true : false") and "/loop 15m" in (c.js("document.querySelector('.ns-lead')?.textContent || ''") or ""), c.js("document.querySelector('.ns-lead')?.textContent"))
    c.click("[data-key=ns-ask-workflow]")
    check("a workflow: Claude splits it up", c.wait("(document.querySelector('[data-step=work]')?.innerText || '').includes('Claude splits it up')", 3))
    c.click("[data-key=ns-ask-one]")
    check("one request: Claude does it, answers once", c.wait("(document.querySelector('[data-step=work]')?.innerText || '').includes('Answers once')", 3))
    c.click("[data-key=ns-where-false]")
    check("the project folder: the worktree step goes", c.wait("!document.querySelector('[data-step=tree]') || document.querySelector('[data-step=tree]').classList.contains('ns-out')", 3) and c.js("document.activeElement?.dataset?.key") == "ns-where-false")
    c.click("[data-key=ns-mode-manual]")
    check("Ask first: the gate goes, step 5 says Asks before each change", c.wait("!document.querySelector('[data-step=gate]:not(.ns-out)') && (document.querySelector('[data-step=work]')?.innerText || '').includes('Asks before each change')", 3), steps(c))
    check("…the reason: Claude suggested Plan, and You chose Ask first: it checks with you before edits and commands.", "Claude suggested Plan" in text(c, "[data-part=mode]") and "You chose Ask first: it checks with you before edits and commands." in text(c, "[data-part=mode]"), text(c, "[data-part=mode]"))
    before = steps(c)
    c.click("[data-key=ns-model-sonnet]")
    c.click("[data-key=ns-effort-low]")
    check("model and effort change no step", steps(c) == before and "Sonnet 5.5 · Low" in text(c, ".ns-summary"), (steps(c), text(c, ".ns-summary")))
    c.click("[data-key=ns-start-orch]")
    check("with an orchestrator: steps 2 to 4 in place of 5, Roles shown, A workflow off", c.wait("document.querySelector('[data-step=plan]') && document.querySelector('[data-step=team]') && !document.querySelector('[data-step=work]:not(.ns-out)')", 3)
          and c.js("!!document.querySelector('[data-part=roles]')") and c.js("document.querySelector('[data-key=ns-ask-workflow]').getAttribute('aria-disabled')") == "true", steps(c))
    check("…the roles part: one chip per role you have; the foot says Start with an orchestrator", c.wait("document.querySelectorAll('[data-part=roles] .ns-chip').length >= 4", 4) and text(c, "[data-key=ns-start]").startswith("Start with an orchestrator"), text(c, "[data-part=roles]"))
    check("no role chosen: step 4 reads No roles chosen yet, in rose", text(c, "[data-step=team] b") == "No roles chosen yet" and c.js("getComputedStyle(document.querySelector('[data-step=team] b')).color === getComputedStyle(document.querySelector('[data-step=gate] .ns-kind')).color"), text(c, "[data-step=team]"))
    sessions_before = len(api("GET", "/api/state")[1].get("sessions", []))
    c.click("[data-key=ns-start]")
    check("…Start sends nothing, the focus goes to the first role, and the line is said", c.wait("document.activeElement === document.querySelector('[data-part=roles] .ns-chip')", 3)
          and c.js("document.getElementById('say').textContent") == "Choose at least one role, or start with one session." and location_is(c, "/new") and len(api("GET", "/api/state")[1].get("sessions", [])) == sessions_before,
          [c.js("document.activeElement?.dataset?.key"), c.js("document.getElementById('say').textContent")])
    c.click("[data-part=roles] .ns-chip")
    check("…a role chip rewrites the team step", c.wait("(document.querySelector('[data-step=team] b')?.textContent || '') !== 'No roles chosen yet'", 3), text(c, "[data-step=team]"))
    c.click("[data-part=roles] .ns-chip:nth-child(2)")
    c.click("[data-part=roles] .ns-chip:nth-child(3)")
    check("with an orchestrator at 1440: every step's title on one line across (the marks take a drawing's slot)", c.js("(() => { const run = document.querySelector('.ns-run'); if (getComputedStyle(run).flexDirection !== 'row') return false; const ys = [...run.querySelectorAll('.ns-step:not(.ns-out) .ns-stepbtn > b')].map(b => Math.round(b.getBoundingClientRect().top)); return ys.every(y => y === ys[0]); })()"),
          c.js("[...document.querySelectorAll('.ns-step .ns-stepbtn > b')].map(b => Math.round(b.getBoundingClientRect().top))"))
    check("three roles: step 4 names all three", c.wait("!(document.querySelector('[data-step=team] b')?.textContent || '').includes('more') && (document.querySelector('[data-step=team] b')?.textContent || '').split(', ').length === 3", 3), text(c, "[data-step=team] b"))
    shot(c, "setup-changed-orch-1440")
    c.click("[data-key=ns-more-ask]")
    check("More: the drawing, what it is, the Playbook link; aria-expanded", c.wait("document.querySelector('[data-key=ns-more-ask]').getAttribute('aria-expanded') === 'true' && !!document.querySelector('#ns-more-ask a[href=\"#/brief/playbook\"]')", 3))
    c.key("Escape")
    check("Esc with More open: the panel closes, the focus stays on More, the page stays", c.wait("document.querySelector('[data-key=ns-more-ask]').getAttribute('aria-expanded') === 'false' && !document.querySelector('#ns-more-ask')", 3)
          and c.js("document.activeElement?.dataset?.key") == "ns-more-ask" and location_is(c, "/new"), c.js("location.hash"))
    c.click("[data-key=ns-reset]")
    check("Back to the suggestion: the focus is on Your setup", c.wait("document.activeElement?.id === 'ns-parts-h'", 3), c.js("document.activeElement?.outerHTML?.slice(0, 80)"))
    check("Back to the suggestion: the setup as Claude wrote it", c.wait("steps_ = [...document.querySelectorAll('.ns-run > .ns-step:not(.ns-out)')].map(li => li.dataset.step).join(); steps_ === 'tree,gate,work,report,after:code-review'", 4), steps(c))
    # a poll while Start is held down
    got = kit.press_survives(c, "[data-key=ns-start]", "window.dispatchEvent(new Event('focus'))", "location.hash.startsWith('#/s/') || location.hash.includes('/~')", wait=0.6)
    check("a poll while Start is held: the press still starts the session", got is None, got)
    time.sleep(1)
    newest = sorted([x for x in api("GET", "/api/state")[1].get("sessions", []) if x.get("project") == "tidepool"], key=lambda x: x.get("created") or 0)[-1:]
    check("Start: one session, the request as the brief makes it (/goal …), Plan, its own worktree", newest and newest[0].get("mode") == "plan" and newest[0].get("isolate") is True
          and (newest[0].get("task") or "").startswith("/goal A page in Settings"), newest[:1])
    br.close(c)
    c = look("#/p/tidepool/new")
    check("after Start the page opens on an empty box (the setup isn't brought back)", c.js("document.querySelector('#ns-task').value") == "" and not c.js("!!document.querySelector('.ns-run')"))
    br.close(c)

    # ── a question, then the answer ──
    scenario("question", setup(), QUESTION)
    c = look("#/p/reef-log/new")
    type_in(c, "#ns-task", TASK)
    c.click("[data-key=ns-suggest]")
    check("a question first: the question, why, three answers; focus on the first", c.wait("!!document.querySelector('.ns-question h2.qa-q')", 10) and c.js("document.querySelectorAll('.ns-answers .btn').length") == 3
          and c.wait("document.activeElement?.dataset?.key === 'ns-answer-0'", 3), text(c, ".ns-setup"))
    check("…the cost said again: Answering asks Claude once more", "Answering asks Claude once more." in text(c, ".ns-question"))
    shot(c, "question-1440")
    shared(c, "a question at 1440")
    c.click("[data-key=ns-answer-1]")
    check("an answer makes the second call, and the setup comes", wait_setup(c) and len([x for x in calls() if x["answered"]]) == 1, calls()[-2:])
    br.close(c)

    # ── Stop, and the failures told apart ──
    scenario("ok", setup(), delay=30)
    c = look("#/p/kelp-api/new")
    type_in(c, "#ns-task", TASK)
    c.click("[data-key=ns-suggest]")
    c.wait("!!document.querySelector('[data-key=ns-stop]')", 4)
    c.click("[data-key=ns-stop]")
    check("Stop: the box is back with the words and the focus, nothing started", c.wait("document.activeElement?.id === 'ns-task' && document.querySelector('#ns-task').value.startsWith('Add a notifications')", 4)
          and not c.js("!!document.querySelector('.ns-wait')"), text(c, ".ns-main")[:200])
    check("…the hub has nothing running", kit.waited(lambda: not api("GET", "/api/advise?project=kelp-api")[1].get("running"), 5))
    for mode, words, name in (("fail", "Claude didn’t answer: Claude isn’t signed in on this Mac.", "failed"), ("budget", "It would have cost more than $1.00, so the hub stopped it.", "cap")):
        scenario(mode)
        c.click("[data-key=ns-suggest]")
        check(f"{name}: the fail line says so, with Try again and nothing else; the box keeps the words", c.wait(f"(document.querySelector('.ns-fail')?.innerText || '').includes({json.dumps(words)})", 10)
              and c.js("document.querySelectorAll('.ns-fail button').length === 1 && !!document.querySelector('.ns-fail [data-key=ns-retry]')")
              and c.js("document.querySelector('#ns-task').value").startswith("Add a notifications"), text(c, ".ns-failbox"))
        shot(c, f"{name}-1440")
    br.close(c)

    # ── the full form, and back ──
    c = look("#/p/harbor-api/new")
    type_in(c, "#ns-task", "Words for the full form")
    c.click("[data-key=ns-myself]")
    check("Set it up myself: today's full form, the words kept, Back to the setup above it", c.wait("!!document.querySelector('.composer') && !!document.querySelector('[data-key=ns-back]')", 4)
          and "Words for the full form" in (c.js("[...document.querySelectorAll('.composer textarea')].map(t => t.value).join()") or ""), text(c, "#view")[:200])
    c.click("[data-key=ns-back]")
    check("Back to the setup: the page again", c.wait("!!document.querySelector('.ns-main')", 4))
    br.close(c)

    # ── stale: the words, the project, old ──
    scenario("ok", setup(worktree_source="git", took=[{"source": "git", "line": "On main, nothing uncommitted."}]))
    c = look("#/p/lantern-app/new")
    type_in(c, "#ns-task", TASK)
    c.click("[data-key=ns-suggest]")
    wait_setup(c)
    c.click("[data-key=ns-change]")
    type_in(c, "#ns-task", "Something else entirely")
    check("stale words: This setup is for what you wrote before, the setup dimmed, Suggest again and Keep it", c.wait("(document.querySelector('.ns-stale')?.innerText || '').includes('This setup is for what you wrote before.')", 3)
          and c.js("document.querySelector('.ns-setup').classList.contains('ns-dim')") and c.js("!!document.querySelector('[data-key=ns-again]')"), text(c, ".ns-stalebox"))
    shot(c, "stale-words-1440")
    c.click("[data-key=ns-keep]")
    check("…Keep it: the line goes, the setup is usable", c.wait("!document.querySelector('.ns-stale') && !document.querySelector('.ns-setup.ns-dim')", 3))
    (LAB.home / "projects" / "lantern-app" / f"half-done-{int(time.time())}.txt").write_text("a change made after the setup was read\n")
    check("stale project: the git row says Now: …, and a line names the part it leans on", kit.waited(lambda: c.js("window.dispatchEvent(new Event('focus')); (document.querySelector('[data-src=git] .ns-fact')?.innerText || '').startsWith('Now:') && (document.querySelector('.ns-stale')?.innerText || '').includes('Where')"), 40, 2),
          [text(c, "[data-src=git]"), text(c, ".ns-stalebox")])
    check("…nothing in the setup changed by itself", c.js("document.querySelector('[data-key=ns-where-true]').getAttribute('aria-pressed')") == "true")
    shot(c, "stale-project-1440")
    check("the box open over a setup: Close and nothing else under it; This setup is for, with no Change it; no second cost line", c.js("!document.querySelector('.ns-ask').hidden")
          and c.js("[...document.querySelectorAll('.ns-buttons button')].map(b => b.dataset.key).join() === 'ns-close' && document.querySelector('.ns-ask .ns-cost').hidden && document.querySelector('.ns-ask .ns-quiet').hidden")
          and text(c, ".ns-said").startswith("This setup is for: “") and not c.js("!!document.querySelector('[data-key=ns-change]')"), [text(c, ".ns-buttons"), text(c, ".ns-said")[:60]])
    c.click("[data-key=ns-close]")
    check("…Close: the box goes, focus on Change it, and the stale line stays", c.wait("document.querySelector('.ns-ask').hidden && document.activeElement?.dataset?.key === 'ns-change'", 3)
          and c.wait("(document.querySelector('.ns-stale')?.innerText || '').includes('changed since this was read')", 2), text(c, ".ns-stalebox"))
    c.click("[data-key=ns-change]")
    check("…Change it again: the stale line stays", c.wait("!document.querySelector('.ns-ask').hidden", 3) and c.wait("(document.querySelector('.ns-stale')?.innerText || '').includes('changed since this was read')", 2), text(c, ".ns-stalebox"))
    c.click("[data-key=ns-close]")
    br.close(c)
    c = look("#/p/lantern-app/new", SETUP_READY, width=390, mobile=True)
    check("390: You wrote is cut, so Show all is there", c.js("(() => { const p = document.querySelector('.ns-said'), b = document.querySelector('[data-key=ns-showall]'); return p.scrollHeight > p.clientHeight + 1 && !b.hidden; })()"), text(c, ".ns-wroteline"))
    check("390: the Until field has a row of its own", c.js("(() => { const f = document.querySelector('#ns-until'), r = f.parentNode; return f.getBoundingClientRect().width >= r.getBoundingClientRect().width - 2; })()"))
    br.close(c)
    # The Until field: a row of its own whenever its part's body is under 560 px (the body's width, not the window's)
    UNTIL_ROW = "(() => { const f = document.querySelector('#ns-until'), r = f.parentNode, body = f.closest('.ns-partbody'); const own = f.getBoundingClientRect().width >= r.getBoundingClientRect().width - 2; return [Math.round(body.clientWidth), own]; })()"
    for width in (1440, 900):
        c = look("#/p/lantern-app/new", SETUP_READY, width=width)
        body, own = c.js(UNTIL_ROW) or [0, None]
        check(f"{width}: the Until field has a row of its own exactly when its part is under 560 px ({body} px)", own == (body < 560) and (width != 900 or body < 560), [body, own])
        br.close(c)
    c = look("#/p/lantern-app/new", SETUP_READY, width=900)
    type_in(c, "#ns-until", "The alerts page saves a choice")
    check("a finish line in words is quoted in the sentence under the picture, not mono", c.wait("(document.querySelector('.ns-runsay')?.innerText || '').includes('Claude works until “The alerts page saves a choice”, ')", 3)
          and not c.js("!!document.querySelector('.ns-runsay code')"), text(c, ".ns-runsay"))
    br.close(c)
    c = look("#/p/lantern-app/new", SETUP_READY)
    c.click("[data-key=ns-more-where]")
    check("More on Where links to that technique in the Playbook", c.wait("document.querySelector('[data-key=ns-playbook-where]')?.getAttribute('href') === '#/brief/playbook/worktree'", 3), c.js("document.querySelector('[data-key=ns-playbook-where]')?.getAttribute('href')"))
    c.click("[data-key=ns-playbook-where]")
    check("…and the Playbook opens on it", c.wait("location.hash === '#/brief/playbook/worktree' && (document.querySelector('#view')?.innerText || '').includes('Gives a session its own copy of the code')", 8), c.js("location.hash"))
    br.close(c)
    c = look("#/p/lantern-app/new", SETUP_READY)
    check("leaving and coming back: the setup is kept for this project", c.js("!!document.querySelector('.ns-run')"))
    c.click("[data-key=ns-over]")
    check("…Start over: an empty box", c.wait("document.querySelector('#ns-task').value === '' && !document.querySelector('.ns-run')", 3))
    br.close(c)

    # ── a press across a read the window's focus starts; overlapping reads ──
    scenario("ok", setup(), delay=2)
    c = look("#/p/kelp-api/new")
    type_in(c, "#ns-task", TASK)
    c.js("window._reads = 0; const f0 = window.fetch; window.fetch = (u, o) => { if (String(u).includes('/api/advise/sources')) _reads++; return f0(u, o); }; window._suggestBtn = document.querySelector('[data-key=ns-suggest]')")
    got = kit.press_survives(c, "[data-key=ns-suggest]", "window.dispatchEvent(new Event('focus'))", "document.querySelector('[data-key=ns-page]')?.dataset.stage === 'wait' || !!document.querySelector('.ns-run')", wait=0.8)
    check("a press on Suggest held across a read the window's focus starts: it still asks, and the button is the one pressed", got is None and c.js("window._reads") >= 1 and c.js("window._suggestBtn.isConnected"), [got, c.js("window._reads")])
    wait_setup(c)
    c.click("[data-key=ns-over]")
    c.wait("!document.querySelector('.ns-run')", 3)
    # An older read that answers last is dropped: the first read is held 1.5 s and says OLD READ; a second answers at once.
    c.js("""(() => { const f0 = window.fetch; let first = true;
      window.fetch = (u, o) => {
        if (first && String(u).includes('/api/advise/sources')) { first = false;
          const old = { project: 'kelp-api', sources: [{ id: 'notes', label: 'Notes', state: 'found', fact: 'OLD READ' }] };
          return new Promise((done) => setTimeout(() => done(new Response(JSON.stringify(old), { status: 200, headers: { 'Content-Type': 'application/json' } })), 1500)); }
        return f0(u, o); };
      window.dispatchEvent(new Event('focus'));
      setTimeout(() => window.dispatchEvent(new Event('focus')), 150); })()""")
    time.sleep(2.5)
    check("two reads overlap and the older answers last: the newer one stays on the page", "OLD READ" not in text(c, ".ns-read") and "README.md" in text(c, "[data-src=notes]"), text(c, "[data-src=notes]"))
    br.close(c)

    # ── long words and names; unreadable sources; every source missing; hostile words ──
    scenario("ok", setup(start="orchestrator", roles=["designer", "coder", "reviewer", "researcher"], skills=[{"id": "skill:harbour-master-of-ceremonies-and-every-berth-in-between", "text": "Use it."}, {"id": "skill:release-notes", "text": "x"}]))
    long_ = "mooring-desk-and-its-very-long-names"
    c = look(f"#/p/{long_}/new")
    type_in(c, "#ns-task", LONG_WORDS)
    c.click("[data-key=ns-suggest]")
    wait_setup(c)
    check("long words: You wrote is two lines, with Show all", c.js("(() => { const p = document.querySelector('.ns-said'); return p.getBoundingClientRect().height <= parseFloat(getComputedStyle(p).lineHeight) * 2 + 2; })()") and c.wait("!document.querySelector('[data-key=ns-showall]').hidden", 3))
    check("long names: a chip is at most 22ch, the whole name in its title", c.js("[...document.querySelectorAll('.ns-chip:not(.ns-add)')].every(b => b.title && b.getBoundingClientRect().width <= parseFloat(getComputedStyle(b).fontSize) * 22 + 2)"))
    check("…the team step names two roles, then and 2 more", "and 2 more" in text(c, "[data-step=team] b"), text(c, "[data-step=team]"))
    check("…its marks: one row of three, 20 px each", c.js("(() => { const m = [...document.querySelectorAll('[data-step=team] .ns-marks.row .mark')]; const t = m.map(x => x.getBoundingClientRect()); return m.length === 3 && t.every(r => Math.round(r.width) === 20 && Math.abs(r.top - t[0].top) < 1); })()"))
    check("…every step's title starts at the same place", c.js("(() => { const run = document.querySelector('.ns-run'); if (getComputedStyle(run).flexDirection !== 'column') return true; const xs = [...run.querySelectorAll('.ns-step:not(.ns-out) .ns-stepbtn > b')].map(b => Math.round(b.getBoundingClientRect().left)); return xs.every(x => x === xs[0]); })()"))
    check("…the Until line is cut at two lines", c.js("getComputedStyle(document.querySelector('[data-step=team] .ns-line3')).webkitLineClamp") == "2")
    shot(c, "long-1440")
    for width, mobile in ((390, True), (320, True)):
        c2 = look(f"#/p/{long_}/new", SETUP_READY, width=width, mobile=mobile)
        shot(c2, f"long-{width}")
        shared(c2, f"long words at {width}")
        check(f"{width}: the foot is stacked, the summary on its line and Start full width under it", c2.js("(() => { const f = document.querySelector('.ns-foot').getBoundingClientRect(), s = document.querySelector('.ns-summary').getBoundingClientRect(), b = document.querySelector('[data-key=ns-start]').getBoundingClientRect(); return s.bottom <= b.top + 1 && b.width >= f.width - 2 && s.width >= f.width - 2; })()"))
        check(f"{width}: the team's marks fit the slot, 12 px each", c2.js("[...document.querySelectorAll('[data-step=team] .ns-marks.row .mark')].every(m => Math.round(m.getBoundingClientRect().width) === 12)"))
        br.close(c2)
    c.click("[data-key=ns-change]")
    type_in(c, "#ns-task", "Something else entirely")
    c.wait("!!document.querySelector('.ns-stale')", 3)
    c.click("[data-key=ns-showall]")
    check("Show all redraws You wrote and the stale line stays", c.wait("document.querySelector('[data-key=ns-showall]')?.textContent === 'Show less'", 3)
          and c.wait("(document.querySelector('.ns-stale')?.innerText || '').includes('This setup is for what you wrote before.')", 2), text(c, ".ns-stalebox"))
    br.close(c)
    c = look("#/p/atlas-notes/new")
    check("unreadable: package.json isn't text, with the warning mark; README.md leads out of the project, so it wasn't read", c.js("document.querySelector('[data-src=tests]').classList.contains('unreadable') && !!document.querySelector('[data-src=tests] .ns-fact svg')")
          and "README.md points outside the project" in text(c, "[data-src=notes]"), text(c, ".ns-read"))
    check("…the made-up key behind the link is never shown", "not a key" not in text(c, ".ns-read"))
    check("…Notes found CLAUDE.md but not README.md: the row carries the warning mark", c.js("!!document.querySelector('[data-src=notes] .ns-fact svg')"), text(c, "[data-src=notes]"))
    shot(c, "unreadable-1440")
    br.close(c)
    scenario("ok", setup(worktree=False, ask="one", took=[], skills=[]))
    c = look("#/p/empty-dock/new")
    type_in(c, "#ns-task", "Start a small page that lists the berths.")
    c.click("[data-key=ns-suggest]")
    check("every source missing: the hub found little to read; no Where part (not a repository)", wait_setup(c) and "The hub found little to read in empty-dock" in text(c, ".ns-setup") and not c.js("!!document.querySelector('[data-part=where]')"), text(c, ".ns-setup")[:300])
    shot(c, "missing-1440")
    br.close(c)
    scenario("ok", setup(outcome=kit.HOSTILE[4] + " " + kit.HOSTILE[0], why=kit.HOSTILE[1], ask_why=kit.HOSTILE[2], took=[{"source": "notes", "line": kit.HOSTILE[4]}]))
    c = look("#/p/harbor-api/new")
    type_in(c, "#ns-task", kit.HOSTILE[4])
    c.click("[data-key=ns-suggest]")
    wait_setup(c)
    c.js("document.querySelector('.ns-req').open = true")
    probs = kit.hostile_ok(c, ".ns", [kit.HOSTILE[4], kit.HOSTILE[0], kit.HOSTILE[2]])
    check("hostile words from the answer and the box are text, and nothing made from them runs", not probs, probs)
    c.click("[data-key=ns-over]")
    br.close(c)

    # ── every width, both themes: nothing sideways, 44 px on a phone ──
    scenario("ok", setup())
    c = look("#/p/tidepool/new")
    type_in(c, "#ns-task", TASK)
    c.click("[data-key=ns-suggest]")
    wait_setup(c)
    br.close(c)
    for width in (1440, 1024, 900, 390, 320):
        mobile = width < 760
        c = look("#/p/tidepool/new", SETUP_READY, width=width, mobile=mobile)
        shot(c, f"setup-{width}")
        shared(c, f"a setup at {width}")
        if width < 1100:
            check(f"{width}: the evidence is one closed line above the box", c.js("document.querySelector('.ns-evbtn')?.getAttribute('aria-expanded')") == "false" and c.js("document.querySelector('.ns-read').hidden"))
        if mobile:
            small = kit.small_targets(c, ".ns-main")
            check(f"{width}: every target in the page is 44 px", not small, small)
            check(f"{width}: the run is a column", c.js("getComputedStyle(document.querySelector('.ns-run')).flexDirection") == "column")
        br.close(c)
    for width in (390, 320):
        c = look("#/p/harbor-api/new", width=width, mobile=True)
        shot(c, f"nothing-typed-{width}")
        shared(c, f"nothing typed at {width}")
        check(f"{width}: Suggest a setup comes first, full width", c.js("(() => { const a = document.querySelector('[data-key=ns-suggest]').getBoundingClientRect(), b = document.querySelector('[data-key=ns-plain]').getBoundingClientRect(); return a.top < b.top && a.width > innerWidth * 0.8; })()"))
        small = kit.small_targets(c, ".ns-main")
        check(f"{width}: every target is 44 px", not small, small)
        br.close(c)

    # ── keyboard, ⌘↵, reduced motion ──
    c = look("#/p/tidepool/new", SETUP_READY)
    c.js("document.querySelector('.ns-req').open = true")
    got = kit.keyboard_reach(c, ".ns-main", most=200)
    check("every control on the setup is reached by Tab, focus shows", not got["missed"] and not got["unseen"], got)
    br.close(c)
    c = tab(reduce=True)
    br.load(c, "#/p/tidepool/new", SETUP_READY)
    c.click("[data-key=ns-where-false]")
    time.sleep(0.05)
    moving = kit.still_motion(c, ".ns")
    check("reduced motion: nothing moves; a step leaves at once", not moving and not c.js("!!document.querySelector('.ns-step.ns-out')"), moving)
    br.close(c)
    c = look("#/p/harbor-api/new")
    type_in(c, "#ns-task", "Plain start words")
    c.key("Enter", 4)  # ⌘↵
    check("⌘↵ is Start (without advice): a session opens, no call", c.wait("location.hash.startsWith('#/s/') || location.hash.includes('/~')", 6) and not [x for x in calls() if x["at"] > time.time() - 5], c.js("location.hash"))
    br.close(c)

    # ── the settings answer late ──
    bad = kit.settings_late(br, "#/p/tidepool/new", "document.querySelector('.composer') ? 'the old form' : ''", "!!document.querySelector('.ns-main')")
    check("settings late: no old form drawn first, then the page", not bad, bad)

    # ── the switch off: today's page, no request, no trace ──
    put({"feature_advice": False})
    out = kit.off_trace(br, ["#/", "#/p/tidepool/new", "#/p/harbor-api/new"], [r"/api/advise"], [".ns", ".ns-read", "[data-key=ns-suggest]", "[data-key=ns-back]"], words=["Suggest a setup", "What the hub read"], loads=2)
    check("off: no request to /api/advise on any page", not out["asked"], out["asked"])
    check("off: no trace of the setup", not out["seen"], out["seen"])
    check("off: no error", not out["errors"], out["errors"])
    check("off: the server answers 404", api("GET", "/api/advise/sources?project=tidepool")[0] == 404)
    c = look("#/p/tidepool/new", "document.querySelector('.composer')")
    check("off: New session is today's page", c.js("!!document.querySelector('.composer') && !document.querySelector('.ns')"))
    br.close(c)
    put({"feature_advice": True})
finally:
    br.stop()
    LAB.stop()
    LAB.clear()
    HOLD.unlink(missing_ok=True)
    if not started:
        print(LAB.start())

print(f"\n{'ALL PASS' if not failures else f'{failures} FAILED'}  (shots in {SHOTS})")
sys.exit(1 if failures else 0)
