#!/usr/bin/env python3
"""Memory's history and its check (feature_memory_history, hub_memhist.py), against the server and in headless Chrome.

A throwaway project, hub-test-throwaway-<n>, whose store is written by the kit's own memwrite.py as agents and a dream
would: an append, an edit, a delete, and a dream's whole-file rewrite that leaves a repeat, a line naming a file no folder
has and a line two years old. Every name and line is invented.
- The history is the kit's log, newest first, with who and why; a row's diff is its commit's (git), or the log's own text.
- Undo goes through the kit's guarded undo: a new row by "human", the line back; ORG.md and a write already turned round
  get none, and the server refuses them too.
- The check finds the repeat, the missing file and the old line, and says what loads at start; nothing is changed by it.
- In the page: History is a third way to show Memory, offered only once the log has a write; rows open to the diff; Undo
  asks once; the search filters; the check opens from the start line and its links mark the line in its file.
- Quiet: a store with no writes shows no History; the Features switch takes History and the check away.
- No overflow or cut text at desk, a narrow window (600 and 420) and a phone; 44 px targets on the phone; the keyboard
  reaches rows and Undo; the light theme; reduced motion; no script errors.

Runs against a second instance (the six HUB_* variables, see tests/instance.py).
Run: /usr/bin/python3 tests/memhist_check.py <folder-for-screenshots>
"""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, KIT, NAME, WRITE, hub, kit, remove_project
from instance import PORT as HUB_PORT
import hub_base as base

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-memhist.")); OUT.mkdir(parents=True, exist_ok=True)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("HUB_CDP_PORT", "9343"))
failures = 0

TRAP = "- [2026-12-10] The build fails with no such file under a fresh state folder → create the state folder first (checked: ran the build twice)"
TRAP2 = "- [2026-12-11] The build fails with no such file under a fresh state folder → create the state folder before the build (checked: ran it from a clean clone)"
DECISION = "- [2026-12-11] Decision: release notes are written by hand. Why: the generated ones listed every merge. (by the maintainer)"
REPEAT = "- [2026-12-12] A fresh state folder makes the build fail with no such file → create the state folder before running the build (checked: ran it twice)"
OLD = "- [2024-11-02] The cache server listens on its own port so the main server can restart alone (checked: read the service file)"
GONE = "- [2026-12-12] Releases start from `scripts/old_release.sh`, which tags and uploads (checked: read the script)"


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


def memwrite(store, *args, text=None):
    """The kit's own writer, as an agent runs it."""
    env = {key: value for key, value in base.ENV.items() if key not in kit.NOT_THE_HUBS}
    return subprocess.run(["python3", str(KIT / "scripts" / "memwrite.py"), *args], input=text, env={**env, "AGENT_MEMORY_DIR": str(store)}, capture_output=True, text=True)


def hash_of(store, rel):
    return memwrite(store, "read", rel).stdout.strip().rsplit("HASH: ", 1)[1]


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


def go(c, route, ready):
    c.call("Page.navigate", url=f"{CFG['origin']}/{route}")
    waited(lambda: c.js("typeof hub !== 'undefined' && hub.ready"), 30)
    return waited(lambda: c.js(f"!!({ready})"), 20)


# What is cut or spills: a box wider than its room, and text cut with an ellipsis that carries no full text to read.
SPILLS = """(() => {
  const out = [];
  if (document.documentElement.scrollWidth > innerWidth + 1) out.push('page ' + document.documentElement.scrollWidth);
  for (const e of document.querySelectorAll('#view .mem-bar, #view .mh-row, #view .mh-diff, #view .mh-acts, #view .mem-audit, #view .ma-item, #view .mem-start, #view .mh-day > header')) {
    if (!e.offsetParent) continue;
    if (e.scrollWidth > e.clientWidth + 2 && getComputedStyle(e).overflowX !== 'auto') out.push((e.className || e.tagName) + ' ' + e.scrollWidth + '>' + e.clientWidth);
  }
  for (const e of document.querySelectorAll('#view *')) {
    if (!e.offsetParent || getComputedStyle(e).textOverflow !== 'ellipsis' || e.scrollWidth <= e.clientWidth + 1) continue;
    if (!(e.title || e.getAttribute('aria-label') || (e.closest('[title]') && e.closest('[title]').title))) out.push('cut ' + e.className + ': ' + e.textContent.slice(0, 40));
  }
  return out;
})()"""
SMALL = """(() => [...document.querySelectorAll('#view .mem-bar .seg button, #view .mh-row, #view .mh-acts .btn, #view .mh-acts a, #view .mem-check, #view .mem-audit a, #view .mem-audit .icon')]
  .filter((e) => e.offsetParent).map((e) => [e.className || e.tagName, e.getBoundingClientRect().height, e.textContent.slice(0, 20)]).filter(([, h]) => h < 43.5))()"""


held_values = api("GET", "/api/settings")[1]["values"]
held = held_values.get("feature_memory_history", True)
held_theme = held_values.get("theme", "dark")
profile = tempfile.mkdtemp(prefix="hub-chrome.")
chrome = None
try:
    status, made = api("POST", "/api/projects", {"name": NAME})
    check("a throwaway project is created", made.get("name") == NAME, made)
    store = hub.store_of(NAME)
    repo = Path(hub.repos_of(store)[0])

    # ── quiet before any write ──
    status, empty = api("GET", f"/api/p/{NAME}/changes")
    before = empty.get("total", 0)
    check("the history answers for a new store", status == 200 and isinstance(empty.get("rows"), list), empty)

    # ── writes, by the kit's own writer ──
    w = [memwrite(store, "write", "project/gotchas.md", "--expect", hash_of(store, "project/gotchas.md"), "--agent", "tests", "--why", "suite failed under a fresh state folder", "--append", text=TRAP + "\n"),
         memwrite(store, "write", "project/decisions.md", "--expect", hash_of(store, "project/decisions.md"), "--agent", "builder", "--why", "agreed in review", "--append", text=DECISION + "\n"),
         memwrite(store, "edit", "project/gotchas.md", "--agent", "reviewer", "--why", "the folder is made before the build, not after", text=f"{TRAP}\n=>\n{TRAP2}\n"),
         memwrite(store, "delete", "project/decisions.md", "--agent", "tests", "--why", "the generator was fixed", text=DECISION + "\n")]
    check("the kit took four writes", all(r.returncode == 0 for r in w), [(r.returncode, r.stdout[-200:], r.stderr[-200:]) for r in w])
    whole = (store / "project" / "architecture.md").read_text().rstrip("\n") + "\n\n" + OLD + "\n" + GONE + "\n"
    r = memwrite(store, "write", "project/architecture.md", "--expect", hash_of(store, "project/architecture.md"), "--agent", "dreamer", "--why", "approved dream: two notes", text=whole)
    check("a dream's whole-file write is taken", r.returncode == 0, (r.stdout, r.stderr))
    gotchas = (store / "project" / "gotchas.md").read_text().rstrip("\n") + "\n" + REPEAT + "\n"
    r = memwrite(store, "write", "project/gotchas.md", "--expect", hash_of(store, "project/gotchas.md"), "--agent", "dreamer", "--why", "approved dream: one more trap", text=gotchas)
    check("a second whole-file write leaves a repeat in the store", r.returncode == 0, (r.stdout, r.stderr))

    # ── the history ──
    status, got = api("GET", f"/api/p/{NAME}/changes")
    rows = got.get("rows", [])
    mine = [row for row in rows if row["file"].startswith("project/")][:6]
    check("the history is the log, newest first, with who and why", [row["agent"] for row in mine] == ["dreamer", "dreamer", "tests", "reviewer", "builder", "tests"]
          and mine[3]["why"] == "the folder is made before the build, not after" and got["total"] == before + 6, [(row["agent"], row["why"]) for row in mine])
    check("the log's own heading is not taken for a write", all(row["when"][:2] == "20" for row in rows), [row["when"] for row in rows])
    check("each write says what it did", [row["kind"] for row in mine] == ["file", "file", "remove", "edit", "add", "add"], [row["kind"] for row in mine])
    check("a dream is said as a dream, an agent by its name", mine[0]["who"] == "dream" and mine[3]["who"] == "reviewer", [row["who"] for row in mine])
    edit_row, add_row, delete_row, first_add = mine[3], mine[4], mine[2], mine[5]
    check("Undo is offered where the kit can turn the write round", edit_row["undo"] and delete_row["undo"] and not mine[0]["undo"], [(row["kind"], row["undo"]) for row in mine])
    check("an add whose line was removed since has no Undo", not add_row["undo"], add_row)
    check("an add whose line was edited since has no Undo", not first_add["undo"], first_add)

    status, diff = api("GET", f"/api/p/{NAME}/change?row={edit_row['row']}")
    check("an edit's diff is its commit's: the old line out, the new in", diff.get("from") == "git" and ["-", TRAP] in diff["diff"] and ["+", TRAP2] in diff["diff"] and diff["commit"], diff)
    status, diff = api("GET", f"/api/p/{NAME}/change?row={mine[1]['row']}")
    check("a whole-file write's diff shows what it added", ["+", OLD] in diff.get("diff", []) and ["+", GONE] in diff["diff"], diff)
    status, bad = api("GET", f"/api/p/{NAME}/change?row=99999")
    check("a row the log hasn't is refused in words", status >= 400 and "isn't in this memory's log" in json.dumps(bad), (status, bad))

    # ── the check ──
    status, a = api("GET", f"/api/p/{NAME}/audit")
    texts = lambda found: [one["text"] for one in found]
    check("the check finds the repeated trap", a.get("pairs", 0) >= 1 and any({x["text"], y["text"]} == {TRAP2[15:], REPEAT[15:]} for x, y in a["same"]), a.get("same"))
    check("the check finds the line naming a file no folder has", any(one["name"] == "scripts/old_release.sh" and one["file"] == "project/architecture.md" for one in a.get("missing", [])), a.get("missing"))
    check("the check finds the line no write has touched in two years", any(one["text"] == OLD[15:] and one["days"] > 180 for one in a.get("old", [])) and a.get("days") == 180, a.get("old"))
    check("the check says what loads at start against its limit", a.get("start") and a["start"]["limit"] == 9500 and 0 < a["start"]["wanted"], a.get("start"))
    check("each finding names its file and line", all(isinstance(one.get("line"), int) and one["file"].startswith("project/") for one in a["missing"] + a["old"] + [x for pair in a["same"] for x in pair]), a)
    status, again = api("GET", f"/api/p/{NAME}/changes")
    check("the check changed nothing", again["total"] == got["total"], (again["total"], got["total"]))

    # ── undo, through the kit ──
    status, said = api("POST", f"/api/p/{NAME}/undo", {"row": add_row["row"]})
    check("an undo the kit can't do is refused with its words, and nothing is written", status >= 400 and api("GET", f"/api/p/{NAME}/changes")[1]["total"] == got["total"], (status, said))
    org_row = next((row for row in rows if row["file"] == "ORG.md"), None)
    if org_row:
        status, said = api("POST", f"/api/p/{NAME}/undo", {"row": org_row["row"]})
        check("your principles are never undone here", status >= 400, (status, said))
    status, said = api("POST", f"/api/p/{NAME}/undo", {"row": delete_row["row"]})
    check("an undo of a delete is done by the kit", status == 200 and said.get("ok"), (status, said))
    check("the removed line is back in its file", DECISION in (store / "project" / "decisions.md").read_text())
    status, after = api("GET", f"/api/p/{NAME}/changes")
    top = after["rows"][0]
    check("the undo is a new row of the log, by you, saying whose write it turned round", top["agent"] == "human" and top["who"] == "you" and top["kind"] == "restore" and top["why"].startswith("Undid tests' edit from "), top)
    check("the store committed it", subprocess.run(["git", "-C", str(store), "log", "-1", "--format=%s"], capture_output=True, text=True).stdout.startswith("memory(human)"))
    check("the delete is not offered again", not next(row for row in after["rows"] if row["row"] == delete_row["row"])["undo"])
    status, said = api("POST", f"/api/p/{NAME}/undo", {"row": delete_row["row"]})
    check("undoing it twice is refused", status >= 400, (status, said))

    # ── the page ──
    chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def chrome_up():
        try:
            return urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version").status == 200
        except OSError:
            return False
    waited(chrome_up, 20)
    api("PUT", "/api/settings", {"feature_memory_history": True})
    c = page_of(1440, 900, False)
    go(c, f"#/p/{NAME}/memory", "document.querySelector('.mem-start p')")
    shown = waited(lambda: c.js("(() => { const b = document.querySelector('[data-key=memory-changes]'); return b && !b.hidden; })()"), 10)
    check("History is a third way to show Memory once the log has a write", shown and c.js("[...document.querySelectorAll('.mem-bar .seg button')].map((b) => b.textContent).join('|')") == "Lessons|Files|History")
    check("the check is a quiet link on the start line, and nothing runs until asked", c.js("!!document.querySelector('.mem-start [data-key=audit]') && document.querySelector('.mem-audit').hidden"))
    check("the lessons view holds no history rows while History isn't shown", c.js("document.querySelectorAll('.mh-row, .mh-day').length") == 0)
    c.shot("1-desk-lessons")
    c.click("[data-key=audit]")
    check("Check this memory opens a short list", waited(lambda: c.js("document.querySelectorAll('.mem-audit .ma-item').length >= 3"), 20), c.js("document.querySelector('.mem-audit') && document.querySelector('.mem-audit').textContent"))
    check("its findings say the repeat, the missing file and the old line", c.js("(() => { const t = document.querySelector('.mem-audit').textContent; return /pair of lines says nearly the same/.test(t) && /name[s]? a missing file/.test(t) && /over 180 days old/.test(t); })()"), c.js("document.querySelector('.mem-audit').textContent"))
    check("the keyboard lands on the check's heading", c.js("document.activeElement === document.querySelector('.mem-audit h3')"))
    check("the check's link names the box it opens", c.js("(() => { const b = document.querySelector('[data-key=audit]'); return b.getAttribute('aria-expanded') === 'true' && document.getElementById(b.getAttribute('aria-controls')) === document.querySelector('.mem-audit'); })()"))
    c.key("Escape")
    check("Escape in the check closes it and says so on its link", waited(lambda: c.js("document.querySelector('.mem-audit').hidden && document.querySelector('[data-key=audit]').getAttribute('aria-expanded') === 'false' && document.activeElement === document.querySelector('[data-key=audit]')"), 3))
    c.click("[data-key=audit]")
    waited(lambda: c.js("document.querySelectorAll('.mem-audit .ma-item').length >= 3"), 20)
    check("a pair in one file reads as lines N and M, the second link named in full", c.js("[...document.querySelectorAll('.mem-audit a')].some((a) => /^gotchas\\.md line \\d+$/.test(a.getAttribute('aria-label') || '') && /^\\d+$/.test(a.textContent))") and "lines" in c.js("document.querySelector('.mem-audit').textContent"), c.js("document.querySelector('.mem-audit').textContent"))
    c.shot("2-desk-check")
    check("no overflow on the desk page with the check open", not c.js(SPILLS), c.js(SPILLS))
    c.click(".mem-audit .ma-item a[href$='architecture.md']")
    marked = waited(lambda: c.js("(() => { const m = document.querySelector('.doc .mem-marked'); return m && m.textContent; })()"), 10)
    check("a finding's link opens its file with the line marked", marked and ("old_release" in marked or "cache server" in marked), (c.js("decodeURIComponent(location.hash)"), marked))
    c.shot("3-desk-marked")

    go(c, f"#/p/{NAME}/memory/changes", "document.querySelector('.mh-row')")
    check("History lists the writes a day at a time", c.js("document.querySelectorAll('.mh-day').length") >= 1 and c.js("document.querySelectorAll('.mh-row').length") >= 7, c.js("document.querySelectorAll('.mh-row').length"))
    check("History is the button that is on", c.js("document.querySelector('[data-key=memory-changes]').getAttribute('aria-pressed')") == "true")
    first = c.js("[...document.querySelectorAll('.mh-row')].map((r) => r.textContent).slice(0, 2)")
    check("a row says what happened, by whom", first and "Put a line back in Decisions" in first[0] and "you" in first[0] and "Changed Traps" in first[1] and "dream" in first[1], first)
    c.click(f"[data-key='change:{edit_row['row']}']")
    check("a row opens to its diff", waited(lambda: c.js(f"document.querySelectorAll('#mh-{edit_row['row']} .mh-dl.a, #mh-{edit_row['row']} .mh-dl.d').length >= 2"), 10))
    check("the diff draws its text as written: no ligatures", c.js("getComputedStyle(document.querySelector('.mh-diff')).fontVariantLigatures") == "none")
    check("a screen reader hears added and removed, not the signs", c.js("(() => { const d = document.querySelector('.mh-dl.d'); return d.querySelector('.mh-sign').getAttribute('aria-hidden') === 'true' && /^removed: /.test(d.querySelector('code').textContent); })()"))
    check("an edit still as it was offers Undo", c.js(f"!!document.querySelector('#mh-{edit_row['row']} [data-key=\"undo:{edit_row['row']}\"]')"))
    c.shot("4-desk-history-diff")
    check("no overflow in History at the desk", not c.js(SPILLS), c.js(SPILLS))
    # the keyboard: Tab from the row goes into what it opened, and Enter on Undo asks once
    c.js(f"document.querySelector('[data-key=\"undo:{edit_row['row']}\"]').focus()")
    c.key("Enter")
    asked = waited(lambda: c.js("(() => { const d = document.querySelector('dialog.confirm[open]'); return d && d.textContent; })()"), 5)
    check("Undo asks once, in words", asked and "Undo this write?" in asked and "reviewer" in asked, asked)
    check("while the question is open the button still says Undo this write", c.js(f"document.querySelector('[data-key=\"undo:{edit_row['row']}\"]').textContent") == "Undo this write")
    check("the question's focus is on the way out", c.js("document.activeElement && document.activeElement.textContent") == "Keep it")
    c.shot("5-desk-undo-ask")
    c.key("Escape")
    time.sleep(0.4)
    check("Keep it changes nothing", api("GET", f"/api/p/{NAME}/changes")[1]["total"] == after["total"])
    c.click(f"[data-key='undo:{edit_row['row']}']")
    waited(lambda: c.js("!!document.querySelector('dialog.confirm[open]')"), 5)
    c.js("[...document.querySelectorAll('dialog.confirm[open] button')].find((b) => b.textContent === 'Undo').click()")
    check("Undo from the page goes through", waited(lambda: api("GET", f"/api/p/{NAME}/changes")[1]["total"] == after["total"] + 1, 15))
    check("the edit is turned round in the file", waited(lambda: TRAP in (store / "project" / "gotchas.md").read_text(), 5))
    check("the list shows the new write at its top", waited(lambda: c.js("(() => { const r = document.querySelector('.mh-row'); return r && /Edited a line in Traps/.test(r.textContent) && /you/.test(r.textContent); })()"), 10))
    # the search
    c.js("const s = document.querySelector('.mem-bar .search'); s.value = 'generator'; s.dispatchEvent(new Event('input'))")
    time.sleep(0.4)
    check("the search filters the history", c.js("document.querySelectorAll('.mh-row').length") == 1 and "the generator was fixed" in c.js("document.querySelector('.mh-row').textContent"), c.js("document.querySelectorAll('.mh-row').length"))
    c.js("const s = document.querySelector('.mem-bar .search'); s.value = ''; s.dispatchEvent(new Event('input'))")
    time.sleep(0.3)
    c.js("window.mhFirst = document.querySelector('.mh-row')"); time.sleep(3)
    check("a redraw keeps the rows (nothing is rebuilt while the data is the same)", c.js("window.mhFirst === document.querySelector('.mh-row')"))
    check("no script errors on the desk", not c.errors, c.errors[:4])

    # ── narrow windows and the phone ──
    for wide, label in ((600, "600"), (420, "420")):
        n = page_of(wide, 900, False)
        go(n, f"#/p/{NAME}/memory/changes", "document.querySelector('.mh-row')")
        n.click(f"[data-key='change:{edit_row['row']}']"); time.sleep(0.8)
        check(f"no overflow or cut text in History at {label} px", not n.js(SPILLS), n.js(SPILLS))
        n.shot(f"6-history-{label}")
        go(n, f"#/p/{NAME}/memory", "document.querySelector('.mem-start [data-key=audit]')")
        n.click("[data-key=audit]"); waited(lambda: n.js("document.querySelectorAll('.mem-audit .ma-item').length >= 3"), 20)
        check(f"no overflow or cut text in the check at {label} px", not n.js(SPILLS), n.js(SPILLS))
        n.shot(f"7-check-{label}")
        check(f"no script errors at {label} px", not n.errors, n.errors[:3])
    p = page_of(390, 844, True)
    go(p, f"#/p/{NAME}/memory/changes", "document.querySelector('.mh-row')")
    p.click(f"[data-key='change:{delete_row['row']}']"); time.sleep(0.8)
    check("no overflow or cut text in History on a phone", not p.js(SPILLS), p.js(SPILLS))
    check("History's targets are 44 px on a phone", not p.js(SMALL), p.js(SMALL))
    p.shot("8-phone-history")
    go(p, f"#/p/{NAME}/memory", "document.querySelector('.mem-start [data-key=audit]')")
    p.click("[data-key=audit]"); waited(lambda: p.js("document.querySelectorAll('.mem-audit .ma-item').length >= 3"), 20)
    check("no overflow or cut text in the check on a phone", not p.js(SPILLS), p.js(SPILLS))
    check("the check's targets are 44 px on a phone", not p.js(SMALL), p.js(SMALL))
    p.shot("9-phone-check")
    check("no script errors on the phone", not p.errors, p.errors[:3])

    # ── light, and reduced motion ──
    api("PUT", "/api/settings", {"theme": "light"})
    l = page_of(1440, 900, False, light=True, reduce=True)
    go(l, f"#/p/{NAME}/memory/changes", "document.querySelector('.mh-row')")
    check("the light theme is on for these shots", waited(lambda: l.js("document.documentElement.dataset.theme === 'light'"), 5))
    l.click(f"[data-key='change:{edit_row['row']}']"); time.sleep(0.6)
    check("with reduced motion the opened change doesn't move", l.js("getComputedStyle(document.querySelector('.mh-more:not([hidden])')).animationName") == "none")
    l.shot("10-light-history")
    go(l, f"#/p/{NAME}/memory", "document.querySelector('.mem-start [data-key=audit]')")
    l.click("[data-key=audit]"); waited(lambda: l.js("document.querySelectorAll('.mem-audit .ma-item').length >= 3"), 20)
    check("with reduced motion the check doesn't move", l.js("getComputedStyle(document.querySelector('.mem-audit')).animationName") == "none")
    l.shot("11-light-check")
    api("PUT", "/api/settings", {"theme": held_theme})

    # ── the switch ──
    api("PUT", "/api/settings", {"feature_memory_history": False})
    o = page_of(1440, 900, False)
    go(o, f"#/p/{NAME}/memory", "document.querySelector('.mem-start p')")
    time.sleep(1)
    check("with the switch off there is no History and no check", o.js("!document.querySelector('[data-key=memory-changes]') && !document.querySelector('[data-key=audit]') && !document.querySelector('.mem-audit')"))
    check("with the switch off the bar is as it was", o.js("[...document.querySelectorAll('.mem-bar .seg button')].map((b) => b.textContent).join('|')") == "Lessons|Files")
    go(o, f"#/p/{NAME}/memory/changes", "document.querySelector('.mem-bar')")
    time.sleep(1)
    check("with the switch off its address opens Lessons, not a file that didn't load", o.js("!document.querySelector('.mh-row') && !/didn.t load/.test(document.querySelector('#view').innerText) && document.querySelector('[data-key=memory-lessons]').getAttribute('aria-pressed') === 'true'"), o.js("document.querySelector('#view').innerText.slice(0, 200)"))
    o.shot("12-switch-off")
    api("PUT", "/api/settings", {"feature_memory_history": True})

    # ── a store with no writes shows no History ──
    other = None
    for candidate in sorted(hub.stores()):
        log = candidate / "CHANGELOG.md"
        if not log.exists() or "| 20" not in log.read_text(errors="ignore"):
            other = candidate.name
            break
    if other:
        # The pages before this one each hold a connection open to the hub; Chrome allows six to one host, so close
        # them first or this page's requests wait behind them for good
        for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list")):
            if t.get("type") == "page":
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/close/{t['id']}").read()
        q = page_of(1440, 900, False)
        go(q, f"#/p/{other}/memory", "document.querySelector('.mem-bar')")
        time.sleep(1.5)
        check("History is offered before the log answers, so the bar never shifts", q.js("(() => { const b = document.querySelector('[data-key=memory-changes]'); return !!b && !b.hidden; })()"))
        q.click("[data-key=memory-changes]")
        check("a store with no writes says so in History", waited(lambda: q.js("(() => { const m = document.querySelector('.mh'); return !!m && !m.hidden && /No changes yet/.test(m.textContent); })()"), 10),
              q.js("[location.hash, (document.querySelector('.mh') || {}).hidden, ((document.querySelector('.mh') || {}).textContent || '').slice(0, 120), document.activeElement && document.activeElement.outerHTML.slice(0, 120)]"))
    else:
        print("NOTE  no store without writes in this lab, so the quiet History isn't seen in a page")
except Exception as error:
    import traceback
    traceback.print_exc()
    check("the run went to its end", False, repr(error))
finally:
    api("PUT", "/api/settings", {"feature_memory_history": held, "theme": held_theme})
    if chrome:
        chrome.terminate()
        chrome.wait()
    shutil.rmtree(profile, ignore_errors=True)
    left = remove_project(NAME)
    check("the throwaway project is gone", not left, left)
print(f"--- failures: {failures}")
sys.exit(1 if failures else 0)
