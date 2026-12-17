# Research: what real products do, and what we took

Studied on Mobbin on 17 December 2026 (16 searches: 13 for screens, 3 for whole flows; web and iOS). Every part below
used Mobbin. One gap is named where it was: Mobbin had no flow that shows an agent's plan being *approved* before it
runs, so that part also rests on public knowledge of Claude Code's plan mode, Cursor's plan mode and Devin's task
confirmations.

Patterns were learned, nothing was copied: no screen, wording or brand of these products is in the design. `M:` links
open the screen on Mobbin.

## 1. Agent and task trees, run timelines

| Studied | Pattern | Taken, and why it fits | Rejected, and why |
|---|---|---|---|
| AirOps run log [M](https://mobbin.com/screens/6dadd86c-1a15-47ea-b654-a45132bb45d1) | Steps listed in order beside the graph, each with a tick and its time; one step opens to its output | **The ordered list is the thing people read; the graph is decoration.** Our plan and a role's steps are lists in order, each row opening to what it produced | The node canvas as the main view: three roles in a row don't need pan and zoom, and a canvas is unusable on a phone |
| Twenty workflow run [M](https://mobbin.com/screens/88c3012e-b183-4c4f-8e97-70766e873c1b) | Done steps solid, steps to come faded, on one vertical line | Done, now and to come told apart by weight on one line: our step line (filled, lit, hollow squares) | A third column of run fields beside it: the hub shows facts at the side only when they have an action |
| Databricks job run [M](https://mobbin.com/screens/73a15e11-aec8-40ea-ab1b-d9946fbb99e7) | Graph, Timeline and List are three views of one run; "Depends on" is a column | "What waits on what" as words in the row ("after Designer"), and Tiles and Map stay two views of one crew | A third view. Crew already has two; the plan becomes a rail above both |
| WRITER blueprint run [M](https://mobbin.com/screens/2368f17d-4fcc-4590-912d-08cb39245dab) | Each executed step is a row with its result and a link to its trace | A role's row links to what it handed over (a file), not to a summary | Status dots in several colours per row: our colours keep one job each |
| N26 [M](https://mobbin.com/screens/cb254456-9c0c-45f8-a090-d8106ede6438), Deel [M](https://mobbin.com/screens/d4f1afe2-8c96-44e2-923d-043c11be46ab), Instacart [M](https://mobbin.com/screens/20ea8783-b017-41c4-8977-02050fc0f587) (iOS) | A vertical line of steps on a phone; the current one is the only one with weight; one button at the thumb | **On a phone the line runs down, never across**, and the one action sits at the foot. Also the tiny four-dot line in a banner: our step line shrinks to pixels in a tile and in the sidebar | Round ticks and brand green: ours are square pixels in jade, rose and periwinkle |

## 2. Approvals and review queues

| Studied | Pattern | Taken, and why it fits | Rejected, and why |
|---|---|---|---|
| GitHub pull request inbox [M](https://mobbin.com/screens/a38ce0a0-7875-45cc-ab4a-3999065c7797) | A queue grouped by what it waits for: needs your review, your drafts, waiting for checks, ready to merge | **Sort and name by who it waits for.** Our pull request rows say "waits for you / a reviewer / checks / an agent", yours first | Six folding groups with counts of zero: on Home that is a grid of empty panels. One list, one word per row |
| StackAI [M](https://mobbin.com/screens/3ee3b3f3-ee96-480d-bb21-17369bed1b03), Canva approvals [M](https://mobbin.com/screens/5bc6bcff-a204-4f8f-a674-f065e5ce2c1c) | Approve and reject sit in the row, with no detail page needed | Answer in place, as Home already does: a plan or a gate is answered on its card | A bare tick and cross: an approval here changes what agents do, so the button says what happens ("Approve and start") |
| Airwallex [M](https://mobbin.com/screens/64c52224-dd85-4916-a31d-97a03c55a5c1), Instacart [M](https://mobbin.com/screens/f0a2407a-3169-4b01-aafa-98b1ee205d05), Monzo [M](https://mobbin.com/screens/e2656aac-ce1d-4527-b326-088341b94986) (iOS) | What is asked above, the timeline of how it got here, then two stacked buttons fixed at the foot, the yes first and filled | The phone's plan and gate: content scrolls, the yes is fixed above the home indicator, the other choice is quiet under it | A second "are you sure?" sheet after Approve: our approval can be undone (stop the team), so one press is enough |
| Evernote [M](https://mobbin.com/screens/a21943fe-e301-4c9a-a5bb-7518e8bfc1f5), Grammarly [M](https://mobbin.com/screens/82d0d01f-8aa2-4fe4-a658-1498c92fb1ae), Confluence [M](https://mobbin.com/screens/048344a5-3f3c-4740-b41f-c8ca1e34b23f) | A suggested change shown as the old words struck and the new words lit, with accept and reject beside that one change | A proposal for a role is one change at a time, old over new, yes or no beside it: the same piece Dreams already uses | "Accept all": nothing agents run by changes in bulk |

## 3. Pull requests and checks

| Studied | Pattern | Taken, and why it fits | Rejected, and why |
|---|---|---|---|
| Graphite [M](https://mobbin.com/screens/43724524-d851-43d4-8272-721c43f8f032) | The right column is a stack of plain sentences: "Ready to merge", "No status checks set up", "No approvals required" | **Status as a sentence.** A pull request's page leads with one line of words, then the one thing to do | The stack of six bordered boxes: box inside box |
| GitLab merge request [M](https://mobbin.com/screens/a213fd4c-2f4a-409f-a639-295f8a0dfc99) | Failed pipeline first, then approval, then merge: worst news on top | Failed checks first, then comments, then the story | Tabs (Overview, Commits, Pipelines, Changes): they hide what needs you, and GitHub is one press away for the rest |
| Devin review [M](https://mobbin.com/screens/1d654c5f-68dd-42f4-abcd-b53f8bac3214) | The pull request sits beside the session that made it; an "auto-fix" switch | The link between a pull request, its session and its role is always in view | Auto-fix: the brief rules out fixing without a press |
| GitHub iOS [M](https://mobbin.com/screens/b24ae1c9-d18f-43f8-86ec-07ea0c298959), Cursor iOS flow "Merging a PR" [M](https://mobbin.com/flows/46a61671-2f66-4d0b-8c5b-be775a38587a) | On a phone: title, a short Status block (reviews, checks, ready or not), the one action, then the conversation. After a merge the status chip changes and the action is gone | The phone's pull request page in that order; after a merge the page says so and offers one thing (remove the checkout) | A merge button: the hub never merges |
| incident.io [M](https://mobbin.com/screens/f0f12826-61d2-4dd0-a57e-c84f3db62f88), GitLab timeline [M](https://mobbin.com/screens/b86a07bd-de40-4ec9-ab9c-a98a462b71fe), Jira activity [M](https://mobbin.com/screens/9cb87142-8ae1-4266-8401-0c109f043177) | A timeline with the time at the left, one line per event, quiet gaps written as "2 hours later…" | "What happened" on a pull request: time in mono at the left, one line per event, a long quiet stretch said once ("Nothing for 7 days") | Filters (All, Comments, History): a pull request here has tens of events, not hundreds |

## 4. Role and permission settings, agent builders

| Studied | Pattern | Taken, and why it fits | Rejected, and why |
|---|---|---|---|
| StackAI roles [M](https://mobbin.com/screens/4ea9f2dc-ed99-4447-8e40-c929a2b40a2f), Langdock roles [M](https://mobbin.com/screens/66158752-4b06-43f5-ab8c-0bee0cfe6ea3), Twenty role [M](https://mobbin.com/screens/3d8ae5cd-4f87-4b5b-9613-406b993c9e95) | A matrix of ticks, roles across and permissions down; Langdock writes "Allowed / Not allowed" under each tick | Words under a control, so a tick is never the only signal. Tools of a role are a short list with words | **The matrix itself.** It answers "who may do what", and our question is "how does this role work". A role here is a way of working, so it reads as steps, not as ticks |
| Retool agent [M](https://mobbin.com/screens/4eb4509e-4d39-40df-bbf1-0d4a56f981d6), OpenAI agent builder [M](https://mobbin.com/screens/9369f889-634f-4ccd-ad70-b8ee15e03fed), PlayAI [M](https://mobbin.com/screens/a924cbfc-e597-488c-a990-1d23b4a93691) | A form: name, instructions box, model, tools; a version chip ("v0.0.2 · Live") in the head | The version in the head beside the name, and "in use" said in words | The form as the main view: a text box of instructions tells nobody how the work goes. The brief rules it out |
| Gumloop agent [M](https://mobbin.com/screens/490f3e5a-96c0-487a-b1fa-bd9fe707f8c0) | Skills are a section of the agent with "Add" and four ways to add one | Skills as their own section on the role, with one Add that opens a picker | Four ways to add in a menu: we have one (pick an installed skill); writing a skill is Claude Code's job |
| Fibery [M](https://mobbin.com/screens/eb05e8be-4a16-47f0-94fe-08ad3da74171), Notion [M](https://mobbin.com/screens/780626a3-20f5-4795-ac3b-bdbaef325210), Loop [M](https://mobbin.com/screens/24d4aa53-d56b-494f-bfd4-8d514297ab40) version history | A list of versions by time; picking one shows the change; Restore asks once | A role's History: each version with what changed and where it came from, the change shown, one press to go back | Versions named only by a time: ours say what changed and why. And no "are you sure": going back is itself a new version, so it can be undone |

## 5. Skill and integration pickers

| Studied | Pattern | Taken, and why it fits | Rejected, and why |
|---|---|---|---|
| Qatalog [M](https://mobbin.com/screens/2b6cd3de-91fe-4c68-9ecc-9b405d285bf1) | One search field, then a plain list grouped by source, each group opening | The picker is a searchable list grouped by where a skill comes from (yours, the project's, plugins') | Folded groups: with a search field, everything is listed open |
| Base44 [M](https://mobbin.com/screens/069135bc-343e-45a7-8ffb-24eef362cd73), Figma connectors [M](https://mobbin.com/screens/fec3834d-94e6-403e-9bb7-7fb9e1125ddb) | Each item says in one or two lines what it is for, before you add it | Every skill row carries its "what it is for" line, and Read opens the whole text beside the list | A grid of logo cards: skills have no logos, and equal cards hide the order. And "Connect" as the only choice: ours is a choice of three (always, may use, in a step) |

## 6. Template libraries

| Studied | Pattern | Taken, and why it fits | Rejected, and why |
|---|---|---|---|
| Lyssna [M](https://mobbin.com/screens/e288dd65-25b4-434f-afe1-b14ba87d2eeb), Mural [M](https://mobbin.com/screens/43739106-939b-4bb2-a71a-dc92f0702b71), Tally [M](https://mobbin.com/screens/8bd9971b-e23c-441a-b070-79b37cca11e9) | A gallery with categories at the left, picture cards, and "start blank" always in view | "Start without a template" is always there; the count of uses is true data shown small | The gallery. These libraries hold hundreds of other people's templates; ours holds a handful of the owner's own, found in his own words. A list with the request readable in it beats thumbnails |
| v0 flow "Creating a project from template" [M](https://mobbin.com/flows/22e1d8ab-cf4e-42c2-a3e3-8adbb0d5e0f0) | Template page → one confirmation that shows what you are about to start → you land in the editor with it loaded | Picking a template lands in Brief with the request loaded: Brief is our editor | The confirmation dialog: Brief itself is the preview, and nothing is sent until Start |
| GitLab flow "Creating a new project" [M](https://mobbin.com/flows/04f74446-7284-4db4-a3cd-e50f86dc363b) | A template becomes a form of fields to fill | The blanks are the only things asked | A form apart from the text: our blanks sit inside the request, as Brief's questions already do |

## 7. A plan, approved before the work

| Studied | Pattern | Taken, and why it fits | Rejected, and why |
|---|---|---|---|
| Devin flow "Creating features with AI" [M](https://mobbin.com/flows/1c40fdf3-a43d-4710-b636-77651c48f7f8), Cursor flow [M](https://mobbin.com/flows/4358ab22-eea3-40ac-b4d0-e72c95c3c24f) | Mobbin shows the sessions list (each with a state word and its pull request mark) and the work log; neither flow shows an approval of a plan | From the list: one quiet second line per session with its state and its pull request. That is our sidebar line | Nothing on approval could be learned here |
| Public knowledge (not Mobbin): Claude Code's plan mode, Cursor's plan mode, Devin's confirmations | The plan arrives in the conversation as a short document; you approve, or answer in words to change it | The plan is shown where it was asked, as a short document, and your own words are always an answer | Approving a wall of prose you can't change part by part: our plan is rows, each one editable or removable |
