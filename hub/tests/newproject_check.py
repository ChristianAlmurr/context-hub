#!/usr/bin/env python3
"""The New project page and POST /api/projects (fix/new-project), through the API and in headless Chrome.

- A name is typed as the person likes it, spaces and capitals and all: it is shown as typed, and its id (store, new
  folder, links) is its slug. A name with nothing left for an id is refused, as is one whose id or name is taken.
- With no folder picked a new one is made in the projects folder. One already there is offered, never an error, and
  used only on yes; a projects folder or ~/agent-memory that isn't there yet lists no folders instead of failing.
- A create that fails part way takes back what it made (store, folder, memory link), so a second try starts clean.
- Cancel goes back where you came from (Home after a fresh load); Esc in the empty field cancels; while Create runs,
  Cancel waits. Folders that don't load leave Create on, and a create with no folder then asks first.
- New folder or one you have is the first choice. A long list has a search; a picked folder gives its name.
- What Create will do is listed first, and the list is its progress. What you wrote is saved as you wrote it, by your own
  save; Steering someone else wrote is never replaced without a yes; a step that fails keeps the project and can be retried.
- The code map is off until ticked, and a download is asked for. With nothing run yet, the project page offers a first session.

Runs against a second instance (the six HUB_* variables, see tests/instance.py). Makes hub-test-throwaway-<pid> and
hub-test-throwaway-<parent pid>, and removes both.
Run: /usr/bin/python3 tests/newproject_check.py [folder-for-screenshots]
"""
import base64, http.client, json, os, shutil, socket, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

from instance import CFG, HOME, NAME, WRITE, hub, launchd_jobs, remove_project, sweep
from instance import PORT as HUB_PORT

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="hub-newproject.")); OUT.mkdir(parents=True, exist_ok=True)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = int(os.environ.get("HUB_CDP_PORT", "9361"))
OTHER = f"hub-test-throwaway-{os.getppid()}"  # a second project: its folder is made by hand first, as a person's would be
DISPLAY, OTHER_DISPLAY = NAME.replace("hub-test-throwaway", "Hub Test Throwaway").replace("-", " "), OTHER.replace("hub-test-throwaway", "Hub  test_Throwaway").replace("-", " ")
PLAIN = f"{NAME}04".replace("hub-test", "Hub_Test")  # its project's id is NAME04
BLOCKED = f"{NAME}03"  # a folder the kit can't be put in
MINE, LATER = f"{NAME}01", f"{NAME}02"  # a git folder of the person's own, with code in it; and a project one step of which fails. Named so that a sweep finds them
failures = 0


def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{str(extra)[:400]}]" if not ok else ""), flush=True)
    failures += 0 if ok else 1


def api(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", HUB_PORT, timeout=120)
    c.request(method, path, json.dumps(body) if body is not None else None, WRITE)
    r = c.getresponse()
    return r.status, json.loads(r.read() or b"{}")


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
                self.errors.append(message["params"]["exceptionDetails"].get("text", "") + " " + str(message["params"]["exceptionDetails"].get("exception", {}).get("description", ""))[:200])

    def js(self, expression):
        return self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True).get("result", {}).get("value")

    def shot(self, name):
        (OUT / f"{name}.png").write_bytes(base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"]))

    def press(self, key, text=None):
        vk = {"Enter": 13, "Escape": 27}[key]
        down = dict(type="keyDown", key=key, code=key, windowsVirtualKeyCode=vk)
        if text:
            down["text"] = text  # Enter submits a form only with its "\r"
        self.call("Input.dispatchKeyEvent", **down)
        self.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=key, windowsVirtualKeyCode=vk)
        time.sleep(0.2)

    def type_name(self, text):
        self.js("(() => { const i = document.querySelector('input[name=project-name]'); i.value = ''; i.dispatchEvent(new Event('input')); i.focus(); })()")
        if text:
            self.call("Input.insertText", text=text)
        time.sleep(0.2)

    def fresh(self, route):
        """The page loaded afresh at a route, as when the address is opened or reloaded."""
        self.js(f"location.hash = {json.dumps(route)}; window.oldPage = true")
        self.call("Page.reload")
        waited(lambda: self.js("!window.oldPage && !!document.querySelector('#side')"), 20)
        time.sleep(1)

    def confirm(self):
        return self.js("(() => { const d = document.querySelector('dialog.confirm[open]'); return d ? [d.querySelector('h1').textContent, [...d.querySelectorAll('button')].map(b => b.textContent)] : null; })()")

    def answer(self, word):
        self.js(f"[...document.querySelectorAll('dialog.confirm[open] button')].find(b => b.textContent === {json.dumps(word)}).click()")
        time.sleep(0.3)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True).stdout


def whole(repo):
    """Every file and link of a folder, its git folder too: what it holds and its mode. Git's index is left out, which any `git status` writes."""
    return {str(p.relative_to(repo)): (os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else "folder", p.lstat().st_mode) for p in sorted(Path(repo).rglob("*")) if p.name != "index"}


def _creating_held():
    if hub._creating.acquire(blocking=False):
        hub._creating.release()
        return False
    return True


def blocked_folder():
    """A repo of the person's with a file named scripts, where the kit needs a folder: its install then fails for real."""
    own = hub.PROJECTS / BLOCKED
    if not own.exists():
        own.mkdir()
        (own / "app.py").write_text("mine = 1\n"); (own / "scripts").write_text("a file, not a folder\n")
        git(own, "init", "-q", "-b", "main"); git(own, "add", "-A"); git(own, "commit", "-qm", "mine")
    return own


sweep()
launchd_before = launchd_jobs()
profile = tempfile.mkdtemp(prefix="hub-chrome.")
chrome = None
try:
    # ── the rule for an id, the same on both sides ──
    for typed, want in (("Unreal Estate", "unreal-estate"), ("  My  Big_Idea!! ", "my-big-idea"), ("Café au lait", "cafe-au-lait"), ("../x", "x"), ("日本", ""), ("a" * 60, "a" * 41)):
        check(f"{typed.strip()[:12]!r} has the id {want!r}", hub.slug_of(typed) == want, hub.slug_of(typed))

    # ── the API ──
    for bad in ("", "   ", "../ --", "日本語"):
        status, said = api("POST", "/api/projects", {"name": bad})
        check(f"a name with nothing for an id is refused ({bad!r}), in words", status == 409 and said.get("error") in ("Give the project a name.", "Use at least one letter or number."), said)
    status, said = api("POST", "/api/projects", {"name": "x" * 41})
    check("a name over 40 characters is refused", status == 409 and "40" in said.get("error", ""), said)
    status, listed = api("GET", "/api/folders")
    check("the folder list says where the projects folder is, what can be picked and what else is there", status == 200 and listed.get("root", "").startswith("~") and isinstance(listed.get("folders"), list) and isinstance(listed.get("taken"), list), listed)

    # A projects folder that isn't there yet, and no ~/agent-memory: an empty list, not a failure (it was a 500 before).
    real = (hub.PROJECTS, hub.STORES)
    try:
        hub.PROJECTS, hub.STORES = Path(tempfile.mkdtemp()) / "not-yet", Path(tempfile.mkdtemp()) / "not-yet"
        found = hub.folders()
        check("a projects folder and ~/agent-memory not made yet list no folders instead of failing", found["folders"] == [] and found["taken"] == [], found)
    finally:
        hub.PROJECTS, hub.STORES = real

    # A create that fails part way takes back what it made: run in this process, with the kit's install made to fail after it ran.
    real_install = hub.kit.install
    try:
        during = []

        def failing(name, repos):
            during.append(hub.create_progress())  # how far it says it is, while the kit installs
            done = real_install(name, repos)
            return subprocess.CompletedProcess(done.args, 1, done.stdout, "The kit stopped (made to, by this test).")
        hub.kit.install = failing
        try:
            hub.create_project({"name": DISPLAY})
            check("a failed install is refused", False)
        except hub.Refused as refused:
            check("a failed install is refused, in the kit's words", "made to, by this test" in str(refused), str(refused))
        check("and nothing it made is left: no store, no folder, no name", not (HOME / "agent-memory" / NAME).exists() and not (hub.PROJECTS / NAME).exists() and not (hub.PROFILES / f"{NAME}.json").exists())
        mid = during[0] if during else {}
        check("while it runs, progress says its name, its step, its plan and the steps done", mid.get("name") == NAME and mid.get("step") == "memory" and mid.get("done") == ["folder"]
              and [line["key"] for line in mid.get("plan", [])] == ["folder", "memory", "commit"] and mid["plan"] == hub.create_plan(NAME, []), mid)
        ended = hub.create_progress()
        last = ended.get("last") or {}
        check("once it has ended, progress says how: not made, put back, in the hub's words, with the plan and how far it got", ended["name"] == "" and ended["step"] == "" and ended["plan"] == [] and last.get("name") == NAME and last.get("display") == DISPLAY
              and last.get("ok") is False and "made to, by this test" in last.get("error", "") and "Everything is back as it was." in last.get("plain", "") and last.get("plan") == mid.get("plan") and last.get("done") == ["folder"], ended)
        hub._last["at"] -= hub.LAST_FOR + 1
        check("how the last create ended is kept ten minutes, then forgotten", hub.create_progress()["last"] is None)
        own = blocked_folder()
        (own / "scripts").unlink(); (own / "CLAUDE.md").write_text("# Mine\n"); (own / ".claude").mkdir(); (own / ".claude" / "settings.json").write_text('{"permissions": {"allow": ["Bash(ls:*)"]}}')
        was = whole(own)
        try:
            hub.create_project({"name": BLOCKED, "folders": [BLOCKED]})
            check("a failed create in a folder of yours is refused", False)
        except hub.Refused:
            check("a failed create in a folder of yours takes back its store, its link and all the kit wrote: every file is as it was, CLAUDE.md, settings and .git included", not (HOME / "agent-memory" / BLOCKED).exists() and whole(own) == was, [k for k in {**was, **whole(own)} if was.get(k) != whole(own).get(k)])
        shutil.rmtree(own)
        plain = hub.PROJECTS / BLOCKED
        plain.mkdir(); (plain / "note.txt").write_text("mine\n")
        was = whole(plain)
        try:
            hub.create_project({"name": BLOCKED, "folders": [BLOCKED]})
        except hub.Refused:
            check("a folder that was no git repository is none again", whole(plain) == was, sorted(whole(plain))[:8])
        shutil.rmtree(plain)
        now = hub.create_progress()
        check("and nothing is left running or half done: the next create can start", now["name"] == "" and now["step"] == "" and now["plan"] == [] and now["done"] == [] and not _creating_held(), now)
    finally:
        hub.kit.install = real_install

    # A git that ignores .claude/, as many do: the kit is committed without it, and the create stands.
    ignore = Path(tempfile.mkdtemp()) / "ignore"
    ignore.write_text(".claude/\n")
    given = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.excludesFile", "GIT_CONFIG_VALUE_0": str(ignore)}
    hub.ENV.update(given)
    try:
        hub.create_project({"name": BLOCKED})
        last = hub.create_progress()["last"] or {}
        check("a create that worked is said as made, with every step done and its new folder", last.get("ok") is True and last.get("name") == BLOCKED and last.get("done") == ["folder", "memory", "commit"] and last.get("fresh") == str(hub.PROJECTS / BLOCKED), last)
        held = git(hub.PROJECTS / BLOCKED, "ls-files").splitlines()
        check("with .claude/ ignored by your git, a new project is still made, and the rest of the kit committed", "scripts/memwrite.py" in held and "CLAUDE.md" in held and not any(f.startswith(".claude") for f in held), held[:5])
        (hub.PROJECTS / BLOCKED / ".claude/commands/dream.md").open("a").write("more\n")
        check("a change only in what is ignored is no failure", ".claude/commands/dream.md" in hub.commit_kit(BLOCKED, {"repo": str(hub.PROJECTS / BLOCKED)})["ignored"])
    finally:
        for key in given:
            hub.ENV.pop(key, None)
        remove_project(BLOCKED)

    # ── the page ──
    chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", "--use-mock-keychain", f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--window-size=1440,900", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    page = None
    for _ in range(40):
        try:
            page = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json")) if t["type"] == "page")
            break
        except (OSError, StopIteration):
            time.sleep(0.25)
    c = CDP(page["webSocketDebuggerUrl"])
    c.call("Page.enable"); c.call("Runtime.enable"); c.call("Network.enable")
    c.call("Network.setExtraHTTPHeaders", headers={"Tailscale-User-Login": CFG["login"]})
    c.call("Emulation.setFocusEmulationEnabled", enabled=True)
    c.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    c.call("Page.navigate", url=CFG["origin"] + "/#/")
    time.sleep(3)

    # Cancel: back where you came from, inside the hub; Home after a fresh load.
    c.js("location.hash = '#/dreams'"); time.sleep(0.8)
    c.js("location.hash = '#/new'"); time.sleep(1.2)
    row = c.js("(() => { const a = document.querySelector('form .actions'); const r = a && a.querySelector('.right'); return r ? [...r.querySelectorAll('button')].map(b => [b.textContent, b.className]) : null; })()")
    check("the actions row has Cancel, a quiet button, left of Create", row == [["Cancel", "btn"], ["Create", "btn primary"]], row)
    check("the keys line says esc cancels", "esc" in (c.js("document.querySelector('#status') ? document.querySelector('#status').innerText : ''") or "") and "cancel" in c.js("document.querySelector('#status').innerText"), c.js("document.querySelector('#status') && document.querySelector('#status').innerText"))
    check("the name field takes words: capitals on, up to 40 characters, a plain placeholder", c.js("(() => { const i = document.querySelector('input[name=project-name]'); return [i.autocapitalize, i.maxLength, i.placeholder]; })()") == ["words", 40, "My project"])
    c.shot("01-new")
    c.js("[...document.querySelectorAll('form .actions button')].find(b => b.textContent === 'Cancel').click()"); time.sleep(0.8)
    check("Cancel goes back to the page you came from", c.js("location.hash") == "#/dreams", c.js("location.hash"))
    c.fresh("#/new")
    c.js("[...document.querySelectorAll('form .actions button')].find(b => b.textContent === 'Cancel').click()"); time.sleep(0.8)
    check("after a fresh load Cancel goes Home", c.js("location.hash") in ("#/", ""), c.js("location.hash"))
    c.js("location.hash = '#/new'"); time.sleep(1.2)
    c.type_name("Some name")
    c.press("Escape")
    check("Esc in a field with text only leaves the field", c.js("location.hash") == "#/new" and c.js("document.querySelector('input[name=project-name]').value") == "Some name" and c.js("document.activeElement.name") != "project-name")
    c.type_name("")
    c.press("Escape")
    check("Esc in the empty field cancels", c.js("location.hash") in ("#/", ""), c.js("location.hash"))

    # The hint: the id and folder a name gives, before Create.
    c.js("location.hash = '#/new'"); time.sleep(1.5)
    c.type_name(DISPLAY)
    hint = c.js("document.getElementById('name-hint').textContent")
    check("with no folder picked, the hint names the folder Create makes", hint == f"Makes the folder ~/projects/{NAME}.", hint)
    c.js("document.querySelector('.pick-one input[value=have]').click()")
    c.js("(() => { const b = document.querySelector('.folder input'); if (b) { b.checked = true; b.dispatchEvent(new Event('change', { bubbles: true })); } })()")
    hint = c.js("document.getElementById('name-hint').textContent")
    check("with a folder picked, it names the id", hint == f"Its id: {NAME}.", hint)
    c.js("(() => { const b = document.querySelector('.folder input'); if (b) { b.checked = false; b.dispatchEvent(new Event('change', { bubbles: true })); } })()")
    c.js("document.querySelector('.pick-one input[value=new]').click()")
    c.type_name("日本")
    check("a name with nothing for an id says so as you type", c.js("document.getElementById('name-hint').textContent") == "Use at least one letter or number.")

    # While Create runs, Cancel waits: the request is held for two seconds.
    c.js("""(() => { const real = window.fetch; window.fetch = async (url, o) => { if (String(url).includes('/api/projects')) await new Promise(r => setTimeout(r, 2000)); return real(url, o); }; })()""")
    c.type_name(DISPLAY)
    c.press("Enter", "\r")
    time.sleep(0.4)
    check("while Create runs, Cancel is off and Create says so", c.js("(() => { const [x, y] = document.querySelectorAll('form .actions .right button'); return [x.getAttribute('aria-disabled'), y.textContent]; })()") == ["true", "Creating…"])
    c.js("document.querySelector('input[name=project-name]').blur()")
    c.press("Escape")
    c.js("[...document.querySelectorAll('form .actions button')].find(b => b.textContent === 'Cancel').click()")
    check("and neither Esc nor Cancel leaves", c.js("location.hash") == "#/new")
    check("a name with spaces and capitals makes the project and opens it", waited(lambda: c.js("location.hash") == f"#/p/{NAME}"), c.js("location.hash"))
    time.sleep(1.5)
    check("its folder is a new repo with the kit committed", (hub.PROJECTS / NAME / ".git").exists() and "scripts/memwrite.py" in subprocess.run(["git", "-C", str(hub.PROJECTS / NAME), "ls-files"], capture_output=True, text=True).stdout)
    shown = c.js("[document.querySelector('#side').innerText, document.querySelector('#top').innerText]")
    check("the sidebar and the page title show the name as typed", shown and DISPLAY in shown[0] and DISPLAY in shown[1], shown)
    status, state = api("GET", "/api/state")
    mine = next((p for p in state["projects"] if p["name"] == NAME), {})
    check("the state carries it as the project's display name", mine.get("display") == DISPLAY, mine)
    c.shot("02-made")
    status, said = api("POST", "/api/projects", {"name": DISPLAY.lower()})
    check("the same name again, in other capitals, is refused in words", status == 409 and said["error"] == f"There's already a project called {DISPLAY}.", said)

    # A folder already there: offered, and used only on yes. Then folders that don't load.
    folder = hub.PROJECTS / OTHER
    folder.mkdir()
    (folder / "notes.txt").write_text("mine\n")
    c.js("location.hash = '#/new'"); time.sleep(1.5)
    c.type_name(OTHER_DISPLAY)
    hint = c.js("document.getElementById('name-hint').textContent")
    check("the hint says the folder is already there", hint == f"~/projects/{OTHER} is already there. Create asks before using it.", hint)
    c.press("Enter", "\r")
    asked = waited(c.confirm, 5)
    check("Create offers the folder that is already there", asked and asked[0] == f"Use ~/projects/{OTHER}?" and asked[1] == ["Cancel", "Use it"], asked)
    c.shot("03-use-it")
    c.answer("Cancel")
    check("Cancel there makes nothing", not (HOME / "agent-memory" / OTHER).exists() and not (folder / ".git").exists() and c.js("location.hash") == "#/new")
    c.press("Enter", "\r")
    waited(c.confirm, 5)
    c.answer("Use it")
    check("Use it makes the project in that folder", waited(lambda: c.js("location.hash") == f"#/p/{OTHER}"), c.js("location.hash"))
    check("the folder becomes a repo and keeps your files, uncommitted", (folder / ".git").exists() and (folder / "notes.txt").read_text() == "mine\n" and "notes.txt" in subprocess.run(["git", "-C", str(folder), "status", "--short"], capture_output=True, text=True).stdout)
    check("its display name is the words as typed, with the spaces made single", api("GET", "/api/state")[1]["projects"] and next(p for p in api("GET", "/api/state")[1]["projects"] if p["name"] == OTHER)["display"] == " ".join(OTHER_DISPLAY.split()))

    c.fresh("#/")
    c.js("""(() => { const real = window.fetch; window.fetch = (url, o) => String(url).includes('/api/folders') ? Promise.reject(new TypeError('offline')) : real(url, o); })()""")
    c.js("location.hash = '#/new'"); time.sleep(1.5)
    said = c.js("document.querySelector('.retry-line') && document.querySelector('.retry-line').innerText")
    check("folders that don't load say so in plain words, with Retry", said and "didn't load" in said and "Retry" in said, said)
    check("and Create stays on", c.js("document.querySelector('form .actions button.primary').getAttribute('aria-disabled')") is None)
    c.type_name("Hub Test Never Made")
    c.press("Enter", "\r")
    asked = waited(c.confirm, 5)
    check("a create with no folder then asks before making a new one", asked and asked[0] == "Make a new folder?", asked)
    c.shot("04-folders-failed")
    c.answer("Cancel")
    check("and Cancel there makes nothing", not (HOME / "agent-memory" / "hub-test-never-made").exists() and not (hub.PROJECTS / "hub-test-never-made").exists())

    # Two folders, the second of which has a memory/ of its own: the first, which the kit was already in, is put back too.
    first, second = blocked_folder(), hub.PROJECTS / MINE
    (first / "scripts").unlink(); (first / "CLAUDE.md").write_text("# Mine\n"); (second / "memory").mkdir(parents=True); (second / "memory" / "own.txt").write_text("mine\n")
    was = whole(first), whole(second)
    status, said = api("POST", "/api/projects", {"name": BLOCKED, "folders": [BLOCKED, MINE]})
    check("with two folders, one that can't be used leaves both as they were", status == 409 and (whole(first), whole(second)) == was and not (HOME / "agent-memory" / BLOCKED).exists(), (status, said, sorted(set(whole(first)) - set(was[0]))[:5]))
    shutil.rmtree(first); shutil.rmtree(second)

    # A /dream command of the person's own is never written over: refused before anything is touched.
    first = blocked_folder()
    (first / "scripts").unlink(); (first / ".claude" / "commands").mkdir(parents=True); (first / ".claude" / "commands" / "dream.md").write_text("My own dream command.\n")
    was = whole(first)
    status, said = api("POST", "/api/projects", {"name": BLOCKED, "folders": [BLOCKED]})
    check("a folder with a /dream of its own is refused in words, and nothing in it changes", status == 409 and "/dream command of its own" in said["error"] and whole(first) == was and not (HOME / "agent-memory" / BLOCKED).exists(), said)
    shutil.rmtree(first)

    # A post-checkout hook of the person's own (Git LFS adds one): refused, kept, and no advice that a kit update would undo.
    first = blocked_folder()
    (first / "scripts").unlink(); (first / ".git/hooks").mkdir(exist_ok=True); (first / ".git/hooks/post-checkout").write_text("#!/bin/sh\necho mine\n"); (first / ".git/hooks/post-checkout").chmod(0o755)
    was = whole(first)
    status, said = api("POST", "/api/projects", {"name": BLOCKED, "folders": [BLOCKED]})
    check("a folder with a post-checkout hook of its own is refused in plain words, and the hook is as it was", status == 409 and "can't be a project yet" in said.get("plain", "") and whole(first) == was and not (HOME / "agent-memory" / BLOCKED).exists(), said)
    shutil.rmtree(first)

    # A script of the person's with a name the kit needs: refused, by name, before anything is touched.
    first = blocked_folder()
    (first / "scripts").unlink(); (first / "scripts").mkdir(); (first / "scripts" / "store.py").write_text("mine = 1\n")
    was = whole(first)
    status, said = api("POST", "/api/projects", {"name": BLOCKED, "folders": [BLOCKED]})
    check("a script of yours with a name the kit needs is refused by name, and nothing changes", status == 409 and "scripts/store.py" in said["error"] and said.get("plain") and whole(first) == was and not (HOME / "agent-memory" / BLOCKED).exists(), said)
    shutil.rmtree(first)

    # Committing the kit takes the kit's files and nothing else: what else is in scripts/ is the person's.
    first = blocked_folder()
    (first / "scripts").unlink(); (first / "scripts").mkdir(); (first / "scripts" / "own.sh").write_text("echo mine\n")
    api("POST", "/api/projects", {"name": BLOCKED, "folders": [BLOCKED]})
    status, progress = api("GET", "/api/projects/progress")
    last = progress.get("last") or {}
    check("GET /api/projects/progress says how the last create ended, with its plan", status == 200 and progress.get("step") == "" and last.get("ok") is True and last.get("name") == BLOCKED
          and last.get("plan") == hub.create_plan(BLOCKED, [BLOCKED]) and last.get("done") == ["folder", "memory"], progress)
    status, said = api("POST", f"/api/p/{BLOCKED}/commit-kit", {"repo": str(first)})
    held = git(first, "show", "--name-only", "--format=", "HEAD").splitlines()
    check("Commit the kit commits the kit and leaves your own script alone", status == 200 and "scripts/memwrite.py" in held and "scripts/own.sh" not in held and "?? scripts/own.sh" in git(first, "status", "--short"), (status, said, git(first, "status", "--short")))
    remove_project(BLOCKED)

    # A folder that is no git repository, under a name a project's id would not give: picked from the list, used as it is.
    (hub.PROJECTS / PLAIN).mkdir(); (hub.PROJECTS / PLAIN / "note.txt").write_text("mine\n")
    c.fresh("#/new"); c.js("document.querySelector('.pick-one input[value=have]').click()")
    row = c.js(f"(() => {{ const b = [...document.querySelectorAll('.folder input')].find(b => b.value === {json.dumps(PLAIN)}); b.click(); return b.closest('label').textContent; }})()")
    listed = c.js("[...document.querySelectorAll('.plan .plan-text')].map(t => t.firstChild.textContent)")
    check("a folder that is no git repository is in the list and says so, and the plan says Create makes it one", "not a git repository yet" in (row or "") and any("a git repository. Your files stay" in t for t in listed), (row, listed))
    check("…in the hub's words too (create_plan), line for line", listed == [line["text"] for line in hub.create_plan(hub.slug_of(PLAIN), [PLAIN])], (listed, hub.create_plan(hub.slug_of(PLAIN), [PLAIN])))
    c.js("document.querySelector('form .actions button.primary').click()")
    check("Create uses that very folder", waited(lambda: c.js("location.hash") == f"#/p/{NAME}04", 30) and (hub.PROJECTS / PLAIN / ".git").exists() and (hub.PROJECTS / PLAIN / "note.txt").read_text() == "mine\n" and "note.txt" in git(hub.PROJECTS / PLAIN, "status", "--short") and (hub.PROJECTS / PLAIN / "memory").is_symlink(), c.js("location.hash"))

    # ── the choice, what you may add, and what Create will do ──
    mine = hub.PROJECTS / MINE
    (mine / ".claude").mkdir(parents=True)
    (mine / "app.py").write_text("def main():\n    return 1\n")
    subprocess.run(["git", "init", "-q", "-b", "main", str(mine)]); subprocess.run(["git", "-C", str(mine), "add", "-A"]); subprocess.run(["git", "-C", str(mine), "commit", "-qm", "mine"])
    theirs = subprocess.run(["git", "-C", str(mine), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    plan = lambda: c.js("[...document.querySelectorAll('.plan li')].map(li => [li.className, li.querySelector('.plan-text').firstChild.textContent])") or []
    pick = lambda value: c.js(f"document.querySelector('.pick-one input[value={value}]').click()") or time.sleep(0.2)
    c.fresh("#/new")
    check("the first question is where the code is, with New folder on and no list in the way", c.js("[...document.querySelectorAll('.pick-one')].map(l => [l.querySelector('b').textContent, l.querySelector('input').checked])") == [["New folder", True], ["Existing folders", False]] and c.js("!document.querySelector('.folder-list').offsetParent"))
    check("every field has a name a screen reader says", c.js("[...document.querySelectorAll('form input, form textarea')].every(i => i.labels && i.labels.length || i.getAttribute('aria-label'))"))
    check("nothing is promised before there is a name", c.js("!document.querySelector('.plan-box').offsetParent"))
    c.type_name("Hub Test Never Made")
    check("then what Create will do is listed: folder, memory, kit", [t.split(" ")[0] for _, t in plan()] == ["Make", "Make", "Add"] and "commit it" in plan()[2][1], plan())
    check("…the same lines the hub gives a phone (create_plan)", [t for _, t in plan()] == [line["text"] for line in hub.create_plan("hub-test-never-made", [])], (plan(), hub.create_plan("hub-test-never-made", [])))
    check("the code map is off, says what it does and what it downloads", c.js("!document.querySelector('.map-check input').checked") and any(w in (c.js("document.querySelector('#map-note').textContent") or "") for w in ("Downloads 18 MB", "is installed", "needs Python")), c.js("document.querySelector('#map-note').textContent"))
    pick("have")
    check("Existing folders shows the list", c.js("!!document.querySelector('.folder-list').offsetParent"))
    if c.js("document.querySelectorAll('.folder').length") > 8:
        c.js(f"(() => {{ const s = document.querySelector('.form .search'); s.value = {json.dumps(MINE)}; s.dispatchEvent(new Event('input')); }})()")
        check("a long list has a search, and it finds the one", c.js("[...document.querySelectorAll('.folder')].filter(r => r.offsetParent).map(r => r.textContent)") == [MINE] and c.js("document.querySelector('.form .search ~ [role=status]').textContent").startswith("1 of"))
    c.type_name("Hub Test Never Made"); c.press("Enter", "\r")
    check("Create with none picked asks for one, and makes nothing", "Pick a folder" in c.js("document.querySelector('.form [role=alert]').textContent") and not (hub.PROJECTS / "hub-test-never-made").exists())
    c.type_name("")
    c.js(f"[...document.querySelectorAll('.folder input')].find(b => b.value === {json.dumps(MINE)}).click()"); time.sleep(0.2)
    check("a picked folder gives its name", c.js("document.querySelector('input[name=project-name]').value") == MINE[:40], c.js("document.querySelector('input[name=project-name]').value"))
    pick("new")
    check("New folder sets the pick aside", not any("Use " in t for _, t in plan()))
    pick("have")
    check("and it is there when you come back", c.js("document.querySelectorAll('.folder input:checked').length") == 1 and c.js("document.querySelector('input[name=project-name]').value") == MINE[:40])
    check("and the list names the files of yours that are added to, and that you commit", "CLAUDE.md and entries to .claude/settings.json" in plan()[3][1] and "you commit it" in plan()[3][1] and "link named memory" in plan()[2][1] and plan()[0][1].startswith(f"Use {MINE}"), plan())
    check("…the same lines the hub gives a phone (create_plan)", [t for _, t in plan()] == [line["text"] for line in hub.create_plan(hub.slug_of(MINE), [MINE])], (plan(), hub.create_plan(hub.slug_of(MINE), [MINE])))
    c.js("document.querySelector('.more-setup').open = true")
    write = lambda label, text: c.js(f"(() => {{ const t = [...document.querySelectorAll('.more-setup label')].find(l => l.textContent.startsWith({json.dumps(label)})).querySelector('textarea'); t.value = {json.dumps(text)}; t.dispatchEvent(new Event('input')); }})()")
    write("What matters", "Look for slow queries. Ignore styling."); write("My principles", "- Ask before deleting data.")
    check("what you wrote is in the list too", [t for _, t in plan()][4:] == ["Save what matters as Steering", "Save your principles in ORG.md"], plan())
    c.shot("05-existing")
    c.js("window.seen = []; new MutationObserver(() => window.seen.push([...document.querySelectorAll('.plan li')].map(l => l.className).join())).observe(document.querySelector('.plan'), { childList: true })")
    c.js("document.querySelector('form .actions button.primary').click()")
    check("it is made, and its page opens", waited(lambda: c.js("location.hash") == f"#/p/{MINE}", 30), c.js("[location.hash, document.querySelector('form') && document.querySelector('form').innerText]"))
    seen = c.js("window.seen") or []
    check("the list was its progress, step by step", any(row.startswith("done,doing,doing,doing") for row in seen) and "done,done,done,done,doing," in seen and seen[-1] == "done,done,done,done,done,done", seen)
    store = HOME / "agent-memory" / MINE
    check("your principles are in ORG.md and your Steering in the repo, word for word", "- Ask before deleting data." in (store / "ORG.md").read_text() and "Look for slow queries. Ignore styling." in api("GET", f"/api/p/{MINE}/file?path=steering")[1]["content"], (store / "ORG.md").read_text()[:200])
    check("ORG.md is still yours alone: locked again after the save", not os.access(store / "ORG.md", os.W_OK) or os.stat(store / "ORG.md").st_mode & 0o222 == os.stat(HOME / "agent-memory" / NAME / "ORG.md").st_mode & 0o222)
    check("your repo got no commit of ours, and your file is as it was", subprocess.run(["git", "-C", str(mine), "rev-parse", "HEAD"], capture_output=True, text=True).stdout == theirs and (mine / "app.py").read_text() == "def main():\n    return 1\n")
    first = waited(lambda: c.js("document.querySelector('.start-here') && document.querySelector('.start-here').innerText"), 8)
    check("its page offers the first session: an overview, as there is code", first and "Write that request" in first, first)
    c.js("document.querySelector('.start-here button').click()"); time.sleep(0.4)
    check("pressed, it only fills the prompt", "Read this codebase" in (c.js("[...document.querySelectorAll('textarea')].map(t => t.value).join()") or "") and not [s for s in api("GET", "/api/state")[1]["sessions"] if s.get("project") == MINE])
    c.shot("06-first-session")

    # The create itself fails, for real: all of it is taken back, and what was typed is still there to try again with.
    own = blocked_folder()
    was = whole(own)
    c.fresh("#/new"); pick("have")
    c.js(f"[...document.querySelectorAll('.folder input')].find(b => b.value === {json.dumps(BLOCKED)}).click()")
    c.js("document.querySelector('.more-setup').open = true"); write("My principles", "- Keep this text.")
    map_on = c.js("(() => { const b = document.querySelector('.map-check input'); if (document.querySelector('#map-note').textContent.includes('is installed')) b.click(); return b.checked; })()")
    c.js("document.querySelector('form .actions button.primary').click()")
    said = waited(lambda: c.js("document.querySelector('.stopped p') && document.querySelector('.stopped p').textContent"), 30)
    check("a create that fails says why in plain words, with the kit's own behind a fold, and not under Name", "a file named scripts" in (said or "") and "mkdir" not in said and c.js("!document.querySelector('.stopped details').open && document.querySelector('.stopped pre').textContent.includes('scripts') && !document.querySelector('#name-problem').textContent"), said)
    check("and stays there", said and "Everything is back as it was" in said and c.js("location.hash") == "#/new", said)
    check("no project, store, link or map is left", not (HOME / "agent-memory" / BLOCKED).exists() and not (own / "memory").is_symlink() and not (hub.STATE / "codemaps" / BLOCKED).exists() and BLOCKED not in [p["name"] for p in api("GET", "/api/state")[1]["projects"]], map_on)
    check("every file of your folder is as it was", whole(own) == was, [k for k in {**was, **whole(own)} if was.get(k) != whole(own).get(k)])
    check("what you typed and picked is kept, the list is a plan again and Create is back", c.js("[document.querySelectorAll('.more-setup textarea')[1].value, document.querySelectorAll('.folder input:checked').length, document.querySelectorAll('.plan li.done, .plan li.doing').length, document.querySelector('form .actions button.primary').textContent, !!document.querySelector('.fields').inert]") == ["- Keep this text.", 1, 0, "Create", False])
    c.shot("09-create-failed")
    c.js("document.querySelectorAll('.more-setup textarea')[1].value = ''; document.querySelectorAll('.more-setup textarea')[1].dispatchEvent(new Event('input'))")

    # A step after the create that fails: the project stays, the step says why, and Retry finishes.
    c.fresh("#/new")
    c.js("""(() => { const real = window.fetch; window.broken = true; window.fetch = (url, o) => window.broken && String(url).endsWith('/file') && o && o.method === 'POST' ? Promise.reject(new TypeError('offline')) : real(url, o); })()""")
    c.type_name(f"{DISPLAY}02")
    c.js("document.querySelector('.more-setup').open = true"); write("My principles", "- Keep it small.")
    c.js("document.querySelector('form .actions button.primary').click()")
    failed = waited(lambda: c.js("document.querySelector('.plan li.failed') && document.querySelector('.plan-box').innerText"), 30)
    check("a save that fails keeps the project and says so, with Retry", failed and "is made" in failed and "Retry" in failed and (HOME / "agent-memory" / LATER).is_dir(), failed)
    check("and the button now opens the project", waited(lambda: c.js("document.querySelector('form .actions button.primary').textContent") == "Open the project", 4))
    c.shot("07-step-failed")
    check("what you typed can still be changed, and nothing else", c.js("(() => { const [a, b] = document.querySelectorAll('.more-setup textarea'); return a.readOnly && !b.readOnly && !b.closest('[inert]') && !!document.querySelector('input[name=project-name]').closest('[inert]'); })()"))
    c.js("document.querySelector('form .actions button.primary').click()")
    asked = waited(c.confirm, 5)
    check("opening the project then asks first, as it would lose it", asked and asked[0] == "Open without saving it?", asked)
    c.answer("Stay")
    c.js("window.broken = false; document.querySelector('.plan li.failed .retry').click()")
    check("Retry saves it and opens the project", waited(lambda: c.js("location.hash") == f"#/p/{LATER}", 10) and "- Keep it small." in (HOME / "agent-memory" / LATER / "ORG.md").read_text(), c.js("location.hash"))


    # A phone: the field is 16px so iOS doesn't zoom, and the buttons fit.
    c.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    c.call("Emulation.setTouchEmulationEnabled", enabled=True)
    c.fresh("#/new")
    size = c.js("parseFloat(getComputedStyle(document.querySelector('input[name=project-name]')).fontSize)")
    check("on a phone the name field is 16px", size and size >= 16, size)
    check("on a phone nothing runs off the side", c.js("document.documentElement.scrollWidth <= innerWidth"))
    c.type_name("My Big Idea")
    c.shot("05-phone")
    c.fresh(f"#/p/{MINE}")
    check("on a phone the project page offers the first session too", waited(lambda: c.js("(() => { const b = document.querySelector('.start-here button'); return !!b && !!b.offsetParent && b.offsetHeight >= 44; })()"), 8))
    c.shot("08-phone-project")
    check("no script errors", not c.errors, c.errors[:5])
except Exception as error:
    check("the run went to its end", False, repr(error))
finally:
    try:
        if chrome:
            chrome.terminate()
            chrome.wait()
        shutil.rmtree(profile, ignore_errors=True)
    finally:
        for name in (NAME, OTHER, MINE, LATER, BLOCKED, f"{NAME}04"):
            left = remove_project(name)
            check(f"{name} is gone", not left, left)
        shutil.rmtree(hub.PROJECTS / PLAIN, ignore_errors=True)
        check("launchd's folder holds what it held before", launchd_jobs() == launchd_before)
print(f"--- failures: {failures}")
sys.exit(1 if failures else 0)
