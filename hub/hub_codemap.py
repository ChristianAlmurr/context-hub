"""An optional map of a project's code, made by Graphify: what a file holds, who calls a function, what a change reaches.

Off until the person turns it on for a project (New project, or Project settings). Graphify is the only thing the hub
can install, and only on the person's yes: the exact versions in graphify.lock, each wheel checked against its sha256,
in an environment of its own in the hub's state folder. Nothing else in the hub needs it.

A scan reads code and nothing else: no model, no API key, no network. It runs with an environment made here (so no key
of yours is in it) and, through macOS's own sandbox, may write only to its folder in the hub's state: never to your
repo, never to your home folder. HOME is a private, empty folder for a second reason too: any Graphify command rewrites
an older Graphify skill it finds in the home folder's .claude. So sessions are given a small script, `map`, that sets
all this, and never the bare command. The hub never runs `graphify install` or its git hooks.

Where things are, all under codemaps/ in the hub's state folder:
  .tool/<version>/        Graphify's environment, with ready.json once it is whole
  .home/                  the empty home folder it runs with
  <project>/map.json      on, and what the last scan of each repo said
  <project>/<repo>/       Graphify's own output (GRAPHIFY_OUT): graph.json and its cache
  <project>/map           the script sessions use
Turning a map off removes <project>/ whole.
"""
import hashlib, json, os, re, shlex, shutil, signal, subprocess, threading, time
from pathlib import Path

from hub_base import APP, ENV, HOME, KIT, SOCKET_NAME, STATE, STORES, Malformed, Refused, off_limits, refused_vcs

VERSION = "0.9.130"
LOCK = APP / "graphify.lock"
DOWNLOAD, DISK = "18 MB", "160 MB"  # measured for this lock on an Apple silicon Mac, 2026-12-15
PYTHONS = ((3, 12), (3, 13), (3, 14))  # what every package in the lock has a wheel for
ROOT = STATE / "codemaps"
TOOL = ROOT / ".tool" / VERSION
PRIVATE_HOME = ROOT / ".home"
NOTES = HOME / ".local" / "state" / "agent-memory" / "start"  # where the kit's start hook looks for a map (memory_context.py)
LOOK_EVERY = 60     # seconds between two looks at whether code changed
REST = 120          # seconds a project's map is left alone after a scan
SCAN_TIMEOUT = 600
INSTALL_TIMEOUT = 900
VENDORED = ("vendor/", "third_party/", "third-party/", "Pods/", "Carthage/", "bower_components/", "coverage/", "*.min.js", "*.min.css", "*.bundle.js",
            "generated/", "__generated__/", "*.generated.*", "*_pb2.py", "*_pb2_grpc.py", "*.pb.go", "*.g.dart", "*.designer.cs")  # beside what Graphify skips by itself (node_modules, dist, build, lock files)
GENERATED = re.compile(rb"@generated\b|code generated\b.{0,120}\bdo not edit|\bauto-?generated\b", re.I)  # in a file's first lines
SANDBOX = "/usr/bin/sandbox-exec"
PROFILE = ('(version 1)(allow default)(deny network*)(deny file-write*)'
           '(allow file-write* (subpath (param "OUT")) (subpath (param "HOME")) (literal "/dev/null") (literal "/dev/dtracehelper"))')
NO_CODE = ("no code files found", "graph is empty")

_lock = threading.RLock()
_one = threading.Lock()  # one scan at a time, however many projects have a map
_busy = {}               # project -> its running scan ({"proc": Popen or None, "stop": bool})
_installing = False
_install_error = ""
_python = (0.0, None)


# ── Graphify itself ──
def python():
    """A Python that Graphify's locked packages run on, or None. Asked once a minute."""
    global _python
    if time.time() - _python[0] < 60:
        return _python[1]
    found = None
    for major, minor in reversed(PYTHONS):
        path = shutil.which(f"python{major}.{minor}", path=ENV["PATH"])
        if not path:
            continue
        try:
            said = subprocess.run([path, "-I", "-c", "import sys, venv, ensurepip; print(*sys.version_info[:3])"], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            continue
        version = tuple(int(n) for n in said.stdout.split()) if said.returncode == 0 else ()
        if version[:2] == (major, minor) and version != (3, 14, 1):  # networkx refuses 3.14.1
            found = path
            break
    _python = (time.time(), found)
    return found


def installed() -> bool:
    return (TOOL / "ready.json").is_file() and os.access(TOOL / "bin" / "graphify", os.X_OK)


def tool() -> dict:
    """Whether Graphify can be used, and what installing it takes, in words the page shows."""
    out = {"state": "ready", "version": VERSION, "download": DOWNLOAD, "disk": DISK, "why": ""}
    if installed():
        return out
    if _installing:
        return {**out, "state": "installing"}
    if not python():
        return {**out, "state": "no-python", "why": "Graphify needs Python 3.12, 3.13 or 3.14, and the hub found none on this Mac. `brew install python@3.14` adds one."}
    return {**out, "state": "failed" if _install_error else "missing", "why": _install_error}


def install():
    """Put Graphify in its own environment, in the background. Only ever called on the person's yes."""
    global _installing, _install_error
    with _lock:
        if _installing or installed():
            return
        if not python():
            raise Refused(tool()["why"])
        _installing, _install_error = True, ""
    threading.Thread(target=_install, daemon=True, name="graphify-install").start()


def _install():
    global _installing, _install_error
    error = ""
    try:
        shutil.rmtree(TOOL, ignore_errors=True)
        TOOL.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        PRIVATE_HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
        env = {**_env(), "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
        steps = ([python(), "-I", "-m", "venv", str(TOOL)],
                 [str(TOOL / "bin" / "python"), "-I", "-m", "pip", "--isolated", "install", "--quiet", "--no-cache-dir", "--only-binary", ":all:", "--require-hashes",
                  "--index-url", "https://pypi.org/simple", "-r", str(LOCK)])
        for step in steps:
            done = subprocess.run(step, env=env, capture_output=True, text=True, timeout=INSTALL_TIMEOUT)
            if done.returncode != 0:
                error = f"Graphify didn't install: {_last_line(done.stderr or done.stdout)}"
                break
        else:
            _write(TOOL / "ready.json", {"version": VERSION, "at": time.time()})
    except subprocess.TimeoutExpired:
        error = "Graphify didn't install: the download took too long."
    except Exception as stop:  # an install must never take the hub down
        error = f"Graphify didn't install: {type(stop).__name__}: {stop}"
    if error:
        shutil.rmtree(TOOL, ignore_errors=True)
    with _lock:
        _installing, _install_error = False, error
    if not error:
        for name in projects():
            scan(name)


def _env() -> dict:
    """What Graphify and pip run with: made here, not handed down, so nothing of yours (a key, a token) is in it."""
    return {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(PRIVATE_HOME), "CLAUDE_CONFIG_DIR": str(PRIVATE_HOME / ".claude"), "LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8",
            "GRAPHIFY_NO_AUTO_REFRESH": "1", "GRAPHIFY_QUERY_LOG_DISABLE": "1", "GRAPHIFY_VIZ_NODE_LIMIT": "0", "GIT_OPTIONAL_LOCKS": "0", "PYTHONDONTWRITEBYTECODE": "1"}


def _last_line(text: str) -> str:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return (lines[-1] if lines else "it stopped and said nothing").replace(str(HOME), "~")[:240]


def _write(path: Path, data: dict):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    spare = path.with_name(f".{path.name}.{threading.get_ident()}.tmp")
    spare.write_text(json.dumps(data))
    os.replace(spare, path)


# ── a project's map ──
def record(name: str):
    """What is kept of a project's map, or None while it is off."""
    try:
        found = json.loads((ROOT / name / "map.json").read_text())
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) and found.get("on") is True and isinstance(found.get("repos"), dict) else None


def projects() -> list:
    return [p.name for p in sorted(ROOT.iterdir()) if not p.name.startswith(".") and record(p.name)] if ROOT.is_dir() else []


def repos(name: str) -> list:
    listed = STORES / name / "roots.txt"
    return [line for line in (listed.read_text().splitlines() if listed.is_file() else []) if line.strip() and Path(line).is_dir()]


def out_of(name: str, repo: str) -> Path:
    """Where one repo's graph is: its folder's name, and a little of its path, as two repos can have one name."""
    return ROOT / name / f"{re.sub(r'[^A-Za-z0-9._-]+', '-', Path(repo).name).lstrip('.') or 'repo'}-{hashlib.sha256(repo.encode()).hexdigest()[:6]}"


def summary(name: str):
    """The map as the project page shows it: None while off, else its state, when it was made and what stopped it."""
    kept = record(name)
    if not kept:
        return None
    rows = [kept["repos"][r] for r in repos(name) if isinstance(kept["repos"].get(r), dict)]
    made = [r for r in rows if r.get("state") == "ready"]
    failed = [r for r in rows if r.get("why")]
    busy = name in _busy
    if not repos(name) and not busy:
        return {"at": None, "names": 0, "why": "This project's folder isn't on this Mac, so there is nothing to scan.", "refreshing": False, "state": "failed"}
    out = {"at": min((r["at"] for r in made), default=None), "names": sum(r.get("names", 0) for r in made), "why": failed[0]["why"] if failed else "", "refreshing": busy and bool(made)}
    if not installed() and not busy:
        can = tool()
        return {**out, "state": can["state"], "tool": True, "why": can["why"]}  # missing, installing, no-python, or an install that failed
    if failed:  # an older map may still stand, and `at` says from when
        return {**out, "state": "scanning" if busy else "failed"}
    if made:
        return {**out, "state": "ready"}
    return {**out, "state": "scanning" if busy or not rows else "empty"}


def set_on(name: str, body: dict) -> dict:
    """Turn a project's map on or off. `install` is the person's yes to downloading Graphify, asked for on the page."""
    on, yes = body.get("on"), body.get("install", False)
    if not isinstance(on, bool) or not isinstance(yes, bool):
        raise Malformed("Say whether the code map is on or off.")
    if not on:
        remove(name)
        return {"map": None}
    with _lock:
        if not record(name):
            _write(ROOT / name / "map.json", {"on": True, "repos": {}})
    if installed():
        scan(name)
    elif yes:
        install()  # it scans every project that waits once it is in
    return {"map": summary(name)}


def retry(name: str) -> dict:
    """Scan again from nothing: what is left of a scan that failed is not built upon."""
    if not record(name):
        raise Refused("This project's code map is off.")
    if not installed():
        raise Refused(tool()["why"] or "Graphify isn't installed.")
    scan(name, fresh=True)
    return {"map": summary(name)}


def remove(name: str):
    """Off: a running scan is ended, and the graph, its record and the note sessions start with go."""
    with _lock:
        running = _busy.get(name)
        if running:
            running["stop"] = True
            _end(running["proc"])
        note_path(name).unlink(missing_ok=True)
        shutil.rmtree(ROOT / name, ignore_errors=True)


def _end(proc):
    if proc and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass


# ── scanning ──
def scan(name: str, fresh: bool = False) -> bool:
    """Start a scan in the background, unless one runs or nothing can. True when started."""
    with _lock:
        if name in _busy or not record(name) or not installed():
            return False
        _busy[name] = {"proc": None, "stop": False}
        threading.Thread(target=_scan, args=(name, _busy[name], fresh), daemon=True, name=f"codemap-{name}").start()
    return True


def _scan(name: str, job: dict, fresh: bool):
    try:
        with _one:
            for repo in repos(name):
                if job["stop"]:
                    break
                try:
                    row = _scan_repo(name, repo, job, fresh)
                except Exception as stop:  # whatever goes wrong is this map's to say, and never the project's or the hub's
                    row = {"state": "failed", "why": f"The scan stopped: {type(stop).__name__}: {stop}"[:240], "sign": ""}
                with _lock:
                    kept = record(name)
                    if job["stop"] or not kept:
                        break
                    before = kept["repos"].get(repo) or {}
                    if row["state"] == "failed" and before.get("state") == "ready" and (out_of(name, repo) / "graph.json").is_file():
                        row = {**before, "why": row["why"], "sign": row["sign"]}  # the older map still answers
                    kept["repos"][repo] = {**row, "tried": time.time()}
                    _write(ROOT / name / "map.json", kept)
            with _lock:
                if not job["stop"]:
                    tell_sessions(name)
    finally:
        with _lock:
            _busy.pop(name, None)
            if job["stop"]:  # turned off while it ran: whatever it wrote since goes too, unless it was turned on again
                if record(name):
                    scan(name)
                else:
                    shutil.rmtree(ROOT / name, ignore_errors=True)


def _scan_repo(name: str, repo: str, job: dict, fresh: bool) -> dict:
    if off_limits(repo):
        return {"state": "failed", "why": f"{Path(repo).name} is a repo the hub never runs git in, so it isn't mapped.", "sign": ""}
    seen, out = sign(repo), Path(os.path.realpath(out_of(name, repo)))
    if fresh:
        shutil.rmtree(out, ignore_errors=True)
    for folder in (out / "tmp", PRIVATE_HOME):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    command = [str(TOOL / "bin" / "graphify"), "extract", repo, "--code-only"]
    for pattern in (*VENDORED, *left_out(repo)):
        command += ["--exclude", pattern]
    if os.access(SANDBOX, os.X_OK):
        command = [SANDBOX, "-D", f"OUT={out}", "-D", f"HOME={os.path.realpath(PRIVATE_HOME)}", "-p", PROFILE, *command]
    with _lock:
        if job["stop"]:
            return {"state": "failed", "why": "", "sign": seen}
        proc = job["proc"] = subprocess.Popen(command, cwd=out, env={**_env(), "GRAPHIFY_OUT": str(out), "TMPDIR": str(out / "tmp")}, stdin=subprocess.DEVNULL,
                                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True)
    try:
        said, wrong = proc.communicate(timeout=SCAN_TIMEOUT)
    except subprocess.TimeoutExpired:
        _end(proc)
        proc.communicate()
        return {"state": "failed", "why": f"The scan took longer than {SCAN_TIMEOUT // 60} minutes, so it was stopped.", "sign": seen}
    finally:
        shutil.rmtree(out / "tmp", ignore_errors=True)
    if proc.returncode != 0:
        if any(words in (said + wrong).lower() for words in NO_CODE):
            shutil.rmtree(out, ignore_errors=True)  # Graphify leaves the graph of code that is gone
            return {"state": "empty", "sign": seen}
        return {"state": "failed", "why": _last_line(wrong or said), "sign": seen}
    try:
        names = len(json.loads((out / "graph.json").read_text())["nodes"])
    except (OSError, ValueError, KeyError, TypeError):
        return {"state": "failed", "why": "Graphify finished, but left no graph that can be read.", "sign": seen}
    return {"state": "ready", "at": time.time(), "names": names, "sign": seen}


def _git(repo: str, *args) -> str:
    """Git, read only to the letter: without this, `git status` writes a fresher index into the repo it looks at."""
    command = ["git", "-C", repo, *args]
    if refused_vcs(command, None):
        return ""
    return subprocess.run(command, env={**ENV, "GIT_OPTIONAL_LOCKS": "0"}, capture_output=True, text=True, errors="replace", timeout=60).stdout


def left_out(repo: str) -> list:
    """Files to leave out that only their content shows: ones that say at the top that a program wrote them, and the
    memory kit's own scripts, which the hub put in the repo and which say nothing about the project."""
    out = []
    for path in _git(repo, "grep", "-lIiE", "@generated|do not edit|auto-?generated").splitlines()[:2000]:
        try:
            with open(Path(repo) / path, "rb") as file:
                if GENERATED.search(b"\n".join(file.read(2000).splitlines()[:8])):
                    out.append(path)
        except OSError:
            pass
    try:
        ours = [line for line in (KIT / "kit-files.txt").read_text().splitlines() if line.endswith(".py")]
    except OSError:
        ours = []
    for path in ours:
        try:
            if b"memory" in (Path(repo) / path).read_bytes():  # a file of the same name that is yours stays in the map
                out.append(path)
        except OSError:
            pass
    return out[:400]


def sign(repo: str) -> str:
    """What the code looks like now, as one short text: the commit, and every changed file with its size and time."""
    seen = hashlib.sha256(_git(repo, "rev-parse", "HEAD").encode())
    for row in _git(repo, "status", "--porcelain", "-z", "-uall").split("\0"):
        seen.update(row.encode(errors="replace"))
        try:
            found = os.stat(Path(repo) / row[3:])
            seen.update(f"{found.st_size} {found.st_mtime_ns}".encode())
        except (OSError, ValueError):
            pass
    return seen.hexdigest()[:16]


def look(now=None):
    """One look at every map: scan the ones whose code changed since, and take away those whose project is gone."""
    now = now or time.time()
    for name in projects():
        if STORES.is_dir() and not (STORES / name).exists():
            remove(name)
            continue
        kept = record(name)
        if not kept or not installed() or name in _busy:
            continue
        for repo in repos(name):
            row = kept["repos"].get(repo) or {}
            if not row or (now - row.get("tried", 0) >= REST and not off_limits(repo) and sign(repo) != row.get("sign")):
                scan(name)
                break


def watch():
    """In the background for as long as the server runs."""
    def loop():
        while True:
            try:
                look()
            except Exception as error:  # never let the watcher die on one bad folder
                print(f"error: code maps: {type(error).__name__}: {error}", flush=True)
            time.sleep(LOOK_EVERY)
    threading.Thread(target=loop, daemon=True, name="codemaps").start()


# ── the Code map tab: the same graph, read by the hub itself ──
TOO_BIG = 150_000_000  # bytes of graph the hub won't hold in memory for a page; sessions' look-ups still work
SHOWN, EACH, IN_FILE = 12, 12, 40
DRAWN = 120            # dots in one drawing: more than this is a blot, not a graph
USES = ("calls", "indirect_call", "imports", "imports_from", "re_exports", "references", "inherits", "uses")  # one file leaning on another
_read = {}             # graph file -> (its time and size, what index() made of it), the last few


def index(path: Path):
    """One repo's graph, sorted for look-ups: its named things, its files, and who calls whom. None when it can't be read."""
    try:
        found = os.stat(path)
        stamp = (found.st_mtime_ns, found.st_size)
        with _lock:
            if path in _read and _read[path][0] == stamp:
                return _read[path][1]
        if found.st_size > TOO_BIG:
            return None
        graph = json.loads(path.read_text())
        names, files, callers, calls, file_of, pairs, between = {}, {}, {}, {}, {}, set(), {}
        for node in graph["nodes"]:
            file = node.get("source_file")
            if node.get("file_type") != "code" or not isinstance(file, str) or not isinstance(node.get("label"), str):
                continue
            files.setdefault(file, [])
            file_of[node["id"]] = file
            if node["label"] == Path(file).name:  # the file itself
                continue
            names[node["id"]] = {"name": node["label"][:200], "file": file, "line": _line(node.get("source_location"))}
            files[file].append(node["id"])
        for link in graph.get("links") or []:
            one, other = link.get("source"), link.get("target")
            a, b = file_of.get(one), file_of.get(other)
            if a and b and a != b and link.get("relation") in USES:
                between[a, b] = between.get((a, b), 0) + 1
            if link.get("relation") in ("calls", "indirect_call") and one != other and other in names:
                where = {"name": names[one]["name"] if one in names else link.get("source_file") or "", "file": link.get("source_file") or "", "line": _line(link.get("source_location"))}
                callers.setdefault(other, []).append(where)
                if one in names:
                    calls.setdefault(one, []).append(names[other])
                    pairs.add((one, other))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    made = {"names": names, "files": files, "callers": callers, "calls": calls, "pairs": pairs, "between": between}
    with _lock:
        _read[path] = (stamp, made)
        while len(_read) > 4:
            _read.pop(next(iter(_read)))
    return made


def _line(text) -> int:
    match = re.match(r"L(\d+)", text or "")
    return int(match[1]) if match else 0


def _told(repo: str) -> bool:
    """Whether the kit in this repo is new enough to tell its sessions about a map."""
    try:
        return "def code_map(" in (Path(repo) / "scripts" / "memory_context.py").read_text(errors="replace")
    except OSError:
        return False


def page(name: str) -> dict:
    """The tab: whether the map is on, how each repo's scan went, and the two lists that say where a codebase's weight is."""
    kept, rows = record(name), []
    for repo in repos(name):
        row = ((kept or {}).get("repos") or {}).get(repo) or {}
        out = {"name": Path(repo).name, "state": row.get("state") or "", "at": row.get("at"), "why": row.get("why") or "", "told": _told(repo), "off_limits": bool(off_limits(repo)), "files": 0, "names": 0, "biggest": [], "used": []}
        if out["state"] == "ready" and not (out_of(name, repo) / "graph.json").is_file():
            out["state"] = ""  # being made again
        made = index(out_of(name, repo) / "graph.json") if out["state"] == "ready" else None
        if made:
            used = sorted(made["callers"].items(), key=lambda item: (-len(item[1]), made["names"][item[0]]["name"]))[:SHOWN]
            out.update(files=len(made["files"]), names=len(made["names"]), used=[{**made["names"][key], "n": len(by)} for key, by in used],
                       biggest=[{"file": file, "n": len(ids)} for file, ids in sorted(made["files"].items(), key=lambda item: (-len(item[1]), item[0]))[:SHOWN] if ids])
        rows.append(out)
    return {"map": summary(name), "graphify": tool(), "repos": rows}


def _search(name: str, asked):
    """Names and files that hold these words, best first, across the project's repos; and how many repos could be read.
    Written as Graphify writes one, `name()` or `.method()`, it means that name alone, however short."""
    said = str(asked or "").strip().lower()
    words, whole = said.strip(".").removesuffix("()"), said.endswith("()") or len(said) == 1  # a class has no brackets: one letter can only be a whole name
    if not (1 if whole else 2) <= len(words) <= 200:
        raise Malformed("Type a name or a file.")
    hits, files, read = [], [], 0
    for at, repo in enumerate(repos(name) if record(name) else []):
        made = index(out_of(name, repo) / "graph.json")
        if not made:
            continue
        read += 1
        here = (made, Path(repo).name, at)
        for key, row in made["names"].items():
            plain = row["name"].lower().strip(".").removesuffix("()")
            if plain == words if whole else words in plain:
                hits.append(((plain != words, not plain.startswith(words), -len(made["callers"].get(key, [])), plain, row["file"], row["line"], str(key)), key, here))
        for file in made["files"] if not whole else ():
            if said in file.lower():
                files.append(((file.lower() != said, not file.lower().endswith(said), len(file), file), file, here))
    hits.sort(key=lambda hit: (hit[0], hit[2][2]))
    files.sort(key=lambda hit: (hit[0], hit[2][2]))
    return hits, files, read


def find(name: str, asked) -> dict:
    """What the code calls by this name, with who calls it and what it calls; and the files whose path holds it."""
    hits, files, read = _search(name, asked)
    return {"read": read, "total": len(hits), "total_files": len(files),
            "names": [{**made["names"][key], "repo": here, "callers": made["callers"].get(key, [])[:EACH], "callers_n": len(made["callers"].get(key, [])),
                       "calls": made["calls"].get(key, [])[:EACH], "calls_n": len(made["calls"].get(key, []))} for _, key, (made, here, _) in hits[:SHOWN]],
            "files": [{"file": file, "repo": here, "n": len(made["files"][file]), "names": sorted((made["names"][key] for key in made["files"][file]), key=lambda row: row["line"])[:IN_FILE]}
                      for _, file, (made, here, _) in files[:SHOWN]]}


def graph(name: str, asked=None, at=None) -> dict:
    """The map as dots and lines. Three views: every file and which leans on which; one file's names and what they touch;
    one name with who calls it and what it calls. `asked` is words to look up (the best match is drawn), `at` a dot of an
    earlier drawing: "f:<repo>:<path>" or "n:<repo>:<id>". At most DRAWN dots, the most connected; `total` says of how many."""
    listed = repos(name) if record(name) else []
    if not at and asked:
        hits, files, _ = _search(name, asked)
        exact = files and not files[0][0][0]
        if exact or (files and (not hits or (hits[0][0][0] and not files[0][0][1]))):
            at = f"f:{files[0][2][2]}:{files[0][1]}"
        elif hits:
            at = f"n:{hits[0][2][2]}:{hits[0][1]}"
        else:
            return {"view": "none", "nodes": [], "links": [], "total": 0}
    if not at:
        nodes, links = {}, []
        for n, repo in enumerate(listed):
            made = index(out_of(name, repo) / "graph.json")
            for file, ids in (made["files"] if made else {}).items():
                nodes[f"f:{n}:{file}"] = {**_file_dot(n, file, len(ids)), "repo": Path(repo).name}
            links += [(f"f:{n}:{a}", f"f:{n}:{b}", count) for (a, b), count in (made["between"] if made else {}).items()]
        return {"view": "files", **_drawing(nodes, links)}
    kind, _, rest = str(at).partition(":")
    n, _, key = rest.partition(":")
    made = index(out_of(name, listed[int(n)]) / "graph.json") if n.isdigit() and int(n) < len(listed) else None
    if not made or (key not in made["files"] if kind == "f" else key not in made["names"]):
        raise Refused("That is no longer in the map. Look it up again.")
    n = int(n)
    middle = set(made["files"][key]) if kind == "f" else {key}
    near = {end for pair in made["pairs"] if middle & set(pair) for end in pair} | middle
    nodes = {f"n:{n}:{one}": {"id": f"n:{n}:{one}", "label": made["names"][one]["name"], "file": made["names"][one]["file"], "line": made["names"][one]["line"], "n": len(made["callers"].get(one, [])),
                              "group": made["names"][one]["file"], "in": kind == "n" and one in middle} for one in near}
    links = [(f"n:{n}:{a}", f"n:{n}:{b}", 1) for a, b in made["pairs"] if a in near and b in near and (kind == "n" or a in middle or b in middle)]
    home = key if kind == "f" else made["names"][key]["file"]
    return {"view": "file" if kind == "f" else "name", "at": f"{kind}:{n}:{key}", "file": home, "file_at": f"f:{n}:{home}", "name": made["names"][key]["name"] if kind == "n" else "", **_drawing(nodes, links)}


def _file_dot(n: int, file: str, count: int) -> dict:
    parent = str(Path(file).parent)
    return {"id": f"f:{n}:{file}", "label": Path(file).name, "file": file, "line": 0, "n": count, "group": "/" if parent == "." else parent, "in": False}


def _drawing(nodes: dict, links: list) -> dict:
    """The dots worth drawing, the asked-for name and then the most connected first, and the lines between those. Each
    dot says how many it uses and is used by, drawn or not."""
    weight = {}
    for one in nodes.values():
        one.update(uses=0, used=0)
    for a, b, count in links:
        nodes[a]["uses"] += 1
        nodes[b]["used"] += 1
        weight[a] = weight.get(a, 0) + count
        weight[b] = weight.get(b, 0) + count
    kept = sorted(nodes, key=lambda one: (not nodes[one]["in"], -weight.get(one, 0), -nodes[one]["n"], one))
    kept = set(kept[:DRAWN])
    return {"nodes": [nodes[one] for one in sorted(kept)], "links": [{"a": a, "b": b, "n": count} for a, b, count in sorted(links) if a in kept and b in kept], "total": len(nodes)}


# ── what sessions are given ──
SCRIPT = """#!/bin/sh
# Made by Context Hub: look-ups in this project's code map. Reads the map and changes nothing.
use() {{ echo "usage: map outline <file> | callers <function> | affected <function or file>" >&2; exit 2; }}
case "${{1:-}}" in outline|callers|affected) ;; *) use ;; esac
case "${{2:-}}" in ''|-*) use ;; esac
{env}
said=4
for graph in {place}/*/graph.json; do
  [ -f "$graph" ] || continue
  {graphify} "$1" "$2" --graph "$graph" && said=0
done
exit $said
"""


def note_path(name: str) -> Path:
    return NOTES / f"{name}--{SOCKET_NAME}.json"  # named after this hub too: a second instance never touches the installed one's


def tell_sessions(name: str):
    """Write the `map` script and tell the kit's start hook where it is, while there is a graph to ask; else take both away.
    The kit writes the sentence itself: this file only says where the script is and when the map was made."""
    kept, script = record(name), ROOT / name / "map"
    made = [row["at"] for repo, row in (kept or {"repos": {}})["repos"].items() if row.get("state") == "ready" and (out_of(name, repo) / "graph.json").is_file()]
    if not made:
        script.unlink(missing_ok=True)
        note_path(name).unlink(missing_ok=True)
        return
    script.write_text(SCRIPT.format(env="\n".join(f"export {key}={shlex.quote(value)}" for key, value in _env().items()), place=shlex.quote(str(ROOT / name)), graphify=shlex.quote(str(TOOL / "bin" / "graphify"))))
    script.chmod(0o700)
    _write(note_path(name), {"map": str(script), "made": time.strftime("%Y-%m-%d %H:%M", time.localtime(min(made)))})
