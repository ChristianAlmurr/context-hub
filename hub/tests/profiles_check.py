#!/usr/bin/env python3
"""Launch presets (feature_presets, the start_presets setting), against the server and in headless Chrome.

A throwaway project, hub-test-throwaway-<n>. Every preset name is invented.
- The server keeps presets in Settings, checked: a name each, no two alike, at most eight, a mode, model and effort New
  session offers, worktree and Code Mode on or off, at most one default and never one that skips permissions.
- New session: with no presets only one "Save as preset" link; saving names the choices and a chip appears, on while
  the choices are its own; a chip puts its choices back and starts nothing; one that skips permissions has the rose edge.
- Settings › New sessions lists them: rename, reorder, make default, delete. The default is what New session starts with.
- The Features switch takes the chips, the link, the list and the default away.
- No overflow or cut text at desk, 600 and 420 px windows and a phone; 44 px targets on the phone; the keyboard reaches
  and works the chips; the light theme; reduced motion; no script errors.

Runs against a second instance (the six HUB_* variables, see tests/instance.py).
Run: /usr/bin/python3 tests/profiles_check.py <folder-for-screenshots>
"""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, NAME, WRITE, remove_project
from instance import PORT as HUB_PORT

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-profiles.")); OUT.mkdir(parents=True, exist_ok=True)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("HUB_CDP_PORT", "9343"))
failures = 0
LONG = "Long unattended overnight run"


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:400]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1


def api(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", HUB_PORT, timeout=90)
    c.request(method, path, json.dumps(body) if body is not None else None, WRITE)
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

    def click(self, selector):
        b = waited(lambda: self.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e || !e.offsetParent) return null; e.scrollIntoView({{ block: 'center' }}); const r = e.getBoundingClientRect(); return {{x: r.left + r.width / 2, y: r.top + r.height / 2}}; }})()"), 10)
        if not b:
            raise AssertionError(f"nothing to click at {selector}")
        for kind in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=kind, x=b["x"], y=b["y"], button="left", buttons=1 if kind == "mousePressed" else 0, clickCount=1)
        time.sleep(0.3)

    def key(self, key, code=None, modifiers=0):
        vk = {"Escape": 27, "Enter": 13, "Tab": 9, " ": 32}.get(key, 0)
        params = {"key": key, "code": code or key, "modifiers": modifiers, "windowsVirtualKeyCode": vk}
        text = {"Enter": "\r", " ": " "}.get(key, key if len(key) == 1 and not modifiers else "")
        self.call("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown", **({**params, "text": text} if text else params))
        self.call("Input.dispatchKeyEvent", type="keyUp", **params)
        time.sleep(0.15)


def page_of(width, height, mobile, light=False, reduce=False):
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
    if light:
        c.call("Page.addScriptToEvaluateOnNewDocument", source="localStorage.setItem('theme', JSON.stringify('light'));")
    return c




def shut(c):
    """Close a page when done with it: Chrome lets six talk to one host at a time."""
    try:
        c.s.close()
        urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/close/{c.target}").read()
    except OSError:
        pass


def go(c, route, ready):
    c.call("Page.navigate", url=f"{CFG['origin']}/{route}")
    waited(lambda: c.js("typeof hub !== 'undefined' && hub.ready"), 30)
    return waited(lambda: c.js(f"!!({ready})"), 20)


def values():
    return api("GET", "/api/settings")[1]["values"]


def put(**changes):
    return api("PUT", "/api/settings", changes)


def kept_start():
    """The project's last-used choice, as the server keeps it."""
    return next((p.get("start") for p in api("GET", "/api/state")[1].get("projects", []) if p.get("name") == NAME), None)


NEW = "document.querySelector('.composer.full .choice')"
PICK = """((group, word) => { const b = [...document.querySelectorAll(`.composer.full [aria-label=${group}] [role=radio]`)].find((x) => (x.querySelector('b') || x).textContent === word); b.click(); return !!b; })"""
CHOSEN = """(() => { const on = (g) => { const b = document.querySelector(`.composer.full [aria-label=${g}] [aria-checked=true]`); return b ? (b.querySelector('b') || b).textContent : null; };
  const tree = [...document.querySelectorAll('.composer.full .choice.extras label.check')].find((l) => /worktree/.test(l.textContent));
  const code = [...document.querySelectorAll('.composer.full .choice.extras label.check')].find((l) => /Code Mode/.test(l.textContent));
  return { mode: on('Mode'), model: on('Model'), effort: on('Effort'), tree: tree && tree.querySelector('input').checked, code: code && code.querySelector('input').checked }; })()"""
CHIPS = "[...document.querySelectorAll('.preset-chip')].map((b) => [b.textContent.replace(/[,:].*$/, ''), b.getAttribute('aria-checked'), b.classList.contains('skips')])"
SPILLS = """(() => { const out = [];
  if (document.documentElement.scrollWidth > innerWidth + 1) out.push('page ' + document.documentElement.scrollWidth);
  for (const e of document.querySelectorAll('.composer.full .choice, .choice.extras, .preset-save, .preset-row, .preset-acts, .preset-main, .presets-list')) {
    if (e.offsetParent && e.scrollWidth > e.clientWidth + 1) out.push('wide ' + e.className + ' ' + e.scrollWidth + '>' + e.clientWidth);
  }
  const row = document.querySelector('.preset-chips'); if (row && row.offsetParent && row.scrollWidth > row.clientWidth + 1 && getComputedStyle(row).overflowX !== 'auto') out.push('chips wrap out');
  for (const e of document.querySelectorAll('.preset-chips *, .preset-row *, .preset-save *')) {
    const s = getComputedStyle(e);
    if (e.offsetParent && s.textOverflow === 'ellipsis' && e.scrollWidth > e.clientWidth + 1 && !(e.title || e.getAttribute('aria-label') || (e.closest('[title]') || {}).title)) out.push('cut ' + e.className + ' ' + e.textContent.slice(0, 40));
  }
  return out; })()"""
SMALL = """(() => [...document.querySelectorAll('.preset-chip, [data-key=preset-save], .preset-save .btn, .preset-save input, .preset-acts .icon, .preset-acts .btn')]
  .filter((e) => e.offsetParent).map((e) => [e.className || e.dataset.key, Math.round(e.getBoundingClientRect().height)]).filter(([, h]) => h < 43.5))()"""


held = values()
profile = tempfile.mkdtemp(prefix="hub-chrome.")
chrome = None
pages = []
try:
    # ── the server ──
    status, s = api("GET", "/api/settings")
    by = {i["name"]: i for i in s["schema"]}
    check("presets are a setting of New sessions, empty at first", by.get("start_presets", {}).get("section") == "sessions" and by["start_presets"]["default"] == [], by.get("start_presets"))
    check("the switch is in Features, on by default", by.get("feature_presets", {}).get("section") == "features" and by["feature_presets"]["default"] is True)
    good = [{"name": "  Quick   fix ", "mode": "auto", "model": "sonnet", "effort": "low", "worktree": True, "code": False, "default": True},
            {"name": "Careful review", "mode": "plan", "model": "opus", "effort": "", "worktree": False, "code": False},
            {"name": "Overnight", "mode": "bypassPermissions", "model": "claude-some-future-model", "effort": "max", "worktree": True, "code": True, "default": False}]
    status, said = put(start_presets=good)
    kept = values()["start_presets"]
    check("a good list is kept, names tidied, flags filled in", status == 200 and [x["name"] for x in kept] == ["Quick fix", "Careful review", "Overnight"] and kept[1]["default"] is False and kept[1]["code"] is False, (status, said, kept))
    check("a model outside the list is kept by its form, so a preset outlives the model list", kept[2]["model"] == "claude-some-future-model")
    bad = {
        "one that skips permissions can't be the default": [{**good[2], "default": True}],
        "two defaults are refused": [good[0], {**good[1], "default": True}],
        "two presets of one name are refused, whatever the case": [good[1], {**good[1], "name": "careful REVIEW"}],
        "nine presets are refused": [{**good[1], "name": f"Preset {i}"} for i in range(9)],
        "a mode New session doesn't offer is refused": [{**good[1], "mode": "yolo"}],
        "an effort New session doesn't offer is refused": [{**good[1], "effort": "huge"}],
        "a preset with no name is refused": [{**good[1], "name": "   "}],
        "a name over 32 characters is refused": [{**good[1], "name": "x" * 33}],
        "worktree must be on or off": [{**good[1], "worktree": "yes"}],
        "a model id with spaces is refused": [{**good[1], "model": "opus; rm -rf"}],
    }
    for label, value in bad.items():
        status, said = put(start_presets=value)
        check(label, status >= 400 and said.get("error"), (status, said))
    check("a refused write changes nothing", [x["name"] for x in values()["start_presets"]] == ["Quick fix", "Careful review", "Overnight"])
    check("skips-permissions refusal says why in words", "can't be the default" in put(start_presets=[{**good[2], "default": True}])[1].get("error", ""))
    put(start_presets=[])

    for word in ("welcome", "tour"):  # the first visit's welcome and tour would open over the page
        api("POST", f"/api/settings/{word}", {})
    put(feature_advice=False)  # the full form, which "Set it up myself" opens from the suggested setup
    status, made = api("POST", "/api/projects", {"name": NAME})
    check("a throwaway project is created", made.get("name") == NAME, made)

    chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def chrome_up():
        try:
            return urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version").status == 200
        except OSError:
            return False
    waited(chrome_up, 20)

    # ── New session with no presets: one quiet link ──
    c = page_of(1440, 900, False)
    pages.append(c)
    check("New session opens", go(c, f"#/p/{NAME}/new", NEW))
    check("with no presets there is no row of them", c.js("!document.querySelector('.choice.presets')"))
    check("and one Save as preset link, among the extras", c.js("document.querySelectorAll('[data-key=preset-save]').length") == 1 and c.js("!!document.querySelector('.choice.extras [data-key=preset-save]')"))
    c.shot("1-desk-none")
    sessions_before = len(api("GET", "/api/state")[1].get("sessions", []))

    # ── save the current choices ──
    c.js(PICK + "('Mode', 'Accept edits')"); c.js(PICK + "('Model', 'Sonnet 5.5')"); c.js(PICK + "('Effort', 'High')")
    c.js("[...document.querySelectorAll('.composer.full .choice.extras label.check')].find((l) => /worktree/.test(l.textContent)).querySelector('input').click()")
    c.click("[data-key=preset-save]")
    check("Save as preset asks for a name, in place, with the keys in the field", c.js("document.activeElement && document.activeElement.dataset.key === 'preset-name'"))
    c.shot("2-desk-naming")
    c.key("Escape")
    check("Escape puts the link back and stays on New session", waited(lambda: c.js("!document.querySelector('.preset-save') && document.activeElement && document.activeElement.dataset.key === 'preset-save'"), 3) and "/new" in c.js("location.hash"))
    c.click("[data-key=preset-save]")
    c.js("document.activeElement.value = 'Careful review'")
    c.key("Enter")
    saved_ = waited(lambda: values()["start_presets"], 6)
    check("Enter saves the choices under the name, on the server", saved_ and saved_[0] == {"name": "Careful review", "mode": "acceptEdits", "model": "sonnet", "effort": "high", "worktree": True, "code": False, "default": False}, saved_)
    chips = waited(lambda: c.js(CHIPS), 5)
    check("a row of presets appears, its chip on", chips == [["Careful review", "true", False]], chips)
    check("the keys land on the new chip", c.js("document.activeElement && document.activeElement.dataset.key === 'preset:Careful review'"))
    check("Save as preset steps aside while the choices are a preset", c.js("!document.querySelector('[data-key=preset-save]')"))
    check("the row sits above Mode, under the task", c.js("(() => { const r = document.querySelector('.choice.presets'), m = document.querySelector('.composer.full [aria-label=Mode]'); return !!(r.compareDocumentPosition(m) & Node.DOCUMENT_POSITION_FOLLOWING); })()"))
    c.shot("3-desk-saved")

    # ── a chip puts its choices back, and starts nothing ──
    c.js(PICK + "('Mode', 'Plan')"); c.js(PICK + "('Effort', 'Default')")
    check("a change turns the chip off and brings the link back", c.js(CHIPS) == [["Careful review", "false", False]] and c.js("!!document.querySelector('[data-key=preset-save]')"), c.js(CHIPS))
    c.js("document.querySelector('[data-key=\"preset:Careful review\"]').focus()")
    c.key("Enter")
    now = c.js(CHOSEN)
    check("Enter on a chip puts its choices back", now == {"mode": "Accept edits", "model": "Sonnet 5.5", "effort": "High", "tree": True, "code": False}, now)
    check("the chip is on again, the keys still on it", c.js(CHIPS) == [["Careful review", "true", False]] and c.js("document.activeElement.dataset.key === 'preset:Careful review'"))
    check("a chip starts nothing: Start still does", len(api("GET", "/api/state")[1].get("sessions", [])) == sessions_before and "/new" in c.js("location.hash"))

    # ── one that skips permissions ──
    c.js(PICK + "('Mode', 'Skip permissions')"); c.js(PICK + "('Model', 'Opus 5.5')")
    c.click("[data-key=preset-save]")
    check("naming one that skips permissions says it can't be the default", "can't be the default" in (c.js("(document.querySelector('.preset-warn') || {}).textContent") or ""))
    c.js("document.activeElement.value = 'careful REVIEW'")
    c.key("Enter")
    check("a name already used is refused in words, the field kept", waited(lambda: c.js("(() => { const e = document.querySelector('.preset-error'); return e && /already a preset/.test(e.textContent) && document.activeElement.dataset.key === 'preset-name'; })()"), 5))
    c.js(f"document.activeElement.value = {json.dumps(LONG)}")
    c.click("[data-key=preset-keep]")
    waited(lambda: len(values()["start_presets"]) == 2, 6)
    chips = waited(lambda: c.js(CHIPS) if len(c.js(CHIPS) or []) == 2 else None, 5)
    check("the second preset is saved and marked as skipping permissions", chips and chips[1] == [LONG, "true", True], chips)
    edge = c.js("getComputedStyle(document.querySelector('.preset-chip.skips')).boxShadow")
    trouble = c.js("getComputedStyle(document.documentElement).getPropertyValue('--trouble').trim()")
    check("its chip carries the rose edge, the hub's warning", edge and "2px 0px 0px" in edge, (edge, trouble))
    check("a screen reader hears that it skips permissions", "Skip permissions" in c.js("document.querySelector('.preset-chip.skips').textContent"))
    check("its chip has a warning mark before the name, not colour alone", c.js("(() => { const b = document.querySelector('.preset-chip.skips'), g = b.querySelector('.preset-warn-glyph'); return !!g && !!g.querySelector('svg') && g.getAttribute('aria-hidden') === 'true' && g.nextElementSibling.classList.contains('preset-label') && getComputedStyle(g).color !== getComputedStyle(b).color; })()"))
    check("a chip that doesn't skip permissions has no warning mark", c.js("![...document.querySelectorAll('.preset-chip:not(.skips)')].some((b) => b.querySelector('.preset-warn-glyph'))"))
    c.js(PICK + "('Mode', 'Auto')")
    check("a tile choice is the project's last used (as before presets)", waited(lambda: (kept_start() or {}).get("mode") == "auto", 5), kept_start())
    c.click(".preset-chip.skips")
    check("choosing it only sets the mode, as the tile does; Claude Code still asks as it does today", c.js(CHOSEN)["mode"] == "Skip permissions" and len(api("GET", "/api/state")[1].get("sessions", [])) == sessions_before)
    time.sleep(0.8)
    check("a chip alone keeps nothing: the project's last-used mode is unchanged until Start", (kept_start() or {}).get("mode") == "auto", kept_start())
    check("chips are a named radio group with one Tab stop, the chip that's on", c.js("(() => { const g = document.querySelector('.preset-chips'), kids = [...g.children]; return g.getAttribute('role') === 'radiogroup' && !!document.getElementById(g.getAttribute('aria-labelledby')) && kids.every((b) => b.tagName === 'BUTTON' && b.getAttribute('role') === 'radio') && kids.filter((b) => b.tabIndex === 0).length === 1 && kids.find((b) => b.tabIndex === 0).getAttribute('aria-checked') === 'true'; })()"))
    c.js("document.querySelector('.preset-chip.skips').focus()")
    c.key("ArrowLeft", "ArrowLeft")
    check("an arrow moves the choice to the next chip, the keys with it", c.js("document.activeElement.dataset.key") == "preset:Careful review" and c.js(CHOSEN)["mode"] == "Accept edits", (c.js("document.activeElement.dataset.key"), c.js(CHOSEN)))
    c.js("document.querySelector('.preset-chip.skips').click()")
    check("no overflow on the desk page", not c.js(SPILLS), c.js(SPILLS))
    c.shot("4-desk-two")

    # ── narrow windows ──
    for width in (600, 420):
        c.call("Emulation.setDeviceMetricsOverride", width=width, height=900, deviceScaleFactor=1, mobile=False)
        time.sleep(0.5)
        check(f"no overflow or cut text at {width} px", not c.js(SPILLS), c.js(SPILLS))
        c.shot(f"5-window-{width}")
    c.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)

    # ── Settings: the list ──
    check("Settings › New sessions opens", go(c, "#/settings/sessions", "document.querySelector('[data-setting=start_presets]')"))
    rows = c.js("[...document.querySelectorAll('.preset-row')].map((r) => [r.dataset.preset, r.classList.contains('skips'), r.querySelector('.preset-facts').textContent])")
    check("with no default preset, no line about one under Mode, Model and Effort", c.js("!document.querySelector('[data-key=preset-rules]')"))
    check("the lead says a default preset wins, with the feature on", "unless one of your presets is the default" in (c.js("document.querySelector('.set-lead').textContent") or ""))
    check("the presets are listed, each with what it holds", rows and [r[0] for r in rows] == ["Careful review", LONG] and "Accept edits · Sonnet 5.5 · High effort · own worktree" == rows[0][2] and rows[1][2].startswith("Skip permissions") and rows[1][1], rows)
    check("one that skips permissions has no way to be the default", c.js(f"!document.querySelector('[data-key=\"preset-default:{LONG}\"]') && /Never the default/.test(document.querySelector('.preset-row.skips').textContent)"))
    c.js("document.querySelector('[data-setting=start_presets]').scrollIntoView({ block: 'center' })"); time.sleep(0.2)
    c.shot("6-settings-list")
    check("no overflow in Settings", not c.js(SPILLS), c.js(SPILLS))
    c.js("(() => { const i = document.querySelector('[data-key=\"preset-name:Careful review\"]'); i.focus(); i.select(); })()")
    c.call("Input.insertText", text="Careful")
    c.key("Enter")
    check("a name changed in place is kept", waited(lambda: [x["name"] for x in values()["start_presets"]] == ["Careful", LONG], 6), values()["start_presets"])
    c.click("[data-key='preset-default:Careful']")
    check("Make default makes it the default", waited(lambda: values()["start_presets"][0]["default"] is True, 6))
    check("the button says it is the default", waited(lambda: c.js("(() => { const b = document.querySelector('[data-key=\"preset-default:Careful\"]'); return b && b.getAttribute('aria-pressed') === 'true' && b.textContent === 'Default'; })()"), 4))
    rules = waited(lambda: c.js("(() => { const n = document.querySelector('[data-key=preset-rules]'); if (!n) return null; const row = n.closest('[data-setting]'); return [n.textContent, row && row.dataset.setting]; })()"), 4)
    check("a line in the Effort row says the default preset decides Mode, Model and Effort", rules and "Your default preset, Careful, decides Mode, Model and Effort" in rules[0] and rules[1] == "default_effort", rules)
    c.js("document.querySelector('[data-key=preset-rules]').scrollIntoView({ block: 'center' })"); time.sleep(0.2)
    c.shot("6b-settings-default-note")
    c.click("[data-key='preset-down:Careful']")
    check("a preset moves down", waited(lambda: [x["name"] for x in values()["start_presets"]] == [LONG, "Careful"], 6))
    check("the keys follow it", waited(lambda: c.js("document.activeElement && document.activeElement.dataset.key") == "preset-up:Careful", 3), c.js("document.activeElement && document.activeElement.dataset.key"))

    # ── the default is what New session starts with ──
    api("POST", f"/api/p/{NAME}/start", {"mode": "plan", "model": "haiku", "effort": "", "code": False})  # the project's own last choice
    go(c, f"#/p/{NAME}/new", NEW)
    now = c.js(CHOSEN)
    check("New session starts with the default preset, over the project's last choice", now == {"mode": "Accept edits", "model": "Sonnet 5.5", "effort": "High", "tree": True, "code": False}, now)
    check("and its chip is on", ["Careful", "true", False] in (c.js(CHIPS) or []), c.js(CHIPS))
    check("no script errors at a desk", not c.errors, c.errors[:3])
    shut(c); pages.remove(c)

    # ── a phone ──
    ph = page_of(390, 844, True)
    pages.append(ph)
    go(ph, f"#/p/{NAME}/new", NEW)
    check("on a phone the presets are one row that scrolls sideways", ph.js("(() => { const r = document.querySelector('.preset-chips'); return getComputedStyle(r).flexWrap === 'nowrap' && getComputedStyle(r).overflowX === 'auto'; })()"))
    check("on a phone the chips and the link are big enough to tap", not ph.js(SMALL), ph.js(SMALL))
    check("a long name is cut with its full name to read", ph.js(f"(() => {{ const b = document.querySelector('[data-key=\"preset:{LONG}\"]'); return b.title.startsWith({json.dumps(LONG)}); }})()"))
    check("no overflow on a phone", not ph.js(SPILLS), ph.js(SPILLS))
    effort = ph.js("[...document.querySelectorAll('.composer.full [aria-label=Effort] button')].map((b) => [b.textContent, b.scrollWidth <= b.clientWidth + 1, Math.round(b.getBoundingClientRect().height)])")
    check("on a phone each Effort choice fits its box on one line", effort and all(fits and hgt < 60 for _, fits, hgt in effort), effort)
    ph.shot("7-phone-new")
    ph.js("document.querySelector('.composer.full [aria-label=Effort]').scrollIntoView({ block: 'center' })"); time.sleep(0.2)
    ph.shot("7a-phone-effort")
    ph.js("scrollTo(0, 0)")
    # Four chips and more: the row runs past the edge, and the edge fades
    two = values()["start_presets"]
    put(start_presets=two + [{"name": "Docs pass", "mode": "acceptEdits", "model": "haiku", "effort": "low", "worktree": False, "code": False},
                             {"name": "Tests only", "mode": "plan", "model": "sonnet", "effort": "medium", "worktree": False, "code": True}])
    ph.call("Page.navigate", url="about:blank"); time.sleep(0.3)
    go(ph, f"#/p/{NAME}/new", "document.querySelectorAll('.preset-chip').length === 4")
    fade = waited(lambda: ph.js("(() => { const r = document.querySelector('.preset-chips'); const m = getComputedStyle(r).webkitMaskImage || getComputedStyle(r).maskImage; return r.scrollWidth > r.clientWidth && r.classList.contains('more-right') && !r.classList.contains('more-left') && m && m !== 'none' ? m : null; })()"), 4)
    check("with 4 chips on a phone the right edge fades, saying there are more", fade, fade)
    ph.js("document.querySelector('.preset-chips').scrollIntoView({ block: 'center' })"); time.sleep(0.2)
    ph.shot("7b-phone-four-chips")
    ph.js("(() => { const r = document.querySelector('.preset-chips'); r.scrollLeft = r.scrollWidth; r.dispatchEvent(new Event('scroll')); })()")
    check("scrolled to the end, the left edge fades instead", waited(lambda: ph.js("(() => { const r = document.querySelector('.preset-chips'); return r.classList.contains('more-left') && !r.classList.contains('more-right'); })()"), 3))
    ph.shot("7c-phone-four-chips-end")
    check("no overflow with four chips on a phone", not ph.js(SPILLS), ph.js(SPILLS))
    put(start_presets=two)
    ph.call("Page.navigate", url="about:blank"); time.sleep(0.3)
    go(ph, f"#/p/{NAME}/new", NEW)
    ph.js(PICK + "('Mode', 'Plan')")
    ph.click("[data-key=preset-save]")
    check("on a phone naming is big enough to tap and type", not ph.js(SMALL) and ph.js("parseFloat(getComputedStyle(document.querySelector('.preset-name-in')).fontSize) >= 16"), ph.js(SMALL))
    ph.shot("8-phone-naming")
    go(ph, "#/settings/sessions", "document.querySelector('.preset-row')")
    check("Settings on a phone: buttons big enough to tap", not ph.js(SMALL), ph.js(SMALL))
    check("Settings on a phone: nothing spills", not ph.js(SPILLS), ph.js(SPILLS))
    check("Settings on a phone: a preset's name field shows a faint underline at rest", "inset" in (ph.js("getComputedStyle(document.querySelector('.preset-rename')).boxShadow") or ""), ph.js("getComputedStyle(document.querySelector('.preset-rename')).boxShadow"))
    ph.js("document.querySelector('[data-setting=start_presets]').scrollIntoView({ block: 'center' })"); time.sleep(0.2)
    ph.shot("9-phone-settings")
    check("no script errors on a phone", not ph.errors, ph.errors[:3])
    shut(ph); pages.remove(ph)

    # ── eight presets, and one whose model is no longer offered ──
    two = values()["start_presets"]
    eight = two + [{"name": f"Spare {i}", "mode": "plan", "model": "haiku", "effort": "low", "worktree": False, "code": False} for i in range(5)] + [{"name": "Gone model", "mode": "acceptEdits", "model": "claude-retired-model", "effort": "", "worktree": False, "code": False}]
    check("eight presets are kept", put(start_presets=eight)[0] == 200)
    e8 = page_of(1440, 900, False)
    pages.append(e8)
    go(e8, f"#/p/{NAME}/new", "document.querySelectorAll('.preset-chip').length === 8")
    e8.js(PICK + "('Mode', 'Auto')"); e8.js(PICK + "('Effort', 'Max')")
    full = e8.js("(() => { const f = document.querySelector('[data-key=preset-full]'); return f && !document.querySelector('[data-key=preset-save]') ? f.textContent : null; })()")
    check("at eight, Save as preset says 8 is the most instead of offering a save that would fail", full and "8 presets is the most" in full, full)
    model_was = e8.js(CHOSEN)["model"]
    e8.click("[data-key='preset:Gone model']")
    note = e8.js("(document.querySelector('.preset-note') || {}).textContent")
    check("a preset whose model isn't offered says so, and the model stays as it was", note and "claude-retired-model" in note and "isn't offered" in note and e8.js(CHOSEN)["model"] == model_was, (note, e8.js(CHOSEN)))
    e8.js("document.querySelector('.choice.presets').scrollIntoView({ block: 'center' })"); time.sleep(0.2)
    e8.shot("9b-desk-eight")
    e8.js(PICK + "('Model', 'Opus 5.5')")
    check("choosing a model takes the note away", e8.js("!document.querySelector('.preset-note')"))
    check("no script errors with eight", not e8.errors, e8.errors[:3])
    shut(e8); pages.remove(e8)
    put(start_presets=two)

    # ── light, reduced motion ──
    put(theme="light")
    l = page_of(1440, 900, False, light=True, reduce=True)
    pages.append(l)
    go(l, f"#/p/{NAME}/new", NEW)
    check("the light theme is on", waited(lambda: l.js("document.documentElement.dataset.theme === 'light'"), 5))
    l.js(PICK + "('Mode', 'Plan')")
    l.click("[data-key=preset-save]")
    l.js("document.activeElement.value = 'Read only'")
    l.key("Enter")
    waited(lambda: l.js("!!document.querySelector('.preset-chip.new')"), 5)
    check("with reduced motion a new chip doesn't move", l.js("getComputedStyle(document.querySelector('.preset-chip.new')).animationName") == "none")
    l.shot("10-light")
    check("no overflow in the light theme", not l.js(SPILLS), l.js(SPILLS))
    put(theme=held.get("theme", "dark"))
    shut(l); pages.remove(l)

    # ── delete ──
    o = page_of(1440, 900, False)
    pages.append(o)
    go(o, "#/settings/sessions", "document.querySelector('.preset-row')")
    before = values()["start_presets"]
    check("three presets before deleting, Careful in the middle and the default", [x["name"] for x in before] == [LONG, "Careful", "Read only"] and before[1]["default"], before)
    o.click("[data-key='preset-delete:Careful']")
    check("Delete takes it away at once, no question", waited(lambda: [x["name"] for x in values()["start_presets"]] == [LONG, "Read only"], 6) and o.js("!document.querySelector('dialog[open]')"), values()["start_presets"])
    toast_ = waited(lambda: o.js("(() => { const t = document.getElementById('toast'); const b = t.querySelector('[data-key=toast-act]'); return t.classList.contains('show') && b ? [t.textContent, b.textContent] : null; })()"), 4)
    check("a toast says so and offers Undo", toast_ and "Deleted the preset Careful" in toast_[0] and toast_[1] == "Undo", toast_)
    o.shot("12-deleted-undo")
    o.click("#toast [data-key=toast-act]")
    back = waited(lambda: values()["start_presets"] if [x["name"] for x in values()["start_presets"]] == [LONG, "Careful", "Read only"] else None, 6)
    check("Undo puts it back in its place, as it was (still the default)", back and back[1] == before[1], values()["start_presets"])
    check("the list shows it back in place, the keys on its name", waited(lambda: o.js("[...document.querySelectorAll('.preset-row')].map((r) => r.dataset.preset).join('|')") == f"{LONG}|Careful|Read only", 4) and o.js("document.activeElement && document.activeElement.dataset.key") == "preset-name:Careful", (o.js("[...document.querySelectorAll('.preset-row')].map((r) => r.dataset.preset)"), o.js("document.activeElement && document.activeElement.dataset.key")))
    o.click("[data-key='preset-delete:Read only']")
    check("Delete takes a preset away", waited(lambda: [x["name"] for x in values()["start_presets"]] == [LONG, "Careful"], 6), values()["start_presets"])

    # ── switched off ──
    put(feature_presets=False)
    o.call("Page.navigate", url="about:blank"); time.sleep(0.3)  # a fresh load reads the switch at once (an open page within a minute)
    go(o, f"#/p/{NAME}/new", NEW)
    time.sleep(0.5)
    check("switched off: no chips and no Save as preset", o.js("!document.querySelector('.choice.presets, .preset-chip, [data-key=preset-save]')"))
    now = o.js(CHOSEN)
    check("switched off: the default preset no longer applies (the project's own choice does)", now["mode"] == "Plan" and not now["tree"], now)  # Plan: the project's last choice, made on the light page
    go(o, "#/settings/sessions", "document.querySelector('[data-setting=default_mode]')")
    check("switched off: Settings doesn't list them", o.js("!document.querySelector('[data-setting=start_presets]')"))
    check("switched off: no line about a default preset, and the lead doesn't mention presets", o.js("!document.querySelector('[data-key=preset-rules]')") and "preset" not in (o.js("document.querySelector('.set-lead').textContent") or "x preset"), o.js("document.querySelector('.set-lead').textContent"))
    check("switched off: they are still kept, for when it's back on", [x["name"] for x in values()["start_presets"]] == [LONG, "Careful"])
    o.shot("11-off")
    check("no script errors with it off", not o.errors, o.errors[:3])
except Exception as error:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    check("the run went to its end", False, repr(error))
finally:
    put(start_presets=held.get("start_presets", []), feature_presets=held.get("feature_presets", True), theme=held.get("theme", "dark"))
    for page in pages:
        shut(page)
    try:
        remove_project(NAME)
    except Exception as e:  # noqa: BLE001 — cleanup goes on
        print("could not remove the throwaway project:", e)
    if chrome:
        chrome.terminate()
        chrome.wait()
    shutil.rmtree(profile, ignore_errors=True)

print(f"\n{'All passed' if not failures else f'{failures} failed'}  (screenshots: {OUT})")
sys.exit(1 if failures else 0)
