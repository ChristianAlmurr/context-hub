"""A made-up session that ran one of everything beside itself, for the crew checks (hub_agents.crew, ui/crew.js).
Its transcript is written line by line in Claude Code's own shapes, as found in real transcripts (December 2026):
your prompts with their origin, slash commands, an answer, an interrupt, a summary, a message from another session, a
picture; subagents (one done, one in the background still working), a workflow with phases and a journal, background
commands (one running, one done, one failed), a monitor, a loop pacing itself (ScheduleWakeup), a timer (CronCreate),
a message to an agent, and a goal checked twice. Nothing here is anyone's: every name and task is invented.

lines(): the transcript. write(record, ...): it and the folders beside it (subagents, the workflow's journal).
"""
import json
from datetime import datetime, timezone
from pathlib import Path

NOW = datetime.now(timezone.utc).timestamp()
RUN = "wf_test-crew-1"
FLOW_AGENTS = [("a1bugs", "bugs", "Review", "result"), ("a2layout", "layout", "Review", None), ("a3access", "access", "Review", None)]


def stamp(ago):
    return datetime.fromtimestamp(NOW - ago, timezone.utc).isoformat().replace("+00:00", "Z")


def use(id_, name, given):
    return {"type": "tool_use", "id": id_, "name": name, "input": given}


def res(id_, content, is_error=False):
    return {"type": "tool_result", "tool_use_id": id_, "content": content, **({"is_error": True} if is_error else {})}


def you(ago, content, kind="human", **extra):
    return {"type": "user", "timestamp": stamp(ago), "uuid": f"u{ago}", "origin": {"kind": kind}, "message": {"role": "user", "content": content}, **extra}


def back(ago, blocks, outcome=None):
    line = {"type": "user", "timestamp": stamp(ago), "message": {"role": "user", "content": blocks}}
    if outcome is not None:
        line["toolUseResult"] = outcome
    return line


def claude(ago, blocks, model="claude-opus-5-5"):
    return {"type": "assistant", "timestamp": stamp(ago), "message": {"role": "assistant", "model": model, "content": blocks}}


def text(words):
    return {"type": "text", "text": words}


def notice(ago, task, status, summary):
    body = f"<task-notification>\n<task-id>{task}</task-id>\n<status>{status}</status>\n<summary>{summary}</summary>\n</task-notification>"
    return {"type": "queue-operation", "operation": "enqueue", "timestamp": stamp(ago), "content": body}


SCRIPT = """export const meta = {
  name: 'review-changes',
  description: 'Review the change, then verify each finding',
  phases: [{ title: 'Review' }, { title: 'Verify' }],
}
"""
GOAL = "The Brief page passes every check"
PICTURE = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYPgPAAEDAQAIicLsAAAAAElFTkSuQmCC"}}


def lines(alive_work=True):
    """The transcript, oldest first. With alive_work, the background helpers are still going (no notice yet)."""
    out = [
        you(1500, "Redesign the Brief page so it reads well on a phone"),
        claude(1495, [text("I'll look around first."), use("ag1", "Agent", {"description": "Find every place Brief renders", "subagent_type": "Explore", "prompt": "Find every file that draws the Brief page."})]),
        back(1400, [res("ag1", "Brief renders in 6 places: brief.js (4), app.js (1), hub_brief.py (1).")], {"status": "completed", "agentId": "agexplore1"}),
        claude(1390, [use("r1", "Read", {"file_path": "/example/ui/brief.js"})]),
        back(1389, [res("r1", "…")]),
        you(1300, [PICTURE, text("Here is how it looks on my phone right now")]),
        claude(1290, [use("q1", "AskUserQuestion", {"questions": [{"question": "Keep the playbook tab?", "header": "Playbook", "options": [{"label": "Keep it"}, {"label": "Fold it into Brief"}]}]})]),
        back(1250, [res("q1", 'User has answered your questions: "Keep the playbook tab?"="Keep it".')], {"answers": {"Keep the playbook tab?": "Keep it"}}),
        claude(1240, [use("e1", "Edit", {"file_path": "/example/ui/brief.js"}), use("e2", "Edit", {"file_path": "/example/ui/app.css"})]),
        back(1239, [res("e1", "ok"), res("e2", "ok")]),
        you(1200, "<command-name>/goal</command-name>\n            <command-message>goal</command-message>\n            <command-args>" + GOAL + "</command-args>"),
        you(1199, "<local-command-stdout>Goal set</local-command-stdout>"),
        {"type": "user", "timestamp": stamp(1100), "isMeta": True, "hookText": True, "message": {"role": "user", "content": f"Stop hook feedback:\n[{GOAL}]: Not met yet: the layout test fails at 320 px."}},
        you(1000, "[Request interrupted by user]"),
        you(990, "Use the review workflow on what you changed"),
        claude(985, [use("wf1", "Workflow", {"script": SCRIPT})]),
        back(984, [res("wf1", f"Workflow launched in background. Task ID: wtask1")], {"status": "async_launched", "taskId": "wtask1", "taskType": "local_workflow", "workflowName": "review-changes", "runId": RUN, "summary": "Review the change, then verify each finding"}),
        claude(980, [use("b1", "Bash", {"command": "python3 tests/brief_check.py", "description": "Run the Brief checks", "run_in_background": True})]),
        back(979, [res("b1", "Command running in background with ID: btask1.")], {"backgroundTaskId": "btask1"}),
        claude(975, [use("b2", "Bash", {"command": "python3 tests/theme_check.py", "description": "Run the theme checks", "run_in_background": True})]),
        back(974, [res("b2", "Command running in background with ID: btask2.")], {"backgroundTaskId": "btask2"}),
        claude(970, [use("b3", "Bash", {"command": "python3 tests/browser_tests.py", "description": "Run the browser tests", "run_in_background": True})]),
        back(969, [res("b3", "Command running in background with ID: btask3.")], {"backgroundTaskId": "btask3"}),
        claude(965, [use("m1", "Monitor", {"command": "until curl -s localhost:9999; do sleep 2; done", "description": "Wait for the test hub to answer", "timeout_ms": 1800000})]),
        back(964, [res("m1", "Monitor started (task mtask1).")], {"taskId": "mtask1", "timeoutMs": 1800000}),
        notice(900, "btask2", "completed", 'Background command "Run the theme checks" completed (exit code 0)'),
        notice(880, "btask3", "failed", 'Background command "Run the browser tests" failed with exit code 1'),
        {"type": "user", "timestamp": stamp(860), "isCompactSummary": True, "message": {"role": "user", "content": "This session is being continued from a previous conversation that ran out of context."}},
        you(800, "Another Claude session sent a message: <cross-session-message from-name=\"Docs\">The guide needs the new screenshots</cross-session-message>", kind="peer"),
        you(700, "<command-name>/loop</command-name>\n            <command-message>loop</command-message>\n            <command-args>watch CI and fix what breaks</command-args>"),
        claude(695, [use("w1", "ScheduleWakeup", {"delaySeconds": 600, "reason": "CI takes about ten minutes", "prompt": "watch CI and fix what breaks"})]),
        back(694, [res("w1", "Next wakeup scheduled.")], {"scheduledFor": (NOW - 94) * 1000}),
        you(90, "watch CI and fix what breaks", kind="scheduled"),
        claude(85, [use("w2", "ScheduleWakeup", {"delaySeconds": 840, "reason": "CI is running again; one check then", "prompt": "watch CI and fix what breaks"})]),
        back(84, [res("w2", "Next wakeup scheduled.")], {"scheduledFor": (NOW + 756) * 1000}),
        claude(80, [use("c1", "CronCreate", {"cron": "0 9 * * 1", "prompt": "Summarise last week's sessions", "recurring": True})]),
        back(79, [res("c1", "Scheduled recurring job job77.")], {"id": "job77", "humanSchedule": "Every Monday at 09:00", "recurring": True, "nextFireAt": (NOW + 86400) * 1000}),
        claude(70, [use("s1", "SendMessage", {"to": "agbg1", "summary": "Also check the empty state", "message": "Also check the empty state."})]),
        back(69, [res("s1", "ok")], {"success": True}),
        {"type": "user", "timestamp": stamp(60), "isMeta": True, "hookText": True, "message": {"role": "user", "content": f"Stop hook feedback:\n[{GOAL}]: Not met yet: 2 tests still fail."}},
        you(50, "<bash-input>git status</bash-input>"),
        you(40, "Also make the empty state friendlier"),
        claude(35, [use("ag2", "Agent", {"description": "Rewrite the empty state", "subagent_type": "general-purpose", "prompt": "Rewrite the Brief page's empty state.", "run_in_background": True})]),
        back(34, [res("ag2", "Async agent launched.")], {"status": "async_launched", "agentId": "agbg1"}),
        claude(10, [use("r2", "Read", {"file_path": "/example/ui/brief.js"})]),
    ]
    if not alive_work:
        out += [notice(5, "btask1", "completed", 'Background command "Run the Brief checks" completed (exit code 0)'), notice(4, "mtask1", "completed", "Monitor ended"),
                notice(3, "wtask1", "completed", "Workflow review-changes finished"), notice(2, "agbg1", "completed", "Agent finished")]
    return out


def agent_lines(steps, said="Working on it.", results=False):
    """A subagent's transcript: each step a tool call, and with results its answer (an edit's, so it counts as changed)."""
    out = [{"type": "user", "timestamp": stamp(30), "isSidechain": True, "message": {"role": "user", "content": "go"}}]
    for i, (tool, given) in enumerate(steps):
        out.append({"type": "assistant", "timestamp": stamp(29 - i), "isSidechain": True, "message": {"role": "assistant", "model": "claude-sonnet-5-5", "content": [use(f"x{i}", tool, given)]}})
        if results:
            out.append({**back(29 - i, [res(f"x{i}", "ok")]), "isSidechain": True})
    out.append({"type": "assistant", "timestamp": stamp(5), "isSidechain": True, "message": {"role": "assistant", "model": "claude-sonnet-5-5", "content": [text(said)]}})
    return out


def write(record: Path, alive_work=True):
    """The transcript at record/transcript.jsonl, its subagents and the workflow beside it, as Claude Code lays them out."""
    record.mkdir(parents=True, exist_ok=True)
    (record / "transcript.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines(alive_work)))
    sub = record / "transcript" / "subagents"
    sub.mkdir(parents=True, exist_ok=True)
    (sub / "agent-agexplore1.meta.json").write_text(json.dumps({"agentType": "Explore", "toolUseId": "ag1", "finished": True, "model": "claude-haiku-5-5"}))
    (sub / "agent-agexplore1.jsonl").write_text("".join(json.dumps(l) + "\n" for l in agent_lines([("Grep", {"pattern": "brief"})], "Brief renders in 6 places.")))
    (sub / "agent-agbg1.meta.json").write_text(json.dumps({"agentType": "general-purpose", "toolUseId": "ag2", "model": "claude-sonnet-5-5"}))
    (sub / "agent-agbg1.jsonl").write_text("".join(json.dumps(l) + "\n" for l in agent_lines([("Read", {"file_path": "/example/ui/brief.js"}), ("Edit", {"file_path": "/example/ui/brief.js", "old_string": "Nothing here", "new_string": "Nothing yet\nYour brief shows here"}), ("Grep", {"pattern": "empty"}), ("Bash", {"command": "python3 tests/brief_check.py"})], "Rewriting the empty state.", results=True)))
    flow = sub / "workflows" / RUN
    flow.mkdir(parents=True, exist_ok=True)
    journal = [{"type": "launched"}]
    for agent, label, phase, done in FLOW_AGENTS:
        journal.append({"type": "started", "agentId": agent, "label": label, "phase": phase})
        (flow / f"agent-{agent}.meta.json").write_text(json.dumps({"agentType": "workflow-subagent", "description": label, "workflowPhase": phase, "model": "claude-sonnet-5-5"}))
        (flow / f"agent-{agent}.jsonl").write_text("".join(json.dumps(l) + "\n" for l in agent_lines([("Read", {"file_path": f"/example/ui/{label}.js"}), ("Grep", {"pattern": label})], f"Checking {label}.")))
    journal.append({"type": "result", "agentId": "a1bugs", "result": "**2 findings.** The Brief card loses its title when the list is empty."})
    if not alive_work:
        journal += [{"type": "result", "agentId": "a2layout", "result": "Layout holds at 320 px."}, {"type": "result", "agentId": "a3access", "result": "Focus order is right."}]
    (flow / "journal.jsonl").write_text("".join(json.dumps(l) + "\n" for l in journal))
