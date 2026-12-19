#!/usr/bin/env python3
"""Offline checks of paired devices (hub_access.py, and its gate in server.py): pairing at the Mac and from a paired
browser, the cookie, every refusal, what stays open, the signal of a request nobody finished, the undo of a removal,
files changed outside the hub, a restart, and that a code from the Mac is in no answer, log or file of the hub's.

A real server on a throwaway second instance (port 8766 or --port; its preview listener, the next port, stays off but
for one part that turns it on to check a dev server never sees the device cookie), and the same module in process
with a clock of its own for what takes minutes (a code running out, ten minutes of starts, an undo's ten seconds).
The Mac's dialog is never shown: HUB_PAIR_SHOW names a stand-in that writes what it was given to a file in the
throwaway folder. No Claude, no network, no cost; a made-up git identity.

  /usr/bin/python3 tests/access_check.py [--port 8766]      (from hub/; everything it writes is in a temporary folder)
"""
import base64, http.client, http.server, importlib, json, os, re, shutil, signal, socket, struct, subprocess, sys, tempfile, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUB = HERE.parent
ARGV = sys.argv[1:]
ROOT = Path(os.path.realpath(tempfile.mkdtemp(prefix="access-check-")))
HOME, STATE, CONFIG, JOBS = ROOT / "home", ROOT / "state", ROOT / "config.json", ROOT / "jobs"
KIT = HUB.parent / "agent-memory-kit"
PORT = int(ARGV[ARGV.index("--port") + 1]) if "--port" in ARGV else 8766
PREVIEW = PORT + 1
ORIGIN = f"http://127.0.0.1:{PORT}"
TMUX_SOCKET = f"agent-hub-access-check-{PORT}"
LOGIN = "you@example.com"
for folder in (HOME / ".local" / "bin", STATE, JOBS):
    folder.mkdir(parents=True, exist_ok=True)
CONFIG.write_text(json.dumps({"login": LOGIN, "origin": ORIGIN, "updates": False, "settings": {"feature_browser": False, "feature_preview": False}}))
subprocess.run(["git", "config", "--global", "user.name", "Made Up"], env={"HOME": str(HOME), "PATH": "/usr/bin:/bin"}, check=True)
subprocess.run(["git", "config", "--global", "user.email", "made-up@example.com"], env={"HOME": str(HOME), "PATH": "/usr/bin:/bin"}, check=True)

# The stand-in for the Mac's dialog: `show <file>` keeps what it was shown, `close` notes the close. MODE says how the
# person answers: "" (Done at once), "notme", "fail" (no screen), "wait" (the dialog stays up until closed).
SHOWN, MODE, CLOSED = ROOT / "shown.jsonl", ROOT / "mode", ROOT / "closed.log"
STANDIN = HOME / ".local" / "bin" / "pair-show"
STANDIN.write_text(f"""#!/usr/bin/python3
import json, sys, time
from pathlib import Path
if sys.argv[1] == "close":
    with open({str(CLOSED)!r}, "a") as f:
        f.write("close\\n")
    sys.exit(0)
words = json.loads(Path(sys.argv[2]).read_text())
with open({str(SHOWN)!r}, "a") as f:
    f.write(json.dumps(words) + "\\n")
mode = Path({str(MODE)!r}).read_text().strip() if Path({str(MODE)!r}).exists() else ""
if mode == "fail":
    sys.exit(1)
if mode == "notme":
    time.sleep(0.2)
    print("button returned:Not me, gave up:false")
    sys.exit(0)
if mode == "wait":
    time.sleep(300)
""")
STANDIN.chmod(0o755)
ENV = {"HOME": str(HOME), "PATH": f"{HOME}/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin", "HUB_PORT": str(PORT), "HUB_PREVIEW_PORT": str(PREVIEW), "HUB_STATE": str(STATE),
       "HUB_TMUX": TMUX_SOCKET, "HUB_CONFIG": str(CONFIG), "HUB_KIT": str(KIT), "HUB_JOBS": str(JOBS), "AGENT_KIT_NO_SCHEDULE": "1",
       "AGENT_MEMORY_LAUNCHCTL": "none", "HUB_PAIR_SHOW": str(STANDIN), "LANG": "en_US.UTF-8", "TMPDIR": os.environ.get("TMPDIR", "/tmp")}

fails = 0
SEEN_BODIES = []   # every answer's headers and body, to look for a code from the Mac in any of them
GIVEN = set()      # codes a paired browser was given to show (those are meant to be in an answer)


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:700]}]"), flush=True)
    fails += 0 if ok else 1
    return ok


def call(method, path, body=None, cookie="", ua="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
         origin=ORIGIN, raw=None, kind="application/json"):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    headers = {"Host": f"127.0.0.1:{PORT}", "Tailscale-User-Login": LOGIN, "User-Agent": ua}
    if cookie:
        headers["Cookie"] = cookie
    data = None
    if method != "GET":
        headers["Origin"] = origin
        if raw is not None:
            headers["Content-Type"], data = kind, raw
        elif method in ("POST", "PUT"):
            headers["Content-Type"], data = "application/json", json.dumps(body or {})
    try:
        c.request(method, path, data, headers)
        a = c.getresponse()
        text = a.read()
        got = a.getheaders()
        SEEN_BODIES.append(json.dumps(got) + text.decode("utf-8", "replace"))
        try:
            parsed = json.loads(text or b"null")
        except ValueError:
            parsed = text.decode("utf-8", "replace")
        return a.status, parsed, dict((k.lower(), v) for k, v in got)
    except OSError as error:
        return 0, str(error), {}
    finally:
        c.close()


def listener(method, path, cookie=""):
    """The preview listener (the hub's port + 1), as a browser on this Mac reaches it: answers (status, bytes, header pairs)."""
    c = http.client.HTTPConnection("127.0.0.1", PREVIEW, timeout=10)
    headers = {"Host": f"127.0.0.1:{PREVIEW}", "Sec-Fetch-Site": "none", "Sec-Fetch-Mode": "navigate"}
    if cookie:
        headers["Cookie"] = cookie
    try:
        c.request(method, path, None, headers)
        a = c.getresponse()
        return a.status, a.read(), a.getheaders()
    except OSError as error:
        return 0, str(error).encode(), []
    finally:
        c.close()


class Term:
    """The terminal's WebSocket, as the page opens it: /ws/term/<sid>, with the login, the hub's Origin and a cookie or none."""

    def __init__(self, sid, cookie="", cols=50, rows=10):
        self.s = socket.create_connection(("127.0.0.1", PORT), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        extra = f"Cookie: {cookie}\r\n" if cookie else ""
        self.s.sendall((f"GET /ws/term/{sid}?cols={cols}&rows={rows} HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nTailscale-User-Login: {LOGIN}\r\nOrigin: {ORIGIN}\r\n"
                        f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n{extra}\r\n").encode())
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = self.s.recv(4096)
            if not chunk:
                break
            data += chunk
        head, _, self.buf = data.partition(b"\r\n\r\n")
        self.status = head.split(b"\r\n")[0].decode()
        self.out, self.texts = b"", []

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(65536)
            if not chunk:
                raise ConnectionError
            self.buf += chunk
        got, self.buf = self.buf[:n], self.buf[n:]
        return got

    def pump(self, until, seconds=5):
        """Reads frames until until(self) is true or the time is up."""
        end = time.time() + seconds
        while time.time() < end and not until(self):
            self.s.settimeout(max(0.05, end - time.time()))
            try:
                a, b = self._read(2)
                size = b & 0x7F
                if size == 126:
                    size = struct.unpack(">H", self._read(2))[0]
                elif size == 127:
                    size = struct.unpack(">Q", self._read(8))[0]
                body = self._read(size)
            except (socket.timeout, ConnectionError):
                break
            if a & 0x0F == 2:
                self.out += body
            elif a & 0x0F == 1:
                self.texts.append(body.decode())
        return until(self)

    def send(self, message):
        payload, mask = json.dumps(message).encode(), os.urandom(4)
        self.s.sendall(bytes([0x81, 0x80 | len(payload)]) + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(payload)))

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


def tmux(*args):
    return subprocess.run([shutil.which("tmux") or "/opt/homebrew/bin/tmux", "-L", TMUX_SOCKET, *args], capture_output=True, text=True, env={**os.environ, "TMUX": ""})


def cookie_of(headers):
    line = headers.get("set-cookie", "")
    m = re.match(r"hub_device=([^;]+)", line)
    return (f"hub_device={m[1]}" if m else ""), line


def shown():
    return [json.loads(l) for l in SHOWN.read_text().splitlines()] if SHOWN.exists() else []


def last_code():
    s = shown()
    return s[-1]["code"].replace(" ", "") if s else ""


def mode(word):
    MODE.write_text(word)


def wait(test, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        got = test()
        if got:
            return got
        time.sleep(0.1)
    return None


def serve():
    log = open(ROOT / "server.log", "a")
    return subprocess.Popen(["/usr/bin/python3", str(HUB / "server.py")], cwd=HUB, env=ENV, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)


def stop(proc):
    proc.send_signal(signal.SIGTERM)
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def unpaired(answer):
    return answer[0] == 403 and isinstance(answer[1], dict) and answer[1].get("unpaired") is True and answer[1].get("error") == "This browser isn't paired"


for taken in (PORT, PREVIEW):
    if subprocess.run(["lsof", "-ti", f"tcp:{taken}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.strip():
        raise SystemExit(f"Port {taken} is taken: stop what holds it, or give another with --port.")

# An orchestrator session's folder, so the hooks' question (GET /api/orch/<sid>/person?token=) can be asked for real.
SID = "acce5501"
(STATE / "orch" / SID).mkdir(parents=True)
(STATE / "orch" / SID / "meta.json").write_text(json.dumps({"config": str(CONFIG), "project": "tidepool", "started": time.time()}))

# A sample of every family of write route: a refusal comes before the route is looked at, so each is refused the same
# way whether or not the thing it names exists; with the cookie, none of them is refused for being unpaired.
WRITES = [("plan approve", "POST", f"/api/orch/{SID}/plan", {"action": "approve", "version": 1}),
          ("gate answer", "POST", f"/api/orch/{SID}/gates/g1", {"choice": "Go on"}),
          ("stop everything", "POST", f"/api/orch/{SID}/stop", {}),
          ("learn yes", "POST", "/api/learn/tidepool/1/yes", {"scope": "project", "stamp": 1}),
          ("templates yes", "POST", "/api/templates/proposals/tidepool/t1/yes", {}),
          ("a template made", "POST", "/api/templates", {"name": "x"}),
          ("settings", "PUT", "/api/settings", {"theme": "light"}),
          ("roles", "POST", "/api/roles", {"role": {"id": "made-up"}}),
          ("sessions start", "POST", "/api/sessions", {"project": "tidepool", "tasks": ["x"]}),
          ("sessions close", "POST", "/api/sessions/abcd1234/close", {}),
          ("a message to a session", "POST", "/api/sessions/abcd1234/answer", {"text": "yes"}),
          ("prs send", "POST", "/api/prs/github.com/saltmarsh/tidepool/141/send", {"text": "x"}),
          ("prs follow", "POST", "/api/prs", {"url": "https://github.com/saltmarsh/tidepool/pull/5"}),
          ("ORG.md save", "POST", "/api/p/tidepool/file", {"path": "ORG.md", "text": "x"}),
          ("a dream approved", "POST", "/api/p/tidepool/dream/approve", {}),
          ("the Dream Catcher run", "POST", "/api/catcher/run", {}),
          ("update apply", "POST", "/api/update/apply", {}),
          ("a scratch shell", "POST", "/api/terminal/scratch", {}),
          ("a made-up method", "PATCH", "/api/settings", {})]
# Checked for their refusal only: let through, these would act (an update, a Claude run, a session, a shell).
ACTS = {"update apply", "the Dream Catcher run", "sessions start", "a scratch shell"}
SAFE = [w for w in WRITES if w[0] not in ACTS]

server = serve()
try:
    if not check("a real server starts on the throwaway instance", bool(wait(lambda: call("GET", "/api/state")[0] == 200, 25)), (ROOT / "server.log").read_text()[-600:]):
        raise SystemExit(1)

    # ── 1. nothing paired, switch off: as before, no trace ──
    s, a, _ = call("GET", "/api/access")
    check("GET /api/access with nothing paired: off, not paired, no devices, no attempts", s == 200 and a["on"] is False and a["paired"] is False and a["devices"] == [] and a["attempts"] == [], a)
    s, st, _ = call("GET", "/api/state")
    check("/api/state carries access: null (no trace)", s == 200 and "access" in st and st["access"] is None, st.get("access"))
    refused = [label for label, m, path, body in SAFE if unpaired(call(m, path, body))]
    check("switch off, nothing paired: no write route refuses for want of a device", not refused, refused)
    check("…and nothing was written under <state>/access", not (STATE / "access").exists(), list((STATE / "access").iterdir()) if (STATE / "access").exists() else "")
    s, a, _ = call("PUT", "/api/settings", {"access_paired_only": True})
    check("the switch can't be turned on with no device paired, saying why", s == 409 and "Pair this browser first" in a.get("error", ""), (s, a))
    s, a, _ = call("GET", "/api/settings")
    check("GET /api/settings says this browser's own: paired_devices {on: false, paired: false, any: false}, and the switch is in values",
          a.get("paired_devices") == {"on": False, "paired": False, "any": False} and a["values"].get("access_paired_only") is False, a.get("paired_devices"))
    check("the switch's schema row is hidden (Settings › Access draws it) and names the spec's words",
          any(i["name"] == "access_paired_only" and i.get("hidden") and i["label"] == "Changes only from paired devices" for i in a["schema"]))
    check("config.json never holds the switch", "access_paired_only" not in CONFIG.read_text())

    # ── 2. pairing at the Mac: the code on the Mac's screen only, two wrong tries, then right ──
    mode("")
    s, a, _ = call("POST", "/api/access/pair/start", {})
    pairing = a.get("pairing", "") if isinstance(a, dict) else ""
    code = last_code()
    check("pair/start: 200, a pairing id and the time it works until, never the code", s == 200 and pairing and a.get("until") and "code" not in a and code and code not in json.dumps(a), (s, a))
    words = shown()[-1] if shown() else {}
    check("the stand-in was shown the spec's words: title, the code as 418 207, the browser's name quoted as a claim, Not me",
          words.get("title") == "Context Hub pairing code" and re.fullmatch(r"\d{3} \d{3}", words.get("code", "")) and "“Safari on Mac” asked for it at" in words.get("sentence", "")
          and "never into a session, a terminal or a chat" in words.get("sentence", "") and words.get("small", "").startswith("If you didn't just ask to pair, press Not me. It works until")
          and words.get("buttons") == ["Not me", "Done"], words)
    wrong1 = f"{(int(code) + 1) % 1000000:06d}"
    s, a, _ = call("POST", "/api/access/pair/finish", {"pairing": pairing, "code": wrong1})
    check("a wrong code: refused, 2 tries left", s == 409 and a.get("wrong") and a.get("left") == 2 and a["error"] == "That isn't the code. 2 tries left.", (s, a))
    s, a, _ = call("POST", "/api/access/pair/finish", {"pairing": pairing, "code": wrong1})
    check("…another: 1 try left", s == 409 and a.get("left") == 1 and a["error"] == "That isn't the code. 1 try left.", (s, a))
    closed_before = CLOSED.read_text().count("close") if CLOSED.exists() else 0
    s, a, h = call("POST", "/api/access/pair/finish", {"pairing": pairing, "code": f"{code[:3]} {code[3:]}", "name": "Desk Safari"})
    c1, line = cookie_of(h)
    check("the right code (typed as 418 207): paired, the switch on by itself, first", s == 200 and a.get("ok") and a.get("on") is True and a.get("first") is True and a["device"]["name"] == "Desk Safari", (s, a))
    check("the cookie: hub_device=<id>.<secret>, HttpOnly, SameSite=Strict, Path=/, a year, not Secure over http",
          bool(re.match(r"hub_device=[0-9a-f]{16}\.[A-Za-z0-9_-]{43}; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000$", line)), line)
    check("the Mac's dialog was closed when the code was used", wait(lambda: (CLOSED.read_text().count("close") if CLOSED.exists() else 0) > closed_before, 3))
    s, a, _ = call("GET", "/api/access", cookie=c1)
    check("a pairing after wrong tries leaves no signal", s == 200 and a["attempts"] == [] and a["paired"] is True and len(a["devices"]) == 1 and a["devices"][0]["this"], a)
    s, a, _ = call("POST", "/api/access/pair/finish", {"pairing": pairing, "code": code})
    check("the same code again (replay): refused, used already", s == 409 and a.get("used"), (s, a))

    # ── 3. the switch on: every write family refused without the cookie, allowed with it; GETs and exempt routes open ──
    no = [label for label, m, path, body in WRITES if not unpaired(call(m, path, body))]
    check("switch on: a write with the right login and Origin but no cookie is refused, on every family sampled", not no, no)
    s, a, _ = call("POST", "/api/sessions/abcd1234/upload?name=x.txt", raw=b"hello", kind="application/octet-stream")
    check("…an upload too (refused before its bytes are read)", s == 403 and a.get("unpaired"), (s, a))
    yes = [label for label, m, path, body in SAFE if unpaired(call(m, path, body, cookie=c1))]
    check("…and with the paired cookie, none of them is refused for want of a device", not yes, yes)
    check("GETs stay open without a cookie: /api/state, /api/settings, /api/access, /api/roles",
          all(call("GET", p)[0] == 200 for p in ("/api/state", "/api/settings", "/api/access")) and call("GET", "/api/roles")[0] in (200, 404))
    s, a, _ = call("GET", "/api/settings")
    check("GET /api/settings without a cookie: on, not paired, any", a.get("paired_devices") == {"on": True, "paired": False, "any": True}, a.get("paired_devices"))
    s, a, _ = call("GET", "/api/settings", cookie=c1)
    check("…with it: on, paired", a.get("paired_devices") == {"on": True, "paired": True, "any": True}, a.get("paired_devices"))
    book = [p for p in ("/api/reads", "/api/settings/seen", "/api/settings/tour", "/api/terminal/test") if unpaired(call("POST", p, {}))]
    check("the page's own bookkeeping isn't refused (read marks, seen notes, trying a pattern)", not book, book)
    call("GET", f"/api/orch/{SID}")  # the hub makes its record (and the session's token)
    ledger = json.loads((STATE / "orch-ledger" / f"{SID}.json").read_text())
    token = ledger["body"]["token"]
    hook = subprocess.run(["/usr/bin/python3", "-c", f"""
import json, sys
sys.path.insert(0, {str(HUB)!r})
import hub_orch
o = hub_orch.find({str(STATE)!r}, {SID!r})
src, person, why = hub_orch.ask_hub(o, timeout=5, patience=0)
print(json.dumps([src, why]))
"""], env={**ENV, "HUB_ORCH_SERVER": f"tcp:127.0.0.1:{PORT}", "HUB_ORCH_TOKEN": token}, capture_output=True, text=True)
    got = json.loads(hook.stdout.strip() or "[null, null]")
    check("the hooks' own token route (GET /api/orch/<sid>/person?token=&nonce=) still works with no cookie: the proven answer", got[0] == "hub", (got, hook.stderr[-400:]))
    s, a, _ = call("POST", "/api/access/pair/start", {}, origin="http://evil.example")
    check("the pairing routes still refuse a wrong Origin", s == 403 and a.get("error") == "Wrong origin.", (s, a))
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("POST", "/api/access/pair/start", "{}", {"Host": f"127.0.0.1:{PORT}", "Origin": ORIGIN, "Content-Type": "application/json"})
    r = c.getresponse(); r.read(); c.close()
    check("…and a request without the login", r.status == 403)

    # ── 4. a second device, from the paired browser; the cookie's tampering ──
    s, a, _ = call("POST", "/api/access/pair/code", {})
    check("pair/code without the cookie: refused (unpaired)", s == 403 and a.get("unpaired"), (s, a))
    s, a, _ = call("POST", "/api/access/pair/code", {}, cookie=c1)
    give, gcode = a.get("give"), a.get("code", "")
    GIVEN.add(gcode)
    check("pair/code from the paired browser: a 6-digit code to show there, and when it ends", s == 200 and re.fullmatch(r"\d{6}", gcode) and a.get("until"), (s, a))
    phone = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
    s, a, _ = call("POST", "/api/access/pair/finish", {"code": f"{(int(gcode) + 7) % 1000000:06d}"}, ua=phone)
    check("the other device with a wrong code: refused", s == 409 and a.get("wrong"), (s, a))
    s, a, h = call("POST", "/api/access/pair/finish", {"code": gcode, "name": ""}, ua=phone)
    c2, _ = cookie_of(h)
    check("…with the right one: paired, named from its browser (Safari on iPhone); the switch stays as it was", s == 200 and a["device"]["name"] == "Safari on iPhone" and a["first"] is False and c2, (s, a))
    s, a, _ = call("GET", f"/api/access/give/poll/{give}", cookie=c1)
    check("the giver's poll learns it was used, and by whom", a.get("state") == "paired" and a.get("name") == "Safari on iPhone", a)
    s, a, _ = call("POST", "/api/access/pair/finish", {"code": gcode}, ua=phone)
    check("that code again: refused", s == 409, (s, a))
    id1, sec1 = c1.split("=", 1)[1].split(".")
    id2, sec2 = c2.split("=", 1)[1].split(".")
    tampered = f"hub_device={id1}.{sec1[:-1]}{'A' if sec1[-1] != 'A' else 'B'}"
    check("a tampered secret: refused", unpaired(call("POST", "/api/groups", {}, cookie=tampered)))
    check("another device's id with this browser's secret: refused", unpaired(call("POST", "/api/groups", {}, cookie=f"hub_device={id2}.{sec1}")))
    check("a cookie of the wrong shape: refused", unpaired(call("POST", "/api/groups", {}, cookie="hub_device=nonsense")))
    s, a, _ = call("POST", f"/api/access/devices/{id2}", {"name": "  Sam's   phone‮  "}, cookie=c1)
    check("rename: spaces folded, invisible marks dropped", s == 200 and any(d["name"] == "Sam's phone" for d in a["devices"]), (s, a))
    s, a, _ = call("POST", f"/api/access/devices/{id2}", {"name": "x" * 90}, cookie=c1)
    check("…a name is 40 characters at most", any(len(d["name"]) == 40 for d in a["devices"]), [d["name"] for d in a.get("devices", [])])
    s, a, _ = call("POST", f"/api/access/devices/{id2}", {"name": "Desk Safari"}, cookie=c1)
    check("…a name that is taken gets a number", any(d["name"] == "Desk Safari 2" for d in a["devices"]), [d["name"] for d in a.get("devices", [])])
    s, a, _ = call("POST", f"/api/access/devices/{id2}", {"name": ""}, cookie=c1)
    check("…an empty name puts the default back", any(d["name"] == "Safari on iPhone" for d in a["devices"]), [d["name"] for d in a.get("devices", [])])

    # ── 5. remove, undo, the last one ──
    s, a, _ = call("DELETE", f"/api/access/devices/{id2}")
    check("remove without a cookie: refused", unpaired((s, a)))
    s, a, _ = call("DELETE", f"/api/access/devices/{id2}", cookie=c1)
    undo = a.get("undo")
    check("remove another device: gone, an undo token", s == 200 and undo and [d["id"] for d in a["devices"]] == [id1] and a["removed"] == ["Safari on iPhone"], (s, a))
    check("a cookie for a removed device: refused", unpaired(call("POST", "/api/groups", {}, cookie=c2)))
    s, a, _ = call("POST", f"/api/access/devices/{id2}/undo", {"token": undo}, cookie=c2)
    check("undo (accepted from the removed browser itself): the device is back exactly, its cookie works again", s == 200 and a.get("paired") is True and sorted(d["id"] for d in a["devices"]) == sorted([id1, id2])
          and not unpaired(call("POST", "/api/groups", {}, cookie=c2)), (s, a))
    s, a, _ = call("POST", f"/api/access/devices/{id2}/undo", {"token": undo})
    check("…an undo token works once", s == 409 and a.get("late"), (s, a))
    s, a, _ = call("POST", "/api/access/devices/others/remove", {}, cookie=c2)
    check("remove all others: only this one is left, with an undo", s == 200 and [d["id"] for d in a["devices"]] == [id2] and a.get("undo"), (s, a))
    call("POST", f"/api/access/devices/x/undo", {"token": a.get("undo")})
    s, a, _ = call("DELETE", f"/api/access/devices/{id2}", cookie=c2)
    s, a, _ = call("DELETE", f"/api/access/devices/{id1}", cookie=c1)
    undo = a.get("undo")
    check("removing the last device turns the switch off, and says so", s == 200 and a.get("off") is True and a["on"] is False and a["devices"] == [] and a.get("this") is True, (s, a))
    refused = [label for label, m, path, body in SAFE if unpaired(call(m, path, body))]
    check("…with nothing paired and the switch off, everything is as before: no cookie needed", not refused, refused)
    s, a, _ = call("POST", f"/api/access/devices/{id1}/undo", {"token": undo}, cookie=c1)
    check("undo of the last one puts the device and the switch back", s == 200 and a["on"] is True and a["paired"] is True and len(a["devices"]) == 1, (s, a))
    s, a, _ = call("POST", f"/api/access/devices/{id1}/undo", {"token": "made-up-token"}, cookie=c1)
    check("a made-up undo token: refused", s == 409, (s, a))

    # ── 6. the switch off with a device paired: no cookie needed, but the access routes and the switch are a paired browser's ──
    s, a, _ = call("PUT", "/api/settings", {"access_paired_only": False})
    check("turning the switch off from an unpaired browser: refused", unpaired((s, a)))
    s, a, _ = call("PUT", "/api/settings", {"access_paired_only": False}, cookie=c1)
    check("…from the paired one: off, and the answer says so", s == 200 and a["values"]["access_paired_only"] is False and a["paired_devices"] == {"on": False, "paired": True, "any": True}, (s, a.get("paired_devices") if isinstance(a, dict) else a))
    refused = [label for label, m, path, body in SAFE if label != "settings" and unpaired(call(m, path, body))]
    check("switch off: everything as before, no cookie needed", not refused, refused)
    check("…but turning it on again needs the paired browser", unpaired(call("PUT", "/api/settings", {"access_paired_only": True})))
    check("…and so do pairing another device, renaming and removing", unpaired(call("POST", "/api/access/pair/code", {})) and unpaired(call("POST", f"/api/access/devices/{id1}", {"name": "x"}))
          and unpaired(call("DELETE", f"/api/access/devices/{id1}")) and unpaired(call("POST", "/api/access/attempts/seen", {})))
    s, a, _ = call("PUT", "/api/settings", {"access_paired_only": True}, cookie=c1)
    check("the paired browser turns it on again", s == 200 and a["values"]["access_paired_only"] is True, s)

    # ── 7. the signal: Not me, cancelled, the dialog that can't be shown, one dialog at a time, three wrong ──
    mode("notme")
    s, a, _ = call("POST", "/api/access/pair/start", {}, ua=phone)
    p2 = a.get("pairing")
    check("Not me at the Mac: the page's poll learns it was refused", s == 200 and wait(lambda: call("GET", f"/api/access/pair/poll/{p2}")[1].get("state") == "not-me", 5), (s, a))
    s, a, _ = call("POST", "/api/access/pair/finish", {"pairing": p2, "code": last_code()})
    check("…and its code is dead: refused at the Mac", s == 409 and a.get("refused") and a["error"] == "The request was refused at the Mac. Nothing was paired.", (s, a))
    mode("fail")
    s, a, _ = call("POST", "/api/access/pair/start", {})
    check("the Mac can't show the dialog: 503, nodialog, the spec's sentence", s == 503 and a.get("nodialog") and a["error"].startswith("The Mac couldn't show the code"), (s, a))
    mode("wait")
    s, a, _ = call("POST", "/api/access/pair/start", {})
    p3 = a.get("pairing")
    s2, a2, _ = call("POST", "/api/access/pair/start", {})
    check("one dialog at a time: a second request while one shows is told so (409)", s == 200 and s2 == 409 and a2.get("busy") and a2["error"] == "The Mac is already showing a code for another request. Try again in a moment.", (s2, a2))
    closes = CLOSED.read_text().count("close")
    s, a, _ = call("POST", "/api/access/pair/cancel", {"pairing": p3})
    check("Cancel in the page withdraws the code and closes the Mac's dialog", s == 200 and wait(lambda: CLOSED.read_text().count("close") > closes, 3) and call("GET", f"/api/access/pair/poll/{p3}")[1].get("state") == "cancelled")
    mode("")
    s, a, _ = call("POST", "/api/access/pair/start", {})
    p4 = a.get("pairing")
    bad = f"{(int(last_code()) + 3) % 1000000:06d}"
    for _ in range(2):
        call("POST", "/api/access/pair/finish", {"pairing": p4, "code": bad})
    s, a, _ = call("POST", "/api/access/pair/finish", {"pairing": p4, "code": bad})
    check("three wrong codes: the code is cancelled, with when a new one may be asked for", s == 409 and a.get("cancelled") and a.get("again_at") and a["error"].startswith("Three wrong codes, so that code is cancelled. You can ask for a new code at"), (s, a))
    s, a, _ = call("POST", "/api/access/pair/finish", {"pairing": p4, "code": last_code()})
    check("…even the right code doesn't work after that", s == 409, (s, a))
    s, a, _ = call("POST", "/api/access/pair/start", {})
    check("…and for a minute no new code: 429 with a plain sentence", s == 429 and a.get("again_at") and a["error"].startswith("Three wrong codes"), (s, a))
    s, a, _ = call("GET", "/api/access", cookie=c1)
    hows = [x["how"] for x in a["attempts"]]
    check("the signal lists each request that didn't end in a pairing: three wrong, cancelled, Not me (not the one the Mac couldn't show)",
          hows[:3] == ["three-wrong", "cancelled", "not-me"] and "paired" not in hows and all(x["unseen"] for x in a["attempts"]), hows)
    check("…with the browser's own short name, never a code", a["attempts"][2]["claim"] == "Safari on iPhone" and not any(w["code"].replace(" ", "") in json.dumps({k: v for k, v in x.items() if k != "at"}) for x in a["attempts"] for w in shown()), a["attempts"][:3])
    s, st, _ = call("GET", "/api/state")
    check("/api/state carries Home's one row: how many unseen, since when, the newest", st.get("access") and st["access"]["unseen"] == 3 and st["access"]["last"]["how"] == "three-wrong", st.get("access"))
    s, a, _ = call("POST", "/api/access/attempts/seen", {}, cookie=c1)
    s, st, _ = call("GET", "/api/state")
    check("seen (That was me, or the section opened): Home's row goes", st.get("access") is None and not any(x["unseen"] for x in call("GET", "/api/access")[1]["attempts"]), st.get("access"))
    s, a, _ = call("GET", "/api/access", cookie=c1)
    check("after three requests in a row that went nowhere, the wait is in GET /api/access (waits_until, ten minutes on)", a.get("waits_until") and a["waits_until"] > time.time() + 500, a.get("waits_until"))
    s, a, _ = call("POST", "/api/access/pair/code", {}, cookie=c1)
    GIVEN.add(a.get("code", ""))
    s, a, h = call("POST", "/api/access/pair/finish", {"code": a.get("code", "")}, ua=phone)
    cx, _ = cookie_of(h)
    s, a, _ = call("GET", "/api/access", cookie=c1)
    check("…a pairing (here with a code from the paired browser) ends the run: no wait", cx and a.get("waits_until") is None, a.get("waits_until"))
    call("DELETE", f"/api/access/devices/{cx.split('=')[1].split('.')[0]}", cookie=c1)

    # ── 8. files changed outside the hub while it runs: put back, and said ──
    devices_file = STATE / "access" / "devices.json"
    held = json.loads(devices_file.read_text())
    forged = {**held, "devices": held["devices"] + [{**held["devices"][0], "id": "f0f0f0f0f0f0f0f0", "name": "A program", "salt": "s", "hash": "0" * 64}]}
    devices_file.write_text(json.dumps(forged))
    s, a, _ = call("GET", "/api/access", cookie=c1)
    check("a device added to devices.json by hand while the hub runs: put back at the hub's next look", len(a["devices"]) == 1 and json.loads(devices_file.read_text())["devices"] == held["devices"], a["devices"])
    check("…and the signal says the paired devices were changed outside the hub", a["attempts"][0]["how"] == "outside" and a["attempts"][0]["what"] == "devices", a["attempts"][:2])
    devices_file.write_text(json.dumps({**held, "on": False}))
    s, a, _ = call("POST", "/api/groups", {})
    check("the switch turned off in devices.json by hand: put back before the request is judged (refused)", unpaired((s, a)) and json.loads(devices_file.read_text())["on"] is True, (s, a))
    s, a, _ = call("GET", "/api/access", cookie=c1)
    check("…and the signal says the switch was changed outside the hub", a["attempts"][0]["how"] == "outside" and a["attempts"][0]["what"] == "switch", a["attempts"][:2])
    cfg = json.loads(CONFIG.read_text())
    cfg["settings"]["access_paired_only"] = False
    CONFIG.write_text(json.dumps(cfg))
    time.sleep(0.05)
    check("access_paired_only written into config.json by hand changes nothing: still refused", unpaired(call("POST", "/api/groups", {})))
    cfg["settings"].pop("access_paired_only")
    CONFIG.write_text(json.dumps(cfg))
    devices_file.unlink()
    check("devices.json deleted while the hub runs: put back, still refused", unpaired(call("POST", "/api/groups", {})) and devices_file.exists())

    # ── 8b. the preview listener ON: a dev server never receives the device cookie, and can't set it ──
    check("the paired browser turns the browser feature on (the preview listener starts)", call("PUT", "/api/settings", {"feature_browser": True}, cookie=c1)[0] == 200)
    check("…the listener answers on the next port", bool(wait(lambda: listener("GET", "/__hub/ping")[0] == 200, 10)))
    seen_dev = []

    class Dev(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen_dev.append((self.path, self.headers.get("Cookie", "")))
            body = b"<!doctype html><title>dev</title><p>a dev server's page"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Set-Cookie", "hub_device=0123456789abcdef.forgedforgedforgedforgedforgedforgedforged1; Path=/")
            self.send_header("Set-Cookie", "dev_own=1; Path=/")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    dev = http.server.HTTPServer(("127.0.0.1", 0), Dev)
    threading.Thread(target=dev.serve_forever, daemon=True).start()
    dport = dev.server_address[1]
    try:
        s, t, _ = call("GET", f"/api/browser/ticket?port={dport}", cookie=c1)
        s2, _, h = listener("GET", f"/__hub/go?port={dport}&path=/&t={(t or {}).get('ticket', '')}")
        jar = "; ".join(v.split(";", 1)[0] for k, v in h if k.lower() == "set-cookie")
        s3, body, h3 = listener("GET", "/", cookie=f"{jar}; {c1}; hub_key=k")
        check("a page of a stand-in dev server through the listener, from a paired browser that sends its device cookie", s == 200 and s2 == 302 and s3 == 200 and b"a dev server" in body, (s, t, s2, s3, body[:200]))
        check("…the dev server never received hub_device (nor the listener's own cookies)", seen_dev and not any("hub_device" in ck or "__hub_" in ck or "hub_key" in ck for _, ck in seen_dev), seen_dev)
        sets = [v for k, v in h3 if k.lower() == "set-cookie"]
        check("…and its Set-Cookie: hub_device=… never reaches the browser (its own cookie does)", sets and not any(v.strip().startswith("hub_device") for v in sets) and any(v.startswith("dev_own=") for v in sets), sets)
    finally:
        dev.shutdown()
        call("PUT", "/api/settings", {"feature_browser": False}, cookie=c1)

    # ── 8c. the terminal's socket with the switch on: an unpaired one watches, its typing never reaches tmux ──
    TERM_SID, TYPED = "acce5502", ROOT / "typed.txt"
    made = tmux("-f", "/dev/null", "new-session", "-d", "-s", f"hub-{TERM_SID}", "-x", "80", "-y", "24", f"sh -c 'echo watch-me-1; stty -echo; cat > {TYPED}'")
    check("a stand-in session in tmux (a shell that writes what is typed to a file)", made.returncode == 0, made.stderr)
    width = lambda: tmux("display", "-p", "-t", f"hub-{TERM_SID}", "#{window_width}").stdout.strip()
    t = Term(TERM_SID)
    got = t.pump(lambda x: b"watch-me-1" in x.out and x.texts)
    check("an unpaired socket attaches (101) and gets the session's output", t.status.startswith("HTTP/1.1 101") and got, (t.status, t.out[-200:], t.texts))
    check("…and is told it only watches ({t: watch})", '{"t":"watch"}' in t.texts, t.texts)
    t.send({"t": "i", "d": "typed-by-nobody\r"})
    t.send({"t": "r", "c": 30, "r": 8})
    t.pump(lambda x: False, 1.0)
    check("…what it types never reaches tmux", not (TYPED.exists() and "typed-by-nobody" in TYPED.read_text()), TYPED.read_text() if TYPED.exists() else "")
    check("…and it never sizes the session (attached at 50 columns, then asked for 30: still 80)", width() == "80", width())
    t.close()
    t = Term(TERM_SID, cookie=c1, cols=80, rows=24)
    t.pump(lambda x: bool(x.out), 3)
    check("a paired socket isn't told it only watches", '{"t":"watch"}' not in t.texts and t.status.startswith("HTTP/1.1 101"), (t.status, t.texts))
    t.send({"t": "i", "d": "typed-by-paired\r"})
    check("…and what it types reaches tmux", bool(wait(lambda: TYPED.exists() and "typed-by-paired" in TYPED.read_text(), 5)), TYPED.read_text() if TYPED.exists() else "")
    t.close()
    tmux("kill-server")

    # ── 9. a restart: a pending pairing is cancelled, the devices are kept ──
    s, a, _ = call("POST", "/api/access/pair/code", {}, cookie=c1)
    GIVEN.add(a.get("code", ""))
    stop(server)
    server = serve()
    check("the server comes back", bool(wait(lambda: call("GET", "/api/state")[0] == 200, 25)))
    s, a, _ = call("POST", "/api/access/pair/finish", {"code": list(GIVEN)[-1]}, ua=phone)
    check("after a restart the pending code is gone", s == 409, (s, a))
    s, a, _ = call("GET", "/api/access", cookie=c1)
    check("…the devices and the switch are kept, and the cookie still works", a["paired"] is True and a["on"] is True and len(a["devices"]) == 1, a)
    check("…and the code nobody used is recorded as ended by the restart", a["attempts"][0]["how"] == "restart", a["attempts"][:2])
    check("the switch on after the restart: still refused without the cookie", unpaired(call("POST", "/api/groups", {})))
    check("the hub keeps its own marked copy beside devices.json (devices.json.hub, 0600)", (STATE / "access" / "devices.json.hub").exists()
          and oct((STATE / "access" / "devices.json.hub").stat().st_mode & 0o777) == "0o600")

    # ── 9b. across a restart: a file changed while the hub was stopped is put back from its marked copy ──
    stop(server)
    held = json.loads(devices_file.read_text())
    devices_file.write_text(json.dumps({**held, "on": False}))
    server = serve()
    wait(lambda: call("GET", "/api/state")[0] == 200, 25)
    s, a, _ = call("GET", "/api/access", cookie=c1)
    check("the switch turned off in devices.json while the hub was stopped: put back at start (still on), and said",
          s == 200 and a["on"] is True and a["attempts"][0]["how"] == "outside" and a["attempts"][0]["what"] == "switch" and unpaired(call("POST", "/api/groups", {})), (s, a.get("on"), a.get("attempts", [])[:1]))
    check("…the file as it was is kept aside (devices.json.damaged-<time>)", list((STATE / "access").glob("devices.json.damaged-*")), list((STATE / "access").iterdir()))

    # ── 9c. a damaged file with no marked copy: no 500, the protection off, and said loudly until he pairs ──
    stop(server)
    devices_file.write_text("{ this isn't JSON")
    (STATE / "access" / "devices.json.hub").unlink()
    server = serve()
    check("devices.json that isn't JSON and no marked copy: the hub starts", bool(wait(lambda: call("GET", "/api/state")[0] == 200, 25)), (ROOT / "server.log").read_text()[-600:])
    s, a, _ = call("GET", "/api/access", cookie=c1)
    s2, st, _ = call("GET", "/api/state")
    check("…GET /api/access: 200, off, no device, damaged (unreadable)", s == 200 and a["on"] is False and a["devices"] == [] and (a.get("damaged") or {}).get("what") == "unreadable", (s, a))
    check("…/api/state carries it for Home's loud line", s2 == 200 and ((st.get("access") or {}).get("damaged") or {}).get("what") == "unreadable", st.get("access"))
    check("…nothing is refused for want of a device now (off, said, not silent)", not unpaired(call("POST", "/api/groups", {})))
    s, a, _ = call("GET", "/api/access")
    check("…and it stays after another look", (a.get("damaged") or {}).get("what") == "unreadable", a.get("damaged"))
    # two finishes of one code at once: one pairs, the other is refused
    mode("")
    s, a, _ = call("POST", "/api/access/pair/start", {})
    pairing, code = a.get("pairing"), last_code()
    answers = []
    threads = [threading.Thread(target=lambda n=n: answers.append(call("POST", "/api/access/pair/finish", {"pairing": pairing, "code": code, "name": f"Racer {n}"}))) for n in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    won = [x for x in answers if x[0] == 200]
    check("six finishes of one code at once: exactly one pairs, the others are refused (used already)", len(won) == 1 and all(x[0] == 409 and x[1].get("used") for x in answers if x[0] != 200), [x[:2] for x in answers])
    c1, _ = cookie_of(won[0][2]) if won else ("", "")
    sec1 = c1.split(".")[-1] if c1 else sec1
    s, a, _ = call("GET", "/api/access", cookie=c1)
    check("…pairing again puts the loud line away, and the protection is on again", a.get("damaged") is None and a["on"] is True and len(a["devices"]) == 1, (a.get("damaged"), a.get("on")))
finally:
    stop(server)
    tmux("kill-server")

# ── 10. a code from the Mac in no answer, log or file of the hub's; no secret in devices.json ──
mac_codes = {w["code"].replace(" ", "") for w in shown()}
check("the stand-in was shown several codes", len(mac_codes) >= 5, mac_codes)
pat = lambda code: re.compile(rf"(?<!\d){code}(?!\d)|{code[:3]} {code[3:]}")
in_answers = [c for c in mac_codes if any(pat(c).search(b) for b in SEEN_BODIES)]
check("no code from the Mac is in any answer the hub gave (headers and bodies)", not in_answers, in_answers)
log = (ROOT / "server.log").read_text()
check("…nor in the hub's log", not [c for c in mac_codes if pat(c).search(log)], log[-400:])
files = [p for p in STATE.rglob("*") if p.is_file()]
leaks = [(str(p), c) for p in files for c in mac_codes | GIVEN if pat(c).search(p.read_text(errors="replace"))]
check(f"…nor in any of the {len(files)} files under the state folder (the codes a paired page showed neither)", not leaks, leaks)
dev_text = (STATE / "access" / "devices.json").read_text()
check("devices.json holds no secret (only a salted hash)", sec1 not in dev_text and sec2 not in dev_text and '"hash"' in dev_text, dev_text[:300])
check("devices.json and attempts.jsonl are 0600, their folder 0700", oct((STATE / "access" / "devices.json").stat().st_mode & 0o777) == "0o600"
      and oct((STATE / "access" / "attempts.jsonl").stat().st_mode & 0o777) == "0o600" and oct((STATE / "access").stat().st_mode & 0o777) == "0o700")
leftovers = list(Path(ENV["TMPDIR"]).glob("hub-pair-*.json"))
check("the stand-in's file of words is gone once shown", not leftovers, leftovers)


# ══ in process: what takes minutes, with a clock of our own ══
os.environ.update({**ENV, "HUB_STATE": str(ROOT / "state2")})
(ROOT / "state2").mkdir()
sys.path.insert(0, str(HUB))
import hub_base as base
import hub_access as acc
_real_show = acc._show


def _never_osascript(entry):
    """No check here ever shows the Mac's real dialog: only the stand-in, or the fake Popen of the osascript check."""
    if acc._show_command() is None and not getattr(acc.subprocess.Popen, "fake", False):
        raise SystemExit("access_check would have shown a real dialog: HUB_PAIR_SHOW is missing")
    return _real_show(entry)
acc._show = _never_osascript
clock = [time.time()]
acc._now = lambda: clock[0]
mode("")
with acc._lock:
    acc._load()
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def refused_with(fn, *args):
    try:
        fn(*args)
        return None
    except base.Refused as e:
        return e


with acc._lock:
    a = acc.start({}, UA)
    clock[0] += 121
    e = refused_with(acc.finish, {"pairing": a["pairing"], "code": last_code()}, UA, None)
    check("expiry: a code 121 s old is refused, saying when it ran out", e is not None and e.more.get("ran_out") and str(e).startswith("That code ran out at"), e)
    check("…and is recorded as ran out", acc._attempts[-1]["how"] == "ran-out")
    clock[0] += 30
    a = acc.start({}, UA)
    result, line = acc.finish({"pairing": a["pairing"], "code": last_code()}, UA, None)
    check("a device named from its browser: Chrome on Mac", result["device"]["name"] == "Chrome on Mac", result)
    for i in range(3):
        clock[0] += 30
        acc.finish({"pairing": acc.start({}, UA)["pairing"], "code": last_code()}, UA, None)
    clock[0] += 30
    e = refused_with(acc.start, {}, UA)
    check("rate limit: the sixth code asked for in ten minutes is refused, 429, with when", e is not None and e.status.startswith("429") and str(e).startswith("Five codes were asked for in ten minutes"), e)
    check("…and the refusal is in the signal", acc._attempts[-1]["how"] == "too-many")
    clock[0] += 600

    # ── the growing wait: three requests in a row that went nowhere, then 10 minutes, doubling to a day ──
    for i in range(3):
        clock[0] += 30
        acc.cancel({"pairing": acc.start({}, UA)["pairing"]})
    clock[0] += 30
    e = refused_with(acc.start, {}, UA)
    check("three requests in a row that went nowhere: the fourth waits, 429, saying until when", e is not None and e.status.startswith("429") and e.more.get("waits")
          and str(e).startswith("3 requests in a row ended without a pairing, so no new code until ") and abs(e.more["again_at"] - (clock[0] - 30 + 600)) < 1, e)
    clock[0] = e.more["again_at"] + 1
    a = acc.start({}, UA)
    e = refused_with(acc.finish, {"pairing": a["pairing"], "code": f"{(int(last_code()) + 1) % 1000000:06d}"}, UA, None)
    check("…ten minutes on a code may be asked for, and takes one wrong try: it is cancelled, saying when the next may be asked for",
          e is not None and e.more.get("cancelled") and str(e).startswith("That wasn't the code, so it is cancelled. You can ask for a new code at"), e)
    e = refused_with(acc.start, {}, UA)
    check("…the next wait is twice as long (20 minutes)", e is not None and abs(e.more["again_at"] - (clock[0] + 1200)) < 1, (e, e and e.more.get("again_at"), clock[0]))
    waits = []
    for i in range(12):
        clock[0] = e.more["again_at"] + 1
        acc.cancel({"pairing": acc.start({}, UA)["pairing"]})
        e = refused_with(acc.start, {}, UA)
        waits.append(round(e.more["again_at"] - clock[0]))
    check("…doubling each time to a day at most", waits[:6] == [2400, 4800, 9600, 19200, 38400, 76800] and set(waits[6:]) == {86400}, waits)
    check("…a wait past today says the day too", re.search(r"until \d{1,2} \w{3}, \d\d:\d\d\.$", str(e)), str(e))
    s_, v = acc._streak(), acc.view(None)
    check("the wait is in GET /api/access (waits_until)", v.get("waits_until") == e.more["again_at"], v.get("waits_until"))
    clock[0] = e.more["again_at"] + 1
    a = acc.start({}, UA)
    acc.finish({"pairing": a["pairing"], "code": last_code()}, UA, None)
    clock[0] += 30
    for i in range(2):
        acc.cancel({"pairing": acc.start({}, UA)["pairing"]})
    check("a pairing ends the run: two that went nowhere since, and no wait", acc._wait_until() == 0 and bool(acc.start({}, UA).get("pairing")))
    acc.finish({"pairing": next(iter(acc._pending)), "code": last_code()}, UA, None)  # the year starts just after a pairing: no run yet

    # ── a year of guessing with nobody at the Mac: under one chance in a thousand ──
    real_show = acc._show
    acc._show = lambda entry: True  # nobody sees the dialog; the stand-in isn't needed a few hundred times over
    year_end, guesses, codes = clock[0] + 365 * 86400, 0, 0
    try:
        while clock[0] < year_end:
            try:
                a = acc.start({}, "curl/8.7.1")
            except base.Refused as refusal:
                clock[0] = max(clock[0] + 1, (refusal.more.get("again_at") or clock[0]) + 1)
                continue
            codes += 1
            entry = acc._pending[a["pairing"]]
            while a["pairing"] in acc._pending:
                guesses += 1
                refused_with(acc.finish, {"pairing": a["pairing"], "code": f"{(int(entry['code']) + guesses) % 1000000:06d}"}, "curl/8.7.1", None)
            clock[0] += 1
    finally:
        acc._show = real_show
    chance = 1 - (1 - 1e-6) ** guesses
    print(f"      a year unattended: {codes} codes asked for, {guesses} guesses, so the chance of a right one is at most {chance:.6f} (1 in {round(1 / chance):,})")
    check("a year of guessing alone stays under 1 in 1,000", chance < 0.001, chance)
    clock[0] += 60
    a = acc.start({}, UA)
    result, line = acc.finish({"pairing": a["pairing"], "code": last_code()}, UA, None)
    cookie = re.match(r"Set-Cookie: hub_device=([^;]+)", line)[1]
    dev = next(x for x in acc._rec["devices"] if x["id"] == cookie.split(".")[0])
    d, renew = acc.device_of({"cookie": f"hub_device={cookie}"})
    check("the cookie isn't renewed within a day", d and renew == "")
    clock[0] += 86401
    d, renew = acc.device_of({"cookie": f"other=1; hub_device={cookie}"})
    check("…a day on, a use renews it (the same value, a year again)", d and renew.startswith(f"Set-Cookie: hub_device={cookie}; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000"), renew)
    acc.SECURE = True
    check("over https the cookie is Secure", acc._cookie_header("x").rstrip().endswith("; Secure"))
    acc.SECURE = False
    # ── two hub_device cookies (a browser sends one per path or host it was set for): any valid one counts ──
    check("two hub_device cookies, the valid one second: paired", acc.device_of({"cookie": f"hub_device=0123456789abcdef.{'A' * 43}; hub_device={cookie}"})[0] is not None)
    check("…the valid one first: paired", acc.device_of({"cookie": f"hub_device={cookie}; hub_device=0123456789abcdef.{'A' * 43}"})[0] is not None)
    check("…neither valid: not paired", acc.device_of({"cookie": f"hub_device=0123456789abcdef.{'A' * 43}; hub_device=junk"})[0] is None)
    # ── a device's last use: at once on a write, once a minute on reads ──
    clock[0] += 5
    acc.device_of({"cookie": f"hub_device={cookie}"}, write=True)
    check("a write marks the device used at once", next(x for x in acc._rec["devices"] if x["id"] == dev["id"])["used_at"] == clock[0])
    used = clock[0]
    clock[0] += 30
    acc.device_of({"cookie": f"hub_device={cookie}"})
    check("…a read within a minute doesn't write it down", next(x for x in acc._rec["devices"] if x["id"] == dev["id"])["used_at"] == used)
    clock[0] += 31
    acc.device_of({"cookie": f"hub_device={cookie}"})
    check("…a read a minute on does", next(x for x in acc._rec["devices"] if x["id"] == dev["id"])["used_at"] == clock[0])
    out = acc._remove(d, {dev["id"]})
    clock[0] += 11
    e = refused_with(acc.undo, {"token": out["undo"]})
    check("an undo eleven seconds on is too late", e is not None and e.more.get("late"), e)
    base.SECOND = False
    check("on the installed hub HUB_PAIR_SHOW is ignored: the code goes to the Mac's dialog only", acc._show_command() is None)
    base.SECOND = True
    seen_args = []
    real_popen = subprocess.Popen

    class FakeProc:
        returncode = None
        stdin = type("S", (), {"write": lambda self, b: seen_args.append(("stdin", b)), "close": lambda self: None})()

        def poll(self):
            return None

        def communicate(self):
            return (b"", b"")

        def terminate(self):
            pass

    def fake_popen(args, **kw):
        seen_args.append(("argv", list(args)))
        return FakeProc()
    fake_popen.fake = True
    os.environ.pop("HUB_PAIR_SHOW")
    acc.subprocess.Popen = fake_popen
    try:
        entry = {"id": "x", "ref": "r", "kind": "mac", "code": "418207", "at": clock[0], "until": clock[0] + 120, "wrong": 0, "claim": 'Safari "on" iPhone', "proc": None}
        shown_ok = _real_show(entry)
    finally:
        acc.subprocess.Popen = real_popen
        os.environ["HUB_PAIR_SHOW"] = str(STANDIN)  # never a real dialog in what follows
    argv = [x[1] for x in seen_args if x[0] == "argv"]
    script = b"".join(x[1] for x in seen_args if x[0] == "stdin").decode()
    check("the Mac's dialog: osascript reads its script from standard input, so the code is never in a process's arguments (ps)",
          shown_ok and argv == [["/usr/bin/osascript", "-"]] and "418" not in json.dumps(argv), argv)
    check("…the script: the code, the title, Not me and Done, gives up after 120 s; a quote in the browser's name is escaped",
          '"418 207"' in script and 'with title "Context Hub pairing code"' in script and 'buttons {"Not me", "Done"} default button "Done"' in script
          and "giving up after 120" in script and '\\"on\\"' in script, script)

# ══ damaged files at start, in process: never a 500, never the protection off without a word ══
def restart():
    acc.reset_for_tests()
    with acc._lock:
        acc._load()


def files_aside():
    return sorted(p.name for p in acc.DIR.glob("devices.json.damaged-*"))


with acc._lock:
    clock[0] += 60
    a = acc.start({}, UA)
    acc.finish({"pairing": a["pairing"], "code": last_code()}, UA, None)
    acc.set_on(True)
    kept = [x["id"] for x in acc._rec["devices"]]
restart()
check("a restart with the hub's own files: the devices and the switch as they were", [x["id"] for x in acc._rec["devices"]] == kept and acc._rec["on"] is True and not acc._rec.get("damaged"))
acc.DEVICES.write_text("not JSON at all {")
before = files_aside()
restart()
check("devices.json that isn't JSON, its marked copy whole: put back from the copy, the protection still on", [x["id"] for x in acc._rec["devices"]] == kept and acc._rec["on"] is True)
check("…said as a change outside the hub, and the bad file kept aside", acc._attempts[-1]["how"] == "outside" and len(files_aside()) == len(before) + 1, (acc._attempts[-1], files_aside()))
forged = json.loads(acc.DEVICES.read_text())
forged["devices"].append({**forged["devices"][0], "id": "f0f0f0f0f0f0f0f0", "name": "A program"})
acc.DEVICES.write_text(json.dumps(forged))
restart()
check("a device added to devices.json while the hub was stopped: not believed, the marked copy put back", [x["id"] for x in acc._rec["devices"]] == kept and acc._attempts[-1]["how"] == "outside")
marked = json.loads(acc.MARKED.read_text())
acc.MARKED.write_text(json.dumps({**marked, "mark": "0" * 64}))
acc.DEVICES.write_text(json.dumps(forged))
restart()
check("a marked copy whose mark doesn't hold, and a changed file: neither is believed: off, no device, said (unmarked)",
      acc._rec["on"] is False and acc._rec["devices"] == [] and acc._rec["damaged"]["what"] == "unmarked", acc._rec)
sm = acc.summary()
check("…Home's summary carries the loud line", sm and sm["damaged"]["what"] == "unmarked", sm)
check("…and so does the section", acc.view(None)["damaged"]["what"] == "unmarked")
restart()
check("…it stays across another restart (kept in the hub's own marked file)", (acc._rec.get("damaged") or {}).get("what") == "unmarked", acc._rec.get("damaged"))
acc.DEVICES.unlink()
acc.MARKED.unlink()
restart()
check("both files deleted after a pairing: not taken as never paired: off and said (unreadable)", acc._rec["on"] is False and (acc._rec.get("damaged") or {}).get("what") == "unreadable", acc._rec.get("damaged"))
with acc._lock:
    clock[0] += 60
    a = acc.start({}, UA)
    res, line = acc.finish({"pairing": a["pairing"], "code": last_code()}, UA, None)
    check("pairing again puts the loud line away and turns the protection on", acc._rec.get("damaged") is None and acc._rec["on"] is True)
    c3 = re.match(r"Set-Cookie: hub_device=([^;]+)", line)[1]
    acc.set_on(True)
# a record of the wrong shape inside a file the hub marked: dropped with a line, the rest kept
rec = json.loads(acc.DEVICES.read_text())
rec["devices"].append({**rec["devices"][0], "id": "a0a0a0a0a0a0a0a0", "paired_at": "yesterday"})
rec["devices"].append(["not", "a", "device"])
text = json.dumps(rec, indent=1) + "\n"
acc.DEVICES.write_text(text)
acc.MARKED.write_text(json.dumps({"mark": acc._mark(text.encode()), "devices": text}))
restart()
check("a record with a wrong type (in a file the hub marked): dropped, the others kept, the protection still on",
      [x["id"] for x in acc._rec["devices"]] == [c3.split(".")[0]] and acc._rec["on"] is True and acc._rec["damaged"] == {"what": "records", "at": clock[0], "n": 2}, acc._rec.get("damaged"))
with acc._lock:
    v = acc.seen({"id": c3.split(".")[0], "name": "x"}, {"what": "damaged"})
check("…its line is put away from a paired browser", v["damaged"] is None and acc._rec.get("damaged") is None)
# wrong types in attempts.jsonl
with open(acc.ATTEMPTS, "a") as f:
    for bad in ('{"ref": 5, "start": true}', '{"ref": "abc", "start": true, "at": "noon"}', '{"ref": "abd", "start": true, "at": 1}', '{"ref": "abd", "end": "ran-out", "wrong": "2"}',
                '[1, 2]', '"text"', '{"outside": "devices", "at": [1]}', 'null', '{"ref": "abe", "start": true, "at": true}'):
        f.write(bad + "\n")
try:
    restart()
    with acc._lock:
        v, sm = acc.view(None), acc.summary()
    check("attempts.jsonl with lines of the wrong types: they are left out, nothing fails, the devices kept", acc._rec["on"] is True and isinstance(v["attempts"], list), v["attempts"][:2])
except Exception as error:
    check("attempts.jsonl with lines of the wrong types: they are left out, nothing fails", False, repr(error))

for label, ua, want in (("Safari on iPhone", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1", "Safari on iPhone"),
                        ("Firefox on Windows", "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0", "Firefox on Windows"),
                        ("Edge", "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 Edg/131.0", "Edge on Windows"),
                        ("curl", "curl/8.7.1", "curl"), ("nothing", "", "Something unnamed")):
    check(f"a browser's short name: {label}", acc.short_ua(ua) == want, acc.short_ua(ua))

# The iPhone app's devices (kind "app", hub_app.py): added with the app, nothing above changed.
check("the app's short name", acc.short_ua("ContextHub-iOS/1.0 (iPhone; iOS 26.2)") == "Context Hub app on iPhone", acc.short_ua("ContextHub-iOS/1.0 (iPhone; iOS 26.2)"))
check("a record from before the app reads as a browser", acc._clean_rec({"devices": [{"id": "b0b0b0b0b0b0b0b0", "salt": "s", "hash": "0" * 64}]})["devices"][0]["kind"] == "browser")
APP_UA = "ContextHub-iOS/1.0 (iPhone; iOS 26.2)"
with acc._lock:
    a = acc.start({}, APP_UA, app=True)
    words = json.loads(SHOWN.read_text().splitlines()[-1])
    check("the Mac's dialog for the app says to type the code into the app", "type it only into the Context Hub app on that iPhone" in words["sentence"], words["sentence"])
    res, line = acc.finish({"pairing": a["pairing"], "code": last_code(), "name": "iPhone"}, APP_UA, None, app=True)
check("the app's pairing: a token in the answer, no cookie, kind app", line == "" and re.fullmatch(r"[0-9a-f]{16}\.[A-Za-z0-9_-]{43}", res.get("token", "")) is not None and res["device"]["kind"] == "app", {k: v for k, v in res.items() if k != "token"})
app_token = res["token"]
check("the app's secret is never in devices.json", app_token.split(".")[1] not in acc.DEVICES.read_text() and '"kind": "app"' in acc.DEVICES.read_text())
check("an app token is no cookie: a browser sending it is not paired", acc.device_of({"cookie": f"hub_device={app_token}"})[0] is None)
check("…and the app's bearer is its device", (acc.device_of({"authorization": f"Bearer {app_token}"}, app=True)[0] or {}).get("id") == app_token.split(".")[0])
check("a browser's cookie is no bearer", acc.device_of({"authorization": f"Bearer {c3}"}, app=True)[0] is None and acc.app_device({"authorization": f"Bearer {c3}"}) is None)
check("a bearer that isn't one: None; no header: empty", acc.bearer({"authorization": "Basic eDp5"}) is None and acc.bearer({}) == "")
heard = []
acc.on_removed.append(lambda ids, undone: heard.append((sorted(ids), undone)))
with acc._lock:
    gone = acc._remove({"id": c3.split(".")[0]}, {app_token.split(".")[0]})
    acc.undo({"token": gone["undo"]})
check("a removal and its undo are told to the hooks", heard == [([app_token.split(".")[0]], False), ([app_token.split(".")[0]], True)], heard)
acc.on_removed.clear()
check("the undo brings the same token back", (acc.device_of({"authorization": f"Bearer {app_token}"}, app=True)[0] or {}).get("id") == app_token.split(".")[0])

shutil.rmtree(ROOT, ignore_errors=True)
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
