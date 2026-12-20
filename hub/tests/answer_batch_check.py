#!/usr/bin/env python3
"""Offline checks of answering a question of several at once (POST sessions/<id>/answer with `answers`): no server, no
Claude session, no tmux. A small stand-in for Claude Code's AskUserQuestion of three questions takes the keys the hub
presses (digits, arrows, Enter, Tab and a paste) and shows the dialog the hub would read from the screen, so each check
is of what Claude Code would have received: which answer each question got, and whether Submit was pressed.

Run: /usr/bin/python3 tests/answer_batch_check.py (with the six HUB_* variables of a second instance, as for the other
tests; it starts nothing and writes nothing)
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hub_data
import hub_status

fails = 0


def check(label, ok, extra=""):
    global fails
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{str(extra)[:600]}]"), flush=True)
    fails += 0 if ok else 1


QUESTIONS = [
    {"label": "Color", "question": "Pick a color for the theme?", "multi": False, "options": ["Red", "Blue", "Green"]},
    {"label": "Toppings", "question": "Which toppings?", "multi": True, "options": ["Cheese", "Ham", "Olives"]},
    {"label": "Size", "question": "What size?", "multi": False, "options": ["Small", "Large"]},
]


class Claude:
    """AskUserQuestion with three questions, as Claude Code 2.1.346 behaves: a digit picks (and moves on) or ticks, ←/→
    move along the tab row, Enter takes the row under the cursor, Next moves a multiple choice on, and the review's
    Submit ends it."""

    def __init__(self, step=0):
        self.step, self.cursor, self.submitted, self.cancelled = step, 0, False, False
        self.ticks = [set() for _ in QUESTIONS]
        self.typed = ["" for _ in QUESTIONS]
        self.answers = {}
        self.keys = []

    def rows(self, q):
        k = len(QUESTIONS[q]["options"])
        return {"type": k, "next": k + 1 if QUESTIONS[q]["multi"] else None, "chat": k + 2 if QUESTIONS[q]["multi"] else k + 1}

    def dialog(self):
        steps = [{"label": q["label"], "done": i in self.answers} for i, q in enumerate(QUESTIONS)] + [{"label": "Submit", "done": False, "submit": True}]
        if self.submitted or self.cancelled:
            return None
        if self.step == len(QUESTIONS):
            return {"kind": "review", "question": "Review your answers", "multi": False, "steps": steps, "step": self.step, "cursor": self.cursor,
                    "review": [{"question": q["label"], "answer": self.answers.get(i, "")} for i, q in enumerate(QUESTIONS)],
                    "options": [{"n": 1, "label": "Submit answers", "row": 0}, {"n": 2, "label": "Cancel", "row": 1}], "rows": []}
        q, rows = QUESTIONS[self.step], self.rows(self.step)
        options = []
        for i, label in enumerate(q["options"]):
            option = {"n": i + 1, "label": label, "row": i}
            if q["multi"]:
                option["checked"] = i + 1 in self.ticks[self.step]
            options.append(option)
        options.append({"n": len(q["options"]) + 1, "label": self.typed[self.step] or "Type something", "row": rows["type"], "text": "type", "value": self.typed[self.step]})
        options.append({"n": len(q["options"]) + 2, "label": "Chat about this", "row": rows["chat"], "apart": True})
        out = {"kind": "question", "question": q["question"], "multi": q["multi"], "steps": steps, "step": self.step, "cursor": self.cursor,
               "options": options, "rows": [], "text_option": len(q["options"]) + 1}
        if q["multi"]:
            out["next"] = {"row": rows["next"], "label": "Next"}
        return out

    def move_on(self, said):
        self.answers[self.step] = said
        self.step, self.cursor = self.step + 1, 0

    def press(self, key):
        self.keys.append(key)
        if self.step == len(QUESTIONS):
            if key in ("1", "Enter") and (key == "1" or self.cursor == 0):
                self.submitted = True
            elif key == "2" or (key == "Enter" and self.cursor == 1):
                self.cancelled = True
            elif key in ("Up", "Down"):
                self.cursor = max(0, min(1, self.cursor + (1 if key == "Down" else -1)))
            elif key == "Left":
                self.step, self.cursor = self.step - 1, 0
            return
        q, rows = QUESTIONS[self.step], self.rows(self.step)
        k = len(q["options"])
        if key in ("Left", "Right"):
            self.step, self.cursor = max(0, min(len(QUESTIONS), self.step + (1 if key == "Right" else -1))), 0
        elif key in ("Up", "Down"):
            self.cursor = max(0, min(rows["chat"], self.cursor + (1 if key == "Down" else -1)))
        elif key.isdigit():
            n = int(key)
            if 1 <= n <= k:
                if q["multi"]:
                    self.ticks[self.step] ^= {n}
                else:
                    self.move_on(q["options"][n - 1])
        elif key == "C-u" and self.cursor == rows["type"]:
            self.typed[self.step] = ""
        elif key == "Enter":
            if self.cursor < k:
                if q["multi"]:
                    self.ticks[self.step] ^= {self.cursor + 1}
                else:
                    self.move_on(q["options"][self.cursor])
            elif self.cursor == rows["type"] and self.typed[self.step] and not q["multi"]:
                self.move_on(self.typed[self.step])
            elif self.cursor == rows["next"]:
                said = [q["options"][n - 1] for n in sorted(self.ticks[self.step])] + ([self.typed[self.step]] if self.typed[self.step] else [])
                self.move_on(", ".join(said))

    def paste(self, text):
        if self.step < len(QUESTIONS) and self.cursor == self.rows(self.step)["type"]:
            self.typed[self.step] += text


claude = Claude()
kept = (hub_data.live_claude, hub_status._now, hub_status._keys, hub_status._type, time.sleep, hub_status.BATCH_WAIT)
hub_data.live_claude = lambda sid: ({}, "t")
hub_status._now = lambda target: claude.dialog()
hub_status._keys = lambda target, *keys: [claude.press(k) for k in keys]
hub_status._type = lambda target, text, sid: claude.paste(text)
time.sleep = lambda seconds: None
hub_status.BATCH_WAIT = 0.05


def send(body):
    try:
        return hub_status.answer("s", body), None
    except hub_status.Refused as error:
        return None, error


def fresh(step=0):
    global claude
    claude = Claude(step)
    return hub_status.sign_of(claude.dialog())


LABELS = ["Color", "Toppings", "Size"]
EVERY = [{"step": 0, "label": "Color", "choice": 2}, {"step": 1, "label": "Toppings", "picks": [1, 3], "text": "Basil"},
         {"step": 2, "label": "Size", "text": "Medium, cut in 8"}]

try:
    seen = fresh()
    out, error = send({"answers": EVERY, "steps": LABELS, "submit": True, "seen": seen})
    check("three answers at once: a choice, ticks with words, and words of its own, then Submit", error is None and out == {"ok": True, "sent": 3, "submitted": True}, error or out)
    check("each question got its own answer, in Claude Code's words", claude.answers == {0: "Blue", 1: "Cheese, Olives, Basil", 2: "Medium, cut in 8"}, claude.answers)
    check("and the review's Submit was pressed", claude.submitted and not claude.cancelled)

    seen = fresh(step=1)
    out, error = send({"answers": EVERY, "steps": LABELS, "submit": True, "seen": seen})
    check("with another question open on the Mac, the batch moves to each one first", error is None and claude.submitted and claude.answers[0] == "Blue" and claude.answers[2] == "Medium, cut in 8", error or claude.answers)

    seen = fresh()
    out, error = send({"answers": EVERY[:2], "steps": LABELS, "seen": seen})
    check("without submit, the answers go in and the review waits", error is None and out["sent"] == 2 and not claude.submitted and claude.step == 2, error or out)

    fresh()
    other = Claude(step=1)
    out, error = send({"answers": EVERY, "steps": LABELS, "submit": True, "seen": hub_status.sign_of(other.dialog())})
    check("a batch meant for a screen that has changed is refused, and no key is pressed", error is not None and str(error) == hub_status.MOVED_ON and not claude.keys, error or claude.keys)

    seen = fresh()
    out, error = send({"answers": EVERY, "steps": ["Colour", "Toppings", "Size"], "submit": True, "seen": seen})
    check("another tab row than the one the phone saw is another batch: refused, nothing pressed", error is not None and error.more.get("moved") and not claude.keys, error or claude.keys)

    seen = fresh()
    out, error = send({"answers": [EVERY[0], dict(EVERY[0])], "steps": LABELS, "seen": seen})
    check("two answers for one question are refused before anything is pressed", error is not None and not claude.keys, error or claude.keys)

    seen = fresh()
    out, error = send({"answers": [{"step": 0, "label": "Size", "choice": 1}], "steps": LABELS, "seen": seen})
    check("an answer whose question is named wrong is refused before anything is pressed", error is not None and error.more.get("moved") and not claude.keys, error or claude.keys)

    seen = fresh()
    bad = EVERY[:2] + [{"step": 2, "label": "Size", "choice": 9}]
    out, error = send({"answers": bad, "steps": LABELS, "submit": True, "seen": seen})
    check("a refusal part way says how many went in, and Submit is never pressed", error is not None and error.more.get("answered") == 2 and not claude.submitted and len(claude.answers) == 2, (error and error.more, claude.answers))

    seen = fresh()
    out, error = send({"answers": [{"step": 0, "choice": 1}], "seen": seen, "submit": True})
    check("Submit is never pressed while a question has no answer", error is not None and "Not every question" in str(error) and not claude.submitted and claude.answers == {0: "Red"} and error.more.get("answered") == 1, (error, claude.answers))

    seen = fresh()
    out, error = send({"choice": 2, "seen": seen})
    check("the single answer of older apps still works: one choice, and Claude Code moves on", error is None and claude.answers == {0: "Blue"} and claude.step == 1, error or claude.answers)
    seen = hub_status.sign_of(claude.dialog())
    out, error = send({"picks": [2], "next": True, "seen": seen})
    check("and ticks with Next on the next question", error is None and claude.answers.get(1) == "Ham" and claude.step == 2, error or claude.answers)

    claude = Claude()
    one = claude.dialog()
    one["steps"] = [{"label": "Color", "done": False}]
    hub_status._now = lambda target: one
    out, error = send({"answers": [{"step": 0, "choice": 1}], "seen": hub_status.sign_of(one)})
    check("one question alone is answered as today, not as a batch", error is not None and "several" in str(error) and not claude.keys, error)

    # ── one answer at a time per session: a second while keys go in is refused, never typed between them ──
    import threading
    hub_status._now = lambda target: claude.dialog()
    seen = fresh()
    entered, release, results = threading.Event(), threading.Event(), {}
    slow_now = hub_status._now

    def held(target):
        entered.set()
        release.wait(5)
        return slow_now(target)
    hub_status._now = held
    first = threading.Thread(target=lambda: results.setdefault("first", send({"answers": EVERY, "steps": LABELS, "submit": True, "seen": seen})))
    first.start()
    entered.wait(5)
    hub_status._now = slow_now
    out, error = send({"choice": 1, "seen": seen})
    release.set()
    first.join(10)
    check("a second answer while a batch goes in is refused as busy, and types nothing", error is not None and error.more.get("busy") and str(error) == hub_status.BUSY, error)
    check("and the batch it waited on went in whole", results.get("first", (None, None))[1] is None and claude.submitted and claude.answers[0] == "Blue", results)
    seen = fresh()
    out, error = send({"choice": 1, "seen": seen})
    check("once it is done, the session takes answers again", error is None and claude.answers == {0: "Red"}, error)
finally:
    hub_data.live_claude, hub_status._now, hub_status._keys, hub_status._type, time.sleep, hub_status.BATCH_WAIT = kept

# ── words go into a paste with no control characters: no escape sequence can end the paste and press keys ──
pasted, kept_tmux = [], hub_data.tmux
try:
    hub_data.tmux = lambda *args, **kw: pasted.append(args)
    for label, sent, want in (("an escape sequence is taken out", "Blue\x1b[31m please", "Blue[31m please"),
                              ("the paste's own end can't close it early", "Teal\x1b[201~\rq", "Teal[201~ q"),
                              ("a new line becomes a space", "two\nlines", "two lines"),
                              ("ordinary Unicode stays", "Café — naïve 日本 ✔", "Café — naïve 日本 ✔")):
        pasted.clear()
        hub_status._type("t", sent, "s")
        buffer = next((a[-1] for a in pasted if a and a[0] == "set-buffer"), None)
        check(label, buffer == want, buffer)
finally:
    hub_data.tmux = kept_tmux

try:
    import hub_app
    check("hello says the hub takes a batch", hub_app._features().get("batch") is True, hub_app._features())
except Exception as error:  # noqa: BLE001
    check("hello says the hub takes a batch", False, error)

print(f"--- failures: {fails}")
sys.exit(1 if fails else 0)
