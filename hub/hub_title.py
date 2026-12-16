#!/usr/bin/env python3
"""A session names itself: `hub_title.py 'Rate limit returns 429'`, run by Claude in a session Context Hub started.

The hub asks for it in a note with your message (hub_event.py), so a title says what the whole session is for and
changes when that does. This only leaves the title beside the session's state: the hub takes it at its next look, and
leaves it alone when the person named the session themself."""
import json, os, sys, unicodedata

LONGEST = 48


def clean(words) -> str:
    text = "".join(c if unicodedata.category(c)[0] != "C" else " " for c in " ".join(words))
    return " ".join(text.split()).strip("\"'“”. ")


def main(words) -> str:
    sid, home = os.environ.get("HUB_SESSION", ""), os.environ.get("HUB_STATE") or os.path.expanduser("~/.local/state/agent-hub")
    if not sid.isalnum() or not os.path.isabs(home):
        return "Not a Context Hub session: nothing to name."
    title = clean(words)
    if len(title) < 3:
        return "Give a title of 2 to 6 words."
    if len(title) > LONGEST:
        return f"Too long: {len(title)} characters, and {LONGEST} is the most. Say it in 2 to 6 words."
    folder = os.path.join(home, "events")
    spare = os.path.join(folder, f".{sid}.title.{os.getpid()}")
    with open(spare, "w") as f:
        json.dump({"title": title}, f)
    os.replace(spare, os.path.join(folder, f"{sid}.title"))
    return "Titled."


if __name__ == "__main__":
    said = main(sys.argv[1:])
    print(said)
    sys.exit(0 if said == "Titled." else 1)
