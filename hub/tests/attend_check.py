#!/usr/bin/env python3
"""Attention you set yourself, end to end, in headless Chrome: Mark unread, Mark done, helpers kept out of the alerts,
and the two-notice rule.

- Mark unread and Mark done are kept on the server (POST /api/reads, POST /api/dones), so a second page (a phone)
  agrees. Both sit in a row's menu and a pane's ⋯; e and d do them on a row in the sidebar and on Home.
- A session marked done folds into "Done" in the sidebar (on Home into the Earlier fold, never Working), keeps running, and tells nothing when it
  finishes. A question, a permission prompt or an error brings it back, and lets the mark go. A session that needs you
  now can't be marked done. One you marked unread while on screen stays unread as you leave.
- The crew sheet leads with one pill per helper at work and per one that failed, failed first and the only rose; a pill
  opens that helper in Crew. The strip in the pane's head counts, and stays calm.
- Notices: two at most, the newest on top; pointing at one holds it; a click goes to its session; visiting a session
  takes its notices away.
- Settings › Features › Mark done off: no mark, no Done fold, no menu item.
- No overflow or cut text at a desk, in two panes, in four, and on a phone; 44 px targets on a phone; the light theme;
  reduced motion; no script errors.

What each plain-terminal session is doing is laid over the real /api/state in the page (as attention_check does); marks
and settings go to the real server and are put back. The crew session is a tmux pane over a made-up transcript
(tests/crew_fixture.py). Runs against a second instance (tests/instance.py). Everything made is removed.
Run: /usr/bin/python3 tests/attend_check.py <folder-for-screenshots>
"""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, NAME, TMUX, WRITE, quiet_alert, remove_project, sweep
from instance import PORT as HUB_PORT
import hub_data as hub
import crew_fixture as fx

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-attend.")); OUT.mkdir(parents=True, exist_ok=True)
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


folder = Path(tempfile.mkdtemp(prefix="attend-check.", dir=f"/private/tmp/claude-{os.getuid()}"))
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


sweep()
held = api("GET", "/api/settings")["values"]
kept_settings = {k: held.get(k) for k in ("feature_mark_done", "notify_done", "notice_time", "sidebar_order", "feature_crew", "theme")}
profile = tempfile.mkdtemp(prefix="hub-chrome.")
chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
pages = []
try:
    for word in ("welcome", "tour"):  # the first visit's welcome and tour would open over the page
        api("POST", f"/api/settings/{word}", {})
    made = api("POST", "/api/projects", {"name": NAME})
    check("a throwaway project is made", made.get("name") == NAME, made)
    quiet_alert(NAME)
    put({"feature_mark_done": True, "notify_done": "banner", "notice_time": "auto", "sidebar_order": "project", "feature_crew": True})
    ids = []
    for word in ("Report on the release notes", "Builds the site", "Asks to run the tests", "Spare shell"):
        sid = api("POST", "/api/sessions", {"project": NAME, "tasks": [], "isolate": False, "kind": "shell"})["ids"][0]
        api("POST", f"/api/sessions/{sid}/rename", {"title": word})
        ids.append(sid)
    FIN, WORK, ASK, SPARE = ids
    make_crew(crew_sid, "Crew: brief redesign")
    CREW = crew_sid
    waited(chrome_up, 15)

    # ── The server's done marks ──
    marked = api("POST", "/api/dones", {"marks": {WORK: "done"}})
    stamp = marked.get("dones", {}).get(WORK) or ""
    check("a done mark is kept on the server, stamped with the server's time", stamp.replace(".", "").isdigit() and abs(float(stamp) - time.time()) < 60, marked)
    check("and comes back with the state", state_part("dones").get(WORK) == stamp)
    check("a done mark for something that isn't a session is refused", "error" in api("POST", "/api/dones", {"marks": {"../../x": "y"}}))
    check("bringing it back takes the mark away", WORK not in api("POST", "/api/dones", {"marks": {WORK: None}}).get("dones", {}))

    desk = page_of(1440, 900, False)
    pages.append(desk)
    desk.js("localStorage.removeItem('test.fake')")
    fake(desk, FIN, {"state": "finished", "said": "The release notes are written."})
    fake(desk, WORK, {"state": "working"})
    fake(desk, ASK, {"state": "needs", "asking": "Allow Bash: npm test?"})
    fake(desk, CREW, {"state": "finished", "said": "The brief is redesigned."})
    desk.poll(2)

    # A finished row with helpers: its last line ends, with an ellipsis and its full text, before the helpers' count
    clear = desk.js(f"""(() => {{ const r = document.querySelector('#side .side-row[data-sid="{CREW}"]'), w = r && r.querySelector('.sub .what'), c = r && r.querySelector(':scope > .crew-fold');
      if (!w || !c) return null; const a = w.getBoundingClientRect(), b = c.getBoundingClientRect();
      return {{ gap: Math.round(b.left - a.right), cut: w.scrollWidth > w.clientWidth, ellipsis: getComputedStyle(w).textOverflow === 'ellipsis', full: w.getAttribute('aria-label') === w.textContent }}; }})()""")
    check("a finished row with helpers: its line stops before their count, cut with an ellipsis, its full text kept", clear and clear["gap"] >= 0 and clear["ellipsis"] and clear["full"], clear)

    # ── Mark unread ──
    desk.js(f"setRead([{json.dumps(FIN)}], true)")
    check("a read finish is quiet", waited(lambda: kind(desk, FIN) == "idle", 5), kind(desk, FIN))
    desk.click(f'#side [data-key="more:{FIN}"]')
    items = desk.menu()
    check("the row's menu offers Mark unread and Mark done for a finish you have read", "Mark unread" in items and "Mark done" in items, items)
    desk.shot("desk-row-menu")
    desk.pick("Mark unread")
    check("Mark unread makes it unread again", kind(desk, FIN) == "done")
    check("on the server, so every device agrees", waited(lambda: FIN not in state_part("reads"), 5))

    desk.js(f"location.hash = '#/s/{CREW}'")
    check("opening it reads it", waited(lambda: state_part("reads").get(CREW), 8))
    waited(lambda: desk.js("!!document.querySelector('.pane .pane-more')"), 8)
    desk.click(".pane .pane-more")
    items = desk.menu()
    check("the pane's ⋯ offers Mark unread and Mark done", "Mark unread" in items and "Mark done" in items, items)
    desk.pick("Mark unread")
    desk.poll(1)
    desk.js("location.hash = '#/'")
    time.sleep(0.8)
    check("one marked unread while on screen stays unread as you leave", CREW not in state_part("reads") and kind(desk, CREW) == "done", [state_part("reads").get(CREW), kind(desk, CREW)])
    desk.js(f"location.hash = '#/s/{CREW}'")
    check("and coming back to it reads it", waited(lambda: state_part("reads").get(CREW), 8))
    desk.js("location.hash = '#/'")
    time.sleep(0.6)

    # ── Mark done ──
    desk.click(f'#side [data-key="more:{WORK}"]')
    items = desk.menu()
    check("a working session can be marked done", "Mark done" in items and "Mark unread" not in items, items)
    desk.pick("Mark done")
    check("marked done, it is out of the way", kind(desk, WORK) == "handled")
    said = desk.js("(() => { const t = document.getElementById('toast'); return t && t.classList.contains('show') ? [t.firstChild.firstChild.textContent, (t.querySelector('.toast-act') || {}).textContent] : null; })()")
    check("a toast says Marked done, with Undo", said == ["Marked done", "Undo"], said)
    desk.js("document.querySelector('#toast .toast-act').click()")
    check("Undo takes the mark back", waited(lambda: kind(desk, WORK) != "handled" and not state_part("dones").get(WORK), 5), [kind(desk, WORK), state_part("dones").get(WORK)])
    desk.js(f"toggleDone(session('{WORK}'))")
    check("and marking it again holds", waited(lambda: kind(desk, WORK) == "handled", 4))
    time.sleep(0.4)
    check("on the server, stamped with when", waited(lambda: str(state_part("dones").get(WORK) or "").replace(".", "").isdigit(), 5), state_part("dones"))
    side = desk.js(f"(() => {{ const f = document.querySelector('#side .handled-fold'); return {{ fold: f && f.textContent, open: f && f.getAttribute('aria-expanded'), row: !!document.querySelector('#side .side-row[data-sid=\"{WORK}\"]') }}; }})()")
    check("the sidebar folds it into Done, out of the way", side["fold"] == "Done1" and side["open"] == "false" and not side["row"], side)
    home = desk.js(f"(() => {{ const w = document.querySelector('#view .hm-working [data-nav=\"{WORK}\"]'); return {{ working: !!w, handled: [...document.querySelectorAll('#view button')].some((b) => /handled/i.test(b.textContent)) }}; }})()")
    check("a done session is not in Home's Working, even while it works (the fold has it), and no word Handled", not home["working"] and not home["handled"], home)
    desk.shot("desk-handled")
    desk.js("document.querySelector('#side .handled-fold').focus()")
    desk.key("Enter")
    check("the fold opens from the keyboard, and shows it", waited(lambda: desk.js(f"!!document.querySelector('#side .side-handled .side-row[data-sid=\"{WORK}\"]') && document.querySelector('#side .handled-fold').getAttribute('aria-expanded') === 'true'"), 4))
    head = desk.js(f"(location.hash = '#/s/{WORK}', true)")
    time.sleep(1.2)
    check("a session marked done keeps running: its pane opens as ever", desk.js(f"!!document.querySelector('.pane[data-sid=\"{WORK}\"]')"))
    desk.js("location.hash = '#/'")
    time.sleep(0.5)

    # It tells nothing when it finishes
    desk.js("document.querySelectorAll('#notices .notice').forEach((n) => n.remove())")
    fake(desk, WORK, {"state": "finished", "said": "Built the site in 40 s."})
    desk.poll(3)
    check("a session marked done tells nothing when it finishes", desk.js(f"!document.querySelector('[data-notice=\"s:{WORK}\"]')") and kind(desk, WORK) == "handled", kind(desk, WORK))
    # A question brings it back, and lets the mark go
    fake(desk, WORK, {"state": "needs", "asking": "Allow Bash: rm -rf dist?"})
    desk.poll(2)
    check("a permission prompt brings it back", kind(desk, WORK) == "needs")
    check("and the done mark is let go", waited(lambda: WORK not in state_part("dones"), 6), state_part("dones"))
    fake(desk, WORK, {"state": "working", "asking": ""})
    desk.poll(1)
    check("answering it doesn't fold it away again", kind(desk, WORK) == "working")
    desk.click(f'#side [data-key="more:{ASK}"]')
    items = desk.menu()
    check("a session that needs you can't be marked done", "Mark done" not in items, items)
    desk.key("Escape")

    # Keys: d on a row in the sidebar, as on Home
    desk.js(f"document.querySelector('#side [data-key=\"s:{SPARE}\"]').focus()")
    desk.key("d")
    check("d on a sidebar row marks it done", waited(lambda: kind(desk, SPARE) == "handled", 4))
    check("and the keys stay in the sidebar", desk.js("!!document.activeElement.closest('#side')"))
    keys = desk.js("keyGroups().flatMap(([, rows]) => rows).filter(([k]) => k === 'd' || k === 'e').map(([, w]) => w)")
    check("the key sheet names e and d", any("done" in w for w in keys) and any("unread" in w for w in keys), keys)

    # A second device sees it
    phone = page_of(390, 844, True)
    pages.append(phone)
    for sid, fields in ((FIN, {"state": "finished", "said": "The release notes are written."}), (WORK, {"state": "working"}), (ASK, {"state": "needs", "asking": "Allow Bash: npm test?"}), (CREW, {"state": "finished", "said": "The brief is redesigned."})):
        fake(phone, sid, fields)
    phone.poll(2)
    check("a phone agrees: done on the desk is done there", kind(phone, SPARE) == "handled", kind(phone, SPARE))

    # Bring it back from the menu
    desk.click(f'#side [data-key="handled:{NAME}"]') if not desk.js(f"!!document.querySelector('#side .side-row[data-sid=\"{SPARE}\"]')") else None
    desk.click(f'#side [data-key="more:{SPARE}"]')
    items = desk.menu()
    check("a session marked done says Not done in its menu, with no second line", "Not done" in items and not desk.js("!!document.querySelector('.popup.menu small')"), items)
    desk.pick("Not done")
    check("Not done brings it back", kind(desk, SPARE) != "handled" and waited(lambda: SPARE not in state_part("dones"), 5))

    # ── Notices: the rule ──
    desk.js("document.querySelectorAll('#notices .notice').forEach((n) => n.remove())")
    order = desk.js("['n1', 'n2', 'n3'].forEach((k) => showNotice({ key: k, kind: 'done', title: k, line: 'A line' })), new Promise((done) => setTimeout(() => done([...document.querySelectorAll('#notices .notice:not(.leaving)')].map((n) => n.dataset.notice)), 400))")
    check("two notices at most: the newest on top pushes out the oldest", order == ["n3", "n2"], order)
    desk.js("document.querySelectorAll('#notices .notice').forEach((n) => n.remove())")
    # A question that came and went with no page open still lets the mark go: the hooks stamp when it last needed you.
    desk.js(f"toggleDone(session('{SPARE}'))")
    check("marked done again", waited(lambda: SPARE in state_part("dones"), 5) and kind(desk, SPARE) == "handled")
    fake(desk, SPARE, {"neededAt": time.time() + 30})
    desk.poll(2)
    check("a prompt after the mark, seen by no page, makes it stale and lets it go", kind(desk, SPARE) != "handled" and waited(lambda: SPARE not in state_part("dones"), 6), [kind(desk, SPARE), state_part("dones")])
    fake(desk, SPARE, {})
    desk.js("showNotice({ key: 'hold', kind: 'done', title: 'Held', line: 'While pointed at' }); document.querySelector('[data-notice=\"hold\"]').dataset.left = 900")
    spot = desk.js("(() => { const r = document.querySelector('[data-notice=\"hold\"]').getBoundingClientRect(); return { x: r.left + 40, y: r.top + 20 }; })()")
    desk.hover(spot["x"], spot["y"])
    time.sleep(1.8)
    check("pointing at a notice holds it", desk.js("!!document.querySelector('[data-notice=\"hold\"]:not(.leaving)')"))
    desk.hover(5, 5)
    check("and it goes once the pointer leaves", waited(lambda: desk.js("!document.querySelector('[data-notice=\"hold\"]')"), 4))
    desk.js(f"deliver(session({json.dumps(FIN)}), 'done')")
    check("a finish is told in a notice", waited(lambda: desk.js(f"!!document.querySelector('[data-notice=\"s:{FIN}\"]')"), 3))
    desk.shot("desk-notice")
    desk.click(f'[data-notice="s:{FIN}"] .notice-open')
    check("a click on it goes to its session", waited(lambda: desk.js(f"route().name === 'session' && route().ids.includes({json.dumps(FIN)})"), 4))
    desk.js("location.hash = '#/'")
    time.sleep(0.4)
    desk.js(f"showNotice({{ key: 's:{ASK}', kind: 'needs', title: 'Asks to run the tests', line: 'Allow Bash: npm test?' }}); showNotice({{ key: 't:x', kind: 'trigger', title: 'Pattern', line: 'ERROR', sid: {json.dumps(ASK)} }})")
    desk.js(f"location.hash = '#/s/{ASK}'")
    check("visiting a session takes its notices away", waited(lambda: desk.js(f"!document.querySelector('#notices [data-sid=\"{ASK}\"]')"), 3))
    desk.js("location.hash = '#/'")
    time.sleep(0.4)

    # ── Helpers as pills, out of the alerts ──
    fake(desk, CREW, {"state": "working"})
    desk.poll(1)
    desk.js(f"location.hash = '#/s/{crew_sid}'")
    check("the crew session opens with its strip", waited(lambda: desk.js("!!document.querySelector('.pane .crew-strip')"), 25))
    strip = desk.js("(() => { const s = document.querySelector('.pane .crew-strip'); return { trouble: s.classList.contains('trouble'), shadow: getComputedStyle(s).boxShadow, fail: !!s.querySelector('.crew-chip.fail') }; })()")
    check("the strip counts a failure but stays calm", strip["fail"] and not strip["trouble"] and "255, 92, 138" not in strip["shadow"], strip)
    desk.click(".pane .crew-strip")
    pills = waited(lambda: desk.js("(() => { const p = [...document.querySelectorAll('.crew-sheet .crew-pill')]; return p.length ? p.map((b) => ({ cls: b.className, label: b.getAttribute('aria-label'), title: b.title, rose: getComputedStyle(b).boxShadow })) : null; })()"), 8) or []
    check("the sheet leads with one pill per helper at work, and per one that failed", len(pills) >= 4 and sum("s-failed" in p["cls"] for p in pills) == 1, [p["cls"] for p in pills])
    rose = lambda shadow: "255, 92, 138" in shadow or "srgb 1 0.36" in shadow
    check("the failed one first, and the only one with a rose edge", pills and "s-failed" in pills[0]["cls"] and all(("s-failed" in p["cls"]) == rose(p["rose"]) for p in pills), [(p["cls"], p["rose"][:40]) for p in pills])
    check("each pill names its helper and state in full", all(p["title"] and p["label"] and "Open in Crew" in p["label"] for p in pills))
    check("the sheet's first section is the pills", desk.js("document.querySelector('.crew-sheet-body > section') && document.querySelector('.crew-sheet-body > section').classList.contains('crew-pills-sec')"))
    check("no cut text in the sheet", not overflow(desk, ".crew-sheet *"), overflow(desk, ".crew-sheet *"))
    desk.shot("desk-crew-pills")
    picked = desk.js("[...document.querySelectorAll('.crew-sheet .crew-pill.s-running')].find((b) => b.getAttribute('aria-label').startsWith('Helper ')).dataset.id")
    desk.click(f'.crew-sheet .crew-pill[data-id="{picked}"]')
    check("a pill opens that helper's detail in Crew", waited(lambda: desk.js(f"!!document.querySelector('.pane .crew-layer:not([hidden]) .crew-detail') && !!document.querySelector('.pane .crew-layer [data-id=\"{picked}\"][aria-expanded=true]')"), 6))
    desk.shot("desk-crew-detail")
    desk.poll(2)
    check("helpers raise no notice and no alert of their own", desk.js(f"!document.querySelector('#notices [data-sid=\"{crew_sid}\"]') && attentionKind(session({json.dumps(crew_sid)})) !== 'needs'"))
    desk.js("location.hash = '#/'")
    time.sleep(0.4)

    # ── Sizes: no overflow, no cut text ──
    desk.js(f"setDone([{json.dumps(SPARE)}], true)")
    desk.js(f"saved.set('handledOpen', {{}}); sideKey = ''; drawSide()")
    time.sleep(0.4)
    scopes = "#side .side-row *, #side .side-fold *, .pane-top *, #view .qrow *"
    check("desk: nothing wide or cut", not overflow(desk, scopes), overflow(desk, scopes))
    desk.js(f"location.hash = '#/s/{CREW},{WORK}'")
    time.sleep(1.5)
    check("two panes: nothing wide or cut", not overflow(desk, scopes), overflow(desk, scopes))
    desk.click(f'.pane[data-sid="{CREW}"] .pane-more')
    check("two panes: the ⋯ still offers the marks", "Mark done" in desk.menu(), desk.menu())
    desk.key("Escape")
    desk.js(f"location.hash = '#/s/{CREW},{FIN},{WORK},{ASK}'")
    time.sleep(1.8)
    check("four panes: nothing wide or cut", not overflow(desk, scopes), overflow(desk, scopes))
    desk.shot("desk-four-panes")
    for width in (600, 420):
        desk.call("Emulation.setDeviceMetricsOverride", width=width, height=800, deviceScaleFactor=1, mobile=False)
        desk.js(f"location.hash = '#/s/{CREW}'")
        time.sleep(1.2)
        desk.click("#top .pane-more, .pane .pane-more")
        items = desk.menu()
        check(f"a {width} px window (the phone layout): the ⋯ offers the marks, nothing cut", ("Mark done" in items or "Not done" in items) and not overflow(desk, scopes), [items, overflow(desk, scopes)])
        desk.key("Escape")
    desk.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)

    # ── Phone ──
    phone.poll(1)
    phone.js(f"location.hash = '#/s/{CREW}'")
    waited(lambda: phone.js("!!document.querySelector('#top .pane-more, .pane .pane-more')"), 8)
    phone.click("#top .pane-more, .pane .pane-more")
    sizes = phone.js("[...document.querySelectorAll('.popup.menu [role=menuitem]')].filter((b) => /Mark|Not done/.test(b.textContent)).map((b) => Math.round(b.getBoundingClientRect().height))")
    check("phone: the ⋯ sheet holds the marks, each 44 px or taller", sizes and all(s >= 44 for s in sizes), sizes)
    phone.shot("phone-menu")
    phone.key("Escape")
    phone.js("location.hash = '#/'")
    time.sleep(0.6)
    phone.js("setSide(true)")
    time.sleep(0.6)
    fold = phone.js("(() => { const f = document.querySelector('#side .handled-fold'); return f && Math.round(f.getBoundingClientRect().height); })()")
    check("phone: the Done fold is a 44 px target", fold and fold >= 44, fold)
    check("phone: nothing wide or cut", not overflow(phone, scopes), overflow(phone, scopes))
    phone.shot("phone-side")
    phone.js("setSide(false)")

    # ── Light theme, reduced motion ──
    put({"theme": "light"})
    light = page_of(1440, 900, False, light=True, reduce=True)
    pages.append(light)
    for sid, fields in ((FIN, {"state": "finished", "said": "The release notes are written."}), (WORK, {"state": "working"}), (ASK, {"state": "needs", "asking": "Allow Bash: npm test?"})):
        fake(light, sid, fields)
    light.poll(2)
    check("light theme: the Done fold shows", waited(lambda: light.js("!!document.querySelector('#side .handled-fold')"), 5))
    check("reduced motion is honoured", light.js("stillMotion()") is True)
    light.js("['r1', 'r2', 'r3'].forEach((k) => showNotice({ key: k, kind: 'done', title: k, line: 'A line' }))")
    check("reduced motion: the oldest notice goes at once", waited(lambda: light.js("document.querySelectorAll('#notices .notice').length === 2"), 1))
    check("the light theme is on", waited(lambda: light.js("document.documentElement.dataset.theme === 'light'"), 5))
    light.shot("light-handled")
    put({"theme": kept_settings["theme"] or "dark"})

    # ── The switch ──
    put({"feature_mark_done": False})
    desk.settle()
    desk.js("location.hash = '#/'")
    time.sleep(0.5)
    check("Mark done off: nothing is marked done", kind(desk, SPARE) != "handled" and desk.js("!document.querySelector('#side .handled-fold')"))
    desk.click(f'#side [data-key="more:{WORK}"]')
    check("and the menu has no Mark done", "Mark done" not in desk.menu(), desk.menu())
    desk.key("Escape")
    put({"feature_mark_done": True})
    desk.settle()
    check("on again, the mark kept on the server counts again", waited(lambda: kind(desk, SPARE) == "handled", 5))

    for c, name in ((desk, "desk"), (phone, "phone"), (light, "light")):
        c.call("Runtime.evaluate", expression="0")
        check(f"no script errors ({name})", not c.errors, c.errors)
finally:
    put({k: v for k, v in kept_settings.items() if v is not None})
    # What the pages kept in the browser (the fake states, folds, the light theme's cached look) must not reach the next
    # suite: a later Chrome on this origin was seen to start with it (theme_check's first frame came up light).
    for c in pages:
        try:
            c.js("localStorage.clear()")
        except Exception:  # noqa: BLE001 — cleanup goes on
            pass
    # Close every page, and wait until the port is free: a later suite on this HUB_CDP_PORT that found this Chrome still
    # up would read its first page from ours (theme_check came up in our light page).
    try:
        for target in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json")):
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/close/{target['id']}")
    except OSError:
        pass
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
