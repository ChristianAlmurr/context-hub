#!/usr/bin/env python3
"""The chat in the real page, in headless Chrome, at a desk (1440px) and on a phone (390px, touch): what Claude asks
shows in the conversation where it asked, answerable there, and folds to its answer; pictures show inline; and the
message box behaves (Return, a word being composed, a send in flight, a failed send, growing, staying above the
keyboard, a pasted picture).

Run: /usr/bin/python3 tests/chat_browser_check.py <folder-for-screenshots>
Runs against a second instance (the six HUB_* variables, see tests/instance.py) and starts no Claude: each made-up
session is a tmux pane on the instance's socket that shows a screen captured from Claude Code (tests/screens), over a
transcript written in Claude Code's own shapes. The hub reads such a pane as Claude starting, so a dialog on it is a
choice. Messages the box sends go to a stand-in for /answer inside the page; a choice goes to the real one, whose keys
land in the made-up pane. Everything is removed at the end.
"""
import base64, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request, zlib
from datetime import datetime, timezone
from pathlib import Path

from instance import CFG, TMUX
import hub_data as hub

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
HERE = Path(__file__).resolve().parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CDP_PORT = int(os.environ.get("HUB_CDP_PORT", "9351"))
failures = 0


class CDP:
    def __init__(self, url):
        hostport, path = url.split("//")[1].split("/", 1)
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
                self.errors.append(str(message["params"]["exceptionDetails"].get("exception", {}).get("description", ""))[:200])

    def js(self, expression):
        return self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True).get("result", {}).get("value")

    def shot(self, name):
        (OUT / name).write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))

    def tap(self, selector):
        box = self.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return null; e.scrollIntoView({{block: 'nearest'}}); const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()")
        if not box:
            raise AssertionError(f"nothing to tap at {selector}")
        self.call("Input.dispatchTouchEvent", type="touchStart", touchPoints=[{"x": box[0], "y": box[1]}])
        self.call("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
        time.sleep(0.2)

    def key(self, key, code=None, modifiers=0, text=None):
        params = {"key": key, "code": code or key, "modifiers": modifiers, "windowsVirtualKeyCode": 13 if key == "Enter" else 0}
        self.call("Input.dispatchKeyEvent", type="keyDown", **params, **({"text": text} if text else {}))
        self.call("Input.dispatchKeyEvent", type="keyUp", **params)
        time.sleep(0.1)


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{extra}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1


def waited(test, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(0.25)
    return False


def png(w, h, rgb):
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


now = lambda: datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
use = lambda i, name, given: {"type": "tool_use", "id": i, "name": name, "input": given}
res = lambda i, content, **extra: {"type": "tool_result", "tool_use_id": i, "content": content, **extra}
A = lambda *blocks: {"type": "assistant", "timestamp": now(), "message": {"role": "assistant", "content": list(blocks)}}
U = lambda *blocks, **extra: {"type": "user", "timestamp": now(), **extra, "message": {"role": "user", "content": list(blocks)}}
T = lambda text: {"type": "text", "text": text}
COLOR = {"question": "Which colour should the onboarding use?", "header": "Colour", "multiSelect": False, "options": [{"label": "Blue", "description": "Calm"}, {"label": "Green", "description": "Fresh"}]}
DEPLOY = {"question": "Ship it to staging now?", "header": "Deploy", "multiSelect": False, "options": [{"label": "Yes", "description": "Deploy now"}, {"label": "No", "description": "Wait"}]}

folder = Path(tempfile.mkdtemp(prefix="chat-browser.", dir=f"/private/tmp/claude-{os.getuid()}"))
asking, offering = os.urandom(4).hex(), os.urandom(4).hex()
profile = tempfile.mkdtemp(prefix="chat-browser-chrome.")
chrome = None


def screen_file(sid):
    return folder / f"screen-{sid}.txt"


def make(sid, title, lines, screen):
    meta = {"id": sid, "project": "hub-test-chat", "repo": str(folder), "folder": str(folder), "title": title, "kind": "claude", "created": time.time()}
    (hub.META / f"{sid}.json").write_text(json.dumps(meta))
    (hub.RECORDS / sid).mkdir(parents=True, exist_ok=True)
    (hub.RECORDS / sid / "transcript.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    screen_file(sid).write_text(screen)
    # "claude" in the pane's command: the hub reads the pane as Claude starting, and a dialog on its screen as a choice
    loop = f"while :; do clear; cat {screen_file(sid)}; sleep 1; done # claude"
    subprocess.run(TMUX + ["-f", str(HERE.parent / "tmux.conf"), "new-session", "-d", "-x", "120", "-y", "40", "-s", f"hub-{sid}", "sh", "-c", loop], check=True)


try:
    (folder / "onboarding.png").write_bytes(png(600, 400, (86, 120, 245)))
    shared = [
        U(T("Make the onboarding nicer and show me")),
        A(use("w1", "Write", {"file_path": str(folder / "onboarding.png"), "content": "x"})),
        U(res("w1", "ok")),
        A(use("q1", "AskUserQuestion", {"questions": [COLOR]})),
        U(res("q1", 'User has answered your questions: "Which colour should the onboarding use?"="Blue".'), toolUseResult={"answers": {COLOR["question"]: "Blue"}}),
        A(use("q0", "AskUserQuestion", {"questions": [DEPLOY]})),
        U(res("q0", "The user doesn't want to proceed with this tool use.", is_error=True)),
        A(T("Done. When the build is on your phone:\n\n1. Open the app\n2. Sign out\n3. Sign in again\n\nThe welcome screen then shows the new colours.")),
    ]
    make(asking, "Chat check: asking", shared + [U(T("Ship it?")), A(use("q2", "AskUserQuestion", {"questions": [DEPLOY]}))], (HERE / "screens" / "single.txt").read_text())
    make(offering, "Chat check: options", shared + [U(T("Where to?")), A(T("Which one should I deploy to?\n\n1. Staging\n2. Production"))], (HERE / "screens" / "named-idle.txt").read_text())

    chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={CDP_PORT}", "--window-size=1440,900", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        try:
            page = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json")) if t["type"] == "page")
            break
        except (OSError, StopIteration):
            time.sleep(0.25)
    c = CDP(page["webSocketDebuggerUrl"])
    c.call("Page.enable"); c.call("Runtime.enable"); c.call("Network.enable")
    c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": CFG["login"]})
    c.call("Emulation.setFocusEmulationEnabled", enabled=True)
    # Every Claude session opens as its chat. A message the box sends goes to a stand-in for /answer that a check can
    # hold or fail (window.answered); a choice goes to the hub.
    c.call("Page.addScriptToEvaluateOnNewDocument", source="""
      localStorage.setItem('deskView', JSON.stringify('chat')); localStorage.setItem('phoneView', JSON.stringify('chat'));
      window.answered = { sent: [], hold: null, fail: '' };
      const real = window.fetch;
      window.fetch = async (path, options) => {
        const body = options && options.body && typeof options.body === 'string' ? JSON.parse(options.body) : null;
        if (String(path).endsWith('/answer') && body && body.text !== undefined) {
          window.answered.sent.push(body.text);
          if (window.answered.hold) await window.answered.hold;
          return new Response(JSON.stringify(window.answered.fail ? { error: window.answered.fail } : { ok: true }), { status: window.answered.fail ? 409 : 200, headers: { 'Content-Type': 'application/json' } });
        }
        return real(path, options);
      };""")

    def go(sid):
        c.call("Page.navigate", url=f"{CFG['origin']}/#/s/{sid}")
        time.sleep(1)
        c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": CFG["login"]})
        return waited(lambda: c.js("!!document.querySelector('.chat-log .turn') && !document.querySelector('.chat-log .loading')"), 20)

    def box(value=None):
        """The message box: set what it holds (as typing does) or read it."""
        if value is not None:
            c.js(f"(() => {{ const t = document.querySelector('.chat-row textarea'); t.focus(); t.value = {json.dumps(value)}; t.dispatchEvent(new Event('input')); }})()")
        return c.js("document.querySelector('.chat-row textarea').value")

    gap = lambda: c.js("(() => { const l = document.querySelector('.chat-log'); return Math.round(l.scrollHeight - l.scrollTop - l.clientHeight); })()")

    # ── at a desk ──
    c.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    check("a session that asks opens as its chat", go(asking))
    check("its question is answered in the conversation, under the turn that asked it, not in the dock",
          waited(lambda: c.js("!!document.querySelector('.chat-log > .chat-ask:not([hidden]) .qa') && !document.querySelector('.chat-dock .qa')")))
    check("while the question shows, the message box steps aside: one place to answer", c.js("getComputedStyle(document.querySelector('.chat-row')).display") == "none")
    check("the open question's own turn steps aside for the panel (one answer box, not two)",
          c.js("[...document.querySelectorAll('.turn.asked.open')].every(t => getComputedStyle(t).display === 'none')") and c.js("document.querySelectorAll('.turn.asked.open').length") == 1)
    check("an answered question folds to its header and what was chosen", c.js("document.querySelector('.turn.asked.answered summary').innerText.replace(/\\s+/g, ' ').trim()") == "Colour Blue")
    check("a question waved off says it wasn't answered", c.js("document.querySelector('.turn.asked.declined summary').innerText.trim()") == "Not answered")
    c.js("document.querySelector('.turn.asked.answered').open = true")
    check("opened, it shows the whole question with the choice ticked",
          c.js("(() => { const t = document.querySelector('.turn.asked.answered'); return t.querySelector('.asked-text').textContent + '|' + [...t.querySelectorAll('.asked-opts li.on')].map(li => li.textContent).join(); })()") == "Which colour should the onboarding use?|BlueCalm")
    check("a picture Claude made shows in the conversation where it made it", c.js("document.querySelectorAll('.chat-log .turn.made .m-pic img').length") >= 1)
    check("the conversation is at its end, the question in view", waited(lambda: (gap() or 0) <= 2, 5), gap())
    c.shot("desk-asking.png")
    c.js("document.querySelector('.chat-ask .qa-opt[data-qa=o1]').click()")
    time.sleep(0.6)
    # What Claude Code does next: the dialog goes, and the answer lands in the transcript.
    screen_file(asking).write_text((HERE / "screens" / "named-idle.txt").read_text())
    with open(hub.RECORDS / asking / "transcript.jsonl", "a") as f:
        f.write(json.dumps(U(res("q2", 'User has answered your questions: "Ship it to staging now?"="Yes".'), toolUseResult={"answers": {DEPLOY["question"]: "Yes"}})) + "\n")
        f.write(json.dumps(A(T("Shipping to staging now."))) + "\n")
    check("once answered, the panel goes and the question folds to its answer, in its place",
          waited(lambda: c.js("!document.querySelector('.chat-ask .qa') && [...document.querySelectorAll('.turn.asked')].pop().matches('.answered') && [...document.querySelectorAll('.turn.asked')].pop().innerText.replace(/\\s+/g, ' ').trim() === 'Deploy Yes'"), 15))
    check("and the message box is back", waited(lambda: c.js("getComputedStyle(document.querySelector('.chat-row')).display") != "none", 5))
    c.shot("desk-answered.png")

    check("a reply that ends on numbered options with its question offers them in the conversation", go(offering) and waited(lambda: c.js("[...document.querySelectorAll('.chat-log > .chat-ask .chat-option')].map(b => b.innerText.replace(/\\s+/g, ' ')).join('|')") == "1 Staging|2 Production"))
    check("steps a reply lists, with more said after them, are not offered as options (checked on the asking session above too)",
          not c.js("[...document.querySelectorAll('.chat-option')].some(b => /Open the app/.test(b.innerText))"))
    box("hello")
    c.key("Enter")
    check("at a desk Return sends", c.js("window.answered.sent.join('|')") == "hello" and box() == "", [c.js("window.answered.sent"), box()])
    box("one")
    c.key("Enter", modifiers=8)
    check("⇧Return makes a new line", c.js("window.answered.sent.length") == 1)
    box("konnichiwa")
    c.js("document.querySelector('.chat-row textarea').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', keyCode: 229, bubbles: true, cancelable: true }))")
    check("a Return that only ends a word being composed (Safari's keyCode 229) doesn't send", c.js("window.answered.sent.length") == 1 and box() == "konnichiwa")
    c.js("window.answered.hold = new Promise(r => window.release = r); 0")  # a promise left as the value would be awaited
    box("first")
    c.js("document.querySelector('.chat-send').click()")
    time.sleep(0.3)
    check("sending, the words leave the box at once and the send says it's busy", box() == "" and c.js("document.querySelector('.chat-send').getAttribute('aria-busy')") == "true" and c.js("!!document.querySelector('.turn.you.pending')"))
    c.js("(() => { const t = document.querySelector('.chat-row textarea'); t.value = 'second'; t.dispatchEvent(new Event('input')); window.release(); window.answered.hold = null; })()")
    time.sleep(0.4)
    check("what you type while a message is on its way is kept when it lands", box() == "second" and c.js("window.answered.sent.slice(-1)[0]") == "first")
    c.js("window.answered.fail = 'Claude is busy.'")
    box("this one fails")
    c.js("document.querySelector('.chat-send').click()")
    time.sleep(0.5)
    check("a send that fails puts the words back, with the reason", box() == "this one fails" and c.js("document.querySelector('.chat-note').textContent") == "Claude is busy.")
    c.js("window.answered.fail = ''")
    box("\n".join(f"line {n}" for n in range(30)))
    check("the box grows to 240px at a desk, then scrolls inside", c.js("(() => { const t = document.querySelector('.chat-row textarea'); return [Math.round(t.getBoundingClientRect().height), getComputedStyle(t).overflowY]; })()") == [240, "auto"])
    box("")
    check("empty again, it is one line", c.js("Math.round(document.querySelector('.chat-row textarea').getBoundingClientRect().height)") <= 46)
    c.js("""(() => { const bytes = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='), ch => ch.charCodeAt(0));
      const dt = new DataTransfer(); dt.items.add(new File([bytes], 'image.png', { type: 'image/png' }));
      document.querySelector('.chat-row textarea').dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true })); })()""")
    check("a pasted picture waits in the tray, uploaded", waited(lambda: c.js("[...document.querySelectorAll('.chat-tray .chat-chip.is-ok')].length") == 1, 10))
    c.js("document.querySelector('.chat-chip .chip-x').click()")

    # ── on a phone ──
    c.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    c.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
    check("on a phone the session opens as its chat", go(offering))
    check("the box is 16px or more, so iOS doesn't zoom", c.js("parseFloat(getComputedStyle(document.querySelector('.chat-row textarea')).fontSize)") >= 16)
    c.tap(".chat-row textarea")
    box("hello")
    before = c.js("window.answered.sent.length")
    c.key("Enter", text="\r")
    check("on a phone Return makes a new line", box() == "hello\n" and c.js("window.answered.sent.length") == before, [box(), c.js("window.answered.sent")])
    box("send me")
    c.tap(".chat-send")
    time.sleep(0.4)
    check("tapping send keeps the box focused, so the keyboard stays up", c.js("document.activeElement === document.querySelector('.chat-row textarea')") and c.js("window.answered.sent.slice(-1)[0]") == "send me")
    check("the conversation is at its end after sending", waited(lambda: (gap() or 0) <= 2, 5), gap())
    box("\n".join(f"line {n}" for n in range(30)))
    check("the box grows to at most a third of the chat on a phone", c.js("(() => { const t = document.querySelector('.chat-row textarea'), v = document.querySelector('.chat-view'); return t.getBoundingClientRect().height <= Math.max(66, v.clientHeight / 3) + 1; })()"))
    check("growing, it keeps the newest turn in view", waited(lambda: (gap() or 0) <= 2, 3), gap())
    c.call("Emulation.setDeviceMetricsOverride", width=390, height=844 - 336, deviceScaleFactor=2, mobile=True)  # the keyboard comes up
    time.sleep(0.6)
    check("with the keyboard up, the conversation stays at its end above the box", waited(lambda: (gap() or 0) <= 2, 3), gap())
    c.shot("phone-keyboard.png")
    box("")
    c.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    check("on a phone the options are in the conversation too, under the reply", c.js("!!document.querySelector('.chat-log > .chat-ask .chat-option')"))
    c.shot("phone-options.png")
    check("the page threw nothing", not c.errors, c.errors[:3])
finally:
    for sid in (asking, offering):
        subprocess.run(TMUX + ["kill-session", "-t", f"hub-{sid}"], capture_output=True)
        (hub.META / f"{sid}.json").unlink(missing_ok=True)
        shutil.rmtree(hub.RECORDS / sid, ignore_errors=True)
        shutil.rmtree(hub.UPLOADS / sid, ignore_errors=True)
    shutil.rmtree(folder, ignore_errors=True)
    if chrome:
        chrome.terminate()
        chrome.wait()
    shutil.rmtree(profile, ignore_errors=True)

print(f"\n{'All passed' if not failures else f'{failures} failed'}")
sys.exit(1 if failures else 0)
