#!/usr/bin/env python3
"""Offline checks of "Stop and send" (POST sessions/<id>/answer with `text` and `interrupt`): no server, no Claude
session, no tmux. A small stand-in for Claude Code's screen takes the keys and pastes the hub sends and shows what the
hub would read: working while a step runs ("esc to interrupt" in its footer), stopped after Escape, its type-ahead
given back into the input. Each check is of what Claude Code would have received, and in what order.

What Claude Code 2.1.355 does (checked on a real session, asks-r7, 2026-12-22): a message typed while a command runs
is queued, the command is moved to the background after a few seconds "so that a message that arrived while it was
running can reach you; it was not interrupted", and Claude reads it then; Escape stops the command ("Interrupted ·
What should Claude do instead?") and the next message is read at once; Escape while Claude only waits on helpers in
the background stops nothing.

Run: /usr/bin/python3 tests/interrupt_check.py (with the six HUB_* variables of a second instance, as for the other
tests; it starts nothing and writes nothing)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hub_app
import hub_data
import hub_status

fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    fails += 0 if ok else 1


RULE = "─" * 40
WORKING = "\n".join(["⏺ Bash(sleep 60)", "  ⎿  Running…", "", "✻ Crunching… (12s · ↓ 90 tokens)", RULE, "❯ ", RULE,
                     "  ⏵⏵ auto mode on (shift+tab to cycle) · esc to interrupt"])
IDLE = "\n".join(["⏺ Bash(sleep 60)", "  ⎿  Interrupted · What should Claude do instead?", "", RULE, "❯ ", RULE,
                  "  ⏵⏵ auto mode on (shift+tab to cycle)"])
HELPERS = "\n".join(["✻ Waiting for 1 background agent to finish", RULE, "❯ ", RULE, "  ⏵⏵ auto mode on (shift+tab to cycle)",
                     "  ⏺ main", "  ◯ general-purpose  Run the tests      19s · ↓ 50.3k tokens"])


class Claude:
    """The screen: working until Escape has been seen for `stops_after` reads (None: never stops); Escape gives back
    `queued` (Claude Code's own type-ahead) into the input."""

    def __init__(self, screen=WORKING, stops_after=2, queued="", typed=""):
        self.screen, self.stops_after, self.queued, self.typed = screen, stops_after, queued, typed
        self.events, self.escaped, self.reads = [], False, 0

    def pane(self):
        if self.escaped and self.screen == WORKING and self.stops_after is not None:
            self.reads += 1
            if self.reads > self.stops_after:
                self.screen = IDLE
                if self.queued:
                    self.typed, self.queued = self.queued, ""
        return self.screen

    def key(self, key):
        self.events.append(("key", key))
        if key == "Escape" and self.screen == WORKING:
            self.escaped = True

    def paste(self, text):
        self.events.append(("paste", text))


claude = Claude()
hub_data.live_claude = lambda sid: ({}, "t")
hub_data.pane_of = lambda target: claude.pane()
hub_data.typed_now = lambda target: claude.typed
hub_data.paste_prompt = lambda target, text, buffer: claude.paste(text)
hub_status._now = lambda target: None


def tmux(*args):
    if args[0] == "send-keys":
        claude.key(args[-1])
hub_data.tmux = tmux
hub_status.time.sleep = lambda seconds: None
hub_status.STOP_WAIT = 0.3  # real seconds: with sleep a no-op the loop only reads the stand-in screen


def send(body):
    try:
        return hub_status.answer("s", body), None
    except hub_status.Refused as error:
        return None, error


try:
    claude = Claude()
    out, error = send({"text": "Use the staging database instead", "seen": "", "interrupt": True})
    check("while a step runs: Escape first, then the words", error is None and claude.events == [("key", "Escape"), ("paste", "Use the staging database instead")], error or claude.events)
    check("and the hub says Claude stopped", out and out.get("stopped") is True, out)

    claude = Claude()
    out, error = send({"text": "Use the staging database instead", "seen": ""})
    check("without interrupt nothing is pressed: the words go into Claude's type-ahead as before", error is None and claude.events == [("paste", "Use the staging database instead")], error or claude.events)

    claude = Claude(screen=IDLE)
    out, error = send({"text": "Carry on", "seen": "", "interrupt": True})
    check("Claude already free: no Escape (a second one opens the rewind menu), the words go at once", error is None and claude.events == [("paste", "Carry on")] and out.get("stopped") is False, error or claude.events)

    claude = Claude(screen=HELPERS)
    out, error = send({"text": "Also check the docs", "seen": "", "interrupt": True})
    check("waiting on helpers in the background: no Escape, the words go at once", error is None and claude.events == [("paste", "Also check the docs")], error or claude.events)

    claude = Claude(queued="Run the tests again")
    out, error = send({"text": "Use the staging database instead", "seen": "", "interrupt": True})
    check("Escape gives back Claude's own queued message: the words follow it, one message", error is None and claude.events == [("key", "Escape"), ("paste", "\n\nUse the staging database instead")] and out.get("joined") is True, error or claude.events)

    claude = Claude(stops_after=None)
    out, error = send({"text": "Stop that", "seen": "", "interrupt": True})
    check("Claude doesn't stop in time: the words still go (read at its next pause), and the hub says it didn't stop", error is None and claude.events[0] == ("key", "Escape") and claude.events[-1] == ("paste", "Stop that") and out.get("stopped") is False, error or claude.events)
    check("and Escape was pressed once only", claude.events.count(("key", "Escape")) == 1, claude.events)

    claude = Claude(typed="half a sentence")
    out, error = send({"text": "Stop that", "seen": "", "interrupt": True})
    check("something typed at the Mac: refused before any key is pressed", error is not None and not claude.events, error or claude.events)

    hub_status._now = lambda target: {"kind": "permission", "question": "Run it?", "options": [{"n": 1, "label": "Yes"}]}
    claude = Claude()
    out, error = send({"text": "Stop that", "seen": "", "interrupt": True})
    check("a choice on screen: refused, nothing pressed", error is not None and not claude.events, error or claude.events)
    hub_status._now = lambda target: None

    out, error = send({"text": "", "seen": "", "interrupt": True})
    check("no words: refused", error is not None)

    check("hello lists the feature, so the app knows it may ask", hub_app._features().get("interrupt") is True, hub_app._features())
finally:
    pass

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
