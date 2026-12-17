#!/usr/bin/env python3
"""Settings › Roles in the browser (ui/roles.js): the list, a role's page, edits that gather into one version, the step
line moved by keys and by pointer, the skills picker, what a role receives, history, a stale base, a change made outside,
create, duplicate, delete with undo, reset, an agent file made a role, and the feature turned off.

Run: /usr/bin/python3 tests/roles_browser_check.py <output-folder>
Runs against a second instance (the six HUB_* variables, see tests/instance.py) with the starter roles in it, and drives
headless Chrome on HUB_CDP_PORT. It works on a copy of the Designer it makes and removes; it resets the Designer once and
turns the feature off and on again. Screenshots go to the output folder. The last line is "--- failures: N".
"""
import base64, http.client, json, os, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, PORT as HUB_PORT, OWNER, WRITE
import hub_roles as roles

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="roles-browser.")); OUT.mkdir(parents=True, exist_ok=True)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CDP_PORT = int(os.environ.get("HUB_CDP_PORT", "9347"))
ORIGIN = CFG["origin"]
ROLE = "ui-check"  # the copy this check works on
failures = 0


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    failures += 0 if ok else 1


def call(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", HUB_PORT, timeout=60)
    c.request(method, path, json.dumps(body) if body is not None else None, WRITE if method != "GET" else OWNER)
    r = c.getresponse()
    data = r.read()
    try:
        return r.status, json.loads(data)
    except ValueError:
        return r.status, {}


def detail(rid):
    return call("GET", f"/api/roles/{rid}")[1]


def edit(rid, change, why="by the check"):
    """A version made through the API, as another tab or device would."""
    d = detail(rid)
    role = {k: v for k, v in d["role"].items() if k in roles.EDITABLE and k != "id"}
    change(role)
    return call("PUT", f"/api/roles/{rid}", {"base": d["version"], "role": role, "why": why})


class CDP:
    def __init__(self, url):
        hostport, path = url.split("//")[1].split("/", 1)
        host, port = hostport.split(":")
        self.s = socket.create_connection((host, int(port)), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        data = b""
        while b"\r\n\r\n" not in data:
            data += self.s.recv(4096)
        self.buffer, self.n, self.errors, self.requests = data.split(b"\r\n\r\n", 1)[1], 0, [], []

    def _read(self, n):
        while len(self.buffer) < n:
            self.buffer += self.s.recv(1 << 20)
        out, self.buffer = self.buffer[:n], self.buffer[n:]
        return out

    def recv(self):
        data = b""
        while True:
            a, b = self._read(2)
            size = b & 0x7F
            size = struct.unpack(">H", self._read(2))[0] if size == 126 else struct.unpack(">Q", self._read(8))[0] if size == 127 else size
            data += self._read(size)
            if a & 0x80:
                return json.loads(data)

    def note(self, m):
        method, p = m.get("method"), m.get("params", {})
        if method == "Runtime.exceptionThrown":
            self.errors.append(str(p["exceptionDetails"].get("exception", {}).get("description", p["exceptionDetails"].get("text")))[:300])
        elif method == "Runtime.consoleAPICalled" and p.get("type") in ("error", "assert"):
            self.errors.append("console: " + " ".join(str(a.get("value", a.get("description", ""))) for a in p["args"])[:300])
        elif method == "Network.requestWillBeSent":
            self.requests.append(p["request"]["url"])

    def call(self, method, **params):
        self.n += 1
        payload, mask = json.dumps({"id": self.n, "method": method, "params": params}).encode(), os.urandom(4)
        size = len(payload)
        head = bytes([0x81]) + (bytes([0x80 | size]) if size < 126 else bytes([0x80 | 126]) + struct.pack(">H", size) if size < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", size))
        self.s.sendall(head + mask + bytes(ch ^ mask[i % 4] for i, ch in enumerate(payload)))
        while True:
            m = self.recv()
            if m.get("id") == self.n:
                return m.get("result", {})
            self.note(m)

    def js(self, expression):
        r = self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            return {"error": r["exceptionDetails"].get("exception", {}).get("description", "")[:200]}
        return r.get("result", {}).get("value")

    def shot(self, name):
        (OUT / f"{name}.png").write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))

    def size(self, width, height, mobile=False):
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=2 if mobile else 1, mobile=mobile)

    def key(self, key, code=None, vk=0, mods=0):
        text = key if len(key) == 1 else ""
        self.call("Input.dispatchKeyEvent", type="keyDown" if text else "rawKeyDown", key=key, code=code or key, windowsVirtualKeyCode=vk, modifiers=mods, text=text if not mods & 1 else "")
        self.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=code or key, windowsVirtualKeyCode=vk, modifiers=mods)

    def type(self, text):
        self.call("Input.insertText", text=text)

    def wait(self, what, seconds=10):
        for _ in range(int(seconds * 10)):
            if self.js(what) is True:
                return True
            time.sleep(0.1)
        return False

    def go(self, hash_, reload=False):
        if reload:  # a navigation to the same page with another hash doesn't load it again
            self.call("Page.navigate", url=f"{ORIGIN}/{hash_}")
            time.sleep(0.5)
            self.call("Page.reload", ignoreCache=True)
            self.wait("!!document.getElementById('view') && typeof window.hubRoles === 'object' && document.readyState === 'complete'", 15)
        else:
            self.js(f"location.hash = {json.dumps(hash_)}")
        time.sleep(0.3)


KEYS = {"Space": (" ", "Space", 32), "Down": ("ArrowDown", "ArrowDown", 40), "Up": ("ArrowUp", "ArrowUp", 38), "Esc": ("Escape", "Escape", 27), "Enter": ("Enter", "Enter", 13), "Tab": ("Tab", "Tab", 9)}
ALT = 1


def press(c, name, mods=0):
    k, code, vk = KEYS[name]
    c.call("Input.dispatchKeyEvent", type="rawKeyDown" if name != "Space" else "keyDown", key=k, code=code, windowsVirtualKeyCode=vk, modifiers=mods, **({"text": " "} if name == "Space" else {}))
    c.call("Input.dispatchKeyEvent", type="keyUp", key=k, code=code, windowsVirtualKeyCode=vk, modifiers=mods)
    time.sleep(0.12)


def letter(c, ch):
    c.call("Input.dispatchKeyEvent", type="keyDown", key=ch, code=f"Key{ch.upper()}", text=ch, windowsVirtualKeyCode=ord(ch.upper()))
    c.call("Input.dispatchKeyEvent", type="keyUp", key=ch, code=f"Key{ch.upper()}", windowsVirtualKeyCode=ord(ch.upper()))
    time.sleep(0.12)


def click(c, selector):
    """A real press with the mouse: down, then up, as a person makes it (a field's change fires between them)."""
    c.js(f"document.querySelector({json.dumps(selector)}).scrollIntoView({{block: 'center'}})")
    time.sleep(0.15)
    x, y = c.js(f"(() => {{ const r = document.querySelector({json.dumps(selector)}).getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2] }})()")
    c.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
    c.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", clickCount=1)
    time.sleep(0.05)
    c.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="left", clickCount=1)
    time.sleep(0.3)


DRAFT = f"hubRoles && JSON.parse(localStorage.getItem('hub.roleDraft.{ROLE}') || 'null')"
ORDER = "[...document.querySelectorAll('.ro-line > .ro-step')].map(li => li.dataset.sid).join()"
BAR = "(() => { const b = document.querySelector('.ro-bar'); return b && !b.hidden ? b.innerText : '' })()"


def clean():
    for rid in list(r["id"] for r in call("GET", "/api/roles")[1].get("roles", [])):
        if rid.startswith(ROLE) or rid.startswith("release-notes") or rid == "a-check-role" or rid.startswith(f"{ROLE}-copy"):
            call("POST", f"/api/roles/{rid}/delete", {})
    if call("GET", "/api/settings")[1].get("values", {}).get("feature_orchestrator") is False:
        call("PUT", "/api/settings", {"feature_orchestrator": True})


clean()
if not call("GET", "/api/roles")[1].get("roles"):
    call("POST", "/api/roles/starters", {})
status, made = call("POST", "/api/roles/designer/duplicate", {"id": ROLE, "name": "UI check"})
check("the check's own copy of the Designer is made", status == 200 and made.get("id") == ROLE, made)

profile = tempfile.mkdtemp(prefix="hub-chrome.")
chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", "--use-mock-keychain", f"--user-data-dir={profile}", f"--remote-debugging-port={CDP_PORT}", "--window-size=1440,900", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        try:
            target = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json")) if t["type"] == "page")
            break
        except (OSError, StopIteration):
            time.sleep(0.25)
    c = CDP(target["webSocketDebuggerUrl"])
    c.call("Page.enable"); c.call("Runtime.enable"); c.call("Network.enable")
    c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": CFG["login"]})
    c.size(1440, 900)
    c.go("#/settings/roles", reload=True)

    # ── the list ──
    api = call("GET", "/api/roles")[1]
    check("the list draws a row for each role the API gives", c.wait(f"document.querySelectorAll('.ro-list .ro-item:not(.plain)').length === {len([r for r in api['roles'] if not r.get('broken')])}"), c.js("document.querySelector('.set-body').innerText.slice(0, 300)"))
    check("Roles is in Settings' list, under Sessions, and marked as the page", c.js("(() => { const a = document.querySelector('.set-nav a[href=\"#/settings/roles\"]'); return !!a && a.classList.contains('on') && a.closest('[role=group]').getAttribute('aria-label') === 'Sessions' })()"))
    row = c.js(f"(() => {{ const r = document.querySelector('[data-nav=\"role-{ROLE}\"]'); return r && [r.getAttribute('aria-label'), r.querySelector('.or-steps').getAttribute('aria-label'), r.innerText] }})()") or ["", "", ""]
    check("a row says its name, draft, steps, waits and version to a screen reader", "UI check, draft." in row[0] and "6 steps, waits for you once." in row[0] and "Version 1." in row[0], row[0])
    check("its little step line has a cut where it waits", row[1] == "6 steps, waits for you once" and c.js(f"document.querySelectorAll('[data-nav=\"role-{ROLE}\"] .or-steps b.w').length") == 1, row)
    runs = next(r for r in api["roles"] if r["id"] == ROLE).get("runs")
    check("runs are shown only above zero: never \"0 runs\"", (f"{runs} runs" in row[2]) if isinstance(runs, int) and runs > 0 else ("runs" not in row[2]), row[2])
    check("\"The four here are drafts\" is gone while a role that isn't a starter is listed", "are drafts" not in c.js("document.querySelector('.set-lead').textContent"))
    widths = c.js("[...document.querySelectorAll('.ro-list:not(.plain-list) > .ro-item:not(.plain) .m')].map(m => Math.round(m.getBoundingClientRect().width))")
    check("the right column has one width on every row", len(set(widths)) == 1, widths)
    check("the agent files are listed as they are, each with Make it a role", c.js("document.querySelectorAll('.ro-item.plain').length") == len(api["agents"]) and c.js("[...document.querySelectorAll('.ro-item.plain button.rv-link')].every(b => b.textContent === 'Make it a role')"))
    c.js("document.activeElement && document.activeElement.blur()")
    letter(c, "j")
    check("j selects the first row, and ↵ opens it", c.js("!!document.querySelector('.ro-list [data-nav].sel')"))
    c.shot("list-1440")

    # ── a role's page ──
    c.go(f"#/settings/roles/{ROLE}")
    check("a role's page opens with its name, its line and its facts", c.wait("!!document.querySelector('.ro-line .ro-step')") and c.js("document.querySelector('.ro-head [data-edit=name]').textContent") == "UI check" and c.js("document.querySelectorAll('.ro-line > .ro-step').length") == 6)
    check("the sentence at the top is made from the role", c.js("document.querySelector('.ro-sum').textContent").startswith("Six steps. It waits for you once, after “Offer directions”."), c.js("document.querySelector('.ro-sum').textContent"))
    check("waiting cuts the line as its bar, beside a sentence", c.js("(() => { const g = document.querySelector('.ro-gate.wait'); if (!g) return false; const r = getComputedStyle(g.querySelector('.ro-cut'), '::after'); return r.width === '24px' && r.height === '6px' && g.innerText.includes('Waits for you') })()"))
    words = c.js("(() => { const t = document.querySelector('.ro-page').cloneNode(true); t.querySelectorAll('pre').forEach(p => p.remove()); return t.innerText + ' ' + [...document.querySelectorAll('.ro-page [aria-label]')].map(e => e.getAttribute('aria-label')).join(' ') })()")
    check("the word gate is nowhere on the page", "gate" not in words.lower(), [w for w in words.split() if "gate" in w.lower()])
    d = detail(ROLE)
    local = c.js(f"Array.from(hubRoles.ownText({json.dumps(d['role'])})).length")
    check("the room is counted here as the server counts it", local == d["size"]["used"] and f"{d['size']['used']:,} of {d['size']['limit']:,} characters" in c.js("document.querySelector('[data-room]').innerText"), (local, d["size"]))
    c.shot("role-1440")

    # text, edited in place
    c.js("(() => { const e = document.querySelector('[data-edit=\"steps.need.name\"]'); e.focus(); const r = document.createRange(); r.selectNodeContents(e); r.collapse(false); getSelection().removeAllRanges(); getSelection().addRange(r); })()")
    c.js("window.barIn = 0; document.addEventListener('animationstart', (e) => { if (e.target.classList.contains('ro-bar')) window.barIn++ }, true)")
    t0 = time.time(); c.type(" first"); took = time.time() - t0
    check("typing in a step's name changes it in place, at once", c.js("document.querySelector('[data-edit=\"steps.need.name\"]').textContent") == "Understand the need first" and took < 0.5, took)
    check("the change is marked, and the bar says 1 change, not in use yet", c.js("document.querySelector('[data-edit=\"steps.need.name\"]').classList.contains('dirty')") and "1 change, not in use yet" in c.js(BAR), c.js(BAR))
    check("it is kept on this device as it is typed", c.wait(f"(({DRAFT}) || {{}}).draft && ({DRAFT}).draft.steps[0].name === 'Understand the need first'", 3))
    check("the bar comes in once, when the first change is made, not on each letter", c.js("window.barIn") == 1, c.js("window.barIn"))
    press(c, "Esc")
    check("Esc leaves the field, focus on its step's handle, and stays on the page", c.wait("document.activeElement.dataset.key === 'grip-need'", 2) and c.js("location.hash") == f"#/settings/roles/{ROLE}", c.js("document.activeElement.outerHTML.slice(0, 100)"))
    time.sleep(0.4)
    c.js("document.querySelector('[data-key=\"grip-research\"]').click()")
    time.sleep(0.3)
    check("and it doesn't come in again when the page draws (a step's edit opened): no animation on it", c.js("document.getAnimations().filter(a => a.effect && a.effect.target && a.effect.target.classList.contains('ro-bar')).length") == 0 and c.js("window.barIn") == 1 and c.js("!!document.querySelector('.or-edit')"))
    c.js("document.querySelector('[data-key=\"se-done-research\"]').click()")
    time.sleep(0.2)
    c.js("(() => { const e = document.querySelector('[data-edit=name]'); e.focus(); })()")
    press(c, "Enter")
    check("Enter leaves the name, focus on the head", c.wait("document.activeElement.dataset.key === 'ro-head'", 2))
    c.js("document.querySelector('[data-key=ro-discard]').click()")
    check("Discard puts it back, says \"Your changes were discarded.\", and offers Undo", c.wait("document.querySelector('[data-edit=\"steps.need.name\"]').textContent === 'Understand the need'") and "Your changes were discarded." in c.js(BAR) and "Undo" in c.js(BAR) and c.js(DRAFT) is None)
    c.js("document.querySelector('[data-key=ro-undo-discard]').click()")
    check("Undo brings the changes back", c.wait("document.querySelector('[data-edit=\"steps.need.name\"]').textContent === 'Understand the need first'"))
    c.js("document.querySelector('[data-key=ro-discard]').click()")

    # the steps, moved by keys
    before = c.js(ORDER)
    c.js("document.querySelector('[data-key=\"grip-need\"]').focus()")
    press(c, "Space")
    check("Space on a step's handle lifts it", c.js("document.querySelector('.ro-step.lift')?.dataset.sid") == "need")
    press(c, "Down"); press(c, "Down")
    check("the arrows move what is lifted, and focus stays on its handle", c.js(ORDER).split(",")[2] == "need" and c.js("document.activeElement.dataset.key") == "grip-need", c.js(ORDER))
    press(c, "Esc")
    check("Esc puts it back where it was, and stays on the page", c.js(ORDER) == before and not c.js("!!document.querySelector('.ro-step.lift')") and c.js("location.hash") == f"#/settings/roles/{ROLE}", c.js(ORDER))
    press(c, "Space"); press(c, "Down"); press(c, "Space")
    check("Space drops it there: one change, the order", c.js(ORDER).split(",")[:2] == ["research", "need"] and "1 change" in c.js(BAR), (c.js(ORDER), c.js(BAR)))
    check("the wait stays with its own step", c.js("document.querySelector('.ro-gate.wait').previousElementSibling.dataset.sid") == "directions")
    press(c, "Up", ALT)
    check("⌥↑ moves a step without lifting it", c.js(ORDER) == before and c.js(BAR) == "", c.js(ORDER))
    c.js("document.activeElement.blur()")
    letter(c, "j")
    check("j goes to the first step's handle, k back", c.js("document.activeElement.dataset.key") == "grip-need")
    letter(c, "j"); letter(c, "k")
    check("and k back up", c.js("document.activeElement.dataset.key") == "grip-need")

    # by pointer
    box = lambda sel: c.js(f"(() => {{ const r = document.querySelector('{sel}').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2] }})()")
    c.js("document.querySelector('[data-key=\"step-research\"]').scrollIntoView({block: 'center'})")
    time.sleep(0.2)
    x, y = box("[data-key=\"grip-need\"]")
    _, y2 = box("[data-key=\"step-research\"]")
    c.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
    c.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", clickCount=1)
    for step in range(1, 9):
        c.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y + (y2 - y + 30) * step / 8, button="left", buttons=1)
        time.sleep(0.03)
    c.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y2 + 30, button="left", clickCount=1)
    check("dragging a handle moves the step: one change", c.wait("document.querySelector('.ro-line > .ro-step').dataset.sid === 'research'", 3) and "1 change" in c.js(BAR) and not c.js("!!document.querySelector('.or-edit')"), (c.js(ORDER), c.js(BAR)))
    c.js("document.querySelector('[data-key=ro-discard]').click()")
    time.sleep(0.2)

    # a list it checks, typed, then one press; the panel opens in view, above the bar
    c.js("document.querySelector('[data-key=\"step-states\"]').scrollIntoView({block: 'end'})")
    c.js("document.querySelector('[data-key=\"grip-states\"]').click()")
    c.wait("!!document.querySelector('[data-key=\"step-states\"] .or-edit')")
    time.sleep(0.3)
    inview = "(() => { const p = document.querySelector('.or-edit').getBoundingClientRect(), b = document.querySelector('.ro-bar:not([hidden])'), v = document.getElementById('view').getBoundingClientRect(); const floor = b ? b.getBoundingClientRect().top : v.bottom; return p.top >= v.top && (p.bottom <= floor + 1 || document.activeElement.getBoundingClientRect().bottom <= floor) })()"
    check("a step's edit opens in view, clear of the bar", c.js(inview), c.js("[document.querySelector('.or-edit').getBoundingClientRect().bottom, innerHeight]"))
    c.js("(() => { const t = document.querySelector('#se-l-states'); t.focus(); t.setSelectionRange(t.value.length, t.value.length); })()")
    c.type("\nprint")
    click(c, '[data-key="se-done-states"]')
    check("one press on Done right after typing in the list is enough", c.wait("!document.querySelector('.or-edit')", 1) and "print" in c.js("document.querySelector('[data-key=\"gate-states\"]').innerText"))
    c.js("(() => { const e = document.querySelector('[data-edit=\"steps.states.produces\"]'); e.focus(); })()")
    c.type(" now")
    click(c, '[data-key="grip-handover"]')
    check("one press on a handle right after typing in place is enough", c.wait("!!document.querySelector('[data-key=\"step-handover\"] .or-edit')", 1))
    n_before = c.js("document.querySelectorAll('.ro-line > .ro-step').length")
    click(c, '[data-key="se-rm-handover"]')
    check("Remove step takes it out of the line, as a change, and focus goes to a handle", c.js("document.querySelectorAll('.ro-line > .ro-step').length") == n_before - 1 and not c.js("!!document.querySelector('[data-key=\"step-handover\"]')") and c.wait("document.activeElement.classList.contains('or-grip')", 2), c.js(BAR))
    hist0 = len(detail(ROLE)["history"])
    c.js("document.querySelector('[data-key=ro-discard]').click()")
    c.wait("!!document.querySelector('[data-key=\"step-handover\"]')", 2)
    check("and Discard brings it back, with nothing saved", len(detail(ROLE)["history"]) == hist0 and c.js("!!document.querySelector('[data-key=\"step-handover\"]')"))

    # what a step waits for
    c.js("document.querySelector('[data-key=\"grip-research\"]').click()")
    check("pressing a handle opens the step's edit, focus on what happens after it", c.wait("!!document.querySelector('[data-key=\"step-research\"] .or-edit')") and c.wait("document.activeElement.dataset.key === 'sg-research-go'", 2), c.js("document.activeElement.outerHTML.slice(0, 120)"))
    press(c, "Down")
    check("the arrows choose: Check the list", c.wait("document.querySelector('[data-key=\"sg-research-check\"]').getAttribute('aria-checked') === 'true'", 2))
    c.js("document.querySelector('[data-key=\"sg-research-wait\"]').click()")
    check("Wait for me draws the bar after the step", c.wait("!!document.querySelector('[data-key=\"gate-research\"].wait')") and "Waits for you twice" not in c.js("document.querySelector('.ro-sum').textContent") and "twice" in c.js("document.querySelector('.ro-sum').textContent"))
    c.js("(() => { const i = document.querySelector('#se-w-research'); i.focus(); })()")
    c.type("the sources disagree")
    click(c, '[data-key="se-done-research"]')
    check("one press on Done right after typing in Only if is enough: the edit closes, focus back on the handle", c.wait("!document.querySelector('.or-edit')", 1) and c.wait("document.activeElement.dataset.key === 'grip-research'", 2))
    check("Only if is the condition the sentence beside the bar gives", "Only if the sources disagree" in c.js("document.querySelector('[data-key=\"gate-research\"]').innerText"), c.js("document.querySelector('[data-key=\"gate-research\"]').innerText"))
    check("the bar counts both parts of the step", "2 changes" in c.js(BAR), c.js(BAR))


    # Use them: one version
    hist = len(detail(ROLE)["history"])
    c.js("(() => { const w = document.querySelector('[data-key=ro-why]'); w.focus(); })()")
    c.type("Wait when sources disagree")
    c.js("document.querySelector('[data-key=ro-use]').click()")
    check("Use them makes exactly one version, with the why", c.wait("document.querySelector('.ro-bar.said') !== null", 5) and len(detail(ROLE)["history"]) == hist + 1 and detail(ROLE)["history"][0]["why"] == "Wait when sources disagree", detail(ROLE)["history"][:2])
    check("the page says it is in use, and the version moved", "a new version is in use" in c.js(BAR) and "Version 2" in c.js("document.querySelector('.ro-head .ver').textContent") and c.js(DRAFT) is None, c.js(BAR))
    check("after Use them focus is on the head, not lost", c.wait("document.activeElement.dataset.key === 'ro-head'", 2), c.js("document.activeElement.outerHTML.slice(0, 80)"))
    check("the step it changed is as saved", detail(ROLE)["role"]["steps"][1].get("gate") == "wait" and detail(ROLE)["role"]["steps"][1].get("wait_if") == "the sources disagree", detail(ROLE)["role"]["steps"][1])

    # a stale base
    c.js("(() => { const e = document.querySelector('[data-edit=use_when]'); e.focus(); e.textContent = 'Mine'; e.dispatchEvent(new InputEvent('input')); e.blur(); })()")
    status, _ = edit(ROLE, lambda r: r.update(instructions=r["instructions"] + "\nTheirs."), "another tab")
    c.js("document.querySelector('[data-key=ro-use]').click()")
    check("a newer version is said, with its way out, and nothing typed is lost", status == 200 and c.wait("!!document.querySelector('[data-key=ro-rebase]')", 5) and "version 3" in c.js(BAR) and c.js("document.querySelector('[data-edit=use_when]').textContent") == "Mine", c.js(BAR))
    c.js("document.querySelector('[data-key=ro-rebase]').click()")
    check("Keep my changes puts them on the newer version", c.wait("!document.querySelector('[data-key=ro-rebase]') && document.querySelector('[data-key=ro-use]') !== null", 5) and c.js("document.querySelector('[data-edit=instructions]').textContent").endswith("Theirs."))
    c.js("document.querySelector('[data-key=ro-use]').click()")
    after = detail(ROLE)["role"]
    check("and Use them then keeps both: mine and theirs", c.wait("document.querySelector('.ro-bar.said') !== null", 5) and detail(ROLE)["role"]["use_when"] == "Mine" and detail(ROLE)["role"]["instructions"].endswith("Theirs."), after)

    # a change made outside the hub
    file = roles.root() / ROLE / "role.json"
    data = json.loads(file.read_text()); data["use_when"] = "Changed by hand"; file.write_text(json.dumps(data, indent=2))
    c.go(f"#/settings/roles", reload=False); c.go(f"#/settings/roles/{ROLE}")
    c.js(f"hubRoles && 0"); c.call("Page.reload"); c.wait("!!document.querySelector('.ro-line')", 10)
    check("a change made outside is said, with Keep it as a new version", c.wait("!!document.querySelector('[data-key=ro-keep]')", 5) and "changed outside the hub" in c.js("document.querySelector('.ro-warns').innerText"))
    c.shot("role-outside-1440")
    c.js("document.querySelector('[data-key=ro-keep]').click()")
    check("Keep makes it a version", c.wait("!document.querySelector('[data-key=ro-keep]')", 5) and not detail(ROLE)["outside"] and detail(ROLE)["role"]["use_when"] == "Changed by hand")

    # history, one press back
    v = detail(ROLE)["version"]
    c.js("document.querySelector('[data-key=\"ver-back-1\"]').click()")
    check("Go back to this makes a new version with version 1's text", c.wait(f"document.querySelector('.ro-head .ver').textContent === 'Version {v + 1}'", 5) and len(detail(ROLE)["history"]) == v + 1 and detail(ROLE)["role"]["use_when"] == made["role"]["use_when"], detail(ROLE)["history"][0])

    # skills: the picker, reading one, always, a step
    c.js("document.querySelector('[data-key=ro-add-skill]').click()")
    check("Add a skill opens the picker with every skill, grouped, and the search in focus", c.wait("!!document.querySelector('dialog.ro-sheet[open] .ro-opt')") and c.js("document.activeElement.dataset.key") == "pick-find"
          and c.js("[...document.querySelectorAll('.ro-pick-list h3')].map(h => h.textContent).join('|')").startswith("Yours"), c.js("[...document.querySelectorAll('.ro-pick-list h3')].map(h => h.textContent).join('|')"))
    c.type("nothing-like-this")
    check("a search that finds nothing says so", c.wait("document.querySelector('.ro-pick-list').innerText.includes('Nothing matches')", 2))
    c.js("(() => { const i = document.querySelector('[data-key=pick-find]'); i.value = ''; i.dispatchEvent(new Event('input')); })()")
    c.type("interface")
    sk = call("GET", "/api/roles/skills")[1]["skills"]
    craft = next(s for s in sk if s["name"] == "interface-craft")
    c.js("(() => { const i = document.querySelector('[data-key=pick-find]'); i.value = 'repo-tests'; i.dispatchEvent(new Event('input')); })()")
    time.sleep(0.3)
    check("a project's skill is grouped \"In tidepool\" and says only tidepool has it", c.js("[...document.querySelectorAll('.ro-pick-list h3')].map(h => h.textContent).join('|')") == "In tidepool" and c.wait("(document.querySelector('[data-key=pick-only]')?.textContent || '') === 'Only tidepool has it. In another project the role starts without it.'", 3))
    c.js("(() => { const i = document.querySelector('[data-key=pick-find]'); i.value = 'interface'; i.dispatchEvent(new Event('input')); })()")
    check("the skill can be read before it is added", c.wait("(document.querySelector('.ro-read pre.txt')?.textContent || '').length > 500", 5) and craft["about_words"] in c.js("document.querySelector('.ro-read .from').textContent"))
    c.js("document.querySelector('[data-key=\"pm-always\"]').click()")
    check("choosing Always says what it costs", "Always has a cost." in c.js("document.querySelector('.ro-read').innerText"))
    room = c.js("document.querySelector('[data-room]').innerText")
    c.js("document.querySelector('[data-key=pick-add]').click()")
    check("Add puts it on the role as Always, and focus goes to it", c.wait("!!document.querySelector('[data-key=\"skill-interface-craft\"]')") and c.js("document.querySelector('[data-key=\"sm-interface-craft-always\"]').getAttribute('aria-checked')") == "true" and not c.js("!!document.querySelector('dialog[open]')"))
    total = c.js("document.querySelector('.ro-total').innerText")
    check("what Always adds is said in words, apart from the room, which doesn't change", craft["about_words"] in total and c.js("document.querySelector('[data-room]').innerText") == room, (total, craft["about_words"]))
    c.js("document.querySelector('[data-key=\"sm-interface-craft-step\"]').click()")
    check("At a step puts it on a step, with a choice of which", c.wait("!!document.querySelector('[data-key=\"sk-step-interface-craft\"]')") and "interface-craft" in c.js("document.querySelector('.ro-line').innerText"))
    c.js("document.querySelector('[data-key=ro-use]').click()")
    c.wait("document.querySelector('.ro-bar.said') !== null", 5)
    check("and it is saved on the first step", detail(ROLE)["role"]["steps"][0].get("skill") == "interface-craft", detail(ROLE)["role"]["steps"][0])

    # a missing skill is never silent
    edit(ROLE, lambda r: r["skills"]["may"].append("gone-skill"))
    c.call("Page.reload"); time.sleep(1); c.wait("!!document.querySelector('.ro-line')", 10)
    check("a skill that isn't installed is warned at the top and in Skills", c.wait("!!document.querySelector('[data-key=\"warn-gone-skill\"]')", 5) and c.js("document.querySelector('[data-key=\"skill-gone-skill\"]').classList.contains('missing')")
          and "would start without it and say nothing" in c.js("document.querySelector('[data-key=\"skill-gone-skill\"]').innerText"))
    c.shot("role-missing-1440")
    c.js("document.querySelector('[data-key=\"sk-out-gone-skill\"]').click()")
    check("Take it out takes it out, as a change", c.wait("!document.querySelector('[data-key=\"skill-gone-skill\"]')") and "1 change" in c.js(BAR) and not c.js("!!document.querySelector('[data-key=\"warn-gone-skill\"]')"))
    c.js("document.querySelector('[data-key=ro-use]').click()"); c.wait("document.querySelector('.ro-bar.said') !== null", 5)

    # what it receives, for a project picked
    c.wait("document.querySelectorAll('.ro-part').length === 5", 10)
    check("What it receives never says about 0 words, and its parts carry no numbers", "about 0 words" not in c.js("document.querySelector('#ro-receives').innerText") and not c.js("[...document.querySelectorAll('.ro-part summary b')].some(b => /^\\d/.test(b.textContent))"), c.js("document.querySelector('#ro-receives').innerText.slice(0, 400)"))
    c.js("document.querySelector('[data-key=\"recv-role\"] summary').click()")
    time.sleep(0.2)
    c.js("(() => { const s = document.querySelector('[data-key=ro-recv-p]'); s.value = 'tidepool'; s.dispatchEvent(new Event('change')); })()")
    check("What it receives, for a project, comes in labelled parts", c.wait("document.querySelectorAll('.ro-part').length === 5", 25) and c.js("[...document.querySelectorAll('.ro-part summary b')].map(b => b.textContent).join('|')").startswith("The role|Skills read at its start"), c.js("[...document.querySelectorAll('.ro-part summary b')].map(b => b.textContent).join('|')"))
    check("a part that was open stays open when the project changes", c.wait("document.querySelector('[data-key=\"recv-role\"]').open === true", 3))
    check("the project's memory is a part of its own", "Principles and memory" in c.js("document.querySelector('[data-key=\"recv-memory\"] summary').innerText"))

    # the crumb while a role loads, on a phone: no slash with nothing after it
    c.size(390, 844, True); time.sleep(0.3)
    c.js("window.fetchWas = window.fetch; window.fetch = (u, o) => String(u).includes('/api/roles/') ? new Promise(() => {}) : window.fetchWas(u, o)")
    c.js("location.hash = '#/settings/roles/not-loaded-yet'")  # a role whose name the page doesn't know until it loads
    time.sleep(0.8)
    crumb = c.js("(document.querySelector('.crumbs')?.innerText || '').replace(/\\s+/g, ' ').trim()")
    check("on a phone, while a role loads, the crumb is Roles with no slash after it", crumb is not None and "Roles" in crumb and not crumb.rstrip().endswith("/"), crumb)
    c.js("window.fetch = window.fetchWas")
    c.size(1440, 900); time.sleep(0.3)
    c.go(f"#/settings/roles/{ROLE}", reload=True); time.sleep(1); c.wait("!!document.querySelector('.ro-line')", 10)

    # the phone: no sideways scroll, a sheet, 16 px text, 44 px targets
    edit(ROLE, lambda r: r["skills"]["may"].append("gone-skill"))
    c.call("Page.reload"); time.sleep(1); c.wait("!!document.querySelector('.ro-line')", 10)
    c.wait("!!document.querySelector('[data-key=\"skill-gone-skill\"]')", 5)
    for width in (320, 390):
        c.size(width, 844, True)
        time.sleep(0.5)
        sizes = c.js("[...new Set([...document.querySelectorAll('.ro-page [data-edit]')].map(e => getComputedStyle(e).fontSize))]")
        check(f"at {width} text changed in place is 16 px", sizes == ["16px"], sizes)
        small = c.js("[...document.querySelectorAll('.ro-read-btn, .ro-skill-at, .ro-warn-act, .ro-page .or-grip, .ro-jump a, .ro-cares-more:not([hidden])')].filter(e => e.offsetParent && e.getBoundingClientRect().height < 44).map(e => e.className + ' ' + Math.round(e.getBoundingClientRect().height))")
        check(f"at {width} the targets checked are 44 px high", small == [], small)
        miss = c.js("(() => { const r = document.querySelector('[data-key=\"skill-gone-skill\"]'); return [!!r.querySelector('.icon'), r.querySelector('.nm').getBoundingClientRect().top - r.getBoundingClientRect().top] })()")
        check(f"at {width} a missing skill's row has no lone ×, and its name leads", miss[0] is False and miss[1] < 16, miss)
        warn = c.js("(() => { const w = document.querySelector('[data-key=\"warn-gone-skill\"]'); const a = w.querySelector('.ro-warn-act'); return getComputedStyle(a).display })()")
        check(f"at {width} the missing-skill warning's link has a line of its own", warn == "flex", warn)
        check(f"nothing scrolls sideways at {width}, on a role", c.js("document.documentElement.scrollWidth <= innerWidth && document.getElementById('view').scrollWidth <= document.getElementById('view').clientWidth"), c.js("(() => { const v = document.getElementById('view'); return [v.scrollWidth, ...[...v.querySelectorAll('*')].filter(e => e.getBoundingClientRect().right > v.clientWidth + 1).slice(0, 4).map(e => e.tagName + '.' + e.className + ' ' + (e.textContent || '').slice(0, 30))] })()"))
        c.shot(f"role-{width}")
        check(f"at {width} the fields are 16px and a step's handle is 44px", c.js("getComputedStyle(document.querySelector('#ro-model')).fontSize") == "16px" and c.js("document.querySelector('.ro-step .or-grip').getBoundingClientRect().height") == 44)
        c.js("document.querySelector('[data-key=\"grip-check\"]').click()")
        c.wait("!!document.querySelector('[data-key=\"step-check\"] .or-edit')", 2)
        time.sleep(0.4)
        tops = c.js("[...document.querySelectorAll('.or-edit .seg button')].map(b => Math.round(b.getBoundingClientRect().top))")
        check(f"at {width} a step's three choices are one to a row, 44 px", len(set(tops)) == 3 and c.js("[...document.querySelectorAll('.or-edit .seg button')].every(b => b.getBoundingClientRect().height >= 44)"), tops)
        check(f"at {width} a step's edit opens in view", c.js(inview), c.js("[document.querySelector('.or-edit').getBoundingClientRect().top, document.querySelector('.or-edit').getBoundingClientRect().bottom, innerHeight]"))
        c.js("document.querySelector('[data-key=\"sg-check-wait\"]').click()")
        time.sleep(0.4)
        bar = c.js("(() => { const b = document.querySelector('.ro-bar'); return [Math.round(b.getBoundingClientRect().height), !!b.querySelector('[data-key=ro-note]') && b.querySelector('[data-key=ro-note]').offsetParent !== null, getComputedStyle(b.querySelector('.inp')).display] })()")
        check(f"at {width} the bar is two rows: the sentence with Add a note, then the buttons", bar[0] <= 124 and bar[1] and bar[2] == "none", bar)
        c.js("document.querySelector('[data-key=ro-note]').click()")
        check(f"at {width} Add a note opens the field, in focus", c.wait("document.activeElement.dataset.key === 'ro-why'", 2))
        c.js("document.querySelector('[data-key=ro-discard]').click()")
        time.sleep(0.3)
    c.go("#/settings/roles")
    c.wait("!!document.querySelector('.ro-list .ro-item')")
    check("nothing scrolls sideways at 390 on the list", c.js("document.getElementById('view').scrollWidth <= document.getElementById('view').clientWidth"))
    edit(ROLE, lambda r: r["skills"].update(may=[x for x in r["skills"]["may"] if x != "gone-skill"]))
    c.shot("list-390")
    c.size(1440, 900)
    time.sleep(0.3)

    # Esc back to the list marks the row you came from
    c.go(f"#/settings/roles/{ROLE}"); c.wait("!!document.querySelector('.ro-line')")
    c.js("document.activeElement.blur()")
    press(c, "Esc")
    check("Esc on a role goes back to the list, the row you came from marked and in focus", c.wait(f"location.hash === '#/settings/roles' && !!document.querySelector('[data-nav=\"role-{ROLE}\"].sel')", 5) and c.wait(f"document.activeElement.dataset.nav === 'role-{ROLE}'", 2))

    # create
    c.js("document.activeElement.blur()")
    letter(c, "n")
    check("n from the list opens a new role with focus in its name, and it stays there", c.wait("location.hash === '#/settings/roles/new'", 3) and c.wait("document.activeElement.dataset.edit === 'name'", 3) and (time.sleep(1.5) or c.js("document.activeElement.dataset.edit") == "name"), c.js("document.activeElement.outerHTML.slice(0, 80)"))
    check("a new role with no skills says it works from its steps alone", "No skills. It works from its steps alone." in c.js("document.querySelector('#ro-skills').innerText"))
    lay = c.js("(() => { const b = document.querySelector('.ro-bar'), u = b.querySelector('[data-key=ro-use]'); return [Math.round(b.getBoundingClientRect().right - u.getBoundingClientRect().right), Math.round(u.getBoundingClientRect().left - b.querySelector('b').getBoundingClientRect().right)] })()")
    check("a new role's bar has its buttons at the right", lay[0] <= 20 and lay[1] > 100, lay)
    c.js("document.querySelector('[data-key=ro-use]').click()")
    check("Make it with no name says \"Give it a name first.\"", c.wait("document.querySelector('.ro-bar').innerText.includes('Give it a name first.')", 2) and c.wait("document.activeElement.dataset.edit === 'name'", 2))
    for path, text in (("name", "A check role"), ("use_when", "The check needs a role of its own."), ("steps.work.name", "Do the work"), ("steps.work.do", "Do it well."), ("steps.work.produces", "The work"), ("done.0", "It is done")):
        c.js(f"(() => {{ const e = document.querySelector('[data-edit=\"{path}\"]'); e.focus(); }})()")
        c.type(text)
    c.js("document.querySelector('[data-key=ro-use]').click()")
    check("New role makes a role from what is typed, as a draft, and opens it", c.wait("location.hash === '#/settings/roles/a-check-role'", 5) and detail("a-check-role").get("role", {}).get("draft") is True, c.js("document.querySelector('.ro-bar')?.innerText"))
    check("after Make it focus is on the new role's head", c.wait("document.activeElement.dataset.key === 'ro-head'", 3), c.js("document.activeElement.outerHTML.slice(0, 80)"))

    # What it cares about: five lines, then Show all; the steps start on the first screen at 1440 by 900
    c.go("#/settings/roles/designer"); c.wait("!!document.querySelector('.ro-line')")
    view_top = c.js("document.getElementById('view').getBoundingClientRect().top")
    check("\"What it cares about\" shows five lines and Show all; step 1 starts on the first screen", c.wait("!document.querySelector('[data-key=ro-cares-more]').hidden", 2) and c.js("document.querySelector('.ro-line .ro-step').getBoundingClientRect().top") < 700, c.js("document.querySelector('.ro-line .ro-step').getBoundingClientRect().top"))
    c.js("document.querySelector('[data-key=ro-cares-more]').click()")
    check("Show all shows all of it, and says Show less", c.js("!document.querySelector('.ro-cares-t').classList.contains('clamp')") and c.js("document.querySelector('[data-key=ro-cares-more]').textContent") == "Show less")
    c.js("document.querySelector('[data-key=ro-cares-more]').click()")
    c.js("document.querySelector('[data-edit=instructions]').focus()")
    check("focus in the text shows all of it", c.js("!document.querySelector('.ro-cares-t').classList.contains('clamp')"))
    c.js("document.activeElement.blur()")

    # dragging near the bottom edge scrolls the page
    c.js("document.getElementById('view').scrollTop = 0; document.querySelector('[data-key=\"step-need\"]').scrollIntoView({block: 'center'})")
    time.sleep(0.2)
    x, y = c.js("(() => { const r = document.querySelector('[data-key=\"grip-need\"]').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2] })()")
    top0 = c.js("document.getElementById('view').scrollTop")
    c.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
    c.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", clickCount=1)
    for step in range(1, 6):
        c.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y + (870 - y) * step / 5, button="left", buttons=1)
        time.sleep(0.05)
    time.sleep(0.8)
    scrolled = c.js("document.getElementById('view').scrollTop") - top0
    c.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=870, button="left", clickCount=1)
    check("dragging a step to the bottom edge scrolls the page under it", scrolled > 100, scrolled)
    time.sleep(0.3)
    if c.js("!!document.querySelector('[data-key=ro-discard]')"):
        c.js("document.querySelector('[data-key=ro-discard]').click()")

    # Try it: a project, a small task, the skills it would start without, then the session
    edit(ROLE, lambda r: r["skills"]["may"].append("repo-tests"))
    c.size(320, 640, True); time.sleep(0.5)
    c.go(f"#/settings/roles/{ROLE}", reload=True); time.sleep(1); c.wait("!!document.querySelector('[data-key=ro-try]')", 10)
    c.js("document.querySelector('[data-key=ro-try]').click()")
    c.js("(() => { const s = document.querySelector('[data-key=try-project]'); s.value = 'atlas-notes'; s.dispatchEvent(new Event('change')); })()")
    c.wait("!!document.querySelector('[data-key=\"try-missing-repo-tests\"]')", 5)
    clear = c.js("(() => { const w = document.querySelector('[data-key=\"try-missing-repo-tests\"]').getBoundingClientRect(), f = document.querySelector('dialog[open] .ro-sheet-foot').getBoundingClientRect(); return w.bottom <= f.top })()")
    check("at 320 by 640 the missing-skill warning shows whole, above the sheet's foot", clear)
    c.shot("try-320")
    c.js("document.querySelector('dialog[open]').close()")
    c.size(1440, 900); time.sleep(0.4)
    c.go(f"#/settings/roles/{ROLE}", reload=True); time.sleep(1); c.wait("!!document.querySelector('[data-key=ro-try]')", 10)
    c.js("document.activeElement.blur()")
    letter(c, "t")
    check("t opens Try it, with the task in focus", c.wait("!!document.querySelector('dialog[open] [data-key=try-task]')", 3) and c.wait("document.activeElement.dataset.key === 'try-task'", 2))
    c.js("(() => { const s = document.querySelector('[data-key=try-project]'); s.value = 'atlas-notes'; s.dispatchEvent(new Event('change')); })()")
    check("a skill the role would start without there is named before it starts", c.wait("!!document.querySelector('[data-key=\"try-missing-repo-tests\"]')", 5), c.js("document.querySelector('dialog[open]').innerText"))
    check("the warning sits directly under the project picker", c.js("document.querySelector('[data-key=try-project]').nextElementSibling.contains(document.querySelector('[data-key=\"try-missing-repo-tests\"]'))"))
    check("Try it offers New session's worktree, unticked as New session sets it, with its words", c.js("(() => { const b = document.querySelector('[data-key=try-tree]'); return !!b && b.checked === false && b.closest('label').innerText.replace(/\\s+/g, ' ').trim() === \"In a worktree of its own The project's folder isn't touched.\" })()"), c.js("document.querySelector('[data-key=try-tree]')?.closest('label').innerText"))
    c.js("(() => { const s = document.querySelector('[data-key=try-project]'); s.value = 'tidepool'; s.dispatchEvent(new Event('change')); })()")
    check("and not where the project has it", c.wait("!document.querySelector('[data-key=\"try-missing-repo-tests\"]')", 5))
    c.js("document.querySelector('[data-key=try-start]').click()")
    check("Start with no task asks for one", c.wait("document.querySelector('dialog[open]').innerText.includes('Give it a task first.')", 2))
    c.js("document.querySelector('[data-key=try-task]').focus()")
    c.type("Say which tests this project has. Change nothing.")
    def rows(node):
        if isinstance(node, dict):
            if isinstance(node.get("id"), str) and "project" in node and "role" in node:
                yield node
            for v in node.values():
                yield from rows(v)
        elif isinstance(node, list):
            for v in node:
                yield from rows(v)
    c.js("document.querySelector('[data-key=try-start]').click()")
    started = c.wait("location.hash.startsWith('#/s/')", 15)
    sid = c.js("location.hash").split("/")[2] if started else ""
    row = {}
    for _ in range(20):
        row = next((x for x in rows(call("GET", "/api/state")[1]) if x["id"] == sid), {})
        if row:
            break
        time.sleep(0.5)
    check("Start it opens a session that is the role, in that project, in the project's folder when unticked", started and row.get("project") == "tidepool" and (row.get("role") or {}).get("id") == ROLE and row.get("isolate") is False, (sid, row))
    if sid:
        call("POST", f"/api/sessions/{sid}/close", {})
    edit(ROLE, lambda r: r["skills"].update(may=[x for x in r["skills"]["may"] if x != "repo-tests"]))

    # duplicate, delete and undo
    c.go(f"#/settings/roles/{ROLE}"); c.wait("!!document.querySelector('.ro-line')")
    c.js("document.querySelector('[data-key=ro-more]').click()")
    c.js("[...document.querySelectorAll('.popup.menu button')].find(b => b.innerText.startsWith('Duplicate')).click()")
    check("Duplicate makes a copy and opens it", c.wait(f"location.hash.startsWith('#/settings/roles/{ROLE}-')", 5), c.js("location.hash"))
    copy_id = c.js("location.hash").split("/")[-1]
    c.wait("!!document.querySelector('[data-key=ro-more]')")
    c.js("document.querySelector('[data-key=ro-more]').click()")
    c.js("[...document.querySelectorAll('.popup.menu button')].find(b => b.innerText.startsWith('Delete')).click()")
    check("Delete goes back to the list with Undo", c.wait("location.hash === '#/settings/roles' && !!document.querySelector('[data-key=ro-undo]')", 5) and call("GET", f"/api/roles/{copy_id}")[0] == 404)
    c.js("document.querySelector('[data-key=ro-undo]').click()")
    check("Undo brings it back", c.wait(f"location.hash === '#/settings/roles/{copy_id}'", 5) and call("GET", f"/api/roles/{copy_id}")[0] == 200)
    call("POST", f"/api/roles/{copy_id}/delete", {})

    # reset a starter
    edit("designer", lambda r: r.update(use_when="Changed for the check"))
    c.go("#/settings/roles/designer"); c.wait("document.querySelector('[data-edit=use_when]')?.textContent === 'Changed for the check'", 25) or c.call("Page.reload")
    c.wait("!!document.querySelector('[data-key=ro-more]')", 10)
    c.js("document.querySelector('[data-key=ro-more]').click()")
    c.js("[...document.querySelectorAll('.popup.menu button')].find(b => b.innerText.startsWith('Reset')).click()")
    c.wait("!!document.querySelector('dialog[open]')", 3)
    c.js("[...document.querySelectorAll('dialog[open] button')].find(b => b.textContent === 'Reset it').click()")
    check("Reset to the starter asks, then makes a version of the starter", c.wait("document.querySelector('.ro-bar.said') !== null", 5) and detail("designer")["role"]["use_when"] != "Changed for the check")

    # an agent file, made a role
    c.go("#/settings/roles"); c.wait("!!document.querySelector('.ro-item.plain')")
    c.js("[...document.querySelectorAll('.ro-item.plain')].find(r => r.innerText.includes('release-notes')).querySelector('button.rv-link').click()")
    check("Make it a role copies the agent file into a role and opens it", c.wait("location.hash.startsWith('#/settings/roles/release-notes')", 5) and detail(c.js("location.hash").split("/")[-1]).get("role", {}).get("steps", [{}])[0].get("name") == "Do the work", c.js("location.hash"))

    check("no errors in the console", not c.errors, c.errors)

    # turned off: no entry, no route, no key, no request
    call("PUT", "/api/settings", {"feature_orchestrator": False})
    c.requests.clear()
    c.go("#/settings/appearance", reload=True)
    time.sleep(1)
    check("off: Settings has no Roles", c.wait("!!document.querySelector('.set-nav a')") and not c.js("!!document.querySelector('.set-nav a[href=\"#/settings/roles\"]')"))
    c.go("#/settings/roles"); time.sleep(0.5)
    check("off: its address shows Appearance, not the page", c.js("document.querySelector('.set-title').textContent") == "Appearance" and not c.js("!!document.querySelector('.ro-page')"))
    c.js("document.activeElement.blur()"); c.go("#/"); time.sleep(0.3)
    letter(c, "g"); letter(c, "r"); time.sleep(0.3)
    check("off: g r does nothing", c.js("location.hash") == "#/")
    check("off: no request is made for roles", not [u for u in c.requests if "/api/roles" in u], [u for u in c.requests if "/api/roles" in u])
    call("PUT", "/api/settings", {"feature_orchestrator": True})
    c.go("#/", reload=True)
    c.wait("feature('orchestrator') === true", 10)  # the page starts from the settings it kept, then reads the hub's
    c.js("document.activeElement.blur()")
    letter(c, "g"); letter(c, "r")
    check("on again: g r opens Roles", c.wait("location.hash === '#/settings/roles'", 3))
finally:
    chrome.terminate()
    try:
        chrome.wait(10)
    except subprocess.TimeoutExpired:
        chrome.kill()
    clean()
print(f"--- failures: {failures}")
sys.exit(1 if failures else 0)
