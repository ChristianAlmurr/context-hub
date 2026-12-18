#!/usr/bin/env python3
"""A role's steps, recorded as it goes, in a session Context Hub started with an orchestrator:

  hub_step.py done <step> --run <run> [--produced <a path, or a few words> | --produced-file <file>]
  hub_step.py wait <step> --run <run> --proposal <file> [--ask <file> | --question <text> [--option <text>]...]
  hub_step.py finding --run <the Reviewer's run> (--text <the finding> | --text-file <file>) [--file <path>]
                                                                             (the orchestrator, or the Reviewer)

The -file forms read the words from a file the session wrote (in its drafts folder, hub_orch.drafts_of), so a command
holds only paths and Claude Code never has quoting to ask about. --ask: the first line is the question, each next line
one choice.

<run> is the role's own agent id, handed to it at its start by the hub's SubagentStart hook; a PreToolUse hook on Bash
refuses a --run that isn't the caller's own (hub_gate.py). `wait` records the step and opens a gate with the role's
question: the role then ends its turn, and only the person's answer, given in the hub, opens it. Nothing here can
answer a gate or approve a plan: those are the person's, written by the hub server alone.
"""
import os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hub_orch  # noqa: E402

COPY_MOST = 200_000  # a proposal is copied beside its gate, so it outlives a worktree Claude Code removes


class Refused(Exception):
    pass


def parse(args: list) -> dict:
    """<verb> [<step>] --flag value…; --option may repeat."""
    if not args:
        raise Refused(__doc__.split("\n\n")[0])
    out = {"verb": args[0], "step": None, "options": []}
    rest = args[1:]
    if out["verb"] in ("done", "wait"):
        if not rest or rest[0].startswith("--"):
            raise Refused(f"Say which step: hub_step.py {out['verb']} <step> --run <run> …")
        out["step"], rest = rest[0], rest[1:]
    known = {"--run", "--produced", "--proposal", "--question", "--option", "--text", "--file", "--produced-file", "--text-file", "--ask"}
    while rest:
        flag = rest[0]
        if flag not in known or len(rest) < 2:
            raise Refused(f"{flag} isn't one of {', '.join(sorted(known))}, or has no value.")
        if flag == "--option":
            out["options"].append(rest[1])
        else:
            out[flag[2:]] = rest[1]
        rest = rest[2:]
    return out


def from_files(o, a: dict) -> dict:
    """The words of the -file forms, read from the files they name."""
    try:
        if a.get("produced-file"):
            a["produced"] = hub_orch.read_text_file(o, a["produced-file"], 20_000)
        if a.get("text-file"):
            a["text"] = hub_orch.read_text_file(o, a["text-file"], 20_000)
        if a.get("ask"):
            said = [x.strip() for x in hub_orch.read_text_file(o, a["ask"], 20_000).splitlines() if x.strip()]
            if not said:
                raise Refused(f"{a['ask']} is empty: its first line is your question, each next line one choice.")
            a["question"], a["options"] = said[0], said[1:]
    except hub_orch.Unreadable as problem:
        raise Refused(str(problem))
    return a


def _clean(text, most: int) -> str:
    text = " ".join(str(text or "").replace("\x00", " ").split())
    return text[:most]


def _run_of(o, rid: str) -> dict:
    run = o.run(rid or "")
    if run is None:
        raise Refused(f"There is no run {rid!r} in this session. Use the run id you were given at your start.")
    return run


def done(o, a: dict) -> str:
    person = hub_orch.person_now(o)  # the hub's word on the person's answers; nothing answered if it can't be had
    with o.lock():
        run = _run_of(o, a.get("run"))
        role = o.roles().get(run.get("role")) or {}
        steps = hub_orch.steps_of(role)
        ids = [s["id"] for s in steps]
        if a["step"] not in ids:
            raise Refused(f"{a['step']!r} isn't one of the {role.get('name') or run.get('role')}'s steps: {', '.join(ids)}.")
        if run.get("end"):
            raise Refused(f"This run has ended ({run['end']}). Nothing was recorded.")
        if run.get("state") == "waits" or hub_orch.open_gates(o, person, run["id"]):
            raise Refused("You wait for the person: end your turn. You'll be resumed with their answer.")
        step = steps[ids.index(a["step"])]
        answered = person.get("answers") or {}
        waited = any(g.get("run") == run["id"] and g.get("step") == a["step"] and g["id"] in answered for g in o.gates())
        if hub_orch.gate_of(step) == "wait" and not step.get("wait_if") and not waited:
            raise Refused(f"Step {a['step']} waits for the person: put your proposal in a file and record the gate with `wait` first. "
                          "You record it as done after their answer.")
        produced = _clean(a.get("produced"), 400)
        kept = [s for s in run.get("steps") or [] if s.get("id") != a["step"]]
        kept.append({"id": a["step"], "at": time.time(), **({"produced": produced} if produced else {})})
        run["steps"] = sorted(kept, key=lambda s: ids.index(s["id"]))
        o.save_run(run)
    left = [s for s in steps if s["id"] not in {x["id"] for x in run["steps"]}]
    said = f"Recorded {a['step']} ({len(run['steps'])} of {len(steps)})."
    if step.get("produces") and not produced:
        said += f" It should produce {step['produces']}: record it again with --produced (or --produced-file)."
    if left:
        said += f" Next: {left[0]['id']}" + (f" ({left[0].get('name')})" if left[0].get("name") else "") + "."
    else:
        said += " Every step is recorded: end with your report."
    return said


def wait(o, a: dict) -> str:
    proposal = a.get("proposal") or ""
    if not proposal:
        raise Refused("A gate needs your proposal: write it to a file and give --proposal <file>.")
    try:
        path = hub_orch.own_file(o, os.path.abspath(proposal))
    except hub_orch.Unreadable as problem:
        raise Refused(str(problem))
    if not os.path.isfile(path):
        raise Refused(f"{proposal} isn't a file. Write the proposal first.")
    question = _clean(a.get("question"), 500)
    options = [_clean(x, 200) for x in a["options"] if _clean(x, 200)][:8]
    with o.lock():
        run = _run_of(o, a.get("run"))
        role = o.roles().get(run.get("role")) or {}
        steps = hub_orch.steps_of(role)
        ids = [s["id"] for s in steps]
        if a["step"] not in ids:
            raise Refused(f"{a['step']!r} isn't one of the {role.get('name') or run.get('role')}'s steps: {', '.join(ids)}.")
        if run.get("end"):
            raise Refused(f"This run has ended ({run['end']}).")
        if run.get("state") == "waits" or hub_orch.open_gates(o, hub_orch.decisions(o), run["id"]):
            raise Refused("You already wait for the person. End your turn.")
        n = sum(1 for g in o.gates() if g.get("run") == run["id"]) + 1
        gid = re.sub(r"[^a-z0-9-]+", "-", f"{run.get('role')}-{a['step']}-{run['id'][:6]}-{n}".lower()).strip("-")[:90]
        copy = o.path("gates", f"{gid}.proposal")
        copy.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "rb") as src, open(copy, "wb") as dst:
            dst.write(src.read(COPY_MOST))
        step = steps[ids.index(a["step"])]
        o.save_gate({"id": gid, "run": run["id"], "role": run.get("role"), "step": a["step"], "step_name": step.get("name") or a["step"],
                     "question": question, "options": options, "proposal": path, "copy": str(copy), "opened": time.time()})
        kept = [s for s in run.get("steps") or [] if s.get("id") != a["step"]]
        kept.append({"id": a["step"], "at": time.time(), "produced": path})
        run.update(steps=sorted(kept, key=lambda s: ids.index(s["id"])), state="waits", waits=gid, sent_back=0, missing=[])
        o.save_run(run)
    return (f"The gate {gid} is open: the person sees your question in Context Hub. End your turn now. "
            "Only the person's answer opens it, and you'll be resumed with their own words.")


def finding(o, a: dict) -> str:
    text = _clean(a.get("text"), 2000)
    if not text:
        raise Refused('Say the finding: --text "<what is wrong, where>", or --text-file <a file with it>.')
    run = _run_of(o, a.get("run"))
    if not hub_orch.is_reviewer(o.roles().get(run.get("role")) or {"id": run.get("role")}):
        raise Refused(f"Run {run['id']} is the {hub_orch.role_name(o, run.get('role'))}'s, not a Reviewer's.")
    where = _clean(a.get("file"), 300)
    with o.lock():
        run = _run_of(o, a.get("run"))
        run.setdefault("findings", []).append({"at": time.time(), "text": text, **({"file": where} if where else {})})
        o.save_run(run)
    hub_orch.evidence_for(o, "review-finding", "reviewer", run, text=text, more={"file": where} if where else None)
    return f"Recorded the finding ({len(run['findings'])} so far). Send it back to the role that built that part, resumed."


def main(args: list) -> int:
    o = hub_orch.from_env()
    if o is None:
        print("Not an orchestrator session started by Context Hub: nothing to record.")
        return 1
    if not hub_orch.switched_on(o):
        print("The orchestrator is switched off in Context Hub: nothing was recorded.")
        return 1
    try:
        a = from_files(o, parse(args))
        verb = {"done": done, "wait": wait, "finding": finding}.get(a["verb"])
        if verb is None:
            raise Refused("Use done, wait or finding.")
        print(verb(o, a))
        if a["verb"] == "wait":
            hub_orch.ask_hub(o, timeout=2.0, patience=0)  # best effort: the running hub notes the gate now, not at its next look
        return 0
    except Refused as problem:
        print(problem)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
