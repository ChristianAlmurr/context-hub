#!/usr/bin/env python3
"""What each prompt changed, end to end (hub_turns.py, hub_agents.changed, /api/sessions/<id>/turn, the chat's line under
a prompt, its sheet, and the timeline's card): the reader over a transcript whose prompts edited files in every way Claude
Code records (tests/promptdiff_fixture.py), then the real page in headless Chrome at a desk, in two and four panes and on
a phone, in the light theme with reduced motion, and with Settings › Features › What each prompt changed off.

Runs against a second instance (the six HUB_* variables, see tests/instance.py) and starts no Claude: each made-up
session is a tmux pane showing a captured screen over a made-up transcript. Settings are put back at the end.
Run: /usr/bin/python3 tests/promptdiff_check.py <folder-for-screenshots>
"""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, NAME, OWNER, TMUX, WRITE, quiet_alert, remove_project
from instance import PORT as HUB_PORT
import hub_data as hub
import promptdiff_fixture as fx

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-promptdiff.")); OUT.mkdir(parents=True, exist_ok=True)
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


folder = Path(tempfile.mkdtemp(prefix="promptdiff-check.", dir=f"/private/tmp/claude-{os.getuid()}"))
main_sid = os.urandom(4).hex()
others = [os.urandom(4).hex() for _ in range(3)]
screen = folder / "screen.txt"
screen.write_text((HERE / "screens" / "named-working.txt").read_text())
held_values = api("GET", "/api/settings")[1]["values"]
held = held_values.get("feature_prompt_changes", True)
held_theme = held_values.get("theme", "dark")
profile = tempfile.mkdtemp(prefix="promptdiff-chrome.")
chrome = None
# Nothing spills: a row, head or file line wider than its box, or cut text with no full words to read in a title or name
SPILLS = """(() => { const out = [];
  for (const e of document.querySelectorAll('.you-changed, .pdiff-top, .pdiff-titles, .pdiff .review-file-top, .pdiff-sum, .pdiff-foot, .crew-tip')) {
    if (e.offsetParent && e.scrollWidth > e.clientWidth + 1) out.push('wide ' + e.className + ' ' + e.scrollWidth + '>' + e.clientWidth);
  }
  for (const e of document.querySelectorAll('.pdiff *, .you-changed *')) {
    const s = getComputedStyle(e);
    if (e.offsetParent && s.textOverflow === 'ellipsis' && e.scrollWidth > e.clientWidth + 1 && !(e.title || e.getAttribute('aria-label') || (e.closest('[title]') || {}).title)) out.push('cut ' + e.className + ' ' + e.textContent.slice(0, 40));
  }
  const p = document.querySelector('.pdiff'); if (p) { const r = p.getBoundingClientRect(); if (r.left < -1 || r.right > innerWidth + 1) out.push('sheet off screen'); }
  return out; })()"""
# The long path's file name is drawn whole: nothing of it hidden, and inside the sheet.
NAME_WHOLE = """(() => { const b = [...document.querySelectorAll('.pdiff .pdiff-path b')].find((x) => x.textContent === 'PlanRenewalReminderPreferences.tsx'); if (!b) return false;
  const r = b.getBoundingClientRect(), s = b.closest('.pdiff').getBoundingClientRect(); return b.scrollWidth <= b.clientWidth + 1 && r.right <= s.right + 1 && r.width > 0; })()"""
# A path wraps only between folders (a <wbr> after each "/"): no folder or file name is split across lines, and a path
# that fits on one line takes one. Answers the problems, and how many lines the long path takes.
WRAP = """(() => { const out = []; let longLines = 0;
  const tops = (rects) => new Set([...rects].filter((r) => r.width > 0).map((r) => Math.round(r.top))).size;
  for (const path of document.querySelectorAll('.pdiff .pdiff-path')) {
    if (!path.offsetParent) continue;
    const dir = path.querySelector('.pdiff-dir'), b = path.querySelector('b'), range = document.createRange();
    for (const node of dir ? [...dir.childNodes].filter((n) => n.nodeType === 3) : []) { range.selectNodeContents(node); if (tops(range.getClientRects()) > 1) out.push('folder split: ' + node.textContent); }
    range.selectNodeContents(b); if (tops(range.getClientRects()) > 1) out.push('name split: ' + b.textContent);
    range.selectNodeContents(path); const rects = [...range.getClientRects()].filter((r) => r.width > 0), lines = tops(rects), wide = rects.reduce((n, r) => n + r.width, 0);
    if (lines > 1 && wide < path.parentNode.clientWidth * 0.5) out.push('wrapped though it fits: ' + path.textContent);
    if (b.textContent === 'PlanRenewalReminderPreferences.tsx') longLines = lines;
  }
  return { out, longLines }; })()"""
# A target's size, with what its ::after reaches beyond it (the bubble's line takes a finger's room outside itself).
SMALL = """(() => [...document.querySelectorAll('.you-changed, .pdiff-top .icon, .pdiff .file-fold')].filter((b) => b.offsetParent).map((b) => { const r = b.getBoundingClientRect(), a = getComputedStyle(b, '::after'), y = a.content !== 'none' ? -parseFloat(a.top) || 0 : 0, x = a.content !== 'none' ? -parseFloat(a.left) || 0 : 0; return { width: r.width + 2 * x, height: r.height + 2 * y }; }).filter((r) => r.height < 44 || r.width < 44).map((r) => Math.round(r.width) + 'x' + Math.round(r.height)))()"""


def make(sid, title, full):
    meta = {"id": sid, "project": NAME, "repo": str(folder), "folder": str(folder), "title": title, "kind": "claude", "created": time.time() - 1800}
    hub.META.mkdir(parents=True, exist_ok=True)
    (hub.META / f"{sid}.json").write_text(json.dumps(meta))
    if full:
        fx.write(hub.RECORDS / sid, str(folder))
    else:
        fx.plain(hub.RECORDS / sid, title)
    loop = f"while :; do clear; cat {screen}; sleep 2; done # claude"
    subprocess.run(TMUX + ["-f", str(HERE.parent / "tmux.conf"), "new-session", "-d", "-x", "120", "-y", "40", "-s", f"hub-{sid}", "sh", "-c", loop], check=True)


def open_sheet(c, n=1):
    waited(lambda: c.js("!document.querySelector('.pdiff')"), 3)  # one closing still slides away first
    c.click(f".pane [data-key='changed:{n}']")
    return waited(lambda: c.js("(() => { const s = document.querySelector('.pdiff'); return s && s.querySelectorAll('.review-file').length ? s.querySelectorAll('.review-file').length : null; })()"), 8)


try:
    status, made = api("POST", "/api/projects", {"name": NAME})
    check("a throwaway project is made for the sessions", made.get("name") == NAME, made)
    quiet_alert(NAME)
    api("PUT", "/api/settings", {"feature_prompt_changes": True})
    make(main_sid, "Prompt changes: plans page", True)
    for n, sid in enumerate(others):
        make(sid, ["Pricing", "Onboarding", "Changelog"][n], False)

    # ── The reader, through the server ──
    status, crew = api("GET", f"/api/sessions/{main_sid}/crew")
    got = {p["n"]: p.get("changed") for p in crew.get("prompts", [])}
    trim = lambda c: c and {k: c[k] for k in ("files", "added", "removed", "shell")}
    check("each prompt carries what it changed: files and lines added and removed", trim(got.get(1)) == fx.EXPECT[1] and trim(got.get(3)) == fx.EXPECT[3], got)
    check("a prompt that only read and ran git status changed nothing, and nor did a thank-you", got.get(2) is None and got.get(4) is None, got)
    check("a command that may write is said, never guessed into files", got[1]["shell"] and not got[3]["shell"], got)
    check("a helper's edits count for the prompt that started it", got[3].get("helper") is True, got[3])
    status, one = api("GET", f"/api/sessions/{main_sid}/turn?n=1")
    files = {f["path"]: f for f in one.get("files", [])}
    check("a prompt's diff lists its files, relative to the session's folder", status == 200 and list(files) == ["src/plans/empty.tsx", "src/plans/empty.css"], (status, list(files)))
    tsx = files.get("src/plans/empty.tsx", {})
    rows = [r for h in tsx.get("hunks", []) for r in h["rows"]]
    check("an edit's diff is its own patch, with line numbers", tsx.get("exact") and ["-", 13, None, "    <p>No plans.</p>"] in rows and any(r[0] == "+" and r[2] == 13 for r in rows), rows[:4])
    css = files.get("src/plans/empty.css", {})
    check("a file Claude made is new, every line added", css.get("status") == "added" and css.get("added") == 3 and all(r[0] == "+" for h in css["hunks"] for r in h["rows"]), css)
    check("the turn says it also ran commands", one.get("shell") is True)
    status, three = api("GET", f"/api/sessions/{main_sid}/turn?n=3")
    files3 = {f["path"]: f for f in three.get("files", [])}
    check("an edit that failed isn't counted", files3.get("src/settings.ts", {}).get("edits") == 1, files3.get("src/settings.ts"))
    check("with no patch in the transcript the diff is rebuilt from what Claude sent, and says so", files3["src/settings.ts"]["exact"] is False and any(r == ["-", None, None, "const a = 1"] for h in files3["src/settings.ts"]["hunks"] for r in h["rows"]))
    check("a file like .env is named, its text never sent", files3.get(".env", {}).get("hidden") is True and not files3[".env"]["hunks"] and "TOKEN" not in json.dumps(three), files3.get(".env"))
    check("the helper's file is marked as the helper's", files3.get("src/util.ts", {}).get("helper") is True)
    status, none = api("GET", f"/api/sessions/{main_sid}/turn?n=2")
    check("a prompt that changed nothing has an empty list", status == 200 and none.get("files") == [], none)
    status, bad = api("GET", f"/api/sessions/{main_sid}/turn?n=99")
    check("a prompt that isn't there is refused in words", status >= 400 and "isn't in this session" in json.dumps(bad), (status, bad))
    status, bad = api("GET", f"/api/sessions/{main_sid}/turn?n=abc")
    check("a prompt that isn't a number is refused", status >= 400, status)
    status, rec = api("GET", f"/api/sessions/{main_sid}/record")
    marked = [(i["text"][:20], i["changed"]["n"]) for i in rec.get("items", []) if i.get("changed")]
    check("the conversation marks the two prompts that changed files, and only them", [n for _, n in marked] == [1, 3], marked)
    status, rec2 = api("GET", f"/api/sessions/{others[0]}/record")
    check("a session that only talked marks nothing", status == 200 and not any(i.get("changed") for i in rec2.get("items", [])))
    status, settings_ = api("GET", "/api/settings")
    check("the switch is in Settings › Features, on by default", any(s.get("name") == "feature_prompt_changes" and s.get("default") is True for s in settings_.get("schema", [])) or settings_["values"].get("feature_prompt_changes") is True)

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
    check("the session opens in its chat", go(c, main_sid, "document.querySelector('.pane .chat-log .turn.you')"))
    lines_ = waited(lambda: c.js("(() => { const l = [...document.querySelectorAll('.pane .you-changed')]; return l.length ? l.map((b) => b.textContent) : null; })()"), 10)
    check("two prompts have a quiet line of what they changed; the others none", lines_ and len(lines_) == 2, lines_)
    check("the line says files and lines added and removed; commands only in the sheet", lines_ and "2 files" in lines_[0] and "+7" in lines_[0] and "−1" in lines_[0] and "commands" not in lines_[0] and "4 files" in lines_[1], lines_)
    check("its counts are quiet until pointed at", c.js("getComputedStyle(document.querySelector('.pane .you-changed .n-add')).color === getComputedStyle(document.querySelector('.pane .you-changed')).color"))
    where = c.js("(() => { const b = document.querySelector('.pane .you-changed'); const t = b.closest('.turn.you'); return t && /friendly empty state/.test(t.textContent); })()")
    check("it sits in the prompt's own bubble", where)
    named = c.js("document.querySelector('.pane .you-changed').getAttribute('aria-label')")
    check("its name says it in words", named and "2 files" in named and "7 lines added" in named, named)
    c.shot("desk-1-chat")
    check("nothing spills in the chat", not c.js(SPILLS), c.js(SPILLS))
    check("the line opens what the prompt changed, file by file", open_sheet(c, 1) == 2)
    sheet = c.js("(() => { const s = document.querySelector('.pdiff'); return { role: s.getAttribute('role'), title: s.querySelector('h2').textContent, focus: document.activeElement === s.querySelector('h2'), adds: s.querySelectorAll('.dl.a').length, dels: s.querySelectorAll('.dl.d').length, nums: [...s.querySelectorAll('.dl .ln')].some((l) => l.textContent === '13'), tag: !!s.querySelector('.pdiff-new'), inert: [...s.parentNode.children].filter((x) => x !== s).every((x) => x.inert), foot: !!s.querySelector('.pdiff-foot'), said: (s.querySelector('.pdiff-said') || {}).textContent, w: Math.round(s.getBoundingClientRect().width), pw: Math.round(s.parentNode.getBoundingClientRect().width) }; })()")
    check("it is named for what it shows, the keys on its title", sheet["title"] == "What this prompt changed" and sheet["focus"], sheet)
    check("over the whole pane it is a dialog and the chat under it is out of reach; beside it, a region", (sheet["role"] == "dialog" and sheet["inert"] and sheet["w"] >= sheet["pw"] - 1) or (sheet["role"] == "region" and sheet["w"] < sheet["pw"] - 1), sheet)
    check("the diff draws as the Changes view does: added and removed lines, line numbers, New", sheet["adds"] == 7 and sheet["dels"] == 1 and sheet["nums"] and sheet["tag"], sheet)
    check("it says the commands may have changed more, and quotes the prompt", sheet["foot"] and "friendly empty state" in (sheet["said"] or ""), sheet)
    check("at a desk it covers the conversation under the pane head, never wider than a reading sheet", sheet["w"] <= sheet["pw"] + 1, sheet)
    check("a screen reader hears added and removed", c.js("/^added: /.test(document.querySelector('.pdiff .dl.a code').textContent)"))
    check("the diff draws text as written: no ligatures", c.js("getComputedStyle(document.querySelector('.pdiff .review-rows')).fontVariantLigatures") == "none")
    check("nothing spills in the sheet", not c.js(SPILLS), c.js(SPILLS))
    c.shot("desk-2-sheet")
    c.js("window.chatKeep = document.querySelector('.pane .you-changed')"); time.sleep(3.5)
    check("a redraw of the chat leaves the line alone", c.js("window.chatKeep === document.querySelector('.pane .you-changed') && !!document.querySelector('.pdiff')"))
    c.click(".pdiff .dl.a code")
    check("a click on the diff's text keeps the keys in the sheet", c.js("document.querySelector('.pdiff').contains(document.activeElement)"), c.js("document.activeElement && document.activeElement.tagName"))
    c.js("document.activeElement.blur()")  # even with the focus on the page itself, Esc is the sheet's
    hash_before = c.js("location.hash")
    c.key("Escape")
    check("Escape closes it and gives the keys back to the line", waited(lambda: c.js("!document.querySelector('.pdiff') && document.activeElement && document.activeElement.dataset.key === 'changed:1'"), 3))
    check("and the session stays open", c.js("location.hash") == hash_before, (c.js("location.hash"), hash_before))
    c.key("Enter")
    check("Enter on the line opens it again", waited(lambda: c.js("!!document.querySelector('.pdiff .review-file')"), 6))
    c.click(".pane .view-seg [data-word=Terminal]")
    check("switching to the terminal takes the sheet with the chat", waited(lambda: c.js("!document.querySelector('.pdiff')"), 3))
    c.click(".pane .view-seg [data-word=Chat]")
    waited(lambda: c.js("!!document.querySelector('.pane .you-changed')"), 6)
    open_sheet(c, 1)
    c.click(".pdiff [data-key='pdiff-close']")
    check("Close closes it", waited(lambda: c.js("!document.querySelector('.pdiff')"), 3))
    open_sheet(c, 3)
    t3 = c.js("(() => { const s = document.querySelector('.pdiff'); return { note: !!s.querySelector('.pdiff-note'), env: /can hold keys/.test(s.textContent), token: /TOKEN/.test(s.textContent), helper: !!s.querySelector('.pdiff-by'), foot: !!s.querySelector('.pdiff-foot') }; })()")
    check("a long path keeps its file's name whole", c.js(NAME_WHOLE), c.js(NAME_WHOLE))
    check("a rebuilt diff says so, .env is named but not shown, the helper's file is marked", t3["note"] and t3["env"] and not t3["token"] and t3["helper"] and not t3["foot"], t3)
    fold = c.js("(() => { const b = document.querySelector('.pdiff .file-fold'); b.click(); return [b.getAttribute('aria-expanded'), b.closest('.review-file').classList.contains('viewed')]; })()")
    check("a file folds, and says so", fold == ["false", True], fold)
    c.shot("desk-3-rebuilt")
    c.key("Escape")
    # the timeline's card
    c.click(".pane .view-seg .crew-tab")
    waited(lambda: c.js("!!document.querySelector('.pane .crew-layer:not([hidden]) .crew-point')"), 6)
    c.js("document.querySelector('.pane .crew-point[data-n=\"1\"]').focus()")
    tip = c.js("(() => { const t = document.querySelector('.pane .crew-tip'); return t && !t.hidden && (t.querySelector('.crew-tip-made') || {}).textContent; })()")
    check("the timeline's card for the prompt has one quiet line of what it changed", tip == "2 files · +7 −1", tip)
    check("the point's name says it too", "Changed 2 files" in (c.js("document.querySelector('.pane .crew-point[data-n=\"1\"]').getAttribute('aria-label')") or ""))
    c.shot("desk-4-tip")
    check("the card's counts leave out a zero side, as the sheet does (no +0 or −0)", c.js("(() => { const t = document.querySelector('.pane .crew-tip-made'); return !!t.querySelector('.n-add') && !!t.querySelector('.n-del'); })()") and c.js("(() => { const d = document.createElement('div'); d.append(...someCounts({ added: 3, removed: 0 }).filter(Boolean)); const e = document.createElement('div'); e.append(...someCounts({ added: 0, removed: 2 }).filter(Boolean)); return d.textContent + '|' + e.textContent; })()") == "+3|−2")
    c.js("document.querySelector('.pane .crew-point[data-n=\"2\"]').focus()")
    check("a prompt that changed nothing has no such line", c.js("(() => { const t = document.querySelector('.pane .crew-tip'); return t && !t.hidden && !t.querySelector('.crew-tip-made'); })()"))
    check("no script errors at a desk", not errors_of(c), c.errors[:3])

    # ── Two and four panes ──
    c2 = page_of(1440, 900, False)
    go(c2, f"{main_sid},{others[0]}", "document.querySelectorAll('.pane .head-now').length === 2")
    waited(lambda: c2.js("!!document.querySelector('.pane .you-changed')"), 10)
    check("in two panes only the session that changed files has the line", c2.js("[...document.querySelectorAll('.pane')].map((p) => p.querySelectorAll('.you-changed').length)") == [2, 0])
    open_sheet(c2, 1)
    check("in a half pane the sheet takes the pane, and nothing spills", c2.js("(() => { const s = document.querySelector('.pdiff'); return Math.abs(s.getBoundingClientRect().width - s.parentNode.getBoundingClientRect().width) < 2; })()") and not c2.js(SPILLS), c2.js(SPILLS))
    c2.shot("two-1-sheet")
    go(c2, ",".join([main_sid] + others), "document.querySelectorAll('.pane .head-now').length === 4")
    waited(lambda: c2.js("!!document.querySelector('.pane .you-changed')"), 10)
    check("in four panes the line fits", not c2.js(SPILLS), c2.js(SPILLS))
    c2.shot("four-1-chat")
    open_sheet(c2, 1)
    check("in a quarter pane the sheet fits, its title and files whole", not c2.js(SPILLS), c2.js(SPILLS))
    wrap = c2.js(WRAP)
    check("in a quarter pane short paths stay on one line and nothing splits mid-name", not wrap["out"], wrap)
    c2.shot("four-2-sheet")
    c2.js("document.querySelector('.pdiff [data-key=pdiff-close]').click()")
    open_sheet(c2, 3)
    check("in a quarter pane a long path keeps its file's name whole", c2.js(NAME_WHOLE), c2.js(NAME_WHOLE))
    c2.js("[...document.querySelectorAll('.pdiff .pdiff-path b')].find((x) => x.textContent === 'PlanRenewalReminderPreferences.tsx').closest('.review-file').scrollIntoView({ block: 'start' })"); time.sleep(0.3)
    wrap = c2.js(WRAP)
    check("in a quarter pane the long path wraps, and only at a /", wrap["longLines"] > 1 and not wrap["out"], wrap)
    check("the long path is in view for its screenshot", c2.js("(() => { const b = [...document.querySelectorAll('.pdiff .pdiff-path b')].find((x) => x.textContent === 'PlanRenewalReminderPreferences.tsx'), r = b.getBoundingClientRect(), s = b.closest('.pdiff-body').getBoundingClientRect(); return r.top >= s.top - 1 && r.bottom <= s.bottom + 1; })()"))
    c2.shot("four-3-long-path")
    check("no script errors in a split", not errors_of(c2), c2.errors[:3])

    # ── A phone ──
    p = page_of(390, 844, True)
    go(p, main_sid, "document.querySelector('.chat-log .turn.you')")
    waited(lambda: p.js("!!document.querySelector('.you-changed')"), 10)
    check("on a phone the line is big enough to tap", not p.js(SMALL), p.js(SMALL))
    p.shot("phone-1-chat")
    open_sheet(p, 1)
    ph = p.js("(() => { const s = document.querySelector('.pdiff'), r = s.getBoundingClientRect(); return { full: Math.round(r.width) === innerWidth, folded: [...s.querySelectorAll('.review-file')].every((f) => f.classList.contains('viewed')) }; })()")
    check("on a phone it takes the screen's width, its files folded", ph["full"] and ph["folded"], ph)
    check("its buttons are big enough to tap", not p.js(SMALL), p.js(SMALL))
    check("nothing spills on a phone", not p.js(SPILLS) and p.js("document.documentElement.scrollWidth <= innerWidth"), p.js(SPILLS))
    p.shot("phone-2-sheet")
    p.click(".pdiff [data-key=pdiff-close]")
    open_sheet(p, 3)
    check("on a phone a long path keeps its file's name whole", p.js(NAME_WHOLE), p.js(NAME_WHOLE))
    p.js("[...document.querySelectorAll('.pdiff .pdiff-path b')].find((x) => x.textContent === 'PlanRenewalReminderPreferences.tsx').closest('.review-file').scrollIntoView({ block: 'start' })"); time.sleep(0.3)
    wrap = p.js(WRAP)
    check("on a phone the long path wraps only at a /, never mid-word", wrap["longLines"] > 1 and not wrap["out"], wrap)
    p.shot("phone-2b-long-path")
    p.click(".pdiff [data-key=pdiff-close]")
    open_sheet(p, 1)
    p.click(".pdiff .file-fold")
    check("a tap opens a file", p.js("!document.querySelector('.pdiff .review-file').classList.contains('viewed')"))
    p.shot("phone-3-open")
    check("no script errors on a phone", not errors_of(p), p.errors[:3])

    # ── Light, and reduced motion ──
    api("PUT", "/api/settings", {"theme": "light"})
    l = page_of(1440, 900, False, light=True, reduce=True)
    go(l, main_sid, "document.querySelector('.pane .you-changed')")
    check("the light theme is on", waited(lambda: l.js("document.documentElement.dataset.theme === 'light'"), 5))
    open_sheet(l, 1)
    check("with reduced motion the sheet doesn't move", l.js("getComputedStyle(document.querySelector('.pdiff')).animationName") == "none")
    l.shot("light-1-sheet")
    api("PUT", "/api/settings", {"theme": held_theme})

    # ── Switched off ──
    api("PUT", "/api/settings", {"feature_prompt_changes": False})
    o = page_of(1440, 900, False)
    go(o, main_sid, "document.querySelector('.pane .chat-log .turn.you')")
    time.sleep(2)
    check("switched off: no line under any prompt", o.js("!document.querySelector('.you-changed')"))
    o.click(".pane .view-seg .crew-tab")
    waited(lambda: o.js("!!document.querySelector('.pane .crew-layer:not([hidden]) .crew-point')"), 6)
    o.js("document.querySelector('.pane .crew-point[data-n=\"1\"]').focus()")
    check("switched off: the timeline's card is as it was", o.js("(() => { const t = document.querySelector('.pane .crew-tip'); return t && !t.hidden && !t.querySelector('.crew-tip-made'); })()"))
    status, rec = api("GET", f"/api/sessions/{main_sid}/record")
    check("switched off: the conversation carries nothing extra", not any(i.get("changed") for i in rec.get("items", [])))
    status, off = api("GET", f"/api/sessions/{main_sid}/turn?n=1")
    check("switched off: the server refuses a prompt's changes", status >= 400 and "off" in json.dumps(off), (status, off))
    status, crew_off = api("GET", f"/api/sessions/{main_sid}/crew")
    check("switched off: the crew's prompts carry nothing extra", status == 200 and not any(p_.get("changed") for p_ in crew_off.get("prompts", [])))
    check("no script errors with it off", not errors_of(o), o.errors[:3])
except Exception as error:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    check("the run went to its end", False, repr(error))
finally:
    api("PUT", "/api/settings", {"feature_prompt_changes": held, "theme": held_theme})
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
