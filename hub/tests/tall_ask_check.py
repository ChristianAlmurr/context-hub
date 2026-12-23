#!/usr/bin/env python3
"""Offline checks of a permission taller than the screen (2026-12-23): no server, no Claude session, no tmux. The panes
are drawn as Claude Code 2.1.357 drew them at 120x36 and 120x31 (checked by hand that day with the model's stand-in).

It draws the end of the prompt and "↑ 42 more lines". How much shows changes with the window and with the rows under the
prompt (helpers at work come and go), and the sign was made of what shows: every answer from the phone could be refused
with "The question changed", for the same prompt, over and over; and the phone showed only the command's last lines.

Run: /usr/bin/python3 tests/tall_ask_check.py (with the six HUB_* variables of a second instance; it writes nothing)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hub_data
import hub_event
import hub_status as st

fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    fails += 0 if ok else 1


RULE, DASH = "─" * 120, "╌" * 120


def command(n=60, middle="step 20"):
    return "\n".join(["node -e '"] + [f"  await go({i}); // {middle if i == 20 else 'step'}" for i in range(n)] + ["  done();", "'"])


def pane(run, rows=36, under=0, hook="", typed=None, say="Check values"):
    """The prompt for `run` on a screen of `rows`, with `under` rows of helpers below it."""
    lines = run.split("\n")
    body = [" │ " + line for line in lines] if len(lines) > 1 else [" " + run]
    full = [RULE, " Bash command", " " + say, DASH, *body, DASH]
    full += [" │ Hook PreToolUse:Bash requires confirmation for this command:", " │ " + hook, "", " settings.json to update hooks"] if hook else []
    full += ["", " Do you want to proceed?", (" ❯ " if typed is None else "   ") + "1. Yes", "   2. No"]
    foot = [" tab to amend · esc to cancel"] if typed is None else ["  Send or clear your message to answer · ctrl+s to stash", RULE, f"❯ {typed}", RULE]
    foot += [""] * bool(under) + [f"  ◯ helper {i}   1m · ↓ 3k tokens" for i in range(under)]
    room = rows - len(foot) - 1
    if len(full) <= room + 1:
        return "\n".join(["⏺ Checking", *full, *foot])
    return "\n".join([*full[-room:], f" ↑ {len(full) - room} more lines ", *foot])


def read(screen, *prompts):
    return st.whole_ask(st.dialog_in(screen) or st.held_dialog(screen), {"prompts": [{"agent": "", "run": p, "say": "Check values"} for p in prompts]})


RUN, OTHER = command(), command(middle="step XX")
signs = lambda *found: {st.sign_of(f) for f in found}
sizes = [dict(), dict(rows=31), dict(under=1), dict(under=4), dict(rows=50), dict(typed="4")]

found = read(pane(RUN), RUN)
check("the whole command is read, not its last lines", found["wants"]["run"] == RUN and found["detail"] == RUN, found["wants"]["run"][:200])
check("and Claude's words for it", found["wants"]["say"] == "Check values" and found["wants"]["kind"] == "command", found["wants"])
check("it is still not allowed from the Lock Screen (not all was on screen)", found["shown"] == {"whole": False})
check("one sign however much of it shows", len(signs(*(read(pane(RUN, **s), RUN) for s in sizes))) == 1)
check("one sign when no hook said the command, too", len(signs(*(read(pane(RUN, **s)) for s in sizes))) == 1)
check("another command with the same end and length is another question", len(signs(read(pane(RUN), RUN), read(pane(OTHER), OTHER))) == 2)
check("another end is another question, with no hook", len(signs(read(pane(RUN)), read(pane(RUN + "\nls")))) == 2)
check("another length is another question, with no hook", len(signs(read(pane(RUN)), read(pane(command(61).replace("go(60)", "go(59)"))))) == 2)

both = read(pane(RUN), RUN, OTHER)
check("two commands that fit: none is guessed", "node -e" not in both["detail"] and not both.get("wants"), both.get("wants"))
seen20 = [read(pane(c, rows=60), RUN, OTHER) for c in (RUN, OTHER)]
check("and what shows tells them apart", len(signs(*seen20)) == 2)
check("a hook's command that isn't the one on screen is left out", not read(pane(RUN), "ls -la").get("wants"))
check("the last row that fits is the heading: still read", read(pane(RUN, rows=len(RUN.split("\n")) + 8), RUN)["wants"]["run"] == RUN)

why = "Can't be undone: deletes the files in b. Context Hub asks the person even in Skip permissions."
danger = read(pane(RUN, hook=why), RUN)
check("the safety net's reason is still found", danger.get("danger") == "deletes the files in b", danger.get("danger"))
check("under the whole command", danger["wants"]["run"] == RUN and danger["detail"].startswith("node -e") and why in danger["detail"])
check("with one sign too", len(signs(*(read(pane(RUN, hook=why, **s), RUN) for s in sizes))) == 1)

short = "cat > a <<'EOF'\n  │ mine\nEOF"
found = read(pane(short), short)
check("a command that fits loses Claude Code's bar, not its own", found["wants"]["run"] == short and "cut" not in found, found["wants"])
check("and is read whole", found["shown"] == {"whole": True}, found["shown"])

huge = command(3000)
found = read(pane(huge), huge)
check("a huge one is cut with its length said", found["wants"]["run"].endswith("more characters") and len(found["wants"]["run"]) < 12100)

# Answering: the screen changes between the read and the tap.
screens = [pane(RUN, under=4)]
keys = []
hub_data.live_claude = lambda sid: ({}, "hub-s")
hub_data.typed_now = lambda target: ""
st.screen_of = lambda target: screens[0]
st.read_event = lambda sid: {"prompts": [{"agent": "", "run": RUN, "say": ""}]} if sid == "s" else {}
st._keys = lambda target, *pressed: keys.extend(pressed)
st.time.sleep = lambda seconds: None
seen = st.sign_of(st._now("hub-s"))
screens[0] = pane(RUN, under=2)
try:
    st.answer("s", {"choice": 1, "seen": seen})
except st.Refused as error:
    keys.append(str(error))
check("an answer goes in though helpers under the prompt came and went", keys == ["1"], keys)
keys.clear()
screens[0] = pane(RUN + "\nls", under=2)
try:
    st.answer("s", {"choice": 1, "seen": seen})
except st.Refused as error:
    check("another prompt is still refused, nothing pressed", error.more.get("moved") and not keys, keys)
else:
    check("another prompt is still refused, nothing pressed", False, keys)

# What the hook keeps.
after = hub_event.prompts_after
bash = lambda run: {"command": run, "description": "Say  it"}
kept = after(None, "PermissionRequest", "a", "Bash", bash("one"))
check("the hook keeps the whole command", kept == [{"agent": "a", "run": "one", "say": "Say it"}], kept)
kept = after(after(kept, "PermissionRequest", "", "Bash", bash("two")), "PermissionRequest", "", "Bash", bash("three"))
check("side by side, each its own", [p["run"] for p in kept] == ["one", "two", "three"])
check("one that ran goes", [p["run"] for p in after(kept, "PostToolUse", "", "Bash", bash("two"))] == ["one", "three"])
check("a helper that stops takes its own", [p["run"] for p in after(kept, "SubagentStop", "a", "", {})] == ["two", "three"])
check("a new message clears them", after(kept, "UserPromptSubmit", "", "", {}) == [])
check("another tool's step keeps them", after(kept, "PreToolUse", "", "Read", {"file_path": "x"}) == kept)
check("at most twelve", len(after([{"agent": "", "run": str(i)} for i in range(40)], "PermissionRequest", "", "Bash", bash("x"))) == 12)
check("one far too long isn't kept", after([], "PermissionRequest", "", "Bash", bash("x" * 60001)) == [])

print("\nALL PASS" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
