#!/usr/bin/env python3
"""Offline checks of learning (hub_learn.py): a dream's role proposals read from a project's open proposal, the old and
new words the hub makes from the role as it is now, every refusal (unknown change, stale, the limit, a stale stamp,
"everywhere" with a project's name in it), the person's yes through hub_roles' person path (a version with source
"dream", the item ticked and marked in the proposal, a lesson), undo, the dream's no, the skip list, "did it help" and
"how it is doing" counted from evidence, and the kit's record of the hub's answers once the proposal is applied.

No Claude session, no network, and no real store: the home folder is a temporary one with two made-up projects
(tidepool, harbor-api) that the kit's own installer set up, and the six HUB_* variables describe a throwaway second
instance (set here). The hub's own request handler answers on a spare loopback port inside this script.

Run from hub/: /usr/bin/python3 tests/learn_check.py
"""
import ast, asyncio, http.client, json, os, subprocess, sys, tempfile, threading, time
from pathlib import Path

SCRATCH = Path(os.environ.get("LEARN_CHECK_DIR") or "/private/tmp/claude-502/s/508013870554/scratchpad/p3-check")
SCRATCH.mkdir(parents=True, exist_ok=True)
ROOT = Path(os.path.realpath(tempfile.mkdtemp(prefix="learn-check-", dir=SCRATCH)))
HOME = ROOT / "home"
KIT = Path(__file__).resolve().parents[2] / "agent-memory-kit"
HUB = Path(__file__).resolve().parents[1]
STATE = ROOT / "state"
for folder in (HOME, ROOT / "jobs", STATE / "events"):
    folder.mkdir(parents=True)
CONFIG = ROOT / "config.json"
CONFIG.write_text(json.dumps({"login": "you@example.com", "origin": "http://127.0.0.1:8742", "settings": {}}))
os.environ.update({"HOME": str(HOME), "HUB_PORT": "8742", "HUB_PREVIEW_PORT": "8743", "HUB_STATE": str(STATE), "HUB_TMUX": "agent-hub-orch-p3-check",
                   "HUB_CONFIG": str(CONFIG), "HUB_KIT": str(KIT), "HUB_JOBS": str(ROOT / "jobs"), "AGENT_KIT_NO_SCHEDULE": "1", "AGENT_MEMORY_LAUNCHCTL": "none"})
for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "AGENT_MEMORY_DIR", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PROJECT_DIR"):
    os.environ.pop(name, None)
sys.path.insert(0, str(HUB))
fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:800]}]"), flush=True)
    fails += 0 if ok else 1


def sh(*args, cwd=None, env=None):
    return subprocess.run(list(map(str, args)), cwd=cwd, capture_output=True, text=True, env={**os.environ, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", **(env or {})})


def settings(**values):
    raw = json.loads(CONFIG.read_text())
    raw["settings"] = {**raw.get("settings", {}), **values}
    spare = CONFIG.with_suffix(".tmp")
    spare.write_text(json.dumps(raw))
    os.replace(spare, CONFIG)


# ── the made-up world: two projects with the kit ──
for key, value in (("user.name", "lab"), ("user.email", "lab@example.com"), ("init.defaultBranch", "main")):
    sh("git", "config", "--global", key, value)
REPOS = {}
for name in ("tidepool", "harbor-api"):
    repo = HOME / "projects" / name
    repo.mkdir(parents=True)
    (repo / "README.md").write_text(f"# {name}\n")
    sh("git", "init", "-q", cwd=repo)
    sh("git", "add", "-A", cwd=repo)
    sh("git", "commit", "-qm", "base", cwd=repo)
    made = sh("sh", KIT / "install-store.sh", name, repo)
    check(f"the kit installs into {name}", made.returncode == 0, made.stdout[-400:] + made.stderr[-400:])
    REPOS[name] = repo
S = HOME / "agent-memory" / "tidepool"

import hub_base as base  # noqa: E402
import hub_learn as learn  # noqa: E402
import hub_roles as roles  # noqa: E402
import server  # noqa: E402

check("hub_learn.py is Python 3.9", bool(ast.parse((HUB / "hub_learn.py").read_text(), feature_version=(3, 9))))
loop = asyncio.new_event_loop()
srv = loop.run_until_complete(asyncio.start_server(server.handle, "127.0.0.1", 0))
port = srv.sockets[0].getsockname()[1]
threading.Thread(target=loop.run_forever, daemon=True).start()
OWNER = {"Host": server.APP_HOST, "Tailscale-User-Login": server.OWNER}
WRITE = {**OWNER, "Origin": server.ORIGIN, "Content-Type": "application/json"}
ROLES = Path(os.path.realpath(CONFIG)).parent / "roles"
ACTIONS = STATE / "person-actions.jsonl"


def call(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    c.request(method, path, json.dumps(body) if body is not None else None, OWNER if method == "GET" else WRITE)
    r = c.getresponse()
    data = r.read()
    try:
        return r.status, json.loads(data or b"{}")
    except ValueError:
        return r.status, {"raw": data[:200]}


def kit_py(project, code):
    return sh("/usr/bin/python3", "-c", "import sys; sys.path.insert(0, 'scripts')\n" + code, cwd=REPOS[project])


def item(n, title, change, rid="designer", seen="2/3 sessions", evidence="5e55a001, 5e55a004", watch='{"kinds":["review-finding","step-sent-back"],"step":"states"}'):
    return (f'- [ ] {n}. role:{rid} — change — "{title}"\n      why: The Designer knew to design every state, and twice left out the empty one. A step it can\'t finish without the list is stronger. · seen: {seen} · evidence: {evidence}\n'
            f"      row: skipped\n      change: {change}\n      watch: {watch}")


def open_proposal(project, name, items):
    store = HOME / "agent-memory" / project
    (store / "dreams").mkdir(exist_ok=True)
    (store / "dreams" / name).write_text(f"# Dream 2026-12-17 — 4 sessions, {len(items)} proposed changes\n## Summary\nA role left out a state twice.\n"
                                         "## Proposed changes (tick to approve)\n- [ ] 1. project/gotchas.md — add — \"- [2026-12-17] A made-up trap → a made-up fix (checked: a test)\"\n"
                                         "      why: seen twice · seen: 2/4 sessions · cost: ~3 · evidence: 5e55a001\n"
                                         "## Roles (how a role works; your yes is given in the hub)\n" + "\n".join(items) + "\n## Trend\nFirst dream.\n")
    got = kit_py(project, f"import dream_proposal, time; dream_proposal.opened(dream_proposal.MEM, {name!r}, time.time() - 600)")
    sh("git", "add", "-A", cwd=store)
    sh("git", "commit", "-qm", f"dream: {name}", cwd=store)
    return got


def rows(project, items):
    folder = STATE / "evidence"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"{project}.jsonl", "a") as f:
        for r in items:
            f.write(json.dumps({"project": project, **r}) + "\n")


iso = lambda at: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))

try:
    # ── off means off ──
    settings(feature_learning=False)
    status, _ = call("GET", "/api/learn")
    check("off: GET /api/learn is a 404", status == 404, status)
    check("off: a role's page asks nothing it can get", call("GET", "/api/learn/role/designer")[0] == 404)
    check("off: a yes is a 404", call("POST", "/api/learn/tidepool/0123456789ab/yes", {"scope": "project"})[0] == 404)
    check("off: nothing was written", not (STATE / "learning").exists())
    settings(feature_learning=True, feature_orchestrator=False)
    check("with roles off, learning is off too: 404", call("GET", "/api/learn")[0] == 404)
    settings(feature_orchestrator=True)
    check("on: nothing open, nothing proposed", call("GET", "/api/learn") == (200, {"proposals": [], "waiting": 0}), call("GET", "/api/learn"))
    call("GET", "/api/roles")  # the first use seeds the four starters
    designer = json.loads((ROLES / "designer" / "role.json").read_text())

    # ── a made-up proposal with role items, in a throwaway store ──
    CHECK = '{"op":"gate","step":"states","gate":"check","list":["Empty","Loading","One item","Very many","Long names","Failed","Offline"]}'
    got = open_proposal("tidepool", "2026-12-17-proposal.md", [
        item(2, "Add a check to the Designer's Design every state", CHECK),
        item(3, "Rename a step", '{"op":"rename","step":"states"}'),
        item(4, "Add a check to a step that is gone", '{"op":"gate","step":"gone","gate":"wait"}'),
        item(5, "Say done means a check on tidepool's tide tables", '{"op":"done-add","text":"The tidepool tide tables are checked"}'),
        item(6, "Add a proof to done means", '{"op":"done-add","text":"Every state is in the mock-up, named as the list names it"}'),
    ])
    check("a made-up proposal is open in tidepool's store", got.returncode == 0, got.stderr[-400:])
    rows("tidepool", [{"at": iso(time.time() - 7200), "kind": "review-finding", "session": "5e55a001", "role": "designer", "version": 1, "run": "r-aaaa0001", "by": "reviewer", "text": "No empty state on the notifications page"}])
    status, listed = call("GET", "/api/learn")
    by_title = {p["title"]: p for p in listed.get("proposals", [])}
    p = by_title.get("Add a check to the Designer's Design every state", {})
    check("GET /api/learn: each role item of the open proposal, parsed (section kind roles)", status == 200 and len(listed["proposals"]) == 5 and listed["waiting"] == 5, listed)
    check("…its id is the kit's item id, with the project, the proposal and the role", p.get("project") == "tidepool" and p.get("proposal") == "2026-12-17-proposal.md" and p.get("role") == "designer" and len(p.get("id", "")) == 12 and p.get("name") == "Designer", p)
    check("…the old and new words are the hub's, from the role as it is now", p.get("old") == "After “Design every state”: check the list — " + " · ".join(designer["steps"][3]["checklist"]) or p.get("old", "").startswith("After “Design every state”:"), p.get("old"))
    check("…new: the change applied", p.get("new") == "After “Design every state”: check the list — Empty · Loading · One item · Very many · Long names · Failed · Offline", p.get("new"))
    check("…why, seen, row, watch, the size (used, limit, after), project by default", p.get("why", "").startswith("The Designer knew") and p.get("seen") == "2/3 sessions" and p.get("row") == "skipped"
          and p.get("watch", {}).get("step") == "states" and p.get("size", {}).get("limit") == designer.get("limit", 8000) and isinstance(p["size"].get("after"), int) and p["size"]["used"] > 0 and p.get("scope_default") == "project", p)
    check("…the evidence from the hub's own rows: the Reviewer's finding, and a token it can't find said so", any("The Reviewer found: No empty state" in e["text"] for e in p.get("evidence", []))
          and any("not in the hub's evidence" in e["text"] for e in p.get("evidence", [])), p.get("evidence"))
    check("…can: this project and everywhere, not stale", p.get("can", {}).get("project") and p["can"].get("everywhere") and not p.get("stale"), p.get("can"))
    unknown = by_title.get("Rename a step", {})
    check("an unknown change is refused: stale, with a sentence", unknown.get("stale") and "isn't a change the hub can make" in unknown.get("stale_why", ""), unknown)
    gone = by_title.get("Add a check to a step that is gone", {})
    check("a change whose step is gone is stale, and says the role changed", gone.get("stale") and "isn't in the role any more" in gone.get("stale_why", ""), gone)
    status, said = call("POST", f"/api/learn/tidepool/{gone.get('id')}/yes", {"scope": "project", "stamp": gone.get("stamp")})
    check("…and Yes on it is refused with that sentence", status == 409 and "isn't in the role any more" in said.get("error", ""), (status, said))
    named = by_title.get("Say done means a check on tidepool's tide tables", {})
    check("new words that name a hub project can't go everywhere", named.get("can", {}).get("project") and not named["can"].get("everywhere") and "tidepool" in named["can"].get("why_not", ""), named.get("can"))
    status, said = call("POST", f"/api/learn/tidepool/{named.get('id')}/yes", {"scope": "everywhere", "stamp": named.get("stamp")})
    check("…and Everywhere on it is refused", status == 409 and "name the project tidepool" in said.get("error", ""), (status, said))
    status, said = call("POST", f"/api/learn/tidepool/{p.get('id')}/yes", {"scope": "project", "stamp": "not-what-you-read"})
    check("a yes whose stamp isn't what the page read is refused, with the stamp now", status == 409 and said.get("reason") == "stale" and said.get("stamp") == p.get("stamp"), (status, said))
    status, said = call("POST", f"/api/learn/tidepool/{p.get('id')}/yes", {"scope": "nowhere", "stamp": p.get("stamp")})
    check("a scope that isn't one is a 400", status == 400, (status, said))
    status, said = call("POST", "/api/learn/tidepool/ffffffffffff/yes", {"scope": "project", "stamp": "x"})
    check("an item that isn't open is refused", status == 409 and "isn't open any more" in said.get("error", ""), (status, said))
    status, said = call("POST", f"/api/p/tidepool/dream/tick", {"file": "2026-12-17-proposal.md", "line": 7, "checked": True, "expect": "x"})
    text = (S / "dreams" / "2026-12-17-proposal.md").read_text()
    line = next(i for i, l in enumerate(text.split("\n")) if l.startswith("- [ ] 2. role:"))
    sha = __import__("hub_data").sha(text)
    status, said = call("POST", f"/api/p/tidepool/dream/tick", {"file": "2026-12-17-proposal.md", "line": line, "checked": True, "expect": sha})
    check("the Dreams page's tick can't answer a role item", status == 409 and "role's page" in said.get("error", ""), (status, said))

    # ── yes, in this project ──
    before_actions = len(ACTIONS.read_text().splitlines()) if ACTIONS.exists() else 0
    status, said = call("POST", f"/api/learn/tidepool/{p['id']}/yes", {"scope": "project", "stamp": p["stamp"]})
    check("Yes (this project): answered, with the role, its version and a lesson", status == 200 and said.get("role") == "designer" and said.get("lesson", {}).get("scope") == "project"
          and "running ones keep theirs" in said.get("said", ""), (status, said))
    own = json.loads((ROLES / "designer" / "projects" / "tidepool.json").read_text()) if (ROLES / "designer" / "projects" / "tidepool.json").exists() else {}
    check("…written as tidepool's own version through hub_roles, source dream, the proposal as its why", own.get("source") == "dream" and "2026-12-17-proposal.md" in own.get("why", "")
          and any(s.get("id") == "states" and s.get("gate") == "check" and "Empty" in s.get("checklist", []) for s in own.get("parts", {}).get("steps", [])), own)
    check("…the role everywhere is as it was", json.loads((ROLES / "designer" / "role.json").read_text())["version"] == designer["version"])
    check("…signed as the hub's own (no change made outside)", not roles.one("designer").get("projects", {}).get("tidepool", {}).get("outside"), roles.one("designer").get("projects"))
    check("…written down as the person's action", ACTIONS.exists() and any(json.loads(l).get("action") == "role-project" for l in ACTIONS.read_text().splitlines()[before_actions:]))
    text = (S / "dreams" / "2026-12-17-proposal.md").read_text()
    check("…the item ticked in the proposal, with the hub's answered: line", "- [x] 2. role:designer" in text and "      answered: yes in the hub, in tidepool, version 1" in text, text[-900:])
    lesson_file = STATE / "learning" / "lessons" / f"{said.get('lesson', {}).get('id')}.json"
    lesson = json.loads(lesson_file.read_text()) if lesson_file.exists() else {}
    check("…a lesson file: role, versions, scope, what, where from, watch", lesson.get("role") == "designer" and lesson.get("scope") == "project" and lesson.get("project") == "tidepool"
          and lesson.get("own_version") == 1 and lesson.get("from", {}).get("proposal") == "2026-12-17-proposal.md" and lesson.get("watch", {}).get("step") == "states", lesson)
    status, again = call("POST", f"/api/learn/tidepool/{p['id']}/yes", {"scope": "project", "stamp": p["stamp"]})
    check("a second yes is refused: answered already", status == 409 and "answered this already" in again.get("error", ""), (status, again))
    listed = call("GET", "/api/learn")[1]
    check("…and the list says it was said yes to, and waits for one less", any(x.get("said") == "yes" for x in listed["proposals"]) and listed["waiting"] == 4, listed["waiting"])

    # ── undo ──
    status, undone = call("POST", f"/api/learn/lessons/{lesson.get('id')}/undo", {})
    check("Undo: tidepool's own version goes back (cleared, as a version)", status == 200 and not (ROLES / "designer" / "projects" / "tidepool.json").exists(), (status, undone))
    check("…the lesson is marked undone", json.loads(lesson_file.read_text()).get("undone"))
    check("…a second undo is refused", call("POST", f"/api/learn/lessons/{lesson.get('id')}/undo", {})[0] == 409)
    check("…a lesson id that isn't one is a 404", call("POST", "/api/learn/lessons/..%2Fx/undo", {})[0] == 404)

    # ── yes, everywhere; then undo ──
    q = {x["title"]: x for x in call("GET", "/api/learn")[1]["proposals"]}["Add a proof to done means"]  # read again: tidepool's own version moved
    status, said = call("POST", f"/api/learn/tidepool/{q['id']}/yes", {"scope": "everywhere", "stamp": q["stamp"]})
    now = json.loads((ROLES / "designer" / "role.json").read_text())
    check("Yes (everywhere): a new version of the role, source dream", status == 200 and now["version"] == designer["version"] + 1 and now["source"] == "dream"
          and now["done"][-1].startswith("Every state is in the mock-up"), (status, said, now.get("version"), now.get("source")))
    hist = roles.history("designer")
    check("…History names where it came from", hist[0]["from"] == "A dream's proposal you said yes to", hist[0])
    lid = said.get("lesson", {}).get("id")
    status, undone = call("POST", f"/api/learn/lessons/{lid}/undo", {})
    back = json.loads((ROLES / "designer" / "role.json").read_text())
    check("Undo (everywhere): back to the version before, as a new version (hub_roles.back)", status == 200 and back["version"] == designer["version"] + 2 and back["done"] == designer["done"], (status, undone))

    # ── no ──
    status, said = call("POST", f"/api/learn/tidepool/{named['id']}/no", {})
    text = (S / "dreams" / "2026-12-17-proposal.md").read_text()
    check("No: the dream's no, in the proposal (unticked, answered: no)", status == 200 and "answered: no in the hub" in text and "won't come back unless it happens again" in said.get("said", ""), (status, said))
    check("…written down as the person's action", any(json.loads(l).get("action") == "role-no" for l in ACTIONS.read_text().splitlines()))

    # ── the kit's record once the proposal is applied: the yes is done, the no is one no ──
    text = (S / "dreams" / "2026-12-17-proposal.md").read_text().replace("- [ ] 1. project/gotchas.md", "- [x] 1. project/gotchas.md", 1)
    (S / "dreams" / "2026-12-17-proposal.md").write_text(text)
    applied = sh("/usr/bin/python3", "scripts/dream_apply.py", cwd=REPOS["tidepool"])
    closed = kit_py("tidepool", "import dream_proposal; print(dream_proposal.mark_applied(dream_proposal.MEM))")
    ledger = json.loads((S / "dreams" / "proposals.json").read_text())
    left = {e["item"].split(" — ")[-1].strip('"'): e for e in ledger["left"]}
    check("the kit, applied: a role item said yes to in the hub is done; one said no to counts one no; one not answered goes on without",
          "Add a check to the Designer's Design every state" not in left and left.get("Say done means a check on tidepool's tide tables", {}).get("left") == 1
          and left.get("Rename a step", {}).get("left") == 0, (ledger["left"], applied.stdout[-600:], closed.stdout[-300:], closed.stderr[-300:]))
    check("…with nothing waiting for the person in the kit", not any(e["waiting"] for e in ledger["left"]), ledger["left"])
    check("nothing open: nothing proposed", call("GET", "/api/learn")[1]["proposals"] == [])

    # ── the limit: a full role's change ──
    small = {"id": "notes-keeper", "name": "Notes keeper", "use_when": "Notes need keeping.", "instructions": "Keep notes. " * 60, "limit": 1000,
             "steps": [{"id": "write", "name": "Write", "do": "Write the notes.", "produces": "a file", "gate": "go"}], "done": ["A file of notes"], "skills": {"always": [], "may": []}}
    status, made = call("POST", "/api/roles", {"role": small})
    check("a made-up full role (its limit 1,000)", status == 200, made)
    open_proposal("harbor-api", "2026-12-18-proposal.md", [
        item(2, "Add a long proof", '{"op":"done-add","text":"' + "Every note names its source and the day it was written, " * 4 + '"}', rid="notes-keeper"),
        item(3, "Add a proof and make room", '{"op":"done-add","text":"Every note names its source","also":[{"op":"instructions","old":"' + ("Keep notes. " * 60).strip() + '","new":"Keep notes."}]}', rid="notes-keeper"),
    ])
    found = {x["title"]: x for x in call("GET", "/api/learn")[1]["proposals"]}
    full = found.get("Add a long proof", {})
    check("a change that would take a full role past its limit is stale, with the numbers", full.get("stale") and "over its limit of 1,000" in full.get("stale_why", ""), full)
    room = found.get("Add a proof and make room", {})
    check("…with also that makes room it can be said yes to, and also is shown as old and new words", not room.get("stale") and room.get("also") and room["also"][0]["new"] == "What it cares about: Keep notes."
          and room["size"]["after"] < room["size"]["used"], room)

    # ── the skip list ──
    settings(learning_skip=["harbor-api"])
    check("a project kept out of learning: none of its proposals", not any(x["project"] == "harbor-api" for x in call("GET", "/api/learn")[1]["proposals"]))
    status, said = call("POST", f"/api/learn/harbor-api/{room.get('id')}/yes", {"scope": "project", "stamp": room.get("stamp")})
    check("…and a yes for it is refused", status == 409 and "kept out of learning" in said.get("error", ""), (status, said))
    settings(learning_skip=[])

    # ── how it is doing, and did it help, counted from evidence ──
    t0 = time.time() - 30 * 86400

    def runs(project, role, n, start, back=(), version=1, step="states", end="run-finished"):
        out = []
        for i in range(n):
            at = start + i * 3600
            rid = f"{role[:3]}-{project[:3]}-{int(start)}-{i}"
            if i in back:
                out.append({"at": iso(at), "kind": "review-finding", "session": "5eed0001", "role": role, "version": version, "step": step, "run": rid, "by": "reviewer", "text": "No empty state again"})
            out.append({"at": iso(at + 60), "kind": end, "session": "5eed0001", "role": role, "version": version, "run": rid, "by": "hub"})
        return out
    STATE.joinpath("evidence").mkdir(exist_ok=True)
    for f in (STATE / "evidence").glob("*.jsonl"):
        f.unlink()
    rows("tidepool", runs("tidepool", "researcher", 6, t0))
    rows("tidepool", runs("tidepool", "coder", 14, t0, back=(1, 2, 3)))
    rows("harbor-api", runs("harbor-api", "reviewer", 3, t0))
    doing = call("GET", "/api/learn/role/researcher")[1]["doing"]
    check("how it is doing, 6 runs: each case, newest first, and no rate", doing["runs"] == 6 and doing["words"] == "6 runs so far. That is too few for a percentage, so here is each one."
          and doing["cases"][0]["at"] > doing["cases"][-1]["at"] and all(c["end"] == "accepted" for c in doing["cases"]) and "%" not in json.dumps(doing), doing)
    doing = call("GET", "/api/learn/role/coder")[1]["doing"]
    check("how it is doing, 14 runs: counts in words, never a percentage", doing["words"] == "14 runs. 11 were accepted the first time, 3 were sent back." and "%" not in doing["words"], doing["words"])
    check("a role that hasn't run: says so", call("GET", "/api/learn/role/designer")[1]["doing"] == {"runs": 0, "cases": [], "words": "It hasn't run yet."})
    check("a role that isn't one: 404", call("GET", "/api/learn/role/constructor")[0] == 404 and call("GET", "/api/learn/role/..")[0] == 404)
    settings(learning_skip=["harbor-api"])
    check("a project kept out: nothing from it counted on a role's page", call("GET", "/api/learn/role/reviewer")[1]["doing"]["runs"] == 0)
    settings(learning_skip=[])
    check("…and back in, it is counted", call("GET", "/api/learn/role/reviewer")[1]["doing"]["runs"] == 3)

    folder = STATE / "learning" / "lessons"
    for f in folder.glob("*.json"):
        f.unlink()
    L = lambda lid, at, watch=None: {"id": lid, "role": "researcher", "name": "Researcher", "version": 1, "before": 0, "scope": "everywhere", "what": f"Lesson {lid}",
                                    "from": {"project": "tidepool", "proposal": "2026-12-01-proposal.md", "at": int(at)}, "watch": watch or {"kinds": ["review-finding"], "words": ["empty"]}}
    for f in (STATE / "evidence").glob("*.jsonl"):
        f.unlink()
    rows("tidepool", runs("tidepool", "researcher", 8, t0 + 10 * 86400))
    rows("tidepool", runs("tidepool", "researcher", 8, t0 + 20 * 86400, back=(2, 5)))
    (folder / "l1000000000000.json").write_text(json.dumps(L("l1000000000000", time.time())))
    (folder / "l1000000000001.json").write_text(json.dumps({**L("l1000000000001", t0 + 10 * 86400 - 10), "watch": {"kinds": ["review-finding"], "words": ["empty"]}}))
    lessons = {l["id"]: l for l in call("GET", "/api/learn/role/researcher")[1]["lessons"]}
    check("did it help, 0 runs since: Too early to say", lessons["l1000000000000"]["words"] == "Too early to say" and lessons["l1000000000000"]["since"]["runs"] == 0, lessons["l1000000000000"])
    check("did it help, 16 runs since, two came back", lessons["l1000000000001"]["since"]["runs"] == 16 and lessons["l1000000000001"]["since"]["came_back"] == 2
          and lessons["l1000000000001"]["words"] == "It came back twice in 16 runs", lessons["l1000000000001"]["words"])
    (folder / "l1000000000002.json").write_text(json.dumps(L("l1000000000002", t0 + 10 * 86400 - 10)))
    (folder / "l1000000000002.json").write_text(json.dumps({**L("l1000000000002", t0 + 10 * 86400 - 10), "watch": {"kinds": ["review-finding"], "words": ["a word nobody wrote"]}}))
    for f in (STATE / "evidence").glob("*.jsonl"):
        f.unlink()
    rows("tidepool", runs("tidepool", "researcher", 8, t0 + 10 * 86400))
    lessons = {l["id"]: l for l in call("GET", "/api/learn/role/researcher")[1]["lessons"]}
    check("did it help, 8 runs, none came back: It hasn't come back in 8 runs", lessons["l1000000000002"]["words"] == "It hasn't come back in 8 runs" and len(lessons["l1000000000002"]["since"]["cases"]) == 8, lessons["l1000000000002"])
    rows("tidepool", runs("tidepool", "researcher", 8, t0 + 15 * 86400, back=(1, 6)))
    lessons = {l["id"]: l for l in call("GET", "/api/learn/role/researcher")[1]["lessons"]}
    check("did it help, 8 more runs with two returns: It came back twice in 16 runs", lessons["l1000000000001"]["words"] == "It came back twice in 16 runs", lessons["l1000000000001"]["words"])
    for f in (STATE / "evidence").glob("*.jsonl"):
        f.unlink()
    rows("tidepool", runs("tidepool", "researcher", 12, t0 + 10 * 86400))
    lessons = {l["id"]: l for l in call("GET", "/api/learn/role/researcher")[1]["lessons"]}
    check("did it help, 12 runs: the count goes on past ten", lessons["l1000000000002"]["words"] == "It hasn't come back in 12 runs", lessons["l1000000000002"]["words"])
    rows("tidepool", runs("tidepool", "researcher", 2, t0 + 25 * 86400, version=0))
    lessons = {l["id"]: l for l in call("GET", "/api/learn/role/researcher")[1]["lessons"]}
    check("…runs at a version before the lesson's aren't counted", lessons["l1000000000002"]["since"]["runs"] == 12, lessons["l1000000000002"]["since"]["runs"])

    # ── off again: no trace ──
    settings(feature_learning=False)
    check("off again: every route a 404", all(call(m, u, b)[0] == 404 for m, u, b in (("GET", "/api/learn", None), ("GET", "/api/learn/role/researcher", None), ("POST", "/api/learn/lessons/l1000000000002/undo", {}))))
finally:
    pass

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}  ({ROOT})")
sys.exit(1 if fails else 0)
