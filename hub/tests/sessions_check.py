#!/usr/bin/env python3
"""Open sessions in one place, and working on several at once, in headless Chrome at a desk and on a phone.

A throwaway project, hub-test-throwaway-<n>, with four plain terminals; what they are doing is laid over /api/state in
the page, so no Claude runs, and starting sessions is answered in the page, so none starts.
- The Sessions page: by status and by project, found by name, several selected and opened together as one split.
- Pinning: kept by the hub, a Pinned group at the top of the sidebar, each session in the sidebar once.
- A split from a pane: the picker takes sessions of any project, several at a time, up to four panes.
- New session: a task for each agent, each in its own project; one that fails keeps its words and its project.
- A phone: the bottom bar's Sessions, one bar on a session, its name switches session, its menu is a sheet from the
  bottom, and a phone turned into a desk and back keeps one header.

Runs against a second instance (the six HUB_* variables, see tests/instance.py).
Run: /usr/bin/python3 tests/sessions_check.py <folder-for-screenshots>
"""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, NAME, TMUX, WRITE, launchd_jobs, quiet_alert, remove_project, sweep
from instance import PORT as HUB_PORT

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-sessions.")); OUT.mkdir(parents=True, exist_ok=True)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("HUB_CDP_PORT", "9361"))
failures = 0
CTRL, SHIFT, META = 2, 8, 4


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


def last_line(sid):
    """The shell's line the cursor is on: only its prompt, if nothing was typed into it."""
    lines = [line.rstrip() for line in subprocess.run(TMUX + ["capture-pane", "-p", "-t", f"hub-{sid}"], capture_output=True, text=True).stdout.split("\n") if line.strip()]
    return lines[-1] if lines else ""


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
        shown = waited(lambda: self.js(f"!window.oldPage && document.querySelectorAll('.pane').length >= {panes} && !!document.querySelector('#side .nav.session')"), 30)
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

    def item(self, words):
        return self.js(f"(() => {{ const b = [...document.querySelectorAll('.popup.menu button')].find(b => b.textContent.startsWith({json.dumps(words)})); if (b) b.click(); return !!b; }})()")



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
    STATES = {C: {"state": "needs", "asking": "Which port should the preview use?"}, D: {"state": "finished", "said": "All tests pass now."},
              B: {"state": "working", "activity": {"tool": "Edit", "target": "login.py", "since": time.time() - 30}}}
    c.fake(STATES)
    PHONE = dict(width=390, height=844, deviceScaleFactor=2, mobile=True)
    DESK = dict(width=1440, height=900, deviceScaleFactor=1, mobile=False)
    rows = "[...document.querySelectorAll('.sess-row')].map(e => e.dataset.sid || e.querySelector('[data-nav]')?.dataset.nav || e.dataset.nav)"
    click = lambda selector: c.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (e) e.click(); return !!e; }})()")
    panes = lambda: c.js("[...document.querySelectorAll('.pane')].map(p => p.dataset.sid)")

    # ── The Sessions page ──
    c.open("#/sessions", panes=0)
    waited(lambda: c.js("document.querySelectorAll('.sess-row').length") >= 4)
    check("Sessions lists every open session once", c.js("document.querySelectorAll('.sess-row').length") == c.js("new Set(S.sessions.filter(s => s.alive).map(s => s.id)).size"), c.js("document.querySelectorAll('.sess-row').length"))
    text = c.js("document.querySelector('#view').innerText")
    check("by status, what needs you leads, with what it asks", text.find("Needs you") >= 0 and text.find("Which port should the preview use?") < text.find("Working"), text[:400])
    check("in Home's words and order", c.js("[...document.querySelectorAll('.sess-group h2')].map((e) => e.textContent).filter((w) => w !== 'Pinned')") in (["Needs you", "Working", "Finished"], ["Needs you", "Working", "Finished", "Also open"]), c.js("[...document.querySelectorAll('.sess-group h2')].map((e) => e.textContent)"))
    check("on the open page, with no panels", c.js("!!document.querySelector('.rv-page.sessions-page') && !document.querySelector('.sessions-page .panel')"))
    c.shot("01-desk-status")
    click('[data-key="by:project"]'); time.sleep(0.4)
    check("by project, its sessions sit under its name", NAME in c.js("document.querySelector('#view').innerText"))
    c.js("(() => { const i = document.querySelector('#view input'); i.value = 'login.py'; i.dispatchEvent(new Event('input', { bubbles: true })); })()"); time.sleep(0.4)
    check("the search narrows it to what matches", c.js("document.querySelectorAll('.sess-row').length") == 1)
    c.js("(() => { const i = document.querySelector('#view input'); i.value = ''; i.dispatchEvent(new Event('input', { bubbles: true })); })()"); time.sleep(0.4)
    click('[data-key="select"]'); time.sleep(0.3)
    for i in range(3):  # each tick draws the list again
        c.js(f"document.querySelectorAll('.sess-tick')[{i}].click()"); time.sleep(0.2)
    c.shot("02-desk-select")
    check("three ticked are opened together as one split", click('[data-key="pick-together"]') and bool(waited(lambda: len(panes()) == 3, 10)), panes())

    # ── Pinning ──
    check("a pin is kept by the hub", api("POST", f"/api/sessions/{D}/pin", {"on": True}).get("ok") and next(s for s in api("GET", "/api/state")["sessions"] if s["id"] == D).get("pinned"))
    check("a pin says on or off", "error" in api("POST", f"/api/sessions/{D}/pin", {"on": "yes"}))
    c.open("#/", panes=0)
    waited(lambda: "Pinned" in c.js("document.querySelector('#side').innerText"), 10)
    side = c.js("document.querySelector('#side').innerText")
    check("a pinned session is at the top of the sidebar", 0 <= side.find("Pinned") < side.find("Pane D"), side[:300])
    check("and is in the sidebar once", c.js(f"document.querySelectorAll('#side .side-row[data-sid=\"{D}\"]').length") == 1)
    c.shot("03-desk-pinned")
    api("POST", f"/api/sessions/{D}/pin", {"on": False})

    # ── A split from a pane ──
    c.open(f"#/s/{A}")
    c.js("document.querySelector('.pane').focus?.()")
    click(".pane-top [title^=Split]"); time.sleep(0.4)
    check("Split right opens the picker", c.item("Split right") and bool(waited(lambda: c.js("document.querySelectorAll('dialog[open] .pick-row').length >= 3"), 5)))
    check("it doesn't offer the session you are in", not c.js("[...document.querySelectorAll('dialog[open] .pick-row')].some((r) => r.textContent.includes('Pane A'))"))
    c.js("['Pane B', 'Pane C'].forEach((n) => [...document.querySelectorAll('dialog[open] .pick-row')].find((r) => r.textContent.includes(n)).querySelector('.pick-add, button:last-child').click())"); time.sleep(0.3)
    c.shot("04-desk-picker")
    c.js("[...document.querySelectorAll('dialog[open] button')].find((b) => /^Open 2/.test(b.textContent.trim())).click()")
    check("two ticked there open beside it", bool(waited(lambda: sorted(panes()) == sorted([A, B, C]), 10)), panes())

    # ── New session, a project for each agent ──
    others = c.js(f"S.projects.map((p) => p.name).filter((n) => n !== {json.dumps(NAME)})")
    if others:
        c.open(f"#/p/{NAME}/new", panes=0)
        c.js("""(() => { window.sent = []; const f = window.fetch; window.fetch = (u, o) => {
          if (!(String(u).endsWith('/api/sessions') && o && o.method === 'POST')) return f(u, o);
          const b = JSON.parse(o.body); window.sent.push([b.project, b.tasks]);
          const no = b.project !== %s;
          return Promise.resolve(new Response(JSON.stringify(no ? { error: 'Not now.' } : { ids: [%s] }), { status: no ? 400 : 200, headers: { 'Content-Type': 'application/json' } })); }; })()""" % (json.dumps(NAME), json.dumps(A)))
        click('[data-key="add-elsewhere"]'); time.sleep(0.4)
        c.js(f"[...document.querySelectorAll('.popup.menu button')].find((b) => b.textContent.trim() === (S.projects.find((p) => p.name === {json.dumps(others[0])}).display || {json.dumps(others[0])})).click()"); time.sleep(0.4)
        c.js("[...document.querySelectorAll('.composer textarea')].forEach((t, i) => { t.value = `Task ${i + 1}`; t.dispatchEvent(new Event('input', { bubbles: true })); })")
        c.shot("05-desk-composer")
        click(".launch .start"); time.sleep(2)
        check("each project is asked for its own agents", c.js("window.sent") == [[NAME, ["Task 1"]], [others[0], ["Task 2"]]], c.js("window.sent"))
        check("what started opens", c.hash() == f"#/s/{A}", c.hash())
        c.open(f"#/p/{NAME}/new", panes=0)
        kept = c.js("[...document.querySelectorAll('.composer textarea')].map((t) => t.value)")
        check("the one that failed keeps its words and its project", kept == ["Task 2"] and c.js("(document.querySelector('.prompt-where') || {}).textContent") == c.js(f"S.projects.find((p) => p.name === {json.dumps(others[0])}).display"), kept)

    # ── A phone ──
    c.call("Emulation.setDeviceMetricsOverride", **PHONE)
    c.open("#/", panes=0)
    click('[data-key="pb:sessions"]'); time.sleep(0.8)
    check("the bottom bar has Sessions, one tap from anywhere", c.hash() == "#/sessions" and c.js("document.querySelectorAll('.sess-row').length") >= 4)
    check("the page fits the phone", c.js("document.documentElement.scrollWidth <= innerWidth"))
    c.shot("06-phone-sessions")
    c.open(f"#/s/{B}")
    one = "[document.querySelectorAll('.pane-top').length, !!document.querySelector('#top .pane-top')]"
    check("on a session there is one bar, not two", c.js(one) == [1, True], c.js(one))
    click("#top .top-switch"); time.sleep(0.5)
    check("its name lists the open sessions, what needs you first after your splits", c.js("(() => { const t = document.querySelector('dialog[open]').innerText; return t.indexOf('Splits') < t.indexOf('Needs you') && t.indexOf('Needs you') < t.indexOf('Finished'); })()"), c.js("document.querySelector('dialog[open]').innerText"))
    c.shot("07-phone-switch")
    c.js("[...document.querySelectorAll('dialog[open] .pick-row')].find((r) => r.textContent.includes('Pane D')).click()")
    check("and a tap goes there, in the split that holds it", bool(waited(lambda: D in c.hash() and c.js("document.querySelector('#top .top-title').textContent") == "Pane D", 5)), c.hash())
    time.sleep(0.6); click("#top .pane-more"); time.sleep(0.5)
    sheet = c.box(".popup.menu")
    check("its menu is a sheet at the foot, the whole width", sheet and sheet["x"] == 0 and sheet["w"] == 390 and abs(sheet["y"] + sheet["h"] - 844) < 2, sheet)
    check("every row of it takes a thumb", c.js("Math.min(...[...document.querySelectorAll('.popup.menu button')].map((b) => b.getBoundingClientRect().height))") >= 44)
    c.shot("08-phone-menu")
    c.press("Escape")
    c.call("Emulation.setDeviceMetricsOverride", **DESK); time.sleep(0.8)
    check("turned into a desk, each pane has its own head again", c.js(one) == [len(panes()), False], c.js(one))
    c.call("Emulation.setDeviceMetricsOverride", **PHONE); time.sleep(0.8)
    check("and back, the one bar", c.js(one) == [1, True], c.js(one))
    c.call("Emulation.setDeviceMetricsOverride", **DESK)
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
