#!/usr/bin/env python3
"""Offline checks of a chat's record read as its transcript grows (hub_data._RecordRead), its `delta` answer, and the
API's gzip.

A chat with agents at work changes every second or two. The record used to read the whole transcript and every
subagent's again on each change: 2.7 s for a 213 MB session with 42 subagents, 5.4 s for one with 78 (2026-12-20).
Now a transcript is read once and then only what was added, and a phone that sends `delta=1` gets only what changed.

No Claude session and no server: a made-up session (its record in the instance's state folder) and transcripts
written line by line in Claude Code's own shapes, some lines half-written, as Claude Code leaves them mid-write.
Run: /usr/bin/python3 tests/record_fast_check.py (with the six HUB_* variables of a second instance, as for the others)
"""
import asyncio, gzip, json, os, random, shutil, sys, tempfile, time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hub_base as base

if not any(name in os.environ for name in base.INSTANCE):
    raise SystemExit(f"These tests write sessions into the state folder, so they don't run against the installed hub. Set {', '.join(base.INSTANCE)} (see the README).")
import hub_data as hub

fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    fails += 0 if ok else 1


now = datetime.now(timezone.utc).timestamp()
stamp = lambda ago=0: datetime.fromtimestamp(now - ago, timezone.utc).isoformat().replace("+00:00", "Z")
use = lambda id_, name, given: {"type": "tool_use", "id": id_, "name": name, "input": given}
result = lambda id_, content, **extra: {"type": "tool_result", "tool_use_id": id_, "content": content, **extra}
said = lambda who, ago, *content, **extra: {"type": who, "timestamp": stamp(ago), **extra, "message": {"role": who, "content": list(content)}}
text = lambda words: {"type": "text", "text": words}

folder = Path(tempfile.mkdtemp(prefix="record-fast.", dir=f"/private/tmp/claude-{os.getuid()}"))
sid = os.urandom(4).hex()
hub.still_running = lambda _folder: []
record = hub.RECORDS / sid
transcript = record / "transcript.jsonl"
subs = record / "transcript" / "subagents"


def fresh():
    """The record as a hub that just started reads it: everything from the start."""
    hub._record_cache.clear()
    return hub.session_record(sid, "1500")["items"]


def script(rng, turns):
    """A session of `turns` prompts: Claude's words, runs of steps with parallel agents, files made, an odd character."""
    lines, n = [], 0
    for t in range(turns):
        lines.append(said("user", 900 - t, text(f"Prompt {t}: tidy the harbor-api module")))
        lines.append(said("user", 900 - t, text("a note \u2028 Claude Code keeps"), isMeta=True))  # splitlines makes it two lines
        for r in range(rng.randint(1, 4)):
            n += 1
            lines.append(said("assistant", 800 - t, text(f"Looking at part {r} of turn {t}.")))
            uses = [f"t{t}r{r}u{k}" for k in range(rng.randint(1, 5))]
            calls = []
            for k, u in enumerate(uses):
                if k == 0 and r % 2 == 0:
                    calls.append(use(u, "Task", {"description": f"agent {u}", "prompt": "look", "subagent_type": "general-purpose"}))
                elif k == 1:
                    calls.append(use(u, "Write", {"file_path": str(folder / f"{u}.png"), "content": "x"}))
                else:
                    calls.append(use(u, "Bash", {"command": f"ls {u}"}))
            lines.append(said("assistant", 790 - t, *calls))
            for k, u in enumerate(uses):
                extra = {"toolUseResult": {"agentId": f"a{u}"}} if calls[k]["name"] == "Task" else {}
                lines.append(said("user", 780 - t, result(u, "done", is_error=(k == 2 and r == 1)), **extra))
    return lines


try:
    meta = {"id": sid, "project": "hub-test-record-fast", "repo": str(folder), "folder": str(folder), "title": "Record fast", "kind": "claude", "created": time.time()}
    hub.META.mkdir(parents=True, exist_ok=True)
    (hub.META / f"{sid}.json").write_text(json.dumps(meta))
    subs.mkdir(parents=True, exist_ok=True)
    rng = random.Random(11)
    lines = script(rng, 12)
    data = "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines).encode()
    agent_ids = [u for line in lines for b in line["message"]["content"] if b.get("type") == "tool_use" and b.get("name") == "Task" for u in [b["id"]]]
    agent_lines = {u: [said("assistant", 100, text(f"Agent {u} wrote `{folder / (u + '-sub.png')}`")),
                       said("assistant", 99, use(f"{u}w", "Write", {"file_path": str(folder / f"{u}-sub.png"), "content": "x"})),
                       said("user", 98, result(f"{u}w", "ok"))] for u in agent_ids}
    for u in agent_ids:
        (subs / f"agent-a{u}.meta.json").write_text(json.dumps({"toolUseId": u}))

    # ── growing, as a working session grows: the same items as reading it all again, at every step ──
    transcript.write_bytes(b"")
    cuts = sorted(rng.sample(range(1, len(data)), 40)) + [len(data)]
    same, at, reader = 0, 0, None
    created = set()
    for i, cut in enumerate(cuts):
        with open(transcript, "ab") as f:
            f.write(data[at:cut])
        at = cut
        for u in agent_ids[: int(len(agent_ids) * cut / len(data)) + 1]:
            p = subs / f"agent-a{u}.jsonl"
            body = "".join(json.dumps(x) + "\n" for x in agent_lines[u])
            have = p.read_text() if p.exists() else ""
            if len(have) < len(body):
                p.write_text(body[: len(have) + max(1, len(body) // 3)])
        for line in lines:  # each file a Write made exists once its result is in
            for b in line["message"]["content"]:
                if b.get("type") == "tool_result" and json.dumps(line).encode() in data[:cut] and b["tool_use_id"] not in created:
                    created.add(b["tool_use_id"])
                    (folder / f"{b['tool_use_id']}.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 32)
        grown = hub.session_record(sid, "1500")["items"]
        reader = reader or hub._record_cache.get(sid)
        kept = hub._record_cache.get(sid)
        if grown == fresh():
            same += 1
        hub._record_cache[sid] = kept  # carry on growing the reader that read it bit by bit
    check("a transcript read as it grows gives the same items as reading it all again, at every step (half-written lines included)", same == len(cuts), f"{same} of {len(cuts)}")
    kept = hub._record_cache.get(sid)
    check("the transcript is read once: the reader stays the same while it grows", kept is reader and kept.offset == len(data), (kept is reader, getattr(kept, "offset", None), len(data)))
    ids = [i["id"] for i in hub.session_record(sid, "1500")["items"] if i["kind"] == "you"]
    split = [n for n, raw in enumerate(data.decode().splitlines()) if '"Prompt ' in raw]
    check("the line numbers in the ids are str.splitlines' (a line with U+2028 counts as two, as blob_of reads it)",
          [int(i.split(".")[0]) for i in ids] == split and split[1] - split[0] > 2, (ids[:3], split[:3]))
    before = dict(kept.subs)
    with open(transcript, "ab") as f:
        f.write((json.dumps(said("assistant", 1, text("One more line."))) + "\n").encode())
    hub.session_record(sid, "1500")
    check("a subagent's transcript isn't read again when only the session's grew", all(hub._record_cache[sid].subs[k] is v for k, v in before.items()) and before)

    # ── a phone's newest few: the subagents of earlier exchanges aren't read for them, and they are the same ──
    hub._record_cache.clear()
    window = hub.session_record(sid, "20")["items"]
    unread = len([p for p in subs.glob("agent-*.jsonl")]) - len(hub._record_cache[sid].subs)
    check("for the newest 20, the subagents of earlier exchanges aren't read", unread > 0, unread)
    check("and the newest 20 are the same as from a read of everything", window == fresh()[-20:])
    check("asked for more, they are read then", hub.session_record(sid, "1500")["items"] == fresh())

    # ── a file a Write makes after its step was read, before its result: shown once it exists ──
    made = folder / "late.png"
    with open(transcript, "ab") as f:
        f.write((json.dumps(said("user", 1, text("Make the late picture"))) + "\n").encode())
        f.write((json.dumps(said("assistant", 1, use("late1", "Write", {"file_path": str(made), "content": "x"}))) + "\n").encode())
    hub.session_record(sid, "1500")
    made.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 32)
    shown = lambda: [m.get("name") for m in hub.session_record(sid, "1500")["items"][-1].get("media", [])]
    check("a file a step makes after the step was read shows while the step runs", shown() == ["late.png"], shown())
    with open(transcript, "ab") as f:
        f.write((json.dumps(said("user", 0, result("late1", "ok"))) + "\n").encode())
    check("and stays once its result is in", shown() == ["late.png"], shown())

    # ── a transcript replaced or cut short is read again from the start ──
    transcript.write_bytes(data[: len(data) // 2] + b"x" * 10 + b"\n")
    cut = hub.session_record(sid, "1500")["items"]
    check("a transcript rewritten under what was read is read again", cut == fresh(), (len(cut), len(fresh())))
    transcript.write_bytes(data[: len(data) // 3])
    short = hub.session_record(sid, "1500")["items"]
    check("a shorter transcript is read again", short == fresh(), (len(short), len(fresh())))

    # ── delta: only what changed since the answer the phone has ──
    transcript.write_bytes(data[: len(data) // 2])
    hub._record_cache.clear()
    hub._record_windows.clear()
    phone = hub.session_record(sid, "20")
    check("a first ask answers the whole window, without delta", "delta" not in phone and len(phone["items"]) == 20, (list(phone), len(phone["items"])))
    agrees, deltas, at = 0, 0, len(data) // 2
    for cut in sorted(rng.sample(range(at, len(data)), 25)) + [len(data)]:
        with open(transcript, "ab") as f:
            f.write(data[at:cut])
        at = cut
        answer = hub.session_record(sid, "20", phone["sign"], "1")
        full = hub.session_record(sid, "20")["items"]
        if answer.get("same"):
            agrees += 1
            continue
        if answer.get("delta"):
            deltas += 1
            ids = [i["id"] for i in phone["items"]]
            merged = phone["items"][: ids.index(answer["after"]) + 1] + answer["items"]
            merged = merged[[i["id"] for i in merged].index(answer["first"]):]
            phone = {"items": merged, "sign": answer["sign"]}
        else:
            phone = {"items": answer["items"], "sign": answer["sign"]}
        agrees += phone["items"] == full
    check("the phone's items, merged from each delta, are always the hub's newest window", agrees == 26, f"{agrees} of 26")
    check("most answers while it grows are deltas", deltas >= 15, deltas)
    with open(transcript, "ab") as f:
        f.write((json.dumps(said("assistant", 0, text("Tail."))) + "\n").encode())
    small = hub.session_record(sid, "20", phone["sign"], "1")
    check("a delta of one new turn carries that turn alone", small.get("delta") and [i["text"] for i in small["items"]] == ["Tail."], small.get("items"))
    check("an answer the hub doesn't hold gets the whole window", "delta" not in hub.session_record(sid, "20", "0123456789abcdef", "1"))
    with open(transcript, "ab") as f:
        f.write((json.dumps(said("assistant", 0, text("Tail two."))) + "\n").encode())
    check("without delta=1, the whole window, as an older app expects", "delta" not in hub.session_record(sid, "20", small["sign"]))

    # ── the answer is its own: changing it changes nothing the hub keeps ──
    answer = hub.session_record(sid, "20")
    tools = next(i for i in reversed(answer["items"]) if i["kind"] == "tools")
    tools["steps"].append({"n": 999, "k": "m", "what": "tampered"})
    tools.setdefault("media", []).append({"kind": "link", "url": "https://example.com"})
    again = next(i for i in reversed(hub.session_record(sid, "20")["items"]) if i["kind"] == "tools")
    check("an answer shares no lists with the reader: changing it after it went changes nothing kept", "tampered" not in json.dumps(again) and "example.com" not in json.dumps(again), again)

    # ── other sessions: each its own lock, at most RECORD_READERS kept, idle ones and closed ones dropped ──
    import threading
    others = []
    for k in range(3):
        other = os.urandom(4).hex()
        others.append(other)
        (hub.META / f"{other}.json").write_text(json.dumps({**meta, "id": other, "title": f"Other {k}"}))
        (hub.RECORDS / other).mkdir(parents=True, exist_ok=True)
        (hub.RECORDS / other / "transcript.jsonl").write_text(json.dumps(said("user", 5, text(f"Hello {k}"))) + "\n")
    held = hub._record_cache[sid].lock
    held.acquire()  # as a first read of a 200 MB transcript holds it for seconds
    done = []
    worker = threading.Thread(target=lambda: done.append(hub.session_record(others[0], "20")))
    worker.start()
    worker.join(5)
    held.release()
    check("one session's long read doesn't hold up another session's chat", bool(done) and done[0]["items"][0]["text"] == "Hello 0", done)
    was = hub.RECORD_READERS
    hub.RECORD_READERS = 3
    try:
        for other in others:
            hub.session_record(other, "20")
        check("past RECORD_READERS, the least recently read session's reader goes", sid not in hub._record_cache and list(hub._record_cache) == others, list(hub._record_cache))
        check("and the answers kept for its deltas with it", sid not in hub._record_windows, list(hub._record_windows))
        hub._record_cache[others[0]].used -= hub.RECORD_IDLE + 1
        hub.session_record(others[1], "20")
        check("a reader unused for over 30 minutes goes", others[0] not in hub._record_cache, list(hub._record_cache))
        hub.dismiss_session(others[2])
        check("a session dismissed takes its reader and delta answers with it", others[2] not in hub._record_cache and others[2] not in hub._record_windows)
        check("a session read again after it was dropped is read from the start, the same", hub.session_record(sid, "1500")["items"] == fresh())
    finally:
        hub.RECORD_READERS = was
        for other in others:
            shutil.rmtree(hub.RECORDS / other, ignore_errors=True)
            (hub.META / f"{other}.json").unlink(missing_ok=True)

    # ── a message sent while Claude works ── Claude Code writes it as an attachment, never as a user entry
    ahead = lambda prompt, kind="human", mode="prompt", **extra: {"type": "attachment", "timestamp": stamp(1), "attachment": {
        "type": "queued_command", "prompt": prompt, "commandMode": mode, "origin": {"kind": kind}, **extra}}
    pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    before = len(fresh())
    with transcript.open("a") as f:
        for line in (said("assistant", 2, use("qa1", "Bash", {"command": "ls"})), said("user", 2, result("qa1", "done")),
                     ahead("Keep that screen light\n\n/tmp/uploads/gates.jpg"),
                     ahead("<task-notification>done</task-notification>", "task-notification", "task-notification"),
                     ahead("<agent-message>a report</agent-message>", "peer", isMeta=True), ahead("a report with no tag", "peer"),
                     ahead([text("Use this one [Image #1]"), {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": pixel}}]),
                     said("assistant", 1, text("Done, it is lighter."))):
            f.write(json.dumps(line) + "\n")
    grown, whole = hub.session_record(sid, "1500")["items"][before:], fresh()[before:]
    check("a message sent while Claude works is yours in the chat, once, where Claude took it", [i["text"] for i in whole if i["kind"] == "you"] ==
          ["Keep that screen light\n\n/tmp/uploads/gates.jpg", "Use this one"] and whole[-1]["kind"] == "claude", whole)
    check("read as it grows, the same", grown == whole, grown)
    blob = next((m["blob"] for i in whole for m in i.get("media", []) if m.get("blob")), "")
    check("a picture pasted into it opens", bool(blob) and bool(hub.blob_of(sid, blob)), blob)

    # ── gzip for an API answer to a caller that takes it ──
    import server

    class Writer:
        def __init__(self):
            self.out = b""

        def write(self, b):
            self.out += b

        async def drain(self):
            pass

    async def answer(headers):
        w = Writer()
        await server.respond(w, "200 OK", {"items": [{"text": "harbor " * 400}]}, headers=headers)
        head, _, body = w.out.partition(b"\r\n\r\n")
        return head.decode(), body

    head, body = asyncio.run(answer({"accept-encoding": "gzip, deflate"}))
    check("an API answer over 1 KB goes gzipped to a caller that takes gzip", "Content-Encoding: gzip" in head and json.loads(gzip.decompress(body))["items"][0]["text"].startswith("harbor"), head)
    check("its Content-Length is the packed size", f"Content-Length: {len(body)}\r\n" in head + "\r\n", head)
    head, body = asyncio.run(answer({}))
    check("and plain to one that doesn't", "Content-Encoding" not in head and json.loads(body)["items"], head)
finally:
    shutil.rmtree(folder, ignore_errors=True)
    shutil.rmtree(record, ignore_errors=True)
    (hub.META / f"{sid}.json").unlink(missing_ok=True)

print(f"\n{'All passed' if not fails else f'{fails} failed'}")
sys.exit(1 if fails else 0)
