#!/usr/bin/env python3
"""Offline checks of what a chat shows besides its words: every way a picture, video, recording or PDF reaches a
conversation lands in `media` on the turn where it was shared, and nothing the hub never serves does.

No Claude session and no server: a made-up session (its record in the instance's state folder, its files in a
temporary folder in the Claude scratch space) and a transcript written line by line in Claude Code's own shapes.
Run: /usr/bin/python3 tests/media_check.py (with the six HUB_* variables of a second instance, as for the other tests)
"""
import base64, json, os, shutil, struct, subprocess, sys, tempfile, time, zlib
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hub_data as hub
import hub_preview as preview

fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{extra}]"), flush=True)
    fails += 0 if ok else 1
    return bool(ok)


def png(w, h):
    raw = b"".join(b"\x00" + bytes([200, 80, 40]) * w for _ in range(h))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


PDF = (b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
       b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 400]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
       b"4 0 obj<</Length 44>>stream\nBT /F1 24 Tf 50 300 Td (Hello PDF) Tj ET\nendstream endobj\n"
       b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")
# Three pages whose page tree is only inside a compressed object stream, as PDF 1.5 writers keep it.
_tree = b"2 0 <</Type /Pages /Kids [3 0 R 4 0 R 5 0 R] /Count 3>>"
PDF3 = (b"%PDF-1.5\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n6 0 obj<</Type /ObjStm /N 1 /First 4 /Filter /FlateDecode /Length " + str(len(zlib.compress(_tree))).encode()
        + b">>stream\n" + zlib.compress(_tree) + b"\nendstream endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")


def jpeg_far(w, h):
    """A JPEG whose size is said after 80 KB of other segments, past what the record reads first."""
    app = lambda n: b"\xff\xe1" + struct.pack(">H", n + 2) + b"\x00" * n
    return b"\xff\xd8" + app(40000) + app(40000) + b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00" + b"\xff\xd9"


now = datetime.now(timezone.utc)
stamp = lambda seconds_ago=0: datetime.fromtimestamp(now.timestamp() - seconds_ago, timezone.utc).isoformat().replace("+00:00", "Z")
b64 = lambda data: base64.b64encode(data).decode()
image_block = lambda w, h: {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64(png(w, h))}}

folder = Path(tempfile.mkdtemp(prefix="media-check.", dir=f"/private/tmp/claude-{os.getuid()}"))
outside = Path(tempfile.mkdtemp(prefix="media-check-outside.", dir="/private/tmp"))
sid = os.urandom(4).hex()
hub.still_running = lambda _folder: []  # the record asks what still runs in the folder; nothing does here
try:
    (folder / "shot.png").write_bytes(png(40, 30))
    (folder / "My Shot 1.png").write_bytes(png(30, 60))
    (folder / "bare.png").write_bytes(png(10, 10))
    (folder / "sent.png").write_bytes(png(12, 12))
    (folder / "sub.png").write_bytes(png(14, 14))
    (folder / "made.png").write_bytes(png(16, 16))
    (folder / "old.png").write_bytes(png(16, 16))
    os.utime(folder / "old.png", (now.timestamp() - 86400, now.timestamp() - 86400))
    (folder / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    (folder / "voice.wav").write_bytes(b"RIFF\x24\x00\x00\x00WAVE")
    (folder / "doc.pdf").write_bytes(PDF)
    (folder / "three.pdf").write_bytes(PDF3)
    shutil.copy(Path(__file__).resolve().parent / "screens" / "clip.mov", folder / "clip.mov")
    (folder / "notes.md").write_text("# notes\n")
    (folder / ".git").mkdir()
    (folder / ".git" / "secret.png").write_bytes(png(8, 8))
    (outside / "far.png").write_bytes(png(20, 20))

    meta = {"id": sid, "project": "hub-test-media", "repo": str(folder), "folder": str(folder), "title": "Media check", "kind": "claude", "created": time.time()}
    hub.META.mkdir(parents=True, exist_ok=True)
    (hub.META / f"{sid}.json").write_text(json.dumps(meta))
    record = hub.RECORDS / sid
    (record / "transcript" / "subagents").mkdir(parents=True, exist_ok=True)

    def use(id_, name, given):
        return {"type": "tool_use", "id": id_, "name": name, "input": given}

    def result(id_, content, **extra):
        return {"type": "tool_result", "tool_use_id": id_, "content": content, **extra}

    lines = [
        # 0: you paste a picture with a few words
        {"type": "user", "timestamp": stamp(60), "message": {"role": "user", "content": [{"type": "text", "text": "look at this [Image #1]"}, image_block(64, 48)]}},
        # 1: a picture pasted alone
        {"type": "user", "timestamp": stamp(59), "message": {"role": "user", "content": [image_block(20, 10)]}},
        # 2-3: Claude reads a picture in the folder: the file is shown, its pixels in the result are not shown twice
        {"type": "assistant", "timestamp": stamp(58), "message": {"role": "assistant", "content": [use("r1", "Read", {"file_path": str(folder / "shot.png")})]}},
        {"type": "user", "timestamp": stamp(58), "message": {"role": "user", "content": [result("r1", [image_block(40, 30)])]}},
        # 4: and a PDF
        {"type": "assistant", "timestamp": stamp(57), "message": {"role": "assistant", "content": [use("r2", "Read", {"file_path": str(folder / "doc.pdf")})]}},
        # 5-6: a screenshot an MCP tool returns
        {"type": "assistant", "timestamp": stamp(56), "message": {"role": "assistant", "content": [use("s1", "mcp__claude-in-chrome__computer", {"action": "screenshot"})]}},
        {"type": "user", "timestamp": stamp(56), "message": {"role": "user", "content": [result("s1", [{"type": "text", "text": "ok"}, image_block(80, 50)])]}},
        # 7-8: a Read of a picture outside the session's folders: its pixels are shown, under the file's name
        {"type": "assistant", "timestamp": stamp(55), "message": {"role": "assistant", "content": [use("r3", "Read", {"file_path": str(outside / "far.png")})]}},
        {"type": "user", "timestamp": stamp(55), "message": {"role": "user", "content": [result("r3", [image_block(20, 20)])]}},
        # 9: SendUserFile
        {"type": "assistant", "timestamp": stamp(54), "message": {"role": "assistant", "content": [use("u1", "SendUserFile", {"files": [str(folder / "sent.png"), str(folder / ".git" / "secret.png")], "caption": "here"})]}},
        # 10: a command that makes a picture from an older one
        {"type": "assistant", "timestamp": stamp(30), "message": {"role": "assistant", "content": [use("b1", "Bash", {"command": f"sips -s format png old.png --out {folder / 'made.png'}"})]}},
        # 11-12: a subagent, whose own steps are in its file beside the transcript
        {"type": "assistant", "timestamp": stamp(20), "message": {"role": "assistant", "content": [use("a1", "Agent", {"description": "draw", "prompt": "draw"})]}},
        {"type": "user", "timestamp": stamp(10), "toolUseResult": {"agentId": "abc123def", "status": "completed"}, "message": {"role": "user", "content": [result("a1", [{"type": "text", "text": "drew it"}])]}},
        # 13: Claude's reply names files every way it does
        {"type": "assistant", "timestamp": stamp(5), "message": {"role": "assistant", "content": [{"type": "text", "text":
            "Done. The tall one is `My Shot 1.png`, the clip is clip.mp4 and the recording ./voice.wav.\n"
            f"![chart](bare.png) and again as file://{folder}/My%20Shot%201.png. Not this: .git/secret.png nor {outside}/far.png.\n"
            "Also https://example.com/x.png and https://example.com/page."}]}},
        # 14: a picture you sent through the hub's paperclip goes in as its path under uploads/
        {"type": "user", "timestamp": stamp(3), "message": {"role": "user", "content": f"and this one {hub.UPLOADS / sid / 'ab12-photo.png'}"}},
        # 15: a sidechain line in the main file is never a turn
        {"type": "assistant", "isSidechain": True, "timestamp": stamp(4), "message": {"role": "assistant", "content": [{"type": "text", "text": "side: bare.png"}]}},
        # 16: a photo pasted whose pixel size is far into it; 17: Claude names a video, a PDF and a note
        {"type": "user", "timestamp": stamp(2), "message": {"role": "user", "content": [{"type": "text", "text": "a photo"}, {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64(jpeg_far(300, 200))}}]}},
        {"type": "assistant", "timestamp": stamp(1), "message": {"role": "assistant", "content": [{"type": "text", "text": "The clip is clip.mov, the paper three.pdf."}]}},
    ]
    (hub.UPLOADS / sid).mkdir(parents=True, exist_ok=True)
    (hub.UPLOADS / sid / "ab12-photo.png").write_bytes(png(50, 25))
    (record / "transcript.jsonl").write_text("\n".join(json.dumps(line) for line in lines) + "\n")
    sub = record / "transcript" / "subagents"
    (sub / "agent-abc123def.meta.json").write_text(json.dumps({"toolUseId": "a1"}))
    (sub / "agent-abc123def.jsonl").write_text("\n".join(json.dumps(line) for line in [
        {"type": "user", "isSidechain": True, "message": {"role": "user", "content": "draw something and save it as clip.mp4"}},
        {"type": "assistant", "isSidechain": True, "timestamp": stamp(15), "message": {"role": "assistant", "content": [use("w1", "Write", {"file_path": str(folder / "sub.png"), "content": "x"})]}},
        {"type": "assistant", "isSidechain": True, "timestamp": stamp(14), "message": {"role": "assistant", "content": [use("s2", "mcp__computer-use__screenshot", {})]}},
        {"type": "user", "isSidechain": True, "timestamp": stamp(14), "message": {"role": "user", "content": [result("s2", [image_block(33, 22)])]}},
    ]) + "\n")

    rec = hub.session_record(sid)
    items = rec["items"]
    by_text = lambda word: next((i for i in items if word in i.get("text", "")), None)
    media_of = lambda item: (item or {}).get("media", [])
    names = lambda item: sorted(m.get("name") or m.get("url") for m in media_of(item))

    first = items[0]
    check("a pasted picture shows inside what you said, with its pixel size and its size in bytes", first["kind"] == "you" and media_of(first) == [{"kind": "image", "blob": "0.1", "name": "Pasted image", "w": 64, "h": 48, "size": len(png(64, 48))}], first)
    check("the [Image #1] mark leaves the words when the picture is shown", first["text"] == "look at this", first["text"])
    check("a picture pasted alone is a turn of yours holding it", items[1]["kind"] == "you" and items[1]["text"] == "" and media_of(items[1])[0]["blob"] == "1.0", items[1])
    steps = [i for i in items if i["kind"] == "tools"]
    check("the steps are one run, before the reply", len(steps) == 1 and items.index(steps[0]) == 2, [i["kind"] for i in items])
    run = steps[0]
    got = {m.get("name"): m for m in media_of(run)}
    check("a Read picture is shown as its file, with its pixel size", got.get("shot.png", {}).get("path") == str(folder / "shot.png") and got["shot.png"].get("w") == 40, got.get("shot.png"))
    check("its pixels in the tool result are not shown a second time", not any(m.get("blob", "").startswith("3.") for m in media_of(run)), names(run))
    check("a Read PDF is shown", got.get("doc.pdf", {}).get("kind") == "pdf", names(run))
    check("a screenshot an MCP tool returned is shown, with its pixel size", any(m.get("blob") == "6.0.1" and m.get("name") == "Screenshot" and m.get("w") == 80 for m in media_of(run)), names(run))
    check("a Read picture outside the session's folders shows its pixels under its name, never its path", got.get("far.png", {}).get("blob") == "8.0.0" and "path" not in got["far.png"], got.get("far.png"))
    check("a file sent with SendUserFile is shown", got.get("sent.png", {}).get("path") == str(folder / "sent.png"), names(run))
    check("a file a command made is shown; one it only read is not", "made.png" in got and "old.png" not in got, names(run))
    check("what a subagent wrote is shown under the step that started it", "sub.png" in got, names(run))
    check("a screenshot a subagent's tool returned is shown, by its subagent blob", any(m.get("blob") == "abc123def:3.0.0" and m.get("w") == 33 for m in media_of(run)), [m.get("blob") for m in media_of(run)])
    check("a subagent's prompt naming a file doesn't show it", "clip.mp4" not in got, names(run))
    reply = by_text("Done.")
    shown = {m.get("name") or m.get("url"): m for m in media_of(reply)}
    check("a path with spaces in `code` is found", shown.get("My Shot 1.png", {}).get("w") == 30, list(shown))
    check("a bare file name in the session's folder is found", "clip.mp4" in shown and shown["clip.mp4"]["kind"] == "video", list(shown))
    check("a relative ./ path is found", shown.get("voice.wav", {}).get("kind") == "audio", list(shown))
    check("a markdown picture's target is found", "bare.png" in shown, list(shown))
    check("a file:// address with %20 is the same file, shown once", sum(1 for m in media_of(reply) if m.get("name") == "My Shot 1.png") == 1, names(reply))
    check("nothing in a folder never served is shown, however it's named", not any(".git" in (m.get("path") or "") for i in items for m in media_of(i)), [m for i in items for m in media_of(i) if ".git" in (m.get("path") or "")])
    check("a file outside the session's folders is never shown by path", not any(str(outside) in (m.get("path") or "") for i in items for m in media_of(i)))
    check("links in the reply are links", "https://example.com/x.png" in shown and "https://example.com/page" in shown, list(shown))
    check("a sidechain line in the main transcript is not a turn", by_text("side:") is None)
    upload = by_text("and this one")
    check("a picture you sent through the hub shows under its own name, with its size", media_of(upload) and media_of(upload)[0]["name"] == "photo.png" and media_of(upload)[0]["w"] == 50, media_of(upload))

    # sizes, in the record and in what a card asks for
    every = [m for i in items for m in media_of(i)]
    check("every file in the record has its size in bytes, the file's own", all(m.get("size") == os.path.getsize(m["path"]) for m in every if m.get("path")) and any(m.get("path") for m in every), [(m.get("name"), m.get("size")) for m in every if m.get("path")])
    check("every pasted picture and screenshot has its size in bytes, the decoded picture's", all(m.get("size") == len(hub.blob_of(sid, m["blob"])[0]) for m in every if m.get("blob")) and any(m.get("blob") for m in every), [(m.get("blob"), m.get("size")) for m in every if m.get("blob")])
    photo = by_text("a photo")
    check("a pasted photo whose pixel size is far into it still has its pixel size", media_of(photo) and media_of(photo)[0].get("w") == 300 and media_of(photo)[0].get("h") == 200, media_of(photo))
    told = {m.get("name"): m for m in media_of(by_text("The clip is"))}
    check("a video and a PDF Claude names are shown with their sizes", told.get("clip.mov", {}).get("kind") == "video" and told["clip.mov"].get("size") == os.path.getsize(folder / "clip.mov") and told.get("three.pdf", {}).get("kind") == "pdf", told)
    info = preview.file_info(sid, str(folder / "clip.mov"))
    check("a video's card says its length, its picture size and that it has a poster", info.get("duration") == 2.0 and (info.get("width"), info.get("height")) == (64, 48) and info.get("poster") is True and info.get("size") == os.path.getsize(folder / "clip.mov"), info)
    bogus = preview.file_info(sid, str(folder / "clip.mp4"))
    check("a file named as a video that isn't one has no length and no poster", "duration" not in bogus and bogus.get("poster") is False, bogus)
    check("a PDF's card says its pages, also when its page tree is compressed", preview.file_info(sid, str(folder / "doc.pdf")).get("pages") == 1 and preview.file_info(sid, str(folder / "three.pdf")).get("pages") == 3,
          (preview.file_info(sid, str(folder / "doc.pdf")).get("pages"), preview.file_info(sid, str(folder / "three.pdf")).get("pages")))
    check("a recording that isn't a whole file says no length, and a picture no poster", "duration" not in preview.file_info(sid, str(folder / "voice.wav")) and "poster" not in preview.file_info(sid, str(folder / "shot.png")))
    posters = {}
    for px in ("320", "640", "960"):
        took = time.time()
        data, mime = preview.thumbnail(sid, str(folder / "clip.mov"), "", px)
        posters[px] = (mime, data[:2], hub.pixel_size(data), round(time.time() - took, 2))
    check("a video's poster comes back as a JPEG at each size", all(p[0] == "image/jpeg" and p[1] == b"\xff\xd8" and p[2] == (64, 48) for p in posters.values()), posters)
    kept = sorted(p.name for p in (preview.CACHE / "thumbs").glob("*.jpeg"))
    took = time.time()
    again = preview.thumbnail(sid, str(folder / "clip.mov"), "", "640")
    check("…kept once made: asked again, it is read from the cache", again[1] == "image/jpeg" and time.time() - took < 0.05 and sorted(p.name for p in (preview.CACHE / "thumbs").glob("*.jpeg")) == kept, (time.time() - took, len(kept)))
    try:
        preview.thumbnail(sid, str(folder / "notes.md"), "", "320")
        check("a file that isn't a picture, PDF or video gets no poster, in the same words as before", False)
    except hub.Refused as refused:
        check("a file that isn't a picture, PDF or video gets no poster, in the same words as before", str(refused) == "That file isn't an image.", str(refused))
    took = time.time()
    try:
        preview.thumbnail(sid, str(folder / "clip.mp4"), "", "320")
        check("a video that isn't one is refused at once, never handed to Quick Look", False)
    except hub.Refused as refused:
        check("a video that isn't one is refused at once, never handed to Quick Look", str(refused) == "That video has no frame to show." and time.time() - took < 1, (str(refused), time.time() - took))

    # the record is read once per change, and a subagent's file changing is a change
    again = hub.session_record(sid)
    check("asking again gives the same turns", again["items"] == items)
    time.sleep(0.01)
    with open(sub / "agent-abc123def.jsonl", "a") as f:
        f.write(json.dumps({"type": "assistant", "isSidechain": True, "timestamp": stamp(1), "message": {"role": "assistant", "content": [{"type": "text", "text": "Saved later.png too, and bare.png."}]}}) + "\n")
    (folder / "later.png").write_bytes(png(9, 9))
    later = hub.session_record(sid)
    check("a subagent's new file shows without the main transcript changing", "later.png" in names(next(i for i in later["items"] if i["kind"] == "tools")), names(next(i for i in later["items"] if i["kind"] == "tools")))

    check("a file Claude's reply names isn't shown again under the steps of that exchange", "bare.png" not in names(next(i for i in later["items"] if i["kind"] == "tools")) and any(m.get("name") == "bare.png" for i in later["items"] if i["kind"] == "claude" for m in media_of(i)), names(next(i for i in later["items"] if i["kind"] == "tools")))

    # serving: what the chat asks for is served, and only that
    data, mime = hub.blob_of(sid, "abc123def:3.0.0")
    check("a subagent's screenshot is served", mime == "image/png" and data.startswith(b"\x89PNG"))
    data, mime = preview.thumbnail(sid, str(folder / "doc.pdf"), "", "320")
    check("a PDF's first page is drawn as a picture", mime == "image/png" and data.startswith(b"\x89PNG") and hub.pixel_size(data)[1] > hub.pixel_size(data)[0], (mime, hub.pixel_size(data) if data.startswith(b"\x89PNG") else data[:8]))
    # the phone's small copies (`&as=heic`): a screenshot's PNG as a HEIC, a fraction of it; everyone else's stay as they were
    big = folder / "big.png"
    rows = b"".join(b"\x00" + os.urandom(480) for _ in range(120))  # 160 x 120 of noise, drawn up: as heavy as a real screenshot
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    (folder / "noise.png").write_bytes(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 160, 120, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b""))
    made = subprocess.run(["/usr/bin/sips", "-z", "1200", "1600", str(folder / "noise.png"), "--out", str(big)], capture_output=True)
    if check("a screenshot to shrink was made", made.returncode == 0 and big.exists(), made.stderr[-200:]):
        old, old_mime = preview.thumbnail(sid, str(big), "", "960")
        new, new_mime = preview.thumbnail(sid, str(big), "", "960", "heic")
        check("asked as HEIC, a PNG's small copy is one, and lighter", new_mime == "image/heic" and new[4:8] == b"ftyp" and len(new) < len(old), (new_mime, len(new), len(old)))
        check("asked the old way, it is the PNG it always was", old_mime == "image/png" and old.startswith(b"\x89PNG"), old_mime)
        check("…and each is kept apart: asked again, each answers its own kind", preview.thumbnail(sid, str(big), "", "960", "heic") == (new, new_mime) and preview.thumbnail(sid, str(big), "", "960") == (old, old_mime))
        # a Mac whose sips can't write a HEIC: the PNG's small copy, never the whole picture
        real_run, wide = subprocess.run, folder / "wide.png"
        subprocess.run(["/usr/bin/sips", "-z", "3600", "4800", str(big), "--out", str(wide)], capture_output=True)  # past what goes whole
        def no_heic(args, **kw):
            if "heic" in args:
                raise subprocess.CalledProcessError(1, args)
            return real_run(args, **kw)
        subprocess.run = no_heic
        try:
            data, mime = preview.thumbnail(sid, str(wide), "", "640", "heic")
            check("where sips writes no HEIC, the PNG's small copy comes", mime == "image/png" and hub.pixel_size(data)[0] == 640, (mime, len(data)))
        finally:
            subprocess.run = real_run
    # a picture in the record itself: made once, then answered without reading the transcript again
    first = preview.thumbnail(sid, "", "abc123def:3.0.0", "640", "heic")
    whole, asked = hub.blob_of, []
    hub.blob_of = lambda *a: asked.append(a) or whole(*a)
    try:
        check("a picture in the record is read from the transcript once, then from the cache", preview.thumbnail(sid, "", "abc123def:3.0.0", "640", "heic") == first and not asked, asked)
        try:
            preview.thumbnail(sid, "", "abc123def:99.0.0", "640", "heic")
            check("a ref that names nothing is still refused", False)
        except hub.Refused:
            check("a ref that names nothing is still refused", True)
    finally:
        hub.blob_of = whole
    # /clear gives the session another transcript, where the same ref names another picture
    cleared, was = folder / "cleared.jsonl", hub.transcript_of
    cleared.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": [image_block(50, 20)]}}) + "\n")
    try:
        hub.transcript_of = lambda _sid: cleared
        one = preview.thumbnail(sid, "", "0.0", "640", "heic")
        cleared2 = folder / "cleared2.jsonl"
        cleared2.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": [image_block(20, 50)]}}) + "\n")
        hub.transcript_of = lambda _sid: cleared2
        two = preview.thumbnail(sid, "", "0.0", "640", "heic")
        check("another transcript's picture under the same ref is its own, not the one kept", hub.pixel_size(one[0]) == (50, 20) and hub.pixel_size(two[0]) == (20, 50), (hub.pixel_size(one[0]), hub.pixel_size(two[0])))
    finally:
        hub.transcript_of = was
    for px in ("960", "9999", "x"):
        data, mime = preview.thumbnail(sid, str(folder / "shot.png"), "", px)
        check(f"a thumbnail asked at {px!r} is served", mime.startswith("image/"), mime)
    for bad, why in ((str(folder / ".git" / "secret.png"), "never served"), (str(outside / "far.png"), "outside"), (str(folder / "clip.mp4"), "not a picture")):
        try:
            preview.thumbnail(sid, bad, "", "960")
            check(f"a thumbnail of a file {why} is refused", False)
        except hub.Refused:
            check(f"a thumbnail of a file {why} is refused", True)
    card = preview.link_card("https://example.com/media-check-%d.png" % os.getpid())
    check("a link to a picture is its own card, fetched later through the picture guards", card.get("kind") == "image" and len(card.get("image") or "") == 32 and card["title"].endswith(".png"), card)
    check("only addresses that name a PNG, JPEG, GIF or WebP are picture cards", not preview.PICTURE_LINK.search("/a.svg") and preview.PICTURE_LINK.search("/a.JPG"))
finally:
    shutil.rmtree(folder, ignore_errors=True)
    shutil.rmtree(outside, ignore_errors=True)
    shutil.rmtree(hub.RECORDS / sid, ignore_errors=True)
    shutil.rmtree(hub.UPLOADS / sid, ignore_errors=True)
    (hub.META / f"{sid}.json").unlink(missing_ok=True)
    for kept in (preview.CACHE / f"{preview._key('https://example.com/media-check-%d.png' % os.getpid())}.json",):
        kept.unlink(missing_ok=True)

print(f"\n{'All passed' if not fails else f'{fails} failed'}")
sys.exit(1 if fails else 0)
