#!/usr/bin/env python3
"""The pages' polish (round 4, feat/polish-pages), in headless Chrome at a desk and on a phone.

A throwaway project, hub-test-throwaway-<n>, with four plain terminals and two dream questions in its store; what the
terminals are doing is laid over /api/state in the page, so no Claude runs.
- A project's first tab is its Overview: what needs you (its asking session and its dream questions), then the prompt,
  then what runs. With nothing running there is one quiet line, never an empty panel.
- A dream question reads the same everywhere: Home's row (the question, then the project and "Dream question"), the
  Overview's, the Dreams page's and the Dream Catcher's, which groups them by project and lists its last runs.
- The sidebar folds subagents and two or more idle terminals; the card for a session that needs you names its project.
- Settings has a Terminal section; the leave-the-terminal key is under Keyboard; the custom accent is a quiet square.
- One date format: under a day relative, then "21 Nov"; a dream's file stem as "21 Nov, 2nd".
- The head of a project's pages is the same box on every tab. Memory opens as lessons by kind: what the store says as text,
  each opening to how it is known and its file; a line written meanwhile moves nothing; rules go to their own editor.
- A phone: Memory's files are one 44px picker in named groups, and the prompt's Start is 44px tall.

Runs against a second instance (the six HUB_* variables, see tests/instance.py).
Run: /usr/bin/python3 tests/pages_check.py <folder-for-screenshots>
"""
import base64, http.client, json, os, re, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, NAME, WRITE, hub, launchd_jobs, quiet_alert, remove_project, sweep
from instance import PORT as HUB_PORT

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-pages.")); OUT.mkdir(parents=True, exist_ok=True)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("HUB_CDP_PORT", "9343"))
failures = 0
CTRL, SHIFT, META = 2, 8, 4
Q1 = "The deploy script still names the old bucket. Should it move to the new one?"
Q2 = "Two notes disagree on when the backup runs. Which is right?"


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:400]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1


def api(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", HUB_PORT, timeout=60)
    c.request(method, path, json.dumps(body) if body is not None else None, WRITE)
    return json.loads(c.getresponse().read() or b"{}")


def waited(test, seconds=20):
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
                self.errors.append(message["params"]["exceptionDetails"].get("text", "") + " " + str(message["params"]["exceptionDetails"].get("exception", {}).get("description", ""))[:200])

    def js(self, expression):
        return self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True).get("result", {}).get("value")

    def shot(self, name):
        (OUT / f"{name}.png").write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))

    def press(self, key, code=None, mods=0, text=None):
        """One key, down and up, as a keyboard sends it: a printable key carries its text, so a key nobody caught types."""
        vk = {"Enter": 13, "Escape": 27, "ArrowLeft": 37, "ArrowUp": 38, "ArrowRight": 39, "ArrowDown": 40, "`": 192, "/": 191}.get(key) or (ord(code[-1]) if code and code[:-1] in ("Key", "Digit") else ord(key.upper()[0]))
        code = code or (f"Key{key.upper()}" if len(key) == 1 and key.isalpha() else key)
        down = dict(type="keyDown", key=key, code=code, modifiers=mods, windowsVirtualKeyCode=vk)
        if text is None and len(key) == 1 and not mods & (CTRL | META):
            text = key
        if text:
            down["text"] = text
        self.call("Input.dispatchKeyEvent", **down)
        self.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=code, modifiers=mods, windowsVirtualKeyCode=vk)
        time.sleep(0.12)

    def prefix(self, *keys):
        """⌃` and then each key: a key is a name, or (name, code, modifiers)."""
        self.press("`", "Backquote", CTRL)
        for k in keys:
            if isinstance(k, tuple):
                self.press(*k)
            else:
                self.press(k)
        time.sleep(0.6)

    def mouse(self, kind, x, y, clicks=1):
        self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", buttons=1 if kind == "mousePressed" else 0, clickCount=clicks, pointerType="mouse")

    def box(self, selector):
        return self.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return null; const r = e.getBoundingClientRect(); return {{x: r.left, y: r.top, w: r.width, h: r.height}}; }})()")

    def hash(self):
        return self.js("decodeURIComponent(location.hash)")

    def focused(self):
        """The session whose terminal has the keyboard, or None."""
        return self.js("(() => { const e = document.activeElement; return e && e.closest('.xterm') ? e.closest('.pane').dataset.sid : null; })()")

    def open(self, route, panes=1):
        """A page loaded afresh at a route, once it shows that many panes, with the made-up states laid over again."""
        self.js(f"location.hash = {json.dumps(route)}; window.oldPage = true")
        self.call("Page.reload")
        shown = waited(lambda: self.js(f"!window.oldPage && document.querySelectorAll('.pane').length >= {panes} && !!document.querySelector('#side .side-group')"), 30)
        self.fake()
        time.sleep(1)
        return shown

    def fake(self, extra=None):
        """What each session is doing, laid over every /api/state this page reads (window.fakeState: id → fields)."""
        if extra is not None:
            self.js(f"window.fakeState = {json.dumps(extra)}")
        self.js("""(() => {
          if (window.fakeOn) return;
          window.fakeOn = true;
          window.EventSource = undefined; if (push.source) push.source.close(); push.source = null; push.base = null;  // the live stream would bring the real state past this overlay
          window.fakeState = window.fakeState || JSON.parse(localStorage.getItem('fakeState') || '{}');
          const real = window.fetch;
          window.fetch = async (url, options) => {
            const answer = await real(url, options);
            if (!String(url).includes('/api/state')) return answer;
            const data = await answer.json(), f = window.fakeState || {};
            data.sessions = data.sessions.map((s) => f[s.id] ? { ...s, ...f[s.id] } : s).concat(f.extra || []);
            return new Response(JSON.stringify(data), { status: 200, headers: { 'Content-Type': 'application/json' } });
          };
        })()""")
        self.js("localStorage.setItem('fakeState', JSON.stringify(window.fakeState)); tick()")
        time.sleep(0.6)



sweep()
launchd_before = launchd_jobs()
profile = tempfile.mkdtemp(prefix="hub-chrome.")
chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ids = []
try:
    made = api("POST", "/api/projects", {"name": NAME})
    check("a throwaway project is created", made.get("name") == NAME, made)
    quiet_alert(NAME)
    now = time.time()
    dreams = hub.store_of(NAME) / "dreams"
    dreams.mkdir(parents=True, exist_ok=True)
    (dreams / "needs.json").write_text(json.dumps({"needs": [
        {"text": f"{Q1} · evidence: deploy.sh:12", "from": "2026-11-20-proposal.md", "last": "2026-11-20-proposal.md", "said": 1, "at": int(now - 7200), "who": "agent", "repo": NAME, "change": "Point it at the new bucket", "why": None, "state": "open"},
        {"text": Q2, "from": "2026-11-20-proposal.md", "last": "2026-11-20-proposal.md", "said": 1, "at": int(now - 3600), "who": "you", "repo": None, "change": None, "why": "Only you know", "state": "open"}]}))
    state = api("GET", "/api/state")
    mine = next(p for p in state["projects"] if p["name"] == NAME)
    check("the state carries a project's first dream questions, as sentences", mine["needs"] == 2 and [a["text"] for a in mine["asks"]] == [Q1, Q2], mine.get("asks"))
    check("the Dream Catcher's page lists its last runs", isinstance(api("GET", "/api/catcher").get("recent"), list))
    for letter in "ABCD":
        sid = api("POST", "/api/sessions", {"project": NAME, "tasks": [], "isolate": False, "kind": "shell"})["ids"][0]
        api("POST", f"/api/sessions/{sid}/rename", {"title": f"Pane {letter}"})
        ids.append(sid)
    A, B, C, D = ids
    for _ in range(40):
        try:
            page = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json")) if t["type"] == "page")
            break
        except (OSError, StopIteration):
            time.sleep(0.25)
    c = CDP(page["webSocketDebuggerUrl"])
    c.call("Page.enable"); c.call("Runtime.enable"); c.call("Network.enable")
    c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": CFG["login"]})
    c.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    c.call("Page.navigate", url=CFG["origin"] + "/#/")
    time.sleep(3)
    c.js("localStorage.clear()")
    crew = {"running": 1, "total": 2, "doing": ["Read the docs"], "list": [{"id": "t2", "what": "Read the docs", "type": "Explore", "state": "running"}, {"id": "t1", "what": "Check the tests", "type": "Explore", "state": "done"}]}
    STATES = {A: {"kind": "claude", "state": "needs", "asking": "Which port should the preview use?"},
              B: {"kind": "claude", "state": "working", "activity": {"tool": "Edit", "target": "login.py", "since": now - 30}, "agents": crew},
              C: {"created": now - 7200}, D: {"created": now - 7200}}  # two terminals nobody has touched for two hours
    disp = NAME

    # ── a project's Overview ──
    c.js("window.fakeState = " + json.dumps(STATES))
    c.open(f"#/p/{NAME}", 0)
    c.fake(STATES)
    waited(lambda: c.js("!!document.querySelector('.needs-here')"), 10)
    c.js(f"location.hash = '#/p/{NAME}/map'"); time.sleep(1.2)
    check("a project you already have has a Code map tab, where the map can be turned on", c.js("document.querySelector('#top .ptab.on').dataset.key") == "tab:map" and c.js("!!document.querySelector('[data-key=map-on]') || !!document.querySelector('.map-start .field-note')"))
    c.js("""(() => { const nodes = [...Array(30)].map((_, i) => ({ id: `d${i}`, label: `file_number_${i}.py`, file: `a/file_number_${i}.py`, line: 0, n: i, group: `g${i % 7}` }));
      window.said = []; const box = document.createElement('div'); box.id = 'g-test'; box.style.cssText = 'position:fixed;inset:60px;z-index:99;background:#000'; document.body.append(box);
      window.drawn_ = dotGraph({ nodes, links: nodes.slice(1, 22).map((d, i) => ({ a: d.id, b: i % 3 ? 'd0' : 'd1', n: 1 })).filter((l) => l.a !== l.b), label: 'test', pick: (d, open) => window.said.push([d && d.id, open]) }); box.append(window.drawn_.face); window.drawn_.fit(); })()""")
    time.sleep(0.5)
    boxes = c.js("[...document.querySelectorAll('#g-test .g-dot.named text')].map(t => { const r = t.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })")
    over = [(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:] if min(a[2], b[2]) - max(a[0], b[0]) > 1 and min(a[3], b[3]) - max(a[1], b[1]) > 4]
    check("the graph's names don't cover each other, and every dot is in sight", len(boxes) > 8 and not over and c.js("(() => { const f = document.querySelector('#g-test svg').getBoundingClientRect(); return [...document.querySelectorAll('#g-test .g-face')].every(x => { const r = x.getBoundingClientRect(); return r.left >= f.left && r.right <= f.right && r.top >= f.top && r.bottom <= f.bottom; }); })()"), (len(boxes), over[:2]))
    c.js("""(() => { const g = document.querySelector('#g-test .g-dot'), key = () => g.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); key(); key(); })()""")
    check("a dot is picked with Enter, and opened with a second", c.js("JSON.stringify(window.said)") == '[["d0",false],["d0",true]]', c.js("JSON.stringify(window.said)"))
    c.js("(() => { window.drawn_.leave(); document.querySelector('#g-test').remove(); })()")
    show = lambda u: c.js("(() => { paintUpdate(" + json.dumps(u) + "); const b = document.querySelector('.banner.update'); return b.hidden ? null : { text: b.textContent, go: [...b.querySelectorAll('button')].filter(x => x.offsetParent).map(x => x.textContent) }; })()")
    old = {"commit": "aaaaaaa", "date": "2026-12-12"}
    check("away from Home and Settings an update to take says nothing", show({"state": "restart", "remote": "b0", "version": old}) is None)
    c.js("location.hash = '#/'"); time.sleep(1)
    check("and on Home it shows", c.js("!document.querySelector('.banner.update').hidden"))
    said = show({"state": "restart", "remote": "b1", "version": old, "now": {"commit": "bbbbbbb", "date": "2026-12-15"}})
    check("a hub older than its own files offers its restart", said and "Restart the hub to finish the update" in said["text"] and "Restart the hub" in said["go"], said)
    said = show({"state": "available", "remote": "b2", "behind": 1, "commits": [], "version": old, "run": {"state": "failed", "said": "it broke"}})
    check("an update that stopped says why, and can be tried again", said and "it broke" in said["text"] and "Try again" in said["go"], said)
    said = show({"state": "by hand", "remote": "b3", "version": old, "why": "It has commits of its own.", "fix": "git pull --rebase"})
    check("one only you can take shows the command, and no Update button", said and "git pull --rebase" in said["text"] and "Update" not in said["go"], said)
    more = {"state": "available", "remote": "b4", "behind": 1, "commits": [], "version": old}
    show(more); c.js("[...document.querySelectorAll('.banner.update button')].find(b => b.textContent === 'Later').click()")
    check("Later hides it", show(more) is None)
    check("and Check for updates brings it back", c.js("(() => { paintUpdate(" + json.dumps(more) + ", true); return !document.querySelector('.banner.update').hidden; })()"))
    c.js("paintUpdate({ state: 'current' })"); c.js(f"location.hash = '#/p/{NAME}'"); time.sleep(1)
    check("a project's first tab is its Overview", c.js("document.querySelector('#top .ptab[data-key=\"tab:home\"]').firstChild.textContent") == "Overview")
    order = c.js("(() => { const top = (s) => { const e = document.querySelector(s); return e ? e.getBoundingClientRect().top : null; }; return [top('.compose-panel'), top('.needs-here'), top('.board-box .qrow')]; })()")
    check("it leads with what needs you, then the prompt, then what runs", order and None not in order and order[1] < order[0] < order[2], order)
    needs = c.js("[...document.querySelectorAll('.needs-here [data-nav] .q-t')].map(e => e.textContent)")
    check("what needs you holds its asking session, open, and its dream questions, each as a row", needs == ["Pane A", Q1, Q2] and c.js(f"document.querySelector('.needs-here .hm-ask').dataset.nav") == A, needs)
    check("the asking session isn't listed twice", not c.js(f"!!document.querySelector('.board-box [data-nav=\"{A}\"]')"))
    c.shot("01-overview")

    # ── the sidebar ──
    check("subagents fold to one line until opened", c.js(f"document.querySelectorAll('#side [data-crew=\"{B}\"] .crew-row').length") == 0
          and c.js(f"(document.querySelector('#side [data-crew=\"{B}\"] .crew-word') || {{}}).textContent") == "2 subagents, 1 running")
    fold = c.js(f"(() => {{ const f = document.querySelector('#side [data-key=\"terms:{NAME}\"]'); return f ? [f.textContent, f.getAttribute('aria-expanded')] : null; }})()")
    check("two idle terminals fold into one row; a young one would not", fold == ["Terminals2", "false"] and not c.js(f"!!document.querySelector('#side [data-sid=\"{C}\"]')"), fold)
    c.js(f"document.querySelector('#side [data-key=\"terms:{NAME}\"]').click()"); time.sleep(0.4)
    check("the row opens to show them", c.js(f"!!document.querySelector('#side [data-sid=\"{C}\"]') && !!document.querySelector('#side [data-sid=\"{D}\"]')"))
    c.js(f"document.querySelector('#side [data-key=\"terms:{NAME}\"]').click()"); time.sleep(0.3)
    c.fake({**STATES, C: {"created": now - 60}}); time.sleep(1)
    check("a terminal opened a minute ago stays in view, so one idle one doesn't fold", not c.js(f"!!document.querySelector('#side [data-key=\"terms:{NAME}\"]')") and c.js(f"!!document.querySelector('#side [data-sid=\"{C}\"]')"))
    c.fake(STATES); time.sleep(0.8)

    # ── nothing running: one line, no empty panel ──
    c.fake({sid: {"state": "ended", "alive": False} for sid in ids})
    time.sleep(1.2)
    quiet = c.js("(() => { const q = document.querySelector('.board-quiet .empty-line'); return [q ? q.textContent : null, !!document.querySelector('.board-box .qrow'), [...document.querySelectorAll('.overview :is(.rv-sec, .hm-fact)')].filter(p => p.offsetParent && (p.children.length < 2 || !p.innerText.trim())).length]; })()")
    check("with nothing running the Overview says so in one line, and no panel is empty", quiet == ["Nothing is running.", False, 0], quiet)
    c.fake(STATES); time.sleep(0.8)

    # ── Home: the same row ──
    c.js("location.hash = '#/'"); time.sleep(1.5)
    row = c.js(f"(() => {{ const r = document.querySelector('.qrow[data-nav^=\"n:{NAME}:\"]'); return r ? [r.querySelector('.q-t').textContent, r.querySelector('.q-line').textContent.trim(), !!r.querySelector('.q-line .mark')] : null; }})()")
    check("Home's row is the question, with its project's mark and name, and how many more", row == [Q1, f"{disp}Dream question · 1 more", True], row)

    # ── Dreams ──
    c.js(f"location.hash = '#/p/{NAME}/dreams'"); time.sleep(2.5)
    dr = c.js("(() => { const box = document.querySelector('.needs'); return box ? [box.querySelector('h2').textContent, [...box.querySelectorAll('.qrow.ask-row p.q-t')].map(e => e.textContent), [...box.querySelectorAll('.need-acts button')].map(b => b.textContent)] : null; })()")
    check("Dreams lists them in the same row, with their choices", dr == ["2 dream questions", [Q1, Q2], ["Approve fix", "Reject", "Done", "Reject"]], dr)

    # ── the Dream Catcher ──
    c.js("location.hash = '#/catcher'"); time.sleep(2.5)
    ca = c.js(f"(() => {{ const w = document.querySelector('.catch-wait'); if (!w) return null; const g = w.querySelector('.catch-project[aria-label=\"{disp}\"]'); return [w.querySelector('h2').firstChild.textContent, g ? [...g.querySelectorAll('.qrow .q-t')].map(e => e.textContent) : null, g ? g.querySelector('.q-line').textContent : null, !!document.querySelector('.catcher-lead')]; }})()")
    check("the Dream Catcher says what it is and lists what waits, by project, in the same row, before it judged them", ca and ca[0] == "Waiting on you" and ca[1] == [Q1, Q2] and ca[2] == "Dream question · not checked yet" and ca[3], ca)
    c.shot("02-catcher")

    # ── a card for what needs you names its project ──
    c.js("location.hash = '#/settings/terminal'"); time.sleep(1.5)
    c.js(f"document.querySelector('.side-row[data-sid=\"{A}\"]') && document.querySelector('[data-key=\"chev:{NAME}\"]').click()"); time.sleep(0.6)
    card = c.js(f"(() => {{ const a = document.querySelector('#alerts [data-key=\"alert:{A}\"]'); return a && a.querySelector('.alert-proj') ? a.querySelector('.alert-proj').textContent.trim() : null; }})()")
    check("with its project folded, the card for a session that needs you names its project", card == f"{disp} ·", card)
    c.js(f"document.querySelector('[data-key=\"chev:{NAME}\"]').click()"); time.sleep(0.4)

    # ── Settings ──
    rows = c.js("[...document.querySelectorAll('.set-row')].map(r => r.dataset.setting)")
    check("Settings has a Terminal section with the terminal's settings", c.js("document.querySelector('.set-title').textContent") == "Terminal" and rows[:2] == ["term_font", "term_font_size"] and set(rows) == {i["name"] for i in api("GET", "/api/settings")["schema"] if i["section"] == "terminal" and not i.get("hidden")}, rows)
    check("it sits with Sessions in the list", c.js("[...document.querySelectorAll('.set-group')][1].innerText.includes('Terminal')"))
    c.js("location.hash = '#/settings/keyboard'"); time.sleep(0.8)
    check("the key that leaves a terminal is under Keyboard", c.js("!!document.querySelector('[data-setting=prefix_key]')"))
    c.js("location.hash = '#/settings/appearance'"); time.sleep(0.8)
    swatch = c.js("(() => { const s = getComputedStyle(document.querySelector('.swatch.own')); return [s.backgroundImage, !!document.querySelector('.swatch.own .own-plus svg')]; })()")
    check("the custom accent is a quiet square with a +, no rainbow", swatch == ["none", True], swatch)

    # ── dates ──
    year = time.strftime("%Y")
    dates = c.js("[ago(Date.now() / 1000 - 3 * 3600), stemDay('2026-11-21'), stemDay('2026-11-21-2'), stemDay('2026-11-21-3'), stemDay('2026-11-21-11')]")
    want = ["21 Nov", "21 Nov, 2nd", "21 Nov, 3rd", "21 Nov, 11th"] if year == "2026" else ["21 Nov 2026", "21 Nov 2026, 2nd", "21 Nov 2026, 3rd", "21 Nov 2026, 11th"]
    check("one date format: relative under a day, then the day; a dream's stem as its day", dates == ["3h", *want], dates)

    # ── the head of a project's pages ──
    head = "(() => ['.proj-id > .mark', '.proj-name', '.proj-says', '.ptabs', '[data-key=project-more]'].map(s => { const r = document.querySelector('#top ' + s).getBoundingClientRect(); return [r.left, r.top, s === '.proj-name' ? 0 : r.width, r.height].map(Math.round); }).concat([document.querySelector('#top').offsetHeight]))()"
    for wide, high in ((1440, 900), (1024, 768), (1440, 600)):
        c.call("Emulation.setDeviceMetricsOverride", width=wide, height=high, deviceScaleFactor=1, mobile=False)
        heads = {}
        for tab in ("", "/memory", "/memory/ORG.md", "/dreams", "/map", "/artifacts"):
            c.js(f"location.hash = '#/p/{NAME}{tab}'"); time.sleep(0.9)
            heads[tab] = c.js(head)
        steady = [{k: v[i] for k, v in heads.items()} for i in range(6) if i != 2]  # the line's own width gives way to Dream now
        check(f"the head is the same on every tab at {wide} by {high}, so nothing moves", all(len({str(v) for v in part.values()}) == 1 for part in steady) and len({str(v[2][:2]) for v in heads.values()}) == 1, heads)
    c.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    says = c.js("document.querySelector('.proj-says').textContent")
    check("it says in one line how the project stands", says.startswith("1 session needs you, 1 working") and "2 dream questions to answer." in says, says)

    # ── Memory as lessons ──
    shelf = hub.store_of(NAME) / "project"
    (shelf / "gotchas.md").write_text("# Gotchas\n\n" + "".join(f"- [2026-11-{i + 1:02d}] Symptom number {i} → cure number {i} (checked: ran it {i} times)\n" for i in range(8))
                                      + "- [2026-10-01] <img src=x onerror=\"window.hurt=1\"> breaks the page → escape it (pin)\n\nA loose paragraph, in no list.\n")
    (shelf / "decisions.md").write_text("# Decisions\n\n- [2026-12-01] Decision: one queue for payments. Why: refunds are matched on it. (by the person)\n")
    c.open(f"#/p/{NAME}/memory", 0)
    waited(lambda: c.js("document.querySelectorAll('.mem-row').length > 5"), 10)
    kinds = c.js("[...document.querySelectorAll('.mem-sec')].map(s => [s.querySelector('h2').textContent, s.querySelectorAll('.mem-row').length, (s.querySelector('.mem-all') || {}).textContent || ''])")
    check("Memory opens as lessons by kind, five of each with the rest one click away", kinds == [["Tell Claude what this project is", 0, ""], ["Decisions", 1, ""], ["Traps", 5, "Show all 9"], ["Other notes", 1, ""]] or kinds == [["Tell Claude what this project is", 0, ""], ["Decisions", 1, ""], ["Traps", 5, "Show all 10"]], kinds)
    check("rules still to write are offered as that, with no lesson made of the kit's placeholders", "<" not in c.js("document.querySelector('.mem-sec[data-kind=rule]').textContent") and c.js("!!document.querySelector('[data-key=\"write-ORG.md\"]')"))
    start = c.js("(() => { const p = document.querySelector('.mem-start').cloneNode(true); p.querySelectorAll('.mem-check').forEach((b) => b.remove()); return p.textContent.trim(); })()")  # Check this memory follows the sentence (feature_memory_history)
    real = api("GET", f"/api/p/{NAME}/lessons")["start"]
    exact = c.js("document.querySelector('.mem-size').title")
    check("what a session starts with is the kit's own count", real and exact == f"{real['wanted']:,} of {real['limit']:,} characters" and real["wanted"] == real["used"], [exact, real])
    said = c.js("[0, .13, .2, .25, .34, .5, .66, .75, .9, 1].map(roomWords)")
    check("and is said in plain words", start.endswith(c.js(f"roomWords({real['wanted'] / real['limit']})") + " of the room is used.") and said == ["Very little", "About a tenth", "About a fifth", "About a quarter", "About a third", "About half", "About two thirds", "About three quarters", "Most", "Nearly all"], [start, said])
    first = c.js("(() => { const r = document.querySelector('.mem-sec[data-kind=trap] .mem-row'); return [r.querySelector('.mem-t').textContent, !!r.querySelector('.pin-mark'), r.getAttribute('aria-expanded')]; })()")
    check("pinned first, and a lesson's markup is text", first == ['<img src=x onerror="window.hurt=1"> breaks the page', True, "false"] and c.js("!document.querySelector('.mem img') && !window.hurt"), first)
    c.js("document.querySelectorAll('.mem-sec[data-kind=trap] .mem-row')[1].focus()"); c.press("Enter", text="\r"); time.sleep(0.4)
    whole = c.js("(() => { const i = document.querySelector('.mem-item.open'); return [i.querySelector('.mem-t').textContent, i.querySelector('.mem-more').innerText, i.querySelector('.mem-more a').getAttribute('href')]; })()")
    check("a lesson opens to what to do, how it is known, its date and its file", whole[0] == "Symptom number 7" and all(w in whole[1] for w in ("Cure number 7", "Checked: ran it 7 times", "line 10", "8 Nov")) and whole[2] == f"#/p/{NAME}/memory/project/gotchas.md", whole)
    c.js("window.was = document.querySelector('.mem-item.open'); document.querySelector('#view').scrollTop = 120; window.at = document.querySelector('#view').scrollTop")
    with (shelf / "gotchas.md").open("a") as f:
        f.write("- [2026-12-15] A line written while you read → see it when you ask (checked: here)\n")
    grown = waited(lambda: c.js("tick(); !document.querySelector('.mem-fresh').hidden"), 15)
    check("a line written while you read says so and moves nothing", grown and c.js("window.was.isConnected && document.querySelector('#view').scrollTop === window.at && document.activeElement.classList.contains('mem-row')"))
    c.js("document.querySelector('.mem-fresh .btn').click()"); time.sleep(1)
    check("and comes in when you ask, with what you had open still open", c.js("document.querySelector('.mem-fresh').hidden && document.querySelector('.mem-item.open .mem-t').textContent") == "Symptom number 7" and "A line written while you read" in c.js("document.querySelector('.mem-list').textContent"))
    c.js("document.querySelector('[data-key=\"all:trap\"]').click()"); time.sleep(0.6)
    check("a kind has its own address, with all of its lines", c.hash() == f"#/p/{NAME}/memory/lessons/trap" and c.js("document.querySelectorAll('.mem-row').length") == 10, c.hash())
    c.js(f"location.hash = '#/p/{NAME}/memory'"); time.sleep(0.6)
    c.press("/", "Slash"); c.call("Input.insertText", text="refunds"); time.sleep(0.4)
    check("search looks through every part of a lesson and marks the words", c.js("[...document.querySelectorAll('.mem-row')].length === 1 && document.querySelector('.mem-row mark').textContent") == "Refunds")
    c.js("document.querySelector('[data-key=search-files]').click()"); waited(lambda: c.js("document.querySelectorAll('a.hit').length > 0"), 8)
    check("and goes on to every file with the same words", c.js("document.querySelectorAll('a.hit').length") > 0 and c.js("document.querySelector('input.search').value") == "refunds")
    c.js("document.querySelector('[data-key=memory-lessons]').click()"); time.sleep(0.8)
    c.js("(() => { const s = document.querySelector('input.search'); s.value = 'no such words'; s.dispatchEvent(new Event('input')); })()"); time.sleep(0.3)
    check("a search that finds nothing says so, and clears", "no such words" in c.js("document.querySelector('.results-none').textContent") and c.js("(() => { document.querySelector('.results-none button').click(); return document.querySelectorAll('.mem-row').length; })()") > 5)
    c.js("document.querySelector('[data-key=\"write-ORG.md\"]').click()"); waited(lambda: c.js("!!document.querySelector('textarea.edit')"), 8)
    check("Write your rules opens your file's own editor, with the keyboard in it", c.hash() == f"#/p/{NAME}/memory/ORG.md" and c.js("document.activeElement.matches('textarea.edit')"), c.hash())
    own = "document.querySelector('.doc').textContent"
    for n, words in enumerate(("The shop is open on Sundays.", "And on Mondays.")):  # the second edit opens a file that already has a history
        if n:
            c.js("document.querySelector('[data-key=edit]').click()"); waited(lambda: c.js("!!document.querySelector('textarea.edit')"), 8)
        c.js("(() => { const a = document.querySelector('textarea.edit'); a.value += '\\n- " + words + "\\n'; a.dispatchEvent(new Event('input', { bubbles: true })); [...document.querySelectorAll('.edit-acts button')].find(b => b.textContent === 'Save').click(); })()")
        waited(lambda: c.js(f"!document.querySelector('textarea.edit') && {own}.includes({json.dumps(words)})"), 10)
    rows = c.js("[...document.querySelectorAll('.history .h-row time')].map(t => t.textContent)")
    check("a file of yours with a history opens, takes an edit and shows each save with its day", len(rows) >= 2 and all(re.fullmatch(r"\d{1,2} \w{3} \d\d:\d\d", r) for r in rows) and "on Sundays" in c.js(own) and "on Mondays" in c.js(own), rows)
    c.js("document.querySelector('[data-key=memory-lessons]').click()"); waited(lambda: c.js("!!document.querySelector('.mem-edit')"), 8)
    c.js("document.querySelector('.mem-edit').click()")
    check("and Edit rules opens it again, ready to type in", bool(waited(lambda: c.js("(document.querySelector('textarea.edit') || { value: '' }).value.includes('on Mondays') && document.activeElement.matches('textarea.edit')"), 8)))
    c.js("[...document.querySelectorAll('.edit-acts button')].find(b => b.textContent === 'Cancel').click()"); time.sleep(0.4)
    c.js("document.querySelector('.list a[data-nav=\"project/gotchas.md\"]').click()"); time.sleep(0.8)
    check("a lesson's file has no Edit: only an agent or a dream writes it", c.js("!document.querySelector('[data-key=edit]') && document.querySelector('.doc').textContent.includes('Symptom number 3')"))
    c.shot("02b-memory")

    # ── one left edge ──
    edge = """(() => { const bar = [...document.querySelectorAll('#top .crumbs > *')].find(e => e.offsetParent && e.getBoundingClientRect().width > 4 && !e.classList.contains('sr-only'));
      const v = document.querySelector('#view > *'), px = parseFloat;
      const at = document.querySelector('.art-page .empty-state') || v;
      return [bar.getBoundingClientRect().left, at.getBoundingClientRect().left + (at === v ? px(getComputedStyle(v).paddingLeft) : 0)].map(Math.round); })()"""
    for wide in (900, 1440, 1920):
        c.call("Emulation.setDeviceMetricsOverride", width=wide, height=900, deviceScaleFactor=1, mobile=False)
        for rail in ("false", "true"):
            c.js(f"setRail({rail})"); edges = {}
            for page in ("#/", f"#/p/{NAME}", f"#/p/{NAME}/memory", f"#/p/{NAME}/dreams", f"#/p/{NAME}/map", f"#/p/{NAME}/artifacts", f"#/p/{NAME}/new", "#/brief", "#/catcher", "#/settings", "#/new"):
                c.js(f"location.hash = '{page}'"); time.sleep(0.7)
                edges[page] = c.js(edge)
            check(f"every page's bar and content start at one left edge, {wide} wide with the sidebar {'folded' if rail == 'true' else 'open'}", len({x for pair in edges.values() for x in pair}) == 1, edges)
    c.js("setRail(false)")
    c.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    blank = []
    for page in ("map", "artifacts"):
        c.js(f"location.hash = '#/p/{NAME}/{page}'"); waited(lambda: c.js("!!document.querySelector('#view .empty-state, #view .map-head')"), 8)
        blank.append(c.js("(() => { const e = document.querySelector('#view .empty-state'); return e ? [e.querySelectorAll('h2').length, e.querySelectorAll('p').length, e.querySelectorAll('button').length, getComputedStyle(e).textAlign] : null; })()"))
    check("with nothing in it, the Code map and Artifacts say so the same way: a title, a sentence, one thing to do", blank == [[1, 1, 1, "start"]] * 2, blank)

    # ── a phone ──
    c.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    c.call("Emulation.setTouchEmulationEnabled", enabled=True)
    c.open(f"#/p/{NAME}/artifacts", 0); time.sleep(0.8)
    strip = c.js("(() => { const s = document.querySelector('.ptabs'), on = s.querySelector('.on').getBoundingClientRect(); return [s.classList.contains('more-left') || s.scrollWidth <= s.clientWidth, on.right <= innerWidth, on.height]; })()")
    check("on a phone the tab you're on is in sight, 44px tall, and the strip fades where there is more", strip[0] and strip[1] and strip[2] >= 44, strip)
    c.js("(() => { const p = project(route().project); p.lessons = 12345; p.needs = 120; projectTop(p, 'artifacts', []); })()"); time.sleep(0.3)
    check("and it stays in sight when a count before it grows", c.js("document.querySelector('.ptabs .on').getBoundingClientRect().right <= innerWidth"))
    c.open(f"#/p/{NAME}/memory", 0); waited(lambda: c.js("!!document.querySelector('.mem-row')"), 10)
    small = c.js("[...document.querySelectorAll('.memory button, .memory a, .memory input')].filter(e => e.offsetParent && e.getBoundingClientRect().height < 43.5 && !e.closest('.mem-more')).map(e => e.textContent)")
    check("Memory's lessons have 44px targets there, and nothing scrolls sideways", small == [] and c.js("document.documentElement.scrollWidth <= innerWidth && document.querySelector('#view').scrollWidth <= document.querySelector('#view').clientWidth"), small)
    c.open(f"#/p/{NAME}/memory/ORG.md", 0); time.sleep(1.5)
    pick = c.js("(() => { const p = document.querySelector('.picker'); if (!p) return null; const s = p.querySelector('select'); return [Math.round(p.getBoundingClientRect().height), [...s.querySelectorAll('optgroup')].map(g => g.label), s.value.endsWith('/memory/ORG.md'), document.querySelector('.split > .list').offsetParent === null]; })()")
    check("on a phone Memory's files are one 44px picker, in named groups, in place of a chip row", pick and pick[0] >= 44 and pick[1][:2] == ["Principles", "Project"] and pick[2] and pick[3], pick)
    c.shot("03-phone-memory")
    c.js(f"location.hash = '#/p/{NAME}'"); time.sleep(1.5)
    start = c.js("Math.round(document.querySelector('.compose-panel .start').getBoundingClientRect().height)")
    check("the prompt's Start is a 44px target", start and start >= 44, start)
    c.shot("04-phone-overview")
    c.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    check("no script errors", not c.errors, c.errors[:5])
except Exception as error:
    check("the run went to its end", False, repr(error))
finally:
    try:
        chrome.terminate()
        chrome.wait()
        shutil.rmtree(profile, ignore_errors=True)
        for sid in ids:
            api("POST", f"/api/sessions/{sid}/dismiss", {})
    finally:
        left = remove_project(NAME)
        check("the throwaway project is gone", not left, left)
        check("launchd's folder holds what it held before", launchd_jobs() == launchd_before)
print(f"--- failures: {failures}")
sys.exit(1 if failures else 0)
