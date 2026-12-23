"""The state, kept fresh on the server and pushed to open pages as it changes.

A page used to learn of a change only when its 3-second poll came round, and each poll recomputed everything, with a
screen capture of every live session. Now, while a page is watching, one loop looks for a change four times a second
in what is cheap to read: each tmux window's last output (`#{window_activity}`) and the files the hooks, the hub and
Claude write. When something moved it recomputes the state with the hub's own functions, re-capturing only the panes
that printed since their last capture, and sends each open page what changed: the rows of the sessions that did, and
any other part of the state that did. GET /api/stream is that feed (Server-Sent Events); /api/state stays, and answers
from the loop's state while it is fresh.

Nobody watching (no stream open, no poll lately), the loop does nothing. Only hidden pages watching (a tab in the
background: its stream and polls say `bg=1`), it keeps a slow lane: a hook's write still shows within a couple of seconds,
but a printing pane recomputes every QUIET_BG seconds at most and the projects every PROJECTS_BG.

A stream the iPhone app opened (through /api/app/v1, hub_app.py) knows its device: on every ping it checks the device
is still paired, and a removal (hub_access.on_removed) tells it at once; either way it gets `event: bye` {why:
"removed"} and is closed.
"""
import asyncio, json, os, sys, threading, time, zlib

import hub_catcher as catcher
import hub_data as hub
import hub_status as status
import hub_terminal

PROBE = 0.25  # seconds between looks for a change, while a page watches
QUIET = 0.4  # a pane that keeps printing (a spinner, a build) recomputes at most this often; one that was quiet, at once
WOKE = 2  # seconds without output after which a pane's next output counts as news
REFRESH = 2.0  # the longest a watched state goes without a recompute: transcripts, timers, ports
PROJECTS = 10.0  # projects (stores, setup, dream checks) cost more (git in every store): recomputed beside the loop this often, and at once after a write
WATCHED = 20.0  # a poll counts as a page watching for this long
PROCESSES = 2.0  # the process table, read with ps, is reused this long within the loop (and dropped after a write)
KEEP = 15.0  # a pane's capture is reused for at most this long, even with no output: a resize reflows it without any
PING = 10.0  # a stream hears from the server at least this often, so a page can tell a quiet feed from a dead one
BACKLOG = 64  # messages a slow page may fall behind before its stream is closed; it reconnects and starts over
STREAMS = 32  # open streams at most
# The slow lane, while only hidden pages watch: what a spinner redraws is nobody's to see, a hook's write still counts at once.
PROBE_BG, QUIET_BG, REFRESH_BG, PROJECTS_BG = 2.0, 10.0, 20.0, 60.0
# A recompute costs more with many agents (each one's files are read): what only redraws (a spinner, a hook's tick) waits
# DUTY times as long as the last recompute took, so the loop stays near 1/(DUTY+1) of a core however busy the sessions are.
DUTY = 6
# The phone's lane, while only a registered iPhone watches (no page open, no poll): a hook's or Claude's own status write
# and a pane's output still count as in the slow lane, but the look-again-anyway and the projects come only every 5
# minutes, as nothing on a phone's notices needs them (measured: 12 idle lab sessions cost 6% of a core at 20 s, 1.65%
# at 300 s over 10 minutes, children included; tests/notify_cost_check.py).
REFRESH_PHONE = PROJECTS_PHONE = 300.0

_wake, _loop = None, None  # an asyncio.Event set by kick(), and the server's event loop
_lock = threading.Lock()
_latest, _latest_at, _latest_gen = None, 0.0, -1  # the last state the loop computed, when (monotonic), and on which writes
_base, _base_gen = None, -1  # the last whole state (its projects, groups and the rest stand until the next), and on which writes
_writes = 0  # writes so far: a state computed before the last one is not handed out
_seq, _rows, _top = 0, {}, {}  # what the pages were last sent: a number, and each session row and top-level part as JSON
_streams = []  # one queue per open stream
_polled = 0.0  # when /api/state was last asked for (monotonic)
_polled_fg = 0.0  # when a page in view last asked for it

# ── screens: reuse a capture while the pane has printed nothing since it was taken ──
_plain_pane = hub.pane_of
_screens = {}  # (target, args) -> (window_activity seen, wall time the capture started, text)
_activity = {}  # tmux session name -> its window's last output, in whole seconds
_here = threading.local()
_plain_ps = {"processes": status.processes, "commands_of": status.commands_of}
_ps = {}  # (name, args) -> (monotonic time, value)


def _cached_ps(name):
    """hub_status's ps readers, from the loop's thread only, reused for PROCESSES seconds. Every caller gets its own copy."""
    plain = _plain_ps[name]

    def read(*args):
        if not getattr(_here, "on", False):
            return plain(*args)
        args = tuple(tuple(a) if not isinstance(a, (str, int)) else a for a in args)  # a generator of pids becomes a key
        kept = _ps.get((name, args))
        if kept is None or time.monotonic() - kept[0] > PROCESSES:
            kept = _ps[(name, args)] = (time.monotonic(), plain(*args))
        return {key: list(value) if isinstance(value, list) else value for key, value in kept[1].items()}
    return read


def _pane(target, *args, **kwargs):
    """hub.pane_of, from the loop's thread only, without a capture when nothing has printed since the last one.

    window_activity is in whole seconds, so a capture is reused only if it started after the second its pane last
    printed in had ended: anything printed in that second is in it. A capture started in that same second is taken
    again next time."""
    if not getattr(_here, "on", False):
        return _plain_pane(target, *args, **kwargs)
    key = (target, args, tuple(sorted(kwargs.items())))
    seen, kept, now = _activity.get(target), _screens.get(key), time.time()
    if kept and seen is not None and kept[0] == seen and kept[1] >= seen + 1 and now - kept[1] < KEEP:
        return kept[2]
    text = _plain_pane(target, *args, **kwargs)
    if seen is not None:
        _screens[key] = (seen, now, text)
    return text


def _probe():
    """What moved since the last look: each window's last output, and the files that say what a session is doing."""
    out = hub.tmux("list-windows", "-a", "-F", "#{session_name} #{window_activity}").stdout
    activity = {}
    for line in out.splitlines():
        name, _, when = line.partition(" ")
        if when.isdigit():
            activity[name] = int(when)
    marks = []
    for folder in (hub.EVENTS, hub.META, hub.CLAUDE_SESSIONS):  # hook events, the hub's own session files, Claude's status files
        try:
            with os.scandir(folder) as found:
                marks.append(sorted((entry.name, entry.stat().st_mtime_ns) for entry in found if entry.name.endswith(".json")))
        except OSError:
            marks.append(None)
    woke = any(when - _activity.get(name, 0) >= WOKE for name, when in activity.items() if name in _activity and when != _activity[name])
    _activity.clear()
    _activity.update(activity)
    for key in [key for key in _screens if key[0] not in activity]:
        del _screens[key]  # a session that has gone
    # A capture taken in the same second as its pane's last output may have missed the end of that second: once the
    # second is over, it is taken again, even if the pane prints nothing more.
    now = time.time()
    unsettled = any(kept[1] < kept[0] + 1 <= now for kept in _screens.values())
    return activity, marks, woke, unsettled


def _access():
    """A request to pair that nobody finished, for Home's one row (hub_access.py); None when there is none."""
    import hub_access
    try:
        return hub_access.summary()
    except Exception as error:  # its file never costs the state its answer
        print(f"error: paired devices: {type(error).__name__}", flush=True)
        return None


def _whole() -> dict:
    """Everything, projects too. Slow at times (a store's git, a dream job), so it runs beside the sessions loop."""
    _here.on = True
    try:
        return {**hub.state(), "catcher": catcher.summary(), "reads": hub.reads_of(), "dones": hub.dones_of(), "triggers": hub_terminal.hits(), "access": _access()}
    finally:
        _here.on = False


def _sessions():
    """The sessions, fresh, on the last whole state; and the writes that whole state had seen."""
    base, gen = _base, _base_gen
    _here.on = True
    try:
        sessions = hub.sessions_state()
        try:  # each row's pull requests and the counts, from memory (hub_prs.py), as hub.state() adds them
            import hub_prs
            followed = hub_prs.state_part(sessions)
        except Exception as error:
            print(f"error: pull requests: {type(error).__name__}: {error}", flush=True)
            followed = {}
        base = {k: v for k, v in base.items() if k != "prs"}  # switched off since the whole state was read: none
        return {**base, "sessions": sessions, **followed, "catcher": catcher.summary(), "reads": hub.reads_of(), "dones": hub.dones_of(), "triggers": hub_terminal.hits(), "access": _access(), "at": time.time()}, gen
    finally:
        _here.on = False


def _timed_sessions():
    """_sessions, and the CPU seconds this thread spent on it: not wall time, as a slow git is no reason to wait."""
    began = time.thread_time()
    state, gen = _sessions()
    return state, gen, min(time.thread_time() - began, 2.0)


def _event(kind: str, data) -> bytes:
    return f"event: {kind}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n".encode()


def _send(stream, message):
    if stream["behind"]:
        return
    if stream["queue"].qsize() >= BACKLOG:  # nothing more for it: the stream closes, and the page reconnects and starts over
        stream["behind"] = True
        while not stream["queue"].empty():
            stream["queue"].get_nowait()
        stream["queue"].put_nowait(None)
    else:
        stream["queue"].put_nowait(message)


def _publish(state: dict, gen: int):
    """Keeps the state for /api/state, and sends open pages what changed in it."""
    global _latest, _latest_at, _latest_gen, _seq, _rows, _top
    rows = {row["id"]: json.dumps(row, sort_keys=True) for row in state.get("sessions", [])}
    top = {key: json.dumps(value, sort_keys=True) for key, value in state.items() if key not in ("sessions", "at", "projects_read")}  # times alone are no news
    changed = [sid for sid, text in rows.items() if _rows.get(sid) != text]
    gone = [sid for sid in _rows if sid not in rows]
    order = list(rows) != list(_rows)
    parts = [key for key, text in top.items() if _top.get(key) != text]
    dropped = [key for key in _top if key not in top]
    with _lock:
        _latest, _latest_at, _latest_gen = state, time.monotonic(), gen
    diff = None
    if changed or gone or order or parts or dropped or not _seq:
        _seq += 1
        _rows, _top = rows, top
        by_id = {row["id"]: row for row in state.get("sessions", [])}
        diff = _event("diff", {"seq": _seq, "base": _seq - 1, "at": state.get("at"), "rows": [by_id[sid] for sid in changed], "gone": gone,
                               "order": list(rows) if order else None, "set": {key: state[key] for key in parts}, "unset": dropped})
    full = None
    for stream in _streams:
        if stream["synced"]:
            if diff:
                _send(stream, diff)
        else:
            full = full or _event("full", {"seq": _seq, "state": state})
            stream["synced"] = True
            _send(stream, full)
    try:  # notices for the iPhone (hub_notify.py): it compares and queues; Apple is the sender thread's
        import hub_notify
        hub_notify.observe(state)
    except Exception as error:
        print(f"error: notices: {type(error).__name__}: {error}", file=sys.stderr, flush=True)


def _phone() -> bool:
    """A registered iPhone with notices on counts as a hidden page: the slow lane runs for it (hub_notify.py)."""
    try:
        import hub_notify
        return hub_notify.listening()
    except Exception:
        return False


def watched() -> bool:
    return bool(_streams) or time.monotonic() - _polled < WATCHED or _phone()


def _notice_due():
    """Seconds until a held notice is due (hub_notify), or None."""
    try:
        import hub_notify
        return hub_notify.due_in()
    except Exception:
        return None


def in_view() -> bool:
    """A page in view watches: a stream that isn't a hidden tab's, or a poll from one lately."""
    return any(not stream.get("bg") for stream in _streams) or time.monotonic() - _polled_fg < WATCHED


def fresh(limit: float = None, bg: bool = False):
    """The loop's state if it is newer than `limit` seconds and no write came since; else None. Counts as a page watching.
    While pages watch, the loop's state is never older than REFRESH plus a look, and a change shows in it within a
    second, so a poll gets it as it is rather than a recompute."""
    global _polled, _polled_fg
    _polled = time.monotonic()
    if not bg:
        _polled_fg = _polled
    if limit is None:
        limit = REFRESH_BG + 2 * PROBE_BG if bg and not in_view() else REFRESH + 2 * PROBE
    if _wake is not None and _loop is not None:
        _loop.call_soon_threadsafe(_wake.set)  # a page that polls is watching: the loop wakes if it was resting
    with _lock:
        if _latest is not None and _latest_gen == _writes and time.monotonic() - _latest_at < limit:
            return _latest
    return None


def kick(write: bool = False):
    """A write landed (or a page arrived): look again now, and after a write recompute everything."""
    global _writes
    if write:
        _ps.clear()
        with _lock:
            _writes += 1
    if _wake is not None:
        _wake.set()


async def _run():
    global _base, _base_gen
    loop = asyncio.get_event_loop()
    marks, at, projects_at, whole, seen_writes, cost = None, 0.0, 0.0, None, 0, 0.0

    def landed(done, gen):
        global _base, _base_gen
        try:
            _base, _base_gen = done.result(), gen
        except Exception as error:
            print(f"error: state loop: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        _wake.set()  # sent with the next sessions

    while True:
        near = in_view()
        probe, quiet, refresh, projects = (PROBE, QUIET, REFRESH, PROJECTS) if near else (PROBE_BG, QUIET_BG, REFRESH_BG, PROJECTS_BG)
        if not near and not _streams and time.monotonic() - _polled >= WATCHED:  # nobody but a registered phone, if anyone
            refresh, projects = REFRESH_PHONE, PROJECTS_PHONE
        quiet = max(quiet, DUTY * cost)
        due = _notice_due()
        if due is not None:
            probe = min(probe, max(0.05, due + 0.02))  # a notice held for its 2 s, or a Live Activity update held for its 15 s, is looked at again then
        try:
            await asyncio.wait_for(_wake.wait(), probe)
        except asyncio.TimeoutError:
            pass
        woken = _wake.is_set()
        _wake.clear()
        if not watched():
            marks = None
            continue
        try:
            write, seen_writes = _writes != seen_writes, _writes
            if _base is None:
                gen = _writes
                _base, _base_gen = await loop.run_in_executor(None, _whole), gen
                projects_at = time.monotonic()
            elif (_base_gen != _writes or time.monotonic() - projects_at > projects) and (whole is None or whole.done()):
                projects_at, gen = time.monotonic(), _writes
                whole = loop.run_in_executor(None, _whole)
                whole.add_done_callback(lambda done, gen=gen: landed(done, gen))
            now = await loop.run_in_executor(None, _probe)
            since = time.monotonic() - at
            files = marks is None or (now[1][:2] != marks[1][:2] and since > DUTY * cost)  # a hook or the hub wrote: a state may have changed
            # Claude's status files are every Claude's on this Mac, the hub's or not, so they count as a busy pane does.
            screens = marks is not None and (now[0] != marks[0] or now[3] or now[1][2] != marks[1][2]) and (since > quiet or (now[2] and near))
            due = _notice_due()
            if not ((woken and (near or any(not s["synced"] for s in _streams))) or write or files or screens or since > refresh or (due is not None and due <= 0)):
                continue
            marks = now
            state, gen, cost = await loop.run_in_executor(None, _timed_sessions)
            at = time.monotonic()
            _publish(state, gen)
        except Exception as error:  # the loop keeps going; the poll still answers on its own
            print(f"error: state loop: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
            await asyncio.sleep(1)


BYE = object()  # put on an app stream's queue when its device is removed: `bye`, then the stream ends


def _removed(ids, undone):
    """hub_access.on_removed, in a request's thread: every open stream of a removed device is told to go."""
    if undone or _loop is None:
        return
    for stream in list(_streams):
        if stream.get("device") in ids:
            _loop.call_soon_threadsafe(stream["queue"].put_nowait, BYE)


def _still_paired(did) -> bool:
    import hub_access
    try:
        return hub_access.paired(did)
    except Exception as error:  # a file that can't be read never ends a stream
        print(f"error: paired devices: {type(error).__name__}", flush=True)
        return True


def start():
    """Called once from the server's main(): the loop, and the screen cache in front of hub.pane_of."""
    global _wake, _loop
    import hub_access
    _loop = asyncio.get_event_loop()
    _wake = asyncio.Event()
    hub.pane_of = _pane
    status.processes, status.commands_of = _cached_ps("processes"), _cached_ps("commands_of")
    if _removed not in hub_access.on_removed:
        hub_access.on_removed.append(_removed)
    import hub_notify
    hub_notify.start()
    hub_notify.app_open = lambda did: any(s.get("device") == did and not s.get("bg") for s in list(_streams))
    return asyncio.ensure_future(_run())


async def stream(reader, writer, security: str, bg: bool = False, device: str = None, pack: bool = False):
    """GET /api/stream: the whole state once, then what changes, as Server-Sent Events, until the page goes.
    `device`: the app device's id, for a stream through /api/app/v1 (None for a browser's).
    `pack`: gzipped, each event flushed as it goes, so none waits for the next (the first state is a quarter the bytes)."""
    if len(_streams) >= STREAMS:
        writer.write(f"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n{security}\r\n".encode())
        await writer.drain()
        return
    encoding = "Content-Encoding: gzip\r\nVary: Accept-Encoding\r\n" if pack else ""
    writer.write(f"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\nX-Accel-Buffering: no\r\n{encoding}{security}\r\n".encode())
    squeeze = zlib.compressobj(6, zlib.DEFLATED, 31) if pack else None

    def sent(message: bytes) -> bytes:
        return squeeze.compress(message) + squeeze.flush(zlib.Z_SYNC_FLUSH) if squeeze else message

    writer.write(sent(b"retry: 2000\n\n"))  # how long the browser waits before it reconnects on its own
    me = {"queue": asyncio.Queue(), "synced": False, "behind": False, "bg": bg, "device": device}
    with _lock:
        ready = _latest is not None and _latest_gen == _writes and time.monotonic() - _latest_at < (REFRESH_BG if bg and not in_view() else REFRESH)
    if ready and _seq:
        me["synced"] = True
        me["queue"].put_nowait(_event("full", {"seq": _seq, "state": _latest}))
    _streams.append(me)
    kick()
    gone = asyncio.ensure_future(reader.read(1))  # a page sends nothing on this connection: anything at all, or its end, means it has gone
    loop = asyncio.get_event_loop()
    checked = time.monotonic()
    try:
        await writer.drain()
        if device and not await loop.run_in_executor(None, _still_paired, device):  # removed between its admission and now: not one state
            writer.write(sent(_event("bye", {"why": "removed"})))
            await asyncio.wait_for(writer.drain(), PING * 2)
            return
        while not gone.done():
            getting = asyncio.ensure_future(me["queue"].get())
            done, _ = await asyncio.wait([getting, gone], timeout=PING, return_when=asyncio.FIRST_COMPLETED)
            if getting not in done:
                getting.cancel()
                if gone.done():
                    break
                message = _event("ping", {"seq": _seq})
            else:
                message = getting.result()
            if device and message is not BYE and time.monotonic() - checked >= PING:  # every PING seconds, however busy the feed
                checked = time.monotonic()
                if not await loop.run_in_executor(None, _still_paired, device):
                    message = BYE
            if message is None:  # fell too far behind
                break
            if message is BYE:  # its device was removed
                writer.write(sent(_event("bye", {"why": "removed"})))
                await asyncio.wait_for(writer.drain(), PING * 2)
                break
            writer.write(await loop.run_in_executor(None, sent, message) if pack and len(message) > 65536 else sent(message))
            await asyncio.wait_for(writer.drain(), PING * 2)  # a page that stops reading is gone too
    except (ConnectionError, asyncio.TimeoutError, RuntimeError):
        pass
    finally:
        gone.cancel()
        if me in _streams:
            _streams.remove(me)
