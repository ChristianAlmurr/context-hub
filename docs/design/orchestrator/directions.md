# Directions: what was explored, what was chosen

Three parts, at least two real directions each. The rejected ones are drawn as small frames in the mock-up
(`mockup/index.html#/directions`), so the choice can be judged by eye.

## 1. The orchestrator's plan

What it has to do: say who does what, in which order, what each may touch and what proves it is done; let the owner
change any part; take one press to approve, at a desk and on a phone; and stay in view while the team runs.

| | A. A short document, answered in place — **chosen** | B. A graph on a canvas | C. A message in the conversation |
|---|---|---|---|
| What it is | Numbered rows, one per role, in order. A row is a sentence ("Designer designs the page in two directions") with three small facts under it: may touch, done means, where it waits for you. It sits where a question sits: under the turn that asked, and open on Home. Approve is the primary button | Boxes joined by arrows, pan and zoom, a side panel to edit the box you picked | The plan as prose from the orchestrator; you answer "yes" or type what to change |
| Editing | Press a row and it opens in place: change the words, the role, what it may touch; drag it or use ⌥↑ ⌥↓ to reorder; remove it; add a role. Or say it in your own words underneath | Drag boxes, redraw arrows | Type a paragraph and hope it lands |
| On a phone | The same rows in a sheet that fills the screen; Approve fixed at the thumb | Unusable: no room, no hover, two-finger gestures | Works, but nothing can be changed part by part |
| After approval | Folds to one line ("You approved the plan"), and becomes the rail above the team in Crew: one cell per role, done, now, waiting | The graph stays, and competes with Map, which already draws who started whom | Scrolls away; nothing shows the shape of the run |

**Why A.** A plan here is one to four roles in a line, sometimes two side by side. A document shows that in the space
of a paragraph, reads in five seconds, and is the hub's own idiom twice over: Brief's "the prompt is the page" and
Home's "answered in place". B makes a small thing look like a system and breaks on the phone, where the owner approves
most plans. C is what Claude Code does by itself, and we keep its place (the conversation), but a wall of prose can't be
edited row by row and can't become the rail.

Two things were taken from the rejected ones: from B, that order and "at the same time" must be visible at a glance
(rows that run together share one number and a bracket); from C, that your own words are always a valid answer (the
field under the plan).

## 2. Settings › Roles

What it has to do: the owner opens a role, understands it in a minute, and changes how it works. The brief fixes one
thing: the main view is a readable line of steps with its gates and skills, not a form.

| | A. The line, read downward — **chosen** | B. Stations across, one open at a time | C. A form |
|---|---|---|---|
| What it is | The role is a vertical line: a numbered square per step, the step's name, what to do and what it must produce beside it, its skill as a small tag. Where the role waits for you the line is cut by a rose bar that says so; where it checks a list, the list hangs on the line. Above it, one sentence: "Six steps. It waits for you once, after 'Offer directions'. Three steps bring their own skill." | The steps as a row of boxes left to right; pressing one opens its detail underneath | Name, instructions box, a table of steps, a list of skills, model and tools, Save |
| Understand in a minute | Yes: every word of every step is in view, in order, top to bottom | No: five of six steps are shut. You press six times to read the role | No: the order of work is buried in a table, and the biggest thing on the page is an empty-looking text box |
| Editing | Any text is pressed and typed in place. A step is dragged by its handle, or lifted with Space and moved with the arrows. "After this step" (carry on, check the list, wait for me) is a three-way choice in the step's own edit, opened from its handle, so the line at rest stays calm. Changes gather in a bar at the foot ("3 changes, not in use yet") until you press **Use them**, which makes one version | The same, inside the drawer | Fields and Save |
| Widths | Identical from 320 to wide: a vertical line never has to wrap | Breaks under about 900 px with seven steps, and with one long name | Works, and looks like every admin page |
| The same line elsewhere | Shrinks to a row of pixels: in the roles list, in a Crew tile ("Step 2 of 6"), in a plan row. One object, two sizes | The small row is the same; the big one is a different object | None |

**Why A.** "Readable" decided it: a step is a name and two sentences, and sentences want width and a column, not a
box 110 px wide. The vertical line is also the only one that is the same design on a phone. B looks good in a
screenshot with four short step names and fails on the Designer's six with their long names. C is what the brief rules out.

The rest of a role's page hangs under the line as open sections with hairlines, in the order of how often they are
needed: Skills, What it receives, How it is doing (with what it learned), History. They are sections of one page, not
tabs, so the whole role prints as one document; the links at the top jump to them.

**Changes gather, then one press.** Settings elsewhere save each control at once. A role doesn't, on purpose: its
versions are the history learning reads, running sessions keep the version they started with, and "nothing agents run
by changes without my yes" reads best as one clear yes. So edits show at once on the page, marked as not yet in use,
and **Use them** makes version *n* + 1 with a line saying what changed.

## 3. The pull request tracker

What it has to do: on Home and a project, show open pull requests with the ones that need you first; on the session,
its own; on one pull request, its status, what happened and the buttons.

| | A. One line each, by who it waits for; a page that leads with a sentence — **chosen** | B. GitHub, again | C. A board |
|---|---|---|---|
| The list | One row per pull request: title, project, and one word for what it waits for (you, a reviewer, checks, an agent at work) with since when. Those that wait for you are not in this list at all: they are in "Needs you", open, with their button | A table with columns for checks, reviews, labels, updated | Four columns: waits for you, checks, reviewer, agent |
| One pull request | A page that says in one line where it stands ("A check failed. It waits for you."), then one raised sheet with the thing to do (the failing check, the useful part of its log, **Fix checks**), then comments, then what happened. Facts at the side, each with its one action | Tabs for Conversation, Checks and Files, a merge box, the full diff | A card that opens a side panel |
| The button | Pressing **Fix checks** opens, in place, the message that will go: who gets it, your words (editable), and the log shown as what it is, text from outside. **Send** sends it | A comment box | A menu on the card |
| On a phone | The same row, two lines; the page in the same order, the sheet full-bleed with its buttons full width | Tabs and a diff on 390 px | Columns you swipe between: the one that needs you may be off screen |

**Why A.** The hub's job is not to be GitHub. It is to say what a pull request waits for and to send the right agent
when it waits for you. One word per row does the first; one sheet with one button does the second. B rebuilds a
product the owner already has one press away, and the hub can't merge anyway. C puts equal panels side by side (the
contract rules that out), hides order, and on a phone hides the column that matters.

**Where it shows, and how much.**

| Place | What shows |
|---|---|
| Home, "Needs you" | A pull request that waits for you, as a card with its button, like any question |
| Home and a project's Overview, "Pull requests" | The open ones that are fine, oldest first, one line each. Absent when there are none |
| A session | A "Pull request" tab in the right panel: failed checks first, then open comments beside their code, then the buttons. The panel's Overview keeps its one line and links here |
| The sidebar | Nothing, unless one needs you: then the session's row (or, with the session gone, the project's) carries the rose mark and says "A check failed" as its line |
| `#/pr/<owner>/<repo>/<number>` | The page above |
| `#/prs` | Open, then history (merged, closed, no longer tracked), and "Add one by its link" |
