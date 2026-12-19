#!/usr/bin/env python3
"""Offline checks of what a chat shows of Claude's questions: a question asked with AskUserQuestion is a turn of its own,
where it was asked, and carries its answers once they come back; and options read from the end of a reply are only
options when the reply ends on them with its question.

No Claude session and no server: a made-up session (its record in the instance's state folder) and a transcript
written line by line in Claude Code's own shapes.
Run: /usr/bin/python3 tests/chat_check.py (with the six HUB_* variables of a second instance, as for the other tests)
"""
import json, os, shutil, sys, tempfile, time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hub_data as hub
import hub_status as status

fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{extra}]"), flush=True)
    fails += 0 if ok else 1


# ── options at the end of a reply ──
offered = lambda text: [o["label"] for o in status.options_in(text)]
check("options after the question are read in order", offered("Which one?\n1. **Apple**\n2. Pear") == ["Apple", "Pear"])
check("options before a one-line question are read too", offered("1. Staging\n2. Production\n\nWhich should I deploy to?") == ["Staging", "Production"])
check("a numbered list that doesn't start at 1 isn't options", offered("Which?\n2. b\n3. c") == [])
check("steps to follow, with more said after them, aren't options (a session showed them as buttons, 2026-12-11)",
      offered("When the build is on your phone:\n\n1. Open a plug\n2. Pair it\n3. Repeat for the second plug.\n\nGoodnight will then turn them off.") == [])
check("a numbered list the reply ends on without a question isn't options", offered("Done. The steps were:\n1. Build\n2. Ship") == [])
check("a list followed by a statement that isn't a question isn't options", offered("Which do you want?\n1. A\n2. B\nI'd pick A.") == [])

# ── questions asked with AskUserQuestion ──
now = datetime.now(timezone.utc)
stamp = lambda seconds_ago=0: datetime.fromtimestamp(now.timestamp() - seconds_ago, timezone.utc).isoformat().replace("+00:00", "Z")
folder = Path(tempfile.mkdtemp(prefix="chat-check.", dir=f"/private/tmp/claude-{os.getuid()}"))
sid = os.urandom(4).hex()
hub.still_running = lambda _folder: []
COLOR = {"question": "Which colour?", "header": "Colour", "multiSelect": False, "options": [{"label": "Blue", "description": "Calm"}, {"label": "Green", "description": "Fresh"}]}
SCREENS = {"question": "Which screens?", "header": "Screens", "multiSelect": True, "options": [{"label": "Welcome"}, {"label": "Sign in"}, {"label": "Paywall"}]}
DEPLOY = {"question": "Ship it?", "header": "Deploy", "options": [{"label": "Yes"}, {"label": "No"}]}
use = lambda id_, name, given: {"type": "tool_use", "id": id_, "name": name, "input": given}
result = lambda id_, content, **extra: {"type": "tool_result", "tool_use_id": id_, "content": content, **extra}
said = lambda who, seconds_ago, *content, **extra: {"type": who, "timestamp": stamp(seconds_ago), **extra, "message": {"role": who, "content": list(content)}}
try:
    meta = {"id": sid, "project": "hub-test-chat", "repo": str(folder), "folder": str(folder), "title": "Chat check", "kind": "claude", "created": time.time()}
    hub.META.mkdir(parents=True, exist_ok=True)
    (hub.META / f"{sid}.json").write_text(json.dumps(meta))
    (hub.RECORDS / sid).mkdir(parents=True, exist_ok=True)
    lines = [
        said("user", 60, {"type": "text", "text": "Redo the onboarding"}),
        said("assistant", 59, use("b1", "Bash", {"command": "ls"})),
        said("user", 59, result("b1", "a b")),
        # answered, with Claude Code's own record of the answers
        said("assistant", 58, use("q1", "AskUserQuestion", {"questions": [COLOR, SCREENS]})),
        said("user", 50, result("q1", 'User has answered your questions: "Which colour?"="Blue", "Which screens?"="Welcome, Paywall". You can now continue.'),
             toolUseResult={"questions": [COLOR, SCREENS], "answers": {"Which colour?": "Blue", "Which screens?": "Welcome, Paywall"}}),
        said("assistant", 49, use("b2", "Bash", {"command": "make"})),
        said("user", 49, result("b2", "ok")),
        # answered, with only the words of the result to go on (an older Claude Code), one answer typed by the person
        said("assistant", 48, use("q2", "AskUserQuestion", {"questions": [DEPLOY]})),
        said("user", 40, result("q2", 'User has answered your questions: "Ship it?"="Only to staging, please". You can now continue.')),
        # waved off
        said("assistant", 39, use("q3", "AskUserQuestion", {"questions": [DEPLOY]})),
        said("user", 38, result("q3", "The user doesn't want to proceed with this tool use.", is_error=True)),
        said("assistant", 37, {"type": "text", "text": "Fine, I'll wait."}),
        # open: asked, no answer yet
        said("assistant", 30, use("q4", "AskUserQuestion", {"questions": [DEPLOY, {"question": "", "options": []}, "junk"]})),
    ]
    (hub.RECORDS / sid / "transcript.jsonl").write_text("\n".join(json.dumps(line) for line in lines) + "\n")
    items = hub.session_record(sid)["items"]
    kinds = [i["kind"] for i in items]
    asks = [i for i in items if i["kind"] == "ask"]
    check("each question is a turn of its own, where it was asked, between the steps around it",
          kinds == ["you", "tools", "ask", "tools", "ask", "ask", "claude", "ask"], kinds)
    check("a question carries its header, options and whether it takes several",
          asks[0]["questions"][0] == {"header": "Colour", "question": "Which colour?", "multi": False, "options": [{"label": "Blue", "description": "Calm"}, {"label": "Green", "description": "Fresh"}]}
          and asks[0]["questions"][1]["multi"] is True, asks[0]["questions"])
    check("its answers come from Claude Code's record of them, one per question", asks[0].get("answers") == ["Blue", "Welcome, Paywall"] and not asks[0].get("declined"), asks[0])
    check("without that record, the answers are read from the result's words", asks[1].get("answers") == ["Only to staging, please"], asks[1])
    check("a question waved off is declined", asks[2].get("declined") is True, asks[2])
    check("a question not answered yet is open: no answers, not declined", "answers" not in asks[3] and "declined" not in asks[3], asks[3])
    check("an empty or malformed question is left out", len(asks[3]["questions"]) == 1, asks[3]["questions"])
    check("the question isn't also a step", all("AskUserQuestion" not in json.dumps(i.get("steps", [])) for i in items) and items[1]["count"] == 1 and items[3]["count"] == 1)
    # the answer arrives: the same record read again shows it
    lines.append(said("user", 1, result("q4", 'User has answered your questions: "Ship it?"="Yes".'), toolUseResult={"answers": {"Ship it?": "Yes"}}))
    (hub.RECORDS / sid / "transcript.jsonl").write_text("\n".join(json.dumps(line) for line in lines) + "\n")
    last = [i for i in hub.session_record(sid)["items"] if i["kind"] == "ask"][-1]
    check("once answered, the open question carries its answer", last.get("answers") == ["Yes"], last)

    # ── where each turn is: ids that stay, steps by number, the file a step changed ──
    hub._record_cache.clear()
    first = hub.session_record(sid)["items"]
    check("every turn has an id, <line>.<block> of where it starts", [i.get("id") for i in first] == ["0.0", "1.0", "3.0", "5.0", "7.0", "9.0", "11.0", "12.0"], [i.get("id") for i in first])
    check("the ids are the same on a second read", [i["id"] for i in hub.session_record(sid)["items"]] == [i["id"] for i in first])
    lines += [said("user", 0, {"type": "text", "text": "Now write it down"}),
              said("assistant", 0, {"type": "text", "text": "Writing."}, use("w1", "Write", {"file_path": str(folder / "notes.md"), "content": "x"}), use("e1", "Edit", {"file_path": str(folder / "notes.md"), "old_string": "x", "new_string": "y"}),
                   use("g1", "Grep", {"pattern": "y"}), use("m1", "MultiEdit", {"file_path": str(folder / "app.py"), "edits": []}), use("n1", "NotebookEdit", {"notebook_path": str(folder / "a.ipynb"), "new_source": ""}))]
    (hub.RECORDS / sid / "transcript.jsonl").write_text("\n".join(json.dumps(line) for line in lines) + "\n")
    grown = hub.session_record(sid)["items"]
    check("old turns keep their ids after the transcript grows", [i["id"] for i in grown[:len(first)]] == [i["id"] for i in first], [i["id"] for i in grown])
    check("a turn later in an entry has that block's number", [i["id"] for i in grown[len(first):]] == [f"{len(lines) - 2}.0", f"{len(lines) - 1}.0", f"{len(lines) - 1}.1"], [i["id"] for i in grown[len(first):]])
    steps = grown[-1]["steps"]
    check("each step has its number in its run, from 1", [step.get("n") for step in steps] == [1, 2, 3, 4, 5], steps)
    check("a step that wrote or edited one file names it; others don't", [step.get("path") for step in steps] == [str(folder / "notes.md"), str(folder / "notes.md"), None, str(folder / "app.py"), str(folder / "a.ipynb")], steps)
    check("a step keeps no tool call id", not any("id" in step for item in grown for step in item.get("steps", [])))
finally:
    shutil.rmtree(folder, ignore_errors=True)
    shutil.rmtree(hub.RECORDS / sid, ignore_errors=True)
    (hub.META / f"{sid}.json").unlink(missing_ok=True)

print(f"\n{'All passed' if not fails else f'{fails} failed'}")
sys.exit(1 if fails else 0)
