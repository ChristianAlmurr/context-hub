#!/usr/bin/env python3
"""The side panel and its hover cards, in headless Chrome, with a real pointer (feature: docs/design/2026-12-revamp.md, 1 and 2).

One throwaway project; twelve projects and their sessions are laid over /api/state in the page, so no Claude runs and
the list is the same on every machine.
- The card: a session's has its full name, project, state with its time, what it asks and one action; a project's says
  what runs and what opens it; an icon's is its name and key. It touches its row, never covers the list, stays on the
  screen, and stands on the other side when the panel is on the right.
- Its manners: it waits, follows the pointer from row to row, lets the pointer reach it, goes with a scroll, a click and
  Esc, outlives a poll, and never shows with the browser's own tooltip. Focus by keyboard brings it too.
- The list: projects with work first and the quiet ones under their own heading, in a long list only; nothing in it
  moves while the pointer is over it; moving a project stays within its half.
- A notice card stands at the foot only for a session whose row is out of sight, one at a time.
- The rail: a word per session, its projects marked.

Runs against a second instance (the six HUB_* variables, see tests/instance.py).
Run: /usr/bin/python3 tests/side_check.py <folder-for-screenshots>
"""
import base64, http.client, json, os, re, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, NAME, TMUX, WRITE, launchd_jobs, quiet_alert, remove_project, sweep
from instance import PORT as HUB_PORT

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-ia.")); OUT.mkdir(parents=True, exist_ok=True)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("HUB_CDP_PORT", "9343"))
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



NAMES = ["s-alder", "s-birch", "s-cedar", "s-dogwood", "s-elm", "s-fir", "s-ginkgo", "s-hazel", "s-ivy", "s-juniper", "s-kauri", "s-larch"]
NOW = time.time()


def made_up(sid, project, title, state, **more):
    return {"id": sid, "project": project, "repo": "", "title": f"{project} · {title}", "short": title, "kind": "claude", "state": state, "alive": state != "closed", "created": NOW - 9000 + int(sid, 16), "isolate": False,
            "mode": "", "model": "", "pinned": None, "why": "", "asks": False, "activity": None, "turn": None, "changedAt": NOW - 240, "ports": [], **more}


LONG = "Move forty pages to the new menu without breaking a single old link anywhere on the site"
ASKS = "The retry can fire twice. Should I block it on the server, or only in the page?"
A1, A2, A3, C1, C2, K1 = "a1", "a2", "a3", "c1", "c2", "e1"
SESSIONS = [made_up(A1, "s-alder", "Stop the double charge", "needs", asking=ASKS, changedAt=NOW - 130),
            made_up(A2, "s-alder", "Weekly report", "finished", said="Sent. Nothing failed."),
            made_up(A3, "s-alder", "Faster search", "working", activity={"tool": "Bash", "target": "npm test", "since": NOW - 20}, turn={"since": NOW - 96}),
            made_up(C1, "s-cedar", LONG, "working", turn={"since": NOW - 700}, now="Reading pricing.md"),
            made_up(C2, "s-cedar", "Weekly numbers", "working", turn={"since": NOW - 60}),
            made_up(K1, "s-kauri", "Port for the preview", "needs", asking="Which port should it use?", changedAt=NOW - 900)]


sweep()
launchd_before = launchd_jobs()
profile = tempfile.mkdtemp(prefix="hub-chrome.")
chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    made = api("POST", "/api/projects", {"name": NAME})
    check("a throwaway project is created", made.get("name") == NAME, made)
    quiet_alert(NAME)
    for _ in range(40):
        try:
            page = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json")) if t["type"] == "page")
            break
        except (OSError, StopIteration):
            time.sleep(0.25)
    c = CDP(page["webSocketDebuggerUrl"])
    c.call("Page.enable"); c.call("Runtime.enable"); c.call("Network.enable")
    c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": CFG["login"]})
    c.call("Emulation.setFocusEmulationEnabled", enabled=True)  # :focus-visible and window focus, as in a window in front

    def size(w, h, phone=False):
        c.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=phone)
        c.call("Emulation.setTouchEmulationEnabled", enabled=phone, maxTouchPoints=5 if phone else 1)
        time.sleep(0.5)

    size(1440, 900)
    c.call("Page.navigate", url=CFG["origin"] + "/#/")
    time.sleep(3)
    c.js("localStorage.clear()")

    def arrived(there):
        """Polls until the page's own state is what was laid: a poll already under way can still bring the one before."""
        if not waited(lambda: c.js(f"tick().then(() => {there})"), 30):
            raise AssertionError("the made-up state never arrived")
        time.sleep(0.6)

    def lay(sessions, names=NAMES):
        """These projects and sessions, and no others, in every state this page reads; settings are kept in the page."""
        c.js(f"window.laid = {json.dumps({'names': names, 'sessions': sessions, 'like': NAME})}")
        c.js("""(() => {
          if (window.layOn) return;
          window.layOn = true; window.EventSource = undefined; if (push.source) push.source.close(); push.source = null; push.base = null;
          const real = window.fetch;
          window.fetch = async (url, options) => {
            if (String(url).split('?')[0].endsWith('/api/settings')) {  // what this page saves stays in this page
              if (options && options.body) window.laidSettings = { ...window.laidSettings, ...JSON.parse(options.body) };
              const data = await (await real('/api/settings')).json(); data.values = { ...data.values, ...window.laidSettings };
              return new Response(JSON.stringify(data), { status: 200, headers: { 'Content-Type': 'application/json' } });
            }
            const answer = await real(url, options);
            if (!String(url).includes('/api/state')) return answer;
            const data = await answer.json(), like = data.projects.find((p) => p.name === window.laid.like);
            data.projects = window.laid.names.map((name) => ({ ...like, name, display: name, dreaming: false, needs: 0, latest: null }));
            data.sessions = window.laid.sessions; data.groups = window.laidGroups || { folders: [], of: {} };
            return new Response(JSON.stringify(data), { status: 200, headers: { 'Content-Type': 'application/json' } });
          };
        })()""")
        arrived("JSON.stringify([S.projects.map((p) => p.name), S.sessions.map((s) => s.id)]) === JSON.stringify([window.laid.names, window.laid.sessions.map((s) => s.id)])")

    def load(sessions=SESSIONS, names=NAMES, route="#/settings/terminal"):
        c.js(f"window.oldPage = true; location.hash = {json.dumps(route)}")
        c.call("Page.reload")
        waited(lambda: c.js("!window.oldPage && typeof S !== 'undefined' && S.projects && S.projects.length > 0 && !!document.querySelector('#side .nav')"), 30)
        lay(sessions, names)
        away()

    def change(sid, **more):
        """One session says something else from the next poll on, which comes now."""
        c.js(f"window.laid.sessions = window.laid.sessions.map((s) => s.id === '{sid}' ? {{ ...s, ...{json.dumps(more)} }} : s)")
        arrived(f"JSON.stringify(session('{sid}')) === JSON.stringify(window.laid.sessions.find((s) => s.id === '{sid}'))")

    at = [900, 700]

    def move(x, y, steps=1):
        x0, y0 = at
        for i in range(1, steps + 1):
            c.call("Input.dispatchMouseEvent", type="mouseMoved", x=x0 + (x - x0) * i / steps, y=y0 + (y - y0) * i / steps, pointerType="mouse")
            if steps > 1:
                time.sleep(0.012)
        at[:] = [x, y]

    def away():
        move(900, 700); time.sleep(0.4)

    def spot(selector):
        b = c.box(selector)
        assert b, selector
        return b["x"] + b["w"] / 2, b["y"] + b["h"] / 2

    def point(selector, wait=0.8):
        away(); move(*spot(selector)); time.sleep(wait)

    def click(x, y):
        c.mouse("mousePressed", x, y); c.mouse("mouseReleased", x, y); time.sleep(0.5)

    row = lambda sid: f'#side .side-row[data-sid="{sid}"]'
    proj = lambda name: f'#side .side-row.project:has([data-key="p:{name}"])'
    up = lambda: c.js("document.querySelector('#tip').checkVisibility()")
    said = lambda: c.js("document.querySelector('#tip').hidden ? '' : document.querySelector('#tip').innerText") or ""
    title = lambda: c.js("(document.querySelector('#tip:not([hidden]) .tip-title') || {}).textContent") or ""
    tip = lambda: c.box("#tip")
    tops = lambda: c.js("[...document.querySelectorAll('#side .side-list :is(.side-row, .side-fold)')].map((e) => [e.dataset.sid || e.innerText.split('\\n')[0], Math.round(e.getBoundingClientRect().top)])")
    order = lambda: c.js("[...document.querySelectorAll('#side .side-list > :is(.side-group[data-project], .side-fold)')].map((e) => e.dataset.project || e.dataset.key)")

    # ── The list: work first, the quiet ones under their own heading ──
    load()
    WORK, QUIET = ["s-alder", "s-cedar", "s-kauri"], [n for n in NAMES if n not in ("s-alder", "s-cedar", "s-kauri")]
    check("a long list has the projects with work first, then the quiet ones under a heading", order() == WORK + ["quiet"] + QUIET, order())
    check("the heading says how many", c.js("document.querySelector('[data-key=quiet]').innerText.replace(/\\s+/g, ' ').trim()") == f"Quiet {len(QUIET)}", c.js("document.querySelector('[data-key=quiet]').innerText"))
    c.js("document.querySelector('[data-key=quiet]').click()"); time.sleep(0.4)
    check("it folds them away", order() == WORK + ["quiet"] and c.js("document.querySelector('[data-key=quiet]').getAttribute('aria-expanded')") == "false", order())
    c.js("location.hash = '#/p/s-elm/memory'"); time.sleep(1)
    check("except the one you are in", order() == WORK + ["quiet", "s-elm"], order())
    c.js("location.hash = '#/settings/terminal'"); time.sleep(0.8)
    c.js("document.querySelector('[data-key=quiet]').click()"); time.sleep(0.4)
    check("and brings them back", order() == WORK + ["quiet"] + QUIET, order())
    lay(SESSIONS, NAMES[:6])
    check("a short list is one list, in your order", order() == NAMES[:6], order())
    lay([])
    check("with nothing running there is no split either", order() == NAMES, order())
    lay(SESSIONS)

    # ── A row at rest, and its own buttons ──
    lines = c.js(f"Object.fromEntries([...document.querySelectorAll('#side .side-row[data-sid]')].map((r) => [r.dataset.sid, r.innerText]))")
    check("a row that needs you says what it asks; one at work says what it does", ASKS[:12] in lines[A1] and "npm test" in lines[A3], lines)
    bad = []
    for q in [row(A1), row(A3), proj("s-alder"), proj("s-elm"), '#side [data-key="home"]', '#side [data-key="side-order"]', '#side [data-key="new-folder"]', '#side [data-key="new-project"]', "#side .side-toggle", '#side [data-key="settings"]']:
        point(q, 0.6)
        native = c.js(f"(() => {{ const e = document.elementFromPoint({at[0]}, {at[1]}); for (let x = e; x; x = x.parentElement) if (x.title) return x.title; return ''; }})()")
        if native:
            bad.append([q, native])
    check("pointing anywhere in the panel never brings the browser's own tooltip", not bad, bad)

    # ── The session's card ──
    point(row(A1))
    t = said()
    check("a session's card has its name, project, state, time, question and one action", all(w in t for w in ("Stop the double charge", "s-alder", "Needs you", ASKS, "Answer")) and re.search(r"\b[23]m\b", t), t)
    b, r, panel = tip(), c.box(row(A1)), c.box("#side")
    check("it touches its row, level with it", abs(b["x"] - (r["x"] + r["w"])) <= 1 and b["y"] <= r["y"] + 1 and b["y"] + b["h"] >= r["y"] + r["h"], [b, r])
    check("and covers none of the list", b["x"] >= panel["x"] + panel["w"] - 12, [b, panel])
    check("its corners are square", c.js("getComputedStyle(document.querySelector('#tip')).borderRadius") == "0px")
    check("to a pointer it shows no key that would not work", "space" not in t, t)
    c.shot("side-card-session")
    point(row(C1))
    check("a cut-off name is whole on its card", LONG in said() and "Reading pricing.md" in said(), said())
    point(row(A2))
    check("a finished one offers Mark as read", "Mark as read" in said(), said())

    # ── Its manners ──
    away(); move(*spot(row(A1))); time.sleep(0.2)
    early = up(); time.sleep(0.6)
    check("it waits before it comes", not early and up())
    move(*spot(row(A3)), 4); time.sleep(0.35)
    check("then follows the pointer to the next row", title() == "Faster search", title())
    away()
    check("and goes when the pointer leaves", not up())
    x, y = spot(row(A1)); move(x, y - 120); time.sleep(0.2); away()
    move(x, c.box(row(A1))["y"] - 20); time.sleep(0.05); move(x, c.box(row(C2))["y"] + 60, 12)
    check("running down the list brings nothing", not up(), said()); away()
    point(row(A1)); b = tip(); r = c.box(row(A1))
    move(r["x"] + r["w"] - 30, r["y"] + r["h"] - 3); move(b["x"] + 40, b["y"] + b["h"] - 22, 14); time.sleep(0.5)
    check("the pointer reaches the card across the rows below", title() == "Stop the double charge", title())
    move(*spot("#tip .tip-act")); click(*at)
    check("its action opens the question", c.js("!!document.querySelector('.peek-pop')") and c.js("location.hash") == "#/settings/terminal", c.js("location.hash"))
    check("and the card has gone", not up())
    c.js("document.querySelector('.peek-pop [aria-label=Close]')?.click()"); time.sleep(0.4)
    point(row(A3)); b = tip(); click(b["x"] + 20, b["y"] + 20)
    check("a click on the card is a click on its row", c.js("location.hash") == f"#/s/{A3}", c.js("location.hash"))
    c.js("location.hash = '#/settings/terminal'"); time.sleep(0.8)
    point(row(A1)); x, y = at; c.mouse("mousePressed", x, y); time.sleep(0.1); gone_ = not up(); c.mouse("mouseReleased", x, y); time.sleep(0.8); move(x + 2, y); time.sleep(0.8)
    check("a click on the row puts the card away, and it stays away", gone_ and not up(), said())
    c.js("location.hash = '#/settings/terminal'"); time.sleep(0.8)
    point(row(A1)); c.press("Escape")
    check("Esc puts it away", not up())
    move(at[0] + 2, at[1]); time.sleep(0.7)
    check("until the pointer has been somewhere else", not up())
    point(row(A1)); check("and then it comes again", up())
    size(1440, 500); point(row(A1))
    c.call("Input.dispatchMouseEvent", type="mouseWheel", x=at[0], y=at[1], deltaX=0, deltaY=160, pointerType="mouse"); time.sleep(0.25)
    check("a scroll of the list takes it away", title() != "Stop the double charge", title())
    c.js("document.querySelector('.side-list').scrollTop = 9999"); time.sleep(0.3)
    point(proj("s-larch")); b = tip()
    check("at the foot of the window it stays whole", up() and b["y"] >= 0 and b["y"] + b["h"] <= 500, b)
    size(1440, 900); c.js("document.querySelector('.side-list').scrollTop = 0"); time.sleep(0.3)
    point(row(A1), 0.1); c.js("document.querySelector('.side-list').style.paddingTop = '45px'"); time.sleep(0.9)
    check("a row that moves under a pointer at rest brings no card of its own", title() in ("", "Stop the double charge"), title())
    c.js("document.querySelector('.side-list').style.paddingTop = ''"); time.sleep(0.3)

    # ── Polls ──
    point(row(A3)); c.js("document.querySelector('#tip').dataset.mine = '1'; window.actNode = document.querySelector('#tip .tip-act')")
    c.js("sideKey = ''; drawSide()"); time.sleep(0.7)
    check("the list drawn again under the pointer keeps the card and its button", title() == "Faster search" and c.js("window.actNode === document.querySelector('#tip .tip-act')"), title())
    change(A3, activity={"tool": "Edit", "target": "login.py", "since": NOW}); time.sleep(0.6)
    check("what it says keeps up", "login.py" in said(), said())
    before = tops()
    change(C2, state="finished", activity=None, turn=None, said="Done."); change(A2, state="working", turn={"since": NOW}); change(K1, state="closed", alive=False, closedAt=NOW)
    held = tops()
    check("while the pointer is over the list nothing in it moves", [x for x in held if x[0] in (A1, A2, A3, C1, C2)] == [x for x in before if x[0] in (A1, A2, A3, C1, C2)] and order()[:3] == WORK, [before, held])
    away(); time.sleep(0.6)
    check("it settles once the pointer has left", order()[:3] == ["s-alder", "s-cedar", "quiet"], order())
    load()

    # ── The keyboard ──
    c.js(f"document.querySelector('{row(A1)} .nav').focus()"); c.press("ArrowDown"); c.js(f"document.querySelector('{row(A1)} .nav').focus()"); time.sleep(0.9)
    check("focus by keyboard brings the card, with the key that works there", title() == "Stop the double charge" and "space" in said(), said())
    c.press("Escape")
    check("Esc puts it away and leaves you on the row", not up() and c.js("location.hash") == "#/settings/terminal" and c.js(f"document.activeElement === document.querySelector('{row(A1)} .nav')"), c.js("document.activeElement.outerHTML.slice(0, 120)"))
    c.press(" ", "Space"); time.sleep(0.5)
    check("and that key opens the question", c.js("!!document.querySelector('.peek-pop')"))
    c.js("document.querySelector('.peek-pop [aria-label=Close]')?.click(); document.activeElement.blur()"); time.sleep(0.4)
    check("the card is the pointer's: a screen reader gets the row's own words", c.js("document.querySelector('#tip').getAttribute('aria-hidden')") == "true" and ASKS in c.js(f"(() => {{ const n = document.querySelector('{row(A1)} .nav'); return n.innerText + ' ' + (n.getAttribute('aria-description') || ''); }})()"))

    # ── A project's card, and an icon's ──
    point(proj("s-alder"))
    check("an open project's card counts what is in it and offers a new session", all(w in said() for w in ("s-alder", "1 needs you", "1 working", "1 finished, not read", "New session")), said())
    c.js("document.querySelector('[data-key=\"chev:s-cedar\"]').click()"); time.sleep(0.5); point(proj("s-cedar"))
    check("a folded one names its sessions", LONG[:20] in said() and "Weekly numbers" in said(), said())
    c.js("document.querySelector('[data-key=\"chev:s-cedar\"]').click()"); time.sleep(0.4)
    point(proj("s-elm"))
    check("a quiet one says so", "Nothing open here" in said(), said())
    point("#side .side-toggle", 0.6); b = tip()
    check("an icon's label is its name and its key, small", "Collapse the sidebar" in said() and c.js("!!document.querySelector('#tip kbd')") and b["h"] <= 32 and not title(), [said(), b])
    away()
    check("and it goes too", not up(), said())

    # ── Moving a project stays in its half ──
    c.js("stepProject('s-cedar', 1)"); time.sleep(0.4)
    check("a step moves a project among those with work", order()[:4] == ["s-alder", "s-kauri", "s-cedar", "quiet"], order())
    check("and stops at the end of them", c.js("stepProject('s-cedar', 1)") is False and order()[:4] == ["s-alder", "s-kauri", "s-cedar", "quiet"], order())
    lands = c.js("""(() => { const over = (name, on) => { SB.dragging = name; const data = new DataTransfer(); data.setData('text/x-hub-project', name); const r = document.querySelector(`[data-key="p:${on}"]`).closest('.side-row');
      r.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: data, clientY: r.getBoundingClientRect().top })); const line = r.classList.contains('drop-before'); r.classList.remove('drop-before', 'drop-after'); SB.dragging = null; return line; };
      return [over('s-elm', 's-fir'), over('s-elm', 's-alder'), over('s-alder', 's-elm'), over('s-kauri', 's-alder')]; })()""")
    check("dragged, it shows a line only where it would land", lands == [True, False, False, True], lands)

    # ── The notice at the foot ──
    # It is there while the inbox is off (feature_inbox); with the inbox on, its bell at the top says it (inbox_check).
    # Off from here on, so the rail's Home keeps its count too.
    inbox_was = api("GET", "/api/settings")["values"].get("feature_inbox")
    api("PUT", "/api/settings", {"feature_inbox": False})
    load()
    c.js("loadSettings()"); time.sleep(0.6)
    card = lambda: c.js("[...document.querySelectorAll('#alerts .alert')].map((a) => a.innerText.replace(/\\s+/g, ' ').trim())")
    check("a session that needs you in sight has no card as well", card() == [], card())
    size(1440, 360); c.js("document.querySelector('.side-list').scrollTop = 9999"); time.sleep(0.6)
    check("scrolled out of sight, one card stands for them, with how many more", len(card()) == 1 and "Stop the double charge" in card()[0] and c.js("(document.querySelector('#alerts .alert-more') || {}).textContent") == "+1", [card(), c.js("document.querySelector('#alerts').innerText")])
    b, f = c.box("#alerts .alert"), c.box("#side .side-end")
    last = c.js("(() => { const l = document.querySelector('.side-list'), e = [...l.querySelectorAll('.side-row')].filter((x) => x.offsetParent).pop(); return e.getBoundingClientRect().bottom; })()")
    check("it stands over the foot of the list, and the last row clears it", b["y"] + b["h"] <= f["y"] + 1 and b["h"] <= 56 and last <= b["y"] + 1, [b, f, last])
    c.shot("side-notice")
    c.js("document.querySelector('.side-list').scrollTop = 0"); time.sleep(0.6)
    size(1440, 900); time.sleep(0.4)
    check("and it goes when the row is back", card() == [], card())

    # ── An icon's label is under its own icon ──
    for key in ("side-order", "new-project"):
        point(f'#side [data-key="{key}"]'); b, i = tip(), c.box(f'#side [data-key="{key}"]')
        check(f"the label of {key} is under its own icon", up() and abs(b["x"] + b["w"] / 2 - (i["x"] + i["w"] / 2)) <= 2 and 0 <= b["y"] - (i["y"] + i["h"]) <= 8, [b, i, said()])

    # ── A folder ──
    c.js("window.laidGroups = { folders: [{ id: 'f1', name: 'Clients' }, { id: 'f2', name: 'Later' }], of: { 's-alder': 'f1', 's-cedar': 'f1' } }"); arrived("!!document.querySelector('#side [data-folder=f2]')")
    point('#side [data-folder="f1"] > .folder-row')
    check("a folder's card says what is in it, what needs you first", title() == "Clients" and "2 projects, 5 sessions open" in said() and said().index("s-alder") < said().index("s-cedar"), said())
    point('#side [data-folder="f2"] > .folder-row')
    check("an empty one says so", title() == "Later" and "No projects in it yet" in said(), said())
    c.js("window.laidGroups = null"); arrived("!document.querySelector('#side [data-folder]')"); away()

    # ── The panel on the right ──
    c.js("SETTINGS = { ...SETTINGS, sidebar_side: 'right' }; applyShell(); sideKey = ''; drawSide()"); time.sleep(0.5)
    point(row(A1)); b, p = tip(), c.box("#side")
    check("on the right the card stands to the left of the panel", up() and b["x"] >= 0 and b["x"] + b["w"] <= p["x"] + 12, [b, p])
    seam = c.box("#tip .tip-seam"); r = c.box(row(A1))
    check("still joined to its row", abs(seam["x"] + seam["w"] - r["x"]) <= 1.5 and seam["y"] >= r["y"] - 1, [seam, r])
    c.js("SETTINGS = { ...SETTINGS, sidebar_side: 'left' }; applyShell(); sideKey = ''; drawSide()"); time.sleep(0.5)

    # ── The rail ──
    c.js("setRail(true)"); time.sleep(0.6)
    words = c.js("[...document.querySelectorAll('#side .rail-group .side-row .rail-word')].map((e) => e.textContent)")
    check("in the rail each session has a word of its name, no two alike in a project", words[:3] == ["Stop", "Weekly", "Faster"] and len(set(words[3:5])) == 2, words)
    point(row(A1) + " .nav", 0.35); b, r = tip(), c.box(row(A1) + " .nav")
    check("pointing at one slides its card out at once, from its icon", title() == "Stop the double charge" and abs(b["x"] - (r["x"] + r["w"])) <= 1, [title(), b, r])
    check("and the panel itself stays a rail", c.box("#side")["w"] == 56, c.box("#side"))
    c.shot("side-rail")
    point('#side [data-key="home"]', 0.35)
    check("a place has its name and how many need you", "Home" in said() and "2 need you" in said(), said())
    c.js("location.hash = '#/'"); time.sleep(0.8)
    check("on Home, with the panel a rail, no empty strip is under the header", c.js("document.querySelector('#alerts').offsetHeight") == 0)
    c.js("setRail(false)"); away()

    # ── Touch, and less motion ──
    c.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}]); time.sleep(0.2)
    point(row(A1), 0.52)
    shown = waited(up, 2); moving = c.js("document.querySelector('#tip').getAnimations().filter((x) => x.effect.getTiming().duration > 1).length")  # app.css leaves .01ms ones
    check("with less motion the card is simply there", shown and moving == 0, [shown, moving])
    c.call("Emulation.setEmulatedMedia", features=[]); away()
    for w, h in ((390, 844), (320, 640)):
        size(w, h, True); c.js("setSide(true)"); time.sleep(0.6)
        small = c.js("[...document.querySelectorAll('#side :is(a, button)')].filter((e) => e.offsetParent && !e.closest('[inert]')).map((e) => [e.dataset.key || e.className, e.getBoundingClientRect()]).filter(([, r]) => r.width && (r.height < 43.5 || r.width < 43.5)).map(([k, r]) => [k, Math.round(r.width), Math.round(r.height)])")
        check(f"at {w} wide every target in the drawer is 44px", not small, small)
        check(f"and nothing in it runs off the side", c.js("(() => { const w = document.querySelector('#side').getBoundingClientRect(); return [...document.querySelectorAll('#side .side-list :is(a, button)')].filter((e) => e.offsetParent).every((e) => e.getBoundingClientRect().right <= w.right + 1) && document.documentElement.scrollWidth <= innerWidth; })()"))
        c.shot(f"side-phone-{w}")
        c.js("setSide(false)"); time.sleep(0.3)
    # ── Updated, and the strip on a phone ──
    c.js("paintUpdate({ state: 'current' }); paintNews({ news: [1] })")
    news = lambda: c.js("(() => { const b = document.querySelector('.banner.news'); return b.hidden ? null : [b.offsetHeight, b.innerText.replace(/\\s+/g, ' ').trim()]; })()")
    strip = lambda: c.js("document.querySelector('#alerts .alert-list').innerText")
    size(390, 844, True)
    check("on Home the update is one 44px line", news() == [44, "Updated. See what's new"], news())
    c.js("location.hash = '#/p/s-alder'"); time.sleep(1)
    check("and nowhere else", news() is None, news())
    check("a project's Overview lists its own question, so the strip names only another project's", "Port for the preview" in strip() and "Stop the double charge" not in strip(), strip())
    c.js("location.hash = '#/p/s-alder/memory'"); time.sleep(1)
    check("on its other tabs the strip names it", "Stop the double charge" in strip(), strip())

    size(1440, 900)
    check("no script errors", not c.errors, c.errors[:5])
except Exception as error:
    import traceback
    traceback.print_exc()
    check("the run went to its end", False, repr(error))
finally:
    try:
        api("PUT", "/api/settings", {"feature_inbox": inbox_was if inbox_was is not None else True}) if "inbox_was" in globals() else None
        chrome.terminate()
        chrome.wait()
        shutil.rmtree(profile, ignore_errors=True)
    finally:
        left = remove_project(NAME)
        check("the throwaway project is gone", not left, left)
        check("launchd's folder holds what it held before", launchd_jobs() == launchd_before)
print(f"--- failures: {failures}")
sys.exit(1 if failures else 0)
