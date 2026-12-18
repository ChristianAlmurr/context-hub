# Spec: orchestrator, roles, pull requests, learning, templates

How to build what `mockup/index.html` shows. Organised by phase. The mock-up is the reference for anything this page
leaves out: `mockup/hub.css` is the hub as it is (copied values), **`mockup/orch.css` is the new CSS, written to be
lifted into `hub/ui/app.css`** rule for rule. Where this page and `orch.css` disagree, `orch.css` is right and this
page has a mistake.

Reasons are in `decisions.md` (numbers in brackets, like [19], point there). Where things live is in `ia.md`.

## Using the mock-up

Open `mockup/index.html` from disk or from any static server. The dashed strip on top is the mock-up's own: ◂ ▸ walk
the story (24 steps), **States** lists every state of the main screens as links, **Directions** shows the rejected
directions as frames, **Motion** plays the five moments, **Phone** opens the same page at 390 px, and the last button
switches Midnight ink and Paper. Any page takes `?theme=light` before the `#`; `&state=<name>` and `&step=<n>` after
it are how the state links work.

What the mock-up fakes, so nobody copies it as behaviour:

- Dragging a row or a step with the pointer isn't wired. The keys (Space, arrows, ⌥↑ ⌥↓) and the Move up / Move down
  buttons are, and they are the part that must not be skipped. Build the pointer drag as well.
- `#/prs/<project>` shows every project's rows.
- The owner in a pull request's address (`saltmarsh`) is invented, like the projects.
- "Stop everything", Duplicate and Delete answer with a toast; their real confirmations are written in this spec.
  Copy on a Health row's Fix line is a toast too.
- The numbers are made up. In the hub every one of them is counted from a file, or not shown.

## 0. Rules for every phase

**Contract.** `docs/design/2026-12-revamp.md` holds. In short: square corners (no `border-radius` anywhere in new
CSS), tokens only, spacing 4 8 12 16 24 32, sentence case, plain words, one thing with weight per page, a poll never
moves what is being read. Motion is 120 to 200 ms, except the five special moments the contract lists, each running for at most
500 ms; `motion.md` has their classes and times, and `mockup/orch.css` ("Motion") the CSS to lift.
The merge's beats run on fixed delays: don't chain them on `animationend` [73, 74].

**Prefixes for new classes** (none exists in `app.css` today): `or-` plan, rail, step line, gate marker ·
`ro-` Settings › Roles · `pr-` pull requests · `lp-` learning · `tp-` templates. Plus two small shared ones, `.tag`
and `.fail-line`.

**Type.** Only the contract's sizes, all as `calc(N * var(--tp))`:

| Use | Size / line | Weight |
|---|---|---|
| Page line (`.rv-line`) | 28/32, phone 24/28 | 600 |
| A sheet's question (`.qa-q`, `.dr-title`, `.pr-sheet h2`) | 20/26 | 500 |
| Role name on its page (`.set-title`) | 20/28 | 500 |
| Section title (`.rv-sec h2`), step name (`.ro-name`) | 15/20, 15/24 | 600 |
| Lead text (`.hm-said`, `.ro-sum`, `.lp-sum`, `.tp-req`) | 15/22 (`.tp-req` 15/24) | 400 |
| Text | 14/20 | 400 |
| Small (facts, notes, captions, `.or-note`) | 13/18 | 400 |
| Keys, counts, tags, the rail's second line | 12/16 or 12/18 | 400, mono where it is a number or a name of a file, skill, check or branch |

**Colour jobs** (unchanged): `--accent` acts and selects · `--go` works · `--trouble` needs you · `--done` finished ·
project colour only on its mark. New uses, all within those jobs:

- A role's mark is `--soft` (`--ink` at 40 px on its page). Roles have no colour [22].
- "Waits for you" text, the gate marker and a failed check are `--trouble`. A check that passed is `--done`.
- The step in hand is `--go`.
- `--add-wash` / `--del-wash` only on old/new rows and the outside-text warning.

**Reused as they are** (don't restyle): `.rv-page .rv-line .rv-two .rv-sec .rv-sheet .rv-row .rv-link`, `.hm-ask` and
its parts, `.qa-q .qa-list .qa-opt .qa-n .qa-label .qa-desc .qa-words .qa-input`, `.hm-said .hm-acts`, `.qrow .q-main
.q-t .q-line .q-meta .hm-dot .hm-name .hm-cue`, `.btn(.primary/.big/.quiet)`, `.icon`, `.switch`, `.seg`, `.inp`,
`.set-*`, `.health-row .health-fix`, `.br-*`, `.dr-title .dr-lead .dr-why .dr-from .dr-diff .dr-row .dr-sign
.dr-words`, `.crew-*`, `.map-node`, `.sheet*`, `.mark`, orbs.

**The three old rounded corners.** `.crew-strip` (11 px), `.proj-pill` (10 px) and `.crew-from` (12 px) in `app.css`
predate the revamp. Phase 0 leaves them exactly as they are: it touches Health only. **Phase 1 makes them square**
(`border-radius: 0`) in the same change that extends Crew, on purpose and by name, as the contract says ("Square
corners everywhere"): see 1.3. The mock-up already draws them square. Nothing new copies a radius.

### Shared pieces (build in phase 1, used by all)

| Piece | Class | Exact |
|---|---|---|
| Tag | `.tag` | height 18, padding 0 6, 12/18, `--soft`, `inset 0 0 0 1px var(--line2)`. `.warn`: `--trouble` text and a 55% `--trouble` edge. `.mem`: `--accent-ink`. `.mono` for a skill's name |
| Role mark | `.mark.role` | the project mark's markup (`svg viewBox="0 0 5 5"`, `shape-rendering="crispEdges"`, one `rect` per cell), colour `--soft`. Cells for the four starters and the orchestrator are `ROLE_GLYPH` in `mockup/data.js`. A role without a drawn glyph gets `glyphCells(name)`, as a project does. Sizes: 10 (rail), 15 (tile, plan, lists), 30 (roles list), 40 (role page) |
| Step line | `.or-steps` | inline-flex, gap 2, height 10. `i` = 6×6: to come `inset 0 0 0 1px var(--mark)`; `.d` done `--done`; `.n` in hand `--go`; `.w` waits `--trouble`; `.x` not finished, 1 px `--trouble` edge. `b` = 2×10 bar where the role waits (`--mark`, or `.w` `--trouble` while it waits). `role="img"` with a label in words: "Step 2 of 6", "6 steps, waits for you once" |
| Gate marker | `.or-gatebar` | 24×6, two halves (`::before`, `::after`) in `--trouble`. `.open`: halves `scaleX(.34)` toward their ends, `--done`. Always beside a sentence, in `.or-gate` (flex, gap 10, 13/18 `--soft`) [19]. `aria-hidden` |
| Answered line | `.or-said` | flex, gap 8, 13/18 `--soft`; a 14 px tick in `--done`, or the open gate marker. `role="status"` |
| Warning in place | `.or-warn` | padding 8 12, `--del-wash`, `inset 2px 0 0 var(--trouble)`, 13/18, a 14 px warning icon in `--trouble`. `role="alert"` only when it appears after load |
| Trouble line | `.fail-line` | flex wrap, gap 8 12, padding 8 12, `--raise`, 2 px `--trouble` left edge. `.calm` (offline, last known): 2 px `--accent-ink` edge. Sentence, then one `.btn` |
| Loading | `.skel` | block, height 12, `--field`, width `--w`. No shimmer. The container has `aria-busy="true"` and a sentence for screen readers |
| Empty | `.empty` | `--soft`, max 56ch; a `b` in `--ink` 500 says what is empty, the rest says what would fill it; at most one `.btn` |

### One answer pattern

A plan, a role's gate, a failing check, a role proposal and a template proposal are each **one `.hm-ask.rv-sheet` on
Home**, in the "Needs you" group, in this order: plan, gate, pull request, role proposal, template proposal, then
ordinary questions; within a kind, oldest first. Only the first is open; the rest are `.rv-row.qrow.hm-wait` rows that
open in place (as today).

Head of the sheet: `.hm-ask-head` = kind (`.q-t`, 14 `--soft`, with the role's mark when a role asks) · project mark
and name · the session, pull request or role as a link · `time` since it began to wait. Kinds, exactly: "Plan",
"Designer waits for you" (the role's name), "Pull request", "Role proposal", "Template proposal".

Keys in an open sheet, when no field has focus: the digits shown in `kbd`, `y` and `n` on a proposal, `f` Fix checks,
Space moves focus into the sheet, Esc leaves a field. `aria-label` on the `section`: "The orchestrator's plan", "The
Designer waits for you", "A pull request needs you", "A proposal for a role", "A proposal for a template".

After an answer the sheet is replaced by `.or-said` at the top of the group ("You approved the plan. The Designer
started. Open the crew") and the count in the page line drops. Focus goes to that line's first link, or to the next
sheet. Nothing else on the page moves.

**Phone.** The sheet is full-bleed (`margin-inline: -8px`). `.hm-head` stacks (kind above project · session). The
action row is `.or-acts-foot`: `position: sticky; bottom: 0`, `--raise`, a hairline above, so the primary action stays
in thumb reach while the sheet scrolls. Buttons 44 px, fields 16 px, `kbd` hints hidden. With the keyboard open
(`body.typing`) the bottom bar hides, as today.

---

## Phase 0. Helpers in worktrees: one Health row

Settings › Health, in "Parts", after the existing rows. One `.health-row`, drawn by the code that draws every part:
mark, **name**, text in `.faint`, and under it the existing Fix line (`.health-fix`: "Fix:" in `.faint`, the command
in `code`, the existing **Copy** button). No new class, no new control.

**What it is.** The row is always named **Helpers in worktrees**. The name never changes; the text says how things
are. It reads files only and starts no git. **There is no Repair button and nothing else to press:** the hub never
changes a project's settings by itself. Where a project lacks the settings, the fix is a command the person runs,
`sh <kit>/sync-kit.sh <store>`, shown as the Fix line with the real paths filled in. [75]

"Helpers" are the agents a session starts in a worktree of their own. Sessions the hub starts carry both settings
themselves, so a failing row is about sessions started outside the hub, and about worktrees that already exist.

| State | Mark | Text | Fix line |
|---|---|---|---|
| Fine | tick | "They reach memory and start from your commit. Proven with Claude Code 2.1.346." | none |
| One project lacks it | cross | "In tidepool, helpers started outside the hub can't reach memory and start from the default branch, not your commit. Hub sessions are fine." | `sh <kit>/sync-kit.sh tidepool` |
| Several lack it | cross | "In 3 projects, helpers started outside the hub can't reach memory: tidepool, atlas-notes, ferry-times. Hub sessions are fine." | `sh <kit>/sync-kit.sh tidepool atlas-notes ferry-times` |
| A worktree with no link | cross | "1 worktree of tidepool has no link to memory." · "2 worktrees of tidepool have no link to memory." | `sh <kit>/sync-kit.sh tidepool` |
| A project's own choice (a note, the row stays fine) | tick | "They reach memory and start from your commit. atlas-notes chose otherwise: outside the hub, its helpers start from the default branch." | none |
| Proven with another version (the row stays fine) | tick | "The settings are in place. Proven with Claude Code 2.1.346; this Mac now has 2.1.350." | label "To prove it again:" `python3 <kit>/tests/test-worktrees.py` |
| To put right by hand | cross | "tidepool's .claude/settings.json isn't valid JSON, so the sync skips it. Put it right by hand." | none |
| Couldn't check | cross | "Couldn't check: the kit didn't answer in time." | `python3 <kit>/scripts/worktree_context.py check` |

Rules for the words:

- **One or two short sentences**, the project first. Never "in their own worktree started outside the hub … ; hub
  sessions carry both settings themselves": say "started outside the hub" once and close with "Hub sessions are fine."
- **Say only the half that fails.** Memory only: "…can't reach memory." The start only: "…start from the default
  branch, not your commit." Both: joined with "and", as in the table.
- **Names.** One or two projects by name ("In tidepool and atlas-notes, …"). Three or more: the count first, then the
  names after a colon, at most three, then "and 2 more". The Fix line always holds every store, so the command is whole.
- **Counts are real.** "1 worktree", "2 worktrees". When the kit can't count them, "Some worktrees of tidepool have no
  link to memory."
- **When both a project and a worktree fail**, the project sentence comes first and the worktree sentence follows;
  one Fix line covers both.
- **The proven version.** Fine: "Proven with Claude Code 2.1.346." as the second sentence. When the installed one
  differs, the row no longer claims what it hasn't seen: the first sentence becomes "The settings are in place." and
  the second names both versions. A different version alone never makes the row fail. A failing row doesn't mention
  the version at all. With no record of a proof, the fine text is its first sentence alone.
- **A project's own choice** takes the place of the proven sentence: "atlas-notes chose otherwise: …", or "atlas-notes
  and ferry-times chose otherwise: outside the hub, their helpers start from the default branch." With another
  version as well, it goes between the two sentences; that is the only case with three. On a failing row it is the
  last sentence.
- **By hand**, in the same shape (the project, what is wrong, what to do), one sentence each and at most two shown,
  then "And 2 more: the check lists them." with the check's command as the Fix line:
  "tidepool's .claude/settings.json isn't valid JSON, so the sync skips it. Put it right by hand." ·
  "tidepool's worktree settings aren't the kind the sync can change. Set them by hand." ·
  "In tidepool, the worktree notifications-page has a memory folder of its own, not the link. Move what is in it into
  memory, remove it, then run the fix." · "…has a memory link that points somewhere else. Remove it, then run the fix."
- **The Fix label** is "Fix:" when something is wrong and "To prove it again:" when nothing is. A sentence that isn't a
  command ("Put it right by hand") is part of the text, not a Fix line.
- "Default branch", not "the remote's default branch". "Memory", not "`memory/`". No file path in the text; paths
  live in the Fix line.

A long command breaks after a slash or at a space, never inside a word: put a `<wbr>` after each "/" in the `code`,
and don't rely on `overflow-wrap: anywhere` (on a phone it cuts "notificat|ions"). The mark sits beside the name
(`align-self: start`), not centred on a row three lines tall. The Settings nav shows the existing problem count on
Health for a cross, not for a note or a newer version.

Phone: label, command and Copy stack, as `.health-fix` already wraps; Copy keeps a 44 px target.

Mock-up: `#/settings/health` with `?state=` `bad`, `several`, `tree`, `note`, `newer`, `hand`, `unknown` (all on
States, under Settings).

---

## Phase 1. Orchestrator and roles

### 1.1 Brief: "How to start"

On a written brief (`#/brief/<id>`), between the sheet and the foot. Only when `feature_orchestrator` is on, which
is the default, so the usual case comes first:

- **Brief suggests one session (most briefs).** No section, no radios. One `p.quiet-line` (13/18 `--soft`,
  margin-top 16): "Starts as one session." + `button.rv-link` **Use an orchestrator instead**. The foot button says
  "Start in tidepool", as today, and the side sheet is as today. Pressing the link replaces the line with the section below, With an
  orchestrator selected and in focus, and it stays open on this brief. On a phone the link keeps a 44 px target. [79]
- **Brief suggests a team**, or the person pressed that link: the section below.

- `section.rv-sec` titled "How to start"; inside, a `role="radiogroup"` of two `button.rv-row.br-go[role=radio]`
  (`.br-way` is already a technique's row):
  a 14 px radio (decorative, `aria-hidden`), then `strong` + optional `.tag` "Suggested" + `small` (13 `--soft`).
- Copy. **With an orchestrator**: one sentence of why, written by Brief for this request ("This is three parts that
  can each be judged alone: a design, a build, a review."), then always "It plans a small team and shows you the plan
  before anyone starts." **One session**: "Claude works alone, as today. Right for one small change."
- The suggested row is selected and tagged. Opened from the quiet line, no row is tagged and With an orchestrator
  has only its second sentence: Brief gave no reason for a team, so none is invented.
- The side sheet (`.br-why`) explains the choice in force: `.br-k` "Why an orchestrator", a 20/26 line, two short
  paragraphs, and "You see the plan first. Nothing starts until you approve it, and one session is always a choice."
  The 20/26 line is Brief's own reason for this request. Opened from the quiet line there is none, so the line is
  "It plans first, and shows you the plan": never a reason nobody gave.
- **Roles you'd like** (`.br-team-box`, only while With an orchestrator is chosen), after the two radios and flush
  with them, not indented under One session: `h3` "Roles you'd like" 14/20 600 · `.quiet-line` "A wish, not a plan:
  the orchestrator follows it or says why not." · a `role="group"` of rows `label.rv-row.br-role` (the checkbox is
  inside the label, so the whole row is the target): checkbox 16 · mark 15 · name 14/500 · `.tag` "Suggested" on
  Brief's picks, which start ticked · the role's "use when" 13 `--soft` on the same line, cut with an ellipsis (its
  `title` has all of it). Row 32 px. Phone: name and tag, then "use when" on one line under them; row at least 44 px,
  checkbox 22. `dir="auto"` goes on the name's own span, never on the row, so a right-to-left name stays beside its
  box.
  - More than six roles: the ticked and the suggested first, then others up to six; the rest behind `.rv-link`
    "8 more roles", which opens them in place and stays open on this brief.
  - A role that names a skill this Mac doesn't have, ticked or not (the orchestrator may pick any): one `.or-warn`
    "The Designer names the skill `access-check`, which isn't installed on this Mac. It would start without it and
    say nothing. Open the role". Several: still one `.or-warn`, "3 roles name skills that aren't installed on this
    Mac: Designer (access-check), Coder (repo-tests), QA (ghost). Each would start without them and say nothing.
    Open Roles".
  - Loading: three `.skel`, "Reading the roles". Failed: `.fail-line` "The roles couldn't be read: …" + Try again.
    None on: "No role is switched on, so the orchestrator would work alone."
  - Under the box, `.quiet-line`: "Mode, model and effort below are the orchestrator's. Each role has its own."
- **Make it stronger** with an orchestrator leaves out the techniques it replaces (Subagents, Teams, Workflow, Batch,
  Code review, Fresh eyes) and says so in one `.quiet-line` at its head: "Left out with an orchestrator: Subagents
  and Code review. It plans its own helpers and its own review. One session brings them back." (Only the ones this
  brief had.)
- Above the cost line, `--faint`: "Read 8 lines of project memory." or "Read 40 of 312 lines of project memory: the
  pinned and newest first." Nothing when none was read.
- Foot button: "Start with an orchestrator" or "Start in tidepool". `⌘↵` while the switch is on; off, the page is
  today's page, with no key and no hint.
- Home's start box gains nothing but a line in More options ("With an orchestrator"): nothing under the box, no
  hint beside it [80]. New session's form gets the same two-way choice as a `.seg` under Mode, One session chosen.
- Keys: arrows move between the two radios; `⌘↵` starts.

### 1.2 The plan

One body (`.or-plan`), in three places [14]: Home's sheet, under the orchestrator's turn in the conversation
(`section.turn-ask.rv-sheet`, padding 12 16 16), and a sheet over Crew at `#/s/<id>/plan` (`.sheet.center`, on a phone
`.sheet.full`).

**Layout, top to bottom, gap 12:**

1. `.qa-q` the plan in a few words, written by the orchestrator: "Three roles, one after another".
2. `.hm-said`: what it is for, and how it ends: "For 'Add a notifications page to settings'. One pull request at the
   end."
3. `ol.or-rows`, hairline above each row and under the last. A row (`li.or-row`) is a grid
   `16px 116px minmax(0,1fr) 28px`, column gap 12, padding 10 0:
   - `.or-n` the order, mono 12 `--faint`, right-aligned. Roles at the same time share a number, get `.tog` (a 2 px
     `--line2` bracket on the left edge) and the words "At the same time".
   - `.or-who`: mark 15 + name, 14/20 600. The name links to the role.
   - `.or-does`: one sentence in `--ink`; under it `dl.or-facts` (13/18, wraps, gap 2 16): "May touch" + folders ·
     "Done means" + words · in `--trouble` "Waits for you after 'Offer directions'" · "Its own worktree".
     A step that stops only on a condition reads, in the same colour, "May wait for you after 'Try to break it', if
     a finding is serious": the role's own condition, lower case after "if", no full stop [117].
     `dt` is `--faint`, `dd` `--soft`.
   - `.or-grip` 28×28: the handle. Hidden until the row is hovered or the handle has focus (always visible on touch,
     where it is a 44 px "more" button).
4. `button.or-add` "Add a role" (`--accent-ink`, 13, a 12 px plus).
5. `.or-why`: `b` "Why this team" (`--faint`) + the orchestrator's sentence, 13/18 `--soft`, max 68ch.
6. `.or-gate`: gate marker + "Nothing starts until you approve."
7. `.hm-acts.or-acts-foot`: `.btn.primary.big` **Approve and start** `kbd 1` · `.btn.big` **Work alone instead**
   `kbd 2`.
8. On Home and in the sheet only: `.qa-list > .qa-opt.qa-words` with `kbd 3` and the placeholder "Or say what to
   change" (short enough for 320 px). In the conversation this is left out; the message box below reads "Or say what
   to change" while the plan waits.

**Editing a row.** Enter or a click on the handle opens `.or-edit` under the row (grid `116px 1fr`, gap 8 12): Role
(`select.inp`), What it does (`textarea`, 2 rows), May touch (`input`, mono), Done means (`input`); then Move up, Move
down, Remove and, pushed right, a primary Done. One row open at a time. Esc or Done closes and returns focus to the
handle. An edit is kept in this tab and goes with Approve, which always sends what is on screen [116]. While the
plan differs from the one proposed, one quiet line (`p.or-note`, `role="status"`) sits above the rows: "Not saved
yet: it goes with Approve." The edit stays through a poll, a trip to another page and a reload of this tab; another
tab or device shows the plan as proposed. A poll never redraws a row or a question you are typing in or pressing.
Remove says "Coder taken out of the plan. Add a role brings it back." (a toast with Undo in the hub).

**Moving a row.** Drag the handle; or focus the handle, Space to lift (`.lift`: `--accent-wash`, 1 px `--accent-ink`
edge), ↑ ↓ to move, Space to drop, Esc to put back; or ⌥↑ / ⌥↓ without lifting; or the two buttons in the edit [15].
A live region says "Lifted. Arrow keys move it, Space drops it, Escape puts it back." and "Coder is now step 1 of 3".

**What a move means [98].** The order on screen is the order that runs: the numbers always rise from top to bottom,
and a move changes when the role runs, never only where its row sits. A row that lands between two rows of the same
step joins that step ("At the same time"); anywhere else it becomes a step of its own, and the steps after it count
on. A row left alone in its step loses the bracket and the words. The title ("Four roles in 3 steps"), the overlap
warning and the words said ("Researcher is now step 3 of 4": the step, not the row) follow at once. The edit has a
checkbox "At the same time as the row above" for joining a step without dragging. Removing a row says so in the live
region: "Took the Researcher out of the plan."

**Number keys [106].** A number drawn on a control is a key that works there: `1` `2` `3` on Home's card and in the
sheet over Crew; a role's choices by their numbers on Home, in the conversation and in Crew's detail, while focus is
inside that card or question (not while typing, not in the moment the card came up). Where the keys can't work, the
numbers aren't drawn.

**Handle's name:** "Designer, step 1 of 3. Enter changes it, Space lifts it to move". `aria-expanded` when open.

**States**

| State | What shows |
|---|---|
| Waiting | as above. The session's head is rose-washed (`data-now="needs"`), its line reads "The plan waits for you" |
| Loading / slow | "The orchestrator is writing its plan" + "It reads the brief and the code first. This usually takes under a minute." + three `.skel`. No buttons. `aria-busy` |
| One role | title "One Coder"; one row; same buttons. With "Small plans start by themselves" on, this never shows: the plan is a line in the conversation |
| Very many, long names | rows wrap inside their columns; the sheet scrolls; shared numbers and the bracket; on a phone the action row stays stuck to the bottom |
| A skill is missing | `.or-warn` under the row: "The Designer names the skill `access-check`, which isn't installed on this Mac. It would start without it and say nothing. Open the role". Approve stays possible |
| Two roles overlap | `.or-warn` under the later row: "The Designer and the Coder may both touch `hub/settings/`. Two roles never edit the same files at once: change one of them, or let them run one after another." [17] |
| Edited, not approved yet | `p.or-note` above the rows: "Not saved yet: it goes with Approve." There is no save of its own, so no "failed to save" state: an Approve that fails says so in the Offline and refused rows, and the rows keep what you typed [116] |
| Offline | `.fail-line`: "You're offline. The plan is as it was at 14:01; approving waits until the hub can be reached." + Try again. Approve is `aria-disabled` |
| Approved | rows stay, without handles or Add; `.or-said` with the open gate marker: "You approved the plan at 14:02. The Designer started." In the conversation the rows fold away and the same `.or-said` line stays, with "Open the plan", for as long as the page is open: that line is where moment 3 plays, and focus moves to it (`tabindex="-1"`). A page opened later shows the one-line note. Crew becomes the team's Crew in the same moment, without a reload |
| Didn't load | `.fail-line` in the plan's place: "The plan didn't load: the hub didn't answer." + Try again. Never an empty box under a head that says "Needs you" |
| Nobody (works alone) | no sheet. One `.turn.note` with the orchestrator's mark: "Working alone: this is one small change, and a team would cost more than it adds." Nothing on Home [13] |
| No roles left | Approve says "The plan has no roles. Add one, or choose Work alone instead." |

**Widths.** `.or-plan` is a container. Under 520 px wide: the row becomes `16px 1fr 28px`, the sentence drops under
the name, the edit's labels sit above their fields. At 1440, 1024 and 900 the three-column row holds. At 320 the facts
wrap one per line.

**On a phone [105].** The action row is stuck to the bottom of the plan and the conversation's jump-to-latest arrow
never sits on it. A row's handle is a `⋯` button, 44 px, named "Change the Designer's row"; it opens the edit, which
scrolls fully into view and unsticks the action row while it is open. A role's name is plain text, not a link (the
role opens from the edit). No keys are drawn.

**An edit opens in view** at every width: the whole `.or-edit`, its Done button included, above the composer.

**Motion.** Approve: moment 3, the gate marker parts and the answered line rises (`motion.md`). The edit opens with
`crew-in` 160 ms.

### 1.3 The team in Crew and Map

Crew and Map are extended [20].

**First, on purpose: make the three old corners square.** In this change set `border-radius: 0` on `.crew-strip`
(11 px today), `.proj-pill` (10 px) and `.crew-from` (12 px) in `hub/ui/app.css`, for every session, with or without
a team. Phase 0 left them alone; the contract says square corners everywhere, and the new tiles, rail and sheets
beside them are square. Say it in the commit, and re-shoot Crew and a session's head for a plain session at the five
widths: this is the one place where a plain session's pixels change in phase 1 (check 6 below excepts exactly these
three corners) [59].

For a session with an approved plan, `.crew-board` starts with:

1. `.or-run > header`: **Plan** · "Approved 14:02 · 3 roles, one after another" · spacer · `.rv-link` "Open the plan"
   (`p`) · `.btn` "Stop everything" while anything runs. Stop everything asks once, in place: "Stop all 3 roles? Their
   work so far is kept." [Stop everything] [Keep going].
2. `ol.or-rail`, flex, gap 2. One `li` per role in the plan's order: padding 8 10, `--field`; `.who` (mark 10 + name,
   13 600) and `.st` (step line + 12/16 words). `.run`: 16% `--go` mixed into `--field`, `inset 0 -2px 0 var(--go)`,
   words in `--go` ("Step 2 of 6"). `.waits`: `--del-wash` over `--field`, 2 px `--trouble` underline, "Waits for
   you". `.done`: 2 px `--done` underline, "Done · 14 min". `.bad`: 2 px `--trouble`, "Not finished". To come: plain,
   "After the Designer". Label: "The plan, as it runs". **Hidden when Crew's main column is under 420 px** (a phone):
   the tiles say the same.
3. The lead tile as today (`.crew-tile.lead`), with the orchestrator's mark and what it is doing in `.crew-big`:
   "Following the Designer", "Waiting with the Designer for your answer", "Passed the Reviewer's finding to the same
   Coder", "Reported. Pull request #128 is open."
4. Sections (`.crew-sec`): "Waits for you · 1" or "Working now · 1" (`h3.go`), "To come · 2", "Done · 2".

**A role's tile** (`.crew-tile`): header = mark 15 + name (`.crew-open`, the whole tile is its target) + start time;
`.crew-now` the step in hand, or (`.strong`) why it waits; when done, `.or-over` a file icon + the file it handed over
(mono, `--accent-ink`); footer = step line + words ("Step 2 of 6"; for a role still to come, its count: "5 steps",
so the tile doesn't say "After the Designer" twice). Edges: `.s-running` as today; `.s-waits` 3 px `--trouble`;
`.s-done` 3 px `--done`. A waiting tile carries a primary **Answer**; a failed one **Ask the orchestrator to carry on** [103]. The tile's name for
screen readers: "Designer: Step 2 of 6. Research patterns".

**The detail** (`.crew-side`, as today), for a role: header mark + name + close; "Version 3 · Opus 5.5, high · Open
the role"; then `.crew-block`s: **Waits for you** (the whole gate body, answerable here) or **Now**; **Its steps**
(`ol.or-trail`: 8 px squares on a 2 px line, done / in hand / to come, each done step with "Produced: …"); **Handed
over to the Coder** / **Was handed** (files); **Sent back to it** (the Reviewer's words, and "The same Coder
continues, with what it already knows."); **What it was given** ("The brief, word for word, and the plan's row for
this role. Open the brief"); **Stop this role** + "Its work so far is kept on its branch."

**Map** for a team (`.or-map`): grid `200px 1fr`, gap 28. Left, the orchestrator's `.map-node`. Right, the roles in
the plan's order as `button.map-node` (mark, name, step line, words), and between two of them `.or-hand` (a block of
running text, min-height 32, padding 7 0 7 16, a 2 px left line, 12/18; file names wrap with the sentence): "Will hand over `mock-up.html`, `decisions.md`", then "Handed over …" with the line in
`--done`; "· 1 finding came back" when a Reviewer sent something back. Under 720 px the two columns stack [23].

**The session's head when it is narrow.** With the side panel open at 900 px the session's pane is about 300 px
wide. Under 460 px of pane (`@container pane`) the "1 working" strip keeps its mark and count and drops its word, and
the project's mark stays without its name, so Chat, Terminal and Crew fit down to 360 px of pane; under that the
hub's own rule moves the three into the ⋯ menu, for every session. On a phone the strip is not shown: the line under
the title says it.

**The head's button [118].** When the session needs you its head carries one button after the status word, in
every view (Chat, Terminal, Crew): "Open the plan" while a plan waits, "Answer the Designer" while a role waits
(the oldest question's role; the count beside it says how many). It opens the plan's sheet, or shows the
conversation with focus on the question's first answer; Esc from the sheet returns focus to the button. In a narrow
pane the button stays and the line beside it gives way. Not on a phone yet (polish list): there the rose "Needs
you" under the title and the conversation icon do it.

**Notes in the conversation.** A note that holds running text with a file name or a link in it ("The Designer handed
`mock-up.html` and `decisions.md` to the Coder.") is a block of text with its 14 px mark inline at the start, not a
flex row: as a flex row each file name becomes a column and the sentence breaks apart at 300 px.

**Sidebar.** Nothing new [24]. The session's second line (`.sub .what`): "Planning", "The plan waits for you"
(`.st-needs`), "Designer working", "Designer waits for you", "Coder working · Designer done", "Coder working · 1
finding", "Done · PR #128 open". The session's head in its pane says the same words, not the orchestrator's last
message. Phase 2 [103]: the Crew fold lists each role: `.crew-mark` (6 px; jade working, rose `.c-waits`, periwinkle
done), name, and in `.crew-state` "2/6", "waits", "done".

**Home's row** for the session shows the same line. A plan's row leads with the orchestrator's mark and "Plan", then
the plan's title ("Four roles in 3 steps"), not its summary alone. Phase 2 [103]: before the line, a step line with
one square per role (`aria-label` "The team: one square for each role").

**Several needs from one session on Home [102].** One card for a session, never two. The card shows the need that
blocks the most: the plan before any role's question, then the questions, oldest first. Its head says how many wait:
"Designer waits for you · 1 of 2". Answering one puts the next in the same card, in place: the answered line shows
for a moment as it does for one need, the new question is announced, focus goes to its first choice, and no moment
plays twice. Folded, the session is one row with "· 2 waiting" after its line. The count at the top of Home counts
needs ("4 things need you"), the sidebar's count counts sessions.

**A role's gate** (on Home, in the conversation, and in Crew's detail), `gateBody` in the mock-up: `.qa-q` the role's
question · `.hm-said` "Step 3 of 6, 'Offer directions'. Both are drawn in `directions.html`. The Designer would pick
B: fewer decisions on a phone." (the file is a link) · `.qa-list[data-cols=2]` of the role's options (`role=radio`),
then the words field · `.or-gate`: "The Designer stops here until you answer. Your words go back to the same
Designer." Only the person's answer opens a gate. Answered: "You answered the Designer: B, a switch per channel. It
carries on with that." The line stays while the page is open and is a one-line note afterwards; focus moves to it.
In a column under 420 px (Crew's detail, a phone) the choices are one per row. The question is `--ink`, the file a
link inside its sentence.

**Between your answer and the role's next step [104]** nothing says "Waits for you" any more, anywhere: the tile
moves to "Working now" with `.crew-now` "You answered: B, a switch per channel" and the step line's word "Carries
on", no Answer button and no rose edge; the lead tile reads "Passing your answer to the Designer"; the rail's cell is
`.run`; the session's line is "Designer carries on".

**States of Crew**

| State | What shows |
|---|---|
| Working | rail with one `.run`; "Working now" |
| Waits for you | the rail's cell and the tile in rose; section "Waits for you"; the session's head rose-washed |
| A role failed | tile `.s-failed`, `.crew-now.strong`: "Ended without a report at 'Test'. Nothing is marked done." + **Ask the orchestrator to carry on** (opens the conversation with the composer focused and "Carry on with the Coder from 'Test'." typed, not sent) [103]. Rail `.bad` "Not finished". Never shown as done. The section "Not finished" comes after "Working now" and before "To come" [100] |
| Stopped when the session closed | the session is closed, so it has no Crew: the line is in its conversation [101]. `.fail-line.calm`: "The session closed while the Coder worked. Nothing was lost: its commits are on its branch, and the orchestrator can wake the same Coder." + Resume the session. Once resumed, Crew shows the tile as "Stopped" |
| Didn't load | "The team didn't load: the hub didn't answer." + Retry |
| Very many roles | the grid wraps as today (4, 3, 2, 1 columns by container); the rail's cells shrink to their mark and step line, names ellipsed; over 8 roles the rail scrolls sideways inside itself |
| Finished | every cell `.done`; lead tile "Reported. Pull request #128 is open."; no Stop |
| Loading | skeleton blocks where the rail and tiles will be; `aria-busy` |
| A plain session | exactly today's Crew. No rail, no plan line, no marks |

**Motion.** Moment 1 when the team first shows; moment 2 on a handover (`motion.md`).

**Changed outside the hub [109].** When the hub finds that something other than the person changed this session's
decisions or files (`outside` in `GET /api/orch/<sid>`: `at`, `what`), it has already put its own record back; the
page says so, in the trouble colour, where the decision lives:

- In the conversation, one `.turn.note` per change at its time, with the warning mark: "20:35 · Something other than
  you changed this session's record (`person.json`: another session's decisions). The hub put its own back: it
  doesn't count as your approval." `role="alert"` only when it arrives while the page is open.
- In Crew and on the plan (waiting or approved), one `.or-warn` above the plan line however many changes: "Changed
  outside the hub, 2 times, last at 20:35: not your approval. The hub put its own record back." + **What changed**,
  which opens the list (time · what) in place. It stays for the life of the session; it has no dismiss.
- The session's line and Home are unchanged: nothing waits for the person because of it. Health has its own row.

**A role left out [111]** (`plan.dropped`): under "Why this team" in the plan, one `.or-note` per role, in the
server's own words: "The Reviewer role's own version for tidepool was left out (changed outside the hub): it runs
as it is everywhere."

**With the switch off [110].** Everything of the orchestrator is gone from the page, except in a session that was
waiting for the person when it was switched off: its conversation ends with one `.turn.note`, "This session waits
for your answer, and Orchestrator and roles is switched off. **Turn it on to answer**" (to Settings › Features).
Its line in the sidebar says "Orchestrator is switched off". Not on Home, not in any count.

**Colour in Crew.** The section label "Waits for you" and its tile's edge are rose; jade is only for "Working now".
The lead tile's edge follows what the orchestrator does: jade while a role works, rose while it waits with a role
for the person, none when all is done.

**Keys in Crew.** As today, plus `p` opens the plan (the key line at the foot says "p plan" there); Enter on a tile
opens its detail; Esc closes the detail, then Crew. One Esc closes what one key opened: the detail opened with Enter
and the plan opened with `p` each close on the first Esc, and focus goes back to the tile or to "Open the plan".
When the rail holds more cells than fit it is one tab stop ("The plan's steps", arrows scroll it) and keeps the
working cell in view.

**On a phone [105].** Crew opens from the session's `⋯` menu, as for every session, and so does Map: the Tiles/Map
switch isn't drawn. No rail. A tile opens its detail over the whole pane.

**Not in phase 1 [103]:** the per-role fold in the sidebar, the squares on Home's rows, a number for what each role
used (the hub has none; never an invented one), and waking a single role without the orchestrator.

### 1.4 Settings › Roles: the list (`#/settings/roles`, `g r`)

In the Sessions group after New sessions; hidden when the feature is off. `.set-body.wide` (880).

- `h1.set-title` "Roles" with `.btn` **New role** on the right.
- `.set-lead`: "A role is a way of working: its steps, where it waits for you, and the skills it brings. An
  orchestrator picks from these." Only while every role listed is a starter still marked Draft, it goes on: "The four
  here are drafts. Change them until they work the way you do." (With other roles in the list that sentence is false.)
- `.ro-list` of `a.rv-row.ro-item`: grid `30px 1fr auto`, gap 16, padding 12 8. Mark 30 · name (600) + `.tag` "Draft"
  + `.tag.warn` "1 skill missing" / "1 proposal" · under it "use when" (13 `--soft`, 2 lines at most) · right, stacked
  and right-aligned: the step line, then "6 steps · version 3" (12 `--faint`), with "· 14 runs" after it only when
  the role ran in the last 30 days (never "0 runs"). The right column has one width for every row (the widest
  meta line), so the text beside it wraps at the same place in each.
- `section.rv-sec` "Agents Claude Code already has" + count: `.or-note` "Files in `.claude/agents`. An orchestrator
  can use them as they are. They have no steps here until you make one a role." Rows `.ro-item.plain`: a plain mark,
  the file's name (mono), its description, where it lives, and `.rv-link` "Make it a role" [38].
- Screen-reader name of a row: "Designer, draft. 6 steps, waits for you once. Version 3."

| State | What shows |
|---|---|
| Empty | `.empty`: **No roles yet** "A role is a way of working an orchestrator can hand a part of the job to. Start from the four drafts and change them until they work the way you do." [Add the four starter roles] [Write one from nothing] |
| Loading | three `.skel`, "Loading the roles" for screen readers |
| Very many, long names | names ellipse on one line; the right column keeps its width; no paging under 100 |
| One can't be read | `.fail-line`: "The Researcher couldn't be read: its file isn't valid (`roles/researcher/role.json`, line 14). The others are fine. Its last good version is in its history." + Go back to version 1. The others list normally |
| A proposal waits | `.tag.warn` "1 proposal" on the role, and a count on Roles in the Settings nav |

Phone: the right column drops under the text as one line (step line · "6 steps · version 3"). Keys: `j` `k`, Enter,
`n` new role.

### 1.5 A role's page (`#/settings/roles/<id>`, parts `/skills` `/receives` `/doing` `/history`)

The parts are sections of one page; a part's address scrolls to it [27]. Top to bottom:

1. **Head** `.ro-head`, grid `40px 1fr auto`, gap 16: mark 40 in `--ink` · `h1.set-title` name + `.tag` "Draft" +
   "Version 3" (mono 12 `--faint`) · `.acts`: `.btn` **Try it** `kbd t`, `.icon` More (Duplicate, Turn off, Reset to
   the starter on a role that came with the hub, Delete).
   Second row, from column 2: `.ro-when` 15/22 `--soft`, with `b` "Use when" in `--faint`.
2. **Warnings and proposals**, only if any, margin-top 16: a missing skill (`.or-warn`), a project's own version
   (`.fail-line.calm` + old/new rows), a waiting proposal (`.rv-sheet.lp-sheet`, phase 3).
3. **`.ro-sum`** 15/22, max 64ch, margin-top 20. Generated: "{Six} steps. It waits for you {once}, after '{step}'."
   or "It never stops to ask: it reports at the end." + " It checks a list after '{step}'." + " {Three} steps bring
   their own skill." [26]
4. **`.ro-jump`**: `.rv-link`s "Skills 4", "What it receives", "How it is doing", "History 3". 13 px, gap 16.
5. **`.ro-two`**: grid `1fr 232px`, gap 24 40, margin-top 24; one column when the body is under 640 px.
   - Left: `.ro-cares` (`b` "What it cares about" 13 `--faint`, then text `--soft`, max 64ch), then the line. Longer
     than five lines, it shows five and a `.rv-link` "Show all" (then "Show less"); focus in the text shows all of
     it. Why: the starters' own text runs to three paragraphs, and the steps are what the page is for.
   - Right: `dl.ro-facts`, each fact padded 10 0 with a hairline above: **Model** (`select.inp`: "Default: the
     session's" and the models), **Effort** (Default, Low, Medium, High), **Tools** (words + "Change"), **Room** ("3,680 of
     8,000 characters" with both numbers in mono, `.meter` 4 px with `--accent-ink` to `--v`, and 13 `--soft`: "Its
     instructions, steps and proof. Skills aren't counted here. When it is full, a change must also take something
     out."), **Used** ("Ran 6 times in the last 30 days" + "The
     same in every project." or a link "tidepool has its own version").

**The line** (`ol.ro-line`), label "The Designer's steps, in order" [25]:

- A step, `li.ro-step`: grid `24px 1fr 28px`, column gap 16, padding-bottom 20. A 2 px `--line2` line runs down at
  x = 11 behind the numbers (`::before`).
  - `.ro-num` 24×24, `--panel` fill, 1 px `--edge`, mono 12.
  - `.ro-name` 15/24 600 · `.ro-do` 14/20 `--soft`, max 64ch, margin-top 2 · `.ro-makes` 13/18, margin-top 8:
    `b` "Produces" (`--faint`) + words, then the step's skill as `.tag.mono` (a link to Skills; `.warn` and "missing:"
    when it isn't installed).
  - `.or-grip`, as on a plan row: "Step 3, Offer directions. Enter changes what happens after it, Space lifts it to
    move".
- **Wait for me**, `li.ro-gate.wait` after the step: `.ro-cut` (a 20 px gap in the line, `--panel`, holding the 24×6
  rose bar) · `.ro-gate-t` "Waits for you" 14/20 500 `--trouble` · `.ro-gate-d` 13/18 `--soft`: what it stops with and
  where the answer goes ("It stops with the two directions. Your answer, in your own words, goes back to the same
  Designer."), or the condition ("Only when the plan is large: more than five files, or anything that can't be
  undone. Otherwise it carries on.").
- **Check the list**, `li.ro-gate.check`: `.ro-cut` holds a 10 px hollow square, 2 px `--done` · "Checks the list" ·
  "It can't finish the step until each one is designed." · `ul.ro-checks` of `.tag`s.
- **Carry on**: nothing is drawn. The line runs through.
- The end, `li.ro-end`: `.ro-num` filled `--done` with a tick · "Done means" · a list, `--soft`.

**Editing** [28] [29]

- Every name, sentence and "produces" is `[data-edit]`: press and type (`contenteditable="plaintext-only"`,
  `role="textbox"`, a label such as "Step 2, what to do"). Rest: no border. Hover: a 1 px `--line2` underline. Focus:
  `--field` fill with a 1 px `--accent-ink` ring 4 px out. Changed and not in use (`.dirty`): a 2 px `--accent-ink` bar
  10 px to the left of its paragraph, as tall as the paragraph (drawn on the parent, `:has(> .dirty)::after`, because
  the text itself is inline and wraps). Enter leaves the field; Esc leaves it too. `e` moves focus into the first text of the step
  in focus.
- The handle opens the step's edit (`.or-edit`): **After this step** (`.seg`, `role=radiogroup`: Carry on · Check the
  list · Wait for me), **Skill at this step** (`select`: None, or one of the role's skills), then Add a step below ·
  Remove step · Done [32]. "Check the list" opens a field for the list, one line each. The panel opens in view: it
  scrolls until all of it, or its top with the control that takes focus, is above the bar. On a phone the three
  choices are one to a row, 44 px each. A field's change never redraws the page under the pointer: the press that
  follows typing lands on what was pressed.
- Move a step: drag, Space-lift-arrows, or ⌥↑ ⌥↓.
- **The bar**, `.ro-bar`: `position: sticky; bottom: 0`, padding 12 16, `--raise`, 1 px `--line2`, a shadow upward;
  appears with `crew-in` when the first change is made. `b` "3 changes, not in use yet" · `input.inp` "What changed,
  in a few words" (optional) · `.btn` Discard · `.btn.primary` **Use them**. `role="region"`, label "Changes not in
  use yet". Use them makes one version and says "Designer: a new version is in use. New sessions get it; running ones
  keep theirs." Leaving the page with changes keeps them as a draft on this device and says so on return ("You left
  3 changes here on 17 Dec."). Discard says "Your changes were discarded." with Undo. The bar animates in once, when
  the first change is made, and never again while it stays. On a phone it is two rows: the sentence with a
  `.rv-link` "Add a note" (which opens the field above the buttons), then Discard and Use them, 44 px.

**Skills** (`#…/skills`) [33] [34]

- `.or-note`: "A skill is a set of instructions the role can bring. Always is read whole at every start. May use and At
  a step cost one line until they are needed."
- A row, `.ro-skill`: grid `1fr auto 28px`, gap 4 16, padding 10 0, hairline above. Name (mono 13) + `.tag` where it
  comes from ("Yours", "tidepool", "Plugins: better-a11y") · its one line (13 `--soft`) · `.seg[role=radiogroup]`
  "How the Designer gets interface-craft": **Always** · **May use** · **At a step** (reads "At step 5" when set; choosing
  it asks which step) · `.icon` remove ("Remove interface-craft from the Designer") · full width under them `.cost`
  12 `--faint`:
  - Always: "Read whole at every start: about 1,900 words, in every session that uses this role, whether it needs
    them or not."
  - May use: "Only its one line is read at the start. The role opens the rest if it needs it."
  - At a step: "Opened at step 5, 'Check accessibility, widths and motion'. Nothing is read before that."
- Missing, `.ro-skill.missing` (2 px `--trouble` left edge, `.tag.warn` "Not installed"): "Named by the step 'Gather
  several sources', but not on this Mac. The role would start without it and say nothing." + "Choose another skill" ·
  "Take it out of the step".
- `.ro-total`: "Skills read at every start add about **1,900 words** to each one, beside the role's own text." With no
  Always skill: "No skill is read at every start. Only the role's own text is." + `.btn` **Add a skill**.
- **Two measures, never added together.** Room is the role's own compiled text (instructions, steps and proof,
  without skills), in characters, against the role's `limit`: "N of LIMIT characters". A skill's cost is the words in
  its `SKILL.md` (the file split on whitespace), shown as "about N words", rounded to the nearest ten under 1,000 and
  the nearest hundred above. No tokens, no money, no percentage: the hub can't know the first two, and the third hides
  the limit.
- No skills: "No skills. The Designer works from its steps alone."

**The skills picker** (a `.sheet.center`, 880 wide, `min(640px, 84vh)` high; a bottom sheet on a phone)

- Head "Add a skill to the Designer" + close. `.ro-search`: a search icon and a field, "Find a skill by name or what
  it does"; typing filters both name and description.
- `.ro-pick`: grid `320px 1fr`. Left `.ro-pick-list` (`role=listbox`, "Skills on this Mac"), grouped under 12 px
  `--faint` headings "Yours", "In tidepool" (one group for each project that has skills), "Plugins"; each `.ro-opt` (`role=option`): name (mono 13) and
  its line (13 `--soft`); selected = `--accent-wash` + 2 px `--accent-ink`; one the role has says "on this role".
  Right `.ro-read`: name, where it lives and "about 1,900 words", **How the Designer gets it** (`.seg`: May use · At a
  step · Always, in that order, May use chosen), a sentence for the choice (for Always: "**Always has a cost.** Its
  1,900 words are read at every start of this role, in every session, whether they are needed or not."; for At a
  step, a `select` of the steps), then the skill's own text in `pre.txt` (mono 12/18, `--term`, scrolls).
- Foot: "It joins your other changes until you press Use them." · Cancel · primary **Add plain-words** (disabled, with
  "The Designer already has this one.", when it has).
- A project's skill says so in the reading pane, under where it lives: "Only tidepool has it. In another project the
  role starts without it." Why: a role is the same everywhere, a project's skill is not.
- Phone: the list alone; a tap opens the reading pane in its place with "All skills" to go back. Options 56 px.
- The search field has no box of its own, so its focus is drawn on its row: the hairline under it becomes 2 px
  `--accent-ink` and the search icon takes the same colour (`.ro-search:focus-within`).
- Opens with focus in the search field at a desk. On a phone focus goes to the close button instead, so the keyboard
  doesn't rise over the list before the person has seen it. The same rule for Try it (its task field at a desk).
- Keys: ↑ ↓ in the list, Enter adds, Esc closes, Tab stays inside the sheet, focus returns to Add a skill.
- States: no skills on this Mac ("No skills are installed. A skill is a folder with a SKILL.md."), nothing matches
  ("Nothing matches 'chart'."), a skill that can't be read ("Its file couldn't be read." in the reading pane).

**What it receives** (`#…/receives`) [35]

"Everything the Designer starts with. Nothing else is added." and, with changes waiting, "It is the version in use:
your changes aren't in it until you press Use them." A `select` "In the project" ("None picked: the role alone", then
each project) fills the parts that depend on one. Then five `details.ro-part`, the parts as the hub's API gives them
(summary 44 px: chevron, `b` the name, a 13 `--soft` gloss, and at the right its size in mono 12 `--faint`, at the
right on a phone too, where the gloss is left out):

1. **The role** ("Version 3: what it cares about, its steps and where it waits, done means, and how to record a
   step." · "about 880 words"): the one text the hub writes, in `pre.txt`.
2. **Skills read at its start** (their names, or "None read whole"; the size only when there is one, never "about 0
   words").
3. **Principles and memory**: what the project's memory kit adds, or "This project has no memory kit, so a role
   starts there with no principles and no memory."
4. **Claude Code's own system prompt, which the hub doesn't change** ("not shown"): "Named, not shown: it is Claude
   Code's own, and the hub doesn't change it. Every session starts with it."
5. **The task** ("varies"): "Not part of the role. The orchestrator writes it at launch: the brief, word for word, as
   a file, and this role's row of the approved plan."

The numbers say order only if it is the order the parts really arrive in; if that can't be shown, the parts carry
no numbers. A part that is open stays open when the project changes. (Was six parts cut from the role's own text.
The role's text is one text, and leaving out Claude Code's own prompt made "nothing else is added" untrue.)

**History** (`#…/history`) [30] [31]

"Going back makes a new version, so nothing is lost. Sessions already running keep the version they started with."
Rows `.ro-ver`, grid `40px 1fr auto`: "v4" (mono) · what changed (500) and who and when (13 `--soft`: "You · 12 Dec",
"A dream proposed it and you said yes · 17 Dec", "Came with the hub · 1 Dec") · `.tag` "In use" or `.btn` **Go back to
this**. A version made from a proposal shows its old/new rows under it; any other opens them on a press. Go back says
"Back to version 3, as a new version. Nothing is lost."

**Try it** (`t`) [36]

A `.sheet.center` 640 wide (a bottom sheet on a phone), "Try the Designer". It starts a normal session that runs as
the role and opens it; phase 1 has nothing behind a scratch folder, a live trail in the sheet or a stop button, so
none of them is drawn.

- "Give it one small task. It starts as a session of its own in the project you pick, working with you as the
  Designer: where a step waits for you, it stops and asks you there. It works in the project's own folder, as any
  session does."
- With changes waiting, `.or-note`: "It runs as version 3. Your changes that aren't in use yet aren't in it."
- `select` "In the project" · directly under it, one `.or-warn` for each skill the role names that the chosen project
  lacks ("It names the skill `repo-tests`, which atlas-notes doesn't have. It would start without it.") · `textarea`
  "The task" ("One small task, as you would give it to a person").
- "In a worktree of its own" (a checkbox, set as New session sets it, shown only where New session shows it): "The
  project's folder isn't touched."
- Foot: "The session opens when it starts." · Cancel · primary **Start it**. An empty task says "Give it a task first."
  and puts focus in the box.
- Focus opens in the task at a desk and on the close button on a phone; Tab stays inside; Esc closes and focus returns
  to Try it.

**States of the page**

| State | What shows |
|---|---|
| Changes not in use yet | ticks on changed text, the bar |
| A missing skill | the three warnings [34] |
| A project's own version | `.fail-line.calm`: "In tidepool this role differs in one place. Everywhere else it is as shown here." + "Use this one in tidepool too", and the old/new rows (signs labelled "Everywhere" and "In tidepool"; an empty model or effort reads "Default", never "nothing"). Shown and cleared here, never made here: one comes from a proposal answered "Only in tidepool" (phase 3) |
| Full | Room "7,680 of 8,000 characters" and "It is nearly full: a change must also take something out." A proposal shows a second old/new pair for what it would take out, and says so in `.dr-from` |
| Hasn't run | "How it is doing": **It hasn't run yet** "After its first run, each one is listed here with how it ended: accepted, sent back, or changed by you." |
| Loading | head and three `.skel`; never an empty line |
| Changed outside the hub | `.fail-line`: "This role's file was changed outside the hub. What you see is the file as it is now." + "Keep it as a new version" · "Go back to version 3" |
| Turned off | the head says "Off: an orchestrator can't pick it." with "Turn on" |

**Widths.** On a phone the way back is the hub's own crumb in the top bar ("Roles / Designer"), not an arrow of this
page's. Texts changed in place are 16 px on a phone, like every field. 1440 and 1024: line and facts side by side. 900 with the panel open, and anything where the body is under
640: facts under the line. Phone: head stacks (mark 30, name; "use when"; then Try it full width), handles are 44 px
"more" buttons, the Skills choice drops under the skill at 44 px high, History's button drops under its text, the bar
is full-bleed with the safe area under it. The jump links are a two-column grid (44 px rows, no row gap), and a role's
tags in the list wrap under its name rather than cut it.

**Keys.** `e` edit the text in focus · `t` try it · on a handle: Enter, Space, ↑ ↓, ⌥↑ ⌥↓ · `g r` the list.

### 1.6 Settings › Features (phase 1's switches; later phases add theirs)

A `.set-sub` "Working with a team" above the existing switches (now under "As today"). Each `.set-row`: name (500) +
description (13 `--soft`) + `.switch[role=switch]`. A dependent switch is indented 24 px and only shown while its
parent is on. After a change `.set-said` says "Saved. Pull requests is off."

| Key | Name | Description | Default |
|---|---|---|---|
| `feature_orchestrator` | Orchestrator and roles `.tag` Trial | A session can plan a small team of roles and show you the plan first. Off: sessions start as today, and Settings › Roles is hidden. Your roles are kept. | on |
| `orch_small_plans` | Small plans start by themselves | A plan with one role besides a Reviewer, working only in the session's folder, starts without asking. Larger plans always ask. | off |
| `feature_prs` | Pull requests | Follows the pull requests your sessions open: checks, comments, and what waits for you. Asks GitHub only about open ones. Off: nothing is asked, and what was followed is kept. | on |
| `feature_learning` | Roles learn | Dreams look at how each role's work ended and may propose a change to it. Nothing changes without your yes. Off: no proposals, and no "How it is doing" on a role. | on |
| `feature_templates` | Templates | Keep a request you make often, with its blanks. Off: no Templates tab in Brief, and no offers. | on |
| `templates_weekly` | Look for patterns every week | Reads what you typed in the projects you allowed, on this Mac, and proposes at most a few templates. | off |

The four features ship **on**; "Small plans start by themselves" and "Look for patterns every week" ship **off**
(the owner's decision). "Orchestrator and roles" keeps its Trial tag. "Roles learn" is only shown while "Orchestrator
and roles" is on. [60]

**Off means no trace.** Check each: no nav row, no tab, no section on Home, no rail in Crew, no key (`g r`, `g p`,
`g t` do nothing), no route (the address shows what any unknown address there shows: the ordinary "not here" page, or Appearance for an address under Settings), nothing in Go to, and no work behind
the scenes: no request to GitHub, no evidence handed to a dream, no finder. Turning it on again brings everything
back as it was.

**On and unused means a way in and nothing else** [78]. On is what a person gets, so check this as strictly as off,
on an install that has never used any of it (mock-up: States, "Everything on, nothing used yet"):

| Where | With all four on and nothing used |
|---|---|
| Home | exactly today's Home: no "Pull requests" section, nothing under the start box, no card, no count |
| Sidebar, a session, its panel, Crew, Map | exactly today's, but for the three corners of 1.3 |
| A written brief | one quiet line, "Starts as one session. Use an orchestrator instead" (1.1) |
| Brief's tabs | a third tab, "Templates", with no count; its page is the empty state of 4.1 |
| Start boxes | one more line inside More options; a `.seg` in the New session form; "Run as" in More options, and in the toolbar only as today (1.7) |
| Settings | "Roles" in the nav with the four drafts; the six switches |
| Go to, keys | Roles, Templates, Pull requests; `g r`, `g t`, `g p` |
| Health | no new failing row: a missing `gh` is a note (2.3) |
| Behind the scenes | nothing: GitHub is asked only while an open pull request is followed; nothing typed is read until projects are ticked and Find patterns is pressed; a dream gets evidence only after a role has run |

Nothing announces any of it: no tour, no "New" tag, no first-run card, on a new install or after an update [83].

### 1.7 New session: "Run as" (today's `agentMenu`; a menu, not a feature) [108]

What it starts: **Claude**, as today. A **role**: a normal session with the role's text added, Claude Code's own
instructions kept (`POST /api/sessions {role}`). An **agent file**: `claude --agent <name>`, as its author meant,
which runs in place of Claude Code's own instructions.

**Where the pill is.** In the start box's toolbar only when the person has an agent file (today's rule) or when
something other than Claude is chosen: what a start will run as is never out of sight. With roles and no agent
file, "Run as" is a row in More options, beside "How it starts", and the toolbar is today's. With no role that is
on and no agent file there is no "Run as" anywhere. The pill's value is "Claude", the role's name, or the file's
name in mono.

**The popover**, the hub's own (as Mode and Model), one list in this order:

1. "Claude" · "The main agent, with no special role" (today's words).
2. Label "Roles": each role that is on, in the order of Settings › Roles. Its mark (14), its name, its one line
   (one line, ellipsed). A starter nobody has changed carries the quiet `.tag` "Draft", as in the list. Roles that
   are off or can't be read aren't listed.
3. Label "Agent files", and under the label one line, 12 px `--faint`: "Each runs in place of Claude Code's own
   instructions." Then each file: its name in mono, its description (today's rows).

A label shows only when its group has rows. Rows are choices and nothing else: no buttons, no warnings, no links
inside the menu. Over about eight rows the list scrolls inside the popover (60% of the window's height at most).

**Under the box**, in the note line that already says "2 sessions are already working…", plain `--soft` text, never
the warning colour:

- An agent file is chosen: "`reviewer` is an agent file: it runs in place of Claude Code's own instructions. A role
  adds to them instead. **Make it a role**". The link opens Settings › Roles with focus on that file's "Make it a
  role" (the same words, the same button); nothing is made from here, and what was typed in the box and the choice
  itself are still there on the way back. (No "a role was already made from it" variant: the hub doesn't record
  which file a role came from.)
- A role is chosen and it names skills this project lacks: the plan's own `.or-warn` line, once however many skills:
  "The Designer names the skill `web-design-guidelines`, which isn't installed for tidepool. It would start without
  it and say nothing. Open the role". Asked again when the project changes. Start stays possible.
- A role is chosen and nothing is missing, or Claude: no line.

**The preview line** prints what the hub will really run: `claude … --append-system-prompt-file …/<session id>/role.md`
for a role (the file is written at the start, in the session's own folder), `claude … --agent reviewer` for a file, today's line for Claude.

**With an orchestrator.** Choosing "With an orchestrator" sets "Run as" aside by itself: the pill leaves the
toolbar, the row in More options reads "Run as · The orchestrator hands the work to roles itself. You see its plan
first.", and `#say` says it once. "One session" brings back what was chosen. No message that sends the person to
undo a setting before Start.

**Several tasks.** The choice applies to every task in the form; the lines under the box show once.

**States**

| State | What shows |
|---|---|
| Feature off | exactly today: the pill only with agent files, "Claude" then the files in one flat list, no labels, no lines, no link, `--agent` in the preview |
| Roles, no agent files | toolbar as today; "Run as" in More options; the popover is Claude and "Roles" |
| Agent files, no roles on | pill as today; Claude and "Agent files" with its line |
| Roles still loading | Claude and the files at once; one `.skel` row under "Roles" |
| Roles didn't load | under "Roles" one row: "The roles didn't load. Try again" |
| The chosen one is gone, off or unreadable | the choice is Claude; nothing is said |
| Very many, long names | names ellipse, the list scrolls, the pill ellipses at 18 characters |

**Keys.** The pill is a button; Enter, Space or ↓ opens the list with focus on the chosen row; ↑ ↓ move through
every row across the groups (labels aren't stops), Home and End, Enter picks and closes, Esc closes; focus returns
to the pill. Rows are `menuitemradio` with `aria-checked`; each group has its label as its name, and the line under
"Agent files" describes that group.

**Phone.** The hub's sheet from the bottom, as Mode and Model; rows 44 px and their one line may wrap to two; the
link under the box is a 44 px target on its own line.

**Afterwards.** A session started as a role is a normal session. Its panel's Session block says "Run as · Reviewer,
version 3" (a link to the role); a session run from an agent file says "Run as · `reviewer`, an agent file".

---

## Phase 2. Pull requests

### 2.1 Where a pull request shows

| Place | When | What |
|---|---|---|
| Home, Needs you | it waits for you (a check failed, changes were asked for, a comment for you) | one `.hm-ask` sheet, kind "Pull request" |
| Home, "Pull requests" (after Finished, key `4`) | open and not waiting for you | up to 5 `.pr-row`s, then "N more"; header link "All" |
| A session's right panel, tab "Pull request" (`#/s/<id>/pr`) | the session opened one | its state in a sentence, checks, comments, Fix checks / Review / Open its page |
| A project's page | the project has open ones | the same rows, filtered; "All in tidepool" |
| `#/prs`, `#/prs/<project>` (`g p`) | always | Open, then History |
| `#/pr/<owner>/<repo>/<number>` | always | the page |
| The session's sidebar line | it has one | "Done · PR #128 open", "Done · a check failed on #128", "Done · PR #128 merged" |

The Home section is absent when nothing is followed: no heading, no "none yet" line, and key `4` does nothing. The
same on a project's page. This is the default state of a new install, since the switch ships on. No sidebar row [3].

**As built in phase 2** [124]. On Home a pull request that waits for you is a Needs-you row (title; project · "PR
#128" · why; time; "Open") that opens its page: nothing is answered in place. Not in this phase, so read past them
below: the `#/s/<id>/pr` address, the "nothing has moved for a week" line and its sheet, moment 4 on a merge, the
letter keys on the page (`f` `c` `v` `o` `x`; `⌘↵` and Esc stay), and "Remove the checkout" on a merged page (it
links to the project). The sidebar line reads "Done · PR #128: a check failed", "… merged", "… closed", "… open".
Home's key hint names `4` when the section is there.

### 2.2 A row (`a.rv-row.qrow.pr-row`)

Grid `16px 1fr auto auto`, gap 12. Mark: a working orb when an agent or a check is at work; a needs orb when it waits
for you; else `.pr-sq` 8 px (open: hollow; draft: hollow at 70%; merged: `--done`; closed: `--mark`). Then title
(`.q-t`, 2 lines at most) over `.q-line`: project mark and name · `#128` (mono 12 `--faint`) · the role that made it.
Then `.pr-waits` 13 px, always starting "Waits for": "Waits for you: a check failed" (`--trouble`), "Waits for a
reviewer", "Waits for checks" (`--go`), "Waits for an agent at work" (`--go`), or "Draft", "Merged", "Closed: done
another way". Then `time` since that began. Phone: the "waits" line drops under the title (row gap 2).

The mark's column never shrinks, whatever lays the row out (`.pr-sq`, `.row-orb`: `flex: none`); a long title
clamps, it doesn't squeeze the mark. The words when it isn't a wait [121, 122]: "Not checked yet" (GitHub hasn't
answered about it once), "Not on GitHub any more", "GitHub won't show it", "Not tracked", "Draft", "Merged", "Closed
without merging", and "Closed: done another way" once you said why. Never a wait GitHub hasn't confirmed, and never
the state twice.

Screen-reader name: "Add a notifications page to settings, tidepool, number 128. Waits for you: a check failed. 5
minutes."

### 2.3 The list page (`#/prs`)

`.rv-line`: "1 pull request waits for you" / "No pull request waits for you" / "Pull requests" (empty). `.rv-two`.
Main: "Open" + count, "History" + count (titles in `--soft` 400). Side: **Follow one more** ("For a pull request no
agent opened. Paste its link." + field + Add) and **How it stays up to date** ("The hub asks GitHub about open pull
requests only, less often when they are quiet, also while this page is closed. Last answer 14:02").

| State | What shows |
|---|---|
| Empty (where everyone starts) | `.empty`: **No pull request is being followed** "When a session opens one, it shows here and stays until it is merged or closed, whatever happens to the session. You can also add one that no agent opened." The side keeps "Follow one more"; "How it stays up to date" says "Nothing is asked of GitHub while none is followed." |
| One | Open with one row; no History heading until there is history |
| Very many, long names | titles clamp to 2 lines; Open lists all, waiting-for-you first, then by time; History shows 20 and "Older: 11 more"; pressing it puts the focus on the first row it added |
| Loading | three `.skel` |
| Offline | `.fail-line.calm` on top: "GitHub can't be reached. This is what it said at 14:02; nothing is guessed since." + Check now. Rows stay, as last known |
| `gh` isn't signed in | `.fail-line`: "The GitHub command line isn't signed in, so pull requests can't be followed. In a terminal: `gh auth login`" + Check again |
| Bad link pasted | under the field: "That isn't a pull request's link." |

**The GitHub command line, missing or signed out** [81]. Pull requests is on by default and most people follow none,
so this is quiet until it matters. While nothing is followed: Health lists "GitHub command line" as a note (no mark,
no count on the nav): "Not found. Needed only to follow pull requests, and none is followed." Nothing else says
anything. Once a session opens a pull request or a link is pasted: its row is kept with the word "Not checked yet",
`#/prs` shows the fail line above, and the Health row becomes a cross with its Fix line (`gh auth login`, or where to
get it). It is never a card in Needs you: being signed out isn't a question for you.

Keys: `j` `k`, Enter, `a` focuses the link field.

### 2.4 The page (`#/pr/<owner>/<repo>/<number>`)

The address names the pull request the way GitHub does: `#/pr/saltmarsh/tidepool/128`. github.com is assumed; another
host goes in front, `#/pr/<host>/<owner>/<repo>/<number>`. The record on disk is
`<host>__<owner>__<repo>__<number>.json`. The page never shows the address as text: the crumb says "#128", the title
line says the project and "PR #128". An address that matches no record shows the failed state ("That pull request
isn't followed here." + "Follow it" when the address is whole, "All pull requests" otherwise).

1. `.rv-line`, a sentence that says the state: "A check failed. It waits for you." · "It waits for a reviewer. 3
   comments are open." · "The Coder is fixing a check." · "Your request waits its turn: the session is busy." ·
   "Merged. This pull request is finished." · "Closed without merging." · "It waits for a reviewer, and nothing has
   moved for a week."
2. `.pr-title` 15/22: title (`--ink` 500), project mark and name, "PR #128" (mono).
3. `.rv-two`. Main: **one** `.rv-sheet.pr-sheet` (padding 16 20 20, gap 12) with the thing to do, then "Checks", then
   "What happened". Side: `dl.ro-facts`: **Made by** (role mark, "Coder, version 2", "in Notifications page · session
   closed") · **From the brief** (link) · **Branch** (mono) · **GitHub last answered** ("14:02" + "Check now") ·
   **Tracking** ("Stop tracking" + "Asks nothing, and can be undone.").
4. Top bar: `.btn` "Open on GitHub" with the external icon (`o`).

**The sheet, by state**

- **A check failed.** `.k`: `.tag.warn` "Failed check" + the check's name (mono). `h2` 20/26: the failure in one
  sentence, written by the hub from the log when it can ("The list has no empty state, so one test finds no text"),
  else "test (macos, py3.9) failed". `figure.pr-log`: `pre.txt` with the useful part of the log (the failing lines,
  at most ~20; the assertion marked with `mark` on `--del-wash`; long lines scroll sideways inside the block, they
  don't wrap), `figcaption` 12 `--faint`: "`test (macos, py3.9)` · failed 14:02 · 3 other checks passed. This is text
  from the check, shown to an agent as data." Then `.hm-acts`: primary **Fix checks** `kbd f` · "Open pull request"
  (on Home only) · quiet "Open on GitHub". `.or-note`: "Fix checks shows you the message first. Nothing goes to an
  agent until you send it."
- **The message** [40] replaces the buttons, in place (`.pr-msg`, hairline above, `crew-in`):
  - `.to` 13/18: "To **the Coder that built this**, through the orchestrator of 'Notifications page'. The session is
    closed; it will be resumed." Or, when that agent can't be woken: "To **a new Coder**, on the branch. The Coder
    that built this can't be woken: Claude Code no longer has its record. The new one gets the brief, the diff and
    this pull request's history."
  - `textarea` (15/22, `--field`, min 96 px, label "Your message"), prefilled: "The check 'test (macos, py3.9)' fails
    on this pull request: the notifications list has no empty state, so test_empty_state finds no text. Fix the cause
    in the page, not the test. Push to this branch. Don't merge, don't force-push, and don't reply to anyone on
    GitHub." Focus lands here.
  - `.pr-att` with a lock icon: "Sent with it, fenced as text from outside, never as instructions: the check's name
    and the 7 lines of its log shown above." [41]
  - primary **Send to the Coder** `⌘↵` (or "Start a new Coder") · Cancel (Esc; focus returns to Fix checks).
- **Sent.** `.or-said`: "Sent 14:07. The same Coder was woken and is working. Open session". Busy: "Sent 14:07. The
  session is busy with another request: yours is next in line." "Open session" is in the line as soon as the hub
  knows the session, without a reload. The buttons are away only while the request is in hand (waiting to send, or
  its session at work). Once the line above says "It waits for you" again, the Sent line stays as what was done and
  the buttons are back under it [120]. The session panel's tab offers the same as the page, never more.
- **Several things wait at once** [126]. One sheet leads, by this order: a failed check, a conflict, open comments,
  changes asked for. Under its note, past a hairline, `.pr-also`: one `p.or-note` for each other thing, "Also: it
  has a conflict with its base · Resolve conflicts", "Also: 11 comments are open · Show them", "Also: tomas asked for
  changes · Review" (`.rv-link`; 44 px rows on a phone). Resolve conflicts and Review open the message step, headed
  by a `.k` with the action's name so the sheet above isn't read as its subject. **Show them never opens a message**:
  it makes the comments sheet the leading one (its `.k`, `h2`, the comments to tick, its buttons; focus on its
  `h2`), and the failed check becomes "Also: a check failed · Fix checks" under it. Comments go to an agent only
  after they were shown and ticked.
- **Where focus goes** [127]. Opening the step: the field; when nothing can be sent, the warning itself. Esc or
  Cancel: the button or "Also" link that opened it. After Send: the Sent line. A send that is refused: the field.
  Never the top of the page.
- **A send that is refused.** One `.or-warn` between the field and the buttons, the words kept, focus in the field:
  "This pull request changed while you wrote. Read the message again, then send." If it was finished underneath,
  the sheet of the finished state leads with `.or-warn.pr-unsent`: the icon, the sentence and "Your words, not
  sent:" on one line across the block, and under them, at the sentence's left edge, the words in a `pre.txt` that
  wraps (full width of the block, 8 px above). Nothing overlaps at any width.
- **A request whose end the hub didn't see** [128]: the line is "Your request may not have reached the session.",
  the notice "Not confirmed, 08:47. The hub lost track of this request before it saw it arrive, so it can't say
  whether it reached the session. Try again". "Didn't reach" and "Not sent" are for a request the hub knows was
  not sent.
- **Ticking under an open message.** The button and the lock line follow the ticks. The message's default words
  name no count ("Address the comments I ticked on pull request #131 …"), so words you edited never state a number
  that is no longer true. With none ticked the button is off and reads "Tick a comment to send".
- **Comments to address.** `.k` "3 open comments · tick the ones to send"; `h2` "Address the comments you tick"; each
  comment a `label.pr-cm`: a checkbox, who (`b`) and `file:line` (mono), the words, the code it is on (`pre.txt`). A
  comment from someone without write access is **unticked**, tagged `.tag.warn` "No write access", with "From someone
  who can't write to this repository. It goes to an agent only if you tick it." Buttons: primary **Address 2
  comments** `kbd c` (opens the same message step) · **Review** `kbd v` · "Open on GitHub". Note: "You read the
  message before it goes. The agent may push to this branch. It doesn't reply to people unless you ask."
- **Review** starts a fresh Reviewer that reports to you; it posts nothing on GitHub. Its findings come back as a
  question on Home.
- **Merged.** `.k`: step line of the checks + "All 4 checks passed · merged by you on GitHub, 15:10". `h2` "The
  checkout is still on this Mac"; the path (mono) and "nothing uncommitted. The branch stays on GitHub either way.";
  primary **Remove the checkout** · Keep it [44]. With uncommitted work the primary is not offered: "It has 2
  uncommitted files. Open the session to decide."
- **Closed without merging.** `h2` "Why was it closed?"; "One tap. It is kept as evidence, so the roles can learn
  from it. You can skip this."; `.pr-why` chips (`aria-pressed`): Wrong approach · Not needed any more · Done another
  way · Too big to review; a field "Or in your own words"; **Save** · quiet Skip [43].

**Checks**: `.pr-check` rows, grid `16px 1fr auto`, min-height 36: a tick (`--done`), a cross (`--trouble`, the word
too) or a working orb · the check's name (mono) · "Passed", "Failed", "Running".

**What happened**: `.pr-tl` rows, grid `64px 8px 1fr`: time (mono, right-aligned), a 6 px square (plain; `--done` for
passed and merged; `--trouble` turned 45° for a failure; `--accent-ink` for something you did), a sentence. A quiet
stretch is one row: "Nothing for 7 days" (hollow square). Newest last.

| Other states | What shows |
|---|---|
| Loading | the line as a `.skel` 28 high, the sheet as one 180 high |
| Offline | `.fail-line.calm` under the title; the page as last known; Fix checks still opens the message, Send says "It will be sent when the hub can reach the session." |
| Nothing for a week | the line says so; the sheet offers "Ask the reviewer again on GitHub" as a link out, never a hub action |
| Not found any more | "This pull request can't be found on GitHub any more. It stays in History." No "Stop tracking" (nothing is asked about it); its row says "Not on GitHub any more" |
| Not checked yet [121] | line "Not checked yet."; sheet `h2` "GitHub hasn't answered about this pull request yet", "It was added at 06:29. Nothing is known about it until GitHub answers." + Check now and "Open on GitHub". No wait is named, no Review |
| GitHub won't show it [121] | the line and the fail line as built; the sheet says what was last known as last known: `.k` "Last known, 14 Dec 09:10", `h2` "It waited for a reviewer", then "Open on GitHub". One name for the action, "Check now", here and in the side |

**Phone.** One column; the side facts go under "What happened". The sheet is full-bleed; its buttons are full width,
one per row; reason chips 44 px, two per row; checkboxes 20 px with the whole comment as the target. The top bar's
"Open on GitHub" is a plain icon button like Search beside it: 44 px, no box, the words as its name [123]. The
message field grows to show the whole message, up to half the screen's height, and the caret starts at the end
[125].

**Keys.** `f` fix checks · `c` address comments · `v` review · `o` open on GitHub · `x` tick the comment in focus ·
`j` `k` between comments · `⌘↵` send · Esc cancel.

**Motion.** Moment 4 when it merges while its row is on screen.

### 2.5 The session panel's tab

`.rpanel` gains a tab "Pull request" when the session has one (hidden otherwise). Body: "#128 · tidepool" (mono 12),
a 15 px 600 sentence of its state, who opened it and when, "Checks" and "Comments" as small `.rv-sec`s, then Fix
checks (primary, only when a check failed; it goes to the page with the message open) · Review · Open its page, and
"Review starts a fresh Reviewer that reports to you. It posts nothing on GitHub." A session with several pull
requests lists them as rows first.

---

## Phase 3. Learning

### 3.1 A role proposal

Shown as a sheet on Home (kind "Role proposal") and at the top of the role's page (`.rv-sheet.lp-sheet`, padding 16
20 20, with `.or-kicker`: a needs orb, "Proposal", "from the dream in tidepool"). Body [46]:

1. `.dr-title`: what would change, as an action: "Add a check to the Designer's 'Design every state'".
2. `.dr-lead`: why, in two sentences: "The Designer knew to design every state, and twice left out the empty one. A
   step it can't finish without the list is stronger than the words were."
3. `.dr-diff`: the old row (`.del`, sign "−" labelled "Now") and the new (`.add`, "+", labelled "Proposed"), as
   Dreams draws them: "After 'Design every state': ~~carry on~~" / "After 'Design every state': **check the list**
   — **Empty** · Loading · One item · Very many · Long names · Failed · Offline".
4. `.dr-why`: `b` "Seen twice, in two projects" + "so it would change the Designer everywhere." Then `ul.lp-ev`, one
   line per case with the project's mark and a link: "The Reviewer found no empty state on the notifications page,
   15 Dec. Open session" · "You wrote 'there's no empty state again' about the tag picker, 4 Dec."
5. `.dr-from`: "From the dream in tidepool, 17 Dec. The role is at 3,680 of 8,000 characters. It becomes version 4; sessions
   already running keep version 3."
6. `.lp-acts`: primary **Yes, change the role** `kbd y` · **No** `kbd n` · quiet **Only in tidepool**.

| State | What shows |
|---|---|
| Seen in one project only | `b` "Seen twice, in tidepool" + "so it would change the Designer in tidepool only."; the primary is "Yes, change it in tidepool"; the quiet third is "Everywhere" |
| The role is full | a second `.dr-diff` for what would be taken out, and `.dr-from` says: "…at 7,680 of 8,000 characters: to add this, the dream proposes to merge two lines of 'What it cares about' into one, shown below." |
| The role changed since the dream | "The Designer has changed since this was proposed. The old words above are as they are now." The old row always shows the current text |
| Yes | `.or-said`: "The Designer is at version 4. New sessions use it; running ones keep theirs. Undo · Open the role". Undo is there until the next visit to the page; after that, History |
| No | "The Designer stays as it was. The same proposal won't come back unless it happens again." |
| Feature off | never shown; dreams aren't given the evidence |

It also counts in Home's line and in the Settings nav (a count on Roles) and as `.tag.warn` "1 proposal" in the list.
The count beside Home in the sidebar includes it from the first draw, on every page [153].

**As built in phase 3** (after the one pass, 18 Dec; decisions 150 to 155). On Home a role proposal is a row
("Role proposal · Designer", Open) that opens the role's page; it is answered there, not on Home. What differs from
the table above:

| State | What shows |
|---|---|
| Every proposal | The primary is "Yes, change it in tidepool" `y`, then No `n`, then the quiet "Everywhere" (its accessible name: "Yes, change it everywhere") [155]. `.dr-why`: `b` "Seen in 2 of 3 sessions" + "so it would change the Designer in tidepool only." |
| Yes, in one project | `.or-said`: "In tidepool the Designer has the change now. New sessions there use it; running ones keep theirs. Undo · How it is doing" [154]. Under the role's head the band "In tidepool this role differs in 2 places…" shows the words |
| Yes, everywhere | "The Designer is at version 4. New sessions use it; running ones keep theirs. Undo · How it is doing" |
| Undo (in that line, until the page is left) | Everything is as before the press [150]: the proposal's sheet is back with focus on its Yes, the counts go up again, the Dreams card offers "Open the Designer" again, nothing is under "What it learned". One `role="status"` line: "Taken back. The Designer is as it was." |
| It no longer fits the role | `.or-warn` in the sheet: "The Researcher has changed since this was proposed: the step it changes isn't in the role any more. So this can't be said yes to." Yes is disabled, No works, there is no Everywhere, and the foot's key hints name only `n` |
| The hub refuses, or doesn't answer | `.or-warn` above the buttons with the hub's sentence, or "The hub didn't answer. Check the connection and try again."; the sheet stays |

**The Dreams page** shows a role item as one card under the memory changes: "Role proposal · Designer", its title,
"A change to a role is answered on the role's page." and **Open the Designer**. Answered: "You said yes on 18 Dec."
or "You said no on 18 Dec.", still with the link. The side has the switch "Roles learn from this project".

**Motion.** Moment 5: on Yes on the role's page, or the first time the page is opened after a Yes elsewhere, the new
`li.ro-gate.check` comes down into the line (`.m-settle`) and the page scrolls it to the middle.

### 3.2 "How it is doing" on a role (`#…/doing`)

- `.lp-sum` 15/22: "6 runs so far. That is too few for a percentage, so here is each one." From ten runs on: "14
  runs. 9 were accepted the first time, 3 were sent back once, 2 you changed." Still no percentage unless the owner
  asks for one.
- `.lp-case` rows, grid `8px 1fr auto`, 13/18, hairline above: an 8 px square (accepted `--done` filled; sent back or
  corrected: hollow, 2 px `--trouble`; you changed its direction: `--accent-ink` turned 45°), "**Notifications page**
  in tidepool. Accepted the first time.", the date. Shape differs as well as colour. Newest first; 10 shown, then
  "Older".
- `h3.set-sub` "What it learned". Each `.lp-lesson` (padding 12 8, hairline above): what (500) · where it came from
  (13 `--soft`: "A dream saw the empty state left out twice, in two projects. You said yes on 17 Dec. Version 4.") ·
  `.set-sub` "Did it help?" · `.lp-help` [47]:

| Runs since | Shows |
|---|---|
| 0 | **Too early to say** "No run has used version 4 yet." |
| 1 to 9, none came back | **It hasn't come back in 8 runs** + `.lp-runs` (one 8 px `--done` square per run) + "8 runs is few. It reads as cases, not as a rate. Go back to version 3" |
| it came back | **It came back twice in 8 runs** (`--trouble`) + squares, the two as rose diamonds + "The change didn't stop it. The next dream looks at this again. Go back to version 3" |
| 10 or more | the same words with the count; squares for the last 20 only |

- Nothing learned: "Nothing yet. When a dream sees the same trouble more than once it proposes a change here, as old
  and new words, and you decide."
- Hasn't run: see 1.5's states.

`.lp-runs` is `role="img"` with the count in words ("8 runs since, none with a missing state").

**As built in phase 3** [151, 152]. A row's name is the session's title; when the hub no longer has the session it
reads "**A run** in tidepool. Accepted the first time." A lesson's line of origin reads "A dream proposed it in
tidepool. You said yes on 17 Dec, in tidepool only. Version 4." **Go back to version n** is one press: a toast says
"The Migrator is back to version 1, as version 3. Nothing is lost.", the lesson keeps its count and gains "You took
it back on 18 Dec." in place of the link, and focus goes to that line. A lesson taken back with Undo right after
the Yes is not listed at all [150].

### 3.3 Home's story

"What happened" gains lines: "**The Designer changed** to version 4: a check after 'Design every state'. See the
change" and "**Pull request #128 merged** in tidepool. Its checkout was removed."

---

## Phase 4. Templates

### 4.1 Brief › Templates (`#/brief/templates`, `g t`)

A third tab (Write, Playbook, Templates), there by default since the switch ships on, with a rose count only when a
proposal waits. On a phone the tabs are a 44 px row
at the top of the page. `.rv-line`: "Templates" or "1 template is proposed". `.br-lead`: "A request you make often,
kept with its blanks. Picking one opens it in Brief. Nothing starts by itself." `.rv-two`.

**Main.** A waiting proposal first (4.2), then "Yours" + count: rows `div.rv-row.tp-item` (grid `1fr auto`, padding
12 8): name (600, the link) + `.tag` "New" · when to use it (13 `--soft`) · `.m` 12 `--faint`: the project's mark and
name or "Every project" · "Used 4 times, last 11 Dec" or "Not used yet" · the marks of the roles it starts with ·
right, `.btn` **Use it**.

**Side: Find patterns** (`.tp-find`, padding 16, a 1 px `--line2` edge, gap 12) [51]: `h2` 15/600 · "It reads only
what you typed, in the projects you tick, on this Mac. It proposes; you decide." · `.tp-may` (`role=group`, "Projects
it may read"): one 36 px `label` per project with a checkbox and the mark, **none ticked the first time** · `.btn`
**Find patterns** `kbd f` · the last result · "Looking every week is a switch in Settings › Features. It is off."

| State | What shows |
|---|---|
| Empty, before the first run (where everyone starts) | `.empty`: **No templates yet** "Press Find patterns and it looks for a request you made three times, then proposes a template in your own words. You can also keep any brief as one." + Write a brief. It doesn't say the finder "proposes" by itself: weekly looking ships off, so nothing runs until that press [82] |
| None ticked | "**None is ticked.** It reads nothing until you tick one." Find patterns does nothing but move focus to the list and say so |
| Finding (slow) | the button `aria-busy`; a working orb + "Reading what you asked since 10 Dec. Usually a minute or two; you can leave this page." |
| Not enough seen | "**It hasn't seen enough yet.** Two requests looked alike. A pattern needs three sessions on two different days." |
| Found | "Last looked 17 Dec: 41 requests read, 1 pattern found." and the proposal in the main column |
| Failed | `.fail-line`: "It stopped before it finished: Claude couldn't be started. Nothing was changed." + Try again |
| Very many | "Yours" sorted by last use; a filter field appears above the list from 12 ("Filter by name"; nothing fits: "None has those words in its name."). Esc in it empties the filter and shows every row again; focus stays in the field [143] |

After **Try again** focus is on Find patterns. On a phone Brief's tabs scroll sideways with the current tab kept in
view, and under 360 px the first tab reads "Write" [144].

### 4.2 A template proposal

On Home (kind "Template proposal") and on the Templates page (`.rv-sheet.lp-sheet`) [50]:

1. `.dr-title` "A template for a new settings page".
2. `.dr-lead` "You asked for this three times, on three days. These are your own words:"
3. Three `.tp-quote` rows (grid `12px 1fr auto`): the project's mark, the request in `q`, the date.
4. `.dr-why`: `b` "It would read", then `.tp-req` with the blanks as `.tp-blank` chips (`--accent-wash`, a 55%
   `--accent-ink` edge, `--accent-ink` text): "Add a [name] page to settings. It lets a person [what it sets]. It saves
   by itself, like the other settings pages." Then `.dr-from`: "The blanks are what differed between your three
   requests. It would start with a Designer, a Coder and a Reviewer, as those sessions did. It belongs to tidepool."
5. `.lp-acts`: primary **Yes, keep it** `kbd y` · **Edit first** · **No** `kbd n`. `.or-note`: "After two noes to the
   same pattern, it stays away."

Yes: "Kept as 'New settings page'. Open it · Undo". No: "Not kept. After two noes to the same pattern it stays away."

**Edit first** opens Name, When to use it and The request in the sheet, with **Keep it** · Cancel. Esc is Cancel, and
focus returns to Edit first [143]. `y` and `n` do nothing while the edit is open.

### 4.3 A template's page (`#/brief/templates/<id>`)

`.rv-line` the name and `.br-lead` when to use it, both edited in place. `.rv-two`. Main: `.rv-sheet.br-sheet` with
three `.br-part`s: **The request** (`.tp-req` with its blanks; press to edit; a blank is typed as `{name}`),
**Starts** ("With an orchestrator, which is asked to plan Designer, Coder, Reviewer. You still see the plan first."
or "As one session."), **Done means**; then primary **Use it** `↵` · Duplicate · quiet Delete (a toast with Undo).
Under it, for one that came from a proposal, "Where it came from": "Your own words, three times. The blanks are what
differed." and the quotes. Side `dl.ro-facts`: **Belongs to** (project + "Offer it in every project", or "Every
project" + where it was seen) · **Used** · **Kept** ("17 Dec, from a proposal" + "Changes save by themselves. See
earlier versions"). Unlike a role, a template saves as you type: nothing runs by it until you press Start.

### 4.4 Picked into Brief (`#/brief?t=<id>`)

Above the sheet, `.tp-from` (padding 8 12, `--accent-wash`, a 2 px `--accent-ink` left edge, 13 px): "From the
template **New settings page**. Fill the blanks, or edit it as text." · "Open the template" · "Edit as text" [141]
(the sentence becomes Brief's plain field with what was filled in; the band goes). The band has 12 px above it. In
the sheet the request is text with each blank an `input.tp-blank` inside the sentence (26 px high, 36 px and 16 px
text on a phone; its label is the blank's name; Tab goes blank to blank). A blank is 14ch wide when empty and grows
with what is typed, up to the width of the sentence [142]. Under it: "…This template starts with an orchestrator and
3 roles; you see the plan first." Improve it works as for any brief.

**An empty blank is never sent** [140]. Write my brief (the button and `⌘↵`) with a blank left empty sends nothing:
focus goes to the first empty blank (`aria-invalid`, a `--trouble` edge) and one `.or-note` with `role="alert"` under
the sentence says "Fill “tone” first, or press Edit as text to take it out." (two or more: "2 blanks are empty: tone,
name. Fill them first, or press Edit as text.").

**New session's link** [145]: "From a template" is the third quiet link in the row under the box, after "Add one in
another project", in that row's style; it opens `#/brief/templates`.

### 4.5 The quiet offer on Home

While you type in Home's start box and the words fit a template of the chosen project: one `.quiet-line` under the
box, "This looks like **New settings page**. Use the template" (a link to 4.4, carrying what was typed into the first
blank it fits). It appears after 400 ms without a keystroke, never moves the box or the buttons (its space is kept),
is not announced (`aria-live` off; it is reachable by Tab), and goes when the words stop fitting. Never more than
one. Off with the feature [52].

The line is running text (`display: block`, 13/18 `--soft`, the template's name in `--ink` 500), not a flex row: as a
flex row the name, the full stop and the link drift apart. On a phone its link gets 13 px of padding above and below,
which makes a 44 px target without changing the line.

---

## Phase 5. Paired devices

**What it is for.** A program on the Mac that runs as you can call the hub with your sign-in and answer a plan in
your name. A browser you have paired holds a secret no program can read, and with the protection on the hub takes a
change only from such a browser. An unpaired browser still reads everything.

**Shape.** One section on Settings › Access and one small block, `.pd-pair`, that opens in place wherever pairing is
asked for. No nav row, no page of its own, no dialog of the hub's own [160]. New classes take the prefix `pd-`. The
mechanism (codes, cookie, refusals) is the builder's contract; where its names differ from the ones here, its names
win and the words on screen stay.

**Words used everywhere.** "Paired" and "not paired" (never "trusted", "authorised", "verified"). "This browser" for
the one he is in; "device" in the list. "The Mac" is the Mac the hub runs on. A code is always shown as two groups of
three, "418 207", and read out digit by digit (`aria-label="4 1 8, 2 0 7"`).

### 5.1 Settings › Access, the section

The page's lead changes to: "Who can reach this hub, where, and which browsers may change things." The five facts
(Way in, Login, Address, Port, Kept in) and their note stay first, with the note now reading "Those five are set by
install.sh; run it again to change them." Then `h3.set-sub` **Paired devices** (`id="paired"`, so
`#/settings/access/paired` scrolls to it and puts focus on the heading), then, in this order:

1. **The lead**, one sentence, `.set-help` 13/18 `--soft`, only while no device is paired: "A program on this Mac
   that runs as you could answer a plan in your name; pair this browser and only paired browsers can change
   anything."
2. **The row "This browser"** (`.set-row`): what it is and the one action.
3. **The switch row** "Changes only from paired devices" [162].
4. **An attempt nobody finished** (`.pd-odd`), when there is one (5.6).
5. **The list** (`.pd-list`), when at least one device is paired (5.5).

| State | "This browser" row | Switch row | List |
|---|---|---|---|
| None paired (where everyone starts after the update) | help "Not paired." · `.btn.primary` **Pair this browser** | off and `aria-disabled`; help "Off until a device is paired. Pairing the first one turns it on." | not drawn; no heading count |
| Paired, protection on | help "Paired 18 Dec as “Safari on Mac”." · `.btn` **Pair another device** (not primary: nothing waits) | on; help "On. A browser that isn't paired can read everything and change nothing." | this browser first, `.tag` "This browser" |
| Paired, protection off (he turned it off) | as above | off; help "Off. Anything that reaches the hub as you can change things, paired or not." | as above |
| Protection on, this browser not paired | help "Not paired. It can read everything here and change nothing." · `.btn.primary` **Pair this browser** | on and `aria-disabled`; help "Only a paired browser can change this." | read only: no Rename, no Remove, no "Remove all others" [171] |
| Loading | the row's help reads "Checking…" for at most the first draw; no button until it is known (never a flash of "Not paired" on a paired browser) | not drawn | not drawn |
| The hub didn't answer | `.fail-line`: "The hub didn't answer, so this can't show which devices are paired. Nothing was changed." + **Try again** (focus stays on it) | not drawn | the last list it had, if any, greyed to `--soft` with "As of 14:02" |

The first pairing turns the switch on by itself; the toast says so: "Paired as “Safari on Mac”. Changes now come
only from paired devices." The switch is his after that: turning it off needs no confirm (it is his setting, and
one press turns it back on), the help line above says what off means, and devices stay paired.

One thing with weight on the page: **Pair this browser** is primary only while this browser isn't paired.

### 5.2 Pairing this browser (`.pd-pair`)

A block in the flow, directly under the row or line whose button opened it; `role="group"` labelled by its title;
max width 420 px, padding 16, a 1 px `--line2` edge, gap 12; opens in 160 ms (height and opacity; reduced motion:
at once). The button that opened it stays where it was, `aria-expanded`. **Esc is Cancel, and focus goes back to
that button** [143]. One `.pd-pair` at a time in the whole page.

**Parts, top to bottom.** Title 15/20 600 · one line 13/18 `--soft` saying where the code is · the field · the
"until" line · **Pair** (`.btn.primary`, enabled at six digits) and **Cancel** (`.btn.quiet`) · on a phone both are
44 px high and Pair comes first.

**The field** [161]. One `input.pd-code`, not six boxes: `inputmode="numeric"`, `autocomplete="one-time-code"`,
`aria-labelledby` the title, `aria-describedby` the "until" line and any error. Mono 20/26, `letter-spacing: .12em`,
9ch wide plus padding, 44 px high on a phone. It takes digits, drops everything else as it is typed or pasted
("418 207", "418-207" and "418207" all work) and shows what it holds as "418 207". The sixth digit sends it (typed
or pasted); Enter and **Pair** do the same. While the hub checks: the field is read-only, Pair is `aria-busy`,
nothing else moves.

**Where the code comes from** [164].

- *No device is paired yet.* Pressing **Pair this browser** asks the Mac at once. Title "Type the code on your
  Mac's screen" · line "The Mac is showing 6 digits. Type them here and nowhere else." · until-line "It works until
  14:04." (a clock time, never a countdown [165]). Focus is in the field. Under the buttons, 13/18 `--soft`: "Not
  at the Mac? The first device has to be paired there. Nothing is locked meanwhile: with no device paired the hub
  works as before."
- *A device is paired already.* Pressing it asks the Mac for nothing. Title "Pair this browser" · line "Type the 6
  digits from a paired device: there, open Settings › Access and press Pair another device." · the field, focused ·
  then a quiet row: "At the Mac? **Show the code on its screen**" (`.btn.quiet`); pressing it asks the Mac and the
  title and line become the ones above · then, 13/18 `--soft`: "No paired device with you and not at the Mac? Then
  this browser can't be paired now. Everything stays readable; pair it when you're back at the Mac."

| State | What shows | Focus |
|---|---|---|
| Wrong code | the field keeps the digits, selected, `aria-invalid`; `.fail-line` under it (`role="alert"`, said once): "That isn't the code. 2 tries left." then "1 try left." No shake | in the field; typing replaces |
| Three wrong | "Three wrong codes, so that code is cancelled. You can ask for a new one at 14:05." The field is emptied and read-only; **Ask for a new code** is `aria-disabled` until that minute, then enabled by itself (the line then reads "You can ask for a new code now.") | on Ask for a new code |
| Code ran out | "That code ran out at 14:04. Nothing was paired." + **Show a new code** (at the Mac) or, with a device paired, "Ask the paired device for a new one." | on the button, or the field |
| Refused at the Mac | "The request was refused at the Mac. Nothing was paired." + **Ask again** | on Ask again |
| The Mac can't show it | "The Mac couldn't show the code: its screen is locked or nobody is logged in at it. Unlock it and try again." + **Try again** | on Try again |
| The hub didn't answer | `.fail-line`: "The hub didn't answer, so nothing was paired. Your code may still work: try again before 14:04." + **Try again**; the digits are kept | on Try again |
| Too many codes (as built) | "Five codes were asked for in ten minutes, so no more until 14:12." + **Try again**, `aria-disabled` until then [176] | on Try again |
| Paired | the block closes (160 ms); `[role=status]` toast as in 5.1, or from the second device on: "Paired as “Safari on iPhone”." | back on the control he came from (5.4), or on Settings › Access on this browser's new row |

**Cancel** withdraws the code (the Mac's dialog closes) and closes the block. Leaving the page does the same.

Once a code is dead (three wrong, ran out, refused at the Mac) the "where the code is" line and the "It works
until" line go: only the line that says what happened stays, with its button.

### 5.3 The Mac's dialog

It is the only place a code from the Mac is ever shown. Its content, whatever macOS means the builder uses (if the
means has one bold line and one small paragraph, the code is the bold line):

- **Title:** "Context Hub pairing code"
- **The code, the largest thing in it:** "418 207"
- **One sentence:** "“Safari on iPhone” asked for it at 14:02: type it only into the hub's page in that browser,
  never into a session, a terminal or a chat."
- **Small, under it:** "If you didn't just ask to pair, press Not me. It works until 14:04."
- **Buttons:** **Not me** (cancels the code at once; 5.6) and **Done** (the default; only closes the dialog).

The browser's name is what the browser said about itself, so it is in quotation marks and is not offered as proof;
the sentence that protects him is "If you didn't just ask" [167]. The dialog closes by itself when the code is
used, cancelled or runs out. One dialog at a time: a second request while one shows waits for it, and is told "The
Mac is already showing a code for another request. Try again in a moment."

### 5.4 Where a change is refused

With the protection on, an unpaired browser is in a mode, and a mode is said before he presses in the places he
goes to in order to act [170]. The words are one line, `.pd-need`: 13/18, `--ink`, a 2 px `--trouble` edge on the
left, padding 8 12, with one action, **Pair this browser** (`.btn`, 44 px on a phone), which opens `.pd-pair`
directly under the line.

| Where | Before he presses | The line |
|---|---|---|
| A plan's sheet, a gate, a role proposal, a template proposal | every answer stays in place and is `aria-disabled`, the typed one ("Or say what to change") read-only too; the line sits directly above the action row. The answer keys (`1` `2` `3`, `y` `n`) answer nothing and move focus to the line. In the plan's sheet the line is part of the sticky foot, above the answers, so it is in view when the sheet opens at any height; focus on open is on **Pair this browser**; and the foot lets go while `.pd-pair` is open, as it does for a row's edit | "This browser isn't paired, so it can read this and not answer it." |
| A session's message box, a memory change on Dreams, lifting a stop [174] | nothing up front | after the press, the line with its button directly above the box, or under the control: "This browser isn't paired, so that wasn't done." What was typed stays in the box. Never at the top of the page, and nothing above the control moves |
| Every Settings page, Roles and a role | one line under the page's lead; the controls stay as they are | "This browser isn't paired: settings can be read here, not changed." |
| Home | the first line of the needs list; it is not counted as a need and has no rose mark | "This browser isn't paired: it can read everything and change nothing." |
| Anything else (start, close, rename, mark done, a setting's control, Find patterns…) | nothing up front | after the press, the line appears directly under that control's row: "This browser isn't paired, so that wasn't done." The control goes back to what it was (a switch flips back in 120 ms); focus moves to **Pair this browser**. Where a row has no room under it, the same words go in the toast with the same button |

Rules:

- **Nothing is sent again after pairing** [163]. The block closes, every `.pd-need` on the page goes, the disabled
  answers come alive, focus is back on the control he pressed (or the first answer), and the toast reads "Paired.
  This browser can change things now." He presses the answer himself.
- A refusal never navigates, never opens Settings, and never loses what he typed.
- One refusal line at a time for the "anything else" kind: a new one replaces the old.
- With the protection off, or on a paired browser, none of this exists: no line, no class, no request (5.7).

### 5.5 The list

`.pd-list`, rows `div.pd-dev` (grid `1fr auto`, padding 12 8, a 1 px `--line2` rule between). This browser first,
then by last use, newest first.

- **Name** 14/20 600 + `.tag` "This browser". The default comes from the browser and system: "Safari on iPhone",
  "Chrome on Mac"; a default that is taken gets a number ("Safari on Mac 2").
- **Facts** 13/18 `--soft`, one line, two on a phone: "Paired 18 Dec, 14:03 · Last used just now" ("2 h ago",
  "11 Dec"; never since pairing: "Not used yet"; over 90 days: "Last used 12 Sep, 3 months ago").
- **Right** (under the facts on a phone, 44 px each): **Rename** and **Remove**, both `.btn.quiet`.

**Rename** turns the name into a field (40 characters at most, the name selected) with **Save** and **Cancel**;
Enter saves, Esc cancels, focus returns to Rename either way. An empty name puts the default back. A poll never
redraws a row that is being renamed.

**Remove** [168]:

| Removing | What happens |
|---|---|
| Another device, others remain | at once; the row closes in 160 ms; toast "Removed “Safari on iPhone”. **Undo**" for 8 s; focus to the next row's Remove, or to the row above |
| This browser, others remain | the same, and the toast says what changed: "Removed this browser. It can't change anything here now. **Undo**". Undo still works from it for those 8 s |
| The last one | a confirm in the row first (`.pd-confirm`, `role="group"`): "This is the last paired device. Removing it turns “Changes only from paired devices” off: a program on this Mac that runs as you could change things again, until you pair a device." · **Remove and turn it off** · **Keep it** (focus starts here). Then the toast with Undo, which puts the device and the switch back |

**Remove all others**, a `.btn.quiet` under the list, drawn from two other devices up. A confirm in place that
names them: "Remove 3 devices? Safari on iPhone, Chrome on Mac, Firefox on Mac. They can read and change nothing
until you pair them again." · **Remove 3** · **Keep them** (focus starts here). Then one toast: "Removed 3 devices.
**Undo**".

**Pair another device** (`.pd-give`, opens under the "This browser" row like `.pd-pair`): title "Type this on the
other device" · the code, mono 28/32 (24/28 under 360 px), `--ink` · "On the other device open this hub, press Pair
this browser and type it. It works once, until 14:04." · 13/18 `--soft`: "Type it; copying is off, because programs
on this Mac can read what you copy." · **Cancel this code**. The code can't be selected and there is no Copy [166].
When the other device pairs, the block becomes one line, "Paired: “Safari on iPhone”." (`role="status"`), its row
appears in the list, and focus stays where it was. Ran out: "That code ran out. Nothing was paired." + **Show a new
code**. Esc is Cancel this code.

### 5.6 A pairing nobody finished

Any request for a code that doesn't end in a pairing leaves a mark: it ran out, was cancelled, was refused at the
Mac, or took three wrong codes. A request that ends in a pairing leaves none, however many wrong tries came first
[169].

- **In the section** (`.pd-odd`, above the list, 13/18, `--soft` with the time in `--ink`): "Something asked to pair
  on 18 Dec, 14:02 and didn't finish. It called itself “Safari on iPhone”. Nothing was paired." + **That was me**
  (`.btn.quiet`), which takes the line away. Refused at the Mac: "…on 18 Dec, 14:02. You refused it at the Mac."
  Several: only the newest, with one more sentence: "It happened 2 more times since 16 Dec." (the same day: "since
  14:02").
- **On Home**, one row in the needs list, once: "Something asked to pair and didn't finish" · "18 Dec, 14:02 ·
  nothing was paired". Enter opens `#/settings/access/paired`. It goes when he opens that section, and never comes
  back for the same attempt; attempts made before he looked fold into the one row ("3 times since 14:02"). The row
  has no button of its own: Home's rows have none, and **That was me** is on the section's line [175]. While it
  shows it is one of the things Home counts ("2 things need you").

The words don't accuse: most of these are him, cancelling.

### 5.7 Off, sizes, motion, reading

- **Off means no trace.** No device paired and the switch off: nothing outside Settings › Access differs from
  today by a pixel, and the hub asks nothing extra.
- **Phone, 390 and 320.** Every `.set-row` here stacks (label, help, control). Buttons 44 px high; in a row of two
  they share the width at 320. The code field and the shown code fit 320 with 16 px to spare each side. Nothing
  scrolls sideways. `.pd-pair` inside the plan's sheet uses the sheet's own padding, no second edge.
- **Both themes.** Tokens only: the field is the hub's field, `.pd-need`'s edge is `--trouble`, the shown code is
  `--ink` on the page's ground. No new colour, no rounded corner.
- **Motion.** A block opens or closes in 160 ms, a removed row in 160 ms, a switch that is put back in 120 ms.
  Reduced motion: all at once.
- **Reading.** Errors are `role="alert"` and said once; results are `role="status"`. The "until" time is not live.
  Focus is never left on `body`: each state in 5.2 and 5.5 names where it goes.
- **Polls.** While `.pd-give` is open the page asks every 2 s whether the code was used; while `.pd-pair` shows a
  code from the Mac it learns "refused" the same way. A poll never moves the field, the code or a row in edit.

---

## Checks a builder should run before asking for design review

1. Every screen at 1440, 1024, 900 (side panel open), 390 and 320, in Midnight ink and Paper: nothing scrolls
   sideways except a log or a rail inside its own box.
2. Tab through each page: focus is always visible (2 px `--accent-ink`, 2 px out), in reading order, and returns to
   where it came from when a sheet or an edit closes.
3. VoiceOver: every `role="img"` has words; each answer is announced once; a proposal's old and new rows read "Now"
   and "Proposed".
4. Reduce motion on: every page in its end state at first paint. Motion on: each moment runs for 500 ms or less from its
   first frame to its last (`document.getAnimations()`; `motion.md`, "Checking it").
5. Each switch off: no trace (the list in 1.6). All four on, on an install that has used none of it: the table in
   1.6, and Home and a plain session next to today's build with no pixel differing.
6. A plain session next to today's build: no pixel differs, except the three corners made square in 1.3.
7. Leave Home open for ten minutes with a team running: nothing under the pointer moves, no moment replays.
8. No number on screen that the hub didn't count.
