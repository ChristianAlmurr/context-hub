#!/usr/bin/env python3
"""hub_models.py offline: the picker's names follow the newest model Claude Code wrote in recent transcripts.
Run: /usr/bin/python3 tests/models_check.py"""
import json, os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hub_models as m

failures = 0
def check(label, ok, extra=""):
    global failures
    print(("PASS  " if ok else "FAIL  ") + label + ("" if ok else f"  [{extra}]"), flush=True)
    failures += 0 if ok else 1

root = Path(tempfile.mkdtemp(prefix="models-check."))
def transcript(project, name, models, age=0):
    folder = root / project
    folder.mkdir(exist_ok=True)
    path = folder / f"{name}.jsonl"
    path.write_text("".join(json.dumps({"type": "assistant", "message": {"model": x, "content": []}}) + "\n" for x in models))
    os.utime(path, (time.time() - age, time.time() - age))

transcript("-a", "one", ["claude-opus-5-5", "claude-opus-5-6", "claude-haiku-5-5"])
transcript("-b", "two", ["claude-sonnet-5-5", "claude-opus-5-10"], age=30 * 86400)  # too old to count
transcript("-b", "three", ["claude-fable-5-3", "claude-opus-5-6-20270101"])
found = m.seen(root)
check("the newest version of each family seen", found.get("opus") == (5, 6) and found.get("fable") == (5, 3) and found.get("haiku") == (5, 5), found)
check("a transcript older than two weeks doesn't count", found.get("opus") != (5, 10) and "sonnet" not in found, found)
check("a dated id is read as its version, not as a newer one", found.get("opus") == (5, 6), found)
check("an empty or missing folder says nothing", m.seen(root / "none") == {})

real_seen = m.seen
m.seen = lambda: {"opus": (5, 7), "haiku": (4, 9)}
m._cache.update(at=0, versions=None)
named = m.names()
check("a newer one names the picker's entry by itself", named["opus"] == "Opus 5.7", named)
check("never older than the fallback", named["haiku"] == "Haiku " + m.FALLBACK["haiku"] and named["sonnet"] == "Sonnet " + m.FALLBACK["sonnet"], named)
m.seen = lambda: {"opus": (9, 9)}
check("and read again only after ten minutes", m.names()["opus"] == "Opus 5.7")
m.seen = real_seen
check("a session keeps the name of the model it ran", m.ran("claude-opus-5-5") == "Opus 5.5" and m.ran("claude-sonnet-5-6-20261201") == "Sonnet 5.6"
      and m.ran("opus") == "" and m.ran(None) == "", m.ran("claude-opus-5-5"))
import hub_agents
digest = hub_agents._fresh(root / "x.jsonl")
for model in ("claude-opus-5-5", "<synthetic>"):
    line = json.dumps({"type": "assistant", "timestamp": "2026-12-22T08:00:00Z", "message": {"model": model, "content": [{"type": "text", "text": "hi"}]}})
    hub_agents._absorb(digest, line.encode(), False)
check("the digest names what the lead ran, and a line with no version keeps it", digest["ran"] == "Opus 5.5" and digest["model"] == "opus", digest["ran"])
print("ALL PASS" if not failures else f"--- failures: {failures}")
sys.exit(1 if failures else 0)
