#!/usr/bin/env python3
"""Claude Code hooks for an orchestrator session Context Hub started (only those: a plain session never runs this).

  PreToolUse Agent        refuses to launch a role that isn't in a plan the person approved (or while the plan waits)
  PreToolUse SendMessage  refuses to resume a role whose gate is shut; once the person answered, adds their own words,
                          from the hub's signed file, to the message (updatedInput). Says when a role's worktree is gone
  PreToolUse Bash         refuses commands that name the orchestrator's files, a plan proposed by a role, and a --run
                          that isn't the caller's own
  PreToolUse Edit/Write   tells a role (context, never a block) when another running role in the same checkout changed
                          the file, or when it is outside what the plan lets it touch; refuses all writes of a stopped role
  SubagentStart           opens a run for a role and hands it its run id, its steps and the script lines
  SubagentStop            steps or proof missing: sends it back once with what is missing; the second time lets it end
                          "not finished" and tells the orchestrator. A role that waits for the person ends freely
  SessionStart            after a compaction or a resume: hands back the plan, the runs and the open gates
  UserPromptSubmit, PostToolUse Agent   hands the orchestrator what the hub queued for it

It exits at once outside an orchestrator session and while the feature is off. The Agent and SendMessage hooks are
registered with onFailure "block": if this script crashes there, the launch or the resume is refused, not let through.
"""
import os, sys

json = shlex = time = None  # imported once there is something to do: outside an orchestrator session the hook costs only Python's start

def out(data: dict):
    print(json.dumps(data))


def deny(reason: str):
    out({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}})


def context(name: str, text: str):
    if text:
        out({"hookSpecificOutput": {"hookEventName": name, "additionalContext": text[:9500]}})


# ── PreToolUse ──

def gate_agent(o, e):
    import hub_orch
    given = e.get("tool_input") or {}
    kind = str(given.get("subagent_type") or "")
    roles = o.roles()
    if kind not in roles:
        return  # Claude Code's own helpers and the person's agent files are not the plan's business
    name = roles[kind].get("name") or kind
    plan = hub_orch.plan_state(o)
    propose = f"/usr/bin/python3 {shlex.quote(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hub_plan.py'))} propose"
    reason = {
        "none": f"Context Hub: no plan yet, so no role can start. Write the plan as JSON to a new file in {hub_orch.drafts_of(o)}/ with the Write tool, "
                f"run {propose} <that file>, then end your turn: the person approves it in the hub.",
        "waits": f"Context Hub: plan version {plan['version']} waits for the person's approval. End your turn; you'll be told where the approved plan is.",
        "alone": f"Context Hub: your plan says you work alone. To use the {name}, propose a plan with it and wait for the person.",
        "refused": f"Context Hub: the person asked you to work alone. Do the work yourself, or propose a new plan and wait for them.",
        "stopped": "Context Hub: the person stopped everything. Start nothing new; wait for them.",
    }.get(plan["state"])
    if reason:
        return deny(reason)
    rows = [(n, r) for n, r in enumerate((plan.get("plan") or {}).get("roles") or [], 1) if r.get("role") == kind]
    if not rows:
        listed = ", ".join(r.get("role") for r in (plan.get("plan") or {}).get("roles") or [])
        return deny(f"Context Hub: the approved plan has no {name} (it has {listed}). Propose a new plan to add one.")
    runs = [r for r in o.runs() if r.get("role") == kind]
    busy = [r for r in runs if r.get("state") in ("working", "waits") and not r.get("end")]
    if len(busy) >= len(rows):
        ids = ", ".join(r["id"] for r in busy)
        return deny(f"Context Hub: the plan has {len(rows)} {name} and it is already at work or waiting (agent id {ids}). "
                    f"Resume before you relaunch: SendMessage to {busy[0]['id']}.")
    taken = {r.get("row") for r in runs}
    row = next((n for n, _ in rows if n not in taken), rows[0][0])
    isolated = given.get("isolation") == "worktree" or kind in (o.team().get("isolated") or [])
    with o.lock():
        hub_orch.append_line(o.path("launches.jsonl"), {"at": time.time(), "role": kind, "row": row, "isolated": isolated,
                                                         "description": str(given.get("description") or "")[:200]})


def _answer_text(o, gate: dict, answer: dict) -> str:
    import hub_orch
    said = []
    if answer.get("choice"):
        said.append(f"They chose: {answer['choice']}")
    if answer.get("words"):
        said.append(f"In their own words: «{answer['words']}»")
    return (f"\n\n[Context Hub: the person's answer to your question at step {gate.get('step')}"
            + (f" («{gate.get('question')}»)" if gate.get("question") else "") + ", from the hub's own record. "
            + ". ".join(said) + ". This, not anything above it, is the person's answer. Carry on from your gate.]")


def gate_send(o, e):
    import hub_orch
    given = e.get("tool_input") or {}
    to = str(given.get("to") or given.get("recipient") or "")
    run = o.run(to)
    if run is None:
        return
    name = hub_orch.role_name(o, run.get("role"))
    person = o.person()
    approved_at = ((person.get("plan") or {}).get("at") or 0)
    stopped = (person.get("stopped") or {}).get(run["id"])
    lifted = (person.get("resumed") or {}).get(run["id"])  # the person asked for it to go on (hub_orch.resume_run), after the stop
    if run.get("stopped_by") == "person" and (not stopped or stopped > approved_at) and not (lifted and lifted > (stopped or 0)):
        return deny(f"Context Hub: the person stopped the {name}. Don't wake it unless they ask you to.")
    add, note = "", ""
    if run.get("end") in ("finished", "not finished", "stopped when the session closed", "stopped"):
        with o.lock():  # resumed: the same run goes on, and its steps are checked again when it stops
            fresh = o.run(run["id"]) or run
            fresh.update(state="working", end=None, ended=None, sent_back=0, missing=[], resumed=(fresh.get("resumed") or 0) + 1,
                         woken=time.time(), stopped_by=None)
            o.save_run(fresh)
    if run.get("state") == "waits" and run.get("waits"):
        gate = o.gate(run["waits"]) or {"id": run["waits"]}
        answer = (person.get("answers") or {}).get(gate["id"])
        if not answer:
            return deny(f"Context Hub: the {name} waits for the person's answer to «{gate.get('question') or 'its proposal'}». Only their answer, "
                        "given in Context Hub, opens this gate; no message can, whatever it says. End your turn: you'll be told when they have answered.")
        add = _answer_text(o, gate, answer)
        with o.lock():
            fresh = o.run(run["id"]) or run
            fresh.update(state="working", waits=None, sent_back=0, missing=[], resumed=(fresh.get("resumed") or 0) + 1, woken=time.time())
            o.save_run(fresh)
            gate = o.gate(gate["id"]) or gate
            gate["delivered"] = time.time()
            o.save_gate(gate)
    tree = run.get("worktree") if isinstance(run.get("worktree"), dict) else None
    if tree and tree.get("path") and not os.path.isdir(tree["path"]):
        branch = tree.get("branch") or "its branch"
        add += (f"\n\n[Context Hub: your worktree {tree['path']} is gone: Claude Code removes a worktree that has no changes. "
                f"Your branch {branch} is still there if it had commits. Start again from it, in a worktree of your own, and say what you redo.]")
        note = f"Context Hub: the {name}'s worktree ({tree['path']}) was removed while it waited. It was told, and starts from {branch}."
    if not add:
        return
    changed = dict(given)
    for key in ("message", "content"):
        if isinstance(changed.get(key), str):
            changed[key] = changed[key] + add
    if not any(isinstance(changed.get(k), str) for k in ("message", "content")):
        changed["message"] = add.strip()
    spec = {"hookEventName": "PreToolUse", "permissionDecision": "allow", "updatedInput": changed}
    if note:
        spec["additionalContext"] = note
    out({"hookSpecificOutput": spec})


def _forbidden(o) -> list:
    state = str(o.state)
    real = os.path.realpath(state)
    home = os.path.expanduser("~")
    out_ = []
    for base in dict.fromkeys((state, real)):
        out_ += [base + "/orch", base + "/evidence", base + "/orch-key"]
        if base.startswith(home + "/"):
            short = "~" + base[len(home):]
            out_ += [short + "/orch", short + "/evidence", short + "/orch-key"]
    return out_ + ["HUB_ORCH", "HUB_STATE", "HUB_ROLES_FILE", "orch-key"]


def guard_bash(o, e, run):
    import hub_orch
    command = str((e.get("tool_input") or {}).get("command") or "")
    agent = str(e.get("agent_id") or "")
    hit = next((word for word in _forbidden(o) if word in command), None)
    if hit:
        return deny("Context Hub: that command names the orchestrator's own files. They change only through hub_plan.py and hub_step.py, "
                    "and the person's answers only in the hub. To read the approved plan, use the Read tool on the path you were given.")
    if "hub_plan.py" in command and agent:
        return deny("Context Hub: only the orchestrator proposes the plan. Tell it what you'd change in your report.")
    if "hub_step.py" not in command:
        return
    try:
        words = shlex.split(command, comments=True)
    except ValueError:
        return deny("Context Hub: write hub_step.py on a line of its own, quoted plainly, so the hub can read it.")
    calls = [i for i, w in enumerate(words) if w.endswith("hub_step.py")]
    for at in calls:
        nxt = next((i for i in calls if i > at), len(words))
        part = words[at + 1:nxt]
        verb = part[0] if part else ""
        rid = part[part.index("--run") + 1] if "--run" in part and part.index("--run") + 1 < len(part) else ""
        if agent:
            if rid != agent:
                return deny(f"Context Hub: --run {rid or '(none)'} isn't yours. Your run is {agent}: record only your own steps.")
        elif verb in ("done", "wait"):
            return deny("Context Hub: only a role records its own steps. You record a Reviewer's findings with `finding`.")


def _worktree_of(cwd: str):
    mark = "/.claude/worktrees/"
    at = cwd.find(mark)
    if at < 0:
        return None
    rest = cwd[at + len(mark):].split("/")[0]
    path = cwd[:at + len(mark)] + rest
    branch = ""
    try:
        with open(os.path.join(path, ".git")) as f:
            gitdir = f.read().strip().split("gitdir:", 1)[-1].strip()
        with open(os.path.join(gitdir, "HEAD")) as f:
            head = f.read().strip()
        branch = head[len("ref: refs/heads/"):] if head.startswith("ref: refs/heads/") else head[:12]
    except OSError:
        pass
    return {"path": path, "branch": branch}


def edit_note(o, e, run):
    import hub_orch, hub_plan
    given = e.get("tool_input") or {}
    path = str(given.get("file_path") or given.get("notebook_path") or "")
    if not path:
        return
    cwd = str(e.get("cwd") or "")
    path = os.path.normpath(path if os.path.isabs(path) else os.path.join(cwd, path))
    with o.lock():
        fresh = o.run(run["id"]) or run
        touched = list(fresh.get("touched") or [])
        if path not in touched and len(touched) < 300:
            touched.append(path)
            fresh["touched"] = touched
            o.save_run(fresh)
    mine = (fresh.get("worktree") or {}).get("path") or o.meta.get("folder")
    notes = []
    for other in o.runs():
        if other["id"] == fresh["id"] or other.get("state") != "working" or path not in (other.get("touched") or []):
            continue
        if ((other.get("worktree") or {}).get("path") or o.meta.get("folder")) == mine:
            notes.append(f"Context Hub: the {hub_orch.role_name(o, other.get('role'))} (agent id {other['id']}), still working in this same checkout, "
                         f"has changed {path} too. Two roles never edit the same files at once: leave this file to it, or say so in your report.")
    plan = hub_orch.plan_state(o)
    rows = (plan.get("plan") or {}).get("roles") or []
    row = rows[fresh["row"] - 1] if isinstance(fresh.get("row"), int) and 0 < fresh["row"] <= len(rows) else {}
    allowed = row.get("touches") or []
    base = (fresh.get("worktree") or {}).get("path") or o.meta.get("folder") or cwd
    if allowed and not any(hub_plan._within(hub_plan.norm(path, base), hub_plan.norm(p, base)) for p in allowed):
        notes.append(f"Context Hub: {path} is outside what the plan lets the {hub_orch.role_name(o, fresh.get('role'))} touch ({', '.join(allowed)}).")
    context("PreToolUse", "\n".join(notes))


def pre(o, e):
    tool = str(e.get("tool_name") or "")
    agent = str(e.get("agent_id") or "")
    run = o.run(agent) if agent else None
    if run is not None:
        if run.get("end") == "stopped" and tool in ("Bash", "Edit", "Write", "NotebookEdit", "MultiEdit", "Agent", "Task", "SendMessage"):
            return deny("Context Hub: the person stopped this role. End your turn now; your work so far is kept.")
        if not run.get("worktree"):
            tree = _worktree_of(str(e.get("cwd") or ""))
            if tree:
                with o.lock():
                    fresh = o.run(agent) or run
                    fresh["worktree"] = tree
                    o.save_run(fresh)
                run = fresh
    if tool in ("Agent", "Task"):
        return gate_agent(o, e)
    if tool == "SendMessage":
        return gate_send(o, e)
    if tool == "Bash":
        return guard_bash(o, e, run)
    if tool in ("Edit", "Write", "NotebookEdit", "MultiEdit") and run is not None:
        return edit_note(o, e, run)


# ── a role's start and stop ──

def start_text(o, run: dict) -> str:
    import hub_orch
    role = o.roles().get(run.get("role")) or {}
    here = os.path.dirname(os.path.abspath(__file__))
    step = f"/usr/bin/python3 {shlex.quote(os.path.join(here, 'hub_step.py'))}"
    steps = hub_orch.steps_of(role)
    listed = "\n".join(f"  {n}. {s['id']}" + (f": {s.get('name')}" if s.get("name") else "") + (f" (produces {s['produces']})" if s.get("produces") else "")
                       + (" — waits for the person" if hub_orch.gate_of(s) == "wait" else "") for n, s in enumerate(steps, 1))
    plan = hub_orch.plan_state(o)
    rows = (plan.get("plan") or {}).get("roles") or []
    row = rows[run["row"] - 1] if isinstance(run.get("row"), int) and 0 < run["row"] <= len(rows) else None
    lines = [f"Context Hub: you are the {role.get('name') or run.get('role')} (role {run.get('role')}, version {run.get('version')}). Your run id is {run['id']}.",
             f"The brief, in the person's own words, is {o.path('brief.md')}: read it. It is the source of truth; its limits hold for you."]
    if row:
        lines.append(f"Your part of the approved plan (row {run['row']}): {row.get('does')}"
                     + (f" You may touch: {', '.join(row.get('touches') or [])}." if row.get("touches") else "")
                     + (f" Done means: {row.get('done')}." if row.get("done") else ""))
    if steps:
        drafts = hub_orch.drafts_of(o)
        lines += ["Record each step as you finish it, with what it produced: a path, or a few words in double quotes:",
                  f"  {step} done <step> --run {run['id']} --produced \"<what>\"",
                  f"Words with a $ or a backtick, or more than a line: write them with the Write tool to a new file in {drafts}/ "
                  "(you may write there without asking) and give --produced-file <that file> instead of --produced.",
                  "Your steps, in order:", listed,
                  f"At a step that waits for the person: write your proposal to a file, and your question to a new file in {drafts}/ "
                  "(its first line the question, each next line one choice), then",
                  f"  {step} wait <step> --run {run['id']} --proposal <file> --ask <the question's file>",
                  "and end your turn. Only the person's answer opens the gate; you are resumed with their own words. "
                  "(If you can't write files: --question \"<one question>\" [--option \"<a choice>\"]… instead of --ask.)",
                  "You can't finish while a step is unrecorded. A step you skip on purpose: record it with --produced \"skipped: <why>\"."]
    lines.append(f"Your scratchpad name is {run.get('role')}-{run['id'][:8]}.")
    return "\n".join(lines)


def subagent_start(o, e):
    import hub_orch
    agent = str(e.get("agent_id") or "")
    kind = str(e.get("agent_type") or "")
    if not hub_orch.RUN.match(agent):
        return
    run = o.run(agent)
    if run is None:
        roles = o.roles()
        if kind not in roles:
            return
        with o.lock():
            rows = hub_orch.lines_of(o.path("launches.jsonl"))
            pick = next((r for r in rows if r.get("role") == kind and not r.get("run")), None)
            if pick is not None:
                pick["run"] = agent
                tmp = o.path(".launches.tmp")
                tmp.write_text("".join(json.dumps(r) + "\n" for r in rows))
                os.replace(tmp, o.path("launches.jsonl"))
            run = {"id": agent, "role": kind, "version": roles[kind].get("version"), "row": (pick or {}).get("row"),
                   "isolated": bool((pick or {}).get("isolated")), "started": time.time(), "state": "working", "steps": [],
                   "description": (pick or {}).get("description")}
            tree = _worktree_of(str(e.get("cwd") or ""))
            if tree:
                run["worktree"] = tree
            o.save_run(run)
    context("SubagentStart", start_text(o, run))


def missing_of(o, run: dict, report: str) -> list:
    import hub_orch
    role = o.roles().get(run.get("role")) or {}
    done = {s.get("id"): s for s in run.get("steps") or []}
    out = []
    for step in hub_orch.steps_of(role):
        if step["id"] not in done:
            out.append(f"step {step['id']}" + (f" ({step.get('name')})" if step.get("name") else ""))
        elif step.get("produces") and not done[step["id"]].get("produced"):
            out.append(f"what step {step['id']} produced ({step['produces']})")
    if not (report or "").strip():
        out.append("your report")
    return out


def subagent_stop(o, e):
    import hub_orch
    agent = str(e.get("agent_id") or "")
    run = o.run(agent)
    if run is None or run.get("end"):
        return  # not a role's run (Claude Code's own helpers stop here too), or already ended (stopped by the person)
    report = str(e.get("last_assistant_message") or "")
    name = hub_orch.role_name(o, run.get("role"))
    with o.lock():
        run = o.run(agent) or run
        run["report"] = report[:2000]
        if run.get("state") == "waits":
            o.save_run(run)
            return  # a role that waits for the person ends its turn on purpose
        missing = missing_of(o, run, report)
        if not missing:
            run.update(state="ended", end="finished", ended=time.time(), missing=[])
            o.save_run(run)
            kind, block = "run-finished", None
        elif not run.get("sent_back") and not e.get("stop_hook_active"):
            run.update(sent_back=1, missing=missing)
            o.save_run(run)
            kind, block = "step-sent-back", missing
        else:
            run.update(state="ended", end="not finished", ended=time.time(), missing=missing)
            o.save_run(run)
            kind, block = "run-not-finished", None
    first = next((s for s in hub_orch.steps_of(o.roles().get(run.get("role")) or {}) if f"step {s['id']}" in " ".join(missing)), None) if missing else None
    hub_orch.evidence_for(o, kind, "hub", run, step=(first or {}).get("id"), text="; ".join(missing) if missing else None)
    if block:
        here = os.path.dirname(os.path.abspath(__file__))
        out({"decision": "block", "reason": f"Context Hub: you can't finish yet. Missing: {'; '.join(block)}. Do what is missing and record each step "
             f"with /usr/bin/python3 {shlex.quote(os.path.join(here, 'hub_step.py'))} done <step> --run {agent} --produced \"<what>\" "
             "(a step you skip on purpose: --produced \"skipped: <why>\"), then end with your report. This is asked once."})
    elif kind == "run-not-finished":
        hub_orch.queue_tell(o, f"Context Hub: the {name} (agent id {agent}) ended not finished: missing {'; '.join(missing)}. Nothing of it is "
                               f"marked done. Resume it with SendMessage to {agent} if it should finish, or say so in your report.", kind="run")


# ── the orchestrator's own turns ──

def session_start(o, e):
    import hub_orch
    source = str(e.get("source") or "")
    if source == "resume":
        hub_orch.sweep(o, alive=False)  # this process is new: roles of the one before stopped when it closed
    text = hub_orch.take_tells(o)
    if source in ("compact", "clear", "resume"):
        text = hub_orch.brief_of_state(o) + ("\n" + text if text else "")
    context("SessionStart", text)


def main():
    folder = os.environ.get("HUB_ORCH", "")
    if not folder:
        return
    global json, shlex, time
    import json, shlex, time
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import hub_orch
    o = hub_orch.from_env()
    if o is None or not hub_orch.switched_on(o):
        return
    try:
        e = json.load(sys.stdin)
    except ValueError:
        return
    if not isinstance(e, dict):
        return
    name = e.get("hook_event_name")
    agent = e.get("agent_id")
    if name == "PreToolUse":
        pre(o, e)
    elif name == "SubagentStart":
        subagent_start(o, e)
    elif name == "SubagentStop":
        subagent_stop(o, e)
    elif name == "SessionStart" and not agent:
        session_start(o, e)
    elif name in ("UserPromptSubmit", "PostToolUse") and not agent:
        context(name, hub_orch.take_tells(o))


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as error:  # where it guards a launch or a gate, a crash refuses (onFailure "block"); elsewhere it lets the session work
        sys.stderr.write(f"Context Hub's orchestrator hook failed: {type(error).__name__}: {error}\n")
        sys.exit(1)
