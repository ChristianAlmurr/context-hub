# Spec: New session, with a suggested setup

You write what you want to do in a project. The hub shows what it can read about that project, hands it to Claude
in one call, and Claude suggests how to run it: how it starts, how to ask, roles, skills, where, model, effort and
mode, each with a reason that names what it rests on. A picture shows the run step by step and redraws when you
change a part. Nothing starts before Start.

Numbers in brackets are decisions in `decisions.md`. The mock-up is the canvas "Smarter new session", page "From
Brief"; where the two differ, this file wins.

## 0. Rules

- **Contract.** `docs/design/2026-12-revamp.md` holds: square corners, tokens only, the hub's type scale as
  `calc(N * var(--tp))`, spacing 4 8 12 16 24 32, sentence case, plain words, one thing with weight per page, a poll
  never moves what is being read, motion 120 to 200 ms and none under reduced motion, 44 px targets on a phone, AA.
- **Where.** `#/p/<project>/new`, today's page. New classes take the prefix `ns-`. The Brief's drawings are used as
  they are (`DRAW` in `hub/ui/brief.js`): move `DRAW` and `drawing()` to where both pages can call them, don't copy.
- **A drawing means here what it means in the Playbook** [17]: `until` is a goal, `repeat` a loop, `stages` a
  workflow, `gate` plan mode, `lanes` a worktree, `levels` effort, `swap` the model, `pack` a skill, and a technique
  sent afterwards has its own. Roles and the orchestrator have their pixel marks (`roleMark`). One drawing is new,
  `once`, for one request: `box(6,22,30,20) + go_(40,32,36) + full(82,22,30,20)`. The evidence uses none of them:
  its rows carry the hub's own 16 px icons.
- **The switch.** Settings › Features: **Suggested setup**, on by default. Help: "New session shows what the hub
  can read about the project and lets Claude suggest how to run what you ask. One call on your Claude plan, only
  when you press." Off: today's page, not a pixel different, and the hub gathers nothing.
- **True data only.** Every count, file name, command and time on this page is one the hub read. No finding is
  shown before Claude returned it. Nothing ticks for show [2].
- **Words.** "The hub reads" for what the hub gathers; "Claude suggests" for what the call returns; never "Claude
  reads your code" (it gets no tools and opens no file). "Setup" for the whole suggestion, "part" for one choice.
  "Suggested" marks what Claude chose. Roles "may be used", never "will do" [4].

## 1. The page, top to bottom

One page, no stepper [1]. Two columns from 1100 px of content width, one column under it.

```
┌ What the hub read ────┐  ┌ What do you want to do in tidepool? ───────────────┐
│ Notes                 │  │ [ the box                                         ] │
│ Memory                │  │ cost line                [Start without it] [Suggest a setup] │
│ Tests                 │  │ From a template · Set it up myself                  │
│ Folders               │  ├─────────────────────────────────────────────────────┤
│ Git                   │  │ The run            (the picture, after the answer)  │
│ Sessions              │  │ Your setup         (the parts, after the answer)    │
│ Pull requests         │  │ The request Claude will get (folded)                │
│ Your roles and skills │  ├─────────────────────────────────────────────────────┤
└───────────────────────┘  │ foot: what will start · Start                       │
                           └─────────────────────────────────────────────────────┘
```

- **Left, "What the hub read"** (`aside.ns-read`, 300 px, sticky under the page's head): the evidence. It is filled
  when the page opens, because gathering it costs nothing and calls nobody [3].
- **Right** (`.ns-main`, at most 860 px): the question, then the setup once there is one, then the foot.
- **Under 1100 px:** the evidence is one line above the box, "tidepool: 8 things the hub can read · 2 missing",
  a `button` with `aria-expanded` that opens the same rows in place. Closed by default; it never opens or closes
  by itself.

### 1.1 The question

- `h1.rv-line`: "What do you want to do in tidepool?" (a hub-wide session: "What do you want to do?").
- `.br-lead`: "Say it in your own words. Claude suggests how to run it, from what the hub can read about tidepool.
  You can change every part."
- **The box**: today's box and attachments, unchanged; the label is the `h1`. 3 rows, grows to 12. Up to 6,000
  characters; at the limit the counter turns `--trouble` and says "6,000 characters is the most a setup can read."
- **The cost line** (13/18 `--soft`), before the press: with at least three earlier briefs on this hub, "One call on
  your Claude plan. Your last five cost 2¢ to 4¢ and took about 25 s." With fewer: "One call on your Claude plan,
  stopped at $1.00 or three minutes." Always followed by "Nothing starts until you press Start."
- **Buttons**, right: **Start without it** (`.btn`, today's Start: your own defaults, shown as "Opus 5.5 · Medium ·
  Ask first" in its `title` and in the foot) and **Suggest a setup** (`.btn.primary`). `⌘↵` is Start, as today, so
  a habit never spends a call [9]. Both are `aria-disabled` with nothing typed; pressing one then moves focus to the
  box and says "Write what you want first."
- **Quiet row** under it: "From a template" (as today, with the feature on) · **Set it up myself** (opens today's
  full form in place, with what was typed kept; today's "More options"). "Improve it first" is gone from this page:
  Suggest a setup does that job here, and Brief keeps its own page.
- **Not sure how to begin?** Brief's five rows (`BEGIN`), with their drawings, only while the box is empty. Picking
  one puts its words in the box, the first "…" selected.

### 1.2 What the hub read

`h2` 15/20 600 "What the hub read", then one line 13/18 `--soft`: "Read on this Mac, just now. It goes to Claude
only when you press Suggest a setup." Then eight rows, `ul.ns-src`, each `li` a grid `20px 1fr`: one of the hub's
16 px icons (`--soft`), a name 14/20 600, a fact 13/18 `--ink`, and a caption 12/16 `--faint` that says what the
source really is. A row is never a link and never a control.

| Row | Icon | Fact when found | Caption (always) | Not there | Couldn't be read |
|---|---|---|---|---|---|
| Notes | the document | "README.md, 84 lines · CLAUDE.md, 31 lines" | "The project's own README and CLAUDE.md" | "No README or CLAUDE.md" | "README.md couldn't be read" |
| Memory | the memory mark of the side panel | "42 lines in 3 files" | "What agents learned here, from its memory store" | "No memory store yet" | "Its memory store couldn't be read" |
| Tests | the tick | "npm test · npm run test:settings" (mono) | "Commands named in package.json, pyproject.toml or the Makefile. Nothing is run" | "No test command found" | "package.json couldn't be read" |
| Folders | the folder | "14 at the top: web, api, docs, scripts and 10 more" | "Names of the top folders. No file is opened" | "The folder is empty" | "The project folder couldn't be read" |
| Git | the branch | "On main · 3 files not committed" | "The branch and what is uncommitted" | "Not a git repository" | "git didn't answer" |
| Sessions | the sessions mark of the sidebar | "1 other session is running here, on main" | "Sessions this hub runs in tidepool" | "No other session is running here" | (can't fail) |
| Pull requests | the pull request mark | "2 open: #128, #131" | "Pull requests this hub tracks" | "None open" | "GitHub didn't answer; the last list is from 14:02" |
| Your roles and skills | the role mark | "4 roles · 18 skills" | "From Settings › Roles and your Claude Code skills" | "No roles yet · 18 skills" | (can't fail) |

- "Not there" rows are `--soft` with the icon at 40% opacity; "couldn't be read" rows carry the `--trouble`
  warning mark and keep `--ink`. Neither stops anything.
- **Off, not missing:** with Pull requests off in Features the row isn't drawn; with the orchestrator off the last
  row reads "18 skills" and is named "Your skills".
- **Long:** when a source is longer than what a call takes (notes and memory are cut at the hub's limits), the
  caption ends "· long, so Claude gets the first part".
- **Loading** (the first 300 ms at most): rows are drawn with their names and captions and "Reading…" as the fact.
  Each fact appears when its own read returns; there is no stagger and no tick animation [2].
- **After the answer**, a row Claude used gains one more line, 13/18, with a 2 px `--accent` edge on the left:
  what Claude took from it, in its words ("Settings pages save by themselves: no Save button."). A row it didn't use
  stays as it was. Selecting a part on the right marks the row its reason names (`aria-current="true"`, the edge in
  `--accent-ink`); this is the only link between the columns [5].
- **Under the list:** "All of this, and what you wrote, goes to Claude in that one call, under your own sign-in.
  Nothing else leaves this Mac."

### 1.3 While Claude works

Pressing **Suggest a setup**: the box becomes one line, "You wrote: “Add a notifications page to settings, so…”"
(2 lines at most, **Show all**) with **Change it** (opens the box again; see Stale, 3). Under it one `.ns-wait`
line, `role="status"`: a working orb (jade) · "Claude is reading what the hub gathered about tidepool" · the seconds
so far, mono (not live) · **Stop**. After 30 s the line adds "Still working. It is stopped at three minutes."
Nothing else is drawn on the right: no skeleton, no placeholder picture. The rows on the left don't move or pulse.

**Stop** ends the call, puts the box back with the words and focus in it, and says "Stopped. Nothing was started."

### 1.4 A question first

The call may come back with one question instead of a setup. Then, in place of the wait line: `h2.qa-q` 20/26, the
question · 13/18 `--soft`, why it asks · the answers as `.btn` (2 to 4), then "Or say it yourself" with a field ·
the cost line again ("Answering asks Claude once more."). An answer starts the second call (1.3). **Skip the
question** suggests with what it has. Focus goes to the first answer.

### 1.5 The setup

Appears under "You wrote" when the answer arrives: focus moves to its `h2` (tabindex -1), `role="status"` says "The
setup is ready", and under 1100 px the page scrolls it to the top in 200 ms (reduced motion: at once). Three blocks:
**The run** (2), **Your setup** (1.6), **The request Claude will get** (1.7). Then, 12/16 `--faint`: "This advice
cost 3¢ of your plan and took 22 s."

### 1.6 Your setup, part by part

`h2` "Your setup" + right, when anything differs from the suggestion, "2 changed · **Back to the suggestion**".
A list `div.ns-parts`; each part is a row, grid `132px 1fr`:

- the name, 14/20 600;
- the choices: a segmented row of `button[aria-pressed]` (one of several) or chips (any of several), the suggested
  one carrying `.tag` "Suggested" for as long as the setup lives;
- **the reason**, always visible, 13/18: "Why: Settings has its own suite, so done is something a command can
  prove." + the source as a quiet tag ("from Tests"). It is Claude's sentence about its own suggestion. When you
  pick something else it stays and reads "Claude suggested a goal: …", and under it the Playbook's own line for what
  you picked, led by your choice ("You chose a loop: it repeats on a timer until you stop it."). Every such line
  starts "it …", and a model, an effort or a mode keeps its capital ("Claude suggested Plan", "You chose Ask
  first: it checks with you before edits and commands.") [6];
- **More** (a `button`, `aria-expanded`): opens under the row, on a `--raise` ground, the choice's drawing at 64 px ·
  what this choice is, one sentence · **Not when**, one sentence · "How this works, in the Playbook" (to
  `#/brief/playbook`, at that technique). One open at a time.

Selecting a part (focus or press anywhere in its row) marks its step in the picture and its row on the left.

| Part | Choices | Shown when | Notes |
|---|---|---|---|
| How it starts | One session · With an orchestrator | the orchestrator feature is on | with no roles, "With an orchestrator" is `aria-disabled`: "You have no roles yet. Make one in Settings › Roles." |
| How to ask | One request · A goal · A loop · A workflow (+ one more if Claude suggests another starter from the Playbook, named as the Playbook names it) | always | under it, the choice's own field: a goal's finish line ("Until: `npm test settings` passes", a text field, and "or stop after 20 turns"); a loop's interval ("Every 10 minutes"). With an orchestrator, "A workflow" is `aria-disabled`: "An orchestrator does this job itself." |
| Roles | one chip per role you have, its mark and name | How it starts is "With an orchestrator" | caption: "The orchestrator may use these. It decides who does what after it has read the code." None chosen: "Choose at least one role, or start with one session.", step 4 reads "No roles chosen yet" in `--trouble`, and Start sends nothing: focus goes to the first role and the line is said [23]. |
| Skills | the suggested ones as chips, on; **Add a skill** opens a filter list of the rest | you have a skill | a skill never used in this project carries `.tag` "New here". No skills at all: the part isn't drawn |
| Where | The project folder · Its own worktree | the project is a git repository | not a repository: the part isn't drawn |
| Model | Opus · Fable · Sonnet · Haiku (your list from Settings) | always | |
| Effort | Low · Medium · High · Extra high · Max | always | |
| Mode | Plan · Ask first · Accept edits · Auto | always | "Skip permissions" is never suggested and isn't offered here; it stays in the full form |

Under the list: **Show every option** opens today's full form in place with these choices carried over (several
agents, Run as, attachments). Going there keeps the setup; coming back is "Back to the setup".

### 1.7 The request Claude will get

A `details`, closed: the summary shows its first line ("Outcome: a page in Settings where a person chooses…", one
line, cut with an ellipsis). Open: the whole prompt as it will be sent, in order: the lead of How to ask (`/goal …`),
the four parts (Outcome, Done when, Limits, Report) each editable in place as on Brief, then the passages your
skills and techniques add, each with a way to take it out. "It is the same brief the Brief page writes; it is kept
there." With a blank only you can fill, the `details` opens by itself, and Start with an empty blank sends nothing:
focus goes to the blank and one line says which (orchestrator decision 140).

### 1.8 The foot

`.ns-foot`, sticky to the bottom of the page's own scroller on every width: left, what will start, 13/18: "One
session · a goal · Opus 5.5 · High · Plan · its own worktree" (it wraps; it is not a control); right, **Start**
(`.btn.primary.big`, `⌘↵`), reading "Start with an orchestrator" when that is chosen. Before there is a setup the
foot isn't drawn (the two buttons under the box do the work). After Start, as today: the session opens.

## 2. The run: the picture

`ol.ns-run` under `h2` "The run" and one line, 13/18 `--soft`: "What happens after you press Start." It is a real
ordered list: each step is an `li` holding one `button` (selecting
it selects its part), with a Brief drawing (`aria-hidden`), a kind, a title and one line. A screen reader hears
"The run, 4 steps" and each step's words; nothing is only in the drawing.

- **Layout.** A row of steps joined by a 1 px `--line2` rule with a 6 px arrowhead when the list is at least 720 px
  wide; under that, a column with the rule down the left. A step is at least 132 px wide, at most 200. Never a
  sideways scroll: more steps than fit turn the row into the column.
- **A step:** kind 12/16 (`--trouble` for "You", `--soft` otherwise) · drawing 48 px · title 14/20 600, two lines at
  most, then an ellipsis with the whole in `title` · line 13/18 `--soft`, two lines at most. The selected step has a
  1 px `--accent` edge and a `--wash` ground; a step whose part differs from the suggestion carries a 6 px
  `--accent` square at its top right.
- **Colour.** Steps where the run waits for you are rose (`--trouble` kind and drawing); every other step is ink.
  Nothing is jade here: nothing is working yet.
- **Dashed steps** are ones that happen only if you do them ("Afterwards"). Their edge and rule are dashed.

### 2.1 Which steps appear

Read top to bottom; a step is drawn when its condition holds, in this order.

| # | Kind | Title · line | Drawing | Drawn when | Selects |
|---|---|---|---|---|---|
| 1 | The hub | "A copy of the project" · "Its own worktree, on a new branch" | `lanes` | Where is "Its own worktree" | Where |
| 2 | Orchestrator | "It reads the code and plans" · "Which roles, in which order" | the orchestrator's mark, 32 px | With an orchestrator | How it starts |
| 3 | You | "You approve the plan" · "Nothing changes until you say yes" | `gate` | With an orchestrator; or One session with Mode "Plan" | How it starts, or Mode |
| 4 | The team | "Designer, Coder, Reviewer" · "As the plan says. It may stop for you" | the chosen roles' marks in one row, three at most: 20 px each in a 64 px picture column that every step shares, so titles line up; on a phone 12 px each in the 40 px slot [24] | With an orchestrator | Roles |
| 5 | Claude | by How to ask, below | below | One session | How to ask |
| 6 | Claude | "Claude reports" · the first words of the Report part | `line` | always | The request |
| 7 | Afterwards | "/code-review" · "You send it when the work is done" | the technique's own (`review`) | one per "sent afterwards" technique that is on, three at most, then "and 2 more" | The request |

Step 5 by How to ask:

| Choice | Title · line | Drawing |
|---|---|---|
| One request | "Claude does it" · "Answers once, then stops" | `once` |
| A goal | "Claude works until it is done" · "Until: `npm test settings` passes" | `until` |
| A loop | "Claude repeats it" · "Every 10 minutes, until you stop it" | `repeat` |
| A workflow | "Claude splits it up" · "Helpers at once, then one result" | `stages` |
| another starter | the Playbook's name · its one line | its drawing |

With an orchestrator there is no step 5, so a goal or a loop adds its line to step 4 as a third line, 12/16
`--faint` ("Until: `npm test settings` passes"), and How to ask selects step 4. One request adds nothing.
With an orchestrator, **A workflow** is drawn off (`aria-disabled`, `--faint`, still focusable) with one line under
the row, "A workflow is off: an orchestrator does this job itself." The Brief already treats the two as rivals
(`COMPETES` in `hub_brief.py`). Picking One session turns it back on.

A finish line is shown as words: what Claude wrote between backticks is set in mono and the backticks aren't drawn,
in the step and in the sentence under the picture. The field is a plain text field, which can't mix fonts: it
drops the backticks and stays in the page's face [24]. In the sentence, a finish line that is words and not a command
sits in quotes ("Claude works until “the choice is still there after a reload”, Claude reports"). A third line is cut
at two lines like the second.

Step 5 also carries the mode, as a third line 12/16 `--faint`, when Mode isn't Plan: "Asks before each change"
(Ask first), "Edits without asking" (Accept edits), "Doesn't ask" (Auto).

What the picture never shows [4]: which role does what, an order among the roles, a role's own stops as steps, or
a pull request as the end (the hub never pushes; `/ship`, when it is in the setup, is an Afterwards step). With an
orchestrator, steps 2 to 4 are all it claims. There is no step for pressing Start: the button is on the page.

Examples. One session, a goal, Plan, own worktree, `/code-review` on: 1 · 3 · 5 · 6 · 7 (five steps). With an
orchestrator in the project folder: 2 · 3 · 4 · 6 (four). One request, Ask first, project folder: 5 · 6 (two).

### 2.2 How a choice redraws it

- Changing a part changes only the steps that part owns. A step that stays keeps its DOM node, so focus and the
  pointer keep their place; a step that comes or goes fades and opens or closes its width (its height in the
  column) in 160 ms; a step whose words change swaps them with no motion. Reduced motion: all at once.
- Under the picture, one sentence, 13/18 `--soft`, `aria-live="polite"`, rewritten on every change: "Three
  steps: you approve a plan, Claude works until `npm test settings` passes, Claude reports."
- The picture is never clickable into a change by itself: a step selects its part and moves focus to that part's
  chosen option. The control is always in the part list, in one place [7].
- One session ↔ With an orchestrator swaps step 5 for 2, 3, 4 and shows or hides the Roles part; Roles chips
  rewrite step 4's title and marks; Skills change no step (they show in The request); Model and Effort change no step.

## 3. Every state

| State | What shows |
|---|---|
| Nothing typed | 1.1 with the five "Not sure how to begin?" rows; both buttons `aria-disabled`; the evidence filled |
| Reading (the hub) | at most 300 ms of "Reading…" facts on open |
| Reading (Claude) | 1.3 |
| A source missing | its row says so (1.2). After the answer, a part that would have leaned on it says so in its reason: "No test command was found, so a goal would need a finish line from you." Every source missing: one line above the setup, "The hub found little to read in tidepool, so this rests mostly on what you wrote." |
| A source unreadable | its row, with the warning mark; the call still goes, without it |
| A question | 1.4 |
| Claude failed | in place of the wait line, `.fail-line` (`role="alert"`): "Claude didn't answer: " + the hub's own sentence ("Claude isn't signed in on this Mac. Open a session, sign in, then try again." / "You've reached your Claude usage limit. Try again when it resets." / "Claude is busy right now. Try again in a minute.") + "Nothing was started." · **Try again**, and nothing else: the box is back with the words and its own buttons right above, so the line repeats none of them [19]. Focus on Try again |
| Ran out of time | the same, with "Claude took longer than three minutes, so the hub stopped it. Nothing was started." |
| Cost more than the cap | the same, with "It would have cost more than $1.00, so the hub stopped it." |
| Stale: the words changed | **Change it** opens the box above the setup, with **Close** under it and nothing else: no second pair of buttons, no quiet row, and the "You wrote" line under it reads "This setup is for: “…”" without its own Change it [22]. Once the words differ, the setup stays usable and a line sits above it: "This setup is for what you wrote before." · **Suggest again** (with the cost line) · **Keep it** (the line goes; the request's Outcome isn't rewritten). The picture and parts dim to 60% until one is pressed |
| Stale: the project changed | the hub reads the eight sources again when the page regains focus and every 60 s. A row that changed says so in place ("Now: 2 other sessions are running here"); if a part's reason named that row, a line above the setup: "tidepool changed since this was read: a second session started. The advice on Where may be out of date." · **Suggest again** · **Dismiss**. Nothing in the setup changes by itself |
| Stale: old | a setup left open for more than 30 minutes: "Read 42 minutes ago." in the same line, same two buttons |
| No roles | How it starts is drawn with "With an orchestrator" `aria-disabled` and its reason (1.6); no Roles part; the last evidence row says "No roles yet · 18 skills" |
| Orchestrator off | no How it starts, no Roles, no steps 2 to 4, "Your skills" as the last evidence row; nothing says an orchestrator exists |
| Very long words | "You wrote" shows two lines and **Show all**; the request's Outcome is Claude's own, not the long text |
| Very long names | a role or skill chip is at most 22ch with an ellipsis and the whole in `title`; step 4's title names every role when there are three or fewer ("Designer, Coder, Reviewer") and from four names two, then "and 2 more" [20]; folder and file names in the evidence break at `/`, `-` and `_`, never mid-word |
| The hub unreachable | the evidence: `.fail-line` "The hub didn't answer, so there is nothing to show about tidepool." + **Try again**; Suggest a setup is `aria-disabled` with that reason; the box keeps what was typed |
| Leaving and coming back | the setup, your changes and the words are kept for this project until Start or **Start over** (a quiet link at the top of the setup); it is also in Brief's list |

## 4. Phone (390 and 320)

One column in this order: `h1`, box, cost line, **Suggest a setup** (full width, 44 px), **Start without it**
(full width), the quiet row, the evidence line (closed), then the wait line or the setup.

- The run is the column form: the rule down the left, drawing 40 px, each step a 56 px row at least.
- The evidence opened: the same eight rows, full width.
- A part stacks: name, choices, reason, **More**. A pick-one part is a column of 44 px rows, each with the Brief's
  ring mark, its name and "Suggested" at the right: every choice is in view and none is cut. Chips wrap.
- The foot is the sticky bar, stacked: the summary on one line of its own, cut with an ellipsis, then **Start** full
  width at 44 px, so "Start with an orchestrator" never squeezes the summary [21]. With the keyboard up the foot
  isn't sticky.
- At 320 the `h1` is 24/28 and the buttons keep their whole words.

## 5. What the page needs from the hub

For the builder; names are yours, the content is the contract.

1. **The eight sources**, without a call, each as: found / not there / couldn't be read, the fact's numbers and
   names, whether it was cut, and when it was read. Asked on open, on focus and every 60 s while the page is open.
2. **The setup**, from one call on a press: for each of the eight parts the suggested value, one sentence of why
   (300 characters at most) and the id of the one source it rests on (one of the eight, or "what you wrote"); a
   goal's finish line and a loop's interval when it suggests them; for each source it used, one line of what it took
   from it (160 characters); the four parts, techniques, blanks and a possible question as Brief has them today; and
   what it cost and how long it took.
3. **A suggestion only among what exists:** roles you have, skills you have, models in your list, a worktree only in
   a git repository, an orchestrator only with the feature on and a role to use.
4. **The Playbook's own lines** for every choice of How to ask, Where and Mode: what it is, not when, its drawing.
5. **Stop**, and the three failures told apart: failed (with the hub's sentence), out of time, over the cap.
6. **Kept:** the setup and the person's changes per project until Start; the brief in Brief's list as today.

## 6. Checks before design review

1. 1440, 1024, 900, 390, 320, both themes: nothing scrolls sideways, and no choice is cut.
2. Each state in 3, made for real or fed: the page says what is true and never loses the words typed.
3. Change every part once and watch the picture: only the steps that part owns change; focus never moves by itself.
4. Tab from the box to Start with a setup showing: reading order, focus always visible, no trap in **More**.
5. Reduced motion on: no step, row or block animates.
6. The switch off: `#/p/<project>/new` next to today's build, no pixel differing, and no request for the sources.
7. With the setup showing, start another session in the project from a second window: the Sessions row says so
   within 60 s and the setup doesn't change by itself.
