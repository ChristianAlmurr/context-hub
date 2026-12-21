#!/usr/bin/env python3
"""The status ring (Settings › Appearance › Status ring, a preview, off by default; ringMark in ui/app.js), end to end, in
headless Chrome.

- Off (the default): no ring anywhere; the orbs show as they always did.
- On: one ring for every session mark, in the sidebar, Home, the tabs, a pane's head and strip, the crew (tiles, the
  workflow's progress, the loop's time) and the phone's top bar (leading the line under the name, in the word's place). Each state has its shape and its colour: idle an empty
  ring; working a ring with the orb inside (held still: the orb moves; without an orb the ring breathes); needs you a filled rose disc; finished unread a ring with a
  check; read the check alone, faint; an error a ring with a cross; ended a broken ring; progress an arc that fills.
- A pane under 420 px lets the strip's word go: the ring, named with that word, says it.
- No overflow or cut text at a desk, in two and four panes and on a phone; the light theme has its own colours;
  reduced motion (the system's, or the hub's own setting) stops the breathing; no script errors.
- Off again, the orbs are back and no ring is left.

States are laid over the real /api/state in the page (as inbox_check does); one Claude session is a fake (a transcript
and a screen in tmux, as attend_check makes) so it has a strip and a crew. Settings go to the real server and are put
back. Runs against a second instance (tests/instance.py). Everything made is removed.
Run: /usr/bin/python3 tests/ring_check.py <folder-for-screenshots>
"""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, NAME, TMUX, WRITE, quiet_alert, remove_project, sweep
from instance import PORT as HUB_PORT
import hub_data as hub
import crew_fixture as fx

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-ring.")); OUT.mkdir(parents=True, exist_ok=True)
HERE = Path(__file__).resolve().parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("HUB_CDP_PORT", "9349"))
failures = 0

# Laid over /api/state in the page: each session's fields from localStorage "test.fake", and a new `at` on every answer.
FAKE = """(() => {
  window.EventSource = undefined;  // the live stream would bring the real state past this overlay: the page polls instead
  const real = window.fetch.bind(window);
  window.fetch = async (url, options) => {
    const answer = await real(url, options);
    if (typeof url !== "string" || !url.startsWith("/api/state") || !answer.ok) return answer;
    const data = await answer.clone().json();
    const fake = JSON.parse(localStorage.getItem("test.fake") || "{}");
    data.sessions.forEach((s) => { if (fake[s.id]) Object.assign(s, fake[s.id]); });
    if (window.manualPoll || !window.lastAt) window.lastAt = Date.now() / 1000;
    data.at = window.lastAt;
    return new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } });
  };
})();"""

# Every element in `scope` whose content is wider than its box, and every cut text (ellipsis) without its full words
# in a title or an aria-label on it or on the control it is in.
OVERFLOW = """((scope) => {
  const out = [];
  document.querySelectorAll(scope).forEach((el) => {
    if (!el.offsetParent || el.clientWidth <= 1 || el.closest('.sr-only')) return;  // gone or for a screen reader: not seen
    const cs = getComputedStyle(el);
    if (el.scrollWidth > el.clientWidth + 1 && cs.overflowX !== 'auto' && cs.overflowX !== 'scroll' && cs.textOverflow !== 'ellipsis' && el.children.length === 0)
      out.push('wide:' + el.className + ':' + el.textContent.slice(0, 40));
    if (cs.textOverflow === 'ellipsis' && el.scrollWidth > el.clientWidth + 1) {
      const named = el.closest('[title], [aria-label]');
      if (!named) out.push('cut:' + el.className + ':' + el.textContent.slice(0, 40));
    }
  });
  return out;
})"""


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:400]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1


def api(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", HUB_PORT, timeout=60)
    c.request(method, path, json.dumps(body) if body is not None else None, WRITE)
    return json.loads(c.getresponse().read() or b"{}")


def state_part(name):
    for _ in range(40):
        state = api("GET", "/api/state")
        if "sessions" in state:
            return state.get(name, {})
        time.sleep(0.5)
    return {}


def put(values):
    return api("PUT", "/api/settings", values)


def waited(test, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        value = test()
        if value:
            return value
        time.sleep(0.25)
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
        return waited(lambda: self.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e || !e.offsetParent) return null; e.scrollIntoView({{ block: 'nearest' }}); const r = e.getBoundingClientRect(); return {{x: r.left + r.width / 2, y: r.top + r.height / 2}}; }})()"), 10)

    def click(self, selector):
        b = self.at(selector)
        if not b:
            raise AssertionError(f"nothing to click at {selector}")
        self.hover(b["x"], b["y"])  # a row's own buttons answer the pointer once it is over the row
        time.sleep(0.15)
        for kind in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=kind, x=b["x"], y=b["y"], button="left", buttons=1 if kind == "mousePressed" else 0, clickCount=1)
        time.sleep(0.3)

    def hover(self, x, y):
        self.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)

    def key(self, key, code=None):
        params = {"key": key, "code": code or (f"Key{key.upper()}" if len(key) == 1 and key.isalpha() else key), "windowsVirtualKeyCode": {"Escape": 27, "Enter": 13}.get(key, ord(key.upper()) if len(key) == 1 else 0)}
        text = {"Enter": "\r"}.get(key, key if len(key) == 1 else "")
        self.call("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown", **({**params, "text": text} if text else params))
        self.call("Input.dispatchKeyEvent", type="keyUp", **params)
        time.sleep(0.2)

    def poll(self, times=1):
        for _ in range(times):
            self.js("window.manualPoll = true; tick().finally(() => { window.manualPoll = false; })")
        time.sleep(0.3)

    def settle(self):
        self.js("loadSettings()")
        time.sleep(0.5)
        self.poll()

    def menu(self):
        """The words of the open menu's items."""
        return self.js("[...document.querySelectorAll('.popup.menu [role=menuitem] .menu-text b')].map((b) => b.textContent)") or []

    def pick(self, word):
        self.js(f"[...document.querySelectorAll('.popup.menu [role=menuitem]')].find((b) => b.querySelector('.menu-text b').textContent === {json.dumps(word)}).click()")
        time.sleep(0.4)


def page_of(width, height, mobile, light=False, reduce=False, hash_="#/"):
    target = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT")))
    c = CDP(target["webSocketDebuggerUrl"])
    c.call("Page.enable"); c.call("Runtime.enable"); c.call("Network.enable")
    c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": CFG["login"]})
    c.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=2 if mobile else 1, mobile=mobile)
    if mobile:
        c.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
    c.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light" if light else "dark"}] + ([{"name": "prefers-reduced-motion", "value": "reduce"}] if reduce else []))
    c.call("Page.addScriptToEvaluateOnNewDocument", source=FAKE + "localStorage.setItem('deskView', JSON.stringify('terminal'));")
    c.call("Emulation.setFocusEmulationEnabled", enabled=True)
    c.call("Page.navigate", url=CFG["origin"] + "/" + hash_)
    waited(lambda: c.js("typeof hub !== 'undefined' && hub.ready && !!document.querySelector('#side .nav.session, #view')"), 30)
    return c


def chrome_up():
    try:
        return urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version").status == 200
    except OSError:
        return False


def fake(c, sid, fields):
    c.js(f"(() => {{ const f = JSON.parse(localStorage.getItem('test.fake') || '{{}}'); f[{json.dumps(sid)}] = {json.dumps(fields)}; localStorage.setItem('test.fake', JSON.stringify(f)); }})()")


def kind(c, sid):
    return c.js(f"attentionKind(session({json.dumps(sid)}))")


def overflow(c, scope):
    return c.js(f"{OVERFLOW}({json.dumps(scope)})")


def small_targets(c, scope):
    return c.js(f"[...document.querySelectorAll({json.dumps(scope)})].filter((e) => e.offsetParent && !e.closest('[inert]')).map((e) => [e.dataset.key || e.className || e.textContent.slice(0, 20), e.getBoundingClientRect()]).filter(([, r]) => r.width && (r.height < 43.5 || r.width < 43.5)).map(([k, r]) => [k, Math.round(r.width), Math.round(r.height)])")



# One ring's facts: its kind, the parts that show, its colour and size, whether the orb sits in it and whether it breathes.
RING = """((sel) => { const r = typeof sel === 'string' ? document.querySelector(sel) : sel; if (!r) return null;
  const vis = (c) => { const e = r.querySelector('.rg-' + c); return !!e && getComputedStyle(e).display !== 'none'; };
  const arc = r.querySelector('.rg-arc'), box = r.getBoundingClientRect();
  return { kind: [...r.classList].filter((c) => c.startsWith('rk-')).sort().join(' '), parts: ['track', 'arc', 'fill', 'pip', 'check', 'cross'].filter(vis),
    color: getComputedStyle(r).color, size: Math.round(box.width), orb: !!r.querySelector('svg.orb'), breathing: arc.getAnimations().length > 0,
    label: r.getAttribute('aria-label'), dashed: getComputedStyle(r.querySelector('.rg-track')).strokeDasharray !== 'none', p: r.style.getPropertyValue('--p'),
    shown: !!r.offsetParent || getComputedStyle(r).display !== 'none' && box.width > 0 }; })"""
TOKEN = "((name) => { const p = document.createElement('span'); p.style.color = `var(${name})`; document.body.append(p); const c = getComputedStyle(p).color; p.remove(); return c; })"


def ring(c, sel):
    return c.js(f"{RING}({json.dumps(sel)})")


def token(c, name):
    return c.js(f"{TOKEN}({json.dumps(name)})")


def made(c, state, opts="{}"):
    """A ring made by ringMark alone, in a box of its own on the page, for the states no row here is in."""
    return c.js(f"(() => {{ const box = document.getElementById('ring-test') || document.body.appendChild(Object.assign(document.createElement('div'), {{ id: 'ring-test' }})); const r = ringMark({json.dumps(state)}, {opts}); box.replaceChildren(r); return {RING}(r); }})()")


ROW = lambda sid: f'#side .side-row[data-sid="{sid}"] .ring'
folder = Path(tempfile.mkdtemp(prefix="ring-check.", dir=f"/private/tmp/claude-{os.getuid()}"))
crew_sid = os.urandom(4).hex()
screen = folder / "screen.txt"
screen.write_text((HERE / "screens" / "named-working.txt").read_text())


def make_crew(sid, title):
    meta = {"id": sid, "project": NAME, "repo": str(folder), "folder": str(folder), "title": title, "kind": "claude", "created": time.time() - 1800}
    hub.META.mkdir(parents=True, exist_ok=True)
    (hub.META / f"{sid}.json").write_text(json.dumps(meta))
    fx.write(hub.RECORDS / sid)
    loop = f"while :; do clear; cat {screen}; sleep 2; done # claude"
    subprocess.run(TMUX + ["-f", str(HERE.parent / "tmux.conf"), "new-session", "-d", "-x", "120", "-y", "40", "-s", f"hub-{sid}", "sh", "-c", loop], check=True)


profile = tempfile.mkdtemp(prefix="hub-chrome.")
chrome = None
pages = []
sweep()
held = api("GET", "/api/settings")["values"]
kept_settings = {k: held.get(k) for k in ("feature_ring", "feature_crew", "feature_inbox", "notify_done", "notify_needs", "sidebar_order", "theme", "reduce_motion")}
try:
    check("the status ring is off by default", held.get("feature_ring") is False and api("GET", "/api/settings")["values"].get("feature_ring") is False, held.get("feature_ring"))
    chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    made_p = api("POST", "/api/projects", {"name": NAME})
    check("a throwaway project is made", made_p.get("name") == NAME, made_p)
    quiet_alert(NAME)
    put({"feature_ring": False, "feature_crew": True, "notify_done": "off", "notify_needs": "off", "sidebar_order": "project", "reduce_motion": "system"})
    ids = []
    for word in ("Asks to push the release", "Changelog by month", "Search index speed-up", "Deploy to staging", "Spare shell"):
        sid = api("POST", "/api/sessions", {"project": NAME, "tasks": [], "isolate": False, "kind": "shell"})["ids"][0]
        api("POST", f"/api/sessions/{sid}/rename", {"title": word})
        ids.append(sid)
    ASK, FIN1, FIN2, ERR, IDLE = ids
    make_crew(crew_sid, "Writes the release notes")
    CREW = crew_sid
    api("POST", "/api/reads", {"marks": {sid: None for sid in ids}})
    waited(chrome_up, 15)
    STATES = {ASK: {"state": "needs", "asking": "Allow Bash: git push origin release?"}, ERR: {"state": "error", "error": "The API stopped this turn: 529 Overloaded."},
              FIN1: {"state": "finished", "said": "Grouped the entries by month, newest first."}, FIN2: {"state": "finished", "said": "The index builds in 40 s now."}, CREW: {"state": "working", "orb": "working"}}

    def lay(c, extra=None):
        c.js("localStorage.removeItem('test.fake')")
        for sid, fields in {**STATES, **(extra or {})}.items():
            fake(c, sid, fields)
        c.poll(2)

    desk = page_of(1440, 900, False)
    pages.append(desk)
    lay(desk)
    waited(lambda: desk.js(f"!!document.querySelector('#side .side-row[data-sid=\"{CREW}\"]')"), 15)

    # ── Off: nothing changes ──
    check("off: no ring anywhere", desk.js("document.querySelectorAll('.ring').length") == 0)
    check("off: the sidebar's rows have their orbs, as ever", desk.js("document.querySelectorAll('#side .side-row svg.orb').length") >= 5)
    desk.shot("off-desk")

    # ── On ──
    put({"feature_ring": True})
    desk.settle()
    check("on: the sidebar's rows take the ring", waited(lambda: desk.js("document.querySelectorAll('#side .side-row .ring').length") >= 6, 6), desk.js("document.querySelectorAll('#side .side-row .ring').length"))
    desk.js("setRead([" + json.dumps(FIN2) + "], true)"); desk.poll()
    check("every orb in the sidebar sits inside a ring", waited(lambda: desk.js("[...document.querySelectorAll('#side svg.orb')].every((o) => o.closest('.ring'))"), 4))
    expect = [
        ("needs you: a filled rose disc", ASK, "rk-need", ["fill", "pip"], "--trouble"),
        ("finished, unread: a ring with a check", FIN1, "rk-done", ["track", "check"], "--done"),
        ("finished and read: the check alone, faint", FIN2, "rk-done", ["check"], "--faint"),
        ("an error: a ring with a cross, rose", ERR, "rk-error", ["track", "cross"], "--trouble"),
        ("idle: an empty ring, faint", IDLE, "rk-idle", ["track"], "--faint"),
    ]
    for label, sid, kind_, parts, colour in expect:
        r = waited(lambda: (lambda x: x if x and x["kind"] == kind_ and x["parts"] == parts else None)(ring(desk, ROW(sid))), 6) or ring(desk, ROW(sid))
        check(f"sidebar, {label}", r and r["kind"] == kind_ and r["parts"] == parts and r["color"] == token(desk, colour) and not r["orb"], [r, token(desk, colour)])
    w = waited(lambda: (lambda x: x if x and x["kind"] == "rk-work" else None)(ring(desk, ROW(CREW))), 10) or ring(desk, ROW(CREW))
    check("sidebar, working: a ring with the pixel orb inside, held still (the orb moves: one motion, not two)", w and w["kind"] == "rk-work" and w["parts"] == ["track", "arc"] and w["orb"] and not w["breathing"] and w["color"] != token(desk, "--faint"), w)
    bare = made(desk, "working", "{ orb: false }")
    check("a working ring with no orb in it (a crew tile's) breathes", bare and bare["kind"] == "rk-work" and not bare["orb"] and bare["breathing"], bare)
    check("rows' rings are 16 px, named for a screen reader", all((ring(desk, ROW(x)) or {}).get("size") == 16 for x in ids + [CREW]) and (ring(desk, ROW(ASK)) or {}).get("label") == "Needs you")
    gone = made(desk, "ended")
    check("ended: a broken ring", gone and gone["kind"] == "rk-off" and gone["parts"] == ["track"] and gone["dashed"], gone)
    prog = made(desk, "working", "{ progress: 0.5, orb: false }")
    dash = desk.js("getComputedStyle(document.querySelector('#ring-test .rg-arc')).strokeDasharray")
    check("progress: the arc fills to its share", prog and "rk-progress" in prog["kind"] and prog["p"] == "0.500" and "50" in dash.split(",")[0], [prog, dash])
    shapes = desk.js("['working', 'needs', 'finished', 'error', 'idle', 'ended'].map((s) => { const r = ringMark(s, { orb: false }); document.getElementById('ring-test').replaceChildren(r); return [...r.querySelectorAll('svg > *')].filter((e) => getComputedStyle(e).display !== 'none').map((e) => e.getAttribute('class') + (getComputedStyle(e).strokeDasharray !== 'none' && e.matches('.rg-track') ? ':dash' : '')).join(' '); })")
    check("every state has a shape of its own, not only a colour", len(set(shapes)) == 6, shapes)
    desk.js("document.getElementById('ring-test').remove()")
    home_rings = desk.js("[...document.querySelectorAll('#view .qrow > .row-orb')].map((o) => !!o.querySelector(':scope > .ring')).filter((x) => !x).length")
    check("Home's rows take the ring too", desk.js("document.querySelectorAll('#view .qrow .row-orb > .ring').length") >= 3 and home_rings == 0, home_rings)
    check("Home's question is the rose disc", desk.js(f"!!document.querySelector('#view [data-nav=\"{ASK}\"] .ring.rk-need')"))
    check("nothing in the sidebar is wide or cut", not overflow(desk, "#side .side-row *"), overflow(desk, "#side .side-row *"))
    desk.shot("on-desk-home")

    # ── A pane: the strip's ring, the head's ring, the crew ──
    desk.js(f"location.hash = '#/s/{CREW}'"); time.sleep(1.5)
    strip = waited(lambda: ring(desk, ".pane-strip .orb-slot > .ring"), 10)
    word = desk.js("(document.querySelector('.pane-strip .strip-word') || {}).textContent")
    check("the strip's mark is the ring, named with the strip's word", strip and strip["kind"] == "rk-work" and strip["label"] == word and strip["orb"], [strip, word])
    check("the head's own ring stands down while the strip shows", desk.js("(() => { const r = document.querySelector('.pane-top .head-ring'); return !r || getComputedStyle(r).display === 'none'; })()"))
    loop = waited(lambda: ring(desk, ".crew-strip .crew-chip.loop .ring"), 8)
    check("the crew pill's loop is the ring's drawing, its arc the time left", loop and "rk-progress" in loop["kind"] and 0 < float(loop["p"] or 0) <= 1, loop)
    desk.click('[data-key="view-crew"]')
    tiles = waited(lambda: desk.js("document.querySelectorAll('.crew-tile header > .ring').length"), 8)
    check("crew tiles mark their state with the ring", tiles and tiles >= 2 and desk.js("!document.querySelector('.crew-tile header > .dot')"), tiles)
    flow = waited(lambda: ring(desk, ".crew-flow header > .ring"), 6)
    check("a running workflow's ring fills with its agents done (1 of 3)", flow and "rk-progress" in flow["kind"] and abs(float(flow["p"] or 0) - 0.333) < 0.01 and flow["label"] == "1 of 3 agents finished", flow)
    check("nothing in the head or the crew is wide or cut", not overflow(desk, ".pane-top *") and not overflow(desk, ".crew-tile *"), overflow(desk, ".pane-top *") + overflow(desk, ".crew-tile *"))
    desk.shot("on-desk-crew")
    desk.click('[data-key="view"]')

    # ── Two panes, four, and a pane under 420 px ──
    desk.js(f"location.hash = '#/s/{CREW},{ASK}'"); time.sleep(1.5)
    head = waited(lambda: (lambda x: x if x and x["shown"] else None)(ring(desk, f'.pane[aria-label="Asks to push the release"] .pane-top .head-ring')), 6)
    check("two panes: a shell pane's head shows its ring (the rose disc) where the dot was", head and head["kind"] == "rk-need" and desk.js("!document.querySelector('.pane-top .dot')"), head)
    check("two panes: nothing in the heads is wide or cut", not overflow(desk, ".pane-top *"), overflow(desk, ".pane-top *"))
    desk.shot("on-two")
    desk.js(f"location.hash = '#/s/{CREW},{ASK},{FIN1},{ERR}'"); time.sleep(1.8)
    check("four panes: every head has its ring, none cut", desk.js("document.querySelectorAll('.pane-top .ring').length") >= 4 and not overflow(desk, ".pane-top *"), overflow(desk, ".pane-top *"))
    desk.shot("on-four")
    desk.call("Emulation.setDeviceMetricsOverride", width=1000, height=800, deviceScaleFactor=1, mobile=False); time.sleep(1.2)
    narrow = desk.js("(() => { const p = document.querySelector('.pane-strip:not([hidden])'); if (!p) return null; const pane = p.closest('.pane'); return { w: Math.round(pane.getBoundingClientRect().width), word: getComputedStyle(p.querySelector('.strip-word')).display, ring: !!p.querySelector('.ring[aria-label]') }; })()")
    check("a pane under 420 px: the strip's word goes, its ring (named with it) says the state", narrow and narrow["w"] < 420 and narrow["word"] == "none" and narrow["ring"], narrow)
    check("and nothing in the heads is wide or cut", not overflow(desk, ".pane-top *"), overflow(desk, ".pane-top *"))
    chips = desk.js("[...document.querySelectorAll('.pane .pane-top .proj-pill')].filter((p) => p.offsetParent).map((p) => { const t = p.querySelector('.t'); return !t || !t.offsetParent ? 'mark' : t.scrollWidth <= t.clientWidth + 1 ? 'whole' : t.clientWidth; })")
    check("four narrow panes: a project chip is whole, its mark alone, or hidden; never cut to a letter or two", all(c in ("mark", "whole") or c >= 48 for c in chips), chips)
    desk.shot("on-four-narrow")
    tabs = desk.js("[document.querySelectorAll('.tab').length, document.querySelectorAll('.tab .ring').length, document.querySelectorAll('.tab svg.orb:not(.ring svg.orb)').length]")
    check("the tabs' marks are rings too", tabs[0] == 0 or (tabs[1] >= 1 and tabs[2] == 0), tabs)
    desk.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    desk.js("location.hash = '#/'"); time.sleep(0.6)
    check("no script errors at a desk", not desk.errors, desk.errors[:3])

    # ── A phone ──
    phone = page_of(390, 844, True, hash_=f"#/s/{CREW}")
    pages.append(phone)
    lay(phone)
    top = waited(lambda: ring(phone, "#top .top-state > .top-ring > .ring"), 10)
    check("phone: the top bar's ring leads the line under the name, with the orb inside", top and top["size"] == 16 and top["kind"] == "rk-work" and top["orb"], top)
    check("phone: it says the state, so the state's word goes to screen readers only, and the name keeps its room", phone.js("(() => { const w = document.querySelector('#top .top-word'); return !!w && w.classList.contains('sr-only') && !document.querySelector('#top .top-line .ring'); })()"))
    check("phone: nothing in the top bar is wide or cut", not overflow(phone, "#top *") and phone.js("document.documentElement.scrollWidth <= innerWidth"), overflow(phone, "#top *"))
    room = phone.js("(() => { const t = document.querySelector('#top .top-switch'), bar = document.querySelector('#top'); return t && [Math.round(t.getBoundingClientRect().width), Math.round(bar.getBoundingClientRect().width), document.querySelector('#top .top-title').scrollWidth > document.querySelector('#top .top-title').clientWidth + 1]; })()")
    check("phone: the session's title gets at least half the bar, with no project chip beside it", room and room[0] * 2 >= room[1] and phone.js("[...document.querySelectorAll('#top .proj-pill')].every((e) => !e.offsetParent)"), room)
    phone.shot("on-phone-session")
    phone.js("location.hash = '#/'"); time.sleep(0.8)
    phone.js("setSide(true)"); time.sleep(0.6)
    check("phone: the drawer's rows have rings, nothing cut", phone.js("document.querySelectorAll('#side .side-row .ring').length") >= 5 and not overflow(phone, "#side .side-row *"), overflow(phone, "#side .side-row *"))
    phone.shot("on-phone-drawer")
    phone.js("setSide(false)"); time.sleep(0.4)
    n = phone.js("[document.querySelectorAll('#view .qrow > .row-orb').length, document.querySelectorAll('#view .qrow > .row-orb > .ring').length]")
    check("phone: Home's rows have rings, nothing cut", n[0] >= 2 and n[0] == n[1] and not overflow(phone, "#view .qrow *"), [n, overflow(phone, "#view .qrow *")])
    phone.shot("on-phone-home")
    check("phone: no script errors", not phone.errors, phone.errors[:3])

    # ── Light theme and reduced motion ──
    dark_rose = token(desk, "--trouble")
    put({"theme": "light"})
    light = page_of(1440, 900, False, light=True, reduce=True)
    pages.append(light)
    lay(light)
    check("the light theme is on", waited(lambda: light.js("document.documentElement.dataset.theme === 'light'"), 5))
    a = waited(lambda: ring(light, ROW(ASK)), 8)
    check("light: the rose disc takes the light theme's rose, its pip the page's ground", a and a["color"] == token(light, "--trouble") != dark_rose and light.js(f"getComputedStyle(document.querySelector('{ROW(ASK)} .rg-pip')).fill") == token(light, "--ground"), a)
    lw = made(light, "working", "{ orb: false }")
    check("reduced motion: the working ring holds still", lw and lw["kind"] == "rk-work" and not lw["breathing"], lw)
    light.js("document.getElementById('ring-test')?.remove()")
    light.shot("on-light")
    put({"theme": kept_settings["theme"] or "dark"})
    put({"reduce_motion": "on"})
    desk.settle(); time.sleep(0.4)
    check("the hub's own motion setting stops the breathing too", waited(lambda: (lambda x: x and x["kind"] == "rk-work" and not x["breathing"])(made(desk, "working", "{ orb: false }")), 5), made(desk, "working", "{ orb: false }"))
    desk.js("document.getElementById('ring-test')?.remove()")
    put({"reduce_motion": "system"})
    desk.settle()

    # ── Off again ──
    put({"feature_ring": False})
    desk.settle(); time.sleep(0.6)
    check("off again: no ring is left", waited(lambda: desk.js("document.querySelectorAll('.ring').length") == 0, 6), desk.js("[...document.querySelectorAll('.ring')].map((r) => r.parentNode.className).slice(0, 5)"))
    check("and the orbs are back", desk.js("document.querySelectorAll('#side .side-row svg.orb').length") >= 5)
    desk.js(f"location.hash = '#/s/{CREW}'"); time.sleep(1.2)
    check("the strip has its orb again", waited(lambda: desk.js("!!document.querySelector('.pane-strip .orb-slot > svg.orb')"), 6))
    check("no script errors", not desk.errors and not light.errors, (desk.errors + light.errors)[:3])
finally:
    put({k: v for k, v in kept_settings.items() if v is not None})
    if kept_settings.get("feature_ring") is None:
        put({"feature_ring": False})
    for c in pages:
        try:
            c.js("localStorage.clear()")
        except Exception:  # noqa: BLE001 — cleanup goes on
            pass
    try:
        for target in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json")):
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/close/{target['id']}")
    except OSError:
        pass
    if chrome:
        chrome.terminate()
        chrome.wait()
    waited(lambda: not chrome_up(), 10)
    left = remove_project(NAME)
    subprocess.run(TMUX + ["kill-session", "-t", f"hub-{crew_sid}"], capture_output=True)
    (hub.META / f"{crew_sid}.json").unlink(missing_ok=True)
    shutil.rmtree(hub.RECORDS / crew_sid, ignore_errors=True)
    shutil.rmtree(folder, ignore_errors=True)
    shutil.rmtree(profile, ignore_errors=True)
    check("the throwaway project is gone", not left, left)
print(f"\n{'All passed' if not failures else f'{failures} failed'}. Screenshots in {OUT}")
sys.exit(1 if failures else 0)
