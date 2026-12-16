#!/usr/bin/env python3
"""The terminal's look, its links and its pictures (Settings > Terminal), in headless Chrome with real pointer events.

A throwaway project, hub-test-throwaway-<n>, made here and removed at the end, with one plain terminal (no Claude runs).
- The server refuses a font, colour or scheme that isn't one; the defaults draw what the hub always drew.
- Font, size, weight, spacing, scheme, own colours, cursor, margin and contrast reach an open terminal at once.
- Links: http, a bare localhost:port, www. and a quoted file name with spaces open on a click, also while a program
  takes the mouse; underlined as chosen; with "mod" only a ⌘-click opens them.
- Pictures: a picture file named on screen is drawn beside its name, over empty cells only, opens on a click, goes with
  the text, and is off with the switch. A file that isn't there and a picture on the web are never drawn.
- Settings > Terminal: the sample follows a slider before it is saved; Undo and the hub's look put it back.

Runs against a second instance (the six HUB_* variables, see tests/instance.py), at the origin its config gives.
Run: /usr/bin/python3 tests/terminal_look_check.py <folder-for-screenshots>
"""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request, zlib
from pathlib import Path

from instance import CFG, NAME, TMUX, WRITE, quiet_alert, remove_project, sweep
from instance import PORT as HUB_PORT

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-terminal.")); OUT.mkdir(parents=True, exist_ok=True)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("HUB_CDP_PORT", "9347"))
failures = 0
CTRL, SHIFT, META = 2, 8, 4
LOOK = {"term_font": "", "term_font_size": 13, "term_weight": "400", "term_line_height": 1.15, "term_letter_spacing": 0, "term_scheme": "hub", "term_background": "", "term_foreground": "",
        "term_cursor_colour": "", "term_contrast": "auto", "term_cursor": "block", "term_cursor_blink": True, "term_padding": 16, "term_images": "medium", "term_link_marks": "links", "term_link_click": "click", "theme": "dark"}


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:400]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1


def api(method, path, body=None, status=False):
    c = http.client.HTTPConnection("127.0.0.1", HUB_PORT, timeout=60)
    c.request(method, path, json.dumps(body) if body is not None else None, WRITE)
    r = c.getresponse()
    data = json.loads(r.read() or b"{}")
    return (r.status, data) if status else data


def waited(test, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        value = test()
        if value:
            return value
        time.sleep(0.2)
    return None


def tmux(*args):
    return subprocess.run(TMUX + list(args), capture_output=True, text=True)


def screen(target):
    return tmux("capture-pane", "-p", "-J", "-t", target).stdout


def typed(sid, text):
    tmux("send-keys", "-t", f"hub-{sid}", "-l", text)
    tmux("send-keys", "-t", f"hub-{sid}", "Enter")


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

    def key(self, key, code, vk, mods=0, text=None, repeat=False):
        down = dict(type="keyDown", key=key, code=code, modifiers=mods, windowsVirtualKeyCode=vk, autoRepeat=repeat)
        if text:
            down["text"] = text
        self.call("Input.dispatchKeyEvent", **down)
        if not repeat:
            self.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=code, modifiers=mods, windowsVirtualKeyCode=vk)
        time.sleep(0.12)

    def prefix(self, key, code, vk, mods=0):
        self.key("`", "Backquote", 192, CTRL)
        self.key(key, code, vk, mods, text=key if len(key) == 1 and not mods & (CTRL | META) else None)
        time.sleep(0.6)

    def hash(self):
        return self.js("decodeURIComponent(location.hash)")

    def open(self, route, panes=1):
        self.js(f"location.hash = {json.dumps(route)}; window.oldPage = true")
        self.call("Page.reload")
        shown = waited(lambda: self.js(f"!window.oldPage && document.querySelectorAll('.pane').length >= {panes} && [...liveTerms].filter((t) => t.link === 'open').length >= {panes}"), 30)
        self.stubs()
        time.sleep(0.8)
        return shown

    def stubs(self):
        """What the page opens and copies, kept where the test can read them: headless Chrome has no clipboard to write."""
        self.js("window.opened = []; window.open = (u) => { window.opened.push(u); return null; };"
                "window.copiedTexts = []; navigator.clipboard.writeText = (t) => { window.copiedTexts.push(t); return Promise.resolve(); };")

    def settings(self, **values):
        api("PUT", "/api/settings", values)
        self.js("loadSettings()")
        time.sleep(0.5)

    def cell(self, sid, needle, nth=0, offset=0, pop=False):
        """Where on screen a piece of text sits in a session's terminal: the middle of its character at `offset`."""
        return self.js(f"""(() => {{
          const st = [...liveTerms].find((t) => t.session.id === {json.dumps(sid)} && !!t.session.pop === {json.dumps(pop)}); if (!st) return null;
          const t = st.term, b = t.buffer.active, el = t.element.querySelector('.xterm-screen').getBoundingClientRect();
          let seen = 0;
          for (let y = 0; y < t.rows; y++) {{ const line = b.getLine(b.viewportY + y); if (!line) continue; const s = line.translateToString(true); const i = s.indexOf({json.dumps(needle)});
            if (i >= 0 && seen++ === {nth}) return {{ x: el.left + (i + {offset} + 0.5) * el.width / t.cols, y: el.top + (y + 0.5) * el.height / t.rows, row: y, cols: t.cols }}; }}
          return null; }})()""")

    def click(self, at, mods=0, clicks=1):
        self.call("Input.dispatchMouseEvent", type="mouseMoved", x=at["x"], y=at["y"], modifiers=mods)
        time.sleep(0.3)
        for n in range(1, clicks + 1):
            self.call("Input.dispatchMouseEvent", type="mousePressed", x=at["x"], y=at["y"], button="left", buttons=1, clickCount=n, modifiers=mods)
            self.call("Input.dispatchMouseEvent", type="mouseReleased", x=at["x"], y=at["y"], button="left", buttons=0, clickCount=n, modifiers=mods)
        time.sleep(0.4)

    def drag(self, a, b):
        self.call("Input.dispatchMouseEvent", type="mouseMoved", x=a["x"], y=a["y"])
        self.call("Input.dispatchMouseEvent", type="mousePressed", x=a["x"], y=a["y"], button="left", buttons=1, clickCount=1)
        for i in range(1, 7):
            self.call("Input.dispatchMouseEvent", type="mouseMoved", x=a["x"] + (b["x"] - a["x"]) * i / 6, y=a["y"] + (b["y"] - a["y"]) * i / 6, button="left", buttons=1)
            time.sleep(0.04)
        self.call("Input.dispatchMouseEvent", type="mouseReleased", x=b["x"], y=b["y"], button="left", buttons=0, clickCount=1)
        time.sleep(0.8)

    def tap(self, at):
        self.call("Input.dispatchTouchEvent", type="touchStart", touchPoints=[{"x": at["x"], "y": at["y"]}])
        time.sleep(0.05)
        self.call("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
        time.sleep(0.6)

    def dialog_text(self):
        return self.js("(() => { const d = document.querySelector('dialog.confirm[open]'); return d ? d.innerText : null; })()")

    def answer(self, word):
        self.js(f"(() => {{ const b = [...document.querySelectorAll('dialog.confirm[open] button')].find((b) => b.textContent.trim() === {json.dumps(word)}); if (b) b.click(); }})()")
        time.sleep(0.5)

    def item(self, words):
        return self.js(f"(() => {{ const b = [...document.querySelectorAll('.popup.menu button')].find(b => b.textContent.startsWith({json.dumps(words)})); if (b) b.click(); return !!b; }})()")


def desk(c):
    c.call("Emulation.setTouchEmulationEnabled", enabled=False)
    c.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)


def phone(c):
    c.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    c.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)


def png(path, w, h, rgb):
    raw = b"".join(b"\0" + bytes(rgb) * w for _ in range(h))
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(raw)) + part(b"IEND", b""))


sweep()
before = api("GET", "/api/settings")["values"]
profile = tempfile.mkdtemp(prefix="hub-chrome.")
chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
A = None
try:
    api("PUT", "/api/settings", LOOK)
    made = api("POST", "/api/projects", {"name": NAME})
    check("a throwaway project is created", made.get("name") == NAME, made)
    quiet_alert(NAME)
    A = api("POST", "/api/sessions", {"project": NAME, "tasks": [], "isolate": False, "kind": "shell"})["ids"][0]
    waited(lambda: screen(f"hub-{A}").strip(), 20)
    where = Path(tmux("display-message", "-p", "-t", f"hub-{A}", "#{pane_current_path}").stdout.strip())
    (where / "shots").mkdir()
    png(where / "shots" / "wide.png", 320, 160, (47, 98, 245))
    png(where / "shots" / "tall.png", 100, 300, (31, 157, 107))
    png(where / "shots" / "My Screen Shot.png", 200, 200, (180, 47, 82))

    # ── The server's side ──
    for name, bad in (("term_font", 'x"; } body { color: red'), ("term_background", "url(x)"), ("term_background", "red"), ("term_scheme", "nope"), ("term_line_height", 9), ("term_padding", -4)):
        code, said = api("PUT", "/api/settings", {name: bad}, status=True)
        check(f"{name} refuses {str(bad)[:12]!r}", code >= 400, [code, said])

    for _ in range(40):
        try:
            page = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json")) if t["type"] == "page")
            break
        except (OSError, StopIteration):
            time.sleep(0.25)
    c = CDP(page["webSocketDebuggerUrl"])
    c.call("Page.enable"); c.call("Runtime.enable"); c.call("Network.enable")
    c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": CFG["login"]})
    desk(c)
    c.call("Page.navigate", url=CFG["origin"] + "/#/")
    time.sleep(3)
    c.js("localStorage.clear()")
    check("the page opens on a session", bool(c.open(f"#/s/{A}")))
    opt = lambda what: c.js(f"[...liveTerms][0].term.options.{what}")
    cols = lambda: c.js("[...liveTerms][0].term.cols")

    # ── The look ──
    check("untouched, it draws as it always did", [opt("fontFamily"), opt("fontSize"), opt("lineHeight"), opt("cursorStyle"), opt("minimumContrastRatio"), opt("theme.background")] == ['"JetBrains Mono", Menlo, monospace', 13, 1.15, "block", 1, "#0a0f1e"],
          [opt("fontFamily"), opt("fontSize"), opt("lineHeight"), opt("cursorStyle"), opt("minimumContrastRatio"), opt("theme.background")])
    check("and its margin is what it was", c.js("getComputedStyle(document.querySelector('.term .xterm')).padding") == "8px 0px 4px 16px", c.js("getComputedStyle(document.querySelector('.term .xterm')).padding"))
    was = cols()
    c.settings(term_font="Courier New", term_weight="500", term_line_height=1.5, term_letter_spacing=2, term_scheme="dracula", term_cursor="bar", term_cursor_blink=False, term_padding=32)
    check("font, weight, spacing and cursor reach the open terminal", [opt("fontFamily").split(",")[0], str(opt("fontWeight")), opt("lineHeight"), opt("letterSpacing"), opt("cursorStyle"), opt("cursorBlink")] == ['"Courier New"', "500", 1.5, 2, "bar", False])
    check("it is fitted again: fewer columns in the same room, and tmux agrees", cols() < was and waited(lambda: tmux("display-message", "-p", "-t", f"hub-{A}", "#{pane_width}").stdout.strip() == str(cols()), 6), [was, cols()])
    check("the scheme colours the words and the margin alike", opt("theme.background") == "#282a36" and opt("theme.green") == "#50fa7b" and c.js("getComputedStyle(document.querySelector('.term .xterm-viewport')).backgroundColor") == "rgb(40, 42, 54)")
    c.settings(term_background="#fafafa")
    check("a light background of your own turns the words dark and lifts faint ones", opt("theme.background") == "#fafafa" and opt("theme.foreground") == "#131928" and opt("minimumContrastRatio") == 4.5 and c.js("[...liveTerms][0].term.options.theme.extendedAnsi.length") == 240, [opt("theme.foreground"), opt("minimumContrastRatio")])
    c.settings(term_background="", term_foreground="#ffcc00", term_cursor_colour="#ff0000", term_contrast="7")
    check("your own text and cursor colours, and the contrast you choose", [opt("theme.foreground"), opt("theme.cursor"), opt("minimumContrastRatio")] == ["#ffcc00", "#ff0000", 7])
    c.settings(**LOOK)
    check("put back, it is as it was", cols() == was and opt("theme.background") == "#0a0f1e", [cols(), was])

    # ── Links ──
    (where / "links.txt").write_text("web https://example.com/a?b=1.\nbare localhost:5173/cart here\nword www.example.com/docs too\nport localhost:99 version 1.2.3:4567\nspaced 'SHOTS/My Screen Shot.png' end\n".replace("SHOTS", str(where / "shots")))
    opened = lambda needle, offset, mods=0: (c.js("window.opened = []; window.inHub = null; window.hubBrowser = { open: (o) => { window.inHub = o.url; } }"), c.click(c.cell(A, needle, offset=offset), mods), c.js("window.opened[0] || window.inHub"))[2]
    typed(A, "clear; cat links.txt")
    waited(lambda: c.cell(A, "port localhost"), 8)
    check("a web link opens on a click, once", opened("web https", 8) == "https://example.com/a?b=1" and c.js("window.opened.length") == 1, c.js("window.opened"))
    check("localhost:5173 opens with no http:// in front", opened("bare localhost", 8) == "http://localhost:5173/cart", c.js("window.inHub"))
    check("and so does a www. address", opened("word www", 8) == "https://www.example.com/docs", c.js("window.opened"))
    check("a version number is no link", not opened("version 1.2.3", 10))
    tmux("send-keys", "-t", f"hub-{A}", "printf '\\033[?1000h\\033[?1006h'; clear; cat links.txt; sleep 4; printf '\\033[?1000l\\033[?1006l'; clear; cat links.txt", "Enter")
    time.sleep(1.2)
    check("while a program takes the mouse, a click still opens a link", opened("web https", 8) == "https://example.com/a?b=1")
    time.sleep(4)
    marks = lambda: c.js("document.querySelectorAll('.pane .term-mark').length")
    check("web links are underlined, files aren't", waited(lambda: marks() == 4, 5), marks())
    c.settings(term_link_marks="all"); check("or files too, on both rows of one that wraps", waited(lambda: marks() == 6, 5), c.js("[...document.querySelectorAll('.pane .term-mark')].map(m => m.style.cssText)"))
    c.settings(term_link_marks="hover"); check("or nothing until pointed at", waited(lambda: marks() == 0, 5), marks())
    c.settings(term_link_marks="links", term_link_click="mod")
    check("with ⌘ asked for, a bare click opens nothing", not opened("web https", 8))
    check("and a ⌘-click opens it", opened("web https", 8, META) == "https://example.com/a?b=1")
    c.settings(term_link_click="click")

    c.click(c.cell(A, "web https", offset=8)); c.js("window.opened = []")
    typed(A, "clear; sleep 0.5; cat links.txt"); time.sleep(1.6)
    at = c.cell(A, "web https", offset=8)
    for kind, held in (("mousePressed", 1), ("mouseReleased", 0)):
        c.call("Input.dispatchMouseEvent", type=kind, x=at["x"], y=at["y"], button="left", buttons=held, clickCount=1)
    time.sleep(0.4)
    check("a click opens a link once, though the screen was drawn again under a resting pointer", c.js("window.opened") == ["https://example.com/a?b=1"], c.js("window.opened"))

    # ── Pictures ──
    pics = lambda: c.js("""[...document.querySelectorAll('.pane .term-pic')].map(p => { const r = p.getBoundingClientRect(), i = p.querySelector('img'); return { name: p.title, w: Math.round(r.width), h: Math.round(r.height), drawn: i.complete && i.naturalWidth > 0 }; })""") or []
    covers = """(() => { const t = [...liveTerms][0].term, s = t.element.querySelector('.xterm-screen').getBoundingClientRect(), cw = s.width / t.cols, ch = s.height / t.rows, b = t.buffer.active;
      return [...document.querySelectorAll('.pane .term-pic')].some(p => { const r = p.getBoundingClientRect(); for (let y = Math.floor((r.top - s.top + 1) / ch); y <= Math.floor((r.bottom - s.top - 1) / ch); y++) { const n = b.getLine(b.viewportY + y).translateToString(true).length; if ((r.left - s.left) / cw < n - 0.1) return true; } return r.right > s.right + 1 || r.bottom > s.bottom + 1 || r.top < s.top - 1; }); })()"""
    typed(A, "clear; echo made shots/wide.png; echo and shots/tall.png; echo gone shots/none.png; echo far https://example.com/far.png; cat links.txt; printf '\\n\\n\\n\\n\\n\\n\\n\\n\\n\\n\\n\\n'")
    got = waited(lambda: (lambda p: p if len(p) == 3 and all(x["drawn"] for x in p) else None)(pics()), 10) or pics()
    check("the pictures named on screen are drawn, the one with spaces too", sorted(p["name"] for p in got) == ["My Screen Shot.png", "tall.png", "wide.png"], got)
    wide = next((p for p in got if p["name"] == "wide.png"), {"w": 0, "h": 1})
    check("in their own shape", 1.8 < wide["w"] / wide["h"] < 2.2 and wide["h"] > 60, wide)
    check("never over text, and inside the terminal", c.js(covers) is False)
    c.shot("pictures")
    c.settings(term_images="large")
    check("larger when asked", waited(lambda: max([p["h"] for p in pics()] or [0]) > wide["h"] * 1.3, 5), pics())
    c.settings(term_images="medium")
    at = c.js("(() => { const r = document.querySelector('.pane .term-pic').getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()")
    c.click(at)
    check("a click opens the picture full size", waited(lambda: c.js("!!document.querySelector('dialog.preview[open] img')"), 6))
    c.key("Escape", "Escape", 27)
    typed(A, "clear; head -c 4000 /dev/zero | tr '\\0' x; echo; echo shots/wide.png; head -c 9000 /dev/zero | tr '\\0' x")
    time.sleep(1.5)
    check("with no empty room it shrinks to its line, and still covers nothing", c.js(covers) is False and all(p["h"] <= 40 for p in pics()), pics())
    typed(A, "clear; echo empty")
    check("a picture goes with its text", waited(lambda: not pics(), 5), pics())
    c.settings(term_images="off")
    typed(A, "clear; echo made shots/wide.png")
    time.sleep(1.2)
    check("off: no picture", not pics(), pics())
    c.settings(term_images="medium")

    (where / "busy.txt").write_text("\n".join(f"{i:03d} src/app/file{i}.py https://example.com/{i} localhost:5173/{i} shots/none{i}.png and some words to fill the row" for i in range(60)) + "\n")
    typed(A, "clear; cat busy.txt"); time.sleep(1.5)
    spent = c.js("(() => { const t = [...liveTerms][0].term, n = [], p = termLinks(t, [...liveTerms][0].session.id); for (let k = 0; k < 10; k++) { const a = performance.now(); for (let y = 0; y < t.rows; y++) p.provideLinks(t.buffer.active.viewportY + y + 1, () => {}); n.push(performance.now() - a); } return n.sort((a, b) => a - b)[5]; })()")
    print(f"      reading a screen full of links takes {spent:.1f} ms")
    check("reading a screen full of links stays well inside a frame's work", spent < 25, spent)
    # ── Settings > Terminal ──
    c.js("location.hash = '#/settings/terminal'")
    check("the sample is drawn, with a link and a picture", waited(lambda: c.js("!!document.querySelector('.term-sample .term-pic') && !!document.querySelector('.term-sample .term-mark')"), 8))
    check("every terminal setting is on the page once", c.js("(() => { const on = [...document.querySelectorAll('.set-row')].map(r => r.dataset.setting), all = settingsData.schema.filter(i => i.section === 'terminal' && !i.hidden).map(i => i.name); return on.length === all.length && all.every(n => on.includes(n)); })()"))
    time.sleep(0.5); c.js("(() => { const d = document.querySelector('dialog.preview'); if (d) d.close(); })()"); time.sleep(0.4); c.shot("settings-terminal")
    c.js("(() => { const r = document.querySelector('#set-term_line_height'); r.value = 1.6; r.dispatchEvent(new Event('input')); })()")
    check("a slider shows in the sample before it is saved", c.js("termSample.term.options.lineHeight") == 1.6 and api("GET", "/api/settings")["values"]["term_line_height"] == 1.15)
    c.js("document.querySelector('#set-term_line_height').dispatchEvent(new Event('change'))")
    waited(lambda: api("GET", "/api/settings")["values"]["term_line_height"] == 1.6, 5)
    c.js("document.querySelector('[data-key=\"set-term_scheme:nord\"]').click()")
    check("a scheme is one click", waited(lambda: api("GET", "/api/settings")["values"]["term_scheme"] == "nord" and c.js("termSample.term.options.theme.background") == "#2e3440", 5))
    c.js("(() => { const i = document.querySelector('[data-key=\"set-term_font:own\"]'); i.value = 'No Such Font 9'; i.dispatchEvent(new Event('input')); })()")
    check("a font this device lacks says what shows instead", "JetBrains Mono shows" in (c.js("document.querySelector('.font-field [role=status]').textContent") or ""))
    c.js("(() => { const i = document.querySelector('[data-key=\"set-term_font:own\"]'); i.value = ''; i.dispatchEvent(new Event('input')); })()")
    c.shot("settings-nord")
    c.js("document.querySelector('[data-setting=term_scheme]').scrollIntoView({ block: 'center' })"); time.sleep(0.4); c.shot("settings-colours")
    c.js("document.querySelector('[data-setting=term_images]').scrollIntoView({ block: 'center' })"); time.sleep(0.4); c.shot("settings-links")
    c.js("document.querySelector('[data-key=term-undo]').click()")
    check("Undo puts back the look from before", waited(lambda: (lambda v: v["term_scheme"] == "hub" and v["term_line_height"] == 1.15)(api("GET", "/api/settings")["values"]), 5))
    api("PUT", "/api/settings", {"term_scheme": "gruvbox", "term_font_size": 18}); c.js("loadSettings()"); time.sleep(0.8)
    c.js("document.querySelector('[data-key=term-reset]').click()")
    check("and Back to the hub's look clears it all", waited(lambda: (lambda v: v["term_scheme"] == "hub" and v["term_font_size"] == 13)(api("GET", "/api/settings")["values"]), 5))
    phone(c); time.sleep(1.2)
    check("on a phone nothing runs off the side", c.js("document.documentElement.scrollWidth <= innerWidth && [...document.querySelectorAll('.set-body *')].every(e => e.closest('.term') || e.getBoundingClientRect().right <= innerWidth + 1)"))
    check("and the sample keeps to its box, whole from its first line", c.js("(() => { const b = document.querySelector('.term-sample').getBoundingClientRect(), t = document.querySelector('.term-sample .term').getBoundingClientRect(); return t.right <= b.right + 1 && termSample.term.buffer.active.getLine(0).translateToString(true).startsWith('~/shop'); })()"))
    c.shot("settings-phone")
    c.js("location.hash = '#/settings/appearance'"); time.sleep(0.8)
    check("leaving lets the sample go", c.js("termSample === null"))
    check("no script errors", not c.errors, c.errors[:5])
except Exception as error:
    check("the run went to its end", False, repr(error))
    raise
finally:
    try:
        chrome.terminate()
        chrome.wait()
        shutil.rmtree(profile, ignore_errors=True)
        api("PUT", "/api/settings", {name: before.get(name, value) for name, value in LOOK.items()})
        if A:
            api("POST", f"/api/sessions/{A}/dismiss", {})
    finally:
        left = remove_project(NAME)
        check("the throwaway project is gone", not left, left)
print(f"--- failures: {failures}")
sys.exit(1 if failures else 0)
