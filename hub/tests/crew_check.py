#!/usr/bin/env python3
"""What Claude runs beside itself, end to end (hub_agents.crew, ui/crew.js): the reader over a transcript holding one of
everything (tests/crew_fixture.py), the small counts in /api/state, and in the real page, in headless Chrome:
- the strip in a pane's head (helpers, a workflow's phases, the loop's countdown, the goal) and the sheet it opens;
- the Crew and Map views beside Chat and Terminal, their keys, the detail panel, and the view kept across a reload;
- the timeline of your prompts, and a point that takes you back to that prompt in the chat;
- one pane, two, four, and a phone; the light theme; reduced motion; the sidebar chip;
- and with Settings › Features › Crew off, none of it.

Runs against a second instance (the six HUB_* variables, see tests/instance.py) and starts no Claude: each made-up
session is a tmux pane showing a screen captured from Claude Code (tests/screens) over a made-up transcript. Settings go
to the instance's server and are put back at the end. Everything made is removed.
Run: /usr/bin/python3 tests/crew_check.py <folder-for-screenshots>
"""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, NAME, OWNER, TMUX, WRITE, quiet_alert, remove_project
from instance import PORT as HUB_PORT
import hub_data as hub
import crew_fixture as fx

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-crew.")); OUT.mkdir(parents=True, exist_ok=True)
HERE = Path(__file__).resolve().parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("HUB_CDP_PORT", "9361"))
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
        self.buffer, self.n, self.errors = data.split(b"\r\n\r\n", 1)[1], 0, []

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

    def js(self, expression):
        return self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True, userGesture=True).get("result", {}).get("value")

    def shot(self, name):
        (OUT / f"{name}.png").write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))

    def at(self, selector):
        return waited(lambda: self.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e || !e.offsetParent) return null; e.scrollIntoView({{ block: 'nearest' }}); const r = e.getBoundingClientRect(); return {{x: r.left + r.width / 2, y: r.top + r.height / 2, l: r.left, r: r.right, t: r.top, b: r.bottom}}; }})()"), 10)

    def click(self, selector):
        b = self.at(selector)
        if not b:
            raise AssertionError(f"nothing to click at {selector}")
        for kind in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=kind, x=b["x"], y=b["y"], button="left", buttons=1 if kind == "mousePressed" else 0, clickCount=1)
        time.sleep(0.3)

    def key(self, key, code=None, modifiers=0, kind="both", vk=0):
        vk = vk or {"Escape": 27, "Enter": 13, "ArrowLeft": 37, "ArrowUp": 38, "ArrowRight": 39, "ArrowDown": 40, "F2": 113, "Alt": 18}.get(key, 0)
        params = {"key": key, "code": code or key, "modifiers": modifiers, "windowsVirtualKeyCode": vk}
        if kind in ("both", "down"):
            text = {"Enter": "\r", " ": " "}.get(key, key if len(key) == 1 and not modifiers else "")
            self.call("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown", **({**params, "text": text} if text else params))
        if kind in ("both", "up"):
            self.call("Input.dispatchKeyEvent", type="keyUp", **params)
        time.sleep(0.15)

    def poll(self, times=1):
        for _ in range(times):
            self.js("window.manualPoll = true; tick().finally(() => { window.manualPoll = false; })")
        time.sleep(0.25)

    def settle(self):
        """The page has taken the server's settings, as it does after any change."""
        self.js("loadSettings()")
        time.sleep(0.4)
        self.poll()


def page_of(width, height, mobile, light=False, reduce=False):
    target = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT")))
    c = CDP(target["webSocketDebuggerUrl"])
    c.errors = []
    c.call("Page.enable"); c.call("Runtime.enable"); c.call("Network.enable")
    c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": CFG["login"]})
    c.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=2 if mobile else 1, mobile=mobile)
    if mobile:
        c.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
    features = [{"name": "prefers-color-scheme", "value": "light" if light else "dark"}] + ([{"name": "prefers-reduced-motion", "value": "reduce"}] if reduce else [])
    c.call("Emulation.setEmulatedMedia", features=features)
    c.call("Emulation.setFocusEmulationEnabled", enabled=True)
    c.call("Page.addScriptToEvaluateOnNewDocument", source="if (!sessionStorage.getItem('crew.started')) { sessionStorage.setItem('crew.started', '1'); localStorage.removeItem('crewBy'); localStorage.removeItem('crewOpen'); } localStorage.setItem('deskView', JSON.stringify('chat')); localStorage.setItem('phoneView', JSON.stringify('chat'));"
           + ("localStorage.setItem('theme', JSON.stringify('light'));" if light else ""))
    return c


def errors_of(c):
    """What the page threw, read from the console log the page keeps (CDP events arrive between calls)."""
    c.call("Runtime.evaluate", expression="0")
    return c.errors


def go(c, hash_, ready="document.querySelector('.pane .head-now')"):
    c.call("Page.navigate", url=f"{CFG['origin']}/#/s/{hash_}")
    waited(lambda: c.js("typeof hub !== 'undefined' && hub.ready"), 30)
    return waited(lambda: c.js(f"!!({ready})"), 20)


folder = Path(tempfile.mkdtemp(prefix="crew-check.", dir=f"/private/tmp/claude-{os.getuid()}"))
main_sid = os.urandom(4).hex()
others = [os.urandom(4).hex() for _ in range(3)]
screen = folder / "screen.txt"
screen.write_text((HERE / "screens" / "named-working.txt").read_text())
held_values = api("GET", "/api/settings")[1]["values"]
held = held_values.get("feature_crew", True)
held_theme = held_values.get("theme", "dark")
profile = tempfile.mkdtemp(prefix="crew-chrome.")
chrome = None


def make(sid, title, full):
    meta = {"id": sid, "project": NAME, "repo": str(folder), "folder": str(folder), "title": title, "kind": "claude", "created": time.time() - 1800}
    hub.META.mkdir(parents=True, exist_ok=True)
    (hub.META / f"{sid}.json").write_text(json.dumps(meta))
    record = hub.RECORDS / sid
    if full:
        fx.write(record)
    else:  # a session with one prompt and no helpers: the strip stays away
        record.mkdir(parents=True, exist_ok=True)
        (record / "transcript.jsonl").write_text("".join(json.dumps(l) + "\n" for l in [fx.you(300, f"Tidy the {title.lower()} copy"), fx.claude(290, [fx.text("Done.")])]))
    loop = f"while :; do clear; cat {screen}; sleep 2; done # claude"
    subprocess.run(TMUX + ["-f", str(HERE.parent / "tmux.conf"), "new-session", "-d", "-x", "120", "-y", "40", "-s", f"hub-{sid}", "sh", "-c", loop], check=True)


try:
    status, made = api("POST", "/api/projects", {"name": NAME})
    check("a throwaway project is made for the sessions", made.get("name") == NAME, made)
    quiet_alert(NAME)
    make(main_sid, "Crew check: brief redesign", True)
    for n, sid in enumerate(others):
        make(sid, ["Pricing", "Onboarding", "Changelog"][n], False)

    # ── The reader, through the server ──
    status, crew = api("GET", f"/api/sessions/{main_sid}/crew")
    check("the crew of a session is served", status == 200 and crew.get("alive") is True, (status, str(crew)[:200]))
    kinds = [p["kind"] for p in crew.get("prompts", [])]
    check("every kind of prompt is told apart, in order", kinds == ["prompt", "prompt", "answer", "command", "interrupt", "prompt", "compact", "peer", "command", "auto", "shell", "prompt"], kinds)
    check("a prompt with a picture says so, and a command keeps its name", crew["prompts"][1].get("picture") and crew["prompts"][3]["cmd"] == "/goal" and crew["prompts"][8]["cmd"] == "/loop", crew["prompts"][1:4])
    helpers = {(x["kind"], x.get("title")): x for x in crew["helpers"]}
    check("each helper is read with its kind and state",
          {(k, x["status"]) for (k, _), x in helpers.items()} >= {("agent", "done"), ("agent", "running"), ("workflow", "running"), ("command", "running"), ("command", "done"), ("command", "failed"), ("monitor", "running"), ("timer", "running")},
          sorted((k, x["status"]) for (k, _), x in helpers.items()))
    flow = helpers.get(("workflow", "review-changes"), {})
    check("a workflow has its phases and its agents, labelled and in their phase", flow.get("phases") == ["Review", "Verify"] and [(a["label"], a["phase"], a["status"]) for a in flow.get("agents", [])]
          == [("bugs", "Review", "done"), ("layout", "Review", "running"), ("access", "Review", "running")], (flow.get("phases"), flow.get("agents")))
    check("each helper hangs off the prompt that started it", helpers[("workflow", "review-changes")]["prompt"] == 6 and helpers[("agent", "Find every place Brief renders")]["prompt"] == 1
          and helpers[("agent", "Rewrite the empty state")]["prompt"] == 12)
    timer = next(x for x in crew["helpers"] if x["kind"] == "timer")
    check("a timer reads as people say it, with what it runs and when next", timer["title"] == "Every Monday at 09:00" and timer["runs"].startswith("Summarise") and timer["next"] > time.time(), timer)
    check("the loop has its count, its reason and a next wake-up ahead", crew["loop"]["count"] == 2 and crew["loop"]["next"] > time.time() and "CI" in crew["loop"]["reason"], crew["loop"])
    check("the goal and its checks are read", crew["goal"]["text"] == fx.GOAL and crew["goal"]["checks"] == 2 and "2 tests" in crew["goal"]["last"], crew["goal"])
    # What a point's detail tells (the phone's story sheet, the page's detail): optional fields an older app ignores
    first, answer = crew["prompts"][0], crew["prompts"][2]
    check("a prompt carries its turn: when its last reply came, the model that answered, its last words, its steps",
          first.get("end", 0) > first["at"] and first.get("ran") == "Opus 5.5" and first.get("reply") == "I'll look around first." and first.get("trace") == "ar", first)
    check("a prompt's steps stay one short string, the newest 60", all(isinstance(p.get("trace", ""), str) and len(p.get("trace", "")) <= 60 for p in crew["prompts"]), [p.get("trace") for p in crew["prompts"]])
    check("an answer carries Claude's question and when it was asked", answer.get("question") == "Keep the playbook tab?" and 0 < answer.get("asked_at", 0) < answer["at"], answer)
    busy = helpers[("agent", "Rewrite the empty state")]
    check("a subagent counts what it did by kind, over every call", busy.get("counts") == {"read": 1, "edit": 1, "search": 1, "run": 1}, busy.get("counts"))
    check("and names the files it changed, with lines added and removed", busy.get("files") == [{"path": "/example/ui/brief.js", "added": 2, "removed": 1}] and busy.get("files_more") == 0, (busy.get("files"), busy.get("files_more")))
    check("a subagent says the model it ran, with its version", busy.get("ran") == "Sonnet 5.5" and helpers[("agent", "Find every place Brief renders")].get("ran") == "Sonnet 5.5", busy.get("ran"))
    check("a background command keeps the command it ran", helpers[("command", "Run the Brief checks")].get("command") == "python3 tests/brief_check.py", helpers[("command", "Run the Brief checks")])
    check("the lead lists each model it ran in turn", [m["ran"] for m in crew["lead"].get("models", [])] == ["Opus 5.5"] and crew["lead"].get("ran") == "Opus 5.5", crew["lead"].get("models"))
    status, other = api("GET", f"/api/sessions/{others[0]}/crew")
    check("a session that worked alone has prompts and no helpers", status == 200 and len(other["prompts"]) == 1 and not other["helpers"] and not (other["loop"] or {}).get("count"), other)
    for bad in ("../etc", "nope-not-a-session"):
        status, said = api("GET", f"/api/sessions/{bad}/crew")
        check(f"an unknown session ({bad}) is refused", status in (400, 404, 409), status)
    def counted():  # the state is built in the background: wait for the round that sees the pane
        mine = next((s for s in api("GET", "/api/state")[1]["sessions"] if s["id"] == main_sid), {})
        return mine.get("agents") if mine.get("alive") and (mine.get("agents") or {}).get("busy") else None
    agents = waited(counted, 20) or {}
    check("the state carries the counts the strip needs", agents.get("busy", {}).get("workflow") == 1 and agents.get("loop", {}).get("count") == 2 and agents.get("flow", {}).get("title") == "review-changes" and agents.get("goal"), agents)
    check("and stays small (under 2.5 KB a session)", len(json.dumps(agents)) < 2500, len(json.dumps(agents)))

    chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def chrome_up():
        try:
            return urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version").status == 200
        except OSError:
            return False
    waited(chrome_up, 20)

    # ── One pane, at a desk ──
    c = page_of(1440, 900, False)
    check("the session opens", go(c, main_sid, "document.querySelector('.pane .crew-strip')"))
    strip = c.js("(() => { const s = document.querySelector('.pane .head-now .crew-strip'); return s && { label: s.getAttribute('aria-label') || s.title, loop: !!s.querySelector('.crew-chip.loop .crew-ring'), goal: !!s.querySelector('.crew-chip.goal'), count: (s.querySelector('.crew-count b') || {}).textContent, fail: (s.querySelector('.crew-chip.fail b') || {}).textContent, trouble: s.classList.contains('trouble') }; })()")
    check("the strip in the head shows helpers, the loop and the goal", strip and strip["loop"] and strip["goal"], strip)
    check("the strip has a name that says it all", strip and "loop" in strip["label"].lower() and "workflow" in strip["label"].lower() and "failed" in strip["label"], strip)
    check("a failed command has its own count and mark in the strip, which stays calm (rose is for the session to say)", strip and not strip["trouble"] and strip["fail"] == "1", strip)
    check("the strip's count leaves the waiting timer out (one working agent, the workflow, a command, a monitor)", strip and strip["count"] == "4", strip)
    c.shot("desk-1-strip")
    c.click(".pane .crew-strip")
    sheet = waited(lambda: c.js("(() => { const s = document.querySelector('.crew-sheet'); return s && { role: s.getAttribute('role'), label: s.getAttribute('aria-label'), heads: [...s.querySelectorAll('h3')].map((h) => h.textContent), points: s.querySelectorAll('.crew-line').length, focus: s.contains(document.activeElement) }; })()"), 5)
    check("the strip opens a sheet: working now, on repeat, your prompts, done", sheet and sheet["role"] == "dialog" and len(sheet["heads"]) >= 3 and sheet["focus"], sheet)
    nums = c.js("(() => { const s = document.querySelector('.crew-sheet'); const h = [...s.querySelectorAll('h3')].find((x) => /working/i.test(x.textContent)); const rep = [...s.querySelectorAll('h3')].find((x) => x.textContent === 'On repeat'); return { working: h && h.textContent, timer: !!rep && [...rep.parentNode.querySelectorAll('.crew-line')].some((l) => l.textContent.includes('Monday')) }; })()")
    check("the sheet's count is the strip's, and the timer is on repeat", nums.get("working") == "Working now · 4 · 1 failed" and nums["timer"], nums)
    c.js("document.querySelector('.crew-sheet .crew-line[data-id]').focus()")
    time.sleep(6)  # two rounds of the feed: the sheet must keep the focus where it was
    kept = c.js("!!(document.activeElement && document.activeElement.closest('.crew-sheet') && document.activeElement.dataset.id)")
    check("the sheet keeps the keys' place across its updates", kept)
    c.shot("desk-2-sheet")
    c.key("Escape")
    check("Escape closes the sheet and puts focus back on the strip", waited(lambda: c.js("!document.querySelector('.crew-sheet') && document.activeElement && document.activeElement.classList.contains('crew-strip')"), 3))

    tabs = c.js("[...document.querySelectorAll('.pane .view-seg [role=tab]')].map((t) => t.dataset.word)")
    check("one Crew tab sits beside Chat and Terminal", tabs == ["Chat", "Terminal", "Crew"], tabs)
    c.click(".pane .view-seg .crew-tab")
    layer = waited(lambda: c.js("(() => { const l = document.querySelector('.pane .crew-layer:not([hidden])'); if (!l) return null; return { size: l.dataset.size, role: l.getAttribute('role'), lead: !!l.querySelector('.crew-tile.lead'), loop: !!l.querySelector('.crew-tile.loop, .crew-dial'), goal: !!l.querySelector('.crew-tile.goal'), flow: l.querySelectorAll('.crew-flow').length, phaseBar: l.querySelectorAll('.crew-phase-bar li').length, tiles: l.querySelectorAll('.crew-tile').length, points: l.querySelectorAll('.crew-point').length, selected: document.querySelector('.pane .view-seg [aria-selected=true]').dataset.word, working: [...l.querySelectorAll('.crew-sec h3')].map((h) => h.textContent)[0] }; })()"), 6)
    check("the Crew view: a lead tile, the loop, the goal, the workflow with its phase bar", layer and layer["lead"] and layer["loop"] and layer["goal"] and layer["flow"] >= 1 and layer["phaseBar"] == 2 and layer["selected"] == "Crew", layer)
    check("it is a tab panel at the large size on a whole screen", layer and layer["role"] == "tabpanel" and layer["size"] in ("xl", "l"), layer)
    check("the timeline holds a point for each prompt", layer and layer["points"] >= 11, layer)
    check("Crew counts as the strip does", layer and layer.get("working") == "Working now · 4", layer)
    heads = c.js("[...document.querySelectorAll('.pane .crew-layer:not([hidden]) .crew-sec h3')].map((e) => e.textContent).join(' | ')")
    check("helpers that ended say Finished, never Done (Done is the person's mark)", "Done" not in heads and "Running" not in heads, heads)
    c.js("document.querySelector('.pane .crew-point.k-prompt').focus()")
    tip = c.js("(() => { const t = document.querySelector('.pane .crew-tip'); if (!t || t.hidden) return null; const r = t.getBoundingClientRect(), track = document.querySelector('.pane .crew-rail-track').getBoundingClientRect(); return { below: r.top >= track.bottom - 4, h: r.height, text: t.textContent.slice(0, 40) }; })()")
    check("a focused point shows its prompt's card, whole, below the line", tip and tip["below"] and tip["h"] > 20, tip)
    c.shot("desk-3-crew")
    kinds_drawn = c.js("[...new Set([...document.querySelectorAll('.pane .crew-point')].map((p) => [...p.classList].find((k) => k.startsWith('k-'))))]")
    check("the points are drawn by kind", {"k-prompt", "k-command", "k-answer", "k-interrupt"} <= set(kinds_drawn or []), kinds_drawn)
    names = c.js("[...document.querySelectorAll('.pane .crew-layer button')].filter((b) => !(b.getAttribute('aria-label') || b.textContent.trim())).length")
    check("every point, tile and button in the view has a name", names == 0, names)
    c.click(".pane .crew-tile.s-running .crew-open")
    detail = waited(lambda: c.js("(() => { const d = document.querySelector('.pane .crew-layer.with-detail .crew-detail'); return d && d.offsetWidth > 200 && d.textContent.slice(0, 120); })()"), 4)
    check("a tile opens its detail beside the tiles", bool(detail), detail)
    check("the picked tile keeps the keys", c.js("!!(document.activeElement && document.activeElement.classList.contains('crew-open') && document.activeElement.getAttribute('aria-expanded') === 'true')"))
    cramped = c.js("[...document.querySelectorAll('.pane .crew-grid.top .crew-tile')].filter((t) => t.scrollWidth > t.clientWidth + 2).length")
    check("with the detail open, the top tiles still fit", cramped == 0, cramped)
    c.shot("desk-4-detail")
    c.key("Escape")
    check("Escape closes the detail", waited(lambda: c.js("!document.querySelector('.pane .crew-layer.with-detail')"), 3))
    c.click(".pane .crew-open[data-id='ag2']")
    story = waited(lambda: c.js("(() => { const d = document.querySelector('.pane .crew-detail'); return d && { heads: [...d.querySelectorAll('.crew-block h4')].map((x) => x.textContent), pill: (d.querySelector('.crew-pill') || {}).textContent, facts: (d.querySelector('.crew-facts') || {}).textContent, files: [...d.querySelectorAll('.crew-files li')].map((x) => x.textContent) }; })()"), 4) or {}
    check("a helper's detail reads as a story: asked to, what it did, the files it changed, now", story.get("heads", [])[:3] == ["Asked to", "What it did", "Files it changed"] and "Now" in story.get("heads", []), story)
    check("with its state, since when it works and the model it ran on", story.get("pill") == "Working" and (story.get("facts") or "").startswith("Since ") and "Ran on Sonnet 5.5" in (story.get("facts") or ""), story)
    check("and each file by its last two parts, with lines added and removed", story.get("files") == ["ui/brief.js+2−1"], story.get("files"))
    c.shot("desk-4b-helper-detail")
    c.key("Escape")
    waited(lambda: c.js("!document.querySelector('.pane .crew-layer.with-detail')"), 3)

    c.click(".pane .crew-modes [data-key='mode-map']")
    check("Tiles | Map inside the Crew tab switches to the map", waited(lambda: c.js("document.querySelector('.pane .view-seg [aria-selected=true]').dataset.word === 'Crew' && !!document.querySelector('.pane .crew-map')"), 4))
    m = c.js("(() => { const m = document.querySelector('.pane .crew-map'); return { rows: m.querySelectorAll('.map-row').length, flow: m.querySelectorAll('.map-flow .map-phase').length, wires: m.querySelectorAll('.map-wires path').length, lead: !!m.querySelector('.map-lead') }; })()")
    check("the Map: your prompts down the left, what each started beside them, the workflow's phases", m["rows"] >= 3 and m["flow"] == 2 and m["lead"], m)
    check("on a whole screen the map draws its wires", m["wires"] >= 3, m)
    c.shot("desk-5-map")
    c.js("document.querySelector('.pane .view-seg [aria-selected=true]').focus()")
    c.key("ArrowRight")
    check("→ from Crew wraps round to Chat", waited(lambda: c.js("document.querySelector('.pane .view-seg [aria-selected=true]').dataset.word === 'Chat' && !document.querySelector('.pane .crew-layer:not([hidden])')"), 4))
    c.key("ArrowLeft")
    check("← back to Crew opens it as it was left: the map", waited(lambda: c.js("!!document.querySelector('.pane .crew-layer:not([hidden]) .crew-map')"), 4))
    c.js("document.querySelector('.pane .crew-map .map-prompt').focus()")
    c.key("Escape")
    check("Esc in the crew goes back to the conversation, not up a page", waited(lambda: c.js("location.hash.includes('/s/') && !document.querySelector('.pane .crew-layer:not([hidden])') && document.activeElement && document.activeElement.getAttribute('role') === 'tab'"), 4))

    # back to a prompt
    c.click(".pane .view-seg .crew-tab")
    c.click(".pane .crew-modes [data-key='mode-crew']")
    waited(lambda: c.js("!!document.querySelector('.pane .crew-layer:not([hidden]) .crew-point')"), 4)
    target = c.js("(() => { const p = [...document.querySelectorAll('.pane .crew-point.k-prompt')].find((b) => (b.getAttribute('aria-label') || '').includes('review workflow')); if (!p) return null; p.click(); return p.getAttribute('aria-label'); })()")
    check("a point names its prompt", bool(target), target)
    found = waited(lambda: c.js("(() => { const t = document.querySelector('.pane .turn.crew-found'); return t && !document.querySelector('.pane .crew-layer:not([hidden])') && t.textContent.slice(0, 80); })()"), 8)
    check("clicking it shows that prompt in the chat, marked", bool(found) and "review workflow" in (found or ""), found)
    check("and the Chat tab is chosen", c.js("document.querySelector('.pane .view-seg [aria-selected=true]').dataset.word") == "Chat")
    check("a button offers the way back to the crew", c.js("!!document.querySelector('.pane .crew-back')"))
    c.shot("desk-6-jump")
    c.click(".pane .crew-back")
    check("and takes you back to it", waited(lambda: c.js("!!document.querySelector('.pane .crew-layer:not([hidden]) .crew-board') && !document.querySelector('.pane .crew-back')"), 4))

    c.click(".pane .crew-modes [data-key='mode-map']")
    waited(lambda: c.js("!!document.querySelector('.pane .crew-map')"), 4)
    c.call("Page.reload")
    check("the view chosen is kept across a reload", waited(lambda: c.js("!!document.querySelector('.pane .crew-layer:not([hidden]) .crew-map')"), 15))
    side = waited(lambda: c.js(f"(() => {{ const chip = document.querySelector('#side [data-crew=\"{main_sid}\"].crew-fold'); return chip && {{ loop: !!chip.querySelector('.crew-fold-loop'), word: chip.querySelector('.crew-word').textContent }}; }})()"), 8)
    check("the sidebar row shows the loop's countdown and names what runs", side and side["loop"] and "loop" in side["word"] and "workflow" in side["word"], side)
    check("the page threw nothing at a desk", not errors_of(c), c.errors[:3])
    c.call("Page.close") if False else None

    # ── Two and four panes ──
    c2 = page_of(1440, 900, False)
    go(c2, f"{main_sid},{others[0]}", "document.querySelectorAll('.pane .head-now').length === 2")
    two = c2.js("[...document.querySelectorAll('.pane')].map((p) => !!p.querySelector('.head-now .crew-strip'))")
    check("in two panes the strip is on the busy session only", two == [True, False], two)
    c2.click(".pane .view-seg .crew-tab")
    size = waited(lambda: c2.js("(document.querySelector('.pane .crew-layer:not([hidden])') || {}).dataset?.size"), 5)
    check("a half pane gets the middle size", size in ("l", "m"), size)
    c2.shot("two-1-crew")
    go(c2, ",".join([main_sid] + others), "document.querySelectorAll('.pane .head-now').length === 4")
    time.sleep(1)
    four = c2.js("(() => { const p = document.querySelector('.pane .crew-strip'); return p && { w: p.getBoundingClientRect().width, word: [...p.querySelectorAll('.crew-word')].some((w) => getComputedStyle(w).display !== 'none'), pane: p.closest('.pane').clientWidth }; })()")
    check("in four panes the strip is still there, short", four and four["w"] < 160 and not four["word"], four)
    c2.shot("four-1-strip")
    c2.click(".pane .crew-strip")
    inside = waited(lambda: c2.js("(() => { const s = document.querySelector('.crew-sheet'); if (!s) return null; const r = s.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight && r.top >= 0; })()"), 4)
    check("its sheet opens inside the window", inside)
    c2.shot("four-2-sheet")
    c2.key("Escape")
    c2.click(".pane .crew-strip"); c2.click(".crew-sheet [data-key='map']")
    small = waited(lambda: c2.js("(() => { const l = document.querySelector('.pane .crew-layer:not([hidden])'); return l && { size: l.dataset.size, wired: getComputedStyle(l.querySelector('.crew-map')).getPropertyValue('--wired').trim(), over: l.querySelector('.crew-main').scrollWidth - l.querySelector('.crew-main').clientWidth }; })()"), 5)
    check("a quarter pane's map is a list without wires, and nothing spills sideways", small and small["size"] in ("s", "m") and small["wired"] == "0" and small["over"] <= 2, small)
    c2.shot("four-3-map")
    check("the page threw nothing in a split", not errors_of(c2), c2.errors[:3])

    # ── A phone ──
    p = page_of(390, 844, True)
    go(p, main_sid, "document.querySelector('.crew-strip')")
    p.shot("phone-1-strip")
    slim = p.js("(() => { const s = document.querySelector('#top .crew-strip'), t = document.querySelector('#top .top-title, #top h1, #top .top-name'); return s && { shown: [...s.children].filter((e) => e.offsetParent).map((e) => e.className), w: Math.round(s.getBoundingClientRect().width), trouble: s.classList.contains('trouble'), title: t ? Math.round(t.getBoundingClientRect().width) : null }; })()")
    check("on a phone the pill is the count alone, calm (a failure is in its sheet), and the title keeps half the bar", slim and slim["shown"] == ["crew-count"] and slim["w"] <= 110 and not slim["trouble"] and slim["title"] * 2 >= 390, slim)
    p.tap(".crew-strip") if hasattr(p, "tap") else p.click(".crew-strip")
    bottom = waited(lambda: p.js("(() => { const s = document.querySelector('.crew-sheet'); return s && s.classList.contains('bottom') && Math.round(s.getBoundingClientRect().bottom) === innerHeight; })()"), 4)
    check("on a phone the sheet comes up from the bottom", bottom)
    small_hits = p.js("[...document.querySelectorAll('.crew-sheet button')].filter((b) => b.offsetParent && b.getBoundingClientRect().height < 40).map((b) => b.textContent.trim().slice(0, 20))")
    check("its buttons are big enough to tap", not small_hits, small_hits)
    p.shot("phone-2-sheet")
    p.click(".crew-sheet [data-key='crew']")
    phone_layer = waited(lambda: p.js("(() => { const l = document.querySelector('.crew-layer:not([hidden])'); return l && { size: l.dataset.size, over: document.documentElement.scrollWidth - innerWidth }; })()"), 5)
    check("the Crew view opens from the sheet, small, and nothing spills sideways", phone_layer and phone_layer["size"] == "s" and phone_layer["over"] <= 0, phone_layer)
    p.shot("phone-3-crew")
    check("the page threw nothing on a phone", not errors_of(p), p.errors[:3])

    # ── Light, and reduced motion ──
    api("PUT", "/api/settings", {"theme": "light"})
    l = page_of(1440, 900, False, light=True, reduce=True)
    go(l, main_sid, "document.querySelector('.pane .crew-strip')")
    check("the light theme is on for these shots", waited(lambda: l.js("document.documentElement.dataset.theme === 'light'"), 5), l.js("document.documentElement.dataset.theme"))
    l.click(".pane .view-seg .crew-tab")
    waited(lambda: l.js("!!document.querySelector('.pane .crew-layer:not([hidden]) .crew-tile')"), 5)
    still = l.js("(() => { const els = [document.querySelector('.crew-layer'), document.querySelector('.crew-bar.running')].filter(Boolean); return els.map((e) => getComputedStyle(e).animationName); })()")
    check("with reduced motion nothing in the view moves", still and all(n == "none" for n in still), still)
    l.shot("light-1-crew")
    l.click(".pane .crew-modes [data-key='mode-map']")
    time.sleep(0.6)
    l.shot("light-2-map")

    # ── Switched off ──
    api("PUT", "/api/settings", {"theme": held_theme})
    status, said = api("PUT", "/api/settings", {"feature_crew": False})
    check("the switch is in Settings", status == 200, said)
    off = page_of(1440, 900, False)
    go(off, main_sid)
    time.sleep(1.5)
    gone_ = off.js("({ strip: !!document.querySelector('.crew-strip'), tab: !!document.querySelector('.view-seg .crew-tab'), tabs: document.querySelectorAll('.view-seg [role=tab]').length })")
    check("switched off: no strip, no Crew tab, Chat and Terminal as before", gone_ == {"strip": False, "tab": False, "tabs": 2}, gone_)
finally:
    api("PUT", "/api/settings", {"feature_crew": held, "theme": held_theme})
    try:
        remove_project(NAME)
    except Exception as e:  # noqa: BLE001 — cleanup goes on
        print("could not remove the throwaway project:", e)
    for sid in [main_sid] + others:
        subprocess.run(TMUX + ["kill-session", "-t", f"hub-{sid}"], capture_output=True)
        (hub.META / f"{sid}.json").unlink(missing_ok=True)
        shutil.rmtree(hub.RECORDS / sid, ignore_errors=True)
    shutil.rmtree(folder, ignore_errors=True)
    if chrome:
        chrome.terminate()
        chrome.wait()
    shutil.rmtree(profile, ignore_errors=True)

print(f"\n{'All passed' if not failures else f'{failures} failed'}  (screenshots: {OUT})")
sys.exit(1 if failures else 0)
