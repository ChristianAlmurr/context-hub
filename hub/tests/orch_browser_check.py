#!/usr/bin/env python3
"""The orchestrator's pages in the real page (ui/orch.js, ui/orch.css, their hooks in app.js and crew.js), in headless
Chrome: the plan and your answer to it (change a row, move it, take it out, approve, work alone, say what to change, a
plan that changed since you looked), a role's question answered in the conversation and on Home, the quiet line in the
sidebar, the team in Crew and Map with its steps and what was handed over, stopping one role and everything, the keys,
a phone's sheets, every state a session can be in, and with Settings › Features › Orchestrator and roles off, no trace
of any of it and no request to /api/orch. A plain session looks as it did.

Starts no Claude. Each made-up orchestrator session is what the hub itself writes (<state>/orch/<sid>/…, through
hub_orch's own functions: the person's decisions signed with the hub's key) beside a session row, a short transcript and,
for a session that is open, a tmux pane showing a screen captured from Claude Code (tests/screens).

Runs against a second instance (the six HUB_* variables, see tests/instance.py) in a throwaway project it removes.
Run:  /usr/bin/python3 tests/orch_browser_check.py <folder-for-screenshots>
      /usr/bin/python3 tests/orch_browser_check.py --seed      seeds every state in a project called orch-states and
                                                               leaves it, printing each state's address
      /usr/bin/python3 tests/orch_browser_check.py --outside   after a --seed and a restart of the instance (so the
                                                               hub's record of each session starts from those files):
                                                               changes one session's files behind the hub's back
      /usr/bin/python3 tests/orch_browser_check.py --clear     with the instance stopped: takes away what --seed wrote
A running hub keeps its own record of each session it has seen (hub_orch.record), so seeding again over sessions it
knows would rightly be read as changed outside the hub, with a note in each: --seed refuses then, and says to stop the
instance, --clear, start it and --seed. A first seed under a freshly started hub writes each session whole (write_orch)
and leaves no note anywhere; --outside then makes the one that is meant.
"""
import base64, http.client, json, os, secrets, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

OUTSIDE = "--outside" in sys.argv[1:]
CLEAR = "--clear" in sys.argv[1:]
SEED = "--seed" in sys.argv[1:] or OUTSIDE or CLEAR
from instance import CFG, NAME as THROWAWAY, OWNER, TMUX, WRITE, quiet_alert, remove_project
from instance import PORT as HUB_PORT
import hub_base as base
import hub_data as hub
import hub_orch
import crew_fixture as fx

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
OUT = Path(ARGS[0] if ARGS else tempfile.mkdtemp(prefix="orch-browser.")); OUT.mkdir(parents=True, exist_ok=True)
HERE = Path(__file__).resolve().parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("HUB_CDP_PORT", "9355"))
NAME = "orch-states" if SEED else THROWAWAY
failures = 0


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:500]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1


def api(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", HUB_PORT, timeout=60)
    c.request(method, path, json.dumps(body) if body is not None else None, WRITE if body is not None else OWNER)
    r = c.getresponse()
    raw = r.read()
    try:
        return r.status, json.loads(raw or b"{}")
    except ValueError:
        return r.status, {"raw": raw[:200].decode("utf-8", "replace")}


def waited(test, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        value = test()
        if value:
            return value
        time.sleep(0.2)
    return None


# ── The fixtures: what the hub writes for an orchestrator session, in every state ──

NOW = time.time()
KINDS = ["loading", "plan", "running", "gate", "finished", "unfinished", "stopped", "closed", "alone", "twelve", "plain", "stale", "answer", "one", "solo", "phone", "team", "two", "noplan", "asked", "outside", "runas", "fresh", "live", "late", "edit", "para", "proto", "halted"]
# --seed: fixed addresses for the designer. A test run: new ones each run, so the hub's own record of a session it saw in
# an earlier run is never compared with this run's files (it would rightly call them changed outside the hub).
TAG = secrets.token_hex(3)[:5]
SIDS = {kind: f"a{n + 1:07x}" if SEED else f"b{TAG}{n + 1:02x}" for n, kind in enumerate(KINDS)}
TITLES = {"loading": "Pricing page: planning", "plan": "Pricing page redesign", "running": "Checkout flow", "gate": "Onboarding tour",
          "finished": "Settings search", "unfinished": "Export to CSV", "stopped": "Billing emails", "closed": "Team invites",
          "alone": "Fix the footer link", "twelve": "Design system migration", "plain": "Tidy the changelog", "stale": "Pricing page, again",
          "answer": "Empty states", "one": "Search results page", "solo": "Receipts page", "phone": "Invoice list", "team": "Order history", "two": "Help center",
          "noplan": "Refund flow", "asked": "Pricing table", "outside": "Account deletion", "runas": "Empty state copy",
          "fresh": "Shipping labels", "live": "Saved searches", "late": "Order export", "edit": "Gift cards", "para": "Store locator",
          "proto": "Constructor page", "halted": "Coupon codes"}
IDLE, WORKING = (HERE / "screens" / "named-idle.txt").read_text(), (HERE / "screens" / "named-working.txt").read_text()
LONG = "Database migration and backfill specialist for the very old billing tables"


def roles_now():
    """The starter roles as the hub serves them, in the shape a session keeps them (team.json)."""
    api("POST", "/api/roles/starters", {})
    out = {}
    for rid in ("designer", "coder", "reviewer", "researcher"):
        status, one = api("GET", f"/api/roles/{rid}")
        role = one.get("role") or {}
        out[rid] = {"id": rid, "name": role.get("name"), "mark": role.get("mark"), "version": one.get("version"), "use_when": role.get("use_when"),
                    "steps": [{k: s.get(k) for k in ("id", "name", "do", "produces", "gate")} for s in role.get("steps") or []]}
    out["migrator"] = {**out["coder"], "id": "migrator", "name": LONG, "mark": None}
    return out


def plan_rows(kind):
    if kind == "four":  # a Researcher and a Designer at once, both near docs/design: an overlap
        return {"summary": "Redesign the pricing page: research and design side by side, then a Coder builds it and a Reviewer checks it.",
                "why": "The page is new to people and touches the interface and its tests; a Reviewer catches what the Coder can't see in its own work.",
                "roles": [{"role": "researcher", "does": "Reads how five pricing pages handle plans, and what our support tickets ask about prices.", "touches": ["docs/design/pricing"], "done": "A short record with the pattern to take, and why.", "after": []},
                          {"role": "designer", "does": "Works out the pricing page's layout and every state, and hands over a clickable mock-up.", "touches": ["docs/design"], "done": "A mock-up of every state, and a spec the Coder can build from.", "after": []},
                          {"role": "coder", "does": "Builds the page from the mock-up, with its tests.", "touches": ["web/pricing"], "done": "The page works at every width and its tests pass.", "after": [1, 2], "worktree": True},
                          {"role": "reviewer", "does": "Reads the change and tries it, and sends back what is wrong.", "touches": [], "done": "No finding left open.", "after": [3]}]}
    if kind == "three":
        return {"summary": "A Designer first, then a Coder builds it, then a Reviewer checks it.",
                "why": "Three roles, one after another: each needs what the one before hands over.",
                "roles": [{"role": "designer", "does": "Works out the flow and every state, and hands over a clickable mock-up.", "touches": ["docs/design/checkout"], "done": "A mock-up of every state.", "after": []},
                          {"role": "coder", "does": "Builds the flow from the mock-up, with its tests.", "touches": ["web/checkout"], "done": "The flow works and its tests pass.", "after": [1], "worktree": True},
                          {"role": "reviewer", "does": "Reads the change and tries it.", "touches": [], "done": "No finding left open.", "after": [2]}]}
    if kind == "one":
        return {"summary": "One Designer: the empty states only.", "why": "One kind of work, so one role.",
                "roles": [{"role": "designer", "does": "Designs the search page's empty and error states.", "touches": ["docs/design/search"], "done": "A mock-up of each state.", "after": []}]}
    if kind == "alone":
        return {"summary": "One link in the footer.", "why": "this is one small change, and a team would cost more than it adds.", "alone": True, "roles": []}
    if kind == "twelve":
        ids = ["researcher", "designer", "migrator", "coder", "coder", "coder", "reviewer", "designer", "coder", "migrator", "coder", "reviewer"]
        return {"summary": "Move every page to the new design system, area by area.", "why": "Twelve areas, one after another, so no two roles touch the same files at once.",
                "roles": [{"role": r, "does": f"Area {i + 1}: moves its pages to the new tokens and checks them at every width.", "touches": [f"web/area{i + 1}"], "done": "Every page in the area uses the new tokens.", "after": [i] if i else []}
                          for i, r in enumerate(ids)]}
    raise ValueError(kind)


def write_orch(sid, team_ids, roles, versions=(), person=None, runs=(), gates=(), missing=(), meta=None):
    # Written in a folder of its own, then moved in whole: the hub reads every session it lists, and a record it made
    # from half the files would call the other half changed outside the hub (rightly).
    o = hub_orch.Orch(base.STATE / "orch-seed" / sid)
    if o.dir.exists():
        shutil.rmtree(o.dir)
    hub_orch.ledger_path(base.STATE, sid).unlink(missing_ok=True)  # the hub's record starts from these files
    o.dir.mkdir(parents=True)
    team = [roles[r] for r in dict.fromkeys(team_ids)]
    hub_orch.write_json(o.path("team.json"), {"roles": team, "isolated": ["coder"], "missing": list(missing)})
    hub_orch.write_json(o.path("roles.json"), {r["id"]: {"version": r["version"], "name": r["name"], "steps": [s["id"] for s in r["steps"]]} for r in team})
    hub_orch.write_json(o.path("meta.json"), {"sid": sid, "project": NAME, "repo": str(FOLDER), "folder": str(FOLDER), "created": NOW - 3600, "mode": "",
                                              "brief": None, "ticked": [], "missing": list(missing), "config": str(base.CONFIG), "small_plans": False, **(meta or {})})
    (o.path("brief.md")).write_text("Redesign the page so a person picks a plan in under a minute.\n")
    hub_orch._key(o.state, make=True)
    hub_orch.write_json(o.path("plan.json"), {"versions": [{"n": n + 1, "at": NOW - 3000 + n * 60, "by": "orchestrator", "plan": p} for n, p in enumerate(versions)]})
    for run in runs:
        o.save_run(run)
    for gate in gates:
        o.save_gate(gate)
    if person:
        hub_orch.sign_person(o, lambda body: body.update(person))
    final = base.STATE / "orch" / sid
    final.parent.mkdir(parents=True, exist_ok=True)
    if final.exists():
        shutil.rmtree(final)
    os.replace(o.dir, final)
    return hub_orch.Orch(final)


def approved(n, plan, at):
    return {"plan": {"proposed": n, "decision": "approve", "at": at, "version": n, "plan": plan, "changed": []}}


def run(rid, role, row, started, steps, state="working", end=None, ended=None, **more):
    return {"id": rid, "role": role, "version": 1, "row": row, "started": started, "state": state, "end": end, "ended": ended,
            "steps": [{"id": s, "at": started + 60 * (k + 1), "produced": p} for k, (s, p) in enumerate(steps)], **more}


D_ALL = [("need", "the three lines"), ("research", "docs/design/research.md"), ("directions", "docs/design/directions.html"),
         ("states", "docs/design/mockup.html"), ("check", "docs/design/shots.md"), ("handover", "docs/design/spec.md")]
C_ALL = [("read", "the files it read"), ("plan", "the plan, in four lines"), ("build", "web/checkout/page.js"), ("test", "web/checkout/page.test.js"), ("diff", "web/checkout/NOTES.md")]
R_ALL = [("asked", None), ("run", None), ("break", "review/findings.md"), ("report", "review/summary.md")]
S_ALL = [("question", "the question, agreed"), ("gather", "docs/research/sources.md"), ("challenge", None), ("answer", "docs/research/answer.md")]


def gate_of(sid, rid, n=1, question="Which direction should the tour take?", options=("A: three short steps, one per screen", "B: one page with a checklist", "C: hints that wait until you need them")):
    gid = f"designer-directions-{rid[:6]}-{n}".lower()
    proposal = FOLDER / "docs" / "design" / "directions.html"
    proposal.parent.mkdir(parents=True, exist_ok=True)
    proposal.write_text("<!doctype html><title>Directions</title><p>Three directions.</p>\n")
    return {"id": gid, "run": rid, "role": "designer", "step": "directions", "step_name": "Offer directions", "question": question,
            "options": list(options), "proposal": str(proposal), "copy": str(proposal), "opened": NOW - 600}


def pane(sid, alive, screen):
    """A session that is open: a tmux pane showing a screen captured from Claude Code. Started before the session's row
    is written, so the hub never reads an orchestrator session as closed (it would sweep its working roles)."""
    subprocess.run(TMUX + ["kill-session", "-t", f"hub-{sid}"], capture_output=True)
    if alive:
        shot = SCREENS / f"{sid}.txt"
        shot.write_text(screen)
        loop = f"while :; do clear; cat {shot}; sleep 2; done # claude"
        subprocess.run(TMUX + ["-f", str(HERE.parent / "tmux.conf"), "new-session", "-d", "-x", "120", "-y", "40", "-s", f"hub-{sid}", "sh", "-c", loop], check=True)


def session_row(sid, title, orch, alive, screen, more=None):
    meta = {"id": sid, "project": NAME, "repo": str(FOLDER), "folder": str(FOLDER), "title": title, "kind": "claude", "created": NOW - 3600, **({"orch": True} if orch else {}), **(more or {})}
    hub.META.mkdir(parents=True, exist_ok=True)
    (hub.META / f"{sid}.json").write_text(json.dumps(meta))
    record = hub.RECORDS / sid
    record.mkdir(parents=True, exist_ok=True)
    (record / "transcript.jsonl").write_text("".join(json.dumps(l) + "\n" for l in [fx.you(3500, f"{title}: make it so a person understands it in five seconds."),
                                                                                     fx.claude(3490, [fx.text("I'll read the brief and the code first, then write a plan.")])]))


def seed_state(kind, roles):
    sid, title = SIDS[kind], TITLES[kind]
    alive, screen = True, IDLE
    three, four = plan_rows("three"), plan_rows("four")
    if kind == "plain":
        session_row(sid, title, False, True, IDLE)
        return
    if kind == "runas":  # a plain session started as a role: its panel says which, and which version
        session_row(sid, title, False, True, IDLE, {"model": "opus", "role": {"id": "designer", "name": "Designer", "version": 3}})
        return
    if kind == "noplan":  # it ended its turn without proposing a plan
        write_orch(sid, ["designer", "coder", "reviewer"], roles)
    elif kind == "asked":  # stopped while its question was open: the question stays, and Resume waits for your answer
        write_orch(sid, ["designer", "coder", "reviewer"], roles, [three], {**approved(1, three, NOW - 2900), "halted": NOW - 300},
                   [run("dArun01", "designer", 1, NOW - 2800, D_ALL[:3], "ended", "stopped", NOW - 300, stopped_by="person", waits="designer-directions-darun0-1")], [gate_of(sid, "dArun01")])
    elif kind == "outside":  # approved; something other than the person changes its files once the hub has seen it (seed())
        write_orch(sid, ["designer", "coder", "reviewer"], roles, [three], approved(1, three, NOW - 2900),
                   [run("dBrun01", "designer", 1, NOW - 2800, D_ALL[:2])])
        screen = WORKING
    if kind == "loading":
        write_orch(sid, ["designer", "coder", "reviewer"], roles); screen = WORKING
    elif kind in ("plan", "stale"):
        write_orch(sid, ["researcher", "designer", "coder", "reviewer"], roles, [four],
                   missing=[{"role": "designer", "skill": "web-design-guidelines", "how": "Install it, or take it out of the role."}],
                   meta={"dropped": [{"role": "reviewer", "what": "project", "project": NAME, "why": "changed outside the hub"}]} if kind == "plan" else None)
    elif kind == "live":  # a team at work that this device has never looked at
        write_orch(sid, ["designer", "coder", "reviewer"], roles, [three], approved(1, three, NOW - 2900),
                   [run("dCrun01", "designer", 1, NOW - 2800, D_ALL, "ended", "finished", NOW - 1400, report="Done."),
                    run("cCrun01", "coder", 2, NOW - 1380, C_ALL[:2], worktree={"path": str(FOLDER), "branch": "hub/coder-saved"})])
        screen = WORKING
    elif kind in ("solo", "phone", "team", "fresh", "late"):
        write_orch(sid, ["designer", "coder", "reviewer"], roles, [three])
    elif kind == "edit":  # a plan that waits, whose Designer waits for you only if the brief leaves the direction open
        maybe = {**roles, "designer": {**roles["designer"], "steps": [{**st, "wait_if": "the brief leaves the direction open"} if st["id"] == "directions" else st for st in roles["designer"]["steps"]]}}
        write_orch(sid, ["designer", "coder", "reviewer"], maybe, [three])
    elif kind == "para":  # a Researcher and a Designer at the same time, a Coder after both: the Researcher has handed over
        write_orch(sid, ["researcher", "designer", "coder", "reviewer"], roles, [four], approved(1, four, NOW - 2900),
                   [run("sPrun01", "researcher", 1, NOW - 2800, S_ALL, "ended", "finished", NOW - 1500, report="Done."), run("dPrun01", "designer", 2, NOW - 2800, D_ALL[:2])])
        screen = WORKING
    elif kind == "proto":  # roles whose id and mark are names Object.prototype has; approved two days ago
        odd = {**roles, "constructor": {**roles["coder"], "id": "constructor", "name": "Constructor", "mark": "toString"},
               "__proto__": {**roles["reviewer"], "id": "__proto__", "name": "Proto checker", "mark": "hasOwnProperty"}}
        rows = {"summary": "A Constructor builds it, a Proto checker reads it.", "why": "Two kinds of work.",
                "roles": [{"role": "constructor", "does": "Builds the page.", "touches": ["web/ctor"], "done": "It works.", "after": []},
                          {"role": "__proto__", "does": "Reads the change.", "touches": [], "done": "No finding left open.", "after": [1]}]}
        write_orch(sid, ["constructor", "__proto__"], odd, [rows], approved(1, rows, NOW - 2 * 86400),
                   [run("kXrun01", "constructor", 1, NOW - 2 * 86400 + 60, C_ALL[:2])])
        screen = WORKING
    elif kind == "halted":  # stopped while its question was open, to be answered here
        write_orch(sid, ["designer", "coder", "reviewer"], roles, [three], {**approved(1, three, NOW - 2900), "halted": NOW - 300},
                   [run("dHrun01", "designer", 1, NOW - 2800, D_ALL[:3], "ended", "stopped", NOW - 300, stopped_by="person", waits="designer-directions-dhrun0-1")], [gate_of(sid, "dHrun01")])
    elif kind == "two":  # two roles at once, each waiting on a question: two needs in one session
        four = plan_rows("four")
        ask = {"id": "researcher-question-s9run0-1", "run": "s9run01", "role": "researcher", "step": "question", "step_name": "Agree the question", "question": "Which question should the research answer?",
               "options": ["A: why people leave the help center", "B: what they search for first"], "opened": NOW - 900}
        write_orch(sid, ["researcher", "designer", "coder", "reviewer"], roles, [four], approved(1, four, NOW - 2900),
                   [run("s9run01", "researcher", 1, NOW - 2800, [], "waits", waits=ask["id"]), run("d9run01", "designer", 2, NOW - 2800, D_ALL[:3], "waits", waits="designer-directions-d9run0-1")],
                   [ask, gate_of(sid, "d9run01")])
    elif kind == "running":
        write_orch(sid, ["designer", "coder", "reviewer"], roles, [three], approved(1, three, NOW - 2900),
                   [run("d1run01", "designer", 1, NOW - 2800, D_ALL, "ended", "finished", NOW - 1400, report="Done."),
                    run("c1run01", "coder", 2, NOW - 1380, C_ALL[:1], worktree={"path": str(FOLDER), "branch": "hub/coder-checkout"})])
        screen = WORKING
    elif kind in ("gate", "answer"):
        rid = "d2run01" if kind == "gate" else "d3run01"
        write_orch(sid, ["designer", "coder", "reviewer"], roles, [three], approved(1, three, NOW - 2900),
                   [run(rid, "designer", 1, NOW - 2800, D_ALL[:3], "waits", waits=f"designer-directions-{rid[:6]}-1")], [gate_of(sid, rid)])
    elif kind == "one":
        one = plan_rows("one")
        write_orch(sid, ["designer"], roles, [one], approved(1, one, NOW - 2900), [run("d4run01", "designer", 1, NOW - 2800, D_ALL[:1])])
        screen = WORKING
    elif kind == "finished":
        write_orch(sid, ["designer", "coder", "reviewer"], roles, [three], approved(1, three, NOW - 7000),
                   [run("d5run01", "designer", 1, NOW - 6800, D_ALL, "ended", "finished", NOW - 5000),
                    run("c5run01", "coder", 2, NOW - 4900, C_ALL, "ended", "finished", NOW - 3000),
                    run("r5run01", "reviewer", 3, NOW - 2900, R_ALL, "ended", "finished", NOW - 2000, sent_back=1)])
    elif kind == "unfinished":
        write_orch(sid, ["designer", "coder", "reviewer"], roles, [three], approved(1, three, NOW - 7000),
                   [run("d6run01", "designer", 1, NOW - 6800, D_ALL, "ended", "finished", NOW - 5000),
                    run("c6run01", "coder", 2, NOW - 4900, C_ALL[:2], "ended", "not finished", NOW - 3000, missing=["step test (Test)"])])
    elif kind == "stopped":
        write_orch(sid, ["designer", "coder", "reviewer"], roles, [three], {**approved(1, three, NOW - 7000), "halted": NOW - 1000},
                   [run("d7run01", "designer", 1, NOW - 6800, D_ALL, "ended", "finished", NOW - 5000),
                    run("c7run01", "coder", 2, NOW - 4900, C_ALL[:2], "ended", "stopped", NOW - 1000, stopped_by="person")])
    elif kind == "closed":
        write_orch(sid, ["designer", "coder", "reviewer"], roles, [three], approved(1, three, NOW - 7000),
                   [run("d8run01", "designer", 1, NOW - 6800, D_ALL, "ended", "finished", NOW - 5000),
                    run("c8run01", "coder", 2, NOW - 4900, C_ALL[:2], worktree={"path": str(FOLDER), "branch": "hub/coder-invites"})])
        alive = False
    elif kind == "alone":
        write_orch(sid, ["designer", "coder"], roles, [plan_rows("alone")])
        screen = WORKING
    elif kind == "twelve":
        twelve = plan_rows("twelve")
        ids = [r["role"] for r in twelve["roles"]]
        steps = {"researcher": S_ALL, "designer": D_ALL, "reviewer": R_ALL, "coder": C_ALL, "migrator": C_ALL}
        runs = [run(f"t{k:02d}run01", r, k + 1, NOW - 9000 + k * 600, steps[r], "ended", "finished", NOW - 8700 + k * 600) for k, r in enumerate(ids[:4])]
        runs.append(run("t04run01", ids[4], 5, NOW - 6000, C_ALL[:3]))
        write_orch(sid, ids, roles, [twelve], approved(1, twelve, NOW - 9100), runs)
        screen = WORKING
    session_row(sid, title, True, alive, screen)


def seed():
    global FOLDER, SCREENS
    status, made = api("POST", "/api/projects", {"name": NAME})
    if status != 200 and SEED:
        status, made = 200, {"name": NAME}  # seeded before: the project is there already
    check("a project is made for the sessions", status == 200 and made.get("name") == NAME, (status, made))
    if not SEED:
        quiet_alert(NAME)
    status, state = api("GET", "/api/state")
    mine = next((p for p in state.get("projects", []) if p.get("name") == NAME), {})
    FOLDER = Path((mine.get("repos") or [str(Path.home() / "projects" / NAME)])[0])
    SCREENS = base.STATE / "orch-screens"
    SCREENS.mkdir(parents=True, exist_ok=True)
    roles = roles_now()
    for kind, sid in SIDS.items():
        pane(sid, kind != "closed", WORKING if kind in ("loading", "running", "one", "alone", "twelve") else IDLE)
    time.sleep(3)  # the hub has seen them open
    for kind in SIDS:
        seed_state(kind, roles)
    waited(lambda: all(s.get("alive") == (k != "closed") for k in SIDS for s in api("GET", "/api/state")[1].get("sessions", []) if s["id"] == SIDS[k]), 10)
    if not SEED:
        check("R3-M3 a change outside the hub is found in the session it was made in", bool(change_outside()))
        others = {k: len(orch(S_)["outside"]) for k, S_ in SIDS.items() if k not in ("plain", "runas", "outside") and orch(S_).get("outside")}
        check("R3-M3 and in no other: every other seeded session has none", not others, others)
        check("R3-M4 the plan carries the role it left out", (orch(SIDS["plan"])["plan"].get("dropped") or [{}])[0].get("role") == "reviewer", orch(SIDS["plan"])["plan"].get("dropped"))
    return roles


def change_outside():
    """Something other than the person turns small plans on in one session the hub has seen; the hub puts its own file
    back and says so. Run after the hub looked at it (a --seed is followed by a restart, then --outside)."""
    sid = SIDS["outside"]
    had = len(api("GET", f"/api/orch/{sid}")[1].get("outside") or [])
    path = base.STATE / "orch" / sid / "meta.json"
    meta = json.loads(path.read_text())
    path.write_text(json.dumps({**meta, "small_plans": True, "changed_at": time.time()}))  # the hub notes the same change once
    return waited(lambda: (lambda o: o[-1] if len(o) > had else None)(api("GET", f"/api/orch/{sid}")[1].get("outside") or []), 10)


FOLDER = Path.home() / "projects" / NAME
SCREENS = None

def hub_answers():
    try:
        socket.create_connection(("127.0.0.1", HUB_PORT), timeout=1).close()
        return True
    except OSError:
        return False


def seeded_before():
    return [sid for sid in SIDS.values() if (base.STATE / "orch" / sid).exists() or hub_orch.ledger_path(base.STATE, sid).exists()]


if CLEAR:
    if hub_answers():
        raise SystemExit(f"The instance on port {HUB_PORT} is running: stop it first (it keeps its own record of each session), then --clear.")
    for sid in SIDS.values():
        subprocess.run(TMUX + ["kill-session", "-t", f"hub-{sid}"], capture_output=True)
        shutil.rmtree(base.STATE / "orch" / sid, ignore_errors=True)
        shutil.rmtree(base.STATE / "orch-seed" / sid, ignore_errors=True)
        hub_orch.ledger_path(base.STATE, sid).unlink(missing_ok=True)
        (hub.META / f"{sid}.json").unlink(missing_ok=True)
        shutil.rmtree(hub.RECORDS / sid, ignore_errors=True)
    print("cleared: start the instance, then --seed")
    sys.exit(0)
if SEED and not OUTSIDE and seeded_before():
    raise SystemExit("These sessions were seeded before, and a running hub keeps its own record of each: seeding over them would put a "
                     "'Changed outside the hub' note in every one. Stop the instance, run --clear, start it, then --seed.")
if OUTSIDE:
    FOLDER = Path((next((p for p in api("GET", "/api/state")[1].get("projects", []) if p.get("name") == NAME), {}).get("repos") or [str(FOLDER)])[0])
    print("changed outside:", change_outside())
    sys.exit(0)
if SEED:
    seed()
    print("--- seeded. Every state, at", CFG["origin"])
    for kind, sid in SIDS.items():
        print(f"{kind:11} {CFG['origin']}/#/s/{sid}")
    print(f"{'home':11} {CFG['origin']}/#/")
    print(f"{'plan sheet':11} {CFG['origin']}/#/s/{SIDS['plan']}/plan")
    print(f"{'new':11} {CFG['origin']}/#/p/{NAME}/new")
    sys.exit(0)

# A run makes its own sessions and judges the whole instance (Home's counts, the sidebar), so it starts only on a clean one.
if not hub_answers():
    raise SystemExit(f"No instance answers on port {HUB_PORT}: start it, then run this again.")
theirs = sorted(s_["id"] for s_ in api("GET", "/api/state")[1].get("sessions", []) if s_.get("orch")) + seeded_before()
if theirs:
    raise SystemExit(f"The instance already holds orchestrator sessions this run didn't make ({', '.join(sorted(set(theirs))[:5])}): "
                     "run on a clean instance: stop it, --clear, start it.")


# ── The browser ──

class CDP:
    def __init__(self, url):
        rest = url.split("//")[1]
        hostport, path = rest.split("/", 1)
        host, port = hostport.split(":")
        self.s = socket.create_connection((host, int(port)), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        data = b""
        while b"\r\n\r\n" not in data:
            data += self.s.recv(4096)
        self.buffer, self.n, self.errors, self.requests, self.bad, self.paused = data.split(b"\r\n\r\n", 1)[1], 0, [], [], [], []

    def _read(self, n):
        while len(self.buffer) < n:
            chunk = self.s.recv(1 << 20)
            if not chunk:
                raise ConnectionError
            self.buffer += chunk
        out, self.buffer = self.buffer[:n], self.buffer[n:]
        return out

    def recv(self):
        data = b""
        while True:
            a, b = self._read(2)
            size = b & 0x7F
            if size == 126:
                size = struct.unpack(">H", self._read(2))[0]
            elif size == 127:
                size = struct.unpack(">Q", self._read(8))[0]
            data += self._read(size)
            if a & 0x80:
                return json.loads(data)

    def call(self, method, **params):
        self.n += 1
        payload, mask = json.dumps({"id": self.n, "method": method, "params": params}).encode(), os.urandom(4)
        size = len(payload)
        head = bytes([0x81]) + (bytes([0x80 | size]) if size < 126 else bytes([0x80 | 126]) + struct.pack(">H", size) if size < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", size))
        self.s.sendall(head + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(payload)))
        while True:
            message = self.recv()
            if message.get("id") == self.n:
                return message.get("result", {})
            if message.get("method") == "Runtime.exceptionThrown":
                self.errors.append(message["params"]["exceptionDetails"].get("text", "") + " " + str(message["params"]["exceptionDetails"].get("exception", {}).get("description", ""))[:300])
            if message.get("method") == "Runtime.consoleAPICalled" and message["params"].get("type") == "error":
                self.errors.append("console: " + " ".join(str(a.get("value", a.get("description", ""))) for a in message["params"].get("args", []))[:300])
            if message.get("method") == "Network.requestWillBeSent":
                self.requests.append(message["params"]["request"]["url"])
            if message.get("method") == "Fetch.requestPaused":
                self.paused.append(message["params"]["requestId"])
            if message.get("method") == "Network.responseReceived" and message["params"]["response"].get("status", 0) >= 400:
                self.bad.append((message["params"]["response"]["status"], message["params"]["response"]["url"]))  # a failed request the console doesn't show

    def js(self, expression):
        out = self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True, userGesture=True)
        if out.get("exceptionDetails"):
            self.errors.append("evaluate: " + str(out["exceptionDetails"].get("exception", {}).get("description", ""))[:300])
        return out.get("result", {}).get("value")

    def shot(self, name):
        (OUT / f"{name}.png").write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))

    def at(self, selector):
        return waited(lambda: self.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e || !e.offsetParent) return null; e.scrollIntoView({{ block: 'nearest' }}); const r = e.getBoundingClientRect(); return {{x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height}}; }})()"), 10)

    def click(self, selector):
        b = self.at(selector)
        if not b:
            check(f"there is something to click at {selector}", False, self.js("location.hash + ' ' + document.querySelector('#view')?.innerText.slice(0, 200)"))
            return False
        for kind in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=kind, x=b["x"], y=b["y"], button="left", buttons=1 if kind == "mousePressed" else 0, clickCount=1)
        time.sleep(0.3)
        return True

    def tap(self, selector):
        b = self.at(selector)
        if not b:
            check(f"there is something to tap at {selector}", False, self.js("location.hash"))
            return False
        for kind in ("touchStart", "touchEnd"):
            self.call("Input.dispatchTouchEvent", type=kind, touchPoints=[{"x": b["x"], "y": b["y"]}] if kind == "touchStart" else [])
        time.sleep(0.4)

    def key(self, key, code=None, modifiers=0):
        vk = {"Escape": 27, "Enter": 13, "ArrowLeft": 37, "ArrowUp": 38, "ArrowRight": 39, "ArrowDown": 40, " ": 32, "Tab": 9}.get(key, ord(key.upper()) if len(key) == 1 else 0)
        params = {"key": key, "code": code or ({" ": "Space"}.get(key) or (f"Digit{key}" if key.isdigit() else f"Key{key.upper()}" if len(key) == 1 else key)), "modifiers": modifiers, "windowsVirtualKeyCode": vk}
        text = {"Enter": "\r", " ": " "}.get(key, key if len(key) == 1 and not modifiers else "")
        self.call("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown", **({**params, "text": text} if text else params))
        self.call("Input.dispatchKeyEvent", type="keyUp", **params)
        time.sleep(0.2)

    def type(self, text):
        self.call("Input.insertText", text=text)
        time.sleep(0.2)

    def poll(self, sid=None):
        """A poll, as the page does every few seconds: the state and the orchestrator's own feed."""
        self.js("tick()")
        if sid:
            self.js(f"window.hubOrch && hubOrch.feed('{sid}').load()")
        time.sleep(0.5)

    def wait(self, expression, seconds=10):
        return waited(lambda: self.js(expression), seconds)


HOLD_START = """window._posts = []; const realFetch = window.fetch; window.fetch = (u, o) => { if (String(u).endsWith('/api/sessions') && o && o.method === 'POST') { _posts.push(JSON.parse(o.body)); return Promise.resolve(new Response(JSON.stringify({ error: 'Held by the test.' }), { status: 400, headers: { 'Content-Type': 'application/json' } })); } return realFetch(u, o); };"""
# The team's appearance, frame by frame: whether the first frame that shows the team already carries m-team, how often
# the class comes and goes (on once, off once), every m-rise / m-print animation that starts and ends, and how long the
# moment plays on the page's own timeline, from its first animation's start to its last one's end (`played`). The
# wall-clock time of the last end (`lastEnd`, from the first frame) is kept too: on a loaded machine a frame can take
# 70 ms, so it is reported, and held to 600 ms.
SAMPLER = """window._mt = { t0: 0, firstHas: null, frames: 0, flips: 0, was: false, starts: 0, ends: 0, lastEnd: 0, offAt: 0, first: null, last: 0, played: 0 };
const inTeam = (e) => /^m-(rise|print)$/.test(e.animationName) && !!e.target.closest && !!e.target.closest('.crew-layer[data-orch]');
document.addEventListener('animationstart', (e) => { if (!inTeam(e)) return; _mt.starts++;
  const a = e.target.getAnimations().find((x) => x.animationName === e.animationName); if (!a || a.startTime === null) return;
  const t = a.effect.getTiming(); _mt.first = _mt.first === null ? a.startTime : Math.min(_mt.first, a.startTime); _mt.last = Math.max(_mt.last, a.startTime + t.delay + t.duration); _mt.played = Math.round(_mt.last - _mt.first); }, true);
document.addEventListener('animationend', (e) => { if (inTeam(e)) { _mt.ends++; _mt.lastEnd = Math.round(performance.now() - _mt.t0); } }, true);
(function frame() {
  const team = document.querySelector('.crew-layer[data-orch]:not([hidden]) .or-tile, .crew-layer[data-orch]:not([hidden]) .or-rail li');
  if (team) {
    const has = !!team.closest('.m-team');
    if (_mt.firstHas === null) { _mt.firstHas = has; _mt.t0 = performance.now(); }
    _mt.frames++;
    if (has !== _mt.was) { _mt.flips++; if (!has) { _mt.offAt = Math.round(performance.now() - _mt.t0); _mt.offFrames = _mt.frames; } }
    _mt.was = has;
  }
  requestAnimationFrame(frame);
})();"""


def team_played(page):
    """The sampler's verdict: (it played as it should, what it saw)."""
    m = page.wait("_mt.firstHas !== null && !_mt.was && _mt.ends > 0 && _mt.ends === _mt.starts ? _mt : null", 4) or page.js("_mt")
    if not m:
        return False, m
    # The rule is the page's own timeline (played <= 500, decision 114). The wall clock is a second look and allows 600;
    # when this Chrome drew the moment at under 40 frames a second (a busy Mac), an end event is late by whole frames
    # without anything being longer, so two of its frames are added, to 900 at most.
    fps = m.get("offFrames", 0) * 1000 / m["offAt"] if m.get("offAt") else 60
    m["fps"], m["allowed"] = round(fps), 600 if fps >= 40 else min(900, round(600 + 2 * 1000 / max(fps, 1)))
    return m["firstHas"] is True and m["flips"] == 2 and m["starts"] > 0 and m["ends"] == m["starts"] and m["played"] <= 500 and m["lastEnd"] <= m["allowed"], m


NO_FILES = """const realFetch2 = window.fetch; window.fetch = async (u, o) => { const r = await realFetch2(u, o); if (/\\/api\\/p\\/[^/]+\\/(home|agents)$/.test(String(u))) { const d = await r.clone().json().catch(() => null); if (d) return new Response(JSON.stringify(Array.isArray(d) ? [] : { ...d, agents: [] }), { status: r.status, headers: { 'Content-Type': 'application/json' } }); } return r; };"""


def page_of(width, height, mobile=False, light=False, reduce=False, init=""):
    target = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT")))
    c = CDP(target["webSocketDebuggerUrl"])
    c.target = target["id"]
    c.call("Page.enable"); c.call("Runtime.enable"); c.call("Network.enable")
    c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": CFG["login"]})
    c.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=2 if mobile else 1, mobile=mobile)
    if mobile:
        c.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
    features = [{"name": "prefers-color-scheme", "value": "light" if light else "dark"}] + ([{"name": "prefers-reduced-motion", "value": "reduce"}] if reduce else [])
    c.call("Emulation.setEmulatedMedia", features=features)
    c.call("Emulation.setFocusEmulationEnabled", enabled=True)
    c.call("Page.addScriptToEvaluateOnNewDocument", source="localStorage.setItem('deskView', JSON.stringify('chat')); localStorage.setItem('phoneView', JSON.stringify('chat'));" + init)
    return c


def close(c):
    urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/close/{c.target}")


def go(c, hash_, ready="true"):
    c.call("Page.navigate", url=f"{CFG['origin']}/{hash_}")
    if c.js("location.hash") != hash_.replace("#/", "#/", 1):  # a new hash on the same page is only a scroll: set it, then load the page again
        c.js(f"location.hash = {json.dumps(hash_)}")
    c.call("Page.reload", ignoreCache=True)
    time.sleep(0.3)
    waited(lambda: c.js("typeof hub !== 'undefined' && hub.ready"), 30)
    return c.wait(f"!!({ready})", 20)


def orch(sid):
    return api("GET", f"/api/orch/{sid}")[1]


def orch_off_line(sid):
    """The session's row as /api/state has it: its orchestrator line (with the switch off, the server's own words)."""
    row = next((x for x in api("GET", "/api/state")[1].get("sessions", []) if x["id"] == sid), {})
    return ((row.get("orch") or {}).get("line") or "")


# Every control inside the orchestrator's parts, measured: under 44 px on its short side is a miss. A link inside running
# text (a sentence around it) is the one exception WCAG makes (2.5.8, inline), and the only one here.
SMALL = """((roots) => [...document.querySelectorAll(roots)].flatMap((root) => [root, ...root.querySelectorAll('button, a[href], input:not([type=checkbox]):not([type=radio]), select, textarea, label.or-together, [role=radio], [tabindex="0"]')])
  .filter((e, i, all) => all.indexOf(e) === i && e.matches('button, a[href], input, select, textarea, label.or-together, [role=radio], [tabindex="0"]') && e.offsetParent && !e.closest('[hidden], [inert]') && getComputedStyle(e).visibility !== 'hidden')
  .filter((e) => !(e.matches('a.rv-link, button.rv-link, a.q-t') && [...e.parentElement.childNodes].some((n) => n !== e && n.nodeType === 3 && n.textContent.trim())))
  .map((e) => { const r = e.getBoundingClientRect(); return [e.dataset.key || e.getAttribute('aria-label') || e.textContent.trim().slice(0, 30) || e.className, Math.round(r.width), Math.round(r.height)]; })
  .filter(([, w, h]) => Math.min(w, h) < 44))"""


def small_targets(page, roots):
    return page.js(f"{SMALL}({json.dumps(roots)})")


ORCH_PARTS = ".or-box, .or-plan, .or-run, .or-rail, .or-tile, .or-ask, .or-kind, .or-start, .or-sheet, .or-map, .turn-ask"
S = SIDS

chrome = profile = None
try:
    seed()
    status, settings = api("GET", "/api/settings")
    if settings.get("values", {}).get("feature_orchestrator") is False:
        api("PUT", "/api/settings", {"feature_orchestrator": True})
    # New session's full form (How it starts, Run as) is what this suite checks: with Settings › Features › Suggested
    # setup on, New session is the suggested setup instead (tests/advise_browser_check.py), so it is off here.
    advice_was = settings.get("values", {}).get("feature_advice")
    api("PUT", "/api/settings", {"feature_advice": False})
    orch(SIDS["closed"])  # read once, so its roles are swept as the hub does when it sees it closed

    profile = tempfile.mkdtemp(prefix="orch-chrome.")
    chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", "--use-mock-keychain", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def chrome_up():
        try:
            return urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=1).status == 200
        except OSError:
            return False
    check("Chrome starts", waited(chrome_up, 20))
    c = page_of(1440, 900)

    # ── A plain session, and the sidebar ──
    check("a plain session opens", go(c, f"#/s/{S['plain']}", "document.querySelector('.chat-log')"))
    check("a plain session has nothing of the orchestrator's", c.js(f"document.querySelectorAll({json.dumps(ORCH_PARTS)}).length") == 0, c.js(f"[...document.querySelectorAll({json.dumps(ORCH_PARTS)})].map(e => e.className)"))
    check("a plain session's line is its own", c.js(f"hubOrch.line(session('{S['plain']}')) === null && rowLine(session('{S['plain']}')) !== ''"))
    dock = f".pane[data-sid=\"{S['plain']}\"] .chat-dock textarea"
    check("a plain session's dock says what it always said (its own dock, nothing else)", c.wait(f"!!document.querySelector({json.dumps(dock)})") and c.js(f"document.querySelector({json.dumps(dock)}).placeholder") in ("Message Claude", "Queue a message"), c.js(f"document.querySelector({json.dumps(dock)})?.placeholder"))
    line_of = lambda sid: c.js(f"(() => {{ const r = document.querySelector('#side [data-sid=\"{sid}\"]'); return r ? r.textContent : ''; }})()") or ""
    check("the sidebar says the plan waits", "The plan waits for you" in line_of(S["plan"]), line_of(S["plan"]))
    check("the sidebar says which role works", "Coder working" in line_of(S["running"]), line_of(S["running"]))
    check("the sidebar says a role waits", "Designer waits for you" in line_of(S["gate"]), line_of(S["gate"]))
    check("the line never calls a role that didn't finish done", c.js(f"rowLine(session('{S['unfinished']}'))") == "Coder not finished · Designer done" and "Coder done" not in line_of(S["unfinished"]), [c.js(f"rowLine(session('{S['unfinished']}'))"), line_of(S["unfinished"])])
    check("sidebar: a finished orchestrator whose role works keeps its second line, read or not", c.js(f"wantsLine({{...session('{S['running']}'), state: 'finished'}})") is True and c.js(f"hubOrch.busy(session('{S['running']}'))") is True)
    check("sidebar: a plain finished session it doesn't touch", c.js(f"hubOrch.busy(session('{S['plain']}'))") is False)

    go(c, f"#/s/{S['two']}", "document.querySelector('.chat-log .or-ask .or-kicker')")
    kick = c.js("[...document.querySelectorAll('.chat-log .or-ask .or-kicker')].map(k => k.textContent)")
    check("R3-S4 a session with two questions says '1 of 2' on the one it shows first, the older", kick == ["Researcher waits for you · 1 of 2"], kick)

    # ── The plan, in the conversation ──
    check("the plan shows in the conversation", go(c, f"#/s/{S['plan']}", "document.querySelector('.chat-log .or-plan .or-rows')"))
    rows = c.js("[...document.querySelectorAll('.chat-log .or-row')].map(r => r.querySelector('.or-who').textContent)")
    check("one row for each role, in the plan's order", rows == ["Researcher", "Designer", "Coder", "Reviewer"], rows)
    check("the plan says its shape", c.js("document.querySelector('.chat-log .or-plan .qa-q').textContent") == "Four roles in 3 steps", c.js("document.querySelector('.chat-log .or-plan .qa-q').textContent"))
    check("the overlap is marked under the later row", "may both touch" in (c.js("document.querySelectorAll('.chat-log .or-row')[1].textContent") or ""))
    check("the missing skill is named, with a way to the role", c.js("!![...document.querySelectorAll('.chat-log .or-warn')].find(w => w.textContent.includes('web-design-guidelines') && w.querySelector('a[href=\"#/settings/roles/designer\"]'))"))
    check("each row says where the role waits for you", "Waits for you after “Offer directions”" in (c.js("document.querySelectorAll('.chat-log .or-row')[1].textContent") or ""))
    check("a row says it has its own worktree", "Its own worktree" in (c.js("document.querySelectorAll('.chat-log .or-row')[2].textContent") or ""))
    dropped = c.js("[...document.querySelectorAll('.chat-log .or-why-box .or-dropped')].map(p => p.textContent)")
    check("R3-M4 a role left out is one quiet line under Why this team, in the server's words", dropped == [f"The Reviewer role's own version for {NAME} was left out (changed outside the hub): it runs as it is everywhere."] and c.js("!!document.querySelector('.chat-log .or-why-box .or-why + .or-dropped.or-note')"), dropped)
    check("nothing starts until you approve", c.js("document.querySelector('.chat-log .or-gate').textContent") == "Nothing starts until you approve.")
    check("the dock asks what to change", c.js("[...document.querySelectorAll('textarea')].some(t => t.placeholder === 'Or say what to change')"))
    check("the word gate never shows", not c.js("/\\bgates?\\b/i.test(document.querySelector('#view').innerText)"), c.js("document.querySelector('#view').innerText.match(/.{0,40}\\bgates?\\b.{0,40}/i)?.[0]"))

    # change a row in place: one row open at a time, what you type survives a poll, Escape gives the keys back to the handle
    t0 = c.js("(() => { const g = document.querySelectorAll('.chat-log .or-grip')[2]; const t = performance.now(); g.click(); return document.querySelector('.chat-log .or-edit') ? performance.now() - t : 999; })()")
    check("a row opens at once (under 100 ms)", t0 is not None and t0 < 100, t0)
    check("a row opens on its first field", c.wait("document.activeElement?.dataset.key === 'pe-role:2'"), c.js("document.activeElement?.outerHTML.slice(0,100)"))
    c.js("document.querySelector('.chat-log [data-key=\"pe-does:2\"]').focus()")
    c.js("document.querySelector('.chat-log [data-key=\"pe-does:2\"]').select()")
    c.type("Builds the page from the mock-up, with its tests, behind a switch.")
    c.poll(S["plan"])
    check("a poll never wipes what you type", c.js("document.querySelector('.chat-log [data-key=\"pe-does:2\"]')?.value") == "Builds the page from the mock-up, with its tests, behind a switch.", c.js("document.querySelector('.chat-log [data-key=\"pe-does:2\"]')?.value"))
    check("the typing stays where it was", c.js("document.activeElement?.dataset.key") == "pe-does:2", c.js("document.activeElement?.outerHTML.slice(0,120)"))
    c.js("document.querySelector('.chat-log [data-key=\"pe-done-btn:2\"]').focus()")
    c.poll(S["plan"]); c.poll(S["plan"])
    check("R4 a poll never wipes what you typed, after the focus moved on in the row", c.js("document.querySelector('.chat-log [data-key=\"pe-does:2\"]')?.value") == "Builds the page from the mock-up, with its tests, behind a switch." and c.js("document.activeElement?.dataset.key") == "pe-done-btn:2", [c.js("document.querySelector('.chat-log [data-key=\"pe-does:2\"]')?.value"), c.js("document.activeElement?.dataset.key")])
    c.js("document.querySelector('.chat-log [data-key=\"pe-does:2\"]').focus()")
    c.key("Escape")
    check("Escape closes the row and the handle has the keys", c.wait("!document.querySelector('.chat-log .or-edit') && document.activeElement?.dataset.key === 'grip:2'"), c.js("document.activeElement?.outerHTML.slice(0,120)"))
    check("the page stayed where it was", c.js("location.hash") == f"#/s/{S['plan']}")
    check("the row reads as changed", "behind a switch" in (c.js("document.querySelectorAll('.chat-log .or-row')[2].textContent") or ""))
    check("the handle names the row and what its keys do", c.js("document.querySelectorAll('.chat-log .or-grip')[2].getAttribute('aria-label')") == "Coder, step 2 of 3. Enter changes it, Space lifts it to move", c.js("document.querySelectorAll('.chat-log .or-grip')[2].getAttribute('aria-label')"))
    check("S1 a handle is faint at rest, not hidden", 0.3 < float(c.js("getComputedStyle(document.querySelectorAll('.chat-log .or-grip')[0]).opacity")) < 0.7, c.js("getComputedStyle(document.querySelectorAll('.chat-log .or-grip')[0]).opacity"))

    # move it with the keyboard: Space lifts, the arrows move, Space drops; Escape puts it back
    c.js("document.querySelectorAll('.chat-log .or-grip')[3].focus()")
    c.key(" ")
    check("Space lifts the row", c.wait("document.querySelectorAll('.chat-log .or-row')[3].classList.contains('lift')") and "Arrow keys move it" in (c.js("document.getElementById('say').textContent") or ""), c.js("document.getElementById('say').textContent"))
    c.key("ArrowUp")
    check("an arrow moves it, and says where", c.js("[...document.querySelectorAll('.chat-log .or-row')].map(r => r.querySelector('.or-who').textContent)[2]") == "Reviewer" and c.js("document.getElementById('say').textContent") == "Reviewer is now step 2 of 3", c.js("document.getElementById('say').textContent"))
    check("M7 a moved row runs where it sits: the numbers rise, 1 1 2 3", c.js("[...document.querySelectorAll('.chat-log .or-row .or-n')].map(n => Number(n.textContent))") == [1, 1, 2, 3], c.js("[...document.querySelectorAll('.chat-log .or-row .or-n')].map(n => Number(n.textContent))"))
    check("M7 the title follows the move", c.js("document.querySelector('.chat-log .or-plan .qa-q').textContent") == "Four roles in 3 steps")
    c.key("ArrowUp")
    check("M7 between two rows of one step it joins that step", c.js("[...document.querySelectorAll('.chat-log .or-row .or-n')].map(n => Number(n.textContent))") == [1, 1, 1, 2] and c.js("document.querySelector('.chat-log .or-plan .qa-q').textContent") == "Four roles in 2 steps" and c.js("document.getElementById('say').textContent") == "Reviewer is now step 1 of 2", [c.js("[...document.querySelectorAll('.chat-log .or-row .or-n')].map(n => Number(n.textContent))"), c.js("document.getElementById('say').textContent")])
    c.key("Escape")
    check("Escape puts it back, and the page stays", c.js("[...document.querySelectorAll('.chat-log .or-row')].map(r => r.querySelector('.or-who').textContent)[3]") == "Reviewer" and c.js("location.hash") == f"#/s/{S['plan']}" and not c.js("!!document.querySelector('.chat-log .or-row.lift')"))
    c.js("document.querySelectorAll('.chat-log .or-grip')[1].focus()")
    c.key("ArrowDown", modifiers=1)
    check("Alt and an arrow move it without lifting", c.js("[...document.querySelectorAll('.chat-log .or-row')].map(r => r.querySelector('.or-who').textContent)") == ["Researcher", "Coder", "Designer", "Reviewer"], c.js("[...document.querySelectorAll('.chat-log .or-row')].map(r => r.querySelector('.or-who').textContent)"))
    c.key("ArrowUp", modifiers=1)
    check("M7 numbers always rise after any move", (lambda n: n == sorted(n))(c.js("[...document.querySelectorAll('.chat-log .or-row .or-n')].map(n => Number(n.textContent))")), c.js("[...document.querySelectorAll('.chat-log .or-row .or-n')].map(n => Number(n.textContent))"))
    # the edit's own way to join a step: "At the same time as the row above"
    c.js("document.querySelectorAll('.chat-log .or-grip')[1].click()")
    check("M7 after those moves each row is a step of its own, and the edit says so", c.wait("document.querySelector('.chat-log [data-key=\"pe-same:1\"]')?.checked === false") and c.js("[...document.querySelectorAll('.chat-log .or-row .or-n')].map(n => Number(n.textContent))") == [1, 2, 3, 4] and "At the same time as the row above" in (c.js("document.querySelector('.chat-log .or-together')?.textContent") or ""), c.js("[...document.querySelectorAll('.chat-log .or-row .or-n')].map(n => Number(n.textContent))"))
    c.click(".chat-log [data-key='pe-same:1']")
    check("M7 ticked, it joins the step above and the steps after count down", c.wait("JSON.stringify([...document.querySelectorAll('.chat-log .or-row .or-n')].map(n => Number(n.textContent))) === '[1,1,2,3]'") and c.js("document.querySelector('.chat-log .or-plan .qa-q').textContent") == "Four roles in 3 steps", c.js("[...document.querySelectorAll('.chat-log .or-row .or-n')].map(n => Number(n.textContent))"))
    c.click(".chat-log [data-key='pe-same:1']")
    check("M7 unticked, it is a step of its own again", c.wait("JSON.stringify([...document.querySelectorAll('.chat-log .or-row .or-n')].map(n => Number(n.textContent))) === '[1,2,3,4]'") and c.js("document.querySelector('.chat-log .or-plan .qa-q').textContent") == "Four roles, one after another", c.js("[...document.querySelectorAll('.chat-log .or-row .or-n')].map(n => Number(n.textContent))"))
    c.key("Escape")

    # take one out, and put it back
    c.js("document.querySelectorAll('.chat-log .or-grip')[3].click()")
    c.click(".chat-log [data-key='pe-remove:3']")
    check("Remove takes the row out", c.js("document.querySelectorAll('.chat-log .or-row').length") == 3)
    check("it says how to bring it back", "Reviewer taken out of the plan" in (c.js("document.getElementById('toast').textContent") or ""), c.js("document.getElementById('toast').textContent"))
    check("S2 taking a row out is said aloud", c.js("document.getElementById('say').textContent") == "Took the Reviewer out of the plan.", c.js("document.getElementById('say').textContent"))
    c.click("#toast [data-key='plan-undo']")
    check("Undo brings it back", c.js("document.querySelectorAll('.chat-log .or-row').length") == 4)

    # approve: what is on screen is what starts
    c.js("window._parts = []; document.addEventListener('animationstart', e => { if (e.animationName === 'm-part') _parts.push(performance.now()); }, true)")
    c.js("document.querySelector('.chat-log [data-key=plan-approve]').focus()")
    c.key("Enter")
    check("Approve and start approves the plan", waited(lambda: orch(S["plan"])["plan"]["state"] == "approved", 10))
    check("what you changed is what was approved", "behind a switch" in orch(S["plan"])["plan"]["rows"][2]["does"], orch(S["plan"])["plan"]["rows"][2])
    sent = orch(S["plan"])["plan"]["rows"]
    check("M7 what was approved runs in the order shown: each row after the step above it", [r.get("after") for r in sent] == [[], [1], [2], [3]], [r.get("after") for r in sent])
    said_plan = f".chat-log .or-said[data-said='plan:{S['plan']}']"
    check("M2 the rows fold to the answered line, which stays", c.wait(f"!!document.querySelector({json.dumps(said_plan)})?.textContent.includes('You approved the plan at') && !document.querySelector('.chat-log .or-rows')"), c.js("document.querySelector('.chat-log .or-box')?.innerText"))
    check("M2 the bar parts as you approve (m-part, 360 ms)", c.wait("_parts.length >= 1", 3) and c.js(f"(() => {{ const a = document.querySelector({json.dumps(said_plan)}); return !!a; }})()"), c.js("_parts"))
    check("M10 focus moves to the answered line", c.wait(f"document.activeElement === document.querySelector({json.dumps(said_plan)})"), c.js("document.activeElement?.outerHTML.slice(0,120)"))
    check("M2 it carries Open the plan", c.js(f"!!document.querySelector({json.dumps(said_plan)} + ' a[href$=\"/plan\"]')") or c.js(f"!!document.querySelector({json.dumps(said_plan)}).querySelector('a[href$=\"/plan\"]')"))
    time.sleep(1.2); c.poll(S["plan"]); c.poll(S["plan"])
    check("M2/M3 the bar parted once, never again on a poll", c.js("_parts.length") == 2 and c.js(f"!!document.querySelector({json.dumps(said_plan)})"), c.js("_parts"))
    check("the dock goes back to its own words", c.wait("[...document.querySelectorAll('textarea')].some(t => t.placeholder === 'Message Claude' || t.placeholder === 'Queue a message')"))

    # ── A plan that changed since you looked ──
    go(c, f"#/s/{S['stale']}", "document.querySelector('.chat-log .or-plan .or-rows')")
    o = hub_orch.find(base.STATE, S["stale"])
    versions = o.plan_file()["versions"]
    newer = json.loads(json.dumps(versions[-1]["plan"])); newer["roles"] = [{**r, "after": [k] if k else []} for k, r in enumerate(newer["roles"][1:])]; newer["summary"] = "Three roles now: the research is already done."
    hub_orch.write_json(o.path("plan.json"), {"versions": versions + [{"n": 2, "at": time.time(), "by": "orchestrator", "plan": newer}]})
    c.click(".chat-log [data-key='plan-approve']")
    check("a plan that changed is not approved", c.wait("!!document.querySelector('.chat-log .or-plan .fail-line')?.textContent.includes('The plan changed since you looked')"), c.js("document.querySelector('.chat-log .or-plan')?.innerText.slice(0,300)"))
    check("the new version shows", c.wait("document.querySelectorAll('.chat-log .or-row').length === 3") and orch(S["stale"])["plan"]["state"] == "waits")
    c.click(".chat-log [data-key='plan-approve']")
    check("approving the version on screen works", waited(lambda: orch(S["stale"])["plan"]["state"] == "approved" and orch(S["stale"])["plan"]["version"] == 2, 10))

    # ── The plan as its own sheet: say what to change, Escape, and p from Crew ──
    check("#/s/<id>/plan opens the plan as a sheet", go(c, f"#/s/{S['solo']}/plan", "document.querySelector('dialog.or-sheet[open] .or-rows')"))
    check("the sheet starts on Approve", c.wait("document.activeElement?.dataset.key === 'plan-approve'"), c.js("document.activeElement?.outerHTML.slice(0,100)"))
    time.sleep(0.5)
    c.key("3")
    check("M8 the sheet's numbers are its keys: 3 goes to the words", c.wait("document.activeElement?.dataset.key === 'plan-words'"), c.js("document.activeElement?.outerHTML.slice(0,100)"))
    c.click("dialog.or-sheet [data-key='plan-words']")
    c.type("Leave the Reviewer out: this is a small page.")
    c.key("Enter")
    check("Or say what to change sends your words", c.wait("!!document.querySelector('dialog.or-sheet .or-said')?.textContent.includes('Sent to the orchestrator')") and orch(S["solo"])["plan"]["state"] == "waits")
    c.key("Escape")
    check("Escape closes the sheet and goes back to the session", c.wait(f"!document.querySelector('dialog.or-sheet') && location.hash === '#/s/{S['solo']}'"), c.js("location.hash"))

    # ── Offline ──
    go(c, f"#/s/{S['phone']}", "document.querySelector('.chat-log .or-plan .or-rows')")
    c.call("Network.emulateNetworkConditions", offline=True, latency=0, downloadThroughput=-1, uploadThroughput=-1)
    c.js(f"hubOrch.feed('{S['phone']}').load()")
    check("offline, the plan says so and approving waits", c.wait("!!document.querySelector('.chat-log .or-plan .fail-line')?.textContent.includes(\"You're offline\") && document.querySelector('.chat-log [data-key=plan-approve]').getAttribute('aria-disabled') === 'true'"), c.js("document.querySelector('.chat-log .or-plan')?.innerText.slice(0,300)"))
    c.call("Network.emulateNetworkConditions", offline=False, latency=0, downloadThroughput=-1, uploadThroughput=-1)
    c.click(".chat-log [data-key='plan-retry']")
    check("back online, Try again brings it back", c.wait("!document.querySelector('.chat-log .or-plan .fail-line') && !document.querySelector('.chat-log [data-key=plan-approve]').getAttribute('aria-disabled')"))

    # ── A role's question, answered in the conversation ──
    check("a role's question shows in the conversation", go(c, f"#/s/{S['answer']}", "document.querySelector('.chat-log .or-ask .qa-opt[role=radio]')"))
    check("it says which step, and how many", "Step 3 of 6, “Offer directions”" in (c.wait("document.querySelector('.chat-log .or-ask .hm-said')?.textContent.includes('Step 3') && document.querySelector('.chat-log .or-ask .hm-said').textContent") or ""))
    check("the bar sits beside the sentence", c.js("(() => { const b = document.querySelector('.chat-log .or-ask .or-gate .or-gatebar').getBoundingClientRect(); return [b.width, b.height]; })()") == [24, 6])
    c.js("document.querySelector('.chat-log .or-ask .qa-opt[role=radio]').focus()")
    c.key("ArrowDown")
    check("the arrows walk the options", c.js("document.activeElement?.dataset.key") == "gate-opt:designer-directions-d3run0-1:2", c.js("document.activeElement?.dataset.key"))
    check("M8 the numbers drawn on a question in the conversation are keys there", c.js("document.querySelectorAll('.chat-log .or-ask .qa-n').length") == 4)
    c.js("window._parts = []; document.addEventListener('animationstart', e => { if (e.animationName === 'm-part') _parts.push(performance.now()); }, true)")
    time.sleep(0.5)
    c.key("2")
    check("your choice reaches the same role", waited(lambda: (orch(S["answer"])["gates"]["answered"] or [{}])[0].get("answer", {}).get("choice") == "B: one page with a checklist", 10), orch(S["answer"])["gates"])
    check("the conversation says what you answered, where you answered it", c.wait("[...document.querySelectorAll('.chat-log .or-said')].some(e => e.textContent.includes('You answered the Designer: B: one page with a checklist'))"), c.js("document.querySelector('.chat-log .or-box')?.innerText"))
    check("the bar opens as you answer", c.js("!!document.querySelector('.chat-log .or-said .or-gatebar.open')"))
    check("M10 focus moves to what you answered", c.wait("document.activeElement?.classList.contains('or-said')"), c.js("document.activeElement?.outerHTML.slice(0,120)"))
    c.js("window._lost = []; document.addEventListener('focusout', (e) => { if (!e.relatedTarget) setTimeout(() => { if (document.activeElement === document.body) _lost.push(performance.now()); }, 0); }, true)")
    time.sleep(1.5)
    for _ in range(2):
        c.poll(S["answer"])
    time.sleep(1)
    check("R3-M7 2.5 s and two redraws after answering in the conversation, focus is still on what you answered", c.js("document.activeElement?.classList.contains('or-said') && document.activeElement.dataset.said === 'designer-directions-d3run0-1'") and not c.js("_lost.length"), [c.js("document.activeElement?.outerHTML.slice(0,120)"), c.js("_lost")])
    check("M3 the bar parts once: at the press, never on the redraw after it", c.js("_parts.length") == 2, c.js("_parts"))
    check("a poll never plays the moment again", c.js("document.querySelectorAll('.m-answered, .m-open').length") == 0)
    # M11: Crew, between your answer and the role's next step
    c.click(".view-seg button:nth-child(3)")
    check("M11 Crew no longer says Waits for you once you answered", c.wait("!!document.querySelector('.crew-layer[data-orch] .or-tile')") and not c.js("[...document.querySelectorAll('.crew-sec h3')].some(h => h.textContent.startsWith('Waits for you'))") and not c.js("!!document.querySelector('[data-key^=\"answer:\"]')"), c.js("document.querySelector('.crew-main')?.innerText.slice(0,300)"))
    check("M11 it says what you answered, under Working now, and carries on", c.js("(() => { const t = [...document.querySelectorAll('.or-tile')].find(x => x.textContent.includes('You answered: B: one page with a checklist')); return !!t && t.closest('.crew-sec').querySelector('h3').textContent.startsWith('Working now') && t.querySelector('footer').textContent.includes('Carries on'); })()"), c.js("document.querySelector('.crew-main')?.innerText.slice(0,400)"))
    check("M11 the lead passes your answer on", c.js("document.querySelector('.or-lead .crew-big').textContent") == "Passing your answer to the Designer")

    # ── Crew and Map ──
    check("the team shows in Crew", go(c, f"#/s/{S['running']}", "document.querySelector('.view-seg')") and (c.click(".view-seg [data-view='crew'], .view-seg button:nth-child(3)") or True) and c.wait("!!document.querySelector('.crew-layer[data-orch] .or-rail')"))
    rail = c.js("[...document.querySelectorAll('.or-rail li')].map(l => [l.className.replace(/ ?m-\\S+/g,'').trim(), l.querySelector('.st span:last-child').textContent])")
    check("the rail has each role's step", rail and rail[0][0] == "done" and rail[1] == ["run", "Step 2 of 5"] and rail[2] == ["", "After the Coder"], rail)
    check("the lead says whom it follows", c.js("document.querySelector('.or-lead .crew-big').textContent") == "Following the Coder")
    check("what was handed over shows on the tile", c.js("document.querySelector('.or-tile.s-done .or-over code')?.textContent") == "spec.md")
    check("a tile's name says its step", c.js("[...document.querySelectorAll('.or-tile .crew-open')].map(b => b.getAttribute('aria-label')).find(l => l.startsWith('Coder'))") == "Coder: Step 2 of 5. Plan")
    check("the team appears once, then rests", c.wait("!document.querySelector('.crew-board.m-team')", 3))
    c.poll(S["running"])
    check("a poll doesn't play it again", not c.js("!!document.querySelector('.crew-board.m-team')"))
    check("S7 the session's head says the orchestrator's line, not its last message", "Coder working" in (c.js("document.querySelector('.pane-strip')?.textContent") or ""), c.js("document.querySelector('.pane-strip')?.textContent"))
    check("S11 the crew pill counts the team's roles", c.js("document.querySelector('.crew-strip.or-strip')?.getAttribute('aria-label')") == "The team: 1 working", c.js("document.querySelector('.crew-strip')?.outerHTML.slice(0,200)"))
    c.js("[...document.querySelectorAll('.or-tile .crew-open')].find(b => b.textContent === 'Coder').focus()")
    check("S7 the key line says p plan in Crew", "plan" in (c.js("(() => { drawStatus(); return document.querySelector('#status')?.textContent || ''; })()") or ""), c.js("document.querySelector('#status')?.textContent"))
    c.key("Enter")
    check("Enter on a tile opens its detail", c.wait("!!document.querySelector('.or-detail .or-trail')"))
    c.key("Escape")
    check("M9 one Esc closes a detail opened with Enter, focus back on its tile", c.wait("!document.querySelector('.or-detail') && document.activeElement?.textContent === 'Coder'"), c.js("document.activeElement?.outerHTML.slice(0,100)"))
    c.key("Enter")
    c.wait("!!document.querySelector('.or-detail .or-trail')")
    check("the detail lists its steps", c.js("[...document.querySelectorAll('.or-detail .or-trail li')].map(l => l.className)") == ["d", "n", "t", "t", "t"], c.js("[...document.querySelectorAll('.or-detail .or-trail li')].map(l => l.className)"))
    check("the detail says what it was handed", "spec.md" in (c.js("document.querySelector('.or-detail').textContent") or ""))
    c.click(".or-detail [data-key^='stop-']")
    check("Stop this role asks first, in place", c.wait("!!document.querySelector('.or-detail .or-confirm')?.textContent.includes('Stop the Coder?')"), c.js("document.querySelector('.or-detail')?.innerText.slice(-300)"))
    check("the confirmation has the keys", c.js("document.activeElement?.textContent") == "Keep going")
    c.js("document.querySelector('.or-confirm').dataset.seen = '1'")
    c.poll(S["running"])
    check("a poll never rebuilds an open confirmation", c.js("!!document.querySelector('.or-confirm[data-seen]')"))
    c.key("Escape")
    check("Escape keeps it going", c.wait("!document.querySelector('.or-confirm')") and c.js("!!document.querySelector('.or-detail')"))
    c.click(".or-detail [data-key^='stop-']")
    c.click(".or-confirm .btn.primary")
    check("Stop the Coder stops it, and keeps its work", waited(lambda: next((r for r in orch(S["running"])["runs"] if r["role"] == "coder"), {}).get("end") == "stopped", 10))
    c.wait("!document.querySelector('.or-confirm')")
    c.key("Escape")
    check("Escape closes the detail", c.wait("!document.querySelector('.or-detail')"))
    c.click("[data-key='mode-map']")
    check("Map shows the team in order, with what was handed over", c.wait("!!document.querySelector('.or-map .or-hand.go')") and "Handed over" in (c.js("document.querySelector('.or-map .or-hand.go').textContent") or ""))
    c.click("[data-key='mode-crew']")
    c.js("document.querySelector('.crew-layer[data-orch]').focus()")
    c.key("p")
    check("p in Crew opens the plan", c.wait(f"location.hash === '#/s/{S['running']}/plan' && !!document.querySelector('dialog.or-sheet[open]')"), c.js("location.hash"))
    time.sleep(0.3)
    c.key("Escape")
    check("M9 one Esc closes the plan opened with p, focus on Open the plan", c.wait("!document.querySelector('dialog.or-sheet') && document.activeElement?.dataset.key === 'open-plan'"), c.js("[!!document.querySelector('dialog.or-sheet'), document.activeElement?.outerHTML.slice(0,100)]"))

    # M16: rose for what waits, on the label and the lead
    go(c, f"#/s/{S['gate']}", "document.querySelector('.view-seg')")
    c.click(".view-seg button:nth-child(3)")
    c.wait("!!document.querySelector('.crew-sec h3')")
    check("M16 'Waits for you' is rose, not jade", c.js("(() => { const h = [...document.querySelectorAll('.crew-sec h3')].find(x => x.textContent.startsWith('Waits for you')); const t = document.createElement('i'); t.style.color = 'var(--trouble)'; document.body.append(t); const want = getComputedStyle(t).color; t.remove(); return !!h && getComputedStyle(h).color === want; })()"))
    check("M16 the lead's edge is rose while it waits with a role for you", c.js("(() => { const l = document.querySelector('.or-lead'); return l.classList.contains('s-waits') && !l.classList.contains('s-running'); })()"), c.js("document.querySelector('.or-lead').className"))
    c.js("document.querySelector('[data-key^=\"answer:\"]').click()")
    c.wait("!!document.querySelector('.or-detail .or-ask .qa-opt')")
    check("S3 in Crew's detail the choices are one per row, the question in full ink", c.js("(() => { const l = document.querySelector('.or-detail .qa-list'); const cols = getComputedStyle(l).gridTemplateColumns.split(' ').length; const q = document.querySelector('.or-detail .qa-q'); const t = document.createElement('i'); t.style.color = 'var(--ink)'; document.body.append(t); const ink = getComputedStyle(t).color; t.remove(); return document.querySelector('.or-detail').getBoundingClientRect().width >= 420 || (cols === 1 && getComputedStyle(q).color === ink); })()"), c.js("[document.querySelector('.or-detail')?.getBoundingClientRect().width, getComputedStyle(document.querySelector('.or-detail .qa-list')).gridTemplateColumns]"))
    check("S3 the file's full stop stays with it", c.js("(() => { const n = document.querySelector('.or-detail .or-nowrap'); return !!n && n.textContent.endsWith('.') && getComputedStyle(n).whiteSpace === 'nowrap'; })()"))
    check("M8 the numbers on a question in Crew's detail are keys there", c.js("document.querySelectorAll('.or-detail .qa-n').length") == 4 and c.js("document.querySelector('.or-detail .or-ask-body').hasAttribute('data-own-digits')"))

    # stop everything
    go(c, f"#/s/{S['one']}", "document.querySelector('.view-seg')")
    c.click(".view-seg button:nth-child(3)")
    c.wait("!!document.querySelector('[data-key=stop-all]')")
    c.click("[data-key='stop-all']")
    check("Stop everything asks first", c.wait("!!document.querySelector('.or-run .or-confirm')"), c.js("document.querySelector('.or-run')?.innerText.slice(0,300)"))
    c.click(".or-run .or-confirm .btn.primary")
    check("Stop everything stops every role", waited(lambda: orch(S["one"])["plan"]["state"] == "stopped" and all(r.get("end") for r in orch(S["one"])["runs"]), 10), orch(S["one"])["plan"])
    check("nothing to stop once stopped", c.wait("!document.querySelector('[data-key=stop-all]')"))

    # moment 2: one role hands over to the next, seen once
    go(c, f"#/s/{S['twelve']}", "document.querySelector('.view-seg')")
    c.click(".view-seg button:nth-child(3)")
    check("twelve roles fit: the rail scrolls sideways", c.wait("document.querySelectorAll('.or-rail li').length === 12") and c.js("document.querySelector('.or-rail').classList.contains('many')"))
    check("S4 the rail is one tab stop, named, keeping the working cell in view", c.js("(() => { const ol = document.querySelector('.or-rail'); const cell = ol.querySelector('li.run'); const r = ol.getBoundingClientRect(), x = cell.getBoundingClientRect(); return ol.tabIndex === 0 && ol.getAttribute('aria-label') === \"The plan's steps\" && x.left >= r.left - 1 && x.right <= r.right + 1; })()"), c.js("[document.querySelector('.or-rail').scrollLeft, document.querySelector('.or-rail').tabIndex]"))
    c.js("document.querySelector('.or-rail').scrollLeft = 0; document.querySelector('.or-rail').focus()")
    c.key("ArrowRight")
    check("S4 the arrows scroll the rail", c.js("document.querySelector('.or-rail').scrollLeft") > 0, c.js("document.querySelector('.or-rail').scrollLeft"))
    check("S5 the same role twice says which", "Coder of step 4: " in (c.js("[...document.querySelectorAll('.or-tile .crew-open')].map(b => b.getAttribute('aria-label')).join('|')") or ""), c.js("[...document.querySelectorAll('.or-tile .crew-open')].map(b => b.getAttribute('aria-label')).join('|')"))
    texts = c.js("[...document.querySelectorAll('.or-tile, .or-rail li')].map(t => t.textContent)")
    import re as _re
    check("R3-S6 the same role twice, on the Crew tile and the rail, says which: 'After the Coder of step 5', never a bare 'After the Coder'",
          any("After the Coder of step 5" in t_ for t_ in texts) and not [t_ for t_ in texts if _re.search(r"After the (Coder|Designer|Migrator|Reviewer)(?! of step)", t_)] and any(t_.startswith("Coder of step 6") for t_ in c.js("[...document.querySelectorAll('.or-rail li')].map(l => l.textContent)")),
          texts)
    check("a long name is cut, not spilled", c.js("(() => { const t = [...document.querySelectorAll('.or-tile .crew-open')].find(b => b.textContent.startsWith('Database')); return !t || t.scrollWidth >= t.clientWidth && t.getBoundingClientRect().right <= t.closest('.crew-tile').getBoundingClientRect().right + 1; })()"))
    o = hub_orch.find(base.STATE, S["twelve"])
    r4 = o.run("t04run01"); r4.update(state="ended", end="finished", ended=time.time(), steps=[{"id": s, "at": time.time(), "produced": p} for s, p in C_ALL]); o.save_run(r4)
    o.save_run(run("t05run01", "coder", 6, time.time(), []))
    c.poll(S["twelve"])
    check("a handover plays once", c.wait("document.querySelector('.crew-layer[data-orch]').dataset.passes === '1'", 3), c.js("document.querySelector('.crew-layer[data-orch]').dataset.passes"))
    time.sleep(0.8)
    c.poll(S["twelve"]); c.poll(S["twelve"])
    check("and never on the next poll", c.js("document.querySelector('.crew-layer[data-orch]').dataset.passes") == "1" and not c.js("!!document.querySelector('.or-cube.go') || !!document.querySelector('.m-took')"))

    # ── M1, M4, M5: Crew open while the plan waits becomes the team's on approval, and the team appears once, in time ──
    t = page_of(1440, 900, init=f"localStorage.setItem('crewBy', JSON.stringify({{'{S['team']}': 'crew'}}));" + SAMPLER)
    go(t, f"#/s/{S['team']}", "document.querySelector('.crew-layer')")
    check("M1 Crew is open, plain, while the plan waits", t.wait("!!document.querySelector('.crew-layer:not([hidden])') && !document.querySelector('.crew-layer[data-orch]')"), t.js("document.querySelector('.crew-layer')?.outerHTML.slice(0,120)"))
    t.js("window._team = null; new MutationObserver(() => { const b = document.querySelector('.crew-board.m-team'); if (b && !_team) _team = document.getAnimations().filter(a => /^m-(rise|print)$/.test(a.animationName)).map(a => { const x = a.effect.getTiming(); return [a.animationName, x.delay + x.duration]; }); }).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] })")
    status, _ = api("POST", f"/api/orch/{S['team']}/plan", {"action": "approve", "version": 1})
    t0 = time.time()
    check("M1 Crew becomes the team's the moment the plan is approved, without a reload", t.wait("!!document.querySelector('.crew-layer[data-orch]:not([hidden]) .or-rail')", 8) and time.time() - t0 < 6, [status, round(time.time() - t0, 1), t.js("document.querySelector('.crew-layer')?.outerHTML.slice(0,120)")])
    check("M1 the team appears there (moment 1), once", t.wait("document.querySelector('.crew-layer[data-orch]')?.dataset.teams === '1'", 4), t.js("document.querySelector('.crew-layer[data-orch]')?.dataset.teams"))
    ends = t.wait("_team && _team.length ? _team : null", 3) or []
    check("M5 moment 1 is over by 460 ms by its own timings (marks 8 ms a pixel from 30 ms)", ends and max(e for _, e in ends) <= 460 and max([e for n, e in ends if n == "m-print"] or [0]) <= 420, sorted(ends, key=lambda x: -x[1])[:3])
    ok, seen = team_played(t)
    check("R3-M1 approved with Crew on screen: the first frame of the team has the class, it goes once, and every tile animation that starts ends, the whole within 500 ms", ok, seen)
    t.poll(S["team"]); t.poll(S["team"])
    check("M1 a poll never replays it", t.js("document.querySelector('.crew-layer[data-orch]').dataset.teams") == "1")
    close(t)
    t = page_of(1440, 900, init=f"localStorage.setItem('crewBy', JSON.stringify({{'{S['team']}': 'crew', '{S['finished']}': 'crew'}}));")
    go(t, f"#/s/{S['team']}", "document.querySelector('.crew-layer[data-orch] .or-rail')")
    time.sleep(1.5)
    check("M4 a team that appeared before doesn't appear again in a new tab", not t.js("document.querySelector('.crew-layer[data-orch]')?.dataset.teams"), t.js("document.querySelector('.crew-layer[data-orch]')?.dataset.teams"))
    t.js("localStorage.clear()")
    go(t, f"#/s/{S['finished']}", "document.querySelector('.view-seg')")
    t.click(".view-seg button:nth-child(3)")
    t.wait("!!document.querySelector('.crew-layer[data-orch] .or-rail')")
    time.sleep(1.5)
    check("M4 a team that has finished never plays its appearance", not t.js("document.querySelector('.crew-layer[data-orch]')?.dataset.teams") and not t.js("!!document.querySelector('.m-team')"), t.js("document.querySelector('.crew-layer[data-orch]')?.dataset.teams"))
    close(t)

    # S6: a session that works alone isn't polled forever
    a = page_of(1440, 900)
    go(a, f"#/s/{S['alone']}", "document.querySelector('.chat-log .or-box .turn.note')")
    a.requests.clear()
    time.sleep(8)
    n_alone = len([u for u in a.requests if f"/api/orch/{S['alone']}" in u])
    check("S6 a session that works alone isn't asked again while nothing changes", n_alone == 0, n_alone)
    close(a)

    # M15: Add a role opens its edit in view, above the composer
    w = page_of(1440, 1000)
    go(w, f"#/s/{S['phone']}", "document.querySelector('.chat-log .or-plan .or-rows')")
    w.click(".chat-log [data-key='plan-add']")
    check("M15 Add a role opens its whole edit in view, above the composer", w.wait("(() => { const e = document.querySelector('.chat-log .or-edit'); if (!e) return false; const r = e.getBoundingClientRect(), d = document.querySelector('.chat-dock').getBoundingClientRect(), l = document.querySelector('.chat-log').getBoundingClientRect(); return r.bottom <= d.top + 1 && r.top >= l.top - 1; })()", 4), w.js("[document.querySelector('.chat-log .or-edit')?.getBoundingClientRect().toJSON(), document.querySelector('.chat-dock')?.getBoundingClientRect().top]"))
    w.key("Escape")
    w.js("const ed = document.querySelector('.chat-log [data-key=\"grip:3\"]'); if (ed) { ed.click(); }")
    w.click(".chat-log [data-key='pe-remove:3']")
    close(w)

    # ── Every state ──
    go(c, f"#/s/{S['loading']}", "document.querySelector('.chat-log')")
    check("while it plans: three lines that wait, said as busy", c.wait("document.querySelector('.chat-log .or-plan')?.getAttribute('aria-busy') === 'true' && document.querySelectorAll('.chat-log .or-plan .skel').length === 3"))
    go(c, f"#/s/{S['alone']}", "document.querySelector('.chat-log')")
    check("working alone says why, in its own words", c.wait("!!document.querySelector('.chat-log .turn.note')?.textContent.includes('Working alone: this is one small change')"), c.js("document.querySelector('.chat-log .or-box')?.innerText"))
    go(c, f"#/s/{S['unfinished']}", "document.querySelector('.view-seg')")
    c.click(".view-seg button:nth-child(3)")
    check("a role that didn't finish says so, and isn't done", c.wait("!!document.querySelector('.or-tile.s-bad')") and "Nothing is marked done" in (c.js("document.querySelector('.or-tile.s-bad').textContent") or ""), c.js("document.querySelector('.crew-main')?.innerText.slice(0,400)"))
    check("its rail cell says Not finished", "Not finished" in (c.js("document.querySelector('.or-rail li.bad')?.textContent") or ""))
    c.requests.clear()
    c.click(".or-tile.s-bad [data-key^='carry:']")
    check("M13 Ask the orchestrator to carry on: the conversation, the words typed, not sent", c.wait("document.activeElement?.matches('.chat-dock textarea') && document.activeElement.value === 'Carry on with the Coder from “Build”.'") and not [u for u in c.requests if "/resume" in u or "/send" in u or "/input" in u], [c.js("document.activeElement?.outerHTML.slice(0,80)"), c.js("document.querySelector('.chat-dock textarea')?.value"), c.requests[-4:]])
    c.js("const t = document.querySelector('.chat-dock textarea'); t.value = ''; t.dispatchEvent(new Event('input', { bubbles: true }))")
    go(c, f"#/s/{S['finished']}", "document.querySelector('.view-seg')")
    c.click(".view-seg button:nth-child(3)")
    check("finished: every role done, nothing to stop", c.wait("document.querySelectorAll('.or-tile.s-done').length === 3") and not c.js("!!document.querySelector('[data-key=stop-all]')"))
    go(c, f"#/s/{S['closed']}", "document.querySelector('.record')")
    check("closed while a role worked: nothing was lost, and it says so", c.wait("!!document.querySelector('.record .or-box .fail-line.calm')?.textContent.includes('The session closed while the Coder worked')"), c.js("document.querySelector('.record')?.innerText.slice(0,400)"))
    check("that role is never called done", orch(S["closed"])["runs"][1]["end"] == "stopped when the session closed" and "Coder handed over" not in (c.js("document.querySelector('.record .or-box').innerText") or ""))
    go(c, f"#/s/{S['stopped']}", "document.querySelector('.view-seg')")
    c.click(".view-seg button:nth-child(3)")
    check("stopped: the plan says so", c.wait("!!document.querySelector('.or-run header')?.textContent.includes('Stopped')"))

    # failed: the orchestrator's answer doesn't come
    f = page_of(1440, 900, init="const _f = window.fetch; window.fetch = (u, o) => String(u).includes('/api/orch/') ? Promise.resolve(new Response('{\"error\": \"x\"}', {status: 500})) : _f(u, o);")
    go(f, f"#/s/{S['running']}", "document.querySelector('.view-seg')")
    f.click(".view-seg button:nth-child(3)")
    check("failed: the team says it didn't load, with Try again", f.wait("!!document.querySelector('.crew-main .retry-line')"), f.js("document.querySelector('.crew-main')?.innerText"))
    go(f, "#/", "document.querySelector('.hm-needs')")
    f.js(f"document.querySelector('[data-key=\"answer:{S['phone']}\"]')?.click()")
    check("M12 a plan that doesn't load says so on Home, with Try again", f.wait(f"!!document.querySelector('.hm-ask[data-sid=\"{S['phone']}\"] .or-plan .fail-line')?.textContent.includes(\"The plan didn't load\") && !!document.querySelector('.hm-ask[data-sid=\"{S['phone']}\"] [data-key=plan-reload]')"), f.js("document.querySelector('.hm-needs')?.innerText.slice(0,300)"))
    check("no errors on a failed load", not [e for e in f.errors if "evaluate" not in e], f.errors)
    close(f)

    # ── Home: one card for each thing that needs you, answered in place ──
    check("Home shows the plan and the question as cards", go(c, "#/", "document.querySelector('.hm-needs')") and c.wait("!!document.querySelector('.hm-ask[data-sid]')"))
    c.js(f"document.querySelector('[data-key=\"answer:{S['gate']}\"]')?.click()")
    check("a role's question opens as its own card", c.wait(f"!!document.querySelector('.hm-ask[data-sid=\"{S['gate']}\"] .or-ask-body .qa-opt')"))
    check("the card says which role waits", c.js(f"document.querySelector('.hm-ask[data-sid=\"{S['gate']}\"]').getAttribute('aria-label')") == "The Designer waits for you" and "Designer waits for you" in (c.js(f"document.querySelector('.hm-ask[data-sid=\"{S['gate']}\"] .or-kind').textContent") or ""))
    c.click(f".hm-ask[data-sid='{S['gate']}'] .qa-input")
    c.type("C, and keep the hints short.")
    c.js(f"window._heads = [document.querySelector('.hm-ask[data-sid=\"{S['gate']}\"] .or-kind')?.textContent]; new MutationObserver(() => {{ const k = document.querySelector('.hm-ask[data-sid=\"{S['gate']}\"] .or-kind'); if (k && _heads[_heads.length - 1] !== k.textContent) _heads.push(k.textContent); }}).observe(document.querySelector('.hm-needs'), {{ subtree: true, childList: true, characterData: true }})")
    c.key("Enter")
    check("your own words reach the role", waited(lambda: ((orch(S["gate"])["gates"]["answered"] or [{}])[0].get("answer") or {}).get("words") == "C, and keep the hints short.", 10), orch(S["gate"])["gates"])
    check("Home says what you answered", c.wait("!!document.querySelector('.hm-answered')?.textContent.includes('C, and keep the hints short')", 15), c.js("document.querySelector('.hm-needs')?.innerText.slice(0,400)"))
    heads = c.js("_heads")
    check("R3-S5 from the answer until the card folds, its head keeps the role's name, never 'A role'", bool(heads) and all((x or "").startswith("Designer") for x in heads), heads)
    q_t = lambda sid: c.js(f"(() => {{ const b = document.querySelector('[data-key=\"answer:{sid}\"]'); return b ? [[...(b.querySelector('.or-kind')?.childNodes || [])].filter(n => !(n.classList && n.classList.contains('sr-only'))).map(n => n.textContent).join(''), b.textContent] : null; }})()")
    check("S8 a plan's folded row leads with the mark, Plan and the plan's title", c.wait(f"!!document.querySelector('[data-key=\"answer:{S['phone']}\"] .or-kind .mark')") and (q_t(S["phone"]) or ["", ""])[0] == "Plan" and "Three roles, one after another" in (q_t(S["phone"]) or ["", ""])[1], q_t(S["phone"]))
    check("M-Home a session with two things waiting is one row, '· 2 waiting'", c.js(f"document.querySelectorAll('[data-nav=\"{S['two']}\"]').length") == 1 and "· 2 waiting" in (c.js(f"document.querySelector('[data-nav=\"{S['two']}\"]').textContent") or ""), c.js(f"document.querySelector('[data-nav=\"{S['two']}\"]')?.textContent"))
    check("M-Home Home counts what waits, the sidebar counts sessions", c.js("homeNeeds()") == c.js("attentionCounts(S.sessions).needs") + c.js("S.sessions.reduce((n, s) => n + Math.max(0, ((s.orch || {}).needs || []).length - 1), 0)") + c.js("S.projects.reduce((n, p) => n + dreamsNeed(p), 0)") and c.js(f"(session('{S['two']}').orch.needs || []).length") == 2, [c.js("homeNeeds()"), c.js("attentionCounts(S.sessions).needs"), c.js("S.projects.reduce((n, p) => n + dreamsNeed(p), 0)"), c.js("S.sessions.filter(s => ((s.orch || {}).needs || []).length).map(s => [s.id, s.state, s.orch.needs.length, s.orch.off || false])")])
    c.js(f"document.querySelector('[data-key=\"answer:{S['two']}\"]')?.click()")
    two_card = f".hm-ask[data-sid=\"{S['two']}\"]"
    check("M-Home its card says 1 of 2, the oldest question first", c.wait(f"document.querySelector('{two_card} .or-kind')?.textContent === 'Researcher waits for you · 1 of 2'"), c.js(f"document.querySelector('{two_card} .or-kind')?.textContent"))
    time.sleep(0.6)
    c.js(f"document.querySelector('{two_card} .qa-opt[role=radio]').focus()")
    c.key("1")
    check("M-Home the first answer reaches its role", waited(lambda: any(g["id"].startswith("researcher") for g in orch(S["two"])["gates"]["answered"]), 10), orch(S["two"])["gates"]["answered"])
    check("M-Home the next comes into the same card, 2 of 2, focus on its first choice", c.wait(f"document.querySelector('{two_card} .or-kind')?.textContent === 'Designer waits for you · 2 of 2' && document.activeElement?.dataset.key?.startsWith('gate-opt:designer') && document.activeElement.dataset.key.endsWith(':1')", 8) and c.js(f"document.querySelectorAll('.hm-ask[data-sid=\"{S['two']}\"]').length") == 1, [c.js(f"document.querySelector('{two_card} .or-kind')?.textContent"), c.js("document.activeElement?.dataset.key")])
    c.js(f"document.querySelector('[data-key=\"answer:{S['solo']}\"]')?.click()")
    check("the plan opens as a card", c.wait(f"!!document.querySelector('.hm-ask[data-sid=\"{S['solo']}\"] .or-rows')") and c.js(f"document.querySelector('.hm-ask[data-sid=\"{S['solo']}\"]').getAttribute('aria-label')") == "The orchestrator's plan")
    time.sleep(1)
    c.js(f"document.querySelector('.hm-ask[data-sid=\"{S['solo']}\"]').focus()")
    c.key("2")
    check("2 on the card works alone", waited(lambda: orch(S["solo"])["plan"]["state"] == "refused", 10), orch(S["solo"])["plan"]["state"])
    check("Home with orchestrators has no console errors", not c.errors, c.errors)

    # ── New session: One session | With an orchestrator ──
    go(c, f"#/p/{NAME}/new", "document.querySelector('.or-start')")
    check("New session offers how it starts, One session chosen", c.js("[...document.querySelectorAll('.or-start [role=radio]')].map(b => [b.textContent, b.getAttribute('aria-checked')])") == [["One session", "true"], ["With an orchestrator", "false"]])
    c.requests.clear()
    c.click(".or-start [data-key='start-orch']")
    check("With an orchestrator checks the roles' skills first", c.wait("document.querySelector('.or-start [data-key=start-orch]').getAttribute('aria-checked') === 'true'") and waited(lambda: any("/api/orch/check" in u for u in c.requests), 5), c.requests[-5:])
    check("Home's start box has nothing of it", go(c, "#/", "document.querySelector('.hm-needs, .start, main')") and not c.js("!!document.querySelector('.or-start')"))

    # ── New session: Run as [108, spec 1.7]. Nothing real starts: the page's POST /api/sessions is held and read. ──
    agent_dir = FOLDER / ".claude" / "agents"
    agent_dir.mkdir(parents=True, exist_ok=True)
    (agent_dir / "proofreader.md").write_text("---\nname: proofreader\ndescription: Reads a page for typos and nothing else.\n---\nRead the page. List each typo with its line.\n")
    ra = page_of(1440, 900, init=HOLD_START)
    go(ra, f"#/p/{NAME}/new", "document.querySelector('.or-runas-row [data-key=runas]')")
    check("Run as sits beside How it starts, Claude chosen", ra.js("document.querySelector('.or-start').nextElementSibling?.classList.contains('or-runas-row')") and ra.js("document.querySelector('[data-key=runas]').textContent") == "Claude")
    ra.js("document.querySelector('[data-key=runas]').focus()")
    ra.key("ArrowDown")
    check("Run as: the down arrow opens the list, focus on the chosen row", ra.wait("document.activeElement?.dataset.key === 'runas-claude'"), ra.js("document.activeElement?.outerHTML.slice(0,80)"))
    menu_rows = ra.js("[...document.querySelectorAll('.or-runas [role=menuitemradio]')].map(b => b.dataset.key)")
    check("Run as lists Claude, then the roles, then the agent files", menu_rows[0] == "runas-claude" and menu_rows[1].startswith("runas-role:") and "runas-file:proofreader" in menu_rows and max(i for i, k in enumerate(menu_rows) if k.startswith("runas-role:")) < menu_rows.index("runas-file:proofreader"), menu_rows)
    check("Run as: each group is named by its label, and the files' line describes them", ra.js("[...document.querySelectorAll('.or-runas [role=group]')].map(g => document.getElementById(g.getAttribute('aria-labelledby')).textContent)") == ["Roles", "Agent files"] and ra.js("document.getElementById(document.querySelector('.or-runas [role=group]:last-of-type').getAttribute('aria-describedby'))?.textContent") == "Each runs in place of Claude Code's own instructions.")
    check("Run as: a starter nobody changed says Draft", ra.js("!!document.querySelector('.or-runas [data-key=\"runas-role:designer\"] .tag')"))
    ra.key("End")
    check("Run as: End goes to the last row", ra.js("document.activeElement === [...document.querySelectorAll('.or-runas [role=menuitemradio]')].pop()"))
    ra.key("Escape")
    check("Run as: Esc closes, focus back on the pill", ra.wait("!document.querySelector('.or-runas') && document.activeElement?.dataset.key === 'runas'"))
    ra.key("Enter")
    ra.wait("!!document.querySelector('.or-runas')")
    ra.js("document.querySelector('.or-runas [data-key=\"runas-role:designer\"]').focus()")
    ra.key("Enter")
    check("Run as a role: the pill says its name and the preview the role's file", ra.wait("document.querySelector('[data-key=runas]')?.textContent === 'Designer'") and ra.js("document.querySelector('.composer .command').textContent").endswith("--append-system-prompt-file …/<session id>/role.md") and "--agent" not in ra.js("document.querySelector('.composer .command').textContent"), ra.js("document.querySelector('.composer .command').textContent"))
    check("Run as: Enter picks and closes, focus back on the pill", ra.js("!document.querySelector('.or-runas') && document.activeElement?.dataset.key === 'runas'"))
    lacks = [m["skill"] for m in api("GET", f"/api/orch/check?project={NAME}&mode=auto")[1].get("missing", []) if m.get("role") == "designer"]
    check("Run as a role: the line under the box names what this project lacks, or nothing", (ra.wait("!!document.querySelector('[data-key=runas-missing]')") and all(k in ra.js("document.querySelector('[data-key=runas-missing]').textContent") for k in lacks)) if lacks else not ra.js("!!document.querySelector('[data-key=runas-missing]')"), [lacks, ra.js("document.querySelector('.composer .note')?.textContent")])
    ra.js("document.querySelector('.composer textarea').value = 'Draw the empty state'; document.querySelector('.composer textarea').dispatchEvent(new Event('input', { bubbles: true }))")
    ra.click(".composer .start")
    check("a role's start posts role, and no agent file", ra.wait("_posts.length === 1") and ra.js("_posts[0].role") == "designer" and ra.js("_posts[0].agent") == "" and not ra.js("_posts[0].orchestrator"), ra.js("_posts"))
    ra.click(".or-start [data-key='start-orch']")
    check("With an orchestrator sets Run as aside by itself, and says so once", ra.wait("!!document.querySelector('[data-key=runas-aside]') && !document.querySelector('[data-key=runas]')") and "set aside" in ra.js("document.getElementById('say').textContent") and "role.md" not in ra.js("document.querySelector('.composer .command').textContent") and not ra.js("!!document.querySelector('.or-start .or-warn')"), [ra.js("document.querySelector('.or-runas-row')?.textContent"), ra.js("document.getElementById('say').textContent")])
    check("R4-12 with an orchestrator the preview is what runs: the orchestrator's text and the team", ra.js("document.querySelector('.composer .command').textContent").endswith("--append-system-prompt-file …/<session id>/orchestrator.md --agents …"), ra.js("document.querySelector('.composer .command').textContent"))
    ra.click(".composer .start")
    check("the orchestrator's start sends no role and no agent file", ra.wait("_posts.length === 2") and ra.js("_posts[1].orchestrator") is True and not ra.js("_posts[1].role") and ra.js("_posts[1].agent") == "", ra.js("_posts[1]"))
    ra.click(".or-start [data-key='start-one']")
    check("One session brings back what was chosen", ra.wait("document.querySelector('[data-key=runas]')?.textContent === 'Designer'"))
    ra.click("[data-key=runas]")
    ra.wait("!!document.querySelector('.or-runas')")
    ra.click(".or-runas [data-key='runas-file:proofreader']")
    check("Run as an agent file: its name in mono, --agent in the preview", ra.wait("document.querySelector('[data-key=runas] span.mono')?.textContent === 'proofreader'") and ra.js("document.querySelector('.composer .command').textContent").endswith("--agent proofreader"), ra.js("document.querySelector('.composer .command').textContent"))
    check("an agent file: the line under the box says what it is, plain, with Make it a role", ra.js("document.querySelector('.or-runas-note')?.textContent") == "proofreader is an agent file: it runs in place of Claude Code's own instructions. A role adds to them instead. Make it a role" and not ra.js("!!document.querySelector('.or-runas-note').closest('.or-warn')"), ra.js("document.querySelector('.or-runas-note')?.textContent"))
    ra.click(".composer .start")
    check("an agent file's start posts agent, and no role", ra.wait("_posts.length === 3") and ra.js("_posts[2].agent") == "proofreader" and not ra.js("_posts[2].role"), ra.js("_posts[2]"))
    ra.key("Escape")  # the start that was held left its toast
    ra.js("document.querySelector('[data-key=runas-make]').click()")  # an inline link over two lines: its box's middle is the text beside it
    check("Make it a role opens Settings › Roles on that file's own button; nothing is made", ra.wait("location.hash === '#/settings/roles' && document.activeElement?.getAttribute('aria-label') === 'Make proofreader a role'", 8) and not any(r.get("id", "").startswith("proofreader") for r in api("GET", "/api/roles")[1].get("roles", [])), [ra.js("location.hash"), ra.js("document.activeElement?.outerHTML.slice(0,100)")])
    go(ra, f"#/p/{NAME}/new", "document.querySelector('.composer textarea')")
    check("and what was typed is still in the box on the way back", ra.wait("document.querySelector('.composer textarea').value === 'Draw the empty state'"), ra.js("document.querySelector('.composer textarea').value"))
    check("R3-S2 and the choice too: Run as still says the agent file", ra.wait("document.querySelector('[data-key=runas] span.mono')?.textContent === 'proofreader'") and ra.js("document.querySelector('.composer .command').textContent").endswith("--agent proofreader"), ra.js("document.querySelector('[data-key=runas]')?.textContent"))
    go(ra, f"#/p/{NAME}", "document.querySelector('.composer .bar')")
    check("the box's toolbar keeps today's pill while there are agent files", ra.wait("!!document.querySelector('.composer .bar [data-key=runas]')"))
    check("Run as has no console errors", not ra.errors, ra.errors)
    close(ra)
    nf = page_of(1440, 900, init=NO_FILES)
    go(nf, f"#/p/{NAME}", "document.querySelector('.composer .bar')")
    time.sleep(1.5)
    check("roles and no agent files: no Run as pill in the box's toolbar", not nf.js("!!document.querySelector('.composer .bar [data-key=runas], .composer .bar .pill[title=\"Run as\"]')"), nf.js("document.querySelector('.composer .bar')?.textContent"))
    go(nf, f"#/p/{NAME}/new", "document.querySelector('.or-start')")
    check("roles and no agent files: Run as is in More options, Claude and Roles only", nf.wait("!!document.querySelector('.or-runas-row [data-key=runas]')") and (nf.click("[data-key=runas]") or True) and nf.wait("!!document.querySelector('.or-runas')") and nf.js("[...document.querySelectorAll('.or-runas .menu-group')].map(g => g.textContent)") == ["Roles"])
    close(nf)
    # The session panel: what a session was started as
    meta_path = hub.META / f"{S['plain']}.json"
    meta = json.loads(meta_path.read_text())
    meta_path.write_text(json.dumps({**meta, "role": {"id": "designer", "name": "Designer", "version": 3}}))
    pa = page_of(1440, 900)
    go(pa, f"#/s/{S['plain']}", "document.querySelector('.pane')")
    pa.js("tick()")
    check("the panel says what a session ran as: the role and its version, a link to it", pa.wait("(tick(), true) && [...document.querySelectorAll('.sp-row')].some(r => r.textContent === 'Run asDesigner, version 3' && r.querySelector('a[href=\"#/settings/roles/designer\"]'))", 20), pa.js("[...document.querySelectorAll('.sp-row')].map(r => r.textContent)"))
    meta_path.write_text(json.dumps({**meta, "agent": "proofreader"}))
    pa.js("tick()")
    time.sleep(1.1); pa.js("tick()")
    check("… or the agent file", pa.wait("(tick(), [...document.querySelectorAll('.sp-row')].some(r => r.textContent === 'Run asproofreader, an agent file'))", 15), pa.js("[...document.querySelectorAll('.sp-row')].map(r => r.textContent)"))
    meta_path.write_text(json.dumps(meta))
    close(pa)

    # ── A phone ──
    p = page_of(390, 844, mobile=True)
    check("on a phone the plan is a full sheet", go(p, f"#/s/{S['phone']}/plan", "document.querySelector('dialog.or-sheet[open] .or-rows')"))
    small = small_targets(p, "dialog.or-sheet")
    check("R4 every control in the plan's sheet at 390 is 44 px or more (all of them, measured)", p.js("document.querySelectorAll('dialog.or-sheet button').length") > 3 and not small, small)
    check("Approve sits at the bottom, in reach", p.js("(() => { const f = document.querySelector('dialog.or-sheet .or-acts-foot'); return getComputedStyle(f).position; })()") == "sticky")
    check("S10 on a phone the handle is named for what it does", p.js("document.querySelector('dialog.or-sheet .or-grip').getAttribute('aria-label')") == "Change the Designer's row", p.js("document.querySelector('dialog.or-sheet .or-grip').getAttribute('aria-label')"))
    check("M14 on a phone a role's name is plain text, not a link", p.js("document.querySelectorAll('dialog.or-sheet .or-who a').length") == 0)
    check("M8 on a phone no keys are drawn", p.js("document.querySelectorAll('dialog.or-sheet kbd, dialog.or-sheet .qa-n').length") == 0)
    p.tap("dialog.or-sheet .or-grip")
    check("a tap opens the row", p.wait("!!document.querySelector('dialog.or-sheet .or-edit')"))
    check("M14 with a row open the action row lets go of the bottom", p.js("getComputedStyle(document.querySelector('dialog.or-sheet .or-acts-foot')).position") == "static")
    check("M14 the whole edit comes into view", p.wait("(() => { const e = document.querySelector('dialog.or-sheet .or-edit').getBoundingClientRect(), b = document.querySelector('dialog.or-sheet .sheet-body').getBoundingClientRect(); return e.top >= b.top - 1 && e.bottom <= b.bottom + 1; })()", 3), p.js("[document.querySelector('dialog.or-sheet .or-edit').getBoundingClientRect().toJSON(), document.querySelector('dialog.or-sheet .sheet-body').getBoundingClientRect().toJSON()]"))
    check("text fields are 16 px on a phone", p.js("[...document.querySelectorAll('dialog.or-sheet .or-edit .inp, dialog.or-sheet .qa-input')].every(i => getComputedStyle(i).fontSize === '16px')"))
    p.call("Emulation.setDeviceMetricsOverride", width=320, height=640, deviceScaleFactor=2, mobile=True)
    time.sleep(0.4)
    check("no sideways scroll at 320 (plan)", p.js("document.querySelector('dialog.or-sheet .sheet-body').scrollWidth <= document.querySelector('dialog.or-sheet .sheet-body').clientWidth + 1"))
    p.js("document.querySelector('dialog.or-sheet').close()")
    go(p, "#/", "document.querySelector('.hm-needs')")
    check("no sideways scroll at 320 (Home)", p.js("document.documentElement.scrollWidth <= 320 && document.querySelector('#view').scrollWidth <= document.querySelector('#view').clientWidth + 1"))
    go(p, f"#/s/{S['running']}", "document.querySelector('.pane')")
    check("no sideways scroll at 320 (session)", p.js("document.documentElement.scrollWidth <= 320"))
    # M14: the plan in a phone's conversation, a row open: in view, the action row unstuck, the arrow off the buttons
    p.call("Emulation.setDeviceMetricsOverride", width=390, height=760, deviceScaleFactor=2, mobile=True)
    go(p, f"#/s/{S['phone']}", "document.querySelector('.chat-log .or-plan .or-rows')")
    p.js("const l = document.querySelector('.chat-log'); l.scrollTop = 0; l.dispatchEvent(new Event('scroll'))")
    time.sleep(0.4)
    p.tap(".chat-log .or-grip")
    check("M14 in the conversation the edit opens fully in view, above the composer", p.wait("(() => { const e = document.querySelector('.chat-log .or-edit'); if (!e) return false; const r = e.getBoundingClientRect(), l = document.querySelector('.chat-log').getBoundingClientRect(), d = document.querySelector('.chat-dock').getBoundingClientRect(); return r.top >= l.top - 1 && r.bottom <= Math.min(l.bottom, d.top) + 1; })()", 4), p.js("[document.querySelector('.chat-log .or-edit')?.getBoundingClientRect().toJSON(), document.querySelector('.chat-log').getBoundingClientRect().toJSON(), document.querySelector('.chat-dock').getBoundingClientRect().top]"))
    hit = p.js("(() => { const j = document.querySelector('.chat-jump'); if (!j || j.hidden) return ''; const jr = j.getBoundingClientRect(); return [...document.querySelectorAll('.chat-log .or-acts-foot .btn, .chat-log .or-edit .btn')].filter(b => { const r = b.getBoundingClientRect(); return r.right > jr.left && r.left < jr.right && r.bottom > jr.top && r.top < jr.bottom; }).map(b => b.textContent).join('|'); })()")
    check("M14 the jump-to-latest arrow sits on no button", not hit, hit)
    p.key("Escape")
    check("a phone has no console errors", not p.errors, p.errors)
    close(p)
    p = page_of(320, 640, mobile=True)
    go(p, f"#/s/{S['running']}", "document.querySelector('.pane-more')")
    if not p.wait("!!document.querySelector('.crew-layer[data-orch] .or-run')", 3):  # the crew view is kept per session: a desk showed it already
        p.tap(".pane-more")
        p.js("[...document.querySelectorAll('.popup [role=menuitem]')].find(b => b.textContent.trim().startsWith('Crew view'))?.setAttribute('data-test', 'crew-view')")
        p.tap(".popup [data-test='crew-view']")
    check("on a phone the session's menu is closed", p.wait("!document.querySelector('.popup')"), p.js("document.querySelector('.popup')?.innerText"))
    check("on a phone the team opens from the session's menu", p.wait("!!document.querySelector('.crew-layer[data-orch] .or-run')"), p.js("document.querySelector('.popup')?.innerText"))
    check("M14 on a phone there is no Tiles/Map switch (the menu has Map)", p.js("[...document.querySelectorAll('.crew-layer[data-orch] .crew-modes')].every(s => s.hidden || !s.offsetParent) && document.querySelectorAll('.crew-layer[data-orch] .crew-modes button').length === 0"))
    check("on a phone the rail gives way to the tiles", p.js("getComputedStyle(document.querySelector('.or-rail')).display") == "none" and p.js("document.querySelectorAll('.or-tile').length") == 3)
    check("no sideways scroll at 320 (team)", p.js("document.documentElement.scrollWidth <= 320 && document.querySelector('.crew-main').scrollWidth <= document.querySelector('.crew-main').clientWidth + 1"))
    hit = p.js("(() => { const b = document.querySelector('.or-tile .crew-open'); b.scrollIntoView({ block: 'center' }); const r = b.getBoundingClientRect(); const e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return e === b ? '' : (e?.outerHTML || 'nothing').slice(0, 160); })()")
    check("a role's name on a phone is not covered", not hit, hit)
    p.tap(".or-tile .crew-open")
    check("on a phone a role's detail takes the whole width", p.wait("!!document.querySelector('.or-detail')") and p.js("Math.abs(document.querySelector('.crew-side').getBoundingClientRect().width - document.querySelector('.crew-layer').getBoundingClientRect().width) < 2"), p.js("[location.hash, document.querySelector('.crew-side')?.getBoundingClientRect().width, document.querySelector('.crew-layer')?.getBoundingClientRect().width, !!document.querySelector('.or-detail'), document.activeElement?.outerHTML.slice(0,80)]"))
    p.shot("phone-team-detail-320")
    check("a phone has no console errors", not p.errors, p.errors)
    close(p)

    # ── Reduced motion: the end state at once ──
    r = page_of(1440, 900, reduce=True, init="sessionStorage.clear();")
    go(r, f"#/s/{S['finished']}", "document.querySelector('.view-seg')")
    r.click(".view-seg button:nth-child(3)")
    check("with reduced motion the team is simply there", r.wait("document.querySelectorAll('.or-tile').length === 3") and not r.js("!!document.querySelector('.m-team')") and r.js("document.getAnimations().filter(a => a.playState === 'running' && String(a.animationName || '').startsWith('m-')).length") == 0)
    go(r, f"#/s/{S['twelve']}", "document.querySelector('.view-seg')")
    r.click(".view-seg button:nth-child(3)")
    r.wait("document.querySelectorAll('.or-rail li').length === 12")
    o = hub_orch.find(base.STATE, S["twelve"])
    r5 = o.run("t05run01"); r5.update(state="ended", end="finished", ended=time.time(), steps=[{"id": s_, "at": time.time(), "produced": p_} for s_, p_ in C_ALL]); o.save_run(r5)
    o.save_run(run("t06run01", "reviewer", 7, time.time(), []))
    r.poll(S["twelve"])
    check("M6 with reduced motion the handover is still said", r.wait("document.getElementById('say').textContent.includes('handed over to the Reviewer')", 5) and not r.js("!!document.querySelector('.or-cube.go, .m-took')"), r.js("document.getElementById('say').textContent"))
    close(r)

    # ── Round 3 ──
    # M1 (b): approved in the conversation, then Crew opened
    t = page_of(1440, 900, init=SAMPLER)
    go(t, f"#/s/{S['fresh']}", "document.querySelector('.chat-log [data-key=plan-approve]')")
    t.js("document.querySelector('.chat-log [data-key=plan-approve]').click()")
    check("R3-M1 (b) the plan is approved in the conversation", waited(lambda: orch(S["fresh"])["plan"]["state"] == "approved", 10))
    time.sleep(0.8)
    t.click(".view-seg button:nth-child(3)")
    t.wait("!!document.querySelector('.crew-layer[data-orch]:not([hidden]) .or-rail')", 6)
    ok, seen = team_played(t)
    check("R3-M1 (b) approved in the conversation, then Crew: the team's first frame has the class, it goes once, every animation that starts ends, the whole within 500 ms", ok, seen)
    t.poll(S["fresh"]); t.poll(S["fresh"])
    check("R3-M1 (b) once, and a poll never replays it", t.js("document.querySelector('.crew-layer[data-orch]').dataset.teams") == "1" and t.js("_mt.flips") == 2, [t.js("document.querySelector('.crew-layer[data-orch]').dataset.teams"), t.js("_mt")])
    close(t)
    # M1 (c): the first look at a team at work
    t = page_of(1440, 900, init=f"localStorage.setItem('crewBy', JSON.stringify({{'{S['live']}': 'crew'}}));" + SAMPLER)
    go(t, f"#/s/{S['live']}", "document.querySelector('.crew-layer[data-orch] .or-rail')")
    ok, seen = team_played(t)
    check("R3-M1 (c) first look at a live team: the first frame has the class, it goes once, every animation that starts ends, the whole within 500 ms", ok, seen)
    t.poll(S["live"]); t.poll(S["live"])
    check("R3-M1 (c) once, and a poll never replays it", t.js("document.querySelector('.crew-layer[data-orch]').dataset.teams") == "1" and t.js("_mt.flips") == 2, t.js("_mt"))
    close(t)

    # M2: a plan that can't load, in the conversation: a 500, then no network
    for how, stub in (("a 500", "Promise.resolve(new Response('{\"error\": \"The hub had a problem.\"}', {status: 500, headers: {'Content-Type': 'application/json'}}))"),
                      ("no network", "Promise.reject(new TypeError('Failed to fetch'))")):
        f = page_of(1440, 900, init=f"const _f = window.fetch; window.fetch = (u, o) => String(u).includes('/api/orch/') ? {stub} : _f(u, o);")
        go(f, f"#/s/{S['phone']}", "document.querySelector('.chat-log')")
        check(f"R3-M2 ({how}) the conversation says the plan didn't load, with Try again, never an empty box" + (" (R4-d: the reason in lower case after the colon)" if how == "a 500" else ""),
              f.wait("!!document.querySelector('.chat-log .or-box .fail-line')?.textContent.includes(\"The plan didn't load\") && !!document.querySelector('.chat-log .or-box [data-key=plan-reload]')" + (" && document.querySelector('.chat-log .or-box .fail-line').textContent.includes(\"didn't load: the hub had a problem.\")" if how == "a 500" else ""), 8),
              f.js("document.querySelector('.chat-log .or-box')?.outerHTML.slice(0, 300)"))
        go(f, f"#/s/{S['running']}", "document.querySelector('.chat-log')")
        check(f"R3-M2 ({how}) a session whose plan was approved says so too, with Try again",
              f.wait("!!document.querySelector('.chat-log .or-box .fail-line')?.textContent.includes(\"didn't load\") && !!document.querySelector('.chat-log .or-box [data-key=orch-reload]')", 8),
              f.js("document.querySelector('.chat-log .or-box')?.outerHTML.slice(0, 300)"))
        close(f)

    # M3: changed outside the hub [109]
    x = page_of(1440, 900)
    go(x, f"#/s/{S['outside']}", "document.querySelector('.chat-log .or-box')")
    x.wait("!!document.querySelector('.chat-log .turn.note.or-outside')", 6)
    notes = x.js("[...document.querySelectorAll('.chat-log .turn.note.or-outside')].map(n => [n.textContent, n.getAttribute('role'), n.querySelector('code')?.textContent])")
    check("R3-M3 the conversation has a note per change, at its time, naming the file, not an alert (it was there before)",
          len(notes) == len(orch(S["outside"])["outside"]) == 1 and "Something other than you changed this session's record (meta.json: small plans turned on). The hub put its own back: it doesn't count as your approval." in notes[0][0] and notes[0][1] is None and notes[0][2] == "meta.json", notes)
    change_outside()
    x.poll(S["outside"])
    check("R3-M3 a change that comes while the page is open is a second note, said as an alert",
          x.wait("document.querySelectorAll('.chat-log .turn.note.or-outside').length === 2 && document.querySelectorAll('.chat-log .turn.note.or-outside[role=alert]').length === 1", 8),
          x.js("[...document.querySelectorAll('.chat-log .turn.note.or-outside')].map(n => n.getAttribute('role'))"))
    x.click(".view-seg button:nth-child(3)")
    check("R3-M3 Crew has one warning line, above the plan", x.wait("document.querySelectorAll('.crew-layer[data-orch] .or-warn.or-outside').length === 1") and x.js("(() => { const w = document.querySelector('.crew-layer[data-orch] .or-outside'), p = document.querySelector('.crew-layer[data-orch] .or-run'); return !!p && !!(w.compareDocumentPosition(p) & Node.DOCUMENT_POSITION_FOLLOWING); })()"),
          x.js("document.querySelector('.crew-layer[data-orch]')?.innerText.slice(0, 300)"))
    warn = x.js("document.querySelector('.crew-layer[data-orch] .or-outside').textContent")
    check("R3-M3 it says how many times and when, and that it isn't your approval", warn.startswith("Changed outside the hub, 2 times, last at ") and "not your approval. The hub put its own record back." in warn and x.js("!document.querySelector('.or-outside-list')"), warn)
    x.click("[data-key=outside-what]")
    check("R3-M3 What changed opens the list in place: time · what", x.wait("document.querySelectorAll('.crew-layer[data-orch] .or-outside-list li').length === 2") and x.js("document.querySelector('[data-key=outside-what]').getAttribute('aria-expanded')") == "true" and "meta.json: small plans turned on" in x.js("document.querySelector('.or-outside-list li').textContent"),
          x.js("document.querySelector('.crew-layer[data-orch] .or-outside')?.innerText"))
    x.poll(S["outside"])
    check("R3-M3 a poll leaves the list open", x.js("document.querySelectorAll('.or-outside-list li').length") == 2)
    check("R3-M3 it has no dismiss", x.js("document.querySelectorAll('.or-outside button').length") == 1)
    go(x, "#/", "document.querySelector('.hm-needs, .hm-empty, #view')")
    time.sleep(1)
    side = x.js(f"document.querySelector('#side [data-sid=\"{S['outside']}\"]')?.textContent || ''")
    check("R3-M3 nothing of it on Home, in the session's line, or among what needs you", not x.js("!!document.querySelector('#view .or-outside, #view [data-outside]')") and "outside" not in side.lower() and not x.js(f"!!document.querySelector('[data-key=\"answer:{S['outside']}\"]')"), [side, x.js("homeNeeds()")])
    close(x)

    # Run as: the panel line, nothing to choose, several tasks, a phone
    pa = page_of(1440, 900)
    go(pa, f"#/s/{S['runas']}", "document.querySelector('.pane')")
    check("R3 the panel says Run as · Designer, version 3, linked to the role", pa.wait("(tick(), [...document.querySelectorAll('.sp-row')].some(r => r.textContent === 'Run asDesigner, version 3' && r.querySelector('a[href=\"#/settings/roles/designer\"]')))", 15), pa.js("[...document.querySelectorAll('.sp-row')].map(r => r.textContent)"))
    close(pa)
    NO_ROLES = """const realFetch3 = window.fetch; window.fetch = async (u, o) => { const r = await realFetch3(u, o); if (/\\/api\\/roles$/.test(String(u))) { const d = await r.clone().json().catch(() => null); if (d) return new Response(JSON.stringify({ ...d, roles: (d.roles || []).map((x) => ({ ...x, off: true })) }), { status: r.status, headers: { 'Content-Type': 'application/json' } }); } return r; };"""
    nr = page_of(1440, 900, init=NO_FILES + NO_ROLES)
    go(nr, f"#/p/{NAME}/new", "document.querySelector('.or-start')")
    time.sleep(1.5)
    check("R3-M8 no role on and no agent file: no Run as row at all in More options", not nr.js("!!document.querySelector('.or-runas-row, [data-key=runas]')") and not nr.js("[...document.querySelectorAll('.choice h2')].some(h => h.textContent === 'Run as')"), nr.js("[...document.querySelectorAll('.choice h2')].map(h => h.textContent)"))
    go(nr, f"#/p/{NAME}", "document.querySelector('.composer .bar')")
    time.sleep(1)
    check("R3-M8 and none in the box's toolbar", not nr.js("!!document.querySelector('.composer .bar [data-key=runas]')"))
    close(nr)
    rs = page_of(1440, 900, init=HOLD_START)
    go(rs, f"#/p/{NAME}/new", "document.querySelector('.or-runas-row [data-key=runas]')")
    rs.click("[data-key=runas]")
    rs.wait("!!document.querySelector('.or-runas')")
    rs.click(".or-runas [data-key='runas-role:designer']")
    rs.wait("document.querySelector('[data-key=runas]')?.textContent === 'Designer'")
    rs.click("[data-key=add-agent]")
    rs.wait("document.querySelectorAll('.composer textarea').length === 2")
    rs.js("[...document.querySelectorAll('.composer textarea')].forEach((t, i) => { t.value = ['Draw the empty state', 'Draw the error state'][i]; t.dispatchEvent(new Event('input', { bubbles: true })); })")
    time.sleep(0.6)
    check("R3 Run as with several tasks: one Run as, and the lines under the boxes show once", rs.js("document.querySelectorAll('[data-key=runas]').length") == 1 and rs.js("document.querySelectorAll('[data-key=runas-missing], .or-runas-note').length") <= 1, rs.js("document.querySelectorAll('[data-key=runas-missing], .or-runas-note').length"))
    rs.click(".composer .start")
    check("R3 Run as with several tasks: the choice goes with every task", rs.wait("_posts.length === 1") and rs.js("_posts[0].role") == "designer" and len(rs.js("_posts[0].tasks") or []) == 2, rs.js("_posts"))
    close(rs)
    ph = page_of(390, 844, mobile=True)
    go(ph, f"#/p/{NAME}/new", "document.querySelector('.or-runas-row [data-key=runas]')")
    size = ph.js("(() => { const r = document.querySelector('[data-key=runas]').getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; })()")
    check("R3-S3 the Run as pill is 44 px tall on a phone", size[1] >= 44, size)
    # M6: the row edit on a phone, at 390 and 320
    for w, hgt in ((390, 844), (320, 640)):
        ph.call("Emulation.setDeviceMetricsOverride", width=w, height=hgt, deviceScaleFactor=2, mobile=True)
        go(ph, f"#/s/{S['phone']}/plan", "document.querySelector('dialog.or-sheet[open] .or-rows')")
        ph.tap("dialog.or-sheet .or-grip")
        ph.wait("!!document.querySelector('dialog.or-sheet .or-edit')")
        time.sleep(0.4)
        lay = ph.js("""(() => { const e = document.querySelector('dialog.or-sheet .or-edit'), er = e.getBoundingClientRect();
          const pairs = [...e.querySelectorAll(':scope > label[for]')].map((l) => { const f = e.querySelector('#' + CSS.escape(l.htmlFor)), lr = l.getBoundingClientRect(), fr = f.getBoundingClientRect(); return { above: lr.bottom <= fr.top + 1, full: fr.width >= er.width - 2, cut: f.scrollWidth > f.clientWidth + 1 && f.tagName !== 'INPUT' }; });
          const btns = ['up', 'down', 'remove'].map((k) => e.querySelector(`[data-key^="pe-${k}:"]`).getBoundingClientRect());
          const link = [...e.querySelectorAll('.or-edit-acts a')].find((a) => a.textContent === 'Open the role');
          const tog = e.querySelector('.or-together');
          return { pairs, oneRow: btns.every((b) => Math.abs(b.top - btns[0].top) < 1), tall: btns.every((b) => b.height >= 44), inside: btns.every((b) => b.right <= er.right + 1), linkLines: link ? link.getClientRects().length : -1, linkH: link ? Math.round(link.getBoundingClientRect().height) : 0, wide: e.scrollWidth <= e.clientWidth + 1, together: tog ? Math.round(tog.getBoundingClientRect().height) : 99 }; })()""")
        check(f"R3-M6 at {w}: labels above full-width fields; Move up, Move down, Remove in one row; Open the role on one line",
              lay["pairs"] and all(p_["above"] and p_["full"] for p_ in lay["pairs"]) and lay["oneRow"] and lay["tall"] and lay["inside"] and lay["linkLines"] == 1 and lay["wide"] and lay["together"] >= 44, lay)
        ph.js("document.querySelector('dialog.or-sheet .or-edit').scrollIntoView({ block: 'center' })")
        ph.shot(f"r3-edit-{w}")
        ph.key("Escape")
        ph.js("document.querySelector('dialog.or-sheet')?.close()")
    check("R3 the phone has no console errors", not ph.errors, ph.errors)
    close(ph)

    # M7: the sheet over Crew: approve with the sheet open, and the focus stays in it
    y = page_of(1440, 900, init=f"localStorage.setItem('crewBy', JSON.stringify({{'{S['phone']}': 'crew'}}));")
    go(y, f"#/s/{S['phone']}", "document.querySelector('.crew-layer:not([hidden])')")
    y.js(f"location.hash = '#/s/{S['phone']}/plan'")
    y.wait("document.activeElement?.dataset.key === 'plan-approve'", 6)
    y.js("window._lost = []; document.addEventListener('focusout', (e) => { if (!e.relatedTarget) setTimeout(() => { if (document.activeElement === document.body) _lost.push(performance.now()); }, 0); }, true)")
    y.key("Enter")
    check("R3-M7 approved in the sheet over Crew", waited(lambda: orch(S["phone"])["plan"]["state"] == "approved", 10))
    time.sleep(2.5)
    y.poll(S["phone"])
    check("R3-M7 2.5 s later, with the team drawn behind it, the focus is still in the open sheet, on what you did",
          y.js("!!document.querySelector('dialog.or-sheet[open]') && document.querySelector('dialog.or-sheet').contains(document.activeElement) && document.activeElement.matches('.or-said, h2')") and not y.js("_lost.length"),
          [y.js("document.activeElement?.outerHTML.slice(0, 120)"), y.js("_lost")])
    close(y)
    # S7: the sheet's focus moves to Approve when its data comes late
    z = page_of(1440, 900, init="const _f = window.fetch; window.fetch = (u, o) => String(u).includes('/api/orch/') ? new Promise((ok) => setTimeout(() => ok(_f(u, o)), 1500)) : _f(u, o);")
    go(z, f"#/s/{S['late']}/plan", "document.querySelector('dialog.or-sheet[open]')")
    z.wait("document.activeElement?.tagName === 'H2'", 1)  # the sheet takes the focus a moment after it opens; the plan comes 1.5 s later
    early = z.js("document.activeElement?.tagName")
    check("R3-S7 the sheet opens on its heading while the plan loads, then the focus moves to Approve when it comes", early == "H2" and z.wait("document.activeElement?.dataset.key === 'plan-approve'", 6), [early, z.js("document.activeElement?.outerHTML.slice(0, 100)")])
    close(z)
    # The designer's final pass: the plan's address opens its sheet however late the hub says the session is an orchestrator's,
    # and the sheet opens with its answer in view at a desk of any height.
    late = page_of(1440, 900, init="const _f2 = window.fetch, _t0 = Date.now(); window.fetch = (u, o) => _f2(u, o).then(async (r) => { if (!String(u).includes('/api/state') || Date.now() - _t0 > 2500) return r; const d = await r.clone().json(); for (const s of (d.sessions || [])) delete s.orch; return new Response(JSON.stringify(d), { status: r.status, headers: { 'Content-Type': 'application/json' } }); });")
    check("the plan's address opens the sheet though the hub first answered without the session's plan", go(late, f"#/s/{S['plan']}/plan", "document.querySelector('dialog.or-sheet[open] .or-rows')"), late.js("location.hash"))
    close(late)
    for height in (900, 420):  # 420: lower than this plan is tall, so the row must stick to stay in view
        d = page_of(1440, height)
        go(d, f"#/s/{S['late']}/plan", "document.querySelector('dialog.or-sheet[open] [data-key=plan-approve]')")
        seen = d.js("(() => { const s = document.querySelector('dialog.or-sheet').getBoundingClientRect(), b = document.querySelector('dialog.or-sheet [data-key=plan-approve]')?.getBoundingClientRect(); if (!b) return null; return [Math.round(b.top), Math.round(b.bottom), Math.round(s.top), Math.round(s.bottom), innerHeight]; })()")
        check(f"at 1440 by {height} the sheet opens with Approve in view, inside the sheet", bool(seen) and seen[0] >= seen[2] and seen[1] <= min(seen[3], seen[4]), seen)
        close(d)

    # "Answer its question first": a role stopped with its question open
    q = page_of(1440, 900)
    go(q, f"#/s/{S['asked']}", "document.querySelector('.chat-log .or-box')")
    check("R3 a role stopped with its question open still asks it in the conversation", q.wait("!!document.querySelector('.chat-log .or-ask .qa-opt[role=radio]')", 6), q.js("document.querySelector('.chat-log .or-box')?.innerText.slice(-300)"))
    q.click(".view-seg button:nth-child(3)")
    q.wait("!!document.querySelector('.crew-layer[data-orch] .or-tile')")
    check("R3 in Crew it waits for you, once (not also under Not finished), and offers no carry on", q.js("document.querySelectorAll('.or-tile').length === 3 && [...document.querySelectorAll('.crew-sec h3')].every(h => !h.textContent.startsWith('Not finished'))") and q.js("[...document.querySelectorAll('.or-tile')].some(t => t.classList.contains('s-waits') && t.textContent.includes('Designer'))") and not q.js("!!document.querySelector('[data-key^=carry]')"), q.js("[...document.querySelectorAll('.or-tile')].map(t => t.className + ' ' + t.textContent.slice(0, 60))"))
    q.js("[...document.querySelectorAll('.or-tile .crew-open')].find(b => b.textContent === 'Designer').click()")
    check("R3 its detail says: Answer its question first", q.wait("document.querySelector('[data-key=answer-first]')?.textContent === 'It was stopped. Answer its question first: your answer is what lets it go on.'"), q.js("document.querySelector('.or-detail')?.innerText.slice(0, 300)"))
    status, said = api("POST", f"/api/orch/{S['asked']}/runs/dArun01/resume", {})
    check("R3 and the hub refuses to resume it with the same words", status >= 400 and "Answer its question first" in json.dumps(said), (status, said))
    close(q)
    # "No plan yet": it ended its turn without one
    n = page_of(1440, 900)
    go(n, f"#/s/{S['noplan']}", "document.querySelector('.chat-log')")
    check("R3 No plan yet: the conversation says so, and where to say what you want", n.wait("document.querySelector('.chat-log [data-key=no-plan]')?.textContent === 'No plan yet: the orchestrator ended its turn without proposing one. Say what you want in the message box.'", 6), n.js("document.querySelector('.chat-log .or-box')?.innerText"))
    check("R3 No plan yet is the session's line", "No plan yet" in (n.js(f"document.querySelector('#side [data-sid=\"{S['noplan']}\"]')?.textContent") or ""), n.js(f"document.querySelector('#side [data-sid=\"{S['noplan']}\"]')?.textContent"))
    # S1: Ask the orchestrator to carry on, pressed twice
    go(n, f"#/s/{S['unfinished']}", "document.querySelector('.chat-log [data-key^=carry-]')")
    n.js("document.querySelector('.chat-log [data-key^=carry-]').click()")
    time.sleep(0.4)
    n.js("document.querySelector('.chat-log [data-key^=carry-]').click()")
    time.sleep(0.4)
    box_text = n.js("document.querySelector('.chat-dock textarea').value")
    check("R3-S1 pressed twice, the sentence is in the box once", box_text.count("Carry on with the Coder") == 1, box_text)
    n.js("const t = document.querySelector('.chat-dock textarea'); t.value = ''; t.dispatchEvent(new Event('input', { bubbles: true }))")
    close(n)

    # ── Round 4 ──
    # M1: a role's question is drawn again only when its data changed; what you type and what you press survive polls
    q4 = page_of(1440, 900)
    go(q4, f"#/s/{S['two']}", "document.querySelector('.chat-log .or-ask[data-need=gate] .qa-input')")
    q4.click(".chat-log .or-ask[data-need=gate] .qa-input")
    q4.type("Go with B, but keep the skip link")
    q4.key("Tab")
    on_send = q4.js("document.activeElement?.dataset.key || ''").startswith("gate-send:")
    for _ in range(3):
        q4.poll(S["two"]); time.sleep(1.5)
    check("R4-M1 a question's typed words survive 6 s of polls, the focus on Send", on_send and q4.js("document.querySelector('.chat-log .or-ask[data-need=gate] .qa-input').value") == "Go with B, but keep the skip link" and q4.js("document.activeElement?.dataset.key || ''").startswith("gate-send:"), [on_send, q4.js("document.querySelector('.chat-log .or-ask[data-need=gate] .qa-input').value"), q4.js("document.activeElement?.dataset.key")])
    q4.js("document.querySelector('.chat-log .or-ask[data-need=gate] .qa-opt[role=radio]').focus(); window._fin = 0; document.activeElement.addEventListener('focusin', () => _fin++)")
    for _ in range(3):
        q4.poll(S["two"])
    check("R4-M1 a poll never draws the question again: the focused option is the same element and is never focused again (nothing to re-announce)", q4.js("_fin") == 0 and q4.js("document.activeElement?.dataset.key || ''").endswith(":1"), [q4.js("_fin"), q4.js("document.activeElement?.dataset.key")])
    q4.js("window._clicks = 0; document.addEventListener('click', (e) => { if (e.target.closest && e.target.closest('.chat-log [data-key^=\"gate-opt:\"]')) { _clicks++; e.stopPropagation(); e.preventDefault(); } }, true)")
    opt = q4.at(".chat-log .or-ask[data-need=gate] .qa-opt[role=radio]")
    for _ in range(8 if opt else 0):  # no question drawn: the check below fails, and the run goes on
        q4.call("Input.dispatchMouseEvent", type="mousePressed", x=opt["x"], y=opt["y"], button="left", buttons=1, clickCount=1)
        q4.js(f"tick(); hubOrch.feed('{S['two']}').load()")
        time.sleep(0.7)
        q4.call("Input.dispatchMouseEvent", type="mouseReleased", x=opt["x"], y=opt["y"], button="left", buttons=0, clickCount=1)
        time.sleep(0.1)
    check("R4-M1 8 presses held 0.7 s on an option, each across a poll: 8 arrive", q4.js("_clicks") == 8, q4.js("_clicks"))
    close(q4)
    # … and in Crew's detail: the same, and the focus stays in the detail after answering with Enter
    cd4 = page_of(1440, 900, init=f"localStorage.setItem('crewBy', JSON.stringify({{'{S['two']}': 'crew'}}));")
    go(cd4, f"#/s/{S['two']}", "document.querySelector('.crew-layer[data-orch] [data-key^=\"answer:\"]')")
    cd4.js("document.querySelector('.crew-layer[data-orch] [data-key^=\"answer:\"]').click()")
    cd4.wait("!!document.querySelector('.or-detail .or-ask .qa-opt[role=radio]')")
    cd4.click(".or-detail .or-ask .qa-input")
    cd4.type("Keep the hints short")
    cd4.js("document.querySelector('.or-detail .or-ask .qa-opt[role=radio]').focus(); window._fin = 0; document.activeElement.addEventListener('focusin', () => _fin++)")
    for _ in range(2):
        cd4.poll(S["two"]); time.sleep(1.2)
    check("R4-M1 in Crew's detail a poll neither redraws the question nor empties its words", cd4.js("_fin") == 0 and cd4.js("document.activeElement?.closest('.or-detail') && document.activeElement.dataset.key.endsWith(':1')") and cd4.js("document.querySelector('.or-detail .or-ask .qa-input').value") == "Keep the hints short", [cd4.js("_fin"), cd4.js("document.activeElement?.outerHTML.slice(0,100)")])
    time.sleep(0.5)
    cd4.key("Enter")
    check("R4 in Crew's detail an answer given with Enter moves the focus to what you answered", cd4.wait("document.activeElement?.classList.contains('or-said') && !!document.activeElement.closest('.or-detail')", 8), cd4.js("document.activeElement?.outerHTML.slice(0,120)"))
    cd4.js("window._lost = []; document.addEventListener('focusout', (e) => { if (!e.relatedTarget) setTimeout(() => { if (document.activeElement === document.body) _lost.push(performance.now()); }, 0); }, true)")
    time.sleep(1.5)
    for _ in range(2):
        cd4.poll(S["two"])
    time.sleep(1)
    check("R4 and two polls later the focus is still there, in the detail, never on the page", cd4.js("document.activeElement?.classList.contains('or-said') && !!document.activeElement.closest('.or-detail')") and not cd4.js("_lost.length"), [cd4.js("document.activeElement?.outerHTML.slice(0,120)"), cd4.js("_lost")])
    check("R4 Crew's detail has no console errors", not cd4.errors, cd4.errors)
    close(cd4)

    # S7, M2, S6: a plan row: a conditional wait, a press right after typing, and an edit kept for this tab
    e4 = page_of(1440, 900)
    go(e4, f"#/s/{S['edit']}", "document.querySelector('.chat-log .or-plan .or-rows')")
    row0 = e4.js("document.querySelectorAll('.chat-log .or-row')[0].textContent") or ""
    check("R4-S7 a conditional wait says its condition: May wait for you after “Offer directions”, if …", "May wait for you after “Offer directions”, if the brief leaves the direction open" in row0 and "Waits for you after “Offer directions”" not in row0, row0)
    done_ok = 0
    for k in range(3):
        e4.js("document.querySelectorAll('.chat-log .or-grip')[0].click()")
        e4.wait("document.activeElement?.dataset.key === 'pe-role:0'")  # the edit opened, on its first field
        e4.js("(() => { const t = document.querySelector('.chat-log [data-key=\"pe-touch:0\"]'); t.focus(); t.setSelectionRange(t.value.length, t.value.length); })()")
        e4.type(f", docs/extra{k}")
        e4.click(".chat-log [data-key='pe-done-btn:0']")
        done_ok += bool(e4.wait("!document.querySelector('.chat-log .or-edit') && document.activeElement?.dataset.key === 'grip:0'", 3))
    touched = e4.js("document.querySelectorAll('.chat-log .or-row')[0].querySelector('.or-facts')?.textContent || ''")
    check("R4-M2 typing in May touch, then one press on Done closes the edit, focus on its handle: 3 of 3, and each time what was typed is kept", done_ok == 3 and all(f"docs/extra{k}" in touched for k in range(3)), [done_ok, touched, e4.js("document.activeElement?.outerHTML.slice(0,100)")])
    e4.js("document.querySelectorAll('.chat-log .or-grip')[0].click()")
    e4.wait("document.activeElement?.dataset.key === 'pe-role:0'")
    e4.js("(() => { const t = document.querySelector('.chat-log [data-key=\"pe-touch:0\"]'); t.focus(); t.setSelectionRange(t.value.length, t.value.length); })()")
    e4.type(", docs/moved")
    e4.click(".chat-log [data-key='pe-down:0']")
    check("R4-M2 typing in May touch, then one press on Move down moves the row, its edit open with the focus on Move down", e4.wait("[...document.querySelectorAll('.chat-log .or-row .or-who')].map(w => w.textContent).join(',') === 'Coder,Designer,Reviewer' && document.activeElement?.dataset.key === 'pe-down:1'", 3), [e4.js("[...document.querySelectorAll('.chat-log .or-row .or-who')].map(w => w.textContent)"), e4.js("document.activeElement?.dataset.key")])
    e4.click(".chat-log [data-key='pe-up:1']")
    e4.key("Escape")
    check("R4-S6 a changed plan says it isn't saved yet", e4.wait("document.querySelector('.chat-log [data-key=plan-unsaved]')?.textContent === 'Not saved yet: it goes with Approve.'"), e4.js("document.querySelector('.chat-log .or-plan')?.innerText.slice(0, 300)"))
    e4.call("Page.reload", ignoreCache=True)
    e4.wait("typeof hub !== 'undefined' && hub.ready", 20)
    check("R4-S6 after a reload the edit is still there, and still says so", e4.wait("(document.querySelectorAll('.chat-log .or-row')[0]?.textContent || '').includes('docs/moved') && !!document.querySelector('.chat-log [data-key=plan-unsaved]')", 10), e4.js("document.querySelector('.chat-log .or-plan')?.innerText.slice(0, 400)"))
    close(e4)
    # S5: "Or say what to change" keeps its words across a redraw and after a failed send
    w4 = page_of(1440, 900)
    go(w4, f"#/s/{S['edit']}/plan", "document.querySelector('dialog.or-sheet[open] [data-key=plan-words]')")
    w4.click("dialog.or-sheet [data-key=plan-words]")
    w4.type("Leave the Reviewer out")
    w4.js("document.querySelectorAll('dialog.or-sheet .or-grip')[1].click()")
    w4.wait("!!document.querySelector('dialog.or-sheet .or-edit') && document.activeElement?.dataset.key === 'pe-role:1'")
    check("R4-S5 the words stay when a row's edit opens (a redraw)", w4.js("document.querySelector('dialog.or-sheet [data-key=plan-words]').value") == "Leave the Reviewer out", w4.js("document.querySelector('dialog.or-sheet [data-key=plan-words]').value"))
    w4.key("Escape")
    w4.poll(S["edit"])
    check("R4-S5 and after a poll, with the focus elsewhere", w4.js("document.querySelector('dialog.or-sheet [data-key=plan-words]').value") == "Leave the Reviewer out")
    w4.js("const _f9 = window.fetch; window._f9 = _f9; window.fetch = (u, o) => (String(u).endsWith('/plan') && o && o.method === 'POST') ? Promise.resolve(new Response(JSON.stringify({ error: 'The session did not answer.' }), { status: 502, headers: { 'Content-Type': 'application/json' } })) : _f9(u, o);")
    w4.click("dialog.or-sheet [data-key=plan-say]")
    check("R4-S5 a failed send says why and keeps the words", w4.wait("!!document.querySelector('dialog.or-sheet .fail-line')?.textContent.includes('The session did not answer')") and w4.js("document.querySelector('dialog.or-sheet [data-key=plan-words]').value") == "Leave the Reviewer out", [w4.js("document.querySelector('dialog.or-sheet .or-plan')?.innerText.slice(0,300)"), w4.js("document.querySelector('dialog.or-sheet [data-key=plan-words]').value")])
    w4.js("window.fetch = window._f9")
    close(w4)

    # S8: a plan sheet for a session with no plan says so, isn't busy, and isn't polled
    n4 = page_of(1440, 900)
    go(n4, f"#/s/{S['noplan']}/plan", "document.querySelector('dialog.or-sheet[open] .or-plan')")
    check("R4-S8 the sheet of a session with no plan says No plan yet, not busy", n4.wait("document.querySelector('dialog.or-sheet .or-plan .qa-q')?.textContent === 'No plan yet'") and not n4.js("!!document.querySelector('dialog.or-sheet [aria-busy=true]')"), n4.js("document.querySelector('dialog.or-sheet .or-plan')?.outerHTML.slice(0, 300)"))
    n4.requests.clear()
    time.sleep(8)
    n4.js("1")
    n_np = len([u for u in n4.requests if f"/api/orch/{S['noplan']}" in u])
    check("R4-S8 and it isn't asked again while nothing changes (8 s)", n_np == 0, n_np)
    close(n4)

    # S9: hand-overs follow the plan's rows: a Researcher and a Designer at once, a Coder after both
    m4 = page_of(1440, 900, init=f"localStorage.setItem('crewBy', JSON.stringify({{'{S['para']}': 'map'}}));")
    go(m4, f"#/s/{S['para']}", "document.querySelector('.crew-layer[data-orch]')")
    if not m4.wait("!!document.querySelector('.or-map')", 3):
        m4.click("[data-key='mode-map']")
    hands = m4.wait("(() => { const m = document.querySelector('.or-map'); if (!m) return null; return [...m.querySelectorAll('.map-node[data-id]')].map(n => [n.textContent.slice(0, 20), n.nextElementSibling?.classList.contains('or-hand') ? n.nextElementSibling.textContent : '']); })()") or []
    check("R4-S9 Map: the Researcher handed over to the Coder, the Designer hands over to the Coder; nobody to the Designer", len(hands) == 4 and "to the Coder" in hands[0][1] and "Handed over" in hands[0][1] and "Hands over to the Coder" in hands[1][1] and not any("the Designer" in x[1] for x in hands), hands)
    m4.js("[...document.querySelectorAll('.map-node[data-id]')].find(n => n.textContent.startsWith('Designer')).click()")
    m4.wait("!!document.querySelector('.or-detail')")
    check("R4-S9 the Designer, working beside the Researcher, was handed nothing by it", not m4.js("[...document.querySelectorAll('.or-detail h4')].some(h => h.textContent === 'Was handed')"), m4.js("document.querySelector('.or-detail')?.innerText.slice(0, 300)"))
    m4.js("[...document.querySelectorAll('.map-node[data-id]')].find(n => n.textContent.startsWith('Coder')).click()")
    check("R4-S9 the Coder, after both, was handed what the Researcher handed over", m4.wait("(() => { const b = [...document.querySelectorAll('.or-detail .crew-block')].find(x => x.querySelector('h4')?.textContent === 'Was handed'); return !!b && b.textContent.includes('answer.md'); })()"), m4.js("document.querySelector('.or-detail')?.innerText.slice(0, 300)"))
    close(m4)

    # M3: role ids and marks that are Object.prototype's names
    k4 = page_of(1440, 900, init=f"localStorage.setItem('crewBy', JSON.stringify({{'{S['proto']}': 'crew'}}));")
    go(k4, f"#/s/{S['proto']}", "document.querySelector('.crew-layer[data-orch] .or-tile')")
    names = k4.js("[...document.querySelectorAll('.or-tile .crew-open')].map(b => b.textContent)")
    check("R4-M3 roles called constructor and __proto__ (marks toString, hasOwnProperty) show by name, each with a drawn mark", names == ["Constructor", "Proto checker"] and k4.js("[...document.querySelectorAll('.or-tile header .mark.role')].every(m => m.querySelectorAll('rect').length > 0)"), names)
    head4 = k4.js("document.querySelector('.or-run header')?.textContent") or ""
    import re as _re4
    check("R4-21 approved two days ago: the head gives the day", bool(_re4.search(r"Approved \d{1,2} \w{3} \d\d:\d\d", head4)), head4)
    k4.click("[data-key='mode-map']")
    k4.wait("!!document.querySelector('.or-map')")
    k4.js(f"location.hash = '#/s/{S['proto']}/plan'")
    check("R4-M3 its plan sheet lists them by name", k4.wait("[...document.querySelectorAll('dialog.or-sheet .or-row .or-who')].map(w => w.textContent).join(',') === 'Constructor,Proto checker'"), k4.js("[...document.querySelectorAll('dialog.or-sheet .or-row .or-who')].map(w => w.textContent)"))
    k4.js("document.querySelector('dialog.or-sheet')?.close()")
    check("R4-M3 hubOrch.mark draws no prototype as a mark", k4.js("['constructor', '__proto__', 'toString', 'hasOwnProperty'].every(n => hubOrch.mark(n).querySelectorAll('rect').length > 0)"))
    check("R4-M3 no console errors with those names", not k4.errors, k4.errors)
    close(k4)

    # S10: nothing of the feature is asked before the settings have answered (they come 2 s late here)
    LATE_SETTINGS = "window._asked = []; window._setAt = 0; const _f0 = window.fetch; window.fetch = (u, o) => { const s = String(u); if (/\\/api\\/settings$/.test(s) && !(o && o.method && o.method !== 'GET')) return new Promise((ok) => setTimeout(() => ok(_f0(u, o).then((r) => { window._setAt = performance.now(); return r; })), 2000)); if (!window._setAt) _asked.push(s); return _f0(u, o); };"
    early4 = []
    for place, ready in ((f"#/s/{S['running']}", "document.querySelector('.chat-log .or-box')"), ("#/", "document.querySelector('#view')"), (f"#/s/{S['plain']}", "document.querySelector('.chat-log')")):
        la = page_of(1440, 900, init=LATE_SETTINGS)
        go(la, place, "document.querySelector('#view')")
        la.wait(f"!!({ready}) && window._setAt > 0", 10)
        early4 += [[place, u] for u in (la.js("_asked") or []) if "/api/orch" in u or "/api/roles" in u]
        if "running" in place or S["running"] in place:
            check("R4-S10 once the settings say on, the orchestrator's conversation fills in", la.wait("!!document.querySelector('.chat-log .or-box')", 8), la.js("document.querySelector('.chat-log')?.innerText.slice(-200)"))
        close(la)
    check("R4-S10 before the settings answer, no request to /api/orch or /api/roles (an orchestrator's session, Home, a plain session)", not early4, early4)
    # 24: on and unused, a load of Home asks for no roles and no check
    u4 = page_of(1440, 900)
    go(u4, "#/", "document.querySelector('#view')")
    time.sleep(3)
    u4.js("1")
    unused = [u for u in u4.requests if u.endswith("/api/roles") or "/api/orch/check" in u]
    check("R4-24 on and unused, a load of Home asks nothing of /api/roles or /api/orch/check", not unused, unused)
    # 23: what is kept of a team's moment for a session that is gone is taken away
    u4.js("localStorage.setItem('orch.team.deadbeef.1', '1')")
    u4.call("Page.reload", ignoreCache=True)
    check("R4-23 the moment kept for a session that is gone is taken away", u4.wait("localStorage.getItem('orch.team.deadbeef.1') === null", 8), u4.js("Object.keys(localStorage).filter(k => k.startsWith('orch.team.'))"))
    # 18: Home's folded row is read as "Plan: <its title>"
    u4.wait(f"(document.querySelector('[data-key=\"answer:{S['late']}\"]')?.textContent || '').includes('Plan: Three roles')", 8)
    name18 = u4.js(f"document.querySelector('[data-key=\"answer:{S['late']}\"]')?.textContent || ''")
    check("R4-18 Home's folded row is read as 'Plan: Three roles, one after another'", "Plan: Three roles, one after another" in name18, name18)
    close(u4)

    # S13: at a desk, a session whose plan or question waits leads to it from Terminal too
    t4 = page_of(1440, 900, init="localStorage.setItem('deskView', JSON.stringify('terminal'));")
    go(t4, f"#/s/{S['late']}", "document.querySelector('.pane-strip')")
    check("R4-S13 in Terminal, the head of a session whose plan waits has Open the plan", t4.wait("document.querySelector('.pane-strip [data-key=head-plan]')?.textContent === 'Open the plan'", 8), t4.js("document.querySelector('.pane-strip')?.textContent"))
    t4.click(".pane-strip [data-key=head-plan]")
    check("R4-S13 and it opens the plan's sheet", t4.wait("!!document.querySelector('dialog.or-sheet[open] .or-rows')"), t4.js("location.hash"))
    t4.key("Escape")
    t4.wait("!document.querySelector('dialog.or-sheet')")
    go(t4, f"#/s/{S['halted']}", "document.querySelector('.pane-strip')")
    check("R4-S13 a session whose role asks has Answer the Designer", t4.wait("document.querySelector('.pane-strip [data-key=head-ask]')?.textContent === 'Answer the Designer'", 8), t4.js("document.querySelector('.pane-strip')?.textContent"))
    t4.click(".pane-strip [data-key=head-ask]")
    check("R4-S13 and it opens the conversation on the question", t4.wait("!!document.activeElement?.closest('.chat-log .or-ask[data-need=gate]')", 8), t4.js("document.activeElement?.outerHTML.slice(0, 120)"))
    time.sleep(0.5)
    t4.key("Enter")
    check("R4-29 answered while its role is stopped, it says what is true: kept for when the orchestrator wakes it", t4.wait("[...document.querySelectorAll('.chat-log .or-said')].some(e => e.textContent.includes('It is stopped: your answer is kept for when the orchestrator wakes it.'))", 8) and not t4.js("[...document.querySelectorAll('.chat-log .or-said')].some(e => e.textContent.includes('It carries on with that'))"), t4.js("document.querySelector('.chat-log .or-box')?.innerText.slice(-300)"))
    close(t4)

    # 14: p opens the plan with the focus on the Crew tab; 22: one "and" in a list of files
    p4 = page_of(1440, 900, init=f"localStorage.setItem('crewBy', JSON.stringify({{'{S['live']}': 'crew'}}));")
    go(p4, f"#/s/{S['live']}", "document.querySelector('.crew-layer[data-orch] .or-rail')")
    p4.js(f"document.getElementById('view-{S['live']}-crew')?.focus()")
    status14 = p4.js("(() => { drawStatus(); return document.querySelector('#status')?.textContent || ''; })()") or ""
    on_tab = p4.js(f"document.activeElement?.id === 'view-{S['live']}-crew'")
    p4.key("p")
    check("R4-14 with the focus on the Crew tab, the key line says p plan and p opens the plan", on_tab and "plan" in status14 and "panel" not in status14 and p4.wait("!!document.querySelector('dialog.or-sheet[open]')", 4), [on_tab, status14, p4.js("location.hash")])
    p4.key("Escape")
    go(p4, f"#/s/{S['finished']}", "document.querySelector('.chat-log .or-box')")
    handed = p4.wait("[...document.querySelectorAll('.chat-log .turn.note')].map(n => n.textContent).find(t => t.startsWith('The Designer handed over'))") or ""
    check("R4-22 a list of files has one 'and': 'a, b, c, d and 2 more.'", handed.count(" and ") == 1 and handed.endswith(" more."), handed)
    close(p4)

    # Designer's notes: the space before What changed (b), and the light theme's jade on the working cell (c)
    b4 = page_of(1440, 900, init=f"localStorage.setItem('crewBy', JSON.stringify({{'{S['outside']}': 'crew'}}));")
    go(b4, f"#/s/{S['outside']}", "document.querySelector('.crew-layer[data-orch] .or-outside')")
    gap = b4.js("(() => { const sp = document.querySelector('.crew-layer[data-orch] .or-outside > div > span'); const t = [...sp.childNodes].find(n => n.nodeType === 3); const r = document.createRange(); r.setStart(t, t.length - 1); r.setEnd(t, t.length); const a = r.getBoundingClientRect(), b = sp.querySelector('button').getBoundingClientRect(); return [t.textContent.endsWith(' '), Math.round((b.left - (a.left)) * 10) / 10, b.top >= a.bottom - 1]; })()")
    check("R4-b 'record back. What changed': a space between them on the page", gap and gap[0] and (gap[1] >= 2 or gap[2]), gap)
    close(b4)
    theme_was = api("GET", "/api/settings")[1].get("values", {}).get("theme")
    api("PUT", "/api/settings", {"theme": "light"})
    c4 = page_of(1440, 900, light=True, init=f"localStorage.setItem('crewBy', JSON.stringify({{'{S['live']}': 'crew'}}));")
    go(c4, f"#/s/{S['live']}", "document.querySelector('.crew-layer[data-orch] .or-rail li.run')")
    ratio = c4.js("""(() => { const li = document.querySelector('.or-rail li.run'), sp = li.querySelector('.st span:last-child');
      const rgb = (c) => { const x = document.createElement('canvas').getContext('2d'); x.fillStyle = '#000'; x.fillStyle = c; x.fillRect(0, 0, 1, 1); return [...x.getImageData(0, 0, 1, 1).data].slice(0, 3); };
      const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
      const a = lum(rgb(getComputedStyle(sp).color)), b = lum(rgb(getComputedStyle(li).backgroundColor));
      return [document.documentElement.dataset.theme, sp.textContent, Math.round((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) * 100) / 100]; })()""")
    check("R4-c light theme: the jade step words on the working rail cell read at 4.5:1 or more", ratio and ratio[0] == "light" and ratio[2] >= 4.5, ratio)
    close(c4)
    api("PUT", "/api/settings", {"theme": theme_was or "system"})

    # Every control at 390 and 320: the conversation's plan, Home's card, the plan's sheet with a row open
    ph4 = page_of(390, 844, mobile=True)
    for w, hgt in ((390, 844), (320, 640)):
        ph4.call("Emulation.setDeviceMetricsOverride", width=w, height=hgt, deviceScaleFactor=2, mobile=True)
        go(ph4, f"#/s/{S['late']}", "document.querySelector('.chat-log .or-plan .or-rows')")
        small = small_targets(ph4, ".chat-log .or-box")
        check(f"R4 at {w}: every control in the conversation's plan is 44 px or more", not small, small)
        go(ph4, "#/", "document.querySelector('.hm-needs')")
        ph4.js(f"document.querySelector('[data-key=\"answer:{S['late']}\"]')?.click()")
        ph4.wait(f"!!document.querySelector('.hm-ask[data-sid=\"{S['late']}\"] .or-rows')", 8)
        small = small_targets(ph4, f".hm-ask[data-sid=\"{S['late']}\"]")
        check(f"R4-25 at {w}: every control in Home's card, its session link too, is 44 px or more", ph4.js(f"!!document.querySelector('.hm-ask[data-sid=\"{S['late']}\"] .q-t')") and not small, small)
        go(ph4, f"#/s/{S['late']}/plan", "document.querySelector('dialog.or-sheet[open] .or-rows')")
        ph4.tap("dialog.or-sheet .or-row:nth-child(2) .or-grip")
        ph4.wait("!!document.querySelector('dialog.or-sheet .or-edit')")
        small = small_targets(ph4, "dialog.or-sheet")
        check(f"R4-a at {w}: every control in the sheet with a row open, 'At the same time as the row above' too, is 44 px or more", ph4.js("!!document.querySelector('dialog.or-sheet .or-together')") and not small, small)
        ph4.key("Escape")
        ph4.js("document.querySelector('dialog.or-sheet')?.close()")
    check("R4 the phone pages have no console errors", not ph4.errors, ph4.errors)
    close(ph4)
    # 15: the Run as pill closes when pressed again, and says whether it is open
    r4 = page_of(1440, 900)
    go(r4, f"#/p/{NAME}/new", "document.querySelector('.or-runas-row [data-key=runas]')")
    r4.click("[data-key=runas]")
    opened = r4.wait("!!document.querySelector('.or-runas') && document.querySelector('[data-key=runas]').getAttribute('aria-expanded') === 'true'", 4)
    r4.click("[data-key=runas]")
    check("R4-15 the Run as pill opens its list (aria-expanded true) and a second press closes it (false)", opened and r4.wait("!document.querySelector('.or-runas') && document.querySelector('[data-key=runas]').getAttribute('aria-expanded') === 'false'", 4), [opened, r4.js("document.querySelector('[data-key=runas]')?.outerHTML.slice(0, 200)")])
    close(r4)

    # ── R4b: the settings answer late, after the page's first draw: an orchestrator is never drawn as a plain session ──
    ORCH_SIDS = [sid for kind, sid in S.items() if kind not in ("plain", "runas")]
    sampler = ("window._plain = []; window._frames = 0; const _orch = " + json.dumps(ORCH_SIDS) + "; const _tick = () => { _frames++; "
               "document.querySelectorAll('.hm-ask[data-sid]:not([data-own-digits]):not([data-held])').forEach((e) => { if (_orch.includes(e.dataset.sid) && !_plain.includes(e.dataset.sid)) _plain.push(e.dataset.sid); }); "
               "requestAnimationFrame(_tick); }; requestAnimationFrame(_tick);")
    # GET /api/settings held back 1.2 s in the page itself, on a load whose address carries hold=1: no CDP pump needed.
    holder = ("if (location.search.includes('hold=1')) { const _f = window.fetch; window.fetch = (u, o) => /\\/api\\/settings$/.test(String(u)) "
              "? new Promise((ok, no) => setTimeout(() => _f(u, o).then(ok, no), 1200)) : _f(u, o); }")
    def late_load(page, n, hash_, hold):
        page.call("Page.navigate", url=f"{CFG['origin']}/?x={n}{'&hold=1' if hold else ''}{hash_}")
        return True
    home_bad, held_n, frames = [], 0, 0
    for n in range(12):  # each load in a page of its own: in one tab loaded twelve times, the tenth load's settings never came (4 runs of 4, held at the network or in the page)
        hold = n % 2 == 0
        hb = page_of(1440, 900, init=sampler + holder)
        late_load(hb, n, "#/", hold)
        waited(lambda: hb.js("typeof hub !== 'undefined' && hub.ready"), 30)
        if hold:
            held_n += hb.js("typeof settingsData !== 'undefined' && !settingsData && !!document.querySelector('.hm-needs .hm-ask')") is True  # Home drew before the settings came
        top_orch = hb.wait("(() => { const a = document.querySelector('.hm-needs .hm-ask'); return !!a && a.hasAttribute('data-own-digits') && !!a.querySelector('.or-kind'); })()", 6)
        time.sleep(1.5)
        plain = hb.js("_plain") or []
        stays = hb.js("(() => { const a = document.querySelector('.hm-needs .hm-ask'); return !!a && a.hasAttribute('data-own-digits'); })()")
        if not (top_orch and stays and not plain):
            home_bad.append([n, hold, top_orch, stays, plain, hb.js("document.querySelector('.hm-needs .hm-ask')?.innerText.slice(0, 120)"), hb.js("typeof settingsData !== 'undefined' && !!settingsData")])
        frames += hb.js("_frames") or 0
        close(hb)
    check("R4b 12 fresh loads of Home, the settings held back 1.2 s in half: the top card is the orchestrator's every time", not home_bad and held_n >= 3, [held_n, home_bad])
    check("R4b and in no frame of any load was an orchestrator's session drawn as the plain card (nothing to answer it with as chat)", not home_bad and frames > 0, home_bad)
    sess_bad, sess_err = [], []
    for n in range(6):
        hold = n % 2 == 0
        sb = page_of(1440, 900, init=holder)
        late_load(sb, 100 + n, f"#/s/{S['late']}", hold)
        waited(lambda: sb.js("typeof hub !== 'undefined' && hub.ready"), 30)
        ok = sb.wait("!!document.querySelector('.pane-strip [data-key=head-plan]') && !!document.querySelector('.chat-log .or-box') && !document.querySelector('.chat-log .or-slot')", 6)
        if not ok:
            sess_bad.append([n, hold, sb.js("document.querySelector('.pane-strip')?.innerText"), sb.js("!!document.querySelector('.chat-log .or-box')")])
        sess_err += sb.errors
        close(sb)
    check("R4b 6 fresh loads of a session whose plan waits, settings held back in half: its head has Open the plan and its conversation the plan, every time", not sess_bad, sess_bad)
    check("R4b the late loads have no console errors", not sess_err, sess_err)

    # ── Feature off: no trace, no request ──
    api("PUT", "/api/settings", {"feature_orchestrator": False})
    time.sleep(1.2)
    # Fresh loads, each in a new tab, several times: a request to the feature would be a race, so each place is loaded
    # three times and every request counted, failed ones too [R4-S10].
    asked_off, bad_off, err_off = [], [], []
    for n_ in range(3):
        for place in ("#/", f"#/s/{S['plain']}", f"#/s/{S['plan']}", f"#/p/{NAME}/new"):
            fr = page_of(1440, 900)
            go(fr, place, "document.querySelector('#view')")
            time.sleep(2.5)
            fr.js("1")
            asked_off += [u for u in fr.requests if "/api/orch" in u or u.endswith("/api/roles") or "/api/roles?" in u]
            bad_off += fr.bad
            err_off += fr.errors
            close(fr)
    check("off: fresh loads of Home, a plain session, an orchestrator's session and New session, three times each, ask nothing of /api/orch or /api/roles", not asked_off, asked_off)
    check("off: and no request fails (no 404 the console wouldn't show)", not bad_off, bad_off)
    off = page_of(1440, 900)
    go(off, f"#/s/{S['running']}", "document.querySelector('.pane')")
    off.wait("feature('orchestrator') === false")
    off.js("localStorage.setItem('orch.team.feedbeef.1', '1')")
    go(off, f"#/s/{S['plan']}", "document.querySelector('.pane')")
    time.sleep(3)
    go(off, "#/", "document.querySelector('#view')")
    time.sleep(1)
    check("off: nothing of it on a session or Home", off.js(f"document.querySelectorAll({json.dumps(ORCH_PARTS)}).length") == 0, off.js(f"[...document.querySelectorAll({json.dumps(ORCH_PARTS)})].map(e => e.className)"))
    check("off: no request to /api/orch", not [u for u in off.requests if "/api/orch" in u], [u for u in off.requests if "/api/orch" in u])
    check("R4-23 off: what was kept of each team's moment is taken away", off.wait("!Object.keys(localStorage).some(k => k.startsWith('orch.team.'))", 5), off.js("Object.keys(localStorage).filter(k => k.startsWith('orch.team.'))"))
    go(off, f"#/s/{S['asked']}", "document.querySelector('.chat-log')")
    check("R3-M5 off, a session waiting for your answer ends its conversation with one note: Turn it on to answer",
          off.wait("(() => { const n = document.querySelectorAll('.chat-log .turn.note.or-off'); return n.length === 1 && n[0].textContent === 'This session waits for your answer, and Orchestrator and roles is switched off. Turn it on to answer' && n[0].querySelector('a[href=\"#/settings/features\"]')?.textContent === 'Turn it on to answer'; })()", 8),
          off.js("[...document.querySelectorAll('.chat-log .or-off')].map(n => n.outerHTML)"))
    check("R3-M5 it is the last thing in the conversation", off.js("(() => { const n = document.querySelector('.chat-log .or-off'), log = document.querySelector('.chat-log'); const all = [...log.querySelectorAll('.turn')]; return all[all.length - 1] === n; })()"), off.js("[...document.querySelectorAll('.chat-log .turn')].slice(-3).map(t => t.className)"))
    check("R3-M5 its sidebar line says Orchestrator is switched off", "Orchestrator is switched off" in (off.js(f"document.querySelector('#side [data-sid=\"{S['asked']}\"]')?.textContent") or ""), off.js(f"document.querySelector('#side [data-sid=\"{S['asked']}\"]')?.textContent"))
    # A plan that waits for approval reads as a role's question does (cae0af1): the line, and the note in its conversation.
    check("R4-M4 off, a session whose plan waits is marked as the server marks it: its sidebar line says Orchestrator is switched off", off.wait(f"(document.querySelector('#side [data-sid=\"{S['late']}\"]')?.textContent || '').includes('Orchestrator is switched off')", 5) and orch_off_line(S["late"]).startswith("Orchestrator is switched off"), [off.js(f"document.querySelector('#side [data-sid=\"{S['late']}\"]')?.textContent"), orch_off_line(S["late"])])
    go(off, f"#/s/{S['late']}", "document.querySelector('.chat-log')")
    check("R4-M4 and its conversation ends with the same one note, Turn it on to answer", off.wait("document.querySelectorAll('.chat-log .turn.note.or-off').length === 1 && !!document.querySelector('.chat-log .or-off a[href=\"#/settings/features\"]')", 8) and not off.js("!!document.querySelector('.chat-log .or-plan')"), off.js("document.querySelector('.chat-log')?.innerText.slice(-300)"))
    go(off, "#/", "document.querySelector('#view')")
    time.sleep(1)
    check("R3-M5 nothing on Home and in no count", not off.js("!!document.querySelector('#view .or-off')") and "switched off" not in (off.js("document.querySelector('#view').innerText") or "") and not off.js(f"!!document.querySelector('#view [data-sid=\"{S['asked']}\"], #view [data-nav=\"{S['asked']}\"], #view [data-sid=\"{S['late']}\"], #view [data-nav=\"{S['late']}\"]')"), off.js("document.querySelector('#view').innerText.slice(0, 200)"))
    check("off: the sidebar has no orchestrator line", "The plan waits for you" not in (off.js(f"document.querySelector('#side [data-sid=\"{S['phone']}\"]')?.textContent") or ""))
    go(off, f"#/p/{NAME}/new", "document.querySelector('.choice')")
    check("off: New session has no choice of how it starts", not off.js("!!document.querySelector('.or-start')"))
    check("off: Run as is today's: a plain pill under its heading", off.wait("[...document.querySelectorAll('.choice h2')].some(h => h.textContent === 'Run as' && h.nextElementSibling?.matches('.pill:not(.or-runas-pill)'))") and not off.js("!!document.querySelector('.or-runas-row, [data-key=runas]')"))
    off.js("[...document.querySelectorAll('.choice h2')].find(h => h.textContent === 'Run as').nextElementSibling.click()")
    check("off: its menu is Claude then the files, one flat list, no labels or lines", off.wait("!!document.querySelector('.popup.menu')") and off.js("document.querySelectorAll('.popup.menu .menu-group, .popup.menu .or-runas-line').length") == 0 and off.js("[...document.querySelectorAll('.popup.menu [role=menuitemradio] b')].map(b => b.textContent)")[0] == "Claude" and "proofreader" in off.js("[...document.querySelectorAll('.popup.menu [role=menuitemradio] b')].map(b => b.textContent)"), off.js("[...document.querySelectorAll('.popup.menu [role=menuitemradio] b')].map(b => b.textContent)"))
    off.js("[...document.querySelectorAll('.popup.menu [role=menuitemradio]')].find(b => b.textContent.startsWith('proofreader')).click()")
    check("off: --agent in the preview, no line under the box", off.wait("document.querySelector('.composer .command').textContent.endsWith('--agent proofreader')") and not off.js("!!document.querySelector('.or-runas-note')"))
    check("off: no console errors, and no failed request", not off.errors and not err_off and not off.bad, [off.errors, err_off, off.bad])
    close(off)
    api("PUT", "/api/settings", {"feature_orchestrator": True})

    check("no console errors anywhere", not c.errors, c.errors)
except Exception as broke:  # a crash is never how a run ends: it is one failure, then the clean-up and the count
    import traceback
    check("the run reached its end", False, "".join(traceback.format_exception(type(broke), broke, broke.__traceback__))[-1500:])
finally:
    if chrome:
        chrome.terminate()
    if profile:
        shutil.rmtree(profile, ignore_errors=True)
    api("PUT", "/api/settings", {"feature_orchestrator": True, "feature_advice": True if advice_was is None else advice_was})
    for sid in SIDS.values():
        subprocess.run(TMUX + ["kill-session", "-t", f"hub-{sid}"], capture_output=True)
        shutil.rmtree(base.STATE / "orch" / sid, ignore_errors=True)
        (hub.META / f"{sid}.json").unlink(missing_ok=True)
        hub_orch.ledger_path(base.STATE, sid).unlink(missing_ok=True)
        shutil.rmtree(hub.RECORDS / sid, ignore_errors=True)
    left = remove_project(NAME)
    if left:
        print("left behind:", left)
print(f"--- failures: {failures}")
sys.exit(1 if failures else 0)
