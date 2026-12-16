#!/usr/bin/env python3
"""A project's Dreams page, in headless Chrome at a desk and on a phone. No Claude runs: the proposals are fixtures,
written by the kit's own scripts into a throwaway project (tests/instance.py), and nothing here presses Apply or Dream now
through to a session.

- One change at a time: its kind, its headline, the change with only the differing words marked, why, where it was seen.
- Y ticks the change in the proposal, N leaves the box empty, and neither writes memory. The page says so.
- You can go back, change an answer, jump by the steps, and see all of them as a list; the answers are the same there.
- A key held down answers once, and the Enter or Y after the last answer doesn't apply. Apply asks first (by its key).
- An answer is kept over a reload, a no in this browser. A poll never redraws the change in front of you; a proposal changed
  elsewhere is read again, and the refused answer is taken back.
- With no proposal: what a dream is and Dream now; a failed try; nothing new; a dream under way.
- The Dream Catcher's page shows a proposed change with the same parts.
- 1 change and 40; a phone at 390 and 320: nothing sideways, 44px choices in sight; reduced motion.

Runs against a second instance (the six HUB_* variables, see tests/instance.py).
Run: /usr/bin/python3 tests/dreams_check.py <folder-for-screenshots>
"""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, HOME, NAME, TMUX, WRITE, check_file, in_repo, launchd_jobs, quiet_alert, remove_project, sweep, write_dream, write_job
from instance import PORT as HUB_PORT
import hub_catcher as catcher

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-dreams.")); OUT.mkdir(parents=True, exist_ok=True)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("HUB_CDP_PORT", "9343"))
CTRL, META = 2, 4
failures, run = 0, None
DAY = time.strftime("%Y-%m-%d")
repo, store = HOME / "projects" / NAME, HOME / "agent-memory" / NAME
TREND = "\n## Trend\nFewer errors than last time.\n"
OLD = "- [2025-12-01] The importer needs Python 3.11 → nothing newer works"
ITEMS = [f'''- [ ] 1. project/gotchas.md — add — "- [{DAY}] The pay button retry is set in both `pay.ts` and `config.ts` → change both (checked: ran pay.test.ts)"
      why: two sessions changed one file · seen: 2/6 sessions · cost: ~9 · evidence: a1b2c3d4''',
         f'''- [ ] 2. project/gotchas.md — edit — "- [{DAY}] The importer needs Python 3.11 → 3.12 also works"
      why: a session ran it on 3.12 · seen: 1/6 sessions · cost: ~1 · evidence: e5f6a7b8
      replaces: "{OLD}"''',
         f'''- [ ] 3. project/decisions.md — add — "- [{DAY}] Decision: releases go out on Tuesdays. Why: the whole team is in. (by Sam)"
      why: said once and asked again · seen: 2/6 sessions · cost: ~1 · evidence: c9d0e1f2''']
THREE = f"# Dream {DAY} — 6 sessions, 3 proposed changes\n\n## Summary\nBiggest pattern: the retry timer.\n\n## Proposed changes (tick to approve)\n" + "\n".join(ITEMS) + "\n" + TREND
many = lambda n: f"# Dream {DAY} — 31 sessions, {n} proposed changes\n\n## Summary\nMany.\n\n## Proposed changes (tick to approve)\n" + "".join(
    f'- [ ] {i}. project/gotchas.md — add — "- [{DAY}] Case {i}: the import stops on an empty file → skip it"\n      why: seen before · seen: 2/31 sessions · cost: ~{i} · evidence: a1b2c3d4\n' for i in range(1, n + 1)) + TREND


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:500]}]" if not ok else ""), flush=True)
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

    def mouse(self, kind, x, y, clicks=1):
        self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", buttons=1 if kind == "mousePressed" else 0, clickCount=clicks, pointerType="mouse")

    def box(self, selector):
        return self.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return null; const r = e.getBoundingClientRect(); return {{x: r.left, y: r.top, w: r.width, h: r.height}}; }})()")


# Each piece of text on the change with its contrast against what is painted behind it, opacity and washes counted.
CONTRAST = """(() => {
  const ctx = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true });
  const over = (colour, base) => { ctx.globalAlpha = 1; ctx.fillStyle = `rgb(${base})`; ctx.fillRect(0, 0, 1, 1); ctx.fillStyle = colour; ctx.fillRect(0, 0, 1, 1); return [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3); };
  const lum = (c) => c.map((v) => v / 255).map((v) => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4).reduce((n, v, i) => n + v * [.2126, .7152, .0722][i], 0);
  return [...document.querySelectorAll('.dr-card *')].filter((e) => !e.closest('[aria-disabled=true], svg') && [...e.childNodes].some((n) => n.nodeType === 3 && n.data.trim()) && e.getClientRects().length).map((e) => {
    const up = []; for (let n = e; n; n = n.parentElement) up.unshift(n);
    const behind = up.reduce((base, n) => over(getComputedStyle(n).backgroundColor, base), [255, 255, 255]);
    const faded = up.reduce((n, el) => n * Number(getComputedStyle(el).opacity), 1);
    const ink = over(getComputedStyle(e).color, behind).map((v, i) => v * faded + behind[i] * (1 - faded));
    const [a, b] = [lum(ink), lum(behind)].sort((x, y) => y - x);
    return [e.className || e.tagName, Math.round((a + .05) / (b + .05) * 100) / 100, e.textContent.slice(0, 30)];
  });
})()"""


def tried(ended, ago=100, verdict="not due: 1 session, 0 memory lines, 3 days"):
    """The kit's record of its last tries, as its scheduler leaves it."""
    now = int(time.time())
    check_file(NAME).write_text(json.dumps({"last_dream": None, "last_reason": "", "checked": now - 60, "verdict": verdict, "tries": [{"at": now - ago, "ended": ended}], "reminded": None}))


sweep()
launchd_before = launchd_jobs()
profile = tempfile.mkdtemp(prefix="hub-chrome.")
chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
DREAMS = f"#/p/{NAME}/dreams"
try:
    check("a throwaway project is created", api("POST", "/api/projects", {"name": NAME}).get("name") == NAME)
    quiet_alert(NAME)
    gotchas = store / "project" / "gotchas.md"
    gotchas.write_text((gotchas.read_text() if gotchas.exists() else "# gotchas\n").rstrip("\n") + f"\n{OLD}\n")
    for command in (["add", "-A"], ["commit", "-qm", "a line to change"]):
        subprocess.run(["git", "-C", str(store), *command], check=True)
    memory = lambda: {str(p.relative_to(store)): p.read_bytes() for p in [store / "ORG.md", *sorted((store / "project").glob("*.md"))] if p.exists()}
    for _ in range(60):
        try:
            page = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json")) if t["type"] == "page")
            break
        except (OSError, StopIteration):
            time.sleep(0.25)
    c = CDP(page["webSocketDebuggerUrl"])
    for method in ("Page.enable", "Runtime.enable", "Network.enable"):
        c.call(method)
    c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": CFG["login"]})
    c.call("Emulation.setFocusEmulationEnabled", enabled=True)
    size = lambda w, h, mobile=False: (c.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=mobile), c.call("Emulation.setTouchEmulationEnabled", enabled=mobile), time.sleep(0.4))
    size(1440, 900)
    c.call("Page.navigate", url=f"{CFG['origin']}/#/"); time.sleep(2)
    def visit(route=DREAMS, until=".dr-card, .past"):  # a fresh page: what it shows comes from the files and this browser's store
        c.js(f"location.hash = {json.dumps(route)}"); time.sleep(0.3)
        c.call("Page.reload"); time.sleep(0.3)  # by way of about:blank headless Chrome now and then never sends a request
        waited(lambda: c.js(f"!!document.querySelector({json.dumps(until)})"), 15); time.sleep(0.6)
    text = lambda s: c.js(f"(document.querySelector({json.dumps(s)}) || {{}}).textContent")
    def click(selector):
        c.js(f"document.querySelector({json.dumps(selector)}).scrollIntoView({{ block: 'nearest' }})")
        b = c.box(selector); x, y = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
        for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
            c.mouse(kind, x, y)
        time.sleep(0.5)
    sideways = lambda: c.js("[document.documentElement.scrollWidth - innerWidth, document.querySelector('#view').scrollWidth - document.querySelector('#view').clientWidth]")

    # ── no dream yet ──
    visit()
    check("with no dream yet the page says what one gives you, when it runs, and offers one", text(".rv-line") == "No dreams yet" and text(".dr-title") == "A dream turns sessions into lessons" and text("[data-key=dream-now]") == "Dream now" and text(".dr-next").startswith("Off."), text(".dreams"))
    c.press("r"); time.sleep(0.4)
    check("r asks before it starts one", "Dream now?" in (text("dialog.confirm") or "")); c.press("Escape"); time.sleep(0.4)
    tried("failed"); visit(); waited(lambda: text(".dr-title") == "The last dream didn't finish", 25)  # the hub looks at a project every few seconds
    check("a dream that failed says so, that nothing changed, and can be tried again", text(".dr-title") == "The last dream didn't finish" and "Nothing in memory changed" in text(".dr-lead") and c.js("!!document.querySelector('.dr-card [data-key=dream-now]')") and text(".past-row .past-line") == "Didn't finish. Nothing changed.", text(".dreams"))
    tried("nothing"); visit(); waited(lambda: text(".rv-line") == "Nothing to decide" and text(".past-row .past-line") == "Nothing new to learn.", 25)
    check("a dream that learnt nothing is a row of its own, and there is nothing to decide", text(".rv-line") == "Nothing to decide" and text(".past-row .past-line") == "Nothing new to learn." and c.js("!!document.querySelector('.dr-side [data-key=dream-now]')"), text(".dreams"))
    write_job(NAME, repo, 7); visit(); waited(lambda: (text(".dr-next") or "").startswith("Next look"), 25)
    check("with the switch on, it says when the next look is", c.js("document.querySelector('.dream-meta .switch').getAttribute('aria-pressed')") == "true" and (text(".dr-next") or "").startswith("Next look t") and "at 07:00" in text(".dr-next"), text(".dr-side"))
    plain = lambda: c.js("[...document.querySelectorAll('.dr-side .dream-why')].map(e => e.textContent)")
    raw = lambda: c.js("[...document.querySelectorAll('.dr-side .dream-raw p')].map(e => e.textContent)")
    check("where things stand is one plain sentence, and the kit's own words wait behind Details", plain() == ["Not enough has happened for a dream yet."] and len(raw()) == 1 and raw()[0].endswith("1 session, 0 memory lines, 3 days") and not c.js("document.querySelector('.dream-raw').open"), (plain(), raw()))
    click("[data-key=dream-raw]"); tried("failed", verdict="not due: the last try on 15 Dec failed; next try from 18 Dec")
    waited(lambda: plain() == ["The last try failed. It tries again from 18 Dec."], 25)
    check("a try holding the next one back says when that is, and not the plain timetable too", plain() == ["The last try failed. It tries again from 18 Dec."] and not c.js("!!document.querySelector('.dr-next')"), text(".dr-side"))
    check("and Details stay open when the page draws them again", c.js("document.querySelector('.dream-raw').open") and raw()[0].endswith("next try from 18 Dec"), raw())
    tried("nothing")
    subprocess.run([*TMUX, "new-session", "-d", "-s", f"hub-dream-{NAME}", "sleep 600"], check=True)
    visit(); waited(lambda: text(".rv-line") == "Dreaming now", 25)
    check("while one runs it says so, that nothing changes meanwhile, and offers no second", text(".rv-line") == "Dreaming now" and "It changes nothing" in text(".dr-dreaming") and not c.js("!!document.querySelector('[data-key=dream-now]')"), text(".dreams"))
    subprocess.run([*TMUX, "kill-session", "-t", f"hub-dream-{NAME}"], check=True)
    said = waited(lambda: (text(".dream-note.said") or "").startswith("Finished with nothing new") and text(".rv-line") == "Nothing to decide", 25)
    check("and when it ends without a proposal, the page says that too", said, text(".dreams"))

    # ── one change at a time ──
    open_name = write_dream(repo, THREE)
    proposal = store / "dreams" / open_name
    ticks = lambda: [line[3] for line in proposal.read_text().split("\n") if line.startswith("- [") and line[4] == "]"]
    before = memory()

    # ── the Dream Catcher reads a change the same way ── (a finished run that only recommended, laid down as its files)
    record = {"name": open_name}
    items = catcher.proposal_items(store, record)
    run = catcher.RUNS / time.strftime("%Y%m%d-%H%M%S", time.localtime(time.time() + 60))
    run.mkdir(parents=True)
    now = int(time.time())
    for file, holds in (("run.json", {"started": now - 60}), ("manifest.json", {"items": [{**i, "held": ""} for i in items], "stores": [], "skipped": []}), ("finished.json", {}), ("settled.json", {"at": now, "auto": False, "waiting": len(items), "problems": []})):
        (run / file).write_text(json.dumps(holds))
    (run / "results.jsonl").write_text("".join(json.dumps({"key": i["key"], "verdict": "reject" if i is items[1] else "approve", "result": "recommended", "said": "", "reason": "Both files still set it.", "by": "dream-catcher"}) + "\n" for i in items))
    visit("#/catcher", ".catch-row")
    rows = c.js("[...document.querySelectorAll('.catch-row')].map(r => [r.querySelector('.q-t').textContent, r.querySelector('.catch-kind').textContent, [...r.querySelectorAll('.dr-word')].map(e => e.textContent), [...r.querySelectorAll('.need-acts button')].map(b => b.textContent)])")
    choices = ["Approve", "Reject"]
    check("the Dream Catcher shows each change with the same kind, headline and marks, and its own choices, Approve first whatever it recommends", rows == [["The pay button retry is set in both pay.ts and config.ts", "Add a trap", [], choices],
          ["The importer needs Python 3.11", "Change a trap", ["nothing newer", "3.12 also"], choices], ["Releases go out on Tuesdays", "Add a decision", [], choices]], rows)
    check("and what it recommends is told apart from what it did", "It only recommended: 2 to approve, 1 to reject" in text(".dr-sub"), text(".dr-sub"))
    filled = lambda: c.js("[...document.querySelectorAll('#top .btn.primary, #view .btn.primary')].map(b => b.dataset.key)")
    check("while something waits the one filled button answers it", filled() == ["accept-all"] and c.js("!!document.querySelector('[data-key=catch-now]')"), filled())
    shutil.rmtree(run); run = None
    visit()
    first = c.js("[document.querySelector('.dr-count').textContent, document.querySelector('.dr-kind').textContent, document.querySelector('.dr-title').textContent, document.querySelector('.dr-card .dr-row.add').textContent.includes('change both'), document.querySelector('.dr-from').textContent, [...document.querySelectorAll('.dr-acts .btn span')].map(e => e.textContent)]")
    check("a change says its kind, its lesson as a headline, the line that comes, and where it was seen", first == ["1 of 3", "Add a trap", "The pay button retry is set in both pay.ts and config.ts", True, "Seen in 2 of 6 sessions, cost about 9 turns. From a1b2c3d4", ["Remember it", "No"]], first)
    check("nothing is answered yet, and the page says memory waits for Apply", ticks() == [" "] * 3 and "Memory stays as it is until you apply." in text(".dr-sub") and c.js("document.querySelectorAll('.dr-steps .yes, .dr-steps .no').length") == 0, text(".dr-sub"))
    check("Dream now waits for the open proposal", not c.js("!!document.querySelector('[data-key=dream-now]')") and text(".dr-next") == "The next dream waits until you decide these changes.")
    for look in ("light", "dark"):
        c.js(f"document.documentElement.dataset.theme = '{look}'"); time.sleep(0.3)
        weak = [row for row in c.js(CONTRAST) if row[1] < 4.5]
        check(f"every word on a change stands out enough from what is behind it, {look}", not weak and c.js("document.querySelectorAll('.dr-card .dr-date, .dr-card .btn kbd').length") == 3, weak)
    c.js("delete document.documentElement.dataset.theme")
    held = dict(key="y", code="KeyY", windowsVirtualKeyCode=89)
    c.call("Input.dispatchKeyEvent", type="keyDown", text="y", **held)
    for _ in range(4):
        c.call("Input.dispatchKeyEvent", type="keyDown", text="y", autoRepeat=True, **held)
    c.call("Input.dispatchKeyEvent", type="keyUp", **held); time.sleep(0.8)
    check("y held down answers one change, and its tick is in the proposal", text(".dr-count") == "2 of 3" and ticks() == ["x", " ", " "], (text(".dr-count"), ticks()))
    marks = c.js("[[...document.querySelectorAll('.dr-card .del .dr-word')].map(e => e.textContent), [...document.querySelectorAll('.dr-card .add .dr-word')].map(e => e.textContent)]")
    check("a changed line marks the words that go and the words that come, not the day", marks == [["nothing newer"], ["3.12 also"]], marks)
    c.press("n"); time.sleep(0.6)
    check("n moves on and ticks nothing", text(".dr-count") == "3 of 3" and ticks() == ["x", " ", " "] and c.js("[...document.querySelectorAll('.dr-steps i')].map(i => i.className.trim().split(' ')[0])") == ["yes", "no", "at"], ticks())
    c.press("k"); time.sleep(0.3)
    check("k goes back, where the answer still shows", text(".dr-count") == "2 of 3" and text(".dr-said") == "You said no" and c.js("document.querySelector('[data-key=no]').getAttribute('aria-pressed')") == "true")
    click("[data-key=yes]")
    check("an answer can be changed, with the mouse as well", ticks() == ["x", "x", " "] and text(".dr-count") == "3 of 3", ticks())
    visit()
    check("a reload comes back to the first change without an answer", text(".dr-count") == "3 of 3" and text(".rv-line") == "1 of 3 left to decide", text(".rv-line"))
    c.press("n"); time.sleep(0.6)
    focus = c.js("document.activeElement.className")
    check("after the last answer comes what would be applied, with nothing written yet", text(".dr-title") == "2 changes to apply" and text(".dr-lead").startswith("Nothing is written yet.") and c.js("[...document.querySelectorAll('.dr-group h3')].map(e => e.textContent)") == ["Yes2", "No1"] and text("[data-key=apply]") == "Apply 2 changes", text(".dr-card"))
    c.press("Enter"); c.press("y"); time.sleep(0.6)
    check("the focus is on its heading, so one more Enter or Y applies nothing", focus == "dr-title" and c.js("location.hash") == DREAMS and not c.js("!!document.querySelector('dialog[open]')") and ticks() == ["x", "x", " "], focus)
    check("memory is as it was: no answer wrote to it", memory() == before)
    visit()
    check("a no is kept in this browser", text(".dr-title") == "2 changes to apply" and text(".rv-line") == "Every change is answered", text(".rv-line"))
    c.press("a"); time.sleep(0.5)
    check("a asks before it applies", "Apply 2 changes?" in (text("dialog.confirm") or ""), text("dialog.confirm")); c.press("Escape"); time.sleep(0.4)
    click(".dr-group:last-of-type .dr-pick")
    check("a row of the summary goes back to its change", text(".dr-count") == "3 of 3" and text(".dr-title") == "Releases go out on Tuesdays", text(".dr-title"))
    spot = c.js("(() => { const r = document.querySelector('.dr-steps i').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()")
    for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
        c.mouse(kind, *spot)
    time.sleep(0.4)
    check("a click on the steps goes to that change", text(".dr-count") == "1 of 3", text(".dr-count"))
    c.press("x"); time.sleep(0.6)
    check("x turns the answer round and stays", ticks() == [" ", "x", " "] and text(".dr-count") == "1 of 3" and text(".dr-said") == "You said no", ticks()); c.press("x"); time.sleep(0.6)

    # ── all at once ──
    click("[data-key=see-all]")
    boxes = lambda: c.js("[...document.querySelectorAll('.change input')].map(b => b.checked)")
    check("See all is the same answers as a list", boxes() == [True, True, False] and text("[data-key=apply]") == "Apply 2 changes" and c.js("[...document.querySelectorAll('.change .what')].map(e => e.textContent)") == ["Add a trap", "Change a trap", "Add a decision"], boxes())
    c.press("j"); c.press("x"); time.sleep(0.6)
    check("j and x move and tick there", ticks() == [" ", "x", " "], ticks()); c.press("x"); time.sleep(0.6)
    c.press("Escape"); time.sleep(0.4)
    check("esc goes back to one at a time, not off the page", c.js("location.hash") == DREAMS and text(".dr-count") == "1 of 3")

    # ── a poll, and a change made elsewhere ──
    c.js("window.kept = document.querySelector('.dr-card'); window.drawnAt = kept.textContent")
    c.js("tick()"); time.sleep(1.5); c.js("tick()"); time.sleep(1)
    check("a poll doesn't redraw the change you are reading", c.js("document.querySelector('.dr-card') === window.kept && kept.isConnected"))
    c.js("(() => { const real = window.fetch; window.fetch = async (url, o) => { const answer = await real(url, o); if (/\\/dream\\?file=/.test(String(url))) await new Promise(r => setTimeout(r, 900)); return answer; }; window.giveBack = () => { window.fetch = real; }; })()")
    c.js(f"project({json.dumps(NAME)}).needs = 99; page.update()"); time.sleep(0.5)
    c.press("x"); time.sleep(3)
    check("an answer given while the proposal is being read again isn't lost to the older copy", ticks() == [" ", "x", " "] and text(".dr-said") == "You said no", (ticks(), text(".dr-said")))
    c.js("giveBack()"); c.press("x"); time.sleep(1)
    c.press("j"); c.press("j"); time.sleep(0.4)
    proposal.write_text(proposal.read_text().replace("Fewer errors than last time.", "Fewer errors than last time, by hand."))
    c.press("y"); time.sleep(1.8)
    check("an answer to a proposal changed elsewhere is refused and taken back, and you stay on it", ticks() == ["x", "x", " "] and text(".dr-count") == "3 of 3" and not c.js("document.querySelector('[data-key=yes]').getAttribute('aria-pressed') === 'true'"), (ticks(), text(".dr-card")))
    check("why is said, and stays until esc", c.js("document.querySelector('#toast').classList.contains('sticky')") and bool(text("#toast"))); c.press("Escape"); time.sleep(0.3)
    check("esc put only the message away", not c.js("document.querySelector('#toast').classList.contains('sticky')") and c.js("location.hash") == DREAMS)
    c.press("y"); time.sleep(1)
    check("and the next one holds, on the version read again", ticks() == ["x", "x", "x"] and text(".dr-title") == "3 changes to apply", ticks())
    for at in (2, 1, 0):
        c.press("k"); time.sleep(0.2)
    for _ in range(3):
        c.press("n"); time.sleep(0.3)
    time.sleep(0.6)
    check("with no yes there is nothing to apply, only Dismiss, and it says what that means", text(".dr-title") == "Nothing to apply" and ticks() == [" "] * 3 and c.js("document.querySelector('[data-key=apply]').getAttribute('aria-disabled')") == "true" and "none counts as a no" in text(".dr-lead"), text(".dr-card"))
    click("[data-key=apply]"); c.press("a"); time.sleep(0.4)
    check("and Apply does nothing, by click or key", c.js("location.hash") == DREAMS and not c.js("!!document.querySelector('dialog[open]')"))
    c.shot("01-summary")
    click("[data-key=dismiss]"); click("dialog.confirm .btn.primary")
    gone = waited(lambda: "You dismissed it" in (text(".past-row .past-line") or ""), 15)
    check("a dismissed proposal becomes the first row of the earlier dreams", gone and text(".past-row .past-line").startswith("Read 6 sessions. ") and "handed to the next dream" in (text(".dream-note.said") or ""), text(".dreams"))
    check("memory is still as it was", memory() == before)
    click("a.past-row"); time.sleep(1)
    check("it opens to read only", text(".rv-line").startswith("Dream of ") and c.js("[...document.querySelectorAll('.change input')].length === 3 && [...document.querySelectorAll('.change input')].every(b => b.disabled) && !document.querySelector('.applybar button, .dr-acts')"))
    c.press("Escape"); time.sleep(1.2)
    check("esc goes back to all dreams", c.js("location.hash") == DREAMS, c.js("location.hash"))

    # ── 1 change, and 40 ──
    single = write_dream(repo, many(1)); visit()
    check("one change needs no list", text(".rv-line") == "1 change to decide" and not c.js("!!document.querySelector('[data-key=see-all]')"), text(".rv-line"))
    c.press("y"); time.sleep(0.6)
    check("and its summary is one change", text(".dr-title") == "1 change to apply" and text("[data-key=apply]") == "Apply 1 change")
    in_repo(repo, "dream_proposal.py", "dismiss", single)
    write_dream(repo, many(40))
    for width, height, mobile in ((1440, 900, False), (1024, 768, False), (900, 800, False), (390, 844, True), (320, 640, True)):
        size(width, height, mobile); visit()
        steps = c.js("(() => { const b = document.querySelector('.dr-steps').getBoundingClientRect(), s = [...document.querySelectorAll('.dr-steps i')].map(i => i.getBoundingClientRect()); return [s.length, s.every(r => r.width >= 2 && r.right <= b.right + 1)]; })()")
        view = c.js("(() => { const v = document.querySelector('#view').getBoundingClientRect(); return [...document.querySelectorAll('.dr-acts .btn')].map(b => { const r = b.getBoundingClientRect(); return [r.height, b.scrollWidth <= b.clientWidth && r.bottom <= v.bottom + 1 && r.right <= innerWidth]; }); })()")
        check(f"40 changes at {width}: every step in its row, the choices whole and in sight, nothing sideways", steps == [40, True] and all(ok and (not mobile or h >= 44) for h, ok in view) and max(sideways()) <= 0, (steps, view, sideways()))
        c.shot(f"02-forty-{width}")
        arrows = c.js("(() => { const n = document.querySelector('.dr-count').getBoundingClientRect(); return ['back', 'next'].map(k => { const r = document.querySelector(`[data-key=${k}]`).getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height), Math.abs(r.top + r.height / 2 - n.top - n.height / 2) <= 2]; }); })()")
        check(f"both arrows sit on the count's line at {width}", all(w >= (44 if mobile else 28) and h >= (44 if mobile else 28) and level for w, h, level in arrows), arrows)
        click("[data-key=next]"); moved = text(".dr-count"); click("[data-key=back]")
        check(f"and they go on and back without an answer at {width}", moved == "2 of 40" and text(".dr-count") == "1 of 40", moved)
        click("[data-key=see-all]")
        check(f"and as a list at {width}", c.js("document.querySelectorAll('.change input').length") == 40 and max(sideways()) <= 0, sideways())
    c.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    visit(); c.js("document.querySelector('[data-key=next]').click()")
    check("with reduced motion a change doesn't slide in", c.js("getComputedStyle(document.querySelector('.dr-body.on')).animationName") == "none")
    check("no script errors", not c.errors, c.errors[:5])
except Exception as error:
    check("the run went to its end", False, repr(error))
finally:
    try:
        chrome.terminate()
        chrome.wait()
        shutil.rmtree(profile, ignore_errors=True)
        subprocess.run([*TMUX, "kill-session", "-t", f"hub-dream-{NAME}"], capture_output=True)
        if run:
            shutil.rmtree(run, ignore_errors=True)
    finally:
        left = remove_project(NAME)
        check("the throwaway project is gone", not left, left)
        check("launchd's folder holds what it held before", launchd_jobs() == launchd_before)
print(f"--- failures: {failures}")
sys.exit(1 if failures else 0)
