"""A made-up session whose prompts changed files, for the "what each prompt changed" checks (hub_turns.py).
Its transcript is in Claude Code's own shapes (December 2026): an Edit's result carries structuredPatch, a Write that
made a file says "create", and a subagent's edits are in its own transcript beside the session's. Every name is invented.

  #1 "Add a friendly empty state": an Edit with its patch, a Write that makes a file, and `npm test` (may write)
  #2 "What does this page do?": reads and `git status` only, so it changed nothing
  #3 "Rename the helper and tidy the settings": a MultiEdit with no patch (rebuilt from what was sent), an Edit that
     failed (not counted), an Edit to .env (named, never shown), a Write that makes a file down a long path (its
     name must stay whole however narrow the pane), and a helper that edits a file with its patch
  #4 "Thanks": nothing

lines(root): the transcript. write(record, root): it and the helper's transcript beside it.
"""
import json

from crew_fixture import back, claude, res, stamp, text, use, you

EXPECT = {1: {"files": 2, "added": 7, "removed": 1, "shell": True}, 3: {"files": 4, "added": 6, "removed": 5, "shell": False}}
LONG = "src/features/billing/subscriptions/components/settings/notifications/PlanRenewalReminderPreferences.tsx"


def lines(root):
    empty, css, cfg, env = f"{root}/src/plans/empty.tsx", f"{root}/src/plans/empty.css", f"{root}/src/settings.ts", f"{root}/.env"
    patch = [{"oldStart": 12, "oldLines": 3, "newStart": 12, "newLines": 6, "lines": ["   return (", "-    <p>No plans.</p>", "+    <Empty", '+      title="No plans yet"', '+      action="Add your first plan"', "+    />", "   );"]}]
    return [
        you(900, "Add a friendly empty state to the plans page"),
        claude(895, [use("e1", "Edit", {"file_path": empty, "old_string": "    <p>No plans.</p>", "new_string": '    <Empty\n      title="No plans yet"\n      action="Add your first plan"\n    />'})]),
        back(894, [res("e1", "The file has been updated.")], {"filePath": empty, "oldString": "    <p>No plans.</p>", "newString": "…", "originalFile": None, "structuredPatch": patch, "userModified": False, "replaceAll": False}),
        claude(890, [use("w1", "Write", {"file_path": css, "content": ".empty {\n  padding: 24px;\n}\n"})]),
        back(889, [res("w1", "File created successfully.")], {"type": "create", "filePath": css, "content": ".empty {\n  padding: 24px;\n}\n", "structuredPatch": [], "originalFile": None}),
        claude(885, [use("b1", "Bash", {"command": "npm test", "description": "Run the tests"})]),
        back(880, [res("b1", "12 passed")]),
        claude(878, [text("Done: the plans page has a friendly empty state.")]),
        you(800, "What does this page do?"),
        claude(795, [use("r1", "Read", {"file_path": empty})]),
        back(794, [res("r1", "…")]),
        claude(790, [use("b2", "Bash", {"command": "git status && git log --oneline -3", "description": "Look at the branch"})]),
        back(789, [res("b2", "clean")]),
        claude(785, [text("It lists your plans.")]),
        you(700, "Rename the helper and tidy the settings"),
        claude(695, [use("m1", "MultiEdit", {"file_path": cfg, "edits": [{"old_string": "const a = 1", "new_string": "const limit = 1"}, {"old_string": "const b = 2\nconst c = 3", "new_string": "const pageSize = 20"}]})]),
        back(694, [res("m1", "Applied 2 edits.")]),
        claude(690, [use("e2", "Edit", {"file_path": cfg, "old_string": "nothing like this", "new_string": "x"})]),
        back(689, [res("e2", "String to replace not found in file.", True)]),
        claude(685, [use("e3", "Edit", {"file_path": env, "old_string": "TOKEN=old", "new_string": "TOKEN=new"})]),
        back(684, [res("e3", "The file has been updated.")], {"filePath": env, "structuredPatch": [{"oldStart": 1, "oldLines": 1, "newStart": 1, "newLines": 1, "lines": ["-TOKEN=old", "+TOKEN=new"]}]}),
        claude(683, [use("w2", "Write", {"file_path": f"{root}/{LONG}", "content": "export const PlanRenewalReminderPreferences = () => null;\nexport default PlanRenewalReminderPreferences;\n"})]),
        back(682, [res("w2", "File created successfully.")], {"type": "create", "filePath": f"{root}/{LONG}", "content": "export const PlanRenewalReminderPreferences = () => null;\nexport default PlanRenewalReminderPreferences;\n", "structuredPatch": [], "originalFile": None}),
        claude(680, [use("ag1", "Agent", {"description": "Rename the helper", "subagent_type": "general-purpose", "prompt": "Rename fmt to formatDate."})]),
        back(640, [res("ag1", "Renamed fmt to formatDate.")], {"status": "completed", "agentId": "agrename"}),
        claude(635, [text("Renamed and tidied.")]),
        you(600, "Thanks"),
        claude(595, [text("Any time.")]),
    ]


def helper_lines(root):
    util = f"{root}/src/util.ts"
    patch = [{"oldStart": 3, "oldLines": 1, "newStart": 3, "newLines": 1, "lines": ["-export const fmt = (d) => d.toISOString()", "+export const formatDate = (d) => d.toISOString()"]}]
    side = lambda line: {**line, "isSidechain": True}
    return [side(you(679, "go")), side(claude(670, [use("x1", "Edit", {"file_path": util, "old_string": "fmt", "new_string": "formatDate"})])),
            side(back(669, [res("x1", "The file has been updated.")], {"filePath": util, "structuredPatch": patch})), side(claude(660, [text("Renamed.")]))]


def write(record, root):
    record.mkdir(parents=True, exist_ok=True)
    (record / "transcript.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines(root)))
    sub = record / "transcript" / "subagents"
    sub.mkdir(parents=True, exist_ok=True)
    (sub / "agent-agrename.meta.json").write_text(json.dumps({"agentType": "general-purpose", "toolUseId": "ag1", "finished": True}))
    (sub / "agent-agrename.jsonl").write_text("".join(json.dumps(line) + "\n" for line in helper_lines(root)))


def plain(record, title):
    """A session that only talked: no prompt of it changed a file."""
    record.mkdir(parents=True, exist_ok=True)
    (record / "transcript.jsonl").write_text("".join(json.dumps(l) + "\n" for l in [you(300, f"Explain the {title.lower()} page"), claude(290, [text("It shows prices.")])]))
