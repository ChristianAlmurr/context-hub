"""What becomes a notice on the iPhone, and the Live Activity's content (docs/design/ios/api.md §8.2 to §8.5).

hub_push._publish hands every state the loop computes to `observe`, which only compares it with the last one and
queues what changed for the sender thread (hub_apns.py); nothing here waits on Apple. A registered phone with notices
on counts as a hidden page (hub_push.watched), so the loop keeps its slow lane while no page is open.

- **The registry**: <state>/push/devices.json (0600, in a 0700 folder sessions can't write: hub_shell.NAMES), per
  paired app device: {apns: {token, env}, activity: {start_token, env, tokens{<activity id>: {token, at}}}, prefs,
  registered_at, app, last_sent, last_error}. Only a device hub_access lists as a paired app gets anything, checked at
  send time.
- **Notices** (§8.3): a row that turns `needs` (by its `ask.kind`: a question, a permission, a plan, a role's gate, a
  menu), held 2 s so a flapping state sends nothing; an error once per turn; a decisive finish (off by default); the
  Dream Catcher's run ending with something waiting; a followed pull request whose wait becomes the person's. One
  alert per session per 20 s unless the kind changes (the rest go passive); the hub's `muted_projects` send nothing;
  inside a phone's quiet hours everything is passive and silent. Withdrawn (a background push) when the row leaves
  `needs`, when it is marked read, and when the session goes.
- **The payload** carries the project's name and never what Claude or the person wrote: no `asking`, no reply, no
  session title, no command. Its `ref` lets the phone's Notification Service Extension fetch the text over Tailscale
  (`GET push/notice/<ref>`): for its own device only, for an hour, `current: false` once the thing is gone.
- **The Live Activity** (§8.5, D38): counts and the top session; with `activity_text` on (the default) also the
  session's name (≤ 60) and what it waits on (≤ 160) or does (≤ 80), which passes through Apple. An update only when
  the counts, the top session, its kind or its sign change: priority 10 when something new needs you, else 5, at most
  one routine update per 15 s; one calm update when all is quiet and one `end` 15 min later; started with the push-to-start token when the app isn't
  open.
- **A removal** (hub_access.on_removed): nothing more is sent to that device from that moment, its Live Activity gets
  one `end`, and its registration is dropped once the 10 s undo window has passed (an undo keeps it whole).
"""
import hashlib, json, os, re, secrets, threading, time

import hub_apns as apns
import hub_base as base

DEVICES = apns.DIR / "devices.json"
HOLD = 2.0  # a needs row must hold this long before it is a notice
ALERT_GAP = 20.0  # one alert per session per this long, unless the kind changes
REF_LIFE = 3600
LA_GAP = 15.0  # one routine Live Activity update per this long
LA_STALE = 900
LA_REFRESH = 600  # the same state is sent again this often, so the activity never reaches its stale date while the hub runs
LA_ROOM = 3500  # bytes of content state: Apple takes 4 KB with the push's own fields around it
LA_LIFE = 8 * 3600  # iOS ends an activity after 8 hours
UNDO_LIFE = 10.5
EXPIRY = {"question": 3600, "permission": 3600, "plan": 3600, "gate": 3600, "look": 3600, "error": 6 * 3600, "finished": 86400, "catcher": 86400, "pr": 86400}
LEVEL = {"question": "time-sensitive", "permission": "time-sensitive", "plan": "time-sensitive", "gate": "time-sensitive", "look": "time-sensitive",
         "error": "active", "finished": "passive", "catcher": "passive", "pr": "active"}
CATEGORY = {"question": "CH_QUESTION", "permission": "CH_LOOK", "plan": "CH_REVIEW", "gate": "CH_ANSWER", "look": "CH_LOOK", "error": "CH_LOOK",
            "finished": "CH_FINISHED", "catcher": "CH_REVIEW", "pr": "CH_LOOK"}
PREF_OF = {"question": "needs", "permission": "needs", "plan": "needs", "gate": "needs", "look": "needs", "error": "error", "finished": "finished",
           "catcher": "catcher", "pr": "prs"}
NEEDS_KINDS = ("question", "permission", "plan", "gate", "look")
DEFAULT_PREFS = {"needs": True, "finished": False, "error": True, "catcher": True, "prs": True, "activity": True, "activity_text": True, "text": False, "quiet": None}
TOKEN = re.compile(r"^[0-9a-fA-F]{16,256}$")
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
AID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")

clock = time.time  # a test sets its own
app_open = lambda did: False  # hub_push.start sets it: whether that device's app has its stream open now

_lock = threading.RLock()
_reg = None
_suppressed = {}  # device id -> when its registration is dropped (a removal's undo window)
_timers = {}
_mem = {}  # session id -> what was seen and sent
_other = {"catcher": None, "prs": {}}
_refs = {}  # ref -> {device, sid, kind, sign, at, project, answerable}
_la = {}  # device id -> {"sig", "at", "ended", "needs"}
_dues = {}  # what waits: key -> wall time it is due
_last = {"at": 0.0, "state": None}


# ── the registry ──
def _load():
    global _reg
    if _reg is None:
        try:
            raw = json.loads(DEVICES.read_text())
        except (OSError, ValueError):
            raw = {}
        _reg = {"devices": raw.get("devices") if isinstance(raw.get("devices"), dict) else {}}
    return _reg


def _save():
    apns._private_dir()
    spare = DEVICES.with_suffix(".tmp")
    fd = os.open(spare, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(_reg, f)
    os.replace(spare, DEVICES)


def _entry(did) -> dict:
    return _load()["devices"].get(did)


def prefs_of(did) -> dict:
    with _lock:
        held = (_entry(did) or {}).get("prefs") or {}
        return {**DEFAULT_PREFS, **{k: v for k, v in held.items() if k in DEFAULT_PREFS}}


def _paired_app(did) -> bool:
    import hub_access
    try:
        return hub_access.paired(did, kind="app")
    except Exception:
        return False


def may_send(did) -> bool:
    """At send time: a paired app, not inside a removal's window, still registered."""
    with _lock:
        if did in _suppressed or not _entry(did):
            return False
    return _paired_app(did)


def listening() -> bool:
    """A registered phone that wants anything: the state loop keeps its slow lane for it."""
    with _lock:
        for did, d in _load()["devices"].items():
            if did in _suppressed:
                continue
            p = {**DEFAULT_PREFS, **(d.get("prefs") or {})}
            has = (d.get("apns") or {}).get("token") or (d.get("activity") or {}).get("start_token") or (d.get("activity") or {}).get("tokens")
            if has and any(p.get(k) for k in ("needs", "finished", "error", "catcher", "prs", "activity")):
                return True
    return False


def _token(value, what):
    if not isinstance(value, str) or not TOKEN.match(value):
        raise base.Malformed(f"That isn't {what}.")
    return value.lower()


def _env(value):
    if value in (None, ""):
        return "production"
    if value not in ("production", "sandbox"):
        raise base.Malformed("env is production or sandbox.")
    return value


def register(did, body):
    token, env = _token(body.get("token"), "a device token"), _env(body.get("env"))
    app = str(body.get("app") or "")[:40]
    with _lock:
        d = _load()["devices"].setdefault(did, {"prefs": dict(DEFAULT_PREFS), "registered_at": clock()})
        if (d.get("apns") or {}).get("token") != token:
            d["last_error"] = None  # a new token, or one given back after Apple refused the old: that error is past
        d["apns"], d["app"] = {"token": token, "env": env}, app
        d.setdefault("registered_at", clock())
        _save()
    import hub_push
    hub_push.kick()  # the loop starts its slow lane for this phone
    return {"ok": True, "prefs": prefs_of(did)}


def unregister(did):
    with _lock:
        if _load()["devices"].pop(did, None) is not None:
            _save()
    return {"ok": True}


def set_prefs(did, body):
    if not isinstance(body, dict) or not body:
        raise base.Malformed("Say which switch.")
    with _lock:
        d = _entry(did)
        if d is None:
            raise base.Refused("That iPhone hasn't registered for notices yet. Open the app on it and allow notices.")
        prefs = {**DEFAULT_PREFS, **(d.get("prefs") or {})}
        for key, value in body.items():
            if key not in DEFAULT_PREFS:
                raise base.Malformed(f"There's no switch called {key}.")
            if key == "quiet":
                if value is not None and not (isinstance(value, dict) and set(value) == {"from", "to"} and all(isinstance(value[k], str) and HHMM.match(value[k]) for k in value)):
                    raise base.Malformed("Quiet hours are {\"from\": \"22:30\", \"to\": \"07:30\"}, or null.")
            elif not isinstance(value, bool):
                raise base.Malformed(f"{key} is true or false.")
            prefs[key] = value
        d["prefs"] = prefs
        _save()
    return {"prefs": prefs_of(did)}


def set_activity_start(did, body):
    token, env = _token(body.get("start_token"), "a push-to-start token"), _env(body.get("env"))
    with _lock:
        d = _load()["devices"].setdefault(did, {"prefs": dict(DEFAULT_PREFS), "registered_at": clock()})
        a = d.setdefault("activity", {})
        a["start_token"], a["env"] = token, env
        _save()
    return {"ok": True}


def set_activity(did, aid, body, gone=False):
    if not AID.match(aid or ""):
        raise base.Malformed("That isn't an activity id.")
    with _lock:
        d = _load()["devices"].setdefault(did, {"prefs": dict(DEFAULT_PREFS), "registered_at": clock()})
        tokens = d.setdefault("activity", {}).setdefault("tokens", {})
        if gone:
            tokens.pop(aid, None)
        else:
            token = _token(body.get("token"), "an activity token")
            if (tokens.get(aid) or {}).get("token") != token:
                # An activity the app started has no answer buttons until the hub's first push: send it now, though
                # nothing changed since the last one (it waited up to LA_REFRESH).
                _la.setdefault(did, {})["sig"] = None
                _dues[f"la-{did}"] = clock()
            tokens[aid] = {"token": token, "env": _env(body.get("env") or d["activity"].get("env")), "at": clock()}
            _la.setdefault(did, {})["ended"] = False
        _save()
    return {"ok": True}


def drop_token(did, token):
    """Apple says a token is dead (hub_apns.on_dead): gone from the registry, if it is still the one held."""
    with _lock:
        d = _entry(did)
        if not d:
            return
        changed = False
        if (d.get("apns") or {}).get("token") == token:
            d.pop("apns", None)
            changed = True
        a = d.get("activity") or {}
        if a.get("start_token") == token:
            a.pop("start_token", None)
            changed = True
        for aid in [k for k, v in (a.get("tokens") or {}).items() if v.get("token") == token]:
            a["tokens"].pop(aid)
            changed = True
        if changed:
            _save()


def _record(job, status, reason):
    """hub_apns.sent_hooks: the registry's last_sent and last_error, for Settings."""
    did = job.get("device")
    with _lock:
        d = _entry(did)
        if not d:
            return
        if status == 200:
            d["last_sent"], d["last_error"] = clock(), None
        else:
            d["last_error"] = {"at": clock(), "status": status, "reason": reason}
        _save()


# ── removals (hub_access.on_removed) ──
def _removed(ids, undone):
    with _lock:
        for did in ids:
            if undone:
                _suppressed.pop(did, None)
                t = _timers.pop(did, None)
                if t:
                    t.cancel()
                continue
            if did in _suppressed or not _entry(did):
                continue
            _suppressed[did] = clock() + UNDO_LIFE
            _end_activity(did, force=True)
            t = threading.Timer(UNDO_LIFE, _drop_later, args=(did,))
            t.daemon = True
            _timers[did] = t
            t.start()
        for ref in [r for r, v in _refs.items() if v["device"] in ids and not undone]:
            _refs.pop(ref, None)


def _drop_later(did):
    still = _paired_app(did)  # asked outside this module's lock: hub_access calls _removed holding its own
    with _lock:
        if did not in _suppressed:
            return
        _suppressed.pop(did, None)
        _timers.pop(did, None)
        if not still and _load()["devices"].pop(did, None) is not None:
            _save()


# ── the notices ──
def kind_of(row) -> str:
    ask = row.get("ask") or {}
    k = ask.get("kind")
    if k in ("question", "choice", "review"):
        return "question"
    if k in ("permission", "plan", "gate"):
        return k
    if k in ("menu", "first-run"):
        return "look"
    waiting = ((row.get("orch") or {}).get("needs") or [])
    if waiting:
        return "plan" if waiting[0].get("kind") == "plan" else "gate"
    return "question" if row.get("asks") else "permission"


def _project(row) -> str:
    p = str(row.get("project") or "")
    return "Context Hub" if p == base.HUB_PROJECT else p


def _quiet(prefs, at) -> bool:
    q = prefs.get("quiet")
    if not isinstance(q, dict):
        return False
    t = time.localtime(at)
    now = t.tm_hour * 60 + t.tm_min
    a, b = (int(q[k][:2]) * 60 + int(q[k][3:]) for k in ("from", "to"))
    return a <= now < b if a <= b else now >= a or now < b


def _muted(project) -> bool:
    try:
        import hub_settings
        return project in (hub_settings.value("muted_projects") or [])
    except Exception:
        return False


def _collapse(text: str) -> str:
    return text if len(text.encode()) <= 64 else text[:40] + hashlib.sha256(text.encode()).hexdigest()[:16]


def _counts(rows) -> dict:
    return {"needs": sum(1 for r in rows if r.get("state") == "needs"), "working": sum(1 for r in rows if r.get("state") == "working")}


BODY = {"question": "A session needs you", "permission": "A session needs you", "plan": "A session needs you", "gate": "A session needs you", "look": "A session needs you",
        "error": "A session stopped with an error", "finished": "A session finished"}


def payload(kind, project, sid, ref, answerable, counts, level, now, body=None, thread=None):
    """A notice as Apple gets it: the project's name, never a word of the session's."""
    aps = {"alert": {"title": project, "body": body or BODY[kind].format(p=project)}, "interruption-level": level, "relevance-score": 1.0 if level == "time-sensitive" else 0.5,
           "thread-id": thread or f"s-{sid}", "category": CATEGORY[kind], "mutable-content": 1, "badge": counts["needs"]}
    if level != "passive":
        aps["sound"] = "default"
    ch = {"v": 1, "kind": kind, "sid": sid, "project": project, "ref": ref, "answerable": bool(answerable), "counts": counts, "at": int(now)}
    return {"aps": aps, "ch": ch}


def _devices():
    """(device id, entry) of every registered device that may get something now."""
    with _lock:
        return [(did, d) for did, d in _load()["devices"].items() if did not in _suppressed]


def _send(kind, project, sid, collapse, counts, now, sign="", answerable=False, passive=False, body=None, thread=None):
    """One notice to every phone that wants it. Returns the device ids it was queued for."""
    if _muted(project if project != "Context Hub" else base.HUB_PROJECT):
        return []
    sent = []
    for did, d in _devices():
        tok = d.get("apns") or {}
        prefs = {**DEFAULT_PREFS, **(d.get("prefs") or {})}
        if not tok.get("token") or not prefs.get(PREF_OF[kind]):
            continue
        ref = secrets.token_urlsafe(16)
        with _lock:
            _refs[ref] = {"device": did, "sid": sid, "kind": kind, "sign": sign, "at": now, "project": project, "answerable": bool(answerable)}
        quiet = _quiet(prefs, now)
        level = "passive" if quiet or passive else LEVEL[kind]
        apns.enqueue({"device": did, "kind": kind, "sid": sid, "token": tok["token"], "env": tok.get("env", "production"), "push_type": "alert",
                      "priority": 5 if level == "passive" else 10, "expiry": now + EXPIRY[kind], "collapse": _collapse(collapse),
                      "payload": payload(kind, project, sid, ref, answerable, counts, level, now, body, thread), "check": may_send})
        sent.append(did)
    return sent


def _withdraw(collapses, dids, now):
    for did, d in _devices():
        tok = d.get("apns") or {}
        if did not in dids or not tok.get("token"):
            continue
        apns.enqueue({"device": did, "kind": "withdraw", "sid": None, "token": tok["token"], "env": tok.get("env", "production"), "push_type": "background",
                      "priority": 5, "expiry": now + 3600, "payload": {"aps": {"content-available": 1}, "ch": {"v": 1, "withdraw": sorted(collapses)}}, "check": may_send})


def _since(row, first):
    at = row.get("changedAt")
    return at if isinstance(at, (int, float)) and first - 5 <= at <= first + 1 else first


def observe(state: dict):
    """One state from the loop: compare, queue what changed. Cheap: no screen, no file but the registry."""
    now = clock()
    have = bool(_devices()) and apns.ready()  # without a working apns block nothing is sent: the next look after it is set up only learns
    with _lock:
        prime = _last["state"] is None or not _last.get("had")  # the first look with a phone to tell only learns what is there
        _last.update(at=now, state=state, had=have)
        for key in [k for k, v in _refs.items() if now - v["at"] > REF_LIFE]:
            _refs.pop(key, None)
        _dues.clear()
    if not have:
        return
    rows = [r for r in state.get("sessions") or [] if isinstance(r, dict) and r.get("id")]
    counts = _counts(rows)
    reads = state.get("reads") or {}
    seen = set()
    for row in rows:
        sid = row["id"]
        seen.add(sid)
        m = _mem.setdefault(sid, {"sent": {}})
        st, project = row.get("state"), _project(row)
        was = m.get("state")
        if st == "needs":
            kind, ask = kind_of(row), row.get("ask") or {}
            sign = str(ask.get("sign") or "")
            if was != "needs":
                m["since"] = _since(row, now)
                m["notified"], m["key"] = None, None
            key = (kind, sign)
            if m.get("key") != key:
                m["key"], m["key_at"] = key, (m["since"] if m.get("notified") is None else now)
            done = m.get("notified")
            if done and done[0] == kind and done[1] == "" and sign:
                m["notified"] = done = key  # the dialog a hook announced, now drawn: the same thing
            fresh = done is None or done[0] != kind or (sign and sign != done[1])
            if fresh:
                if prime:
                    m["notified"] = key
                elif now - m["key_at"] >= HOLD:
                    passive = now - m.get("alert_at", 0) < ALERT_GAP and m.get("alert_kind") == kind
                    got = _send(kind, project, sid, f"n-{sid}", counts, now, sign=sign, answerable=kind == "question" and ask.get("answerable") is True, passive=passive)
                    m["notified"] = key
                    if got:
                        m["sent"].setdefault(f"n-{sid}", set()).update(got)
                        if not passive:
                            m["alert_at"], m["alert_kind"] = now, kind
                else:
                    _dues[f"n-{sid}"] = m["key_at"] + HOLD
        elif was == "needs" and m["sent"].get(f"n-{sid}"):
            _withdraw({f"n-{sid}"}, m["sent"].pop(f"n-{sid}"), now)
        if st == "error" and was != "error":
            mark = row.get("changedAt") or now
            if not prime and mark != m.get("error_mark"):
                got = _send("error", project, sid, f"e-{sid}", counts, now)
                if got:
                    m["sent"].setdefault(f"e-{sid}", set()).update(got)
            m["error_mark"] = mark
        if st == "finished" and was in ("working", "needs") and row.get("decisive"):
            mark = row.get("changedAt") or now
            if not prime and mark != m.get("finish_mark"):
                got = _send("finished", project, sid, f"f-{sid}", counts, now)
                if got:
                    m["sent"].setdefault(f"f-{sid}", set()).update(got)
            m["finish_mark"] = mark
        read = reads.get(sid)
        if read is not None and "read" in m and read != m["read"] and m["sent"]:
            dids = set().union(*m["sent"].values())
            _withdraw(set(m["sent"]), dids, now)
            m["sent"] = {}
        m["read"] = read
        m["state"] = st
        _prs(row, now, prime, counts)
    for sid in [s for s in _mem if s not in seen]:
        m = _mem.pop(sid)
        if m["sent"]:
            _withdraw(set(m["sent"]), set().union(*m["sent"].values()), now)
    _catcher(state.get("catcher") or {}, now, prime, counts)
    _activity(rows, counts, now, prime)


def _prs(row, now, prime, counts):
    for pr in row.get("prs") or []:
        rid = str(pr.get("id") or "")
        waits = pr.get("waits") or {}
        mine = waits.get("for") == "you"
        mark = (mine, waits.get("since"))
        if not rid or _other["prs"].get(rid) == mark:
            continue
        before = _other["prs"].get(rid)
        _other["prs"][rid] = mark
        if mine and not prime and (before is None or not before[0] or before[1] != mark[1]):
            _send("pr", str(pr.get("project") or _project(row)), row["id"], f"pr-{rid}", counts, now, body=f"#{pr.get('number')} waits for you", thread=f"pr-{rid}"[:64])


def _catcher(c, now, prime, counts):
    run, waiting = c.get("run"), int(c.get("waiting") or 0)
    mark = (run, c.get("phase"), waiting)
    if _other["catcher"] == mark:
        return
    _other["catcher"] = mark
    if not prime and run and c.get("phase") == "settled" and waiting > 0:
        _send("catcher", "Dream Catcher", None, "catcher", counts, now, body=f"Dream Catcher · {waiting} wait{'s' if waiting == 1 else ''} for you", thread="catcher")


# ── the Live Activity ──
def _line(row, kind) -> str:
    import hub_status
    if kind == "permission":
        # Claude's own line for a command ("Run the rate limit tests"), else "Run <command>", "Edit <file>", "Fetch <host>"
        said = hub_status.say_line(row["id"]) or hub_status.ask_words(row.get("asking"))
        if not said and row.get("asking"):
            said = hub_status.short(row["asking"], 160)
        return said[:160] if said else "Run a command"
    if kind == "plan":
        return "Claude's plan is ready"
    if kind == "working":
        a = row.get("activity") or {}
        return " ".join(x for x in (str(a.get("tool") or ""), str(a.get("target") or "")) if x)[:80] if isinstance(a, dict) else ""
    return str(row.get("asking") or "")[:160]


def activity_content(rows, counts, with_text=True) -> dict:
    """The content state (≤ 4 KB): counts, and the session on top: the one waiting longest, else the newest at work."""
    waiting = sorted((r for r in rows if r.get("state") == "needs"), key=lambda r: (_mem.get(r["id"]) or {}).get("since") or r.get("changedAt") or 0)
    working = sorted((r for r in rows if r.get("state") == "working"), key=lambda r: -((r.get("turn") or {}).get("since") or 0))
    out = {"v": 1, "needs": counts["needs"], "working": counts["working"], "top": None, "calm": not waiting and not working}
    top = (waiting or working or [None])[0]
    if top is not None:
        kind = kind_of(top) if top.get("state") == "needs" else "working"
        since = (_mem.get(top["id"]) or {}).get("since") if kind != "working" else (top.get("turn") or {}).get("since")
        out["top"] = {"sid": top["id"], "project": _project(top)[:60], "kind": kind, "since": since or top.get("changedAt")}
        if with_text:
            out["top"]["session"] = str(top.get("title") or "")[:60]
            out["top"]["line"] = _line(top, kind)
            if kind in NEEDS_KINDS:
                out["top"].update(answer_fields(top, kind, 40, 3))
    raw = json.dumps(out)
    while len(raw.encode()) > LA_ROOM and out["top"] and out["top"].get("line"):
        out["top"]["line"] = out["top"]["line"][: len(out["top"]["line"]) // 2]
        raw = json.dumps(out)
    if len(raw.encode()) > LA_ROOM and out["top"]:  # letters that take six bytes each: only the app shows it all
        for key in ("run", "show", "head"):
            out["top"].pop(key, None)
    return out


def _sig(rows, counts):
    content = activity_content(rows, counts, with_text=False)
    top = content["top"] or {}
    sign = ""
    if top.get("sid"):
        row = next((r for r in rows if r["id"] == top["sid"]), {})
        sign = str((row.get("ask") or {}).get("sign") or "")
    return [counts["needs"], counts["working"], top.get("sid"), top.get("kind"), sign]


def _la_job(did, tok, env, aps, priority, now, kind="activity"):
    return {"device": did, "kind": kind, "sid": None, "token": tok, "env": env, "push_type": "liveactivity", "suffix": ".push-type.liveactivity",
            "priority": priority, "expiry": now + 3600, "payload": {"aps": aps}, "check": may_send}


def _end_activity(did, force=False):
    now = clock()
    with _lock:
        d = _entry(did) or {}
        tokens = dict(((d.get("activity") or {}).get("tokens")) or {})
        st = _la.setdefault(did, {})
        st.update(ended=True, sig=None, calm_at=None)
        if tokens:
            d["activity"]["tokens"] = {}
            _save()
    content = {"v": 1, "needs": 0, "working": 0, "top": None, "calm": True}
    for t in tokens.values():
        job = _la_job(did, t["token"], t.get("env", "production"), {"timestamp": int(now), "event": "end", "content-state": content, "dismissal-date": int(now)}, 5, now, "activity-end")
        if force:
            job["check"] = None  # a removed device's activity is told to end, once
        apns.enqueue(job)


def _activity(rows, counts, now, prime):
    sig = _sig(rows, counts)
    calm = counts["needs"] == 0 and counts["working"] == 0
    for did, d in _devices():
        prefs = {**DEFAULT_PREFS, **(d.get("prefs") or {})}
        a = d.get("activity") or {}
        st = _la.setdefault(did, {"ended": True})
        if not prefs.get("activity"):
            if a.get("tokens"):
                _end_activity(did)
            continue
        tokens = {aid: t for aid, t in (a.get("tokens") or {}).items() if now - (t.get("at") or now) < LA_LIFE}
        if a.get("tokens") and not tokens:  # iOS ended it at 8 hours: forget it, and start a new one if sessions still run
            with _lock:
                a["tokens"] = {}
                _save()
            st["ended"] = True
        if calm:
            # It stays up saying so for LA_STALE and only then ends, gone at once. Ended straight away and left to linger, the
            # next ask started a second activity: iOS stacks the two, and the first tap on Allow only spread the stack.
            if not tokens:
                if not st.get("ended"):
                    _end_activity(did)
                continue
            if not st.get("calm_at"):
                quiet = activity_content(rows, counts, with_text=False)
                for t in tokens.values():
                    apns.enqueue(_la_job(did, t["token"], t.get("env", "production"), {"timestamp": int(now), "event": "update", "content-state": quiet, "stale-date": int(now + LA_STALE + 60)}, 5, now))
                st.update(calm_at=now, sig=sig, at=now, ended=False, needs=0)
            if now - st["calm_at"] >= LA_STALE:
                _end_activity(did)
            else:
                _dues[f"la-{did}"] = st["calm_at"] + LA_STALE
            continue
        st["calm_at"] = None
        content = activity_content(rows, counts, with_text=prefs.get("activity_text") is not False)
        newer = sig[0] > (st.get("needs") or 0) or (sig[3] in NEEDS_KINDS and (st.get("sig") or [None] * 5)[2:] != sig[2:])
        if tokens:
            if st.get("sig") == sig:
                if now - (st.get("at") or 0) < LA_REFRESH:
                    _dues[f"la-{did}"] = (st.get("at") or now) + LA_REFRESH
                    continue
                newer = False  # nothing changed: the same state again, with a new stale date, at the low priority
            priority = 10 if newer else 5
            if priority == 5 and st.get("sig") != sig and now - (st.get("at") or 0) < LA_GAP:
                _dues[f"la-{did}"] = st["at"] + LA_GAP
                continue
            for t in tokens.values():
                apns.enqueue(_la_job(did, t["token"], t.get("env", "production"), {"timestamp": int(now), "event": "update", "content-state": content, "stale-date": int(now + LA_STALE)}, priority, now))
            st.update(sig=sig, at=now, ended=False, needs=sig[0])
            _dues[f"la-{did}"] = now + LA_REFRESH
        elif a.get("start_token") and st.get("ended", True) and not app_open(did) and not prime:
            top = content.get("top") or {}
            project = top.get("project") or "Context Hub"
            alert = {"title": project, "body": "A session needs you" if counts["needs"] else "A session is working"}
            aps = {"timestamp": int(now), "event": "start", "content-state": content, "attributes-type": "HubActivityAttributes",
                   "attributes": {"hub": _hub_name()}, "alert": alert, "stale-date": int(now + LA_STALE)}
            apns.enqueue(_la_job(did, a["start_token"], a.get("env", "production"), aps, 10, now, "activity-start"))
            st.update(sig=sig, at=now, ended=False, needs=sig[0])


def _hub_name() -> str:
    try:
        import hub_app
        return hub_app._mac_name()
    except Exception:
        return "Mac"


def due_in():
    """Seconds until a held notice or a held Live Activity update is due (the loop looks again then), or None."""
    with _lock:
        if not _dues:
            return None
        return min(_dues.values()) - clock()


# ── what the phone fetches ──
def notice(did, ref) -> dict:
    """GET push/notice/<ref>: the text of a notice, for the device it was sent to, within the hour."""
    with _lock:
        held = _refs.get(ref)
        state = _last["state"] or {}
    if not held or held["device"] != did or clock() - held["at"] > REF_LIFE:
        return None
    rows = [r for r in state.get("sessions") or [] if isinstance(r, dict)]
    row = next((r for r in rows if r.get("id") == held["sid"]), None) if held["sid"] else None
    kind, until = held["kind"], int(held["at"] + REF_LIFE)
    base_out = {"kind": kind, "sid": held["sid"], "project": held["project"], "until": until}
    if kind == "catcher":
        c = state.get("catcher") or {}
        n = int(c.get("waiting") or 0)
        return {"current": n > 0, **base_out, "title": "Dream Catcher", "body": f"{n} wait{'s' if n == 1 else ''} for you"} if n else {"current": False, **base_out}
    if kind == "pr":
        return {"current": row is not None, **base_out, "title": held["project"], "body": "A pull request waits for you"}
    if row is None:
        return {"current": False, **base_out}
    if kind in NEEDS_KINDS:
        current = row.get("state") == "needs" and kind_of(row) == kind and (not held["sign"] or str((row.get("ask") or {}).get("sign") or "") == held["sign"])
    elif kind == "error":
        current = row.get("state") == "error"
    else:
        current = row.get("state") not in ("closed",)
    if not current:
        return {"current": False, **base_out}
    session = str(row.get("title") or "")
    for lead in (f"{held['project']} · ", f"{held['project']} ·"):
        if session.startswith(lead):
            session = session[len(lead):].strip()
            break
    session = session[:80]
    out ={"current": True, **base_out, "session": session, "title": f"{held['project']} · {session}" if session else held["project"]}
    danger = str((row.get("ask") or {}).get("danger") or "")
    if kind == "permission" and danger:  # Skip permissions' safety net (hub_handover.py): said as such, answered only in the chat
        out["title"], out["body"], out["danger"] = "Claude is waiting: can't be undone", danger[:300], True
    elif kind == "permission":
        out["body"] = _line(row, "permission")[:300]
    elif kind == "plan":
        out["body"] = "Claude's plan is ready"
    elif kind == "error":
        out["body"] = str(row.get("error") or "Stopped with an error")[:300]
    elif kind == "finished":
        out["body"] = str(row.get("said") or "Finished")[:300]
    else:
        out["body"] = str(row.get("asking") or "Claude asks you something")[:300]
    import hub_status
    if held["answerable"]:
        try:
            seen = hub_status.peek(row["id"], rows)
        except Exception:
            seen = {}
        d = seen.get("dialog") or {}
        options = [{"n": o["n"], "label": str(o.get("label") or "")[:80]} for o in d.get("options") or [] if isinstance(o.get("n"), int) and not o.get("text") and not o.get("apart")][:4]
        if d.get("kind") == "question" and options:
            out.update(options=options, sign=d.get("sign", ""), body=str(d.get("question") or out["body"])[:300])
    if kind in NEEDS_KINDS:
        out.update({k: v for k, v in answer_fields(row, kind, 80, 4).items() if k not in out or k != "options"})
    out.setdefault("sign", held["sign"])
    return out


SHOW, SHOW_LINES = 200, 5  # the most the Live Activity shows of what a permission asks


def answer_fields(row, kind, width, most) -> dict:
    """How the ask on a needs row can be answered outside the app (api.md §8.4, §8.5), from the dialog on its screen
    whose sign the row carries, nothing when they differ: `sign`; `options` [{n, label ≤ width}], the choices that take
    no words (at most `most`; for a permission every one, for the app to pick Yes and No from); `words`, the n of the one
    that takes words; `multi` (ticks); `count` (questions at once, when more than one); `held` (a destructive action the
    hub holds: only the app answers it); for a permission `what` (command, edit, fetch, other) and `run`, the whole
    command when it is one line; else `show`, the whole of what it asks when it fits (a command of several lines, an
    edit's path, an address, a search), or `head`, its first line, and `lines`, how many; `whole` (the hub saw all of it),
    an edit's `added` and `removed` lines, and `risk` (why a yes belongs in the app). A reply that asks, with no dialog, is
    `{"words": 0}`: a reply in words."""
    import hub_status
    ask = row.get("ask") or {}
    sign = str(ask.get("sign") or "")
    held = bool(ask.get("held") or row.get("held"))
    if kind == "question" and not sign and row.get("asks", True):
        return {"words": 0, **({"held": True} if held else {})}
    g = hub_status.glance_of(row["id"])
    if not g or not sign or g.get("sign") != sign:
        return {"held": True} if held else {}
    return dialog_fields(g, kind, held, width, most)


def dialog_fields(g, kind, held, width, most) -> dict:
    """answer_fields for one dialog (hub_status.glance_dialog's), also what a permission's peek carries as `glance`."""
    out = {"sign": g.get("sign") or ""}
    options = g.get("options") or []
    if kind == "permission":
        # Yes and No first: with four options the "No" was the one cut off, and the phone had no Deny
        plain = sorted((o for o in options if o.get("text") != "type"), key=lambda o: o["label"] not in ("Yes", "No"))[:most]
        out["options"] = [{"n": o["n"], "label": o["label"][:width]} for o in sorted(plain, key=lambda o: o["n"])]
    else:
        out["options"] = [{"n": o["n"], "label": o["label"][:width]} for o in options if not o.get("text")][:most]
    words = next((o["n"] for o in options if o.get("text") == "type"), None)
    if words is not None:
        out["words"] = words
    if g.get("multi"):
        out["multi"] = True
    if g.get("steps", 0) > 1:
        out["count"] = g["steps"]
    if g.get("kind") == "review":
        out["review"] = True
    if held:
        out["held"] = True
    if kind == "permission":
        out["what"] = g.get("what") or "other"
        notice = width >= 80
        if g.get("run") and len(g["run"]) <= (300 if notice else 150):  # whole, or not at all: a cut command is never allowed
            out["run"] = g["run"]
        elif g.get("whole") and g.get("show") and len(g["show"]) <= (300 if notice else SHOW) and g.get("lines", 1) <= SHOW_LINES:
            out["show"] = g["show"]
        elif g.get("head"):  # its first line and how many it has: read in the app
            out["head"], out["lines"] = g["head"][:80], g.get("lines") or 1
        if "whole" in g:
            out["whole"] = bool(g["whole"])
        for key in ("added", "removed"):
            if key in g:
                out[key] = g[key]
        if g.get("risk"):
            out["risk"] = g["risk"][:120]
    return out


# ── routes: push/* through /api/app/v1 (the app's own device), and /api/push for the web's Settings ──
def view() -> dict:
    """GET /api/push: whether push is set up, and each registered phone with its switches."""
    import hub_access
    names = {}
    try:
        for d in hub_access.app_devices():
            names[d["id"]] = d["name"]
    except Exception:
        pass
    with _lock:
        devices = [{"id": did, "name": names[did], "prefs": prefs_of(did), "registered_at": d.get("registered_at"), "last_sent": d.get("last_sent"),
                    "last_error": {**d["last_error"], "words": apns.words(d["last_error"].get("status") or 0, d["last_error"].get("reason") or "")} if isinstance(d.get("last_error"), dict) else None,
                    "notices": bool((d.get("apns") or {}).get("token"))}
                   for did, d in _load()["devices"].items() if did in names and did not in _suppressed]
    out = {"ready": apns.ready(), "devices": sorted(devices, key=lambda x: x["name"].lower())}
    if not out["ready"]:
        out["problem"] = apns.problem()
    return out


def test(did) -> dict:
    """One passive notice "Context Hub · Notices work." now, with Apple's answer in words."""
    if not apns.ready():
        return {"error": apns.problem()}
    with _lock:
        d = _entry(did)
    tok = (d or {}).get("apns") or {}
    if not tok.get("token") or not may_send(did):
        return {"error": "That iPhone hasn't registered for notices yet. Open the app on it and allow notices."}
    now = clock()
    status, reason = apns.deliver({"device": did, "kind": "test", "sid": None, "token": tok["token"], "env": tok.get("env", "production"), "push_type": "alert",
                                   "priority": 5, "expiry": now + 3600, "collapse": "test",
                                   "payload": {"aps": {"alert": {"title": "Context Hub", "body": "Notices work."}, "interruption-level": "passive"}, "ch": {"v": 1, "kind": "test"}}})
    return {"ok": True} if status == 200 else {"error": apns.words(status, reason)}


def route(method, rest, query, body, caller):
    caller = caller or {}
    app_did = ((caller.get("device") or {}).get("id")) if caller.get("kind") == "app" else None
    if method == "GET" and not rest:
        return view()
    if len(rest) == 3 and rest[0] == "devices" and rest[2] == "prefs" and method == "PUT":
        return set_prefs(rest[1], body)
    if rest == ["test"] and method == "POST":
        did = app_did or body.get("device")
        if not isinstance(did, str) or not did:
            raise base.Malformed("Say which iPhone.")
        return test(did)
    if not app_did:
        return None  # what follows is the app's own, for its own device
    if rest == ["register"]:
        return register(app_did, body) if method == "POST" else unregister(app_did) if method == "DELETE" else None
    if rest == ["prefs"]:
        return {"prefs": prefs_of(app_did)} if method == "GET" else set_prefs(app_did, body) if method == "PUT" else None
    if rest == ["activity"] and method == "POST":
        return set_activity_start(app_did, body)
    if len(rest) == 2 and rest[0] == "activity" and method in ("POST", "DELETE"):
        return set_activity(app_did, rest[1], body, gone=method == "DELETE")
    if len(rest) == 2 and rest[0] == "notice" and method == "GET":
        got = notice(app_did, rest[1])
        if got is None:
            raise base.Refused("That notice isn't there any more.", gone=True)
        return got
    return None


def start():
    """Called once from hub_push.start: the hooks on the sender and on removals."""
    import hub_access
    if _removed not in hub_access.on_removed:
        hub_access.on_removed.append(_removed)
    if drop_token not in apns.on_dead:
        apns.on_dead.append(drop_token)
    if _record not in apns.sent_hooks:
        apns.sent_hooks.append(_record)


def reset_for_tests():
    global _reg
    with _lock:
        _reg = None
        for t in _timers.values():
            t.cancel()
        _timers.clear()
        _suppressed.clear(), _mem.clear(), _refs.clear(), _la.clear(), _dues.clear()
        _other.update(catcher=None, prs={})
        _last.update(at=0.0, state=None, had=False)
