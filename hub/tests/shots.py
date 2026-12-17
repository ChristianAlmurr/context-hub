#!/usr/bin/env python3
"""Screenshots of a hub's real pages, for looking at: each address at five widths, in both themes.

  HUB_CDP_PORT=9342 /usr/bin/python3 tests/shots.py <origin> <folder> <name>=<hash> [<name>=<hash> ...]
      [--login you@example.com | --key <key>] [--js '<script run before each shot>'] [--widths 1440,390] [--wait 1.5]

It opens <origin>/<hash> in headless Chrome and saves <folder>/<name>-<width>-<dark|light>.png for 1440, 1024 and 900
(a desk), 390 and 320 (a phone: touch, 2x). The theme is set the way the page's own setting does it, on the page only:
nothing is saved to the hub. It changes nothing in the hub it looks at and starts no session. Point it at a second
instance; a page of the installed hub shows your own projects.
"""
import base64, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("HUB_CDP_PORT", "9347"))
WIDTHS = [1440, 1024, 900, 390, 320]
HEIGHT = {1440: 900, 1024: 768, 900: 800, 390: 844, 320: 640}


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
        self.buffer, self.n = data.split(b"\r\n\r\n", 1)[1], 0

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

    def js(self, expression):
        return self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True).get("result", {}).get("value")


def main():
    args = sys.argv[1:]
    opt = {"--login": "", "--key": "", "--js": "", "--widths": "", "--wait": "1.5"}
    rest = []
    while args:
        a = args.pop(0)
        if a in opt:
            opt[a] = args.pop(0)
        else:
            rest.append(a)
    if len(rest) < 3:
        raise SystemExit(__doc__)
    origin, out, pages = rest[0].rstrip("/"), Path(rest[1]), [p.split("=", 1) for p in rest[2:]]
    out.mkdir(parents=True, exist_ok=True)
    widths = [int(w) for w in opt["--widths"].split(",")] if opt["--widths"] else WIDTHS
    profile = tempfile.mkdtemp(prefix="hub-shots-")
    chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                target = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=2)) if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.25)
        else:
            raise SystemExit("Chrome didn't start.")
        c = CDP(target["webSocketDebuggerUrl"])
        c.call("Page.enable"); c.call("Runtime.enable"); c.call("Network.enable")
        if opt["--login"]:
            c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": opt["--login"]})
        first = origin + ("/?key=" + opt["--key"] if opt["--key"] else "/")
        c.call("Page.navigate", url=first)
        time.sleep(2.5)
        for name, route in pages:
            for width in widths:
                phone = width < 600
                c.call("Emulation.setDeviceMetricsOverride", width=width, height=HEIGHT.get(width, 900), deviceScaleFactor=2 if phone else 1, mobile=phone)
                c.call("Emulation.setTouchEmulationEnabled", enabled=phone)
                c.call("Page.navigate", url=f"{origin}/")
                time.sleep(1.5)
                c.js(f"location.hash = {json.dumps(route)}")  # a page that loads at one size keeps that size's layout
                time.sleep(float(opt["--wait"]))
                for theme in ("dark", "light"):
                    c.js(f"document.documentElement.dataset.theme = '{theme}'" if theme == "light" else "delete document.documentElement.dataset.theme")
                    if opt["--js"]:
                        c.js(opt["--js"])
                    time.sleep(0.4)
                    path = out / f"{name}-{width}-{theme}.png"
                    path.write_bytes(base64.b64decode(c.call("Page.captureScreenshot", format="png")["data"]))
                    wide = c.js("document.documentElement.scrollWidth > document.documentElement.clientWidth + 1")
                    print(f"{path}{'  SCROLLS SIDEWAYS' if wide else ''}", flush=True)
    finally:
        chrome.terminate()
        try:
            chrome.wait(timeout=5)
        except subprocess.TimeoutExpired:
            chrome.kill()
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main()
