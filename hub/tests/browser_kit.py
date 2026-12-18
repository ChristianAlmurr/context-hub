#!/usr/bin/env python3
"""What every new hub page must pass before a designer sees it, as checks a browser suite calls with the page's address
and its regions; and the lab a suite runs in. Phase 1 fixed the same three kinds of bug once per file (a redraw eating
typed text or a press, a name like `constructor` reaching Object.prototype, requests made while the feature is off);
these checks are the reason the next page doesn't need fixing three times (docs/design/orchestrator-prs-templates.md,
decision 13). The page side of the same rules is hub/ui/kit.js.

The checks (each returns what it found; the suite decides what passes, through its own check(label, ok, extra)):
  off_trace           with the switch off: no request to the feature's routes, no trace in the nav, Home, a panel or
                      the keys, on fresh loads of each place
  settings_late       GET /api/settings held back 1.2 s, each load in a fresh tab: in no frame does the page draw the
                      feature's wrong thing (on while off, off while on), and then it draws the right one
  poll_keeps / press_survives   typed text and focus survive three polls; a press that spans a poll isn't eaten
  hostile_ok          names from data (constructor, __proto__, <img src=x onerror=…>, a 400-character title) are text
  page_errors         no console error, no exception, no CSP violation, no failed request
  sideways / small_targets / keyboard_reach / contrast / still_motion
                      no sideways scroll; 44 px targets; every control reached by Tab, with a visible focus; text at
                      4.5:1 or more on what is under it, in both themes (rgb(), rgba() and color(srgb …)); with reduced
                      motion, nothing in the page is moving after it loads

The lab (python3 tests/browser_kit.py lab <folder> <command>): a clean second instance under a throwaway HOME, with a
stand-in `claude`, the stand-in `gh` (tests/standin_gh.py, the backend's), made-up projects with the kit installed, and
each store's notify.sh writing to <folder>/pings.log instead of the screen:
  setup     make <folder>/home, config.json, env.sh (once; a HOME that is there and isn't a lab's is left alone)
  start / stop / restart    the lab hub, by its port; stop touches only a server.py of this hub folder
  clear     with the hub stopped: take away its sessions, trackers and state, keep the HOME and projects
  clean     exits 0 when the instance holds no session and no tracker, else says what it holds and exits 1
Ports: --port (8720; the preview port is the next one), --cdp (9356), --socket (agent-hub-orch-p2u).
Nothing here touches launchd, ~/.claude, the real HOME or the network; Chrome runs headless with its own profile.
"""
import base64, json, os, re, shutil, signal, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUBDIR = HERE.parent
KIT = HUBDIR.parent / "agent-memory-kit"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
HOSTILE = ["constructor", "__proto__", "toString", "hasOwnProperty", '<img src=x onerror="window.__pwned=1">']
LONG_TITLE = ("Settings: move every page to the new layout, including the three that still use the old form helper, "
              "its tests, the snapshots that pin its markup, and the long tail of pages nobody has opened in a year "
              "but which still have to work at every width in both themes, keyboard first, with nothing that scrolls "
              "sideways and every state designed: empty, loading, one, very many, long names, slow, failed and offline.")[:400]


def waited(test, seconds=15, step=0.2):
    end = time.time() + seconds
    while time.time() < end:
        value = test()
        if value:
            return value
        time.sleep(step)
    return None


# ── Chrome over CDP ──

class CDP:
    """One tab. Records exceptions and console errors (errors), every request (requests), failed answers (bad), and the
    CSP violations the page itself reports (read with page_errors)."""

    def __init__(self, url):
        hostport, path = url.split("//")[1].split("/", 1)
        host, port = hostport.split(":")
        self.s = socket.create_connection((host, int(port)), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        data = b""
        while b"\r\n\r\n" not in data:
            data += self.s.recv(4096)
        self.buffer, self.n, self.errors, self.requests, self.bad = data.split(b"\r\n\r\n", 1)[1], 0, [], [], []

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
            self._event(message)

    def _event(self, message):
        method, p = message.get("method"), message.get("params", {})
        if method == "Runtime.exceptionThrown":
            d = p["exceptionDetails"]
            self.errors.append(d.get("text", "") + " " + str(d.get("exception", {}).get("description", ""))[:300])
        elif method == "Runtime.consoleAPICalled" and p.get("type") == "error":
            self.errors.append("console: " + " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))[:300])
        elif method == "Log.entryAdded" and p.get("entry", {}).get("level") == "error":
            self.errors.append("log: " + p["entry"].get("text", "")[:300])
        elif method == "Network.requestWillBeSent":
            self.requests.append(p["request"]["url"])
        elif method == "Network.responseReceived" and p["response"].get("status", 0) >= 400:
            self.bad.append((p["response"]["status"], p["response"]["url"]))

    def js(self, expression):
        out = self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True, userGesture=True)
        if out.get("exceptionDetails"):
            self.errors.append("evaluate: " + str(out["exceptionDetails"].get("exception", {}).get("description", ""))[:300])
        return out.get("result", {}).get("value")

    def wait(self, expression, seconds=10):
        return waited(lambda: self.js(expression), seconds)

    def shot(self, path):
        Path(path).write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))

    def box(self, selector, seconds=10):
        return waited(lambda: self.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e || !e.getClientRects().length) return null; e.scrollIntoView({{ block: 'nearest' }}); const r = e.getBoundingClientRect(); return {{x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height}}; }})()"), seconds)

    def mouse(self, kind, b):
        self.call("Input.dispatchMouseEvent", type=kind, x=b["x"], y=b["y"], button="left", buttons=1 if kind == "mousePressed" else 0, clickCount=1)

    def click(self, selector):
        b = self.box(selector)
        if not b:
            return False
        self.mouse("mousePressed", b)
        self.mouse("mouseReleased", b)
        time.sleep(0.25)
        return True

    def tap(self, selector):
        b = self.box(selector)
        if not b:
            return False
        self.call("Input.dispatchTouchEvent", type="touchStart", touchPoints=[{"x": b["x"], "y": b["y"]}])
        self.call("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
        time.sleep(0.3)
        return True

    def key(self, key, modifiers=0):
        vk = {"Escape": 27, "Enter": 13, "ArrowLeft": 37, "ArrowUp": 38, "ArrowRight": 39, "ArrowDown": 40, " ": 32, "Tab": 9, "Backspace": 8}.get(key, ord(key.upper()) if len(key) == 1 else 0)
        code = {" ": "Space"}.get(key) or (f"Digit{key}" if key.isdigit() else f"Key{key.upper()}" if len(key) == 1 and key.isalpha() else key)
        params = {"key": key, "code": code, "modifiers": modifiers, "windowsVirtualKeyCode": vk}
        text = {"Enter": "\r", " ": " "}.get(key, key if len(key) == 1 and not modifiers else "")
        self.call("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown", **({**params, "text": text} if text else params))
        self.call("Input.dispatchKeyEvent", type="keyUp", **params)
        time.sleep(0.15)

    def type(self, text):
        self.call("Input.insertText", text=text)
        time.sleep(0.15)


# Each tab reports the CSP violations the page sees, and a page loaded with ?hold=1 gets GET /api/settings 1.2 s late.
WATCH = ("window._csp = []; document.addEventListener('securitypolicyviolation', (e) => _csp.push(e.violatedDirective + ' ' + e.blockedURI));"
         "if (location.search.includes('hold=1')) { const _f = window.fetch; window.fetch = (u, o) => /\\/api\\/settings$/.test(String(u)) "
         "? new Promise((ok, no) => setTimeout(() => _f(u, o).then(ok, no), 1200)) : _f(u, o); }")


class Browser:
    """A headless Chrome of its own (own profile, own port), and tabs in it. stop() ends it and removes the profile."""

    def __init__(self, port, origin, login):
        self.port, self.origin, self.login, self.loads = port, origin.rstrip("/"), login, 0
        self.profile = tempfile.mkdtemp(prefix="hub-kit-chrome.")
        self.proc = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", "--use-mock-keychain", "--no-first-run", f"--user-data-dir={self.profile}",
                                      f"--remote-debugging-port={port}", "--window-size=1440,900", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def up():
            try:
                return urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1).status == 200
            except OSError:
                return False
        if not waited(up, 20):
            self.stop()
            raise SystemExit(f"Chrome didn't start on port {port}.")

    def tab(self, width=1440, height=900, mobile=False, light=False, reduce=False, init=""):
        target = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.port}/json/new?about:blank", method="PUT")))
        c = CDP(target["webSocketDebuggerUrl"])
        c.target, c.width = target["id"], width
        for domain in ("Page", "Runtime", "Network", "Log"):
            c.call(f"{domain}.enable")
        c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": self.login})
        c.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=2 if mobile else 1, mobile=mobile)
        if mobile:
            c.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
        c.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light" if light else "dark"},
                                                      {"name": "prefers-reduced-motion", "value": "reduce" if reduce else "no-preference"}])
        c.call("Emulation.setFocusEmulationEnabled", enabled=True)
        c.call("Page.addScriptToEvaluateOnNewDocument", source=WATCH + init)
        return c

    def load(self, c, hash_, ready="true", hold=False, seconds=20):
        """A fresh document every time: an address of its own (?k=<n>) so a new hash is never only a scroll (over CDP,
        navigating to the same page with another hash doesn't reload). Waits for the hub, then for `ready`."""
        self.loads += 1
        c.call("Page.navigate", url=f"{self.origin}/?k={self.loads}{'&hold=1' if hold else ''}{hash_}")
        waited(lambda: c.js("typeof hub !== 'undefined' && hub.ready"), 30)
        return c.wait(f"!!({ready})", seconds)

    def close(self, c):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/close/{c.target}", timeout=5)
        except OSError:
            pass
        try:
            c.s.close()
        except OSError:
            pass

    def stop(self):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None
        shutil.rmtree(self.profile, ignore_errors=True)


# ── (a) the switch off: no request, no trace ──

def off_trace(br, places, routes, traces=(), words=(), loads=3, settle=2.5):
    """With the feature already switched off: each place in `places` (hashes) loaded `loads` times, each in a new tab.
    Returns {asked: requests matching a pattern in `routes`, seen: [place, selector or word found], bad, errors}."""
    out = {"asked": [], "seen": [], "bad": [], "errors": []}
    pats = [re.compile(r) for r in routes]
    for _ in range(loads):
        for place in places:
            c = br.tab()
            br.load(c, place, "document.querySelector('#view')")
            time.sleep(settle)
            c.js("1")
            out["asked"] += [u for u in c.requests if any(p.search(u) for p in pats)]
            for sel in traces:
                if c.js(f"!!document.querySelector({json.dumps(sel)})"):
                    out["seen"].append([place, sel])
            text = c.js("document.body.innerText") or ""
            out["seen"] += [[place, w] for w in words if w in text]
            out["bad"] += c.bad
            out["errors"] += c.errors + (c.js("window._csp") or [])
            br.close(c)
    return out


def keys_lead_nowhere(br, c, presses, forbidden):
    """Presses each sequence of keys (outside any field) and returns those after which the address starts with one of
    `forbidden` (a key of the feature's that still works while it is off)."""
    went = []
    for seq in presses:
        c.js("document.activeElement && document.activeElement.blur && document.activeElement.blur(); document.getElementById('view').focus()")
        before = c.js("location.hash")
        for k in seq:
            c.key(k)
        time.sleep(0.4)
        now = c.js("location.hash") or ""
        if now != before and any(now.startswith(f) for f in forbidden):
            went.append([seq, now])
    return went


def palette_offers(c, text):
    """What Go to (⌘K) offers for `text`: the options' words. Closes it again."""
    c.js("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
    c.js("openPalette()")
    if not c.wait("!!document.querySelector('dialog.palette[open] input')", 4):
        return None
    c.js(f"(() => {{ const i = document.querySelector('dialog.palette[open] input'); i.value = {json.dumps(text)}; i.dispatchEvent(new Event('input', {{bubbles: true}})); }})()")
    time.sleep(0.3)
    found = c.js("[...document.querySelectorAll('dialog.palette[open] [role=option]')].map(o => o.innerText.replace(/\\s+/g, ' ').trim())") or []
    c.js("document.querySelector('dialog.palette[open]')?.close()")
    return found


# ── (b) the settings answer late ──

SAMPLER = """window._kit = { frames: 0, wrong: [], right: false, firstRight: null };
(function frame() { _kit.frames++; try { const w = (WRONG); if (w && _kit.wrong.length < 5) _kit.wrong.push([_kit.frames, String(w).slice(0, 120)]); if (!_kit.right && (RIGHT)) { _kit.right = true; _kit.firstRight = _kit.frames; } } catch (e) {} requestAnimationFrame(frame); })();"""


def settings_late(br, hash_, wrong, right, loads=6, width=1440):
    """`loads` fresh tabs on `hash_`, GET /api/settings held back 1.2 s in every other one. `wrong` and `right` are JS
    expressions; `wrong` is sampled on every frame from the first and must never be true (it may return a string saying
    what it saw), `right` must come. Returns the bad loads, each with what the network showed of /api/settings."""
    bad = []
    init = SAMPLER.replace("WRONG", wrong).replace("RIGHT", right)
    for n in range(loads):
        hold = n % 2 == 0
        c = br.tab(width=width, init=init)
        br.load(c, hash_, "true", hold=hold)
        ok = c.wait("_kit.right", 8)
        time.sleep(0.6)
        k = c.js("_kit") or {}
        if not ok or k.get("wrong"):
            bad.append({"load": n, "held": hold, "right": bool(ok), "wrong": k.get("wrong"), "frames": k.get("frames"),
                        "settings_requests": [u for u in c.requests if u.endswith("/api/settings")], "settings_known": c.js("typeof settingsData !== 'undefined' && !!settingsData")})
        br.close(c)
    return bad


# ── (c) a poll never eats typed text, the focus or a press ──

def poll_keeps(c, field, poll, text="typed by the test", polls=3):
    """Types into `field` (a selector), runs `poll` (JS that makes the page poll, with data that changed) `polls` times.
    Returns None when the words and the focus stayed, else what was found."""
    if not c.click(field):
        return f"no field at {field}"
    c.js(f"(() => {{ const f = document.querySelector({json.dumps(field)}); f.focus(); if (f.setSelectionRange) f.setSelectionRange(f.value.length, f.value.length); }})()")
    c.type(text)
    for _ in range(polls):
        c.js(poll)
        time.sleep(0.6)
    got = c.js(f"(() => {{ const f = document.querySelector({json.dumps(field)}); return {{ value: f ? f.value : null, focused: !!f && document.activeElement === f }}; }})()") or {}
    return None if got.get("value", "").endswith(text) and got.get("focused") else got


def press_survives(c, button, poll, done, wait=0.5):
    """Presses `button` (a selector), runs `poll` while it is down, releases: `done` (JS) must become true, i.e. the
    press did what it does. Returns None when it did, else what was found."""
    b = c.box(button)
    if not b:
        return f"no button at {button}"
    c.mouse("mousePressed", b)
    c.js(poll)
    time.sleep(wait)
    c.mouse("mouseReleased", b)
    return None if c.wait(done, 5) else {"button": button, "now": c.js(f"!!document.querySelector({json.dumps(button)})")}


# ── (d) hostile names ──

def hostile_ok(c, region, names):
    """Each of `names` shows as text in `region` (a long one may be clamped: its first 40 characters are enough), no
    element made from one exists, and no handler in one ran. Returns the problems."""
    problems = []
    text = c.js(f"(() => {{ const r = document.querySelector({json.dumps(region)}); return r ? r.textContent : ''; }})()") or ""
    for name in names:
        if name[:40] not in text:
            problems.append(f"not shown as text: {name[:40]}")
    if c.js("!!document.querySelector('img[src=x], img[src$=\"/x\"]')"):
        problems.append("an <img> made from a name")
    if c.js("window.__pwned === 1"):
        problems.append("a handler from a name ran")
    return problems


# ── (e) errors ──

def page_errors(c, allow_bad=()):
    """Exceptions, console errors, CSP violations and failed requests this tab saw (failed ones matching a pattern in
    `allow_bad` are expected: a 404 the page asked for on purpose)."""
    csp = c.js("window._csp || []") or []
    bad = [b for b in c.bad if not any(re.search(p, b[1]) for p in allow_bad)]
    return c.errors + [f"CSP: {v}" for v in csp] + [f"failed: {s} {u}" for s, u in bad]


# ── (f) widths, targets, keyboard, contrast, motion ──

def sideways(c):
    """True when the page scrolls sideways (the document or the main view)."""
    return c.js("document.documentElement.scrollWidth > document.documentElement.clientWidth + 1 || (() => { const v = document.getElementById('view'); return !!v && v.scrollWidth > v.clientWidth + 1; })()")


# Every control inside the regions, measured: under 44 px on its short side is a miss. A link inside running text (a
# sentence around it) is the one exception WCAG makes (2.5.8, inline). A checkbox counts by its label's box.
SMALL = """((roots) => [...document.querySelectorAll(roots)].flatMap((root) => [root, ...root.querySelectorAll('button, a[href], input, select, textarea, [role=radio], [role=checkbox], [tabindex="0"]')])
  .filter((e, i, all) => all.indexOf(e) === i && e.matches('button, a[href], input, select, textarea, [role=radio], [role=checkbox], [tabindex="0"]') && e.getClientRects().length && !e.closest('[hidden], [inert]') && getComputedStyle(e).visibility !== 'hidden')
  .filter((e) => !e.matches('pre, figure, [role=log]'))
  .filter((e) => !(e.matches('a, button.rv-link') && [...e.parentElement.childNodes].some((n) => n !== e && n.nodeType === 3 && n.textContent.trim())))
  .map((e) => { const t = e.matches('input[type=checkbox], input[type=radio]') && e.closest('label') ? e.closest('label') : e; const r = t.getBoundingClientRect(); return [e.dataset.key || e.getAttribute('aria-label') || e.textContent.trim().slice(0, 30) || e.className, Math.round(r.width), Math.round(r.height)]; })
  .filter(([, w, h]) => Math.min(w, h) < 44))"""


def small_targets(c, roots):
    return c.js(f"{SMALL}({json.dumps(roots)})")


# Tab from the top of the region through it; each stop: its key, whether focus shows (an outline of 2 px or more, or a
# box-shadow ring), and the controls in the region Tab never reached.
REACH = """(async (root, most) => {
  const r = document.querySelector(root); if (!r) return { error: 'no region ' + root };
  const want = [...r.querySelectorAll('button, a[href], input, select, textarea, [tabindex="0"]')].filter((e) => !e.disabled && e.tabIndex >= 0 && e.getClientRects().length && !e.closest('[hidden], [inert]') && getComputedStyle(e).visibility !== 'hidden');
  want.forEach((e, i) => { e.dataset.kitReach = String(i); });
  return want.length;
})"""


def keyboard_reach(c, region, most=160):
    """Presses Tab up to `most` times from the start of the page. Returns {missed: controls in `region` never reached,
    unseen: controls reached whose focus doesn't show}."""
    n = c.js(f"{REACH}({json.dumps(region)}, {most})")
    if not isinstance(n, int):
        return {"missed": [n], "unseen": []}
    c.js("document.activeElement && document.activeElement.blur && document.activeElement.blur(); window.scrollTo(0, 0)")
    reached, unseen = set(), []
    for _ in range(most):
        c.key("Tab")
        got = c.js("""(() => { const e = document.activeElement; if (!e || e === document.body) return null; const s = getComputedStyle(e);
          const ring = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2) || (s.boxShadow && s.boxShadow !== 'none');
          return { k: e.dataset.kitReach ?? null, ring, name: (e.dataset.key || e.getAttribute('aria-label') || e.textContent || e.className).trim().slice(0, 40) }; })()""")
        if not got:
            continue
        if got["k"] is not None:
            if got["k"] in reached:
                break
            reached.add(got["k"])
            if not got["ring"]:
                unseen.append(got["name"])
        if len(reached) >= n:
            break
    missed = c.js(f"[...document.querySelectorAll('[data-kit-reach]')].filter(e => !{json.dumps(sorted(reached))}.includes(e.dataset.kitReach)).map(e => (e.dataset.key || e.getAttribute('aria-label') || e.textContent || e.tagName).trim().slice(0, 40))") or []
    c.js("document.querySelectorAll('[data-kit-reach]').forEach(e => delete e.dataset.kitReach)")
    return {"missed": missed, "unseen": unseen}


# Each element in the regions with text of its own: its colour, and the colour under it (the first ancestor with a
# background that isn't transparent; alpha laid over what is under that).
COLOURS = """((roots) => { const out = [];
  const bgOf = (e) => { const layers = []; for (let x = e; x; x = x.parentElement) { const b = getComputedStyle(x).backgroundColor; if (b && b !== 'transparent' && b !== 'rgba(0, 0, 0, 0)') { layers.push(b); if (!/rgba|\\/ *0?\\.|color\\(/.test(b) || /\\/ *1\\)$/.test(b) || /^rgb\\(/.test(b)) break; } } layers.push(getComputedStyle(document.documentElement).backgroundColor || 'rgb(0,0,0)'); return layers; };
  document.querySelectorAll(roots).forEach((root) => root.querySelectorAll('*').forEach((e) => {
    if (!e.getClientRects().length || e.closest('[hidden], [aria-hidden=true], .sr-only') || e.matches('svg, svg *, .skel, input, textarea, select') || (e.disabled)) return;
    const own = [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()); if (!own) return;
    const s = getComputedStyle(e); if (s.visibility === 'hidden' || parseFloat(s.opacity) < 0.99) return;
    out.push({ fg: s.color, bg: bgOf(e), text: e.textContent.trim().slice(0, 30), cls: e.className && e.className.baseVal === undefined ? String(e.className).slice(0, 30) : e.tagName });
  })); return out; })"""


def _rgba(css):
    css = (css or "").strip()
    m = re.match(r"rgba?\(\s*([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)", css)
    if m:
        a = m.group(4)
        alpha = 1.0 if a is None else float(a[:-1]) / 100 if a.endswith("%") else float(a)
        return [float(m.group(i)) for i in (1, 2, 3)] + [alpha]
    m = re.match(r"color\(srgb\s+([-\d.e]+)\s+([-\d.e]+)\s+([-\d.e]+)(?:\s*/\s*([\d.]+%?))?\s*\)", css)
    if m:
        a = m.group(4)
        alpha = 1.0 if a is None else float(a[:-1]) / 100 if a.endswith("%") else float(a)
        return [max(0.0, min(1.0, float(m.group(i)))) * 255 for i in (1, 2, 3)] + [alpha]
    m = re.match(r"#([0-9a-f]{6})", css, re.I)
    if m:
        return [int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4)] + [1.0]
    return None


def _over(top, under):
    a = top[3]
    return [top[i] * a + under[i] * (1 - a) for i in range(3)] + [1.0]


def _lum(c):
    def ch(x):
        x /= 255
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])


def ratio(fg, bg):
    a, b = sorted([_lum(fg), _lum(bg)], reverse=True)
    return (a + 0.05) / (b + 0.05)


def contrast(c, roots, least=4.5):
    """Text in `roots` under `least`:1 against what is under it, in the theme the page shows now. Returns
    [[text, class, fg, bg, ratio]] for each miss (one per colour pair)."""
    misses, seen = [], set()
    for e in c.js(f"{COLOURS}({json.dumps(roots)})") or []:
        layers = [_rgba(x) for x in e["bg"]]
        if None in layers or _rgba(e["fg"]) is None:
            misses.append([e["text"], e["cls"], e["fg"], e["bg"], "unparsed"])
            continue
        under = layers[-1][:3] + [1.0]
        for layer in reversed(layers[:-1]):
            under = _over(layer, under)
        fg = _over(_rgba(e["fg"]), under)
        r = ratio(fg, under)
        key = (e["fg"], tuple(e["bg"]))
        if r < least and key not in seen:
            seen.add(key)
            misses.append([e["text"], e["cls"], e["fg"], e["bg"][0], round(r, 2)])
    return misses


def set_theme(c, light):
    c.js("document.documentElement.dataset.theme = 'light'" if light else "delete document.documentElement.dataset.theme")
    time.sleep(0.3)


def still_motion(c, roots):
    """With reduced motion on: the animations still running in `roots` after the page settled (each [name, element])."""
    time.sleep(0.6)
    return c.js(f"""document.getAnimations().filter(a => a.playState === 'running' && a.effect && a.effect.target && a.effect.target.closest && a.effect.target.closest({json.dumps(roots)})
        && a.effect.getComputedTiming().duration > 0).map(a => [a.animationName || a.transitionProperty || 'animation', a.effect.target.className && String(a.effect.target.className).slice(0, 40)])""") or []


def widths_ok(br, hash_, ready, regions, light_too=True):
    """At 320 and 390 (a phone: touch, 2x): no sideways scroll and no target under 44 px in `regions`, in both themes.
    Returns {width: {sideways, small}} for each width that failed."""
    out = {}
    for width, height in ((320, 640), (390, 844)):
        c = br.tab(width, height, mobile=True)
        br.load(c, hash_, ready)
        time.sleep(0.5)
        found = {}
        for light in ((False, True) if light_too else (False,)):
            set_theme(c, light)
            if sideways(c):
                found[f"sideways{'-light' if light else ''}"] = c.js("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
        small = small_targets(c, regions)
        if small:
            found["small"] = small
        if found:
            out[width] = found
        br.close(c)
    return out


# ── The lab ──

PROJECTS = ("tidepool", "atlas-notes", "harbor-api")
LOGIN = "you@example.com"


class Lab:
    """A second instance in `folder`: its HOME, state, config, jobs and env.sh. Nothing outside `folder` is touched
    but the lab hub's port, its tmux socket and Chrome's port."""

    def __init__(self, folder, port=8720, cdp=9356, socket_name="agent-hub-orch-p2u"):
        self.dir = Path(folder).resolve()
        self.port, self.cdp, self.socket = port, cdp, socket_name
        self.home, self.state, self.config, self.jobs = self.dir / "home", self.dir / "state", self.dir / "config.json", self.dir / "jobs"
        self.origin = f"http://127.0.0.1:{port}"

    def env(self):
        path = f"{self.home}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        return {"HOME": str(self.home), "PATH": path, "HUB_PORT": str(self.port), "HUB_PREVIEW_PORT": str(self.port + 1), "HUB_STATE": str(self.state),
                "HUB_TMUX": self.socket, "HUB_CONFIG": str(self.config), "HUB_KIT": str(KIT), "HUB_JOBS": str(self.jobs), "HUB_CDP_PORT": str(self.cdp),
                "AGENT_KIT_NO_SCHEDULE": "1", "AGENT_MEMORY_LAUNCHCTL": "none", "LANG": "en_US.UTF-8", "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
                "HUB_GH": str(self.home / ".local" / "bin" / "gh"),  # a second instance runs only the gh HUB_GH names (hub_prs.gh_bin): the stand-in
                "HUB_PAIR_SHOW": str(self.dir / "pair-show")}  # a pairing code goes to <folder>/pair-code.txt, never a dialog on the screen (hub_access.py)

    # The stand-in for the Mac's pairing dialog (hub_access.py, on a second instance only): `show <file>` keeps the code
    # in <folder>/pair-code.txt and the words in pair-shown.jsonl; `close` is noted in pair-closed.log. <folder>/pair-mode
    # says how "the person" answers: empty (Done at once), notme, fail (no screen), wait (it stays up until closed).
    def pair_show(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / "pair-show"
        path.write_text(f"""#!/usr/bin/python3
import json, sys, time
from pathlib import Path
lab = Path({str(self.dir)!r})
if sys.argv[1] == "close":
    with open(lab / "pair-closed.log", "a") as f:
        f.write(time.strftime("%H:%M:%S") + " close\\n")
    sys.exit(0)
words = json.loads(Path(sys.argv[2]).read_text())
(lab / "pair-code.txt").write_text(words["code"].replace(" ", ""))
with open(lab / "pair-shown.jsonl", "a") as f:
    f.write(json.dumps(words) + "\\n")
mode = (lab / "pair-mode").read_text().strip() if (lab / "pair-mode").exists() else ""
if mode == "fail":
    sys.exit(1)
if mode == "notme":
    time.sleep(0.3)
    print("button returned:Not me, gave up:false")
if mode == "wait":
    time.sleep(300)
""")
        path.chmod(0o755)

    def setup(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        if (self.home / "projects").exists():
            return "already set up"
        if self.home.exists():
            raise SystemExit(f"{self.home} exists but isn't a lab's HOME: left alone.")
        env = self.env()
        bin_ = self.home / ".local" / "bin"
        bin_.mkdir(parents=True)
        (bin_ / "claude").write_text("#!/bin/sh\n# Stand-in for claude in the lab: never a real session. Prints its arguments and waits.\necho \"stand-in claude: $*\"\necho \"> \"\nexec sleep 3600\n")
        (bin_ / "claude").chmod(0o755)
        self.gh()
        for key, value in (("user.name", "lab"), ("user.email", "lab@example.com"), ("init.defaultBranch", "main")):
            subprocess.run(["git", "config", "--global", key, value], env=env, check=True)
        for name in PROJECTS:
            repo = self.home / "projects" / name
            repo.mkdir(parents=True)
            (repo / "README.md").write_text(f"# {name}\nA made-up project for the lab.\n")
            subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)
            subprocess.run(["git", "add", "-A"], cwd=repo, env=env, check=True)
            subprocess.run(["git", "commit", "-qm", "base"], cwd=repo, env=env, check=True)
            made = subprocess.run(["sh", str(KIT / "install-store.sh"), name, str(repo)], env=env, capture_output=True, text=True)
            if made.returncode:
                raise SystemExit(f"The kit didn't install a store for {name}: {made.stderr[-300:]}")
            subprocess.run(["git", "add", "-A"], cwd=repo, env=env, check=True)
            subprocess.run(["git", "commit", "-qm", "kit"], cwd=repo, env=env, check=True)
            (self.home / "agent-memory" / name / "notify.sh").write_text(f"#!/bin/sh\n# The lab's: a ping is a line in {self.dir}/pings.log, never a notification.\nprintf '%s\\t%s\\t%s\\n' \"$(date +%H:%M:%S)\" \"$1\" \"$2\" >> \"{self.dir}/pings.log\"\n")
        self.config.write_text(json.dumps({"login": LOGIN, "origin": self.origin, "updates": False, "settings": {}}))
        self.jobs.mkdir(exist_ok=True)
        self.pair_show()
        (self.dir / "env.sh").write_text("export " + " ".join(f"{k}={v}" for k, v in env.items() if k not in ("PATH", "LANG", "TMPDIR")) + "\n")
        return "set up"

    # The stand-in GitHub command line (tests/standin_gh.py, the backend's): never the real gh, never the network. It answers
    # from <folder>/gh-scenario.json (rewrite it between two passes) and writes each call to <folder>/gh-calls.log.
    def gh(self, scenario=None):
        sys.path.insert(0, str(HERE))
        import standin_gh
        standin_gh.install(self.home / ".local" / "bin", self.dir / "gh-scenario.json", self.dir / "gh-calls.log")
        if scenario is not None or not (self.dir / "gh-scenario.json").exists():
            standin_gh.write(self.dir / "gh-scenario.json", scenario if scenario is not None else standin_gh.scenario())
        return standin_gh

    def pid(self):
        out = subprocess.run(["lsof", "-ti", f"tcp:{self.port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.split()
        return int(out[0]) if out else None

    def ours(self, pid):
        cmd = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
        cwd = subprocess.run(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"], capture_output=True, text=True).stdout
        return "server.py" in cmd and f"n{HUBDIR}\n" in cwd + "\n"

    def stop(self):
        p = self.pid()
        if not p:
            return "not running"
        if not self.ours(p):
            raise SystemExit(f"Port {self.port} is held by something that isn't this lab's hub (pid {p}): left alone.")
        os.kill(p, signal.SIGTERM)
        if not waited(lambda: not self.pid(), 10):
            raise SystemExit(f"The lab hub ({p}) didn't stop.")
        subprocess.run(["tmux", "-L", self.socket, "kill-server"], capture_output=True)
        return "stopped"

    def start(self):
        if self.pid():
            return "already running"
        self.pair_show()
        log = open(self.dir / "hub.log", "a")
        proc = subprocess.Popen(["/usr/bin/python3", "server.py"], cwd=HUBDIR, env=self.env(), stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        (self.dir / "hub.pid").write_text(str(proc.pid))
        if not waited(self.pid, 20):
            raise SystemExit(f"The lab hub didn't start (see {self.dir / 'hub.log'}).")
        return f"running, pid {self.pid()}"

    def clear(self):
        if self.pid():
            raise SystemExit("The lab hub is running: stop it first.")
        shutil.rmtree(self.state, ignore_errors=True)
        (self.dir / "pings.log").unlink(missing_ok=True)
        (self.dir / "gh-calls.log").unlink(missing_ok=True)
        for name in ("pair-code.txt", "pair-shown.jsonl", "pair-closed.log", "pair-mode"):
            (self.dir / name).unlink(missing_ok=True)
        if (self.home / ".local" / "bin").is_dir():
            self.gh(scenario={"mode": "ok", "login": "mira", "delay": 0, "prs": {}, "logs": {}})
        cfg = json.loads(self.config.read_text())
        cfg["settings"] = {}
        self.config.write_text(json.dumps(cfg))
        return "cleared"

    def holds(self):
        """What the instance holds that a clean one doesn't: sessions it knows, trackers on disk."""
        found = []
        for sub, pat in (("sessions", "*.json"), ("prs", "*.json")):
            found += [f"{sub}/{p.name}" for p in (self.state / sub).glob(pat)] if (self.state / sub).is_dir() else []
        return found


def lab_main(argv):
    opts = {"--port": "8720", "--cdp": "9356", "--socket": "agent-hub-orch-p2u"}
    rest = []
    while argv:
        a = argv.pop(0)
        if a in opts:
            opts[a] = argv.pop(0)
        else:
            rest.append(a)
    if len(rest) != 2:
        raise SystemExit(__doc__)
    lab = Lab(rest[0], int(opts["--port"]), int(opts["--cdp"]), opts["--socket"])
    cmd = rest[1]
    if cmd == "setup":
        print(lab.setup())
    elif cmd == "start":
        print(lab.start())
    elif cmd == "stop":
        print(lab.stop())
    elif cmd == "restart":
        lab.stop()
        print(lab.start())
    elif cmd == "clear":
        print(lab.clear())
    elif cmd == "clean":
        held = lab.holds()
        print("clean" if not held else "holds: " + ", ".join(held[:8]))
        sys.exit(1 if held else 0)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    if sys.argv[1:2] == ["lab"]:
        lab_main(sys.argv[2:])
    else:
        raise SystemExit(__doc__)
