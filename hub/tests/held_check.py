#!/usr/bin/env python3
"""Offline checks of prompts that stopped reaching the phone (asks-r7, 2026-12-22): no server, no Claude session, no
tmux. A stand-in for Claude Code 2.1.355's screen takes the keys the hub sends and draws what Claude Code drew on a real
session in manual mode (checked by hand that day: four `touch` permissions in a row, a deny, a helper's permission):

- Words unsent in Claude's input when a prompt arrives (a stray key, words typed while Claude worked) hold the prompt
  back: its rows lose their cursor, the hint reads "Send or clear your message to answer · ctrl+s to stash", and the
  input box with the words comes after it. The hub read no dialog there, so the row needed you with nothing to answer,
  and every later prompt stayed hidden from the phone and the page until someone cleared the input at the Mac.
- A plain No (Deny) stops Claude's turn ("Interrupted · What should Claude do instead?"): no further prompt comes.
- Prompts back to back (a helper's and the main agent's) are shown one at a time, "3 of 4" in the head.

Run: /usr/bin/python3 tests/held_check.py (with the six HUB_* variables of a second instance, as for the other tests;
it starts nothing and writes nothing)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hub_data
import hub_status

fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    fails += 0 if ok else 1


RULE, DASH = "─" * 100, "╌" * 100


def prompt(name, typed=None, head="Bash command", count=""):
    """A permission for `touch <name>`, live (typed None) or held back by `typed` in the input."""
    cursor = "❯" if typed is None else " "
    lines = ["⏺ Creating file " + name, "  ⎿  $ touch " + name, RULE,
             f" {head}" + (f"                                    ctrl+x r to report unwanted prompt · {count}" if count else ""),
             f" Create file {name}", DASH, f" touch {name}", DASH, " Do you want to proceed?",
             f" {cursor} 1. Yes", "   2. Yes, and always allow access to /work/demo from this project", "   3. No"]
    if typed is None:
        return "\n".join(lines + [" tab to amend · ctrl+x r to report unwanted prompt · esc to cancel"])
    return "\n".join(lines + ["  Send or clear your message to answer · ctrl+s to stash", RULE, f"❯ {typed}", RULE, "  ⏸ manual mode on"])


FOLDED = "\n".join([RULE, " Bash command", " Commit the proof and fixes", DASH, " │ git add Mac && git commit -q -F - <<'EOF'",
                    " │ A long message", DASH, " │ Hook PreToolUse:Bash requires confirmation for this command:", " ↓ 8 more lines",
                    "  Send or clear your message to answer · ctrl+s to stash · esc to decline", RULE, "❯ 1", RULE,
                    "  ⏵⏵ bypass permissions on · 4 background tasks", "  ⏺ main", "  ◯ coder  Committing the fixes     1h 1m · ↓ 364.5k tokens"])
IDLE = "\n".join(["  ⎿  Interrupted · What should Claude do instead?", RULE, "❯ ", RULE, "  ⏸ manual mode on · ? for shortcuts"])


class Claude:
    """Claude Code's screen as a list of prompts still to show; `typed` the words in its input."""

    def __init__(self, names, typed="", releases=True):
        self.names, self.typed, self.releases, self.keys, self.answered = list(names), typed, releases, [], []

    def screen(self):
        if not self.names:
            return IDLE
        return prompt(self.names[0], typed=self.typed or None)

    def press(self, key):
        self.keys.append(key)
        if key == "C-u" and self.releases:
            self.typed = ""
        elif key == "BSpace":
            self.typed = self.typed[:-1]
        elif key.isdigit() and not self.names:
            self.typed += key  # no prompt any more: the key lands in the input
        elif key.isdigit() and not self.typed and self.names:
            self.answered.append((self.names.pop(0), key))
            if key == "3":  # a plain No stops the turn: nothing more is asked
                self.names = []


claude = Claude([])
hub_data.live_claude = lambda sid: ({}, "t")
hub_status.screen_of = lambda target: claude.screen()
hub_data.typed_now = lambda target: claude.typed
hub_status._keys = lambda target, *keys: [claude.press(k) for k in keys]
hub_status.time.sleep = lambda seconds: None
hub_status.RELEASE_WAIT = 0.05


def answer(body):
    try:
        return hub_status.answer("s", body), None
    except hub_status.Refused as error:
        return None, error


def seen():
    return hub_status.sign_of(hub_status._now("t"))


try:
    held = prompt("b.txt", typed="4")
    found = hub_status.held_dialog(held)
    check("a prompt held back by words in the input is read", found and found["kind"] == "permission" and [o["label"] for o in found["options"]][0] == "Yes", found)
    check("as held", found and found.get("held") is True)
    check("dialog_in alone can't see it (the cause)", hub_status.dialog_in(held) is None)
    check("the screen says a permission waits, so the row needs you with something to answer", hub_status.screen_says(held)["dialog"] == "permission", hub_status.screen_says(held))
    check("the held prompt and the live one are the same question (same sign)", hub_status.sign_of(found) == hub_status.sign_of(hub_status.dialog_in(prompt("b.txt"))))
    check("a live prompt is never read as held", hub_status.held_dialog(prompt("b.txt")) is None and not hub_status.dialog_in(prompt("b.txt")).get("held"))
    check("an idle screen holds nothing", hub_status.held_dialog(IDLE) is None)

    claude = Claude(["b.txt", "c.txt"], typed="4")
    out, error = answer({"choice": 1, "seen": seen()})
    check("answering a held prompt clears the input first (Ctrl+U), then answers it", error is None and claude.keys == ["C-u", "1"] and claude.answered == [("b.txt", "1")], error or claude.keys)
    check("never Escape: it would decline the prompt", "Escape" not in claude.keys)
    check("and the next prompt is live and read", hub_status._now("t") and not hub_status._now("t").get("held") and "c.txt" in hub_status._now("t")["detail"], hub_status._now("t"))

    claude = Claude(["b.txt"], typed="draft I never sent", releases=False)
    out, error = answer({"choice": 1, "seen": seen()})
    check("input that won't clear: refused with a sentence, the prompt not answered", error is not None and str(error) == hub_status.HELD_BACK and not claude.answered, error or claude.keys)
    check("and Ctrl+U was tried a few times only", 1 <= claude.keys.count("C-u") <= 8 and not any(k.isdigit() for k in claude.keys), claude.keys)

    claude = Claude(["b.txt"], typed="4")
    other = hub_status.sign_of(hub_status.dialog_in(prompt("z.txt")))
    out, error = answer({"choice": 1, "seen": other})
    check("an answer meant for another prompt is refused before anything is cleared", error is not None and error.more.get("moved") and not claude.keys, error or claude.keys)

    claude = Claude(["b.txt"], typed="4")
    out, error = answer({"text": "Run only the unit tests", "seen": ""})
    check("a message while a held prompt waits: refused as for any prompt (answer it first)", error is not None and not claude.keys, error or claude.keys)

    # Deny, then the next ask shows; many back to back all show.
    claude = Claude(["a.txt", "b.txt", "c.txt", "d.txt"])
    got = []
    for choice in (1, 1, 1, 1):
        d = hub_status._now("t")
        if not d:
            break
        got.append(d["detail"].split()[-1])
        out, error = answer({"choice": choice, "seen": hub_status.sign_of(d)})
        if error:
            break
    check("four prompts back to back: each is read and answered in turn", got == ["a.txt", "b.txt", "c.txt", "d.txt"] and len(claude.answered) == 4, (got, error))

    claude = Claude(["a.txt", "b.txt"], typed="")
    out, error = answer({"choice": 3, "seen": seen()})
    check("a plain Deny: Claude Code stops its turn, so no next prompt (the phone says so)", error is None and hub_status._now("t") is None, error)

    claude = Claude(["a.txt", "b.txt"])
    answer({"choice": 1, "seen": seen()})
    claude.typed = "4"  # a key that landed in the input between two prompts
    d = hub_status._now("t")
    check("the prompt after a stray key still shows", d is not None and d.get("held") and "b.txt" in d["detail"], d)
    out, error = answer({"choice": 1, "seen": hub_status.sign_of(d)})
    check("and is answered", error is None and claude.answered[-1] == ("b.txt", "1"), error or claude.answered)

    head = prompt("e.txt", head="Bash command · from the general-purpose agent", count="3 of 4")
    d = hub_status.dialog_in(head)
    check("a helper's prompt, third of four waiting, is read", d is not None and d["kind"] == "permission" and "e.txt" in d["detail"], d)
    held_head = prompt("e.txt", typed="4", head="Bash command · from the general-purpose agent", count="3 of 4")
    check("and held back, too", hub_status.held_dialog(held_head) is not None)
    # The owner's case (2026-12-22, an orchestrator's helper asking, the screen as the live hub had it): a stray "1" in
    # the input, the prompt held back and folded, no row of it on screen. Home said Permission; the sheet had nothing.
    class Folded(Claude):
        def screen(self):
            return FOLDED if self.typed else prompt("commit")
    claude = Folded(["commit"], typed="1")
    check("folded and held: no dialog can be read", hub_status._now("t") is None)
    check("but the hub sees a prompt is held back (the peek's `held`)", hub_status.held_in(FOLDED))
    out, error = answer({"release": True})
    check("release clears the input and the prompt is drawn live", error is None and out == {"ok": True, "released": True, "cleared": "1"} and claude.keys == ["C-u"], error or out)
    d = hub_status._now("t")
    check("and can then be read and answered", d is not None and not d.get("held"), d)
    claude = Claude(["a.txt"])
    out, error = answer({"release": True})
    check("release with nothing held back presses nothing", error is None and out.get("released") is False and not claude.keys, error or out)

    # The race that leaves a stray digit: the prompt went between the hub's read and its key.
    claude = Claude(["a.txt"])
    s0 = seen()
    real_now = hub_status._now
    hub_status._now = lambda target: (claude.names.clear() or True) and hub_status.dialog_in(prompt("a.txt"))
    out, error = answer({"choice": 1, "seen": s0})
    hub_status._now = real_now
    check("a digit that landed in the input after the prompt went is taken out again", claude.keys == ["1", "BSpace"] and claude.typed == "", (claude.keys, claude.typed))
finally:
    pass

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
