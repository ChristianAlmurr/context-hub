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
"""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

SEED = "--seed" in sys.argv[1:]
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
KINDS = ["loading", "plan", "running", "gate", "finished", "unfinished", "stopped", "closed", "alone", "twelve", "plain", "stale", "answer", "one", "solo", "phone"]
SIDS = {kind: f"{'a' if SEED else 'b'}{n + 1:07x}" for n, kind in enumerate(KINDS)}  # the test's own, so a run never touches what --seed left
TITLES = {"loading": "Pricing page: planning", "plan": "Pricing page redesign", "running": "Checkout flow", "gate": "Onboarding tour",
          "finished": "Settings search", "unfinished": "Export to CSV", "stopped": "Billing emails", "closed": "Team invites",
          "alone": "Fix the footer link", "twelve": "Design system migration", "plain": "Tidy the changelog", "stale": "Pricing page, again",
          "answer": "Empty states", "one": "Search results page", "solo": "Receipts page", "phone": "Invoice list"}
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


def write_orch(sid, team_ids, roles, versions=(), person=None, runs=(), gates=(), missing=()):
    o = hub_orch.Orch(base.STATE / "orch" / sid)
    if o.dir.exists():
        shutil.rmtree(o.dir)
    o.dir.mkdir(parents=True)
    team = [roles[r] for r in dict.fromkeys(team_ids)]
    hub_orch.write_json(o.path("team.json"), {"roles": team, "isolated": ["coder"], "missing": list(missing)})
    hub_orch.write_json(o.path("roles.json"), {r["id"]: {"version": r["version"], "name": r["name"], "steps": [s["id"] for s in r["steps"]]} for r in team})
    hub_orch.write_json(o.path("meta.json"), {"sid": sid, "project": NAME, "repo": str(FOLDER), "folder": str(FOLDER), "created": NOW - 3600, "mode": "",
                                              "brief": None, "ticked": [], "missing": list(missing), "config": str(base.CONFIG), "small_plans": False})
    (o.path("brief.md")).write_text("Redesign the page so a person picks a plan in under a minute.\n")
    hub_orch._key(o.state, make=True)
    hub_orch.write_json(o.path("plan.json"), {"versions": [{"n": n + 1, "at": NOW - 3000 + n * 60, "by": "orchestrator", "plan": p} for n, p in enumerate(versions)]})
    for run in runs:
        o.save_run(run)
    for gate in gates:
        o.save_gate(gate)
    if person:
        hub_orch.sign_person(o, lambda body: body.update(person))
    return o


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


def session_row(sid, title, orch, alive, screen):
    meta = {"id": sid, "project": NAME, "repo": str(FOLDER), "folder": str(FOLDER), "title": title, "kind": "claude", "created": NOW - 3600, **({"orch": True} if orch else {})}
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
    if kind == "loading":
        write_orch(sid, ["designer", "coder", "reviewer"], roles); screen = WORKING
    elif kind in ("plan", "stale"):
        write_orch(sid, ["researcher", "designer", "coder", "reviewer"], roles, [four],
                   missing=[{"role": "designer", "skill": "web-design-guidelines", "how": "Install it, or take it out of the role."}])
    elif kind in ("solo", "phone"):
        write_orch(sid, ["designer", "coder", "reviewer"], roles, [three])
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
    return roles


FOLDER = Path.home() / "projects" / NAME
SCREENS = None

if SEED:
    seed()
    print("--- seeded. Every state, at", CFG["origin"])
    for kind, sid in SIDS.items():
        print(f"{kind:11} {CFG['origin']}/#/s/{sid}")
    print(f"{'home':11} {CFG['origin']}/#/")
    print(f"{'plan sheet':11} {CFG['origin']}/#/s/{SIDS['plan']}/plan")
    print(f"{'new':11} {CFG['origin']}/#/p/{NAME}/new")
    sys.exit(0)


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
        self.buffer, self.n, self.errors, self.requests = data.split(b"\r\n\r\n", 1)[1], 0, [], []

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


ORCH_PARTS = ".or-box, .or-plan, .or-run, .or-rail, .or-tile, .or-ask, .or-kind, .or-start, .or-sheet, .or-map, .turn-ask"
S = SIDS

chrome = profile = None
try:
    seed()
    status, settings = api("GET", "/api/settings")
    if settings.get("values", {}).get("feature_orchestrator") is False:
        api("PUT", "/api/settings", {"feature_orchestrator": True})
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
    check("a plain session's dock says what it always said", c.js("document.querySelector('.chat-log ~ * textarea, .dock textarea, textarea.chat-input, .chat-dock textarea')?.placeholder || [...document.querySelectorAll('textarea')].map(t => t.placeholder).join('|')") in ("Message Claude", "Queue a message") or "Message Claude" in (c.js("[...document.querySelectorAll('textarea')].map(t => t.placeholder).join('|')") or ""))
    line_of = lambda sid: c.js(f"(() => {{ const r = document.querySelector('#side [data-sid=\"{sid}\"]'); return r ? r.textContent : ''; }})()") or ""
    check("the sidebar says the plan waits", "The plan waits for you" in line_of(S["plan"]), line_of(S["plan"]))
    check("the sidebar says which role works", "Coder working" in line_of(S["running"]), line_of(S["running"]))
    check("the sidebar says a role waits", "Designer waits for you" in line_of(S["gate"]), line_of(S["gate"]))
    check("the line never calls a role that didn't finish done", c.js(f"rowLine(session('{S['unfinished']}'))") == "Coder not finished" and " done" not in line_of(S["unfinished"]), [c.js(f"rowLine(session('{S['unfinished']}'))"), line_of(S["unfinished"])])

    # ── The plan, in the conversation ──
    check("the plan shows in the conversation", go(c, f"#/s/{S['plan']}", "document.querySelector('.chat-log .or-plan .or-rows')"))
    rows = c.js("[...document.querySelectorAll('.chat-log .or-row')].map(r => r.querySelector('.or-who').textContent)")
    check("one row for each role, in the plan's order", rows == ["Researcher", "Designer", "Coder", "Reviewer"], rows)
    check("the plan says its shape", c.js("document.querySelector('.chat-log .or-plan .qa-q').textContent") == "Four roles in 3 steps", c.js("document.querySelector('.chat-log .or-plan .qa-q').textContent"))
    check("the overlap is marked under the later row", "may both touch" in (c.js("document.querySelectorAll('.chat-log .or-row')[1].textContent") or ""))
    check("the missing skill is named, with a way to the role", c.js("!![...document.querySelectorAll('.chat-log .or-warn')].find(w => w.textContent.includes('web-design-guidelines') && w.querySelector('a[href=\"#/settings/roles/designer\"]'))"))
    check("each row says where the role waits for you", "Waits for you after “Offer directions”" in (c.js("document.querySelectorAll('.chat-log .or-row')[1].textContent") or ""))
    check("a row says it has its own worktree", "Its own worktree" in (c.js("document.querySelectorAll('.chat-log .or-row')[2].textContent") or ""))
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
    c.key("Escape")
    check("Escape closes the row and the handle has the keys", c.wait("!document.querySelector('.chat-log .or-edit') && document.activeElement?.dataset.key === 'grip:2'"), c.js("document.activeElement?.outerHTML.slice(0,120)"))
    check("the page stayed where it was", c.js("location.hash") == f"#/s/{S['plan']}")
    check("the row reads as changed", "behind a switch" in (c.js("document.querySelectorAll('.chat-log .or-row')[2].textContent") or ""))
    check("the handle names the row and what its keys do", c.js("document.querySelectorAll('.chat-log .or-grip')[2].getAttribute('aria-label')") == "Coder, step 3 of 4. Enter changes it, Space lifts it to move")

    # move it with the keyboard: Space lifts, the arrows move, Space drops; Escape puts it back
    c.js("document.querySelectorAll('.chat-log .or-grip')[3].focus()")
    c.key(" ")
    check("Space lifts the row", c.wait("document.querySelectorAll('.chat-log .or-row')[3].classList.contains('lift')") and "Arrow keys move it" in (c.js("document.getElementById('say').textContent") or ""), c.js("document.getElementById('say').textContent"))
    c.key("ArrowUp")
    check("an arrow moves it, and says where", c.js("[...document.querySelectorAll('.chat-log .or-row')].map(r => r.querySelector('.or-who').textContent)[2]") == "Reviewer" and c.js("document.getElementById('say').textContent") == "Reviewer is now step 3 of 4", c.js("document.getElementById('say').textContent"))
    c.key("Escape")
    check("Escape puts it back, and the page stays", c.js("[...document.querySelectorAll('.chat-log .or-row')].map(r => r.querySelector('.or-who').textContent)[3]") == "Reviewer" and c.js("location.hash") == f"#/s/{S['plan']}" and not c.js("!!document.querySelector('.chat-log .or-row.lift')"))
    c.js("document.querySelectorAll('.chat-log .or-grip')[1].focus()")
    c.key("ArrowDown", modifiers=1)
    check("Alt and an arrow move it without lifting", c.js("[...document.querySelectorAll('.chat-log .or-row')].map(r => r.querySelector('.or-who').textContent)") == ["Researcher", "Coder", "Designer", "Reviewer"], c.js("[...document.querySelectorAll('.chat-log .or-row')].map(r => r.querySelector('.or-who').textContent)"))
    c.key("ArrowUp", modifiers=1)

    # take one out, and put it back
    c.js("document.querySelectorAll('.chat-log .or-grip')[3].click()")
    c.click(".chat-log [data-key='pe-remove:3']")
    check("Remove takes the row out", c.js("document.querySelectorAll('.chat-log .or-row').length") == 3)
    check("it says how to bring it back", "Reviewer taken out of the plan" in (c.js("document.getElementById('toast').textContent") or ""), c.js("document.getElementById('toast').textContent"))
    c.click("#toast [data-key='plan-undo']")
    check("Undo brings it back", c.js("document.querySelectorAll('.chat-log .or-row').length") == 4)

    # approve: what is on screen is what starts
    c.click(".chat-log [data-key='plan-approve']")
    check("Approve and start approves the plan", waited(lambda: orch(S["plan"])["plan"]["state"] == "approved", 10))
    check("what you changed is what was approved", "behind a switch" in orch(S["plan"])["plan"]["rows"][2]["does"], orch(S["plan"])["plan"]["rows"][2])
    check("the conversation says you approved it, once", c.wait("!!document.querySelector('.chat-log .turn.note')?.textContent.includes('You approved the plan at')") and c.js("document.querySelectorAll('.chat-log .or-plan').length") == 0)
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
    c.key("Enter")
    check("your choice reaches the same role", waited(lambda: (orch(S["answer"])["gates"]["answered"] or [{}])[0].get("answer", {}).get("choice") == "B: one page with a checklist", 10), orch(S["answer"])["gates"])
    check("the conversation says what you answered, where you answered it", c.wait("[...document.querySelectorAll('.chat-log .or-said')].some(e => e.textContent.includes('You answered the Designer: B: one page with a checklist'))"), c.js("document.querySelector('.chat-log .or-box')?.innerText"))
    check("the bar opens as you answer", c.js("!!document.querySelector('.chat-log .or-said .or-gatebar.open')"))
    c.js("document.querySelectorAll('.m-answered, .m-open').forEach(e => e.dataset.seen = '1')")
    for _ in range(2):
        c.poll(S["answer"])
    check("a poll never plays the moment again", c.js("document.querySelectorAll('.m-answered:not([data-seen]), .m-open:not([data-seen])').length") == 0)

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
    c.js("[...document.querySelectorAll('.or-tile .crew-open')].find(b => b.textContent === 'Coder').focus()")
    c.key("Enter")
    check("Enter on a tile opens its detail", c.wait("!!document.querySelector('.or-detail .or-trail')"))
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
    c.key("Escape")
    c.wait("!document.querySelector('dialog.or-sheet')")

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
    check("a long name is cut, not spilled", c.js("(() => { const t = [...document.querySelectorAll('.or-tile .crew-open')].find(b => b.textContent.startsWith('Database')); return !t || t.scrollWidth >= t.clientWidth && t.getBoundingClientRect().right <= t.closest('.crew-tile').getBoundingClientRect().right + 1; })()"))
    o = hub_orch.find(base.STATE, S["twelve"])
    r4 = o.run("t04run01"); r4.update(state="ended", end="finished", ended=time.time(), steps=[{"id": s, "at": time.time(), "produced": p} for s, p in C_ALL]); o.save_run(r4)
    o.save_run(run("t05run01", "coder", 6, time.time(), []))
    c.poll(S["twelve"])
    check("a handover plays once", c.wait("document.querySelector('.crew-layer[data-orch]').dataset.passes === '1'", 3), c.js("document.querySelector('.crew-layer[data-orch]').dataset.passes"))
    time.sleep(0.8)
    c.poll(S["twelve"]); c.poll(S["twelve"])
    check("and never on the next poll", c.js("document.querySelector('.crew-layer[data-orch]').dataset.passes") == "1" and not c.js("!!document.querySelector('.or-cube.go') || !!document.querySelector('.m-took')"))

    # ── Every state ──
    go(c, f"#/s/{S['loading']}", "document.querySelector('.chat-log')")
    check("while it plans: three lines that wait, said as busy", c.wait("document.querySelector('.chat-log .or-plan')?.getAttribute('aria-busy') === 'true' && document.querySelectorAll('.chat-log .or-plan .skel').length === 3"))
    go(c, f"#/s/{S['alone']}", "document.querySelector('.chat-log')")
    check("working alone says why, in its own words", c.wait("!!document.querySelector('.chat-log .turn.note')?.textContent.includes('Working alone: this is one small change')"), c.js("document.querySelector('.chat-log .or-box')?.innerText"))
    go(c, f"#/s/{S['unfinished']}", "document.querySelector('.view-seg')")
    c.click(".view-seg button:nth-child(3)")
    check("a role that didn't finish says so, and isn't done", c.wait("!!document.querySelector('.or-tile.s-bad')") and "Nothing is marked done" in (c.js("document.querySelector('.or-tile.s-bad').textContent") or ""), c.js("document.querySelector('.crew-main')?.innerText.slice(0,400)"))
    check("its rail cell says Not finished", "Not finished" in (c.js("document.querySelector('.or-rail li.bad')?.textContent") or ""))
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
    check("no errors on a failed load", not [e for e in f.errors if "evaluate" not in e], f.errors)
    close(f)

    # ── Home: one card for each thing that needs you, answered in place ──
    check("Home shows the plan and the question as cards", go(c, "#/", "document.querySelector('.hm-needs')") and c.wait("!!document.querySelector('.hm-ask[data-sid]')"))
    c.js(f"document.querySelector('[data-key=\"answer:{S['gate']}\"]')?.click()")
    check("a role's question opens as its own card", c.wait(f"!!document.querySelector('.hm-ask[data-sid=\"{S['gate']}\"] .or-ask-body .qa-opt')"))
    check("the card says which role waits", c.js(f"document.querySelector('.hm-ask[data-sid=\"{S['gate']}\"]').getAttribute('aria-label')") == "The Designer waits for you" and "Designer waits for you" in (c.js(f"document.querySelector('.hm-ask[data-sid=\"{S['gate']}\"] .or-kind').textContent") or ""))
    c.click(f".hm-ask[data-sid='{S['gate']}'] .qa-input")
    c.type("C, and keep the hints short.")
    c.key("Enter")
    check("your own words reach the role", waited(lambda: ((orch(S["gate"])["gates"]["answered"] or [{}])[0].get("answer") or {}).get("words") == "C, and keep the hints short.", 10), orch(S["gate"])["gates"])
    check("Home says what you answered", c.wait("!!document.querySelector('.hm-answered')?.textContent.includes('C, and keep the hints short')", 8), c.js("document.querySelector('.hm-needs')?.innerText.slice(0,400)"))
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

    # ── A phone ──
    p = page_of(390, 844, mobile=True)
    check("on a phone the plan is a full sheet", go(p, f"#/s/{S['phone']}/plan", "document.querySelector('dialog.or-sheet[open] .or-rows')"))
    sizes = p.js("[...document.querySelectorAll('dialog.or-sheet .or-grip, dialog.or-sheet .or-acts-foot .btn, dialog.or-sheet .or-add')].map(b => Math.round(Math.min(b.getBoundingClientRect().width, b.getBoundingClientRect().height)))")
    check("every target is 44 px or more", sizes and min(sizes) >= 44, sizes)
    check("Approve sits at the bottom, in reach", p.js("(() => { const f = document.querySelector('dialog.or-sheet .or-acts-foot'); return getComputedStyle(f).position; })()") == "sticky")
    p.tap("dialog.or-sheet .or-grip")
    check("a tap opens the row", p.wait("!!document.querySelector('dialog.or-sheet .or-edit')"))
    check("text fields are 16 px on a phone", p.js("[...document.querySelectorAll('dialog.or-sheet .or-edit .inp, dialog.or-sheet .qa-input')].every(i => getComputedStyle(i).fontSize === '16px')"))
    p.call("Emulation.setDeviceMetricsOverride", width=320, height=640, deviceScaleFactor=2, mobile=True)
    time.sleep(0.4)
    check("no sideways scroll at 320 (plan)", p.js("document.querySelector('dialog.or-sheet .sheet-body').scrollWidth <= document.querySelector('dialog.or-sheet .sheet-body').clientWidth + 1"))
    p.js("document.querySelector('dialog.or-sheet').close()")
    go(p, "#/", "document.querySelector('.hm-needs')")
    check("no sideways scroll at 320 (Home)", p.js("document.documentElement.scrollWidth <= 320 && document.querySelector('#view').scrollWidth <= document.querySelector('#view').clientWidth + 1"))
    go(p, f"#/s/{S['running']}", "document.querySelector('.pane')")
    check("no sideways scroll at 320 (session)", p.js("document.documentElement.scrollWidth <= 320"))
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
    close(r)

    # ── Feature off: no trace, no request ──
    api("PUT", "/api/settings", {"feature_orchestrator": False})
    time.sleep(1.2)
    off = page_of(1440, 900)
    go(off, f"#/s/{S['running']}", "document.querySelector('.pane')")
    off.wait("feature('orchestrator') === false")
    off.requests.clear()
    go(off, f"#/s/{S['plan']}", "document.querySelector('.pane')")
    time.sleep(3)
    go(off, "#/", "document.querySelector('#view')")
    time.sleep(1)
    check("off: nothing of it on a session or Home", off.js(f"document.querySelectorAll({json.dumps(ORCH_PARTS)}).length") == 0, off.js(f"[...document.querySelectorAll({json.dumps(ORCH_PARTS)})].map(e => e.className)"))
    check("off: no request to /api/orch", not [u for u in off.requests if "/api/orch" in u], [u for u in off.requests if "/api/orch" in u])
    check("off: the sidebar has no orchestrator line", "The plan waits for you" not in (off.js(f"document.querySelector('#side [data-sid=\"{S['phone']}\"]')?.textContent") or ""))
    go(off, f"#/p/{NAME}/new", "document.querySelector('.choice')")
    check("off: New session has no choice of how it starts", not off.js("!!document.querySelector('.or-start')"))
    check("off: no console errors", not off.errors, off.errors)
    close(off)
    api("PUT", "/api/settings", {"feature_orchestrator": True})

    check("no console errors anywhere", not c.errors, c.errors)
finally:
    if chrome:
        chrome.terminate()
    if profile:
        shutil.rmtree(profile, ignore_errors=True)
    api("PUT", "/api/settings", {"feature_orchestrator": True})
    for sid in SIDS.values():
        subprocess.run(TMUX + ["kill-session", "-t", f"hub-{sid}"], capture_output=True)
        shutil.rmtree(base.STATE / "orch" / sid, ignore_errors=True)
        (hub.META / f"{sid}.json").unlink(missing_ok=True)
        shutil.rmtree(hub.RECORDS / sid, ignore_errors=True)
    left = remove_project(NAME)
    if left:
        print("left behind:", left)
print(f"--- failures: {failures}")
