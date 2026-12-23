"""What a session is doing right now, for the 3-second poll: the tool it runs, when its turn started, a finer status
for the orb, an error when Claude is gone or the API gave up, how full its context is, what it changed in its folder,
and the ports its processes listen on. Also what acts on that: Clear, Stop a port, Peek and its answer.

Everything here is cheap on the poll. Hook events are one small file. Transcripts are read from where the last read
stopped. git and lsof run in the background and the poll takes the last answer they gave, so a slow folder never
slows the page. What can't be known is left out (null), and never shown as working.
"""
import calendar, hashlib, json, os, re, signal, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hub_base import ENV, HOME, HUB_PROJECT, Refused, run

SEARCHING = {"Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch", "ToolSearch", "NotebookRead"}
RETRY_FRESH = 120  # an API retry older than this, with nothing after it, is no longer "retrying"
STALE_WORKING = 600  # a "working" with no hook this long, while Claude says it isn't busy, is no longer working
TAIL = 2_000_000  # the first read of a long transcript starts this far from its end: only the latest turn matters here
LAST_TEXT = 6000


# ── hook events ──
def event_path(sid: str) -> Path:
    import hub_data as hub
    return hub.EVENTS / f"{sid}.json"


def read_event(sid: str) -> dict:
    try:
        value = json.loads(event_path(sid).read_text())
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def change_event(sid: str, change):
    """The hook's own read-change-write, under its lock, so a Clear never undoes an event that lands at the same time."""
    import fcntl
    path = event_path(sid)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.parent / f".{sid}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            event = json.loads(path.read_text())
        except (OSError, ValueError):
            event = {}
        change(event)
        spare = path.parent / f".{sid}.clear"
        spare.write_text(json.dumps(event))
        os.replace(spare, path)


# ── transcripts, read from where the last read stopped ──
_tracks, _track_lock = {}, threading.Lock()


def _fresh(path: str) -> dict:
    return {"path": path, "offset": 0, "used": None, "model": "", "retry": None, "said": "", "said_at": "", "prompt_at": "", "last_at": ""}


def _absorb(track: dict, raw: bytes):
    try:
        entry = json.loads(raw)
    except ValueError:
        return
    if not isinstance(entry, dict) or entry.get("isSidechain"):
        return
    kind, at = entry.get("type"), str(entry.get("timestamp", ""))
    if kind == "system":
        if entry.get("subtype") == "api_error":
            error = entry.get("error") if isinstance(entry.get("error"), dict) else {}
            track["retry"] = {"at": at, "said": str(error.get("formatted") or error.get("message") or "")[:200],
                              "attempt": entry.get("retryAttempt"), "of": entry.get("maxRetries")}
        elif entry.get("subtype") == "compact_boundary":
            track["used"] = None  # the next reply says how much the summary takes
        return
    if kind not in ("user", "assistant"):
        return
    track["last_at"], track["retry"] = at, None
    message = entry.get("message") or {}
    if kind == "user":
        content = message.get("content")
        if isinstance(content, str) or (isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "text" for b in content)):
            if not entry.get("isMeta"):
                track["prompt_at"] = at
        return
    usage = message.get("usage") if isinstance(message.get("usage"), dict) else None
    if usage:
        parts = [usage.get(k) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")]
        track["used"] = sum(p for p in parts if isinstance(p, int))
    track["model"] = str(message.get("model") or track["model"])
    content = message.get("content")
    if isinstance(content, list):
        text = "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict) and b.get("type") == "text").strip()
        if text and not text.startswith("<"):
            track["said"], track["said_at"] = text[-LAST_TEXT:], at


def track_of(sid: str, transcript) -> dict:
    """What the transcript says about the latest turn. Reads only what was added since the last poll."""
    if transcript is None:
        return _fresh("")
    path = str(transcript)
    try:
        size = os.stat(path).st_size
    except OSError:
        return _fresh(path)
    with _track_lock:
        track = _tracks.get(sid)
        if track is None or track["path"] != path or size < track["offset"]:
            track = _tracks[sid] = _fresh(path)
            track["offset"] = max(0, size - TAIL)
            track["skip"] = track["offset"] > 0  # starting mid-file: the first line is a fragment
        if size > track["offset"]:
            with open(path, "rb") as handle:
                handle.seek(track["offset"])
                chunk = handle.read()
            end = chunk.rfind(b"\n")
            if end >= 0:
                lines = chunk[:end].split(b"\n")
                if track.pop("skip", False):
                    lines = lines[1:]
                for raw in lines:
                    _absorb(track, raw)
                track["offset"] += end + 1
        return dict(track)


def forget(sid: str):
    with _track_lock:
        _tracks.pop(sid, None)
    _changes.pop(sid, None)
    _orbs.pop(sid, None)


def context_limit(model: str, used) -> int:
    """The window a model reads: 1M for the current families, 200K for Haiku 4.5 and older models."""
    match = re.search(r"(opus|sonnet|haiku|fable|mythos)-(\d+)(?:-(\d{1,2})(?!\d))?", model or "")
    big = True
    if match:
        family, major, minor = match[1], int(match[2]), int(match[3] or 0)
        big = family in ("fable", "mythos") or major >= 5 or (family in ("opus", "sonnet") and major == 4 and minor >= 6)
    elif re.search(r"claude-3", model or ""):
        big = False
    limit = 1_000_000 if big else 200_000
    return 1_000_000 if isinstance(used, int) and used > limit else limit


# ── processes: one ps per poll ──
def processes() -> dict:
    """Every process's children: one ps for the whole poll."""
    children = {}
    for row in run("ps", "-axo", "pid=,ppid=", timeout=10).stdout.splitlines():
        parts = row.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
    return children


def commands_of(pids) -> dict:
    """{pid: its command line} for a few processes (the panes), in one ps."""
    pids = [str(p) for p in pids if p]
    if not pids:
        return {}
    out = {}
    for row in run("ps", "-ww", "-o", "pid=,args=", "-p", ",".join(pids), timeout=10).stdout.splitlines():
        parts = row.strip().split(None, 1)
        if parts and parts[0].isdigit():
            out[int(parts[0])] = parts[1] if len(parts) > 1 else ""
    return out


def waiting_on_claude(command: str) -> bool:
    """A pane's shell still running `claude …; exec zsh -l` as given (sh -c or zsh -c), not yet the shell it ends in."""
    words = command.split(None, 2)
    return len(words) >= 2 and words[1] == "-c" and "claude" in command


def tree_of(root: int, children: dict) -> set:
    seen, stack = set(), [root]
    while stack:
        pid = stack.pop()
        if pid not in seen:
            seen.add(pid)
            stack += children.get(pid, [])
    return seen


# ── what runs in the background: git and lsof answer the next poll, never this one ──
_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="hub-status")
_changes, _pending, _bg_lock = {}, set(), threading.Lock()
_listening = {"at": 0.0, "ports": {}, "busy": False}
CHANGES_TTL, CHANGES_TTL_IDLE, PORTS_TTL = 15, 300, 4


def _refresh_changes(sid: str, folder: str, stamp):
    import hub_diff
    try:
        value = hub_diff.numstat(folder)
    except Exception as error:  # a folder git can't read shows no changes, and says so in the log once
        print(f"error: changes of {sid}: {type(error).__name__}: {error}", flush=True)
        value = None
    with _bg_lock:
        _changes[sid] = (stamp, value, time.time())
        _pending.discard(sid)


def changes_of(sid: str, folder: str, stamp, alive: bool):
    """{added, removed, files} for the session's folder, as of the last background count. None until the first."""
    with _bg_lock:
        known = _changes.get(sid)
        old = known is None or known[0] != stamp or time.time() - known[2] > (CHANGES_TTL if alive else CHANGES_TTL_IDLE)
        if old and sid not in _pending and folder:
            _pending.add(sid)
            _pool.submit(_refresh_changes, sid, folder, stamp)
    return known[1] if known else None


def listening_now() -> dict:
    """{pid: {ports}} for every TCP socket listening on this Mac that lsof lets this user see."""
    found, pid = {}, None
    for line in run("lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpn", timeout=10).stdout.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            pid = int(line[1:])
        elif line.startswith("n") and pid:
            port = line.rsplit(":", 1)[-1]
            if port.isdigit():
                found.setdefault(pid, set()).add(int(port))
    return found


def _refresh_listening():
    try:
        ports = listening_now()
    except (OSError, subprocess.SubprocessError):
        ports = None
    with _bg_lock:
        if ports is not None:
            _listening["ports"] = ports
        _listening["at"], _listening["busy"] = time.time(), False


def listening() -> dict:
    with _bg_lock:
        if time.time() - _listening["at"] > PORTS_TTL and not _listening["busy"]:
            _listening["busy"] = True
            _pool.submit(_refresh_listening)
        return _listening["ports"]


def owned(pane: int, claude: int, children: dict) -> set:
    """What a session may stop: its pane's processes, but never the pane's shell, Claude itself, or this hub."""
    return tree_of(pane, children) - {pane, claude, os.getpid()} if pane else set()


def ports_of(pane: int, claude: int, children: dict) -> list:
    if not pane:
        return []
    table = listening()
    return sorted({port for pid in owned(pane, claude, children) for port in table.get(pid, ())})


# ── the poll: one session's live fields ──
def iso_epoch(text: str):
    """A transcript's timestamp (UTC, ISO 8601) as epoch seconds."""
    try:
        return calendar.timegm(time.strptime(text[:19], "%Y-%m-%dT%H:%M:%S")) if text else None
    except ValueError:
        return None


_orbs = {}  # the last orb each session showed, for a finish held back a moment (Settle)


def orb_of(state: str, event: dict, track: dict, live: dict = None) -> str:
    """What a working Claude is doing, finer than working: retrying (the API, on its screen or in the transcript),
    compacting, background (its turn ended, its agents run on), searching or using (a tool of this turn runs), reasoning
    (it thinks: the spinner says "thinking"), or working (it writes, or nothing finer is known)."""
    live = live or {}
    if state == "error":
        return "retrying"
    if state == "needs":
        return "waiting"
    if state != "working":
        return "idle"
    retry = track.get("retry")
    if live.get("retry") or (retry and (iso_epoch(retry["at"]) or 0) > time.time() - RETRY_FRESH):
        return "retrying"
    if event.get("compacting"):
        return "compacting"
    if live.get("background"):
        return "background"
    tool = event.get("tool") if isinstance(event.get("tool"), dict) else None
    if tool and not tool.get("done") and (tool.get("since") or 0) >= (event.get("turn") or 0):
        return "searching" if tool.get("tool") in SEARCHING else "using"
    if live.get("thinking"):
        return "reasoning"
    return "working"


def activity_of(event: dict, background: bool = False):
    if background:  # what the background agent does now, else what it was started to do
        sub = event.get("sub") if isinstance(event.get("sub"), dict) else None
        if sub and sub.get("tool") and not sub.get("done"):
            return {"tool": str(sub["tool"]), "target": str(sub.get("target") or ""), "since": sub.get("since")}
        about = next(iter((event.get("background") or {}).values()), "")
        return {"tool": "Agent", "target": str(about), "since": event.get("at")}
    tool = event.get("tool") if isinstance(event.get("tool"), dict) else None
    if not tool or not tool.get("tool") or (tool.get("since") or 0) < (event.get("turn") or 0):
        return None  # a tool from an earlier turn isn't this turn's
    return {"tool": str(tool["tool"]), "target": str(tool.get("target") or ""), "since": tool.get("since")}


GONE = "Claude stopped while it was working, and its process is gone."


def error_of(event: dict, claude_alive: bool, pane_alive: bool) -> str:
    """One plain sentence when the session failed, or nothing. A Clear after the failure hides it."""
    if (event.get("cleared") or 0) >= (event.get("at") or 0):
        return ""
    if event.get("state") == "error":
        failure = event.get("failure") or {}
        said = str(failure.get("details") or failure.get("error") or event.get("message") or "").strip()
        return f"The API stopped this turn: {said.rstrip('.')}." if said else "The API stopped this turn with an error."
    if pane_alive and not claude_alive and event.get("state") in ("working", "needs"):
        return GONE
    return ""


def enrich(row: dict, meta: dict, transcript, pane_pid: int, claude_pid: int, children: dict):
    """Adds the data contract's fields to a session row whose state is already decided."""
    sid = meta["id"]
    event = read_event(sid) if meta.get("kind") == "claude" else {}
    track = track_of(sid, transcript) if meta.get("kind") == "claude" else _fresh("")
    state = row.get("state")
    live = row.pop("live", None) or {}
    row["activity"] = activity_of(event, live.get("background") and state == "working") if meta.get("kind") == "claude" else None
    turn = event.get("turn") or iso_epoch(track.get("prompt_at"))
    row["turn"] = {"since": turn} if state == "working" and turn else None
    row["orb"] = _orbs.get(sid, "working") if live.get("held") else orb_of(state, event, track, live)
    _orbs[sid] = row["orb"]
    row["changedAt"] = event.get("at") or None  # when the hooks last spoke: the attention order puts the newest change first
    row["neededAt"] = event.get("needed") or None  # when it last needed you: a done mark older than this is stale
    used = track.get("used")
    row["context"] = {"used": used, "limit": context_limit(track.get("model") or "", used)} if isinstance(used, int) and used > 0 else None
    folder = meta.get("folder") or meta.get("repo") or ""
    try:
        stamp = event_path(sid).stat().st_mtime_ns
    except OSError:
        stamp = 0
    row["changes"] = None if meta.get("project") == HUB_PROJECT else changes_of(sid, folder, stamp, bool(row.get("alive")))  # a hub session works in the home folder, not a repo
    row["ports"] = ports_of(pane_pid, claude_pid, children) if row.get("alive") else []
    if state == "working" and row["orb"] == "retrying":
        retry = live.get("retry") or track.get("retry") or {}
        row["retry"] = {"said": retry.get("said", ""), "attempt": retry.get("attempt"), "of": retry.get("of")}


# ── acting on it ──
def clear(sid: str):
    """Clear a failed state: what failed stays in the transcript, the session reads as idle again."""
    import hub_data as hub
    hub.session_meta(sid)
    now = time.time()
    change_event(sid, lambda e: (e.update(cleared=now, at=now, failure=None, compacting=None, asks={}), e.update(state="finished") if e.get("state") in ("error", "working", "needs") else None))
    return {"ok": True}


def stop_port(sid: str, body: dict):
    """Stop what listens on one port, only when it is a process this session started. Asked first, in the page."""
    import hub_data as hub
    meta = hub.session_meta(sid)
    port = (body or {}).get("port")
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        raise Refused("Say which port to stop.")
    panes = dict(r.split() for r in hub.tmux("list-panes", "-t", f"hub-{sid}", "-F", "#{session_name} #{pane_pid}").stdout.splitlines() if len(r.split()) == 2)
    pane = int(panes.get(f"hub-{sid}", 0) or 0)
    if not pane:
        raise Refused("That session has ended.")
    children = processes()
    info = hub.claude_info(pane, children) if meta.get("kind") == "claude" else None
    mine = owned(pane, int((info or {}).get("pid") or 0), children)
    table = listening_now()
    targets = sorted(pid for pid in mine if port in table.get(pid, ()))
    if not targets:
        raise Refused(f"Nothing this session started listens on :{port}.")
    for pid in targets:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    end = time.time() + 3
    while time.time() < end and any(_alive(pid) for pid in targets):
        time.sleep(0.1)
    for pid in targets:
        if _alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    with _bg_lock:
        _listening["at"] = 0.0  # the next poll asks again
    return {"stopped": targets}


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # a child that exited and wasn't reaped is gone too
        os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        pass
    return run("ps", "-o", "stat=", "-p", str(pid)).stdout.strip()[:1] not in ("", "Z")


# ── peek: the last reply or question, and an answer without opening the session ──
REPLY_OPTION = re.compile(r"^\s*(\d{1,2})[.)]\s+(.+?)\s*$")
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][0-9A-B]")
OPTION_ROW = re.compile(r"^( *)(\d{1,2})[.)] +(\S.*?)\s*$")
RULE = re.compile(r"^\s*[─━▔]{6,}\s*$")  # a solid rule: the top of a dialog, or what sets "Chat about this" apart
DASHES = re.compile(r"^\s*╌{6,}\s*$")  # a dashed rule inside a dialog, round a command or a plan
# The line that opens a question. Up to Claude Code 2.1.330 its steps carry boxes ("← ☒ Layout  ☐ Parts  ✔ Submit →").
# 2.1.346 writes "Ask" and the steps after it, a ✔ on each one answered ("Ask  Layout ✔   Parts   Submit"), or "Ask · Colour" for one.
TAB_ROW = re.compile(r"^\s*(?:←\s+)?[☐☒] \S|^ {1,3}Ask(?: · |  +)\S")
ASK_ROW = re.compile(r"^ {1,3}Ask( · |  +)(\S.*?)\s*$")
TAB_ITEM = re.compile(r"([☐☒✔]) (.+?)(?=\s{2,}|\s*→|\s*$)")
CHECKBOX = re.compile(r"^\[([ ✔✓xX×])\]\s*(.*)$")
TYPE_SOMETHING = re.compile(r"^Type something(?: else)?\.?$")
PLAN_FEEDBACK = "shift+tab to approve with this feedback"


def _plain(pane: str):
    raw = (pane or "").splitlines()[-80:]
    return raw, [ANSI.sub("", line).replace("\xa0", " ").rstrip() for line in raw]


def _steps_in(line: str) -> list:
    """The questions a tab row names, in order, with which are answered and which one is the Submit at the end."""
    ask = ASK_ROW.match(line)
    if not ask:
        return [{"label": label.strip(), "done": mark == "☒"} | ({"submit": True} if mark == "✔" else {}) for mark, label in TAB_ITEM.findall(line)]
    names = [ask[2]] if ask[1] == " · " else re.split(r" {2,}", ask[2])
    steps = [{"label": re.sub(r" ✔$", "", name).strip(), "done": name.endswith("✔")} for name in names]
    if len(steps) > 1 and steps[-1]["label"] == "Submit":
        steps[-1]["submit"] = True
    return steps


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _current_tab(raw: str, steps: list):
    """The step drawn on a coloured background in the tab row: the question on screen. Only colours say it."""
    lit, on = "", False
    for index, part in enumerate(re.split(r"\x1b\[([0-9;]*)m", raw)):
        if index % 2:
            codes = part.split(";") if part else ["0"]
            at = 0
            while at < len(codes):
                code = codes[at]
                if code in ("0", "") or code in ("49", "27"):
                    on = False
                elif code == "7":
                    on = True
                elif code == "48":
                    on, at = True, at + (2 if codes[at + 1:at + 2] == ["5"] else 4)
                elif code.isdigit() and (40 <= int(code) <= 47 or 100 <= int(code) <= 107):
                    on = True
                elif code == "38":
                    at += 2 if codes[at + 1:at + 2] == ["5"] else 4
                at += 1
        elif on:
            lit += part
    lit = lit.strip(" ☐☒✔")
    return next((i for i, step in enumerate(steps) if lit and step["label"] == lit), None)


def _paragraph_above(lines: list, at: int, stop_at_rule=True) -> tuple:
    """The block of non-blank lines that ends just above line `at`: (first line's index, its lines)."""
    j = at - 1
    while j >= 0 and not lines[j].strip():
        j -= 1
    end = j
    while j >= 0 and lines[j].strip() and not RULE.match(lines[j]) and not DASHES.match(lines[j]) and not TAB_ROW.match(lines[j]):
        j -= 1
    return j + 1, [line.strip() for line in lines[j + 1:end + 1]]


BAR = re.compile(r"^ │(?: |$)")  # Claude Code 2.1.357 draws a bar beside a command of several lines, and a hook's words
CUT = re.compile(r"^\s*↑ (\d+) more lines?\s*$")  # under the options: the top of the prompt didn't fit on the screen


def _unbar(line: str) -> str:
    return " " + line[3:] if BAR.match(line) else line


def _cut_of(lines: list, top: int, end: int):
    """A prompt taller than the screen: {"total", "run", "after"}, or None when all of it shows. Claude Code draws its end
    and says how many lines are above ("↑ 42 more lines"). How many show changes with the rows under the prompt (helpers
    at work, words typed) and the window's size; the total and the end don't. `run` is what shows of the command,
    `after` a hook's words under it."""
    at = next((j for j in range(end, len(lines)) if CUT.match(lines[j])), None)
    if at is None:
        return None
    marks = [j for j in range(top) if DASHES.match(lines[j])]
    split = marks[-1] if marks else top
    start = marks[-2] + 1 if len(marks) > 1 else 0  # only the heading over the command may be what didn't fit
    said = lambda some: "\n".join(_unbar(line)[1:].rstrip() for line in some).strip("\n")
    return {"total": at + int(CUT.match(lines[at])[1]), "run": said(lines[start:split]) if marks else "",
            "after": said(lines[split + 1:top] if marks else lines[:top])}


def whole_ask(dialog, event: dict):
    """A permission cut off at the top of the screen, with the whole of its command from Claude's own hook
    (hub_event.prompts_after). Only a command that ends in what the screen shows, and only when a single one does: a
    command is never guessed. `cut.sure` says how well it is known, for its sign: "whole", "end" (no command from the
    hook: its last lines and its length tell it apart) or "shown" (more than one fits: all that shows must be the same)."""
    cut = (dialog or {}).get("cut")
    if not cut or dialog.get("kind") != "permission":
        return dialog
    squeeze = lambda text: "".join(str(text or "").split())
    end = squeeze(cut["run"])
    fits = {p["run"]: p for p in (event or {}).get("prompts") or []
            if isinstance(p, dict) and isinstance(p.get("run"), str) and end and squeeze(p["run"]).endswith(end)}
    if len(fits) != 1:
        cut["sure"] = "shown" if fits else "end"
        return dialog
    run, found = next(iter(fits.items()))
    cut.update(sure="whole", key=hashlib.sha256(run.encode()).hexdigest())
    shown = run if len(run) <= WHOLE_MOST else run[:WHOLE_MOST] + f"\n… {len(run) - WHOLE_MOST} more characters"
    say = found.get("say") or "Run a command"
    dialog["detail"] = shown + ("\n\n" + cut["after"] if cut["after"] else "")
    dialog["wants"] = {"say": say, "run": shown, "from": "", "kind": "command", "title": short(say, 120)}
    dialog["shown"] = {"whole": False}  # not all of it was on the screen: answered in the chat only, as before
    return dialog


WHOLE_MOST = 12000


def _detail_above(lines: list, top: int) -> str:
    """What a dialog shows above its question: a permission's command or diff, a plan. From its top rule down."""
    kept, j, crossed = [], top - 1, False
    while j >= 0 and len(kept) < 200:
        line = lines[j]
        if RULE.match(line):
            if any(k.strip() for k in kept) or crossed:
                break
            crossed = True
        elif not DASHES.match(line) and not line.strip().startswith("Tip:") and not TAB_ROW.match(line):
            kept.insert(0, _unbar(line))
        j -= 1
    while kept and not kept[0].strip():
        kept.pop(0)
    while kept and not kept[-1].strip():
        kept.pop()
    width = min((_indent(k) for k in kept if k.strip()), default=0)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(k[width:] for k in kept))
    return text[:4000]


def short(text, most: int = 80) -> str:
    """Text on one line, cut at a word near `most` characters with … when it is longer."""
    text = " ".join(str(text or "").split())
    if len(text) <= most:
        return text
    cut = text[:most - 1]
    if " " in cut[most // 2:]:
        cut = cut[:cut.rindex(" ")]
    return cut.rstrip(" ,;:") + "…"


def file_name(path) -> str:
    """The last part of a path: "uploader.ts" for src/lib/uploader.ts, the path itself when it has no other."""
    p = str(path or "").strip().strip("\"'`").rstrip("/\\")
    return re.split(r"[/\\]", p)[-1] or p


def host_of(url) -> str:
    """The host of a web address, without www.: "" when it has none."""
    from urllib.parse import urlsplit
    u = str(url or "").strip().strip("\"'<>()`")
    if not u:
        return ""
    try:
        host = urlsplit(u if "://" in u else "https://" + u).hostname or ""
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def run_words(command) -> str:
    """"Run <command>": its first line, cut sensibly, with … when more lines follow."""
    lines = [line for line in str(command or "").strip().splitlines() if line.strip()]
    if not lines:
        return "Run a command"
    first = short(lines[0], 80)
    return "Run " + (first if len(lines) == 1 or first.endswith("…") else first + " …")


EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
FETCH_TOOLS = ("WebFetch", "WebSearch")


def tool_words(tool: str, target: str = "") -> dict:
    """What a tool call asks, in a few words, from its name and target (the hooks' word, before a dialog is drawn):
    {"kind", "title"} and the target as "path", "url" or "query"."""
    tool, target = str(tool or ""), str(target or "").strip()
    if tool == "Bash":
        return {"kind": "command", "title": run_words(target), "run": target}
    if tool in EDIT_TOOLS:
        name = file_name(target)
        return {"kind": "edit", "title": f"Edit {name}" if name else "Edit a file", "path": target}
    if tool == "WebFetch":
        host = host_of(target)
        return {"kind": "fetch", "title": f"Fetch {host}" if host else "Fetch a web page", "url": target, "host": host}
    if tool == "WebSearch":
        return {"kind": "fetch", "title": f"Search the web for “{short(target, 60)}”" if target else "Search the web", "query": target}
    name = re.sub(r"^mcp__([^_]+(?:_[^_]+)*)__", "", tool).replace("_", " ").strip() if tool.startswith("mcp__") else tool
    title = f"Use {name}" if name else "Use a tool"
    return {"kind": "other", "title": short(f"{title}: {target}" if target else title, 80), "tool": tool}


def ask_words(asking) -> str:
    """The hooks' line for a permission ("Allow Edit: src/a.ts?", "Bash: npm test") in a few words: "Edit a.ts"."""
    m = re.match(r"\s*(?:Allow\s+)?([A-Za-z][\w-]*)(?::\s*(.*?))?\s*\??\s*$", str(asking or ""), re.S)
    if not m or not (m[2] or m[1] in EDIT_TOOLS + FETCH_TOOLS + ("Bash",)):
        return ""
    return tool_words(m[1], m[2] or "")["title"]


def _command_wants(lines: list, top: int):
    """What a command is for, in Claude's own words: a Bash permission shows the line Claude gave with the command between
    its heading and the dashes over the command. {"say", "run", "from"}, or None when Claude gave none: it is never made up."""
    start = next((j for j in range(top - 1, -1, -1) if re.match(r"\s*Bash command\b", lines[j])), None)
    if start is None:
        return None
    marks = [j for j in range(start + 1, top) if DASHES.match(lines[j])]
    if len(marks) < 2:
        return None
    say = " ".join(line.strip() for line in lines[start + 1:marks[0]] if line.strip() and not line.strip().startswith("Tip:"))
    body = [_unbar(line) for line in lines[marks[0] + 1:marks[1]]]
    width = min((_indent(line) for line in body if line.strip()), default=0)
    run = "\n".join(line[width:].rstrip() for line in body).strip("\n")
    agent = re.search(r"·\s+(from the .+?)(?:\s{2,}|$)", lines[start])
    return {"say": say, "run": run[:4000], "from": agent[1] if agent else ""} if say and run and len(say) <= 200 else None


EDIT_HEADS = {"edit file": "Edit", "update file": "Edit", "overwrite file": "Write", "create file": "Write", "write file": "Write",
              "edit notebook": "NotebookEdit"}
URL = re.compile(r"https?://[^\s\"'<>()`]+")


def _wants(lines: list, top: int, question: str = ""):
    """What a permission asks, in a few words. A command, in Claude's own words (_command_wants: {"say", "run", "from"}
    as ever), plus "kind": "command" and "title". A file edit, a fetch or a web search, from the dialog's heading and the
    line under it: {"kind": "edit" | "fetch" | "other", "title", "say" (the title, for apps that read only say), "run": "",
    "from"}, with "path", "url" and "host", or "query". None when the dialog says too little to tell."""
    command = _command_wants(lines, top)
    if command:
        return {**command, "kind": "command", "title": short(command["say"], 120)}
    rule = next((j for j in range(top - 1, max(-1, top - 200), -1) if RULE.match(lines[j])), None)
    if rule is None:
        return None
    inside = [line for line in lines[rule + 1:top] if line.strip() and not line.strip().startswith("Tip:")]
    if not inside or DASHES.match(inside[0]):
        return None
    head = inside[0].strip()
    agent = re.search(r"·\s+(from the .+?)(?:\s{2,}|$)", head)
    head = re.sub(r"\s*·\s+from the .*$", "", head).strip()
    if re.match(r"Bash command\b", head):
        return None  # a command Claude gave no words for: as before, nothing is made up
    body = [line.strip() for line in inside[1:] if not DASHES.match(line)]
    q, low = " ".join(str(question or "").split()), head.lower()
    out = None
    named = re.search(r"(?i)\b(?:make this edit to|create|overwrite|edit|delete this cell from)\s+(.+?)\?\s*$", q)
    if low in EDIT_HEADS or (named and re.search(r"(?i)edit|create|overwrite|cell", q)):
        first = body[0] if body else ""
        diffish = not first or re.match(r"^(\d+\s*)?[-+]", first) or " " in first.strip()
        path = (named[1].strip() if named else "") if diffish else first
        out = tool_words(EDIT_HEADS.get(low, "Edit"), path)
        if low == "create file":
            out["title"] = f"Create {file_name(path)}" if path else "Create a file"
    elif low.startswith("web search") or re.search(r"(?i)\bsearch the web\b", " ".join(body)):
        said = " ".join(body)
        query = re.search(r"search the web for:?\s*(.+)$", said, re.I) or re.search(r"[\"“](.+?)[\"”]", said) or re.search(r"\((.+)\)\s*$", head)
        out = tool_words("WebSearch", query[1].strip(" \"“”") if query else "")
    elif low == "fetch" or low.startswith("fetch(") or "fetch" in q.lower():
        url = URL.search(" ".join(body) + " " + head + " " + q)
        out = tool_words("WebFetch", url[0].rstrip(".,;:") if url else "")
    elif head and head != q and not re.match(r"Do you want ", head):
        out = {"kind": "other", "title": short(body[0] if low == "tool use" and body else head, 80)}
    if not out:
        return None
    out.pop("run", None)
    out.pop("tool", None)
    return {"say": out["title"], "run": "", "from": agent[1] if agent else "", **out}


FOLDED = re.compile(r"^\s*(?:[↓…⋮]|\.\.\.)\s*\+?\d+ (?:more )?lines?\b", re.M)  # Claude Code left part of a long command out
UNSEEN = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\U000e0000-\U000e0fff]")  # draws as nothing, or turns the text round it


def _all_seen(lines: list, top: int, wants: dict) -> dict:
    """Whether the whole of what a permission asks was on the screen, for an answer from a phone that shows only `wants`:
    {"whole": bool}, and for an edit `added` and `removed`, its changed lines. The dialog's own rules start in the first
    column and what it quotes is set in, so a command that draws a dialog of its own is never read as one."""
    no = {"whole": False}
    edge = lambda line, mark: bool(line) and not line[0].isspace() and bool(mark.match(line))
    rule = next((j for j in range(top - 1, -1, -1) if edge(lines[j], RULE)), None)
    if rule is None:
        return no
    said = [j for j in range(rule + 1, top) if lines[j].strip() and not lines[j].strip().startswith("Tip:")]
    marks = [j for j in range(rule + 1, top) if edge(lines[j], DASHES)]
    head = lines[said[0]].strip() if said else ""
    body = [_unbar(line) for line in lines[marks[0] + 1:marks[1]]] if len(marks) == 2 else []
    inside, kind, width = "\n".join(body), wants.get("kind"), len(lines[rule])
    if any(UNSEEN.search(lines[j]) for j in said) or FOLDED.search(inside):
        return no
    if kind == "command":
        run, squeeze = wants.get("run") or "", lambda text: "".join(text.split())
        return {"whole": bool(run) and len(run) < 4000 and bool(re.match(r"Bash command\b", head)) and squeeze(inside) == squeeze(run)}
    if kind == "edit":
        path = str(wants.get("path") or "")
        named = [lines[j].strip() for j in said[1:] if marks and j < marks[0]]
        rows = [m for m in (re.match(r"\s*\d+ ([-+ ])", line) for line in body) if m]
        added, removed = (sum(1 for m in rows if m[1] == sign) for sign in "+-")
        if not added and not removed and re.match(r"(?i)create", head):
            added = len(rows)  # a new file is listed without marks
        return {"whole": bool(path) and named == [path] and bool(added or removed), "added": added, "removed": removed}
    if kind == "fetch":
        target = str(wants.get("url") or wants.get("query") or "")  # on one line that ends before the edge: not wrapped
        return {"whole": bool(target) and any(target in lines[j] and len(lines[j]) < width - 2 for j in said)}
    return no


def notice_words(dialog: dict) -> str:
    """A permission's notice in a few words: Claude's own line for a command, else "Run <command>", "Edit <file>",
    "Fetch <host>"."""
    wants = dialog.get("wants") or {}
    if wants.get("title"):
        return wants["title"]
    detail = [line for line in str(dialog.get("detail") or "").splitlines() if line.strip()]
    if detail and re.match(r"\s*Bash command\b", detail[0]):
        detail = [line for line in detail[1:] if not line.strip().startswith("Tip:")]
    if detail and re.match(r"(?i)do you want to proceed", str(dialog.get("question") or "")):
        return run_words("\n".join(detail))
    return ""


def _plan_text(text: str) -> str:
    """A plan as Markdown again: the lines the terminal wrapped joined back, without Claude Code's own heading."""
    out = []
    for line in text.split("\n"):
        if line.strip() in ("Ready to code?", "Here is Claude's plan:"):
            continue
        item = re.match(r"\s*(?:[-*•]|\d+[.)])\s", line)
        if out and out[-1].strip() and line.startswith(" ") and line.strip() and not item:
            out[-1] += " " + line.strip()
        else:
            out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _wraps(line_len: int, next_text: str, width: int) -> bool:
    """A line the terminal wrapped: the next line's first word would not have fitted on it."""
    first = next_text.split(" ", 1)[0]
    return width > 0 and line_len + 1 + len(first) > width


HELD_HINT = re.compile(r"^\s*Send or clear your message to answer\b", re.I)


def held_in(pane: str) -> bool:
    """Claude Code holds a prompt back behind words in its input (held_dialog), whether or not its rows are on screen."""
    _, lines = _plain(pane)
    return any(HELD_HINT.match(line) for line in lines[-30:])


def held_dialog(pane: str):
    """A choice Claude Code shows but holds back because words sit unsent in its input (Claude Code 2.1.355): its
    rows have no cursor, the hint under them reads "Send or clear your message to answer · ctrl+s to stash", and the
    input box with those words comes after it. dialog_in can't see it (its ❯ is the input's), so before 2026-12-22 the
    session read as needing you with nothing to answer, and every later prompt stayed hidden from the phone and the
    page until someone cleared the input at the Mac (asks-r7: a stray key, or words typed while Claude worked). Read
    as the same choice with `held`; answering it clears the input first (_answer)."""
    _, lines = _plain(pane)
    hint = max((i for i, line in enumerate(lines) if HELD_HINT.match(line)), default=None)
    if hint is None:
        return None
    first = None
    for i in range(hint - 1, max(-1, hint - 40), -1):
        found = OPTION_ROW.match(lines[i])
        if found and found[2] == "1":
            first = i
            break
    if first is None:
        return None
    col = len(OPTION_ROW.match(lines[first])[1])
    if col < 2:
        return None
    shown = lines[:hint]
    shown[first] = shown[first][:col - 2] + "❯ " + shown[first][col:]
    found = dialog_in("\n".join(shown))
    if found:
        found["held"] = True
    return found


def dialog_in(pane: str):
    """A numbered choice Claude Code is showing: a permission prompt, a plan to approve, AskUserQuestion, a picker.

    Only a choice that is live: its cursor (❯) is on one of its rows (an option, or the unnumbered Next or Submit of a
    multiple choice), and no input line comes after it. A numbered list higher up the screen is text, not a choice.
    `pane` may carry colours (capture-pane -e): they are read only to tell which question of several is on screen."""
    raw, lines = _plain(pane)
    cursor = max((i for i, line in enumerate(lines) if line.lstrip().startswith("❯")), default=None)
    if cursor is None:
        return None
    flat = list(lines)
    flat[cursor] = lines[cursor].replace("❯", " ", 1)
    width = max((len(line) for line in lines), default=0)
    match = OPTION_ROW.match(flat[cursor])
    if match:
        col = len(match[1])
    else:  # the cursor on an unnumbered row: its options are right above it
        col, j = None, cursor - 1
        while j >= max(0, cursor - 40):
            above = OPTION_ROW.match(flat[j])
            if above:
                col = len(above[1])
                break
            if not flat[j].strip() or RULE.match(flat[j]):
                return None
            j -= 1
        if col is None or _indent(flat[cursor]) < col:
            return None

    def inside(i):
        return 0 <= i < len(flat) and flat[i].strip() and not RULE.match(flat[i]) and _indent(flat[i]) >= col

    def numbered(i):
        found = 0 <= i < len(flat) and OPTION_ROW.match(flat[i])
        return bool(found) and len(found[1]) == col

    start = cursor
    while inside(start - 1) or (RULE.match(flat[start - 1] if start > 0 else "") and inside(start - 2)):
        start -= 1 if inside(start - 1) else 2
    end = cursor
    while inside(end + 1) or (end + 2 < len(flat) and RULE.match(flat[end + 1]) and numbered(end + 2)):
        end += 1 if inside(end + 1) else 2
    while start < end and not numbered(start):
        start += 1
    if not numbered(start):
        return None

    options, rows, ruled = [], [], False
    for i in range(start, end + 1):
        line = flat[i]
        if RULE.match(line):
            ruled = True
            continue
        found = OPTION_ROW.match(line)
        if found and len(found[1]) == col:
            option = {"n": int(found[2]), "label": found[3], "_lines": [], "_len": len(line), "_col": col + len(found[2]) + 2}
            if option["n"] != len(options) + 1:
                return None
            if ruled:
                option["apart"] = True
            if i == cursor:
                option["_cursor"] = True
            options.append(option)
            rows.append(option)
            continue
        text = line.strip()
        last = options[-1]
        multi_row = CHECKBOX.match(last["label"]) and _indent(line) <= last["_col"]
        if i == cursor or _indent(line) == col or text.startswith("▸") or multi_row:
            rows.append({"label": text.lstrip("▸ ").strip(), "_cursor": i == cursor})
            continue
        last["_lines"].append((len(line), text))
    if len(options) < 2:
        return None

    # what the screen above the options says: the tab row of several questions, the question, a command or plan
    top = start
    tab_at = next((j for j in range(start - 1, max(-1, start - 30), -1) if TAB_ROW.match(lines[j]) or RULE.match(lines[j])), None)
    steps, step = [], None
    if tab_at is not None and TAB_ROW.match(lines[tab_at]):
        steps = _steps_in(lines[tab_at])
        step = _current_tab(raw[tab_at], steps)
    asks = bool(steps) or any(o["label"] == "Chat about this" for o in options)
    if asks and tab_at is not None:
        region = [re.sub(r"^│ ?", "", line.strip()) for line in lines[tab_at + 1:start]]  # 2.1.346 draws a bar beside a question of several lines
    else:
        first, region = _paragraph_above(lines, start)
        top = first
    region = [line for line in region if line]

    dialog = {"kind": "choice", "question": "", "options": [], "multi": False}
    review = []
    if asks and region and region[0] == "Review your answers":
        dialog["kind"] = "review"
        dialog["question"] = "Review your answers"
        for line in region[1:]:
            if line.startswith("●"):
                review.append({"question": line.lstrip("● ").strip(), "answer": ""})
            elif line.startswith("→") and review:
                review[-1]["answer"] = line.lstrip("→ ").strip()
            elif line.startswith("⚠"):
                dialog["warning"] = line.lstrip("⚠ ").strip()
        dialog["review"] = review
        if steps and step is None:
            step = next((i for i, s in enumerate(steps) if s.get("submit")), None)
    elif steps and options[0]["label"] == "Submit answers":  # 2.1.346: "Layout:  Sidebar", a line per question
        dialog["kind"], dialog["question"] = "review", "Review your answers"
        for line in region:
            step_named = next((s for s in steps if not s.get("submit") and line.startswith(s["label"] + ":")), None)
            if step_named:
                review.append({"question": step_named["label"], "answer": line[len(step_named["label"]) + 1:].strip()})
            elif line.startswith("⚠") or not review:
                dialog["warning"] = line.lstrip("⚠ ").strip()
            else:  # an answer the terminal wrapped
                review[-1]["answer"] = (review[-1]["answer"] + " " + line).strip()
        dialog["review"] = review
        if step is None:
            step = next((i for i, s in enumerate(steps) if s.get("submit")), None)
    else:
        asked_at = next((i for i in range(len(region) - 1, -1, -1) if re.match(r"Do you want ", region[i])), None)
        if asks:
            dialog["kind"], dialog["question"] = "question", " ".join(region[-6:])
        elif asked_at is not None:  # what it would do is above the question: the detail
            dialog["kind"], dialog["question"] = "permission", " ".join(region[asked_at:])
            top += asked_at
        elif any(o["label"].startswith("Tell Claude what to change") or any(PLAN_FEEDBACK in t for _, t in o["_lines"]) for o in options):
            dialog["kind"], dialog["question"] = "plan", " ".join(region)
        elif len(region) > 1:  # a picker's title, then a line about it
            dialog["question"], dialog["detail"] = region[0], " ".join(region[1:])[:600]
        else:
            dialog["question"] = " ".join(region)
    if steps:
        if step is None and len([s for s in steps if not s.get("submit")]) == 1 and dialog["kind"] != "review":
            step = 0
        dialog["steps"], dialog["step"] = steps, step

    # each option: its label, the description under it, whether it is ticked, whether it takes words
    for option in options:
        label, extra = option["label"], option["_lines"]
        if dialog["kind"] in ("question", "plan"):
            while extra and _wraps(option["_len"], extra[0][1], width):  # a long label the terminal wrapped
                option["_len"] = extra[0][0]
                label += " " + extra.pop(0)[1]
            description = " ".join(t for _, t in extra if t != PLAN_FEEDBACK)
        else:
            label += "".join(" " + t for _, t in extra)
            description = ""
        box = CHECKBOX.match(label)
        checked = None
        if box:
            dialog["multi"], checked, label = True, box[1] != " ", box[2]
        if re.search(r"\s✔$", label):
            checked, label = True, label[:-1].rstrip()
        split = re.split(r"\s{2,}", label, 1)
        if len(split) == 2 and split[1] and not description:  # a picker's two columns: the name, then what it is
            label, description = split
            if re.search(r"\s✔$", label):
                checked, label = True, label[:-1].rstrip()
        label = re.sub(r"\s+", " ", label).strip()
        out = {"n": option["n"], "label": label[:200]}
        if description:
            out["description"] = re.sub(r"\s+", " ", description).strip()[:400]
        if checked is not None or (dialog["multi"] and not option.get("apart")):
            out["checked"] = bool(checked)
        if option.get("apart"):
            out["apart"] = True
        option["_out"] = out
        dialog["options"].append(out)

    # which option takes words, and how: typed straight into its row, or Tab first to add to it
    plain_options = [o for o in dialog["options"] if not o.get("apart")]
    if dialog["kind"] == "question" and plain_options:
        last = plain_options[-1]
        last["text"] = "type"
        last["value"] = "" if TYPE_SOMETHING.match(last["label"]) else last["label"]
        if not last["value"]:
            last["label"] = "Type something"
    elif dialog["kind"] == "plan":
        for o, src in zip(dialog["options"], options):
            if o["label"].startswith("Tell Claude what to change") or any(PLAN_FEEDBACK in t for _, t in src["_lines"]):
                o["text"] = "type"
                o["value"] = "" if o["label"].startswith("Tell Claude what to change") else o["label"]
                if not o["value"]:
                    o["label"] = "Tell Claude what to change"
    elif dialog["kind"] == "permission":
        for o in dialog["options"]:
            if o["label"] in ("Yes", "No"):
                o["text"] = "amend"
            elif re.match(r"(Yes|No), and tell Claude what to do", o["label"]):
                o["text"], o["value"] = "type", ""
    texts = [o for o in dialog["options"] if o.get("text")]
    dialog["text_option"] = texts[-1]["n"] if texts else None

    # every row the cursor can stand on, in screen order, and where it stands now
    order, extra_rows = [], []
    for row in rows:
        index = len(order)
        if "_out" in row:
            row["_out"]["row"] = index
        else:
            entry = {"row": index, "label": row["label"][:120]}
            if re.fullmatch(r"Next|Submit", row["label"]) and dialog["multi"]:
                dialog["next"] = entry
            else:
                extra_rows.append(entry)
        order.append(row)
        if row.get("_cursor"):
            dialog["cursor"] = index
    if extra_rows:
        dialog["rows"] = extra_rows
    dialog.setdefault("cursor", None)
    if dialog["kind"] in ("permission", "plan"):
        detail = _detail_above(lines, top)
        if dialog["kind"] == "plan":
            detail = _plan_text(detail)
        if detail:
            dialog["detail"] = detail
        wants = _wants(lines, top, dialog["question"]) if dialog["kind"] == "permission" else None
        if wants:
            dialog["wants"], dialog["shown"] = wants, _all_seen(lines, top, wants)
        cut = _cut_of(lines, top, end + 1)
        if cut:
            cut["total"] += max(0, len(pane.splitlines()) - len(lines))  # _plain keeps the last 80 rows
            dialog["cut"] = cut
        danger = _danger(detail) if dialog["kind"] == "permission" else ""
        if danger:
            dialog["danger"] = danger
    dialog["question"] = dialog["question"].strip(" │╭╮╰╯─")[:240]
    return dialog


DANGER = re.compile(r"Can't be undone: (.+?)\. Context Hub asks the person", re.S)


def _danger(detail: str) -> str:
    """What can't be undone, in plain words, when the hub's own safety net in Skip permissions asked (hub_handover.py):
    its reason sits in Claude Code's prompt, wrapped over the lines of the hook's bar."""
    if not detail or "Can't be undone: " not in detail:
        return ""
    flat = " ".join(re.sub(r"^\s*│\s?", "", line).strip() for line in detail.splitlines())
    found = DANGER.search(" ".join(flat.split()))
    return found.group(1).strip()[:200] if found else ""


def menu_dialog(pane: str):
    """A menu without numbers (trust this folder, some pickers): its rows, read so a phone can pick one with a tap.
    Only when the screen ends on it: a cursor (❯) on one of two or more rows of the same indent, and a key hint below."""
    raw, lines = _plain(pane)
    cursor = max((i for i, line in enumerate(lines) if line.lstrip().startswith("❯")), default=None)
    if cursor is None or OPTION_ROW.match(lines[cursor].replace("❯", " ", 1)):
        return None
    flat = list(lines)
    flat[cursor] = lines[cursor].replace("❯", " ", 1)
    # Rows with boxes (which MCP servers to enable) end on a row that carries out the ticks, set a little further in.
    boxed = lambda i: 0 <= i < len(flat) and CHECKBOX.match(flat[i].strip())
    act = cursor if not boxed(cursor) and boxed(cursor - 1) else None
    col = _indent(flat[cursor if act is None else cursor - 1])

    def row(i):
        return 0 <= i < len(flat) and flat[i].strip() and not RULE.match(flat[i]) and _indent(flat[i]) == col

    start = end = cursor if act is None else cursor - 1
    while row(start - 1):
        start -= 1
    while row(end + 1):
        end += 1
    if boxed(end) and end + 1 < len(flat) and flat[end + 1].strip() and not RULE.match(flat[end + 1]) and _indent(flat[end + 1]) > col:
        end += 1
    if end == start:
        return None
    after = [line for line in lines[end + 1:] if line.strip()][:3]
    if not after or not any(hint.lower() in line.lower() for line in after for hint in MENU_HINTS) or RULE.match(after[0]):
        return None
    top = next((j for j in range(start - 1, -1, -1) if RULE.match(lines[j])), -1)
    paragraphs, block = [], []
    for line in lines[top + 1:start]:
        if line.strip():
            block.append(line.strip())
        elif block:
            paragraphs.append(" ".join(block)); block = []
    if block:
        paragraphs.append(" ".join(block))
    asked = next((p for p in reversed(paragraphs) if "?" in p), paragraphs[0] if paragraphs else "")
    detail = "\n\n".join(p for p in paragraphs if p != asked)
    out = {"kind": "menu", "question": asked[:240], "options": [], "multi": False, "text_option": None, "cursor": cursor - start,
           "rows": []}
    for i in range(start, end + 1):
        box = CHECKBOX.match(flat[i].strip())
        out["rows"].append({"row": i - start, "label": (box[2] if box else flat[i].strip())[:120]} | ({"checked": box[1] != " "} if box else {}))
    if detail:
        out["detail"] = detail[:2000]
    return out


def options_in(text: str) -> list:
    """Numbered options a reply ends on, with its question: 1., 2., … in order, the question just before them or as the
    one line after. A numbered list with more said after it (steps to follow, then a closing line) is only a list."""
    rows = [re.sub(r"[*_`]+", "", line).strip() for line in (text or "").splitlines() if line.strip()][-14:]
    after = rows.pop() if rows and not REPLY_OPTION.match(rows[-1]) else ""
    found = []
    while rows and REPLY_OPTION.match(rows[-1]):
        match = REPLY_OPTION.match(rows.pop())
        found.insert(0, {"n": int(match[1]), "label": match[2].strip()[:160]})
    asked = after.endswith("?") if after else bool(rows) and "?" in rows[-1]
    return found if asked and len(found) >= 2 and [o["n"] for o in found] == list(range(1, len(found) + 1)) else []


def screen_of(target: str) -> str:
    """The pane with its colours: the parsers read them to tell which question of several is on screen."""
    import hub_data as hub
    return hub.tmux("capture-pane", "-p", "-e", "-t", target).stdout


SIGN_LINES = 6  # the last lines of a prompt taller than the screen that its sign goes by


def sign_of(dialog) -> str:
    """Which question this is, in one short word: what it asks, about what, and the choices it offers. Ticks, typed words
    and the cursor are left out, since they change while it stays the same question."""
    if not dialog:
        return ""
    plain = lambda text: " ".join(str(text or "").split())
    about, cut = plain(dialog.get("detail")), dialog.get("cut")
    if cut and cut.get("sure") != "shown":  # how much of a tall prompt shows changes while it stays the same question
        about = [cut["total"], cut.get("key") or "", [plain(line) for line in str(dialog.get("detail") or "").splitlines() if line.strip()][-SIGN_LINES:]]
    said = [dialog.get("kind"), dialog.get("step"), plain(dialog.get("question")), about,
            [[o.get("n"), plain(o.get("label"))] for o in dialog.get("options") or [] if not o.get("text") and not o.get("value")],
            [plain(r.get("label")) for r in dialog.get("rows") or []]]
    return hashlib.sha256(json.dumps(said).encode()).hexdigest()[:16]


def peek(sid: str, rows: list) -> dict:
    """`rows` are the sessions as the last poll saw them, so a peek costs no more than the poll did."""
    import hub_data as hub
    meta = hub.session_meta(sid)
    s = next((row for row in rows if row["id"] == sid), None) or {}
    target = f"hub-{sid}"
    alive = target in hub.tmux_sessions()
    track = track_of(sid, hub.transcript_of(sid)) if meta.get("kind") == "claude" else _fresh("")
    out = {"id": sid, "title": meta.get("title", ""), "state": s.get("state", "ended"), "orb": s.get("orb", "idle"), "activity": s.get("activity"), "turn": s.get("turn"),
           "error": s.get("error", ""), "asking": s.get("asking", ""), "text": track.get("said", ""), "at": track.get("said_at", ""), "dialog": None, "options": [],
           "live": alive and meta.get("kind") == "claude" and s.get("state") not in ("closing", "closed", "ended")}
    screen = screen_of(target) if alive else ""
    pane = "\n".join(_plain(screen)[1]) if screen else ""
    if out["state"] == "needs" and screen:
        out["dialog"] = whole_ask(dialog_in(screen) or menu_dialog(screen) or held_dialog(screen), read_event(sid))
        if out["dialog"]:
            out["dialog"]["sign"] = sign_of(out["dialog"])
            if out["dialog"].get("kind") == "permission":  # what a phone may answer outside the app, read again at the press
                import hub_notify
                held = bool(out["dialog"].get("held") or out["dialog"].get("danger"))
                out["dialog"]["glance"] = hub_notify.dialog_fields(glance_dialog(out["dialog"]), "permission", held, 80, 4)
    if out["dialog"]:
        out["options"] = out["dialog"]["options"]
    elif out["state"] in ("needs", "finished"):
        out["options"] = options_in(out["text"])
    out["typed"] = bool(hub.typed_now(target)) if pane and not out["dialog"] else False
    out["menu"] = menu_in(pane) if pane and not out["dialog"] else ""
    # A prompt held back by words in Claude's input whose rows can't be read (a long command folds them away: "↓ 8 more
    # lines"): say so, with those words, so a phone can offer to clear them (`release`) instead of a blank sheet.
    held = out["state"] == "needs" and screen and (not out["dialog"] or out["dialog"].get("held")) and held_in(screen)
    out["held"] = {"typed": (hub.typed_now(target) or "")[:200]} if held else None
    return out


MENU_HINTS = ("Enter to confirm", "Esc to cancel", "Enter to select", "to navigate", "Esc to reject", "Space to select", "Tab to amend")


def menu_in(pane: str) -> str:
    """A menu Claude Code shows that isn't a numbered choice (trust this folder, a picker): its last lines as text, so a
    phone can read it and answer with the arrow keys. Nothing when the screen ends on Claude's own input box."""
    lines = [line.rstrip() for line in pane.splitlines() if line.strip()]
    tail = lines[-6:]
    if not any(hint.lower() in line.lower() for line in tail for hint in MENU_HINTS):
        return ""
    keep = lines[-18:]
    width = min((len(line) - len(line.lstrip()) for line in keep), default=0)
    return "\n".join(line[width:] for line in keep)[:2000]


# ── the state: what the screen says, what the hooks say, and which one wins ──
# The screen is read only where Claude draws its own lines: its footer, the line above its input box, a dialog's rows
# and key hints at the very bottom. A reply that quotes "esc to interrupt" or "Enter to confirm" sits higher up, in the
# conversation, so it can't pass for any of them. (herdr anchors its rules the same way, src/detect/manifests/claude.toml.)
WORKING_WORDS = re.compile(r"\besc to interrupt\b", re.I)
# The input box's top rule. Since sessions start with --name, Claude Code 2.1.330 writes the name into it:
# "──────── hub-test 1a2b ─". A plain rule is the box of a session without a name.
BOX_RULE = re.compile(r"^\s*[─━▔]{6,}(?:\s+\S.*?\s+[─━▔]{1,6})?\s*$")
# Claude's spinner line, just above the input box: "✻ Unfurling… (7s · ↓ 462 tokens · thinking with high effort)" while
# it thinks, "✻ Connection refused — … · retrying in 34s · attempt 7/10" while the API retries. The glyph cycles.
SPINNER = re.compile(r"^\s*[·✢✳✶✻✽*]\s+\S")
THINKING = re.compile(r"\(.*\bthinking\b[^)]*\)\s*$", re.I)
RETRYING = re.compile(r"^\s*\S\s+(.*?)\s+·\s+retrying in [^·]*·\s+attempt\s+(\d+)\s*/\s*(\d+)", re.I)
SPINNER_LINE = re.compile(r"^\s*\S\s+\S.*…\s*\(.*\besc to interrupt\b", re.I)  # earlier Claude Code: "✻ Thinking… (3s · esc to interrupt)"
# Under the footer, while agents run in the background, Claude Code 2.1.330 lists them: "⏺ main", then a row per agent
# ("◯ general-purpose  Run the tests   15s · ↓ 41.1k tokens"). It grows with the agents, so it is no part of the footer.
AGENT_PANEL = re.compile(r"^\s*⏺ main\s*$")
HINT_LINE = re.compile(r"^\s*(?:Enter to (?:confirm|select|save|continue)|Esc to (?:cancel|reject|exit)|Space to select|Tab to amend|\S+ to navigate)\b", re.I)
VIEWERS = ("Select model",)  # a picker you opened yourself shows a choice, but asks nothing of you
DIALOG_WORDS = {"permission": "permission prompt", "plan": "plan to approve", "question": "question", "review": "answers to review",
                "choice": "choice", "menu": "menu", "first-run": "first-run prompt"}


def _input_box(lines: list):
    """Claude's own input box at the bottom of the screen, as (its top rule, its bottom rule, where its footer ends), or
    None when a dialog has taken its place. Its ❯ starts the line, right under a rule; the conversation's ❯ lines have no rule above."""
    for i in range(len(lines) - 1, -1, -1):
        if not lines[i].startswith("❯"):
            continue
        if i == 0 or not BOX_RULE.match(lines[i - 1]):
            return None
        bottom = next((j for j in range(i + 1, len(lines)) if RULE.match(lines[j])), None)
        if bottom is None:
            return None
        below = lines[bottom + 1:]
        panel = next((j for j, line in enumerate(below) if AGENT_PANEL.match(line)), len(below))
        if sum(1 for line in below[:panel] if line.strip()) > 4:
            return None
        return i - 1, bottom, bottom + 1 + panel
    return None


def _working(lines: list, box) -> bool:
    if not box:
        return False
    top, bottom, end = box
    above = [line for line in lines[:top] if line.strip()][-4:]
    return any(WORKING_WORDS.search(line) for line in lines[bottom + 1:end]) or any(SPINNER_LINE.match(line) for line in above)


def _spinner(lines: list, box):
    """Claude's spinner line among the few lines above its input box, or "" when it shows none."""
    if not box:
        return ""
    above = [line for line in lines[:box[0]] if line.strip()][-4:]
    return next((line for line in reversed(above) if SPINNER.match(line)), "")


def working_in(screen: str) -> bool:
    """Claude says it is working: "esc to interrupt" in its footer, never in the conversation above it."""
    _, lines = _plain(screen)
    return _working(lines, _input_box(lines))


def screen_says(screen: str) -> dict:
    """What Claude's own lines on the screen say: working (the footer's "esc to interrupt", or the spinner line just
    above the input box), whether its input box is there (box: no dialog has taken its place), a live dialog's kind, a
    picker you opened yourself (viewer), and the dialog's question."""
    _, lines = _plain(screen)
    box = _input_box(lines)
    spinner = _spinner(lines, box)
    retry = RETRYING.match(spinner)
    out = {"working": _working(lines, box), "box": bool(box), "dialog": "", "viewer": False, "question": "",
           "thinking": bool(THINKING.search(spinner)),
           "retry": {"said": retry[1][:200], "attempt": int(retry[2]), "of": int(retry[3])} if retry else None}
    found = dialog_in(screen) or menu_dialog(screen) or held_dialog(screen)
    if found:
        last_rule = max((i for i, line in enumerate(lines) if RULE.match(line)), default=-1)
        heading = next((line.strip() for line in lines[last_rule + 1:] if line.strip()), "")
        if heading in VIEWERS:
            out["viewer"] = True
        else:
            out.update(dialog=found["kind"], question=found.get("question", ""), found=found)
    elif not box and any(HINT_LINE.match(line) for line in [line for line in lines if line.strip()][-3:]):
        out["dialog"] = "first-run"  # a menu the parsers don't know, whose key hints end the screen
    return out


# ── the `ask` part of a needs row (api.md §4.1, §8.3): what kind of thing waits, its sign, and whether a notice may answer it ──
_runs = {}  # session id -> the command a permission on its screen asks to run, for the Live Activity (hub_notify.py)
_says = {}  # session id -> that permission in a few words, for its notice and the Live Activity (hub_notify.py)
_dialogs = {}  # session id -> the question or permission on its screen, cut to what a notice or the Live Activity answers


def answerable(dialog) -> bool:
    """A plain question (the owner's rule): one answer, at most one question, 2 to 4 numbered options, the first two
    plain words. A permission, a plan, a review, a menu or several questions never are."""
    if not dialog or dialog.get("kind") != "question" or dialog.get("multi"):
        return False
    if len([s for s in dialog.get("steps") or [] if not s.get("submit")]) > 1:
        return False
    options = [o for o in dialog.get("options") or [] if isinstance(o.get("n"), int)]
    return 2 <= len(options) <= 4 and all(not o.get("text") and not o.get("value") for o in options[:2])


def ask_of(sid: str, decided: dict) -> dict:
    """For a needs row: {kind, sign, answerable}, from the dialog on the screen the loop already read. A permission the
    hooks announced before the dialog is drawn is kind permission with no sign; a finished reply that asks is a question
    with none."""
    found = decided.get("found")
    _runs.pop(sid, None)
    _says.pop(sid, None)
    _dialogs.pop(sid, None)
    if found:
        if found.get("kind") in ("question", "review", "permission", "plan"):
            _dialogs[sid] = glance_dialog(found)
        if found.get("kind") == "permission":
            wants = found.get("wants") or {}
            run = (wants.get("run") or found.get("detail") or "").strip().splitlines()
            if run:
                _runs[sid] = run[0][:150]
            said = found.get("danger") or notice_words(found)
            if said:
                _says[sid] = said[:160]
        if found.get("danger"):  # Skip permissions' safety net: never answered from a notice, only in the chat (hub_handover.py)
            return {"kind": "permission", "sign": sign_of(found), "answerable": False, "danger": found["danger"], "held": True}
        return {"kind": found.get("kind") or "choice", "sign": sign_of(found), "answerable": answerable(found)}
    if decided.get("seen_dialog") == "first-run":
        return {"kind": "first-run", "sign": "", "answerable": False}
    if decided.get("asks"):
        return {"kind": "question", "sign": "", "answerable": False}
    return {"kind": "permission", "sign": "", "answerable": False}


# What a yes from outside the app can't take back, in the app's own words and order (CHKit/Net/AskRisk.swift holds the
# same table; tests/notify_check.py and the app's GlanceAnswerTests run the same rows). The first that matches is said.
ASK_RISKS = [(re.compile(pattern, re.I if line == "Deletes database data" else 0), line) for pattern, line in (
    (r"\bgit\s+push\b[^;&|\n]*\s(-\w*f\w*|--force\S*|\+\S+)(?=\s|$)", "Overwrites the branch on the remote"),
    (r"\bgit\s+push\b", "Pushes to the remote"),
    (r"\bgit\s+reset\b[^;&|\n]*\s--hard\b|\bgit\s+clean\s+(-{1,2}[\w-]+\s+)*-\w*f", "Throws away uncommitted changes"),
    (r"\bgit\s+checkout\s+(--\s+)?\.(?=\s|$|[;&|])|\bgit\s+restore\s+\.(?=\s|$|[;&|])", "Discards your uncommitted changes"),
    (r"\brm\s+(-{1,2}[\w-]+\s+)*(-\w*[rR]\w*|--recursive)(?=\s|$)|\bfind\b[^;&|\n]*\s-delete\b", "Deletes files and folders"),
    (r"(^|[\s;&|(])sudo\s", "Runs as administrator on your Mac"),
    (r"\b(curl|wget)\b[^;&\n]*\|\s*(sudo\s+)?(sh|bash|zsh)\b", "Runs a script from the internet"),
    (r"\bnpm\s+publish\b(?![^;&|\n]*--dry-run)|\bgh\s+release\s+create\b|\bgh\s+pr\s+merge\b|\bfly\s+deploy\b|\bvercel\b[^;&|\n]*\s--prod\b", "Publishes outside this Mac"),
    (r"\bdrop\s+(table|database)\b|\btruncate\s+(table\s+)?(?!-)\w|\bmigrate\s+reset\b|\bdb[:\s](reset|drop)\b", "Deletes database data"),
)]
# More that a yes from the Lock Screen shouldn't do, beyond the chat's line (the app's AskRisk.glance holds the same).
GLANCE_RISKS = [(re.compile(pattern), line) for pattern, line in (
    (r"(?<![-\w.])(rm|rmdir|unlink|shred|srm)\s+\S|\bgit\s+(branch\s+(-\w*D|--delete)|stash\s+(drop|clear)|worktree\s+remove)\b|\brsync\b[^;&|\n]*\s--delete", "Deletes something"),
    (r"(^|[^\w-])(sudo|doas)(?=\s|$)|\bwith administrator privileges\b", "Runs as administrator on your Mac"),
    (r"\b(pnpm|yarn|bun|cargo|poetry|uv|flit|vsce)\s+publish\b|\btwine\s+upload\b|\bgem\s+push\b|\bdocker\s+push\b|\b(wrangler|firebase|netlify|flyctl|serverless|sst|railway)\s+(deploy|publish|up)\b|\b(kubectl|helm|terraform|pulumi)\s+(apply|delete|destroy|install|upgrade|up)\b", "Publishes outside this Mac"),
    (r"\|\s*(env\s+)?(\S*/)?(ba|z|da|k)?sh\b|\|\s*(\S*/)?(python[\d.]*|perl|ruby|node|osascript)(\s+-)?\s*($|[;&|\n])|(^|[\s;&|(])eval\s+[\"'$`]|\b(ba|z)?sh\s+<\(", "Runs a script you can't see here"),
    (r"\bcurl\b[^;&|\n]*\s(-T|--upload-file|-F|--form|(-d|--data\S*)[\s=]*['\"]?@)|\b(scp|sftp)\s", "Sends files off this Mac"),
    (r"\bsecurity\s+(find|dump|export|delete)|(^|[\s/'\"=])(\.ssh/|id_rsa|\.env\b|\.netrc\b)|\.pem\b", "Touches passwords or keys"),
    (r"\b(launchctl|crontab|csrutil|diskutil|mkfs\S*|dd)\s", "Changes how your Mac runs"),
)]
_risks = {}  # sign -> the risk line of the command it asks about (the state loop reads the same dialog again and again)


def glance_risk(run: str) -> str:
    """The risk of allowing a command from a Live Activity, "" for none. Stricter than the chat's line, since the person
    sees its first line only: quoted text counts (`bash -c 'rm -rf x'`), a line the terminal wrapped is read joined
    too, and so does whatever Skip permissions' safety net says can't be undone (hub_handover.judge_bash)."""
    flat = [run, " ".join(run.split("\n")), "".join(run.split("\n"))]
    for pattern, line in ASK_RISKS + GLANCE_RISKS:
        if any(pattern.search(text) for text in flat):
            return line
    try:
        import hub_handover
        home = str(Path.home())
        return hub_handover.judge_bash(run, home, home)
    except Exception:
        return "Read it in the app first"


def secret_path(path: str) -> bool:
    """`.env`, `.env.*`, `*.pem`, `id_rsa*`, anything under `.ssh/` (the app's AskRisk.secret)."""
    name = path.rstrip("/").split("/")[-1]
    return name == ".env" or name.startswith((".env.", "id_rsa")) or name.endswith(".pem") or path.startswith(".ssh/") or "/.ssh/" in path


# Files that run by themselves or hold what Claude may do: a new line there does more than change a file.
STARTS = re.compile(r"(^|/)(\.(zshrc|zshenv|zprofile|zlogin|bashrc|bash_profile|profile|gitconfig|npmrc|netrc)$|\.git/|\.claude/|\.github/workflows/|Launch(Agents|Daemons)/|\.husky/)|^/etc/")


def edit_risk(path: str) -> str:
    """The risk of allowing an edit from a Live Activity, "" for none."""
    if secret_path(path):
        return "Edits a secrets file"
    if STARTS.search(path):
        return "Edits a file that runs by itself"
    try:
        import hub_handover
        home = str(Path.home())
        return hub_handover.judge_tool("Edit", {"file_path": os.path.expanduser(path)}, home, home)
    except Exception:
        return "Read it in the app first"


def glance_dialog(d: dict) -> dict:
    """What a phone's notice or Live Activity needs to answer a dialog outside the app (api.md §8.4, §8.5): its kind and
    sign, how many questions it is and whether it ticks, its numbered options (≤ 80 characters, `text` kept: a row that
    takes words), which one takes words, and for a permission the whole command when it is one line."""
    steps = len([s for s in d.get("steps") or [] if not s.get("submit")])
    out = {"kind": d.get("kind"), "sign": sign_of(d), "multi": bool(d.get("multi")), "steps": steps,
           "options": [{"n": o["n"], "label": str(o.get("label") or "")[:80], **({"text": o["text"]} if o.get("text") else {})}
                       for o in d.get("options") or [] if isinstance(o.get("n"), int) and not o.get("apart")][:6],
           "free": d.get("text_option")}
    if d.get("kind") == "permission":
        wants = d.get("wants") or {}
        run = str(wants.get("run") or "").strip()
        out["what"] = str(wants.get("kind") or ("command" if run else "other"))
        shown = d.get("shown") or {}
        out["whole"] = shown.get("whole") is True
        subject = run or str(wants.get("path") or wants.get("url") or wants.get("query") or "").strip()
        if run and "\n" not in run and len(run) <= 300 and out["whole"]:
            out["run"] = run
        if subject:
            lines = [line for line in subject.splitlines() if line.strip()]
            out["show"], out["head"], out["lines"] = subject, lines[0].strip(), len(lines)
        for key in ("added", "removed"):
            if key in shown:
                out[key] = shown[key]
        if run:
            if out["sign"] not in _risks:
                if len(_risks) > 200:
                    _risks.clear()
                _risks[out["sign"]] = glance_risk(run)
            out["risk"] = _risks[out["sign"]]
        elif out["what"] == "edit":
            out["risk"] = edit_risk(subject)
    return out


def glance_of(sid: str) -> dict:
    """The dialog glance_dialog kept for a session's needs row, {} when none is read."""
    return _dialogs.get(sid) or {}


def run_line(sid: str) -> str:
    return _runs.get(sid, "")


def say_line(sid: str) -> str:
    """The permission on a session's screen in a few words (notice_words), "" when none is read."""
    return _says.get(sid, "")


def _hook_why(event: dict) -> str:
    hook, at = event.get("hook") or event.get("state") or "event", event.get("at")
    return f"hook: {hook} at {time.strftime('%H:%M', time.localtime(at))}" if isinstance(at, (int, float)) else f"hook: {hook}"


def decide(info, event: dict, starting: bool, screen: str, last: str, asks_as_needs: bool = False) -> dict:
    """One live Claude session's state from what is known of it: `info` is Claude's own status file (None before it
    writes one), `event` the hooks' last word, `screen` the plain pane, `last` the last reply's text. Returns its state,
    a short why, whether a finished turn asks you something (asks, asking), an error, and whether a finish is decisive
    (the Stop hook said so and nothing on screen still runs), which reports it without waiting to confirm it.

    A dialog on screen is needs, whatever the hooks say. A finished turn whose last sentence ends in ? stays finished,
    with asks, unless asks_as_needs counts it as needs."""
    import hub_data as hub
    seen = screen_says(screen)
    whole_ask(seen.get("found"), event)  # the same sign as peek and answer
    out = {"state": "ended", "why": "", "asks": False, "asking": "", "error": "", "decisive": False,
           "thinking": seen.get("thinking", False), "retry": seen.get("retry"), "background": False,
           "found": seen.get("found"), "seen_dialog": seen["dialog"]}  # for the row's `ask` (ask_of), never sent
    if info is None and not starting:
        failed = error_of(event, False, True)
        if failed:
            out.update(state="error", error=failed, why="Claude's process is gone" if failed == GONE else _hook_why(event))
        else:
            out["why"] = "Claude isn't running"
        return out
    if info is None:  # Claude is up and hasn't written its status file: starting, or at a first-run question
        if seen["dialog"]:
            out.update(state="needs", why=f"screen: {DIALOG_WORDS.get(seen['dialog'], seen['dialog'])}", asking=seen["question"][:200])
        elif seen["working"]:
            out.update(state="working", why="screen: spinner")
        else:
            out.update(state="finished", why="starting: no status file yet")
        return out
    state, why = event.get("state"), _hook_why(event)
    if state in (None, "ended"):
        status = info.get("status")
        state, why = ("working" if status not in ("idle", None) else "finished"), f"Claude's status: {status or 'unknown'}"
    if state == "error":
        failed = error_of(event, True, True)
        state = "error" if failed else "finished"
        out["error"] = failed
    # Esc stops a turn without the Stop hook, so a "working" or "needs" the hooks left behind is checked against Claude's
    # own status: idle since after the last event, and nothing on screen still running or asking.
    settled = info.get("status") == "idle" and (info.get("statusUpdatedAt") or 0) / 1000 > float(event.get("at") or 0) + 1
    # A "working" no Stop followed (an older hook read Claude compacting by itself while idle as a turn): no hook for ten
    # minutes, Claude not busy and nothing on screen running is no turn, however long ago the last one started.
    stale = state == "working" and info.get("status") not in ("busy", None) and time.time() - float(event.get("at") or 0) > STALE_WORKING
    # A permission answered. No hook says so until the tool ends (approved) or the agent's next step (denied), and a
    # subagent's prompt, its turn over and the agent in the background, leaves no spinner when it goes either. Two things
    # do say it, within a look: Claude's status file, "waiting" while any dialog of its own is open, moves on (to busy,
    # or idle) the moment it is answered, here or from the phone; and the screen shows Claude's input box again where the
    # dialog was. Either, with no dialog on screen and the status not "waiting", once the prompt has had a moment to draw
    # (PermissionRequest comes before the dialog does; the Notification after it has been shown for 6 s). A prompt
    # waiting in line takes the box's place at once, and keeps the status "waiting".
    answered = ""
    drawn = event.get("hook") != "PermissionRequest" or time.time() - float(event.get("at") or 0) > NEEDS_DRAW
    if state == "needs" and not seen["dialog"] and info.get("status") != "waiting" and drawn:
        moved_on = info.get("status") in ("busy", "idle") and (info.get("statusUpdatedAt") or 0) / 1000 > float(event.get("at") or 0)
        if moved_on:
            out["resolved"] = float(event.get("at") or 0)  # Claude's own word: kept in the event file (resolve_needs)
        if seen.get("box") or moved_on:
            answered = "screen: answered" if seen.get("box") else f"Claude's status: {info.get('status')} since the prompt"
            state, why = "finished", answered
            if seen["working"] or (info.get("status") == "busy" and not event.get("background")):
                state, why = "working", why + ", working"
    # The turn ended with agents or shells still running in the background: the session is still at work, though its
    # input is free. Their own hooks (or their end) say more; ten quiet minutes with Claude not busy is no work.
    background = state == "finished" and bool(event.get("background")) and not seen["dialog"]
    if background and info.get("status") not in ("busy", None) and time.time() - float(event.get("at") or 0) > STALE_WORKING:
        background = False
    if background:
        state, why = "working", (answered + " · " if answered else "") + f"background: {len(event['background'])} running after the turn"
        out["background"] = True
    if state in ("working", "needs") and (settled or stale) and not seen["working"] and not seen["dialog"] and not background:
        if state == "needs" and settled:
            out["resolved"] = float(event.get("at") or 0)
        state, why = "finished", "status file: idle since the last hook" if settled else f"status file: {info.get('status')}, no hook for {STALE_WORKING // 60} minutes"
    if seen["dialog"] and state != "needs":
        state, why = "needs", f"screen: {DIALOG_WORDS.get(seen['dialog'], seen['dialog'])}"
        out["asking"] = seen["question"][:200]
    elif state == "needs":
        # A question says more than the hook's "Allow AskUserQuestion?" does
        asked_on_screen = seen["question"] if seen["dialog"] == "question" else ""
        out["asking"] = (asked_on_screen or str(event.get("message", "")) or seen["question"])[:200]
    elif state == "finished":
        out["decisive"] = event.get("hook") == "Stop" and event.get("state") == "finished" and not seen["working"]
        asked = hub.question_in(last)
        if asked:
            out.update(asks=True, asking=asked)
            why += " · reply ends in ?"
            if asks_as_needs:
                state = "needs"
    out.update(state=state, why=why)
    return out


def answered_event(event: dict, at: float, status: str, now: float) -> dict:
    """The event file once Claude's status said the prompt it recorded at `at` was answered: no open prompt left, and the
    session back in its turn (Claude busy), in the background, or done. Unchanged if a hook has written since."""
    if event.get("state") != "needs" or float(event.get("at") or 0) != at:
        return event
    back = "finished" if event.get("background") or status != "busy" else "working"
    return {**event, "state": back, "asks": {}, "hook": "answered", "answered": now}


def resolve_needs(sid: str, at: float, status: str):
    """Keep in the event file what Claude's status said: the prompt the hooks recorded was answered. The hook that says
    so comes only when the tool ends, so until then a later "waiting" of Claude's (a /model picker you opened) would
    read the old prompt as open again."""
    now = time.time()

    def change(event):
        changed = answered_event(event, at, status, now)
        event.clear()
        event.update(changed)
    change_event(sid, change)


NEEDS_DRAW = 1.5  # seconds a permission prompt may take to draw after its hook, before the screen is believed over it
HOLD = 0.7  # how long a finish must hold, seen at least twice, before it is reported (herdr: 3 looks over at most 700 ms)


class Settle:
    """Holds a working → finished change until a later look still sees it, so the state doesn't blink between tool
    calls. A decisive finish (the Stop hook, with no spinner) and needs are reported at once."""

    def __init__(self):
        self.seen, self.lock = {}, threading.Lock()

    def report(self, sid: str, row: dict, now: float) -> dict:
        finish = row["state"] == "finished" or (row["state"] == "needs" and row.get("asks"))
        with self.lock:
            was = self.seen.get(sid) or {}
            if was.get("state") == "working" and finish and not row.get("decisive"):
                since = was.get("since")
                if since is None:
                    self.seen[sid] = {"state": "working", "since": now}
                if since is None or now - since < HOLD:
                    return {**row, "state": "working", "asks": False, "asking": "", "held": True, "why": f"holding: a finish not yet confirmed ({row.get('why', '')})"}
            self.seen[sid] = {"state": row["state"]}
        return row

    def forget_except(self, sids: set):
        with self.lock:
            for sid in [s for s in self.seen if s not in sids]:
                del self.seen[sid]


settle = Settle()


KEYS = {"esc": "Escape", "enter": "Enter", "up": "Up", "down": "Down", "left": "Left", "right": "Right", "tab": "Tab", "btab": "BTab", "space": "Space", "ctrl-c": "C-c"}


def press(sid: str, body: dict):
    """One key from a phone's chat view, which has no terminal open: only the keys its buttons offer."""
    import hub_data as hub
    meta, target = hub.live_claude(sid)
    key = KEYS.get(str((body or {}).get("key", "")))
    if not key:
        raise Refused("That key can't be sent from here.")
    hub.tmux("send-keys", "-t", target, key)
    return {"ok": True}


# ── answering a choice on screen: the keys a person would press, each checked against the screen it leaves ──
GONE_CHOICE = "That choice is no longer on screen."
MOVED_ON = "The question changed before your answer arrived, so nothing was sent. Read it again."
KEY_GAP, SETTLE = 0.05, 0.25


def _now(target: str):
    screen = screen_of(target)
    return whole_ask(dialog_in(screen) or menu_dialog(screen) or held_dialog(screen), read_event(target.removeprefix("hub-")))


RELEASE_WAIT = 1.5  # how long a held choice may take to come back live once the input is clear
HELD_BACK = "Words typed at the Mac hold this question back. Clear them there, or send them."


def _release_input(target: str) -> dict:
    """`release`: a prompt is held back by words in Claude's input (held_in) and the phone can't read it: clear those
    words (Ctrl+U a line at a time, only while the hint shows) so the prompt is drawn live, and say what was cleared."""
    import hub_data as hub
    if not held_in(screen_of(target)):
        return {"ok": True, "released": False}
    typed = hub.typed_now(target) or ""
    for _ in range(8):
        _keys(target, "C-u")
        end = time.monotonic() + RELEASE_WAIT
        time.sleep(SETTLE)
        while held_in(screen_of(target)) and time.monotonic() < end:
            time.sleep(SETTLE)
        if not held_in(screen_of(target)):
            return {"ok": True, "released": True, "cleared": typed[:200]}
    raise Refused(HELD_BACK)


def _release(target: str, dialog: dict) -> dict:
    """A choice held back by words in Claude's input (held_dialog): those words go (Ctrl+U, a line at a time, only while
    the hint still shows: Escape would decline the prompt) and the choice comes back live. The person answering chose
    to answer it; what was typed was never sent, and a stray key there hid every prompt after it."""
    for _ in range(8):
        if not dialog or not dialog.get("held"):
            return dialog
        _keys(target, "C-u")
        end = time.monotonic() + RELEASE_WAIT
        time.sleep(SETTLE)
        dialog = _now(target)
        while (not dialog or dialog.get("held")) and time.monotonic() < end:  # it redraws live, a moment after
            time.sleep(SETTLE)
            dialog = _now(target)
    if dialog and dialog.get("held"):
        raise Refused(HELD_BACK)
    return dialog


def _keys(target: str, *keys):
    import hub_data as hub
    for key in keys:
        hub.tmux("send-keys", "-t", target, key)
        time.sleep(KEY_GAP)


WHITE_CONTROLS = re.compile(r"[\t\n\r\x0b\x0c\x85]")
CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def plain_words(text: str) -> str:
    """Words as they may go into a paste: a new line or a tab is a space, and every other control character goes, so
    no escape sequence (the paste's own end, \x1b[201~, above all) can turn the rest of the words into keys."""
    return CONTROLS.sub("", WHITE_CONTROLS.sub(" ", text))


def _type(target: str, text: str, sid: str):
    """Words into the row the cursor is on, as one bracketed paste: typed keys would be read as choices."""
    import hub_data as hub
    hub.tmux("set-buffer", "-b", f"hub-answer-{sid}", plain_words(text))
    hub.tmux("paste-buffer", "-p", "-d", "-b", f"hub-answer-{sid}", "-t", target)


def _row_of(dialog: dict, n: int):
    return next((o for o in dialog["options"] if o["n"] == n), None)


def _goto(target: str, row: int) -> dict:
    """Move the cursor to a row with ↑/↓, reading the screen after each move: Claude may skip a row or wrap."""
    for _ in range(4):
        dialog = _now(target)
        if not dialog:
            raise Refused(GONE_CHOICE, gone=True)
        if dialog.get("cursor") == row:
            return dialog
        if dialog.get("cursor") is None:
            raise Refused("The cursor isn't on the choice. Answer it in the terminal.")
        delta = row - dialog["cursor"]
        _keys(target, *(["Down"] * delta if delta > 0 else ["Up"] * -delta))
        time.sleep(SETTLE)
    raise Refused("The cursor didn't reach that option. Answer it in the terminal.")


def _off_text(target: str, dialog: dict) -> dict:
    """Digits and ←/→ go into a row that takes words while the cursor is on it, so the cursor leaves it first."""
    here = next((o for o in dialog["options"] if o.get("row") == dialog.get("cursor")), None)
    if here and here.get("text") == "type":
        first = next(o for o in dialog["options"] if not o.get("text"))
        return _goto(target, first["row"])
    return dialog


def _same_words(shown: str, sent: str) -> bool:
    shown, sent = " ".join(shown.split()), " ".join(sent.split())
    return bool(sent) and (shown.startswith(sent[:24]) or sent.startswith(shown[:24]) and len(shown) >= 4)


def _write_into(target: str, sid: str, option: dict, text: str):
    """Words into a row that takes them: the cursor goes to it, Tab first where the row is added to, what was typed
    there before is cleared, then the words go in. The screen must show them before anything is pressed after."""
    dialog = _goto(target, option["row"])
    if option.get("text") == "amend":
        _keys(target, "Tab")
        time.sleep(SETTLE)
    _keys(target, "C-e", "C-u")  # the caret can stand anywhere in what is there: to its end, then clear back to the start
    if text:
        _type(target, text, sid)
    for _ in range(8):
        time.sleep(SETTLE)
        dialog = _now(target)
        if not dialog:
            raise Refused(GONE_CHOICE, gone=True)
        shown = _row_of(dialog, option["n"]) or {}
        value = shown.get("value") if shown.get("value") is not None else re.sub(r"^(Yes|No), ", "", shown.get("label", ""))
        if (not text and not shown.get("value")) or (text and _same_words(value, text)):
            return dialog
    raise Refused("Your words didn't show in Claude's choice, so nothing was sent. Answer it in the terminal.")


def _set_picks(target: str, sid: str, dialog: dict, picks: set, text):
    """A multiple choice set to exactly what was ticked: only the boxes that differ are toggled, then the words."""
    for _ in range(3):
        dialog = _off_text(target, dialog)
        wrong = [o for o in dialog["options"] if not o.get("text") and not o.get("apart") and bool(o.get("checked")) != (o["n"] in picks)]
        if not wrong:
            break
        for option in wrong:
            if option["n"] <= 9:
                _keys(target, str(option["n"]))
            else:
                _goto(target, option["row"])
                _keys(target, "Enter")
        time.sleep(SETTLE)
        dialog = _now(target)
        if not dialog or not dialog.get("multi"):
            raise Refused(GONE_CHOICE, gone=True)
    else:
        raise Refused("The ticks didn't take. Answer it in the terminal.")
    typed = next((o for o in dialog["options"] if o.get("text") == "type"), None)
    if typed and text is not None and " ".join(text.split()) != " ".join((typed.get("value") or "").split()):
        dialog = _write_into(target, sid, typed, text)
    return dialog


def _choose(target: str, dialog: dict, option: dict):
    """One numbered option: its digit, or ↑/↓ and Enter when a digit can't reach it (10 and over, or the cursor in a
    row that takes words, where a digit would be typed)."""
    here = next((o for o in dialog["options"] if o.get("row") == dialog.get("cursor")), None)
    if option["n"] > 9 or (here and here.get("text") == "type") or option.get("row") is None:
        _goto(target, option["row"])
        _keys(target, "Enter")
    else:
        _keys(target, str(option["n"]))
        _no_stray(target, str(option["n"]))


def _no_stray(target: str, key: str):
    """The prompt went between the read and the key (answered at the Mac or in the Claude app, or two answers at once):
    the digit landed in Claude's input instead, where it would hold back every later prompt (held_dialog). Take it out."""
    import hub_data as hub
    time.sleep(SETTLE)
    if _live(target) is None and (hub.typed_now(target) or "").strip() == key:
        _keys(target, "BSpace")


def _live(target: str):
    screen = screen_of(target)
    return dialog_in(screen) or menu_dialog(screen)


def _step(target: str, dialog: dict, step: int) -> dict:
    """Another question of several: ←/→ along the tab row, checked against the tab it lands on."""
    steps = dialog.get("steps") or []
    if not 0 <= step < len(steps):
        raise Refused("That question isn't one of these.")
    for _ in range(len(steps) + 2):
        if dialog.get("step") == step:
            return dialog
        if dialog.get("step") is None:
            raise Refused("Which question is on screen can't be read. Move between them in the terminal.")
        dialog = _off_text(target, dialog)
        delta = step - dialog["step"]
        _keys(target, *(["Right"] * delta if delta > 0 else ["Left"] * -delta))
        time.sleep(SETTLE)
        dialog = _now(target)
        if not dialog:
            raise Refused(GONE_CHOICE, gone=True)
    raise Refused("That question didn't open. Move to it in the terminal.")


BATCH_WAIT = 2.0  # how long one answer of several may take to move Claude Code on before the next is typed


def _changed_from(target: str, before: str):
    """The screen after an answer, once it is another step than `before` (a sign), or as it is when it stays put."""
    end = time.monotonic() + BATCH_WAIT
    dialog = _now(target)
    while dialog and sign_of(dialog) == before and time.monotonic() < end:
        time.sleep(SETTLE)
        dialog = _now(target)
    return dialog


def _one_of_several(target: str, sid: str, dialog: dict, item: dict) -> dict:
    """One answer of a batch, typed into its question once that question is on screen: `picks` (with `text`) for a
    multiple choice, then its Next; `choice` (with `text` for a row that takes words); or `text` alone, which goes into
    the question's own row for words ("Type something")."""
    picks, choice, text = item.get("picks"), item.get("choice"), item.get("text")
    if text is not None and (not isinstance(text, str) or len(text) > 20000):
        raise Refused("Write a reply first.")
    words = " ".join(text.split()) if isinstance(text, str) else None
    if picks is not None:
        if not dialog.get("multi"):
            raise Refused("This choice takes one answer.")
        if not isinstance(picks, list) or not all(isinstance(p, int) and not isinstance(p, bool) for p in picks):
            raise Refused("Say which options to tick.")
        dialog = _set_picks(target, sid, dialog, set(picks), words)
        if not dialog.get("next"):
            raise Refused("There is no Next on screen.")
        _goto(target, dialog["next"]["row"])
        _keys(target, "Enter")
        return dialog
    if choice is None:
        if not words:
            raise Refused("Write a reply first.")
        option = _row_of(dialog, dialog["text_option"]) if dialog.get("text_option") else None
        if not option or option.get("text") != "type":
            raise Refused("That question takes no words of your own.")
        _write_into(target, sid, option, words)
        _keys(target, "Enter")
        return dialog
    if not isinstance(choice, int) or isinstance(choice, bool) or not 1 <= choice <= 99:
        raise Refused("Choose one of the numbered options.")
    option = _row_of(dialog, choice)
    if not option or option.get("apart"):
        raise Refused("That isn't one of the options on screen.")
    if words:
        if not option.get("text"):
            raise Refused("That option takes no words. Choose it without them.")
        _write_into(target, sid, option, words)
        _keys(target, "Enter")
    else:
        if option.get("text") == "type" and not option.get("value"):
            raise Refused("Write what to send for that option first.")
        _choose(target, dialog, option)
    return dialog


def answer_batch(target: str, sid: str, dialog: dict, body: dict) -> dict:
    """Every answer to a question of several, sent at once from one panel: `answers` is a list of {step, label?, choice
    | text | picks}, typed in the order given, each once its question is open; `submit` then presses the review's
    Submit. `steps` is the tab row the person saw: another row on screen is another batch, and nothing is typed.
    A refusal part way says how many went in (`answered`), so the phone can say so and show the terminal's state."""
    answers, steps = body.get("answers"), [s for s in dialog.get("steps") or [] if not s.get("submit")]
    if dialog.get("kind") not in ("question", "review") or len(steps) < 2:
        raise Refused("This isn't a question of several. Answer it on its own.")
    if not isinstance(answers, list) or not answers or len(answers) > len(steps) or not all(isinstance(a, dict) for a in answers):
        raise Refused("Say which answers to send.")
    labels = [s["label"] for s in steps]
    if "steps" in body and body["steps"] != labels:
        raise Refused(MOVED_ON, moved=True)
    seen_steps = set()
    for item in answers:
        step = item.get("step")
        if not isinstance(step, int) or isinstance(step, bool) or not 0 <= step < len(steps) or step in seen_steps:
            raise Refused("Say which question each answer is for.")
        if "label" in item and item["label"] != labels[step]:
            raise Refused(MOVED_ON, moved=True)
        if not any(key in item for key in ("choice", "text", "picks")):
            raise Refused("Say which answers to send.")
        seen_steps.add(step)
    done = 0
    try:
        for item in answers:
            dialog = _now(target)
            if not dialog or dialog.get("kind") not in ("question", "review"):
                raise Refused(GONE_CHOICE, gone=True)
            if [s["label"] for s in dialog.get("steps") or [] if not s.get("submit")] != labels:
                raise Refused(MOVED_ON, moved=True)
            dialog = _step(target, dialog, item["step"])
            if dialog.get("kind") != "question":
                raise Refused("That question didn't open. Move to it in the terminal.")
            before = sign_of(dialog)
            _one_of_several(target, sid, dialog, item)
            done += 1
            _changed_from(target, before)
        if body.get("submit"):
            dialog = _now(target)
            end = time.monotonic() + BATCH_WAIT
            while dialog and dialog.get("kind") != "review" and time.monotonic() < end:
                time.sleep(SETTLE)
                dialog = _now(target)
            if dialog and dialog.get("kind") != "review":
                at = next((i for i, s in enumerate(dialog.get("steps") or []) if s.get("submit")), None)
                if at is not None:
                    dialog = _step(target, dialog, at)
            submit = next((o for o in (dialog or {}).get("options") or [] if o["label"].startswith("Submit")), None)
            if not dialog or dialog.get("kind") != "review" or not submit:
                raise Refused("The answers went in, but Submit isn't on screen. Submit them in the terminal.")
            if not all(s.get("done") for s in dialog.get("steps") or [] if not s.get("submit")):
                raise Refused("Not every question has an answer yet, so nothing was submitted.")
            _choose(target, dialog, submit)
    except Refused as error:
        error.more.setdefault("answered", done)
        raise
    return {"ok": True, "sent": done, "submitted": bool(body.get("submit"))}


_answering, _answering_lock = {}, threading.Lock()  # session id -> the lock held while an answer goes in
BUSY = "Answers are going in on the Mac. Try again in a moment."


def answer(sid: str, body: dict):
    """One answer at a time per session: a second one while keys are going in (a batch takes seconds) is refused with
    `busy`, never typed between them."""
    with _answering_lock:
        lock = _answering.setdefault(sid, threading.Lock())
    if not lock.acquire(blocking=False):
        raise Refused(BUSY, busy=True)
    try:
        return _answer(sid, body)
    finally:
        lock.release()


def _answer(sid: str, body: dict):
    """Answers what Claude is showing, or sends a reply.

    On a choice: `choice` picks a numbered option, with `text` for one that takes words (typed into its row, or added
    with Tab); `picks` sets a multiple choice's ticks and its typed row, `next` then moves on; `step` opens another of
    several questions; `row` picks an unnumbered row; `answers` sends every answer to a question of several at once
    (answer_batch). Without a choice on screen, `text` goes in as one paste and Enter,
    the way Close sends its prompt."""
    import hub_data as hub
    meta, target = hub.live_claude(sid)
    body = body or {}
    choice, text = body.get("choice"), body.get("text")
    if text is not None and not isinstance(text, str):
        raise Refused("Write a reply first.")
    if isinstance(text, str) and len(text) > 20000:
        raise Refused("That reply is too long to send from here.")
    asked = any(key in body for key in ("choice", "picks", "step", "row", "next", "answers"))
    dialog = _now(target) if asked or text is not None else None
    # `seen` is the sign of the question the person was looking at ("" for none): another one now on screen is never answered.
    if "seen" in body and sign_of(dialog) != body["seen"]:
        raise Refused(MOVED_ON, moved=True)
    if asked and dialog and dialog.get("held"):
        dialog = _release(target, dialog)
        if not dialog:
            raise Refused(GONE_CHOICE, gone=True)
        if "seen" in body and sign_of(dialog) != body["seen"]:
            raise Refused(MOVED_ON, moved=True)
    if body.get("release") is True:
        return _release_input(target)
    if "answers" in body:
        if not dialog:
            raise Refused(GONE_CHOICE, gone=True)
        return answer_batch(target, sid, dialog, body)
    if asked and dialog:
        if "step" in body:
            step = body["step"]
            if not isinstance(step, int) or isinstance(step, bool):
                raise Refused("Say which question to open.")
            _step(target, dialog, step)
            return {"ok": True}
        if "picks" in body or body.get("next"):
            picks = body.get("picks", [])
            if not dialog.get("multi"):
                raise Refused("This choice takes one answer.")
            if not isinstance(picks, list) or not all(isinstance(p, int) and not isinstance(p, bool) for p in picks):
                raise Refused("Say which options to tick.")
            words = " ".join(text.split()) if isinstance(text, str) else None
            dialog = _set_picks(target, sid, dialog, set(picks), words)
            if body.get("next"):
                if not dialog.get("next"):
                    raise Refused("There is no Next on screen.")
                _goto(target, dialog["next"]["row"])
                _keys(target, "Enter")
            return {"ok": True, "sent": dialog["next"]["label"] if body.get("next") else "ticks"}
        if "row" in body:
            row = body["row"]
            known_rows = [r["row"] for r in dialog.get("rows", [])] + ([dialog["next"]["row"]] if dialog.get("next") else [])
            if not isinstance(row, int) or isinstance(row, bool) or row not in known_rows:
                raise Refused("That isn't one of the rows on screen.")
            _goto(target, row)
            _keys(target, "Enter")
            return {"ok": True}
        if not isinstance(choice, int) or isinstance(choice, bool) or not 1 <= choice <= 99:
            raise Refused("Choose one of the numbered options.")
        option = _row_of(dialog, choice)
        if not option:
            raise Refused("That isn't one of the options on screen.")
        if isinstance(text, str) and text.strip():
            if not option.get("text"):
                raise Refused("That option takes no words. Choose it without them.")
            words = " ".join(text.split())
            if dialog.get("multi"):
                _write_into(target, sid, option, words)
                return {"ok": True, "sent": words}
            _write_into(target, sid, option, words)
            _keys(target, "Enter")
            return {"ok": True, "sent": words}
        if option.get("text") == "type" and not option.get("value"):
            raise Refused("Write what to send for that option first.")
        _choose(target, dialog, option)
        return {"ok": True, "sent": option["label"]}
    if asked and not dialog and any(key in body for key in ("picks", "step", "row", "next")):
        raise Refused(GONE_CHOICE, gone=True)
    if choice is not None:
        if not isinstance(choice, int) or isinstance(choice, bool) or not 1 <= choice <= 99:
            raise Refused("Choose one of the numbered options.")
        # No choice on screen: the number answers the options at the end of Claude's last reply, so it must be one of them.
        offered = options_in(track_of(sid, hub.transcript_of(sid)).get("said", ""))
        if choice > (len(offered) if offered else 9):
            raise Refused("That isn't one of the options Claude gave.")
        text = str(choice)
    if not isinstance(text, str) or not text.strip():
        raise Refused("Write a reply first.")
    if dialog:
        raise Refused("Claude is showing a choice. Answer it with its number.")
    if hub.typed_now(target):
        raise Refused("Something is already typed in this session. Send or clear it there first.")
    if body.get("interrupt") is True:
        return _interrupt_and_send(target, sid, text.strip())
    hub.paste_prompt(target, text.strip(), f"hub-reply-{sid}")
    return {"ok": True}


STOP_WAIT = 3.0  # how long Claude may take to stop after Escape before the words go in anyway


def _interrupt_and_send(target: str, sid: str, text: str) -> dict:
    """`interrupt`: the phone's "Stop and send". A message sent while Claude works goes into its type-ahead and is read
    at its next pause (Claude Code 2.1.355 moves a long command to the background for it, and never stops it); this
    stops the step first, as Escape at the terminal does, then sends. Escape is pressed only while Claude's footer says
    it works: on an idle prompt a second Escape opens the rewind menu. Waiting on helpers in the background is not
    working (they go on after Escape anyway), so there the words go in at once. Escape gives back anything still
    queued in Claude's type-ahead into its input: the words are added after it, so both go as one message."""
    import hub_data as hub
    stopped = False
    if working_in(hub.pane_of(target)):
        hub.tmux("send-keys", "-t", target, "Escape")
        end = time.time() + STOP_WAIT
        time.sleep(0.2)
        while working_in(hub.pane_of(target)) and time.time() < end:
            time.sleep(0.2)
        stopped = not working_in(hub.pane_of(target))
    if _now(target):
        raise Refused("Claude is showing a choice. Answer it with its number.")
    kept = hub.typed_now(target)
    hub.paste_prompt(target, f"\n\n{text}" if kept else text, f"hub-reply-{sid}")
    return {"ok": True, "stopped": stopped, **({"joined": True} if kept else {})}
