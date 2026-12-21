#!/usr/bin/env python3
"""One inbox for everything that waits on you, end to end, in headless Chrome (ui/inbox.js).

- A bell on the sidebar's top row carries the sidebar's one count: what needs you (questions, permissions, errors) in
  rose, and only when nothing does, the finished work unread in the calm colour. The bell, Home's heading and the status
  line say one number. Home's row has no count, and the foot card stays away: the bell says it.
- On Home the bell opens no panel: Home is the inbox's home, and the bell takes the focus to its first waiting row. Off
  Home (or with g i) it opens a modal panel over the sidebar: Home's own rows (a question answered in place by Home's
  sheet, a finish with Mark read), Mark all read, and the filters All, Needs you, Finished only once the list is long.
  Opening a finish goes to its session, which reads it. Empty, it says so in one line. Notices' Recent opens it on Finished.
- Home leads with the same list, in the same order. Esc closes and gives the focus back; Tab stays in it.
- In the rail the bell is a rail item, and the panel opens beside the rail, level with it. A phone has no bell and no
  Inbox tab: the bottom bar's Home carries the one count, and Home's finished rows keep Mark read in a place of its own.
- Settings › Features › Inbox off: no bell, and Home's count comes back.
- No overflow or cut text at a desk, in two and four panes, at 600 px and on a phone; 44 px targets on a phone; the
  light theme; reduced motion; no script errors.

What each plain-terminal session is doing is laid over the real /api/state in the page (as attend_check does); read
marks and settings go to the real server and are put back. Runs against a second instance (tests/instance.py).
Everything made is removed.
Run: /usr/bin/python3 tests/inbox_check.py <folder-for-screenshots>
"""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, NAME, TMUX, WRITE, quiet_alert, remove_project, sweep
from instance import PORT as HUB_PORT
import hub_data as hub

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-inbox.")); OUT.mkdir(parents=True, exist_ok=True)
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
    data.projects.forEach((p) => { if (!p.name.startsWith("hub-test-")) { p.needs = 0; p.waits = {}; p.latest = null; } });  // what this Mac's own projects ask isn't counted here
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


BELL = "#side .brand .inbox-bell"
badge = lambda c: c.js("(() => { const b = document.querySelector('.inbox-bell .inbox-n'); return b ? [b.textContent, b.classList.contains('loud')] : null; })()")
opened = lambda c: c.js("!!document.querySelector('.inbox-panel')")
chips = lambda c: c.js("[...document.querySelectorAll('.inbox-panel .inbox-chips:not([hidden]) button')].map((b) => b.innerText.replace(/\\s+/g, ' ').trim())")
navs = lambda c, scope: c.js(f"[...document.querySelectorAll({json.dumps(scope)})].map((e) => e.dataset.nav)")
INSIDE = "(() => { const p = document.querySelector('.inbox-panel'); if (!p) return null; const r = p.getBoundingClientRect(); return r.left >= 0 && r.top >= 0 && r.right <= innerWidth + 0.5 && r.bottom <= innerHeight + 0.5; })()"
PANEL = ".inbox-panel *"
profile = tempfile.mkdtemp(prefix="hub-chrome.")
chrome = None
pages = []
sweep()
held = api("GET", "/api/settings")["values"]
kept_settings = {k: held.get(k) for k in ("feature_inbox", "feature_mark_done", "notify_done", "notify_needs", "sidebar_order", "theme")}
try:
    chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for word in ("welcome", "tour"):  # the first visit's welcome and tour would open over the page
        api("POST", f"/api/settings/{word}", {})
    made = api("POST", "/api/projects", {"name": NAME})
    check("a throwaway project is made", made.get("name") == NAME, made)
    quiet_alert(NAME)
    put({"feature_inbox": True, "feature_mark_done": True, "notify_done": "off", "notify_needs": "off", "sidebar_order": "project"})
    ids = []
    for word in ("Asks to push the release", "Deploy to staging", "Changelog by month", "Search index speed-up", "Builds the docs site", "Extra one", "Extra two", "Extra three"):
        sid = api("POST", "/api/sessions", {"project": NAME, "tasks": [], "isolate": False, "kind": "shell"})["ids"][0]
        api("POST", f"/api/sessions/{sid}/rename", {"title": word})
        ids.append(sid)
    ASK, ERR, FIN1, FIN2, WORK = ids[:5]
    EXTRA = ids[5:]
    api("POST", "/api/reads", {"marks": {sid: None for sid in ids}})
    waited(chrome_up, 15)
    STATES = {ASK: {"state": "needs", "asking": "Allow Bash: git push origin release?"}, ERR: {"state": "error", "error": "The API stopped this turn: 529 Overloaded."},
              FIN1: {"state": "finished", "said": "Grouped the entries by month, newest first, and linked each release to its tag on the hosting service."},
              FIN2: {"state": "finished", "said": "The index builds in 40 s now."}, WORK: {"state": "working"}}

    def lay(c, extra=None):
        c.js("localStorage.removeItem('test.fake')")
        for sid, fields in {**STATES, **(extra or {})}.items():
            fake(c, sid, fields)
        c.poll(2)

    desk = page_of(1440, 900, False)
    pages.append(desk)
    lay(desk)
    check("the page loads inbox.js", desk.js("!!window.hubInbox"))
    tally = lambda c: c.js("(() => { const t = document.querySelector('#status [data-key=tally-need]'); return t ? parseInt(t.textContent) : 0; })()")
    heading = lambda c: c.js("(() => { const t = document.querySelector('.home .rv-line'); return t ? parseInt(t.textContent) || 0 : null; })()")

    # ── The bell: what needs you, in rose; the finished work only when nothing needs you ──
    check("a bell sits on the sidebar's top row", waited(lambda: desk.js(f"!!document.querySelector('{BELL}')"), 6))
    check("its number is what needs you (a question and an error), rose, not the finished work too", waited(lambda: badge(desk) == ["2", True], 6), badge(desk))
    check("the bell and Home's heading say one number", waited(lambda: heading(desk) == 2, 6), [badge(desk), heading(desk)])
    check("the status bar has no needs-you count with the inbox on", tally(desk) == 0 and desk.js("!document.querySelector('#status .need')"), tally(desk))
    label = desk.js(f"document.querySelector('{BELL}').getAttribute('aria-label')")
    check("on Home its name says where it goes and what waits, an error counted with what needs you", label == "Go to what needs you: 2 need you, 2 finished", label)
    check("Home's row has no count of its own: the sidebar has one number", desk.js("!document.querySelector('#side [data-key=\"home\"] .count')"))
    desk.js("document.querySelector('.side-list').scrollTop = 9999"); time.sleep(0.5)
    check("and no card at the foot, even with the row out of sight", desk.js("!document.querySelector('#alerts .alert')"))
    desk.js("document.querySelector('.side-list').scrollTop = 0")
    desk.shot("desk-bell")

    # ── On Home, the bell doesn't cover Home: it takes you to Home's first waiting row ──
    desk.click(BELL)
    time.sleep(0.4)
    check("on Home the bell opens no panel", not opened(desk))
    check("it takes the focus to Home's first waiting row", desk.js("!!(document.activeElement && document.activeElement.closest('#view .hm-main .hm-needs > [data-nav]'))"), desk.js("document.activeElement.outerHTML.slice(0, 80)"))
    check("and the row it lands on gets a brief wash", desk.js("!!document.querySelector('#view .hm-needs > .hm-found')") or desk.js("matchMedia('(prefers-reduced-motion: reduce)').matches"))

    # ── The panel (g i on Home still opens it, as anywhere) ──
    desk.js("hubInbox.open()")
    check("asked for, the inbox opens", waited(lambda: opened(desk), 4))
    check("as a modal dialog named Inbox, the bell says it is open", desk.js("(() => { const p = document.querySelector('.inbox-panel'); return p.getAttribute('role') === 'dialog' && p.getAttribute('aria-modal') === 'true' && document.getElementById(p.getAttribute('aria-labelledby')).textContent === 'Inbox'; })()")
          and desk.js(f"document.querySelector('{BELL}').getAttribute('aria-expanded')") == "true")
    check("over the sidebar, inside the window", desk.js(INSIDE) and desk.js("document.querySelector('.inbox-panel').getBoundingClientRect().left < document.querySelector('#side').getBoundingClientRect().right"))
    check("a short list has no filters", chips(desk) == [], chips(desk))
    check("what needs you is Home's own list, its first one open to answer in place", waited(lambda: desk.js(f"!!document.querySelector('.inbox-panel .hm-needs .hm-ask[data-sid=\"{ASK}\"], .inbox-panel .hm-needs .hm-ask[data-sid=\"{ERR}\"]')"), 6))
    check("the error is in it", desk.js(f"!!document.querySelector('.inbox-panel [data-nav=\"{ERR}\"]')"))
    check("finished work unread is in it, newest first, each with Mark read", navs(desk, ".inbox-panel .inbox-done [data-nav]") in ([FIN1, FIN2], [FIN2, FIN1]) and desk.js("[...document.querySelectorAll('.inbox-panel .inbox-done .q-act')].every((b) => b.textContent === 'Mark read')"), navs(desk, ".inbox-panel .inbox-done [data-nav]"))
    check("the working session isn't", desk.js(f"!document.querySelector('.inbox-panel [data-nav=\"{WORK}\"]')"))
    check("Mark all read is offered", desk.js("!!document.querySelector('.inbox-panel [data-key=\"inbox-read-all\"]')"))
    check("nothing in it is wide or cut", not overflow(desk, PANEL), overflow(desk, PANEL))
    desk.shot("desk-inbox")
    home = navs(desk, "#view .hm-needs:not(.inbox-done) > [data-nav]")
    inbox = navs(desk, ".inbox-panel .hm-needs:not(.inbox-done) > [data-nav]")
    check("Home leads with the same list, in the same order", home and home == inbox, [home, inbox])

    # ── Filters: All, Needs you (errors with it), Finished; only once the list is long ──
    lay(desk, {x: {"state": "finished", "said": f"Extra finish {i}."} for i, x in enumerate(EXTRA)})
    check("seven rows or more: the filters show, an error counted under Needs you", waited(lambda: chips(desk) == ["All 7", "Needs you 2", "Finished 5"], 6), chips(desk))
    check("the bell still says what needs you, not the finished work", badge(desk) == ["2", True], badge(desk))
    desk.click('.inbox-panel [data-key="inbox-f:needs"]')
    check("Needs you shows the question and the error, no finished work", waited(lambda: sorted(navs(desk, ".inbox-panel .hm-needs:not(.inbox-done) > [data-nav]")) == sorted([ASK, ERR]) and not navs(desk, ".inbox-panel .inbox-done [data-nav]"), 4), navs(desk, ".inbox-panel [data-nav]"))
    desk.click('.inbox-panel [data-key="inbox-f:finished"]')
    check("Finished shows the finished work alone", waited(lambda: not navs(desk, ".inbox-panel .hm-needs:not(.inbox-done) > [data-nav]") and len(navs(desk, ".inbox-panel .inbox-done [data-nav]")) == 5, 4))
    check("the filter in use says so", desk.js("document.querySelector('.inbox-panel [data-key=\"inbox-f:finished\"]').getAttribute('aria-pressed')") == "true")
    desk.click('.inbox-panel [data-key="inbox-f:all"]')
    desk.shot("desk-filters")
    lay(desk)
    check("short again, the filters go", waited(lambda: chips(desk) == [], 4), chips(desk))

    # ── Mark read, Mark all read ──
    desk.click(f'.inbox-panel .inbox-done [data-nav="{FIN2}"] .q-act')
    check("Mark read reads it, on the server", waited(lambda: state_part("reads").get(FIN2), 5))
    check("and it leaves the inbox; the bell keeps what needs you, its name one finished fewer", waited(lambda: not desk.js(f"!!document.querySelector('.inbox-panel [data-nav=\"{FIN2}\"]')") and badge(desk) == ["2", True] and "1 finished" in desk.js(f"document.querySelector('{BELL}').getAttribute('aria-label')"), 4), badge(desk))
    api("POST", "/api/reads", {"marks": {FIN2: None}}); desk.poll(2)
    check("marked unread elsewhere, it is back", waited(lambda: desk.js(f"!!document.querySelector('.inbox-panel [data-nav=\"{FIN2}\"]')"), 5))
    desk.click('.inbox-panel [data-key="inbox-read-all"]')
    check("Mark all read reads every finish", waited(lambda: state_part("reads").get(FIN1) and state_part("reads").get(FIN2), 5))
    check("and Mark all read goes", waited(lambda: desk.js("!document.querySelector('.inbox-panel [data-key=\"inbox-read-all\"]') && !document.querySelector('.inbox-panel .inbox-done [data-nav]')"), 4))
    desk.key("Escape")
    check("Esc closes it", waited(lambda: not opened(desk), 3))

    # ── Off Home the bell opens it; Esc, focus, Tab ──
    desk.js("location.hash = '#/sessions'"); time.sleep(0.8)
    desk.click(BELL)
    check("off Home the bell opens the inbox", waited(lambda: opened(desk), 4))
    desk.key("Escape")
    check("Esc closes it and gives the focus back to the bell", waited(lambda: not opened(desk), 3) and desk.js("document.activeElement && document.activeElement.matches('.inbox-bell')"))
    desk.key("Enter")
    check("Enter on the bell opens it again", waited(lambda: opened(desk), 3))
    for _ in range(14):
        desk.key("Tab", "Tab")
    check("Tab stays inside it", desk.js("!!document.activeElement.closest('.inbox-panel')"), desk.js("document.activeElement.outerHTML.slice(0, 80)"))
    desk.key("Escape"); time.sleep(0.3)

    # ── Only finished work waits: calm; opening one reads it ──
    api("POST", "/api/reads", {"marks": {FIN1: None}})
    lay(desk, {ASK: {"state": "working"}, ERR: {"state": "working"}})
    check("with nothing needing you, the bell shows the finished count, calm (no rose)", waited(lambda: badge(desk) == ["1", False], 6), badge(desk))
    desk.click(BELL)
    check("it opens", waited(lambda: opened(desk), 3))
    desk.click(f'.inbox-panel .inbox-done [data-nav="{FIN1}"] .q-main')
    check("opening a finish goes to its session and closes the inbox", waited(lambda: desk.js(f"location.hash.includes('{FIN1}') && !document.querySelector('.inbox-panel')"), 6), desk.js("location.hash"))
    check("visiting it reads it", waited(lambda: state_part("reads").get(FIN1), 6))
    check("nothing waits: the bell has no number, and stays", waited(lambda: badge(desk) is None and desk.js(f"!!document.querySelector('{BELL}')"), 6), badge(desk))
    desk.click(BELL)
    check("empty, it says so in one friendly line", waited(lambda: desk.js("(() => { const e = document.querySelector('.inbox-panel .inbox-empty'); return e && !e.hidden && e.textContent; })()") == "Nothing waits on you.", 4))
    desk.shot("desk-empty")
    desk.key("Escape")

    # ── Notices' Recent is the inbox's Finished ──
    desk.js("location.hash = '#/sessions'"); time.sleep(0.6)  # off the finished session, which would read it again
    api("POST", "/api/reads", {"marks": {FIN1: None, FIN2: None}})
    lay(desk)
    desk.js("recentNotices()")
    check("Recent opens the inbox on Finished: one history of what finished", waited(lambda: opened(desk) and desk.js("(document.querySelector('.inbox-panel [data-key=\"inbox-f:finished\"]') || {}).ariaPressed") == "true" and not navs(desk, ".inbox-panel .hm-needs:not(.inbox-done) > [data-nav]") and len(navs(desk, ".inbox-panel .inbox-done [data-nav]")) == 2, 5), chips(desk))
    desk.key("Escape")
    desk.js("location.hash = '#/'"); time.sleep(0.6)

    # ── g i, and Go to ──
    desk.js("document.activeElement.blur()")
    desk.key("g"); desk.key("i")
    check("g i opens the inbox", waited(lambda: opened(desk), 3))
    desk.key("Escape")
    check("Go to has Inbox", desk.js("(() => { openPalette(); const d = document.querySelector('dialog.palette'), i = d.querySelector('input'); i.value = 'inbox'; i.dispatchEvent(new Event('input')); const ok = /What waits on you/.test(d.textContent); d.close(); return ok; })()"))
    time.sleep(0.3)

    # ── Two and four panes, and the rail ──
    desk.js(f"location.hash = '#/s/{ASK},{WORK}'"); time.sleep(1.5)
    desk.click(BELL)
    check("two panes: it opens over the sidebar, inside the window, nothing cut", waited(lambda: desk.js(INSIDE), 3) and not overflow(desk, PANEL), overflow(desk, PANEL))
    desk.shot("two-inbox")
    desk.key("Escape")
    desk.js(f"location.hash = '#/s/{ASK},{WORK},{FIN1},{FIN2}'"); time.sleep(1.8)
    desk.click(BELL)
    check("four panes: the same, as the inbox is the sidebar's, not a pane's", waited(lambda: desk.js(INSIDE), 3) and not overflow(desk, PANEL), overflow(desk, PANEL))
    desk.shot("four-inbox")
    desk.key("Escape")
    desk.js("setRail(true)"); time.sleep(0.6)
    rail = desk.js("(() => { const b = document.querySelector('#side .inbox-bell.rail-item'); return b && { n: (b.querySelector('.inbox-n') || {}).textContent, home: !!document.querySelector('#side [data-key=\"home\"] .rail-count') }; })()")
    check("in the rail the bell is a rail item with its number, and Home has no mark of its own", rail and rail["n"] and not rail["home"], rail)
    desk.click("#side .inbox-bell.rail-item")
    beside = "(() => { const p = document.querySelector('.inbox-panel'), b = document.querySelector('#side .inbox-bell.rail-item'); if (!p || !b) return null; const r = p.getBoundingClientRect(), s = b.getBoundingClientRect(); return r.left >= document.querySelector('#side').getBoundingClientRect().right && Math.abs(r.top - s.top) <= 1; })()"
    check("and opens beside the rail, level with its bell, which stays in sight", waited(lambda: desk.js(INSIDE) and desk.js(beside), 3), desk.js(beside))
    desk.shot("rail-inbox")
    desk.key("Escape")
    desk.js("setRail(false)")
    desk.js("location.hash = '#/'"); time.sleep(0.6)
    check("no script errors at a desk", not desk.errors, desk.errors[:3])

    # ── A phone, and a narrow window: Home is the inbox, its tab carries the one count ──
    api("POST", "/api/reads", {"marks": {FIN1: None, FIN2: None}})  # the four panes read them
    for (w, hgt) in ((390, 844), (600, 900)):
        phone = page_of(w, hgt, w < 500)
        pages.append(phone)
        lay(phone)
        bar = phone.js("[...document.querySelectorAll('#phone-bar .pb-item')].map((e) => e.dataset.key)")
        check(f"{w}: the bottom bar leads with Home, and has no Inbox tab", bar[:2] == ["pb:home", "pb:sessions"] and "pb:inbox" not in bar, bar)
        nums = phone.js("[...document.querySelectorAll('#phone-bar .pb-badge')].map((b) => [b.closest('.pb-item').dataset.key, b.textContent, b.classList.contains('calm')])")
        check(f"{w}: one count, on Home: what needs you, rose", nums == [["pb:home", "2", False]], nums)
        check(f"{w}: no bell on a phone", phone.js("!document.querySelector('.inbox-bell')"))
        phone.js("location.hash = '#/sessions'"); time.sleep(0.5)
        phone.js("hubInbox.open()")
        check(f"{w}: asking for the inbox goes to Home, with no panel over it", waited(lambda: phone.js("location.hash") in ("#/", "") and not opened(phone), 4), phone.js("location.hash"))
        if w < 500:  # a touch screen: no hover to bring Mark read, so it has a place of its own (a narrow window with a mouse shows it on hover)
            rows = waited(lambda: phone.js("document.querySelectorAll('.hm-done .qrow .q-act').length"), 6)
            check(f"{w}: Home's finished rows each have Mark read in sight", rows == 2 and phone.js("[...document.querySelectorAll('.hm-done .qrow .q-act')].every((b) => getComputedStyle(b).visibility === 'visible')"), rows)
            over = phone.js("[...document.querySelectorAll('.hm-done .qrow')].filter((r) => r.querySelector('.q-act')).map((r) => { const a = r.querySelector('.q-act').getBoundingClientRect(), m = r.querySelector('.q-main').getBoundingClientRect(), t = r.querySelector('.q-meta').getBoundingClientRect(); return a.left < m.right - 0.5 || (t.width && a.left < t.right - 0.5); }).filter(Boolean).length")
            check(f"{w}: Mark read has its own place: no words lie under it", over == 0, over)
        check(f"{w}: nothing on Home is wide or cut, and the page doesn't scroll sideways", not overflow(phone, ".hm-main *") and phone.js("document.documentElement.scrollWidth <= innerWidth"), overflow(phone, ".hm-main *"))
        small = small_targets(phone, ".hm-done .q-act, #phone-bar .pb-item" if w < 500 else "#phone-bar .pb-item")
        check(f"{w}: Mark read and the bar's tabs take a 44 px touch", not small, small)
        phone.shot(f"phone-{w}-home")
        check(f"{w}: no script errors", not phone.errors, phone.errors[:3])

    # ── Light theme, reduced motion ──
    put({"theme": "light"})
    light = page_of(1440, 900, False, light=True, reduce=True, hash_="#/sessions")
    pages.append(light)
    lay(light)
    check("the light theme is on", waited(lambda: light.js("document.documentElement.dataset.theme === 'light'"), 5))
    light.click(BELL)
    check("reduced motion: the inbox is simply there", waited(lambda: opened(light), 3) and light.js("document.querySelector('.inbox-panel').getAnimations().filter((a) => a.effect.getTiming().duration > 1).length") == 0)
    contrast = light.js("""(() => { const lum = (c) => { const [r, g, b] = c.match(/\\d+(\\.\\d+)?/g).slice(0, 3).map(Number).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
      const e = document.querySelector('.inbox-panel .q-line') || document.querySelector('.inbox-panel h2'), a = lum(getComputedStyle(e).color), b = lum(getComputedStyle(document.querySelector('.inbox-panel')).backgroundColor); return Math.round(100 * (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)) / 100; })()""")
    check("light theme: its quietest text reads (4.5:1 or more)", contrast and contrast >= 4.5, contrast)
    light.shot("light-inbox")
    light.key("Escape")
    put({"theme": kept_settings["theme"] or "dark"})

    # ── The switch ──
    put({"feature_inbox": False})
    desk.settle(); time.sleep(0.6)
    check("Inbox off: no bell", waited(lambda: desk.js("!document.querySelector('.inbox-bell')"), 5))
    check("and Home's row counts what needs you again", waited(lambda: desk.js("!!document.querySelector('#side [data-key=\"home\"] .count')"), 5))
    phone.settle(); time.sleep(0.6)
    bar = phone.js("[...document.querySelectorAll('#phone-bar .pb-item')].map((e) => e.dataset.key)")
    check("and the phone's Home tab stays first", bar and bar[0] == "pb:home" and "pb:inbox" not in bar, bar)
    put({"feature_inbox": True})
    desk.settle()
    check("on again, the bell is back", waited(lambda: desk.js("!!document.querySelector('.inbox-bell')"), 5))
    check("no script errors", not desk.errors and not light.errors, (desk.errors + light.errors)[:3])
finally:
    put({k: v for k, v in kept_settings.items() if v is not None})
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
    shutil.rmtree(profile, ignore_errors=True)
    check("the throwaway project is gone", not left, left)
print(f"\n{'All passed' if not failures else f'{failures} failed'}. Screenshots in {OUT}")
sys.exit(1 if failures else 0)
