"use strict";
// Made-up content for the mock-up. No real project, person or number: the sample facts are not a spec for data.
const PROJECTS = [
  { name: "tidepool", c: 4, line: "1 session with a team", lessons: 64 },
  { name: "atlas-notes", c: 1, line: "1 session working", lessons: 118 },
  { name: "ferry-times", c: 2, line: "Last active yesterday", lessons: 37 },
  { name: "quartz-ledger", c: 5, line: "Last active 3 days ago", lessons: 82 },
];

// A role's mark: a 5×5 pixel glyph, drawn like a project's mark but in ink, because colour is a project's.
const ROLE_GLYPH = {
  orchestrator: "2,0 2,1 0,2 1,2 2,2 3,2 4,2 2,3 2,4",
  designer: "0,0 1,0 2,0 3,0 4,0 0,2 1,2 3,2 4,2 0,3 1,3 3,3 4,3 0,4 1,4 3,4 4,4",
  coder: "1,1 3,1 0,2 4,2 1,3 3,3 2,0 2,4",
  researcher: "1,0 2,0 0,1 3,1 0,2 3,2 1,3 2,3 3,3 4,4",
  reviewer: "4,0 4,1 3,2 0,2 2,3 1,3 1,4",
  plain: "0,0 4,0 0,4 4,4 2,2",
};

const ROLES = [
  { id: "designer", name: "Designer", draft: true, version: 3,
    when: "Something a person will see or touch has to be worked out before it is built.",
    cares: "Someone new understands the screen in five seconds and knows what to do next. One thing leads. Every state is designed, not left over. It looks like one hand made it, together with what is already there.",
    steps: [
      { name: "Understand the need", doIt: "Read the brief and the pages it touches. Say back in two lines what is wanted and for whom.", makes: "The need, in two lines", gate: "go" },
      { name: "Research patterns", doIt: "Look at how three good products solve it. Keep what fits here and say what doesn’t.", makes: "A short record: studied, taken, rejected", skill: "pattern-research", gate: "go" },
      { name: "Offer directions", doIt: "Draw at least two real directions as small mock-ups in one file. Say which you would pick and why.", makes: "directions.html, with a recommendation", gate: "wait", gateNote: "It stops with the two directions. Your answer, in your own words, goes back to the same Designer." },
      { name: "Design every state", doIt: "Take the chosen direction to high fidelity: loading, one item, very many, long names, slow, failed, offline, finished.", makes: "mock-up.html", skill: "interface-craft", gate: "go" },
      { name: "Check accessibility, widths and motion", doIt: "Keyboard, focus, names, contrast; 320 to wide; reduced motion. Fix what fails.", makes: "A list of what was checked and what was fixed", skill: "access-check", gate: "go" },
      { name: "Hand over", doIt: "Give the next role the mock-up file and a short list of decisions. Never a summary in place of the file.", makes: "mock-up.html and decisions.md", gate: "go" },
    ],
    done: ["A mock-up that opens by itself, with every state", "A list of decisions, each with its reason", "What was checked, and what is still open"],
    skills: [
      { id: "interface-craft", mode: "always", words: 1900 },
      { id: "pattern-research", mode: "step", step: 1 },
      { id: "access-check", mode: "step", step: 4 },
      { id: "motion-rules", mode: "may" },
    ],
    model: "Opus 5.5", effort: "High", tools: "All tools", size: 46, ran: "Ran 6 times in the last two weeks", pix: "dd|dddd" },
  { id: "coder", name: "Coder", draft: true, version: 2,
    when: "Code has to be written or changed, and it can be tested by itself.",
    cares: "The smallest change that does the job. It reads before it writes, tests its own work, and looks at its own diff before it says done.",
    steps: [
      { name: "Read the code and memory", doIt: "Read the files the brief names and search project memory for traps and decisions about them.", makes: "What it found that matters", gate: "go" },
      { name: "Plan", doIt: "Say which files change and how it will be tested.", makes: "A plan of a few lines", gate: "wait", gateNote: "Only when the plan is large: more than five files, or anything that can’t be undone. Otherwise it carries on." },
      { name: "Build", doIt: "Make the change in its own worktree. Follow the mock-up file, not a summary of it.", makes: "Commits on its branch", gate: "go" },
      { name: "Test", doIt: "Run the tests it touched and the ones the brief names. Add one for what it built.", makes: "The test run, pasted", gate: "go" },
      { name: "Check its own diff", doIt: "Read the whole diff once as a stranger would. Take out what the brief didn’t ask for.", makes: "The diff, and what it removed", gate: "go" },
    ],
    done: ["Tests pass, with the run shown", "Its own diff read and trimmed", "What it didn’t do, and why"],
    skills: [{ id: "repo-tests", mode: "may" }],
    model: "Opus 5.5", effort: "Medium", tools: "All tools", size: 31, ran: "Ran 9 times in the last two weeks", pix: "d|ddd" },
  { id: "researcher", name: "Researcher", draft: true, version: 1,
    when: "A question has to be answered from sources before anyone decides or builds.",
    cares: "An answer you can check. Several sources that disagree are worth more than one that agrees. It says how sure it is and what nobody knows.",
    steps: [
      { name: "Agree the question", doIt: "Write the question in one sentence and what a good answer would let you decide.", makes: "The question, agreed", gate: "wait", gateNote: "It stops until you agree the question is the right one." },
      { name: "Gather several sources", doIt: "At least three that don’t copy each other. Prefer the original over a retelling.", makes: "sources.md, each with its link", skill: "source-check", gate: "go" },
      { name: "Challenge them", doIt: "Look for what contradicts the first answer. Say which source is weakest and why.", makes: "What disagrees, and with what", gate: "go" },
      { name: "Answer", doIt: "The answer, its sources, how sure it is, and what is unknown.", makes: "answer.md", gate: "go" },
    ],
    done: ["An answer with its sources", "How sure it is, in words", "What is still unknown"],
    skills: [{ id: "source-check", mode: "step", step: 1, missing: true }],
    model: "Default", effort: "Default", tools: "Reads and searches; writes only its own files", size: 22, ran: "Hasn’t run yet", pix: "d|ddd", missing: 1 },
  { id: "reviewer", name: "Reviewer", draft: true, version: 1,
    when: "Work is finished and has to be checked by someone who didn’t do it.",
    cares: "It gets the request, what “done” means and the result, never the builder’s reasoning. It tries to break the work and changes nothing.",
    steps: [
      { name: "Read the brief and its “done”", doIt: "Only the brief and the result. Not how it was built.", makes: "The list it will check against", gate: "go" },
      { name: "Run every check", doIt: "Tests, the page itself at each width, the states the brief names.", makes: "Each check with its result", gate: "go" },
      { name: "Try to break it", doIt: "Empty, very long, offline, twice at once, the wrong order.", makes: "What broke, with how to see it", gate: "go" },
      { name: "Report", doIt: "Findings, worst first. No fixes.", makes: "review.md", gate: "go" },
    ],
    done: ["Every check run, with its result", "Findings a builder can act on", "Nothing changed"],
    skills: [],
    model: "Fable 5.2", effort: "High", tools: "Reads and runs; no write tools", size: 18, ran: "Ran 7 times in the last two weeks", pix: "dddd" },
];
const AGENT_FILES = [
  { name: "release-notes", from: "~/.claude/agents", when: "Writes release notes from merged pull requests." },
  { name: "db-migrator", from: "tidepool/.claude/agents", when: "Writes and checks database migrations." },
];

const SKILLS = [
  { id: "interface-craft", from: "Yours", what: "Exact spacing, type and states for a screen.", words: 1900 },
  { id: "pattern-research", from: "Yours", what: "Study how real products solve a screen before designing it.", words: 1200 },
  { id: "motion-rules", from: "Yours", what: "When motion helps, how long, and what reduced motion gets.", words: 800 },
  { id: "plain-words", from: "Yours", what: "Interface copy in plain words that say what happens next.", words: 950 },
  { id: "repo-tests", from: "tidepool", what: "How this project’s tests are run, and which are slow.", words: 400 },
  { id: "settings-pages", from: "tidepool", what: "How a settings page is built here: saves by itself, says Saved.", words: 520 },
  { id: "access-check", from: "Plugins", what: "Keyboard, focus, names and contrast against WCAG 2.2.", words: 2400, plugin: "better-a11y" },
  { id: "chart-rules", from: "Plugins", what: "Pick a chart, its colours and its labels.", words: 3100, plugin: "dataviz" },
  { id: "api-reference", from: "Plugins", what: "Model ids, limits and prices, looked up, not remembered.", words: 5200, plugin: "claude-api" },
];
const SKILL_TEXT = `---
name: interface-craft
description: Exact spacing, type and states for a screen.
---

# Interface craft

Use the page's own tokens. Never a hard-coded colour.

## Before you draw
1. Name the one thing that leads on this screen.
2. List every state: empty, loading, one item, very many,
   long names, slow, failed, offline, finished.

## Spacing and type
- Steps of 4, 8, 12, 16, 24 and 32. Nothing in between.
- One size for text, one for small, one for the page line.
…`;

const PLAN = [
  { role: "designer", does: "Designs the page in two directions, then every state of the one you pick.", touch: "docs/mockups/", done: "A mock-up and a list of decisions", wait: "after “Offer directions”" },
  { role: "coder", does: "Builds the page from the mock-up file and tests it.", touch: "hub/settings/, hub/tests/", done: "Tests pass; its own diff read", own: "Its own worktree" },
  { role: "reviewer", does: "Checks the result against the brief. Changes nothing.", touch: "Nothing", done: "Every check run; findings listed" },
];

const PRS = [
  { n: 128, id: "128", title: "Add a notifications page to settings", project: "tidepool", role: "Coder", story: true },
  { n: 87, id: "87", title: "Sync: retry once when the connection drops", project: "atlas-notes", role: "Coder", waits: "a reviewer", since: "3 d", st: "idle", dots: "dddd" },
  { n: 41, id: "41", title: "Import the winter timetable", project: "ferry-times", role: "", waits: "checks", since: "12 min", st: "work", dots: "ddrr" },
  { n: 212, id: "212", title: "Round totals per line, not per invoice", project: "quartz-ledger", role: "Coder", waits: "an agent at work", since: "4 min", st: "work", dots: "ddd" },
  { n: 130, id: "130", title: "Quiet hours for notifications", project: "tidepool", role: "Designer", waits: "Draft", since: "1 d", st: "draft", dots: "nn" },
];
const PR_HISTORY = [
  { n: 119, title: "Settings: an appearance page", project: "tidepool", end: "Merged", when: "9 Dec", st: "merged" },
  { n: 101, title: "Cache the ledger totals", project: "quartz-ledger", end: "Closed: done another way", when: "5 Dec", st: "closed" },
  { n: 96, title: "Search notes by tag", project: "atlas-notes", end: "Merged", when: "2 Dec", st: "merged" },
];
const LOG = `tests/test_notifications.py::test_empty_state FAILED
    def test_empty_state(page):
        page.open("/settings/notifications", events=[])
>       assert page.text("empty") == "Nothing notifies you yet."
E       AssertionError: assert '' == 'Nothing notifies you yet.'
1 failed, 41 passed in 18.20s`;

const TEMPLATES = [
  { id: "settings-page", name: "New settings page", when: "A new page under Settings that saves by itself.", project: "tidepool", used: 0, seen: "Seen in 3 sessions on 3 days", fresh: true,
    req: "Add a {name} page to settings. It lets a person {what it sets}. It saves by itself, like the other settings pages.",
    team: ["designer", "coder", "reviewer"], done: "Every state designed; tests pass; one pull request." },
  { id: "flaky-test", name: "Fix a flaky test", when: "A test fails sometimes and nobody knows why.", project: "atlas-notes", used: 4, last: "11 Dec",
    req: "{test name} fails about {how often}. Find out why before you change anything, then fix the cause, not the test.",
    team: [], done: "The test passes 50 times in a row; the cause is written down." },
  { id: "dep-check", name: "Weekly dependency check", when: "See what is out of date and what is safe to take.", project: "", shared: "tidepool, atlas-notes", used: 6, last: "14 Dec",
    req: "List the dependencies that are out of date in {project}. For each: what changed, whether it is safe, and what would break.",
    team: ["researcher"], done: "A list with a yes or no for each, and its reason." },
];
const TPL_QUOTES = [
  { q: "Add a notifications page to settings", project: "tidepool", when: "15 Dec" },
  { q: "Add an appearance page to settings, same as the others, saves by itself", project: "tidepool", when: "9 Dec" },
  { q: "add a settings page for integrations", project: "tidepool", when: "2 Dec" },
];

const CASES = [
  { k: "ok", t: "Notifications page", p: "tidepool", r: "Accepted the first time", w: "15 Dec" },
  { k: "back", t: "Appearance page", p: "tidepool", r: "Sent back once: no empty state", w: "9 Dec" },
  { k: "you", t: "Note sharing sheet", p: "atlas-notes", r: "You changed its direction when it waited for you", w: "6 Dec" },
  { k: "back", t: "Tag picker", p: "atlas-notes", r: "You corrected it: no empty state", w: "4 Dec" },
  { k: "ok", t: "Timetable filters", p: "ferry-times", r: "Accepted the first time", w: "3 Dec" },
  { k: "ok", t: "Integrations page", p: "tidepool", r: "Accepted the first time", w: "2 Dec" },
];

const STORY = [
  { cap: "Brief: say what you want", route: "#/brief", st: {} },
  { cap: "Brief suggests an orchestrator, and knows from memory that settings pages save by themselves", route: "#/brief/b1", st: {} },
  { cap: "The orchestrator shows its plan. Edit a row, or approve", route: "#/s/s1", st: { plan: "waiting" } },
  { cap: "Approved: the team appears", route: "#/s/s1/crew", st: { plan: "approved", run: 1 }, fx: "team" },
  { cap: "Map: who hands what to whom", route: "#/s/s1/crew?v=map", st: { plan: "approved", run: 1 } },
  { cap: "The Designer waits for you: answered in place on Home. See the sidebar line", route: "#/", st: { plan: "approved", run: 2 } },
  { cap: "The same question on the phone", route: "#/", st: { plan: "approved", run: 2 }, phone: true },
  { cap: "Answered: work passes from the Designer to the Coder", route: "#/s/s1/crew", st: { plan: "approved", run: 3, gate: "B" }, fx: "pass" },
  { cap: "The Reviewer finds a missing empty state. The same Coder continues", route: "#/s/s1/crew?pick=coder", st: { plan: "approved", run: 4, gate: "B" } },
  { cap: "One pull request opens. It is tracked on the session", route: "#/s/s1/pr", st: { plan: "approved", run: 5, gate: "B", pr: "open" } },
  { cap: "Home: the open pull requests", route: "#/", st: { plan: "approved", run: 5, gate: "B", pr: "open" } },
  { cap: "Two days later a check fails. Press Fix checks, read the message, send", route: "#/", st: { plan: "approved", run: 6, gate: "B", pr: "failed" } },
  { cap: "The pull request’s own page", route: "#/pr/saltmarsh/tidepool/128", st: { plan: "approved", run: 6, gate: "B", pr: "failed" } },
  { cap: "You merge on GitHub: the tracker closes", route: "#/prs", st: { plan: "approved", run: 6, gate: "B", pr: "merged" }, fx: "merge" },
  { cap: "A dream proposes a change to the Designer, as old and new words", route: "#/", st: { plan: "approved", run: 6, gate: "B", pr: "merged", prop: "waiting" } },
  { cap: "Yes: the lesson settles into the role", route: "#/settings/roles/designer", st: { plan: "approved", run: 6, gate: "B", pr: "merged", prop: "yes" }, fx: "settle" },
  { cap: "Eight runs later: did it help?", route: "#/settings/roles/designer/doing", st: { plan: "approved", run: 6, gate: "B", pr: "merged", prop: "yes", age: 8 } },
  { cap: "Settings › Roles: the list", route: "#/settings/roles", st: { run: 6, pr: "merged", prop: "yes", age: 8 } },
  { cap: "A role with a missing skill. Try the skills picker, What it receives, History, Try it", route: "#/settings/roles/researcher", st: { run: 6, pr: "merged", prop: "yes", age: 8 } },
  { cap: "After the third page like this, the finder proposes a template", route: "#/brief/templates", st: { run: 6, pr: "merged", prop: "yes", age: 8, tpl: "waiting" } },
  { cap: "Kept. On Home, typing a request that fits offers it in one quiet line", route: "#/?typed=1", st: { run: 6, pr: "merged", prop: "yes", age: 8, tpl: "yes" } },
  { cap: "Picked: it opens in Brief with its blanks", route: "#/brief?t=settings-page", st: { run: 6, pr: "merged", prop: "yes", age: 8, tpl: "yes" } },
  { cap: "Every feature has a switch. Turn one off: it leaves no trace", route: "#/settings/features", st: { run: 6, pr: "merged", prop: "yes", age: 8, tpl: "yes" } },
  { cap: "Phase 0: one row in Health", route: "#/settings/health", st: { run: 6, pr: "merged", prop: "yes", age: 8, tpl: "yes" } },
];

// Every state the brief's table names, per main screen: [label, route]. Listed at #/states.
const STATES = [
  ["Everything on, nothing used yet", [["Home", "#/?step=0"], ["A brief: one session suggested", "#/brief/b1?step=1&state=one"], ["A plain session", "#/s/s2"], ["A plain session’s Crew", "#/s/s2/crew"], ["Pull requests: none followed", "#/prs?step=0&state=empty"], ["Templates: none yet", "#/brief/templates?state=empty"], ["Roles: the four drafts", "#/settings/roles?step=0"], ["Features", "#/settings/features?step=0"], ["Health: no GitHub command line, a note", "#/settings/health?step=0&state=gh"]]],
  ["The plan", [["Waiting", "#/s/s1?step=2"], ["Editing a row", "#/s/s1?step=2&state=edit"], ["One role", "#/s/s1?step=2&state=one"], ["Very many, long names", "#/s/s1?step=2&state=many"], ["A skill is missing, two roles overlap", "#/s/s1?step=2&state=missing"], ["Loading (slow)", "#/s/s1?step=2&state=loading"], ["Failed to save", "#/s/s1?step=2&state=failed"], ["Offline", "#/s/s1?step=2&state=offline"], ["Approved (finished)", "#/s/s1?step=3"], ["Nobody: it works alone (empty)", "#/s/s1?step=2&state=alone"]]],
  ["The team in Crew", [["Working", "#/s/s1/crew?step=3"], ["Waits for you", "#/s/s1/crew?step=5"], ["A role failed", "#/s/s1/crew?step=7&state=failed"], ["Stopped when the session closed", "#/s/s1/crew?step=7&state=closed"], ["Very many roles", "#/s/s1/crew?step=7&state=many"], ["Finished", "#/s/s1/crew?step=9"], ["Loading", "#/s/s1/crew?step=3&state=loading"], ["A plain session (no team)", "#/s/s2/crew"]]],
  ["Home", [["Nothing needs you", "#/?step=9&state=calm"], ["A plan waits", "#/?step=2"], ["A role waits for you", "#/?step=5"], ["A check failed", "#/?step=11"], ["A proposal", "#/?step=14"], ["Very many pull requests", "#/?step=10&state=many"], ["GitHub can’t be reached", "#/?step=10&state=offline"]]],
  ["Pull requests", [["Open and history", "#/prs?step=10"], ["Empty", "#/prs?step=0&state=empty"], ["One", "#/prs?step=10&state=one"], ["Very many, long names", "#/prs?step=10&state=many"], ["Loading", "#/prs?step=10&state=loading"], ["Offline: last known", "#/prs?step=10&state=offline"], ["gh isn’t signed in (failed)", "#/prs?step=10&state=nogh"]]],
  ["A pull request", [["A check failed", "#/pr/saltmarsh/tidepool/128?step=12"], ["The message, open", "#/pr/saltmarsh/tidepool/128?step=12&state=msg"], ["Sent: an agent is fixing it", "#/pr/saltmarsh/tidepool/128?step=12&state=fixing"], ["The session is busy: it waits its turn (slow)", "#/pr/saltmarsh/tidepool/128?step=12&state=busy"], ["The role can’t be woken", "#/pr/saltmarsh/tidepool/128?step=12&state=nowake"], ["Comments to address", "#/pr/saltmarsh/atlas-notes/87"], ["Offline", "#/pr/saltmarsh/tidepool/128?step=12&state=offline"], ["Nothing for a week", "#/pr/saltmarsh/atlas-notes/87?state=stale"], ["Merged (finished)", "#/pr/saltmarsh/tidepool/128?step=13"], ["Closed without merging", "#/pr/saltmarsh/tidepool/128?step=12&state=closed"], ["Loading", "#/pr/saltmarsh/tidepool/128?step=12&state=loading"]]],
  ["Roles", [["The list", "#/settings/roles"], ["Empty", "#/settings/roles?state=empty"], ["Very many", "#/settings/roles?state=many"], ["Loading", "#/settings/roles?state=loading"], ["Failed to load", "#/settings/roles?state=failed"]]],
  ["A role", [["The line", "#/settings/roles/designer"], ["Changes not in use yet", "#/settings/roles/designer?state=dirty"], ["A missing skill", "#/settings/roles/researcher"], ["The skills picker", "#/settings/roles/designer?state=pick"], ["A proposal waits", "#/settings/roles/designer?step=14"], ["The lesson settles", "#/settings/roles/designer?step=15"], ["Hasn’t come back in 8 runs", "#/settings/roles/designer/doing?step=16"], ["It came back twice", "#/settings/roles/designer/doing?step=16&state=back"], ["Hasn’t run yet (empty)", "#/settings/roles/researcher/doing"], ["A project’s own version", "#/settings/roles/coder?state=project"], ["Full: a change must also remove", "#/settings/roles/designer?state=full"], ["Try it", "#/settings/roles/designer?state=try"]]],
  ["Templates", [["A proposal waits", "#/brief/templates?step=19"], ["The list", "#/brief/templates?step=20"], ["Empty, before the first run", "#/brief/templates?state=empty"], ["Which projects may it read?", "#/brief/templates?state=consent"], ["Finding (slow)", "#/brief/templates?state=finding"], ["Not enough seen yet", "#/brief/templates?state=few"], ["Failed", "#/brief/templates?state=failed"], ["One template", "#/brief/templates/settings-page?step=20"], ["In Brief, with its blanks", "#/brief?t=settings-page&step=20"]]],
  ["Settings", [["Features", "#/settings/features"], ["Health: fine", "#/settings/health"], ["Health: one project lacks it", "#/settings/health?state=bad"], ["Health: several lack it", "#/settings/health?state=several"], ["Health: a worktree with no link", "#/settings/health?state=tree"], ["Health: a project’s own choice (a note)", "#/settings/health?state=note"], ["Health: proven with an older Claude Code", "#/settings/health?state=newer"], ["Health: to put right by hand", "#/settings/health?state=hand"], ["Health: couldn’t check", "#/settings/health?state=unknown"]]],
];
