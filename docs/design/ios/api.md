# Context Hub for iPhone: the app's API contract, v1

Architect (`ios-plan`), 19 Dec 2026, read against `main` 3d1da8c. Companion to `spec.md` (§9 is what this
answers), `decisions.md` and `plan.md` (the phases that build it). Nothing here is built yet. Where a route already
exists, its handler is named and this contract only pins the shape the app relies on; it never forks one.

## 0. Shape in one page

- **One prefix for the app: `/api/app/v1/`.** It is a thin alias: `/api/app/v1/<rest>` runs the same guards and the
  same handler as `/api/<rest>`, after an admission step of its own (§2). Browsers never use it and can't: the
  admission refuses anything a browser sends. Browsers' `/api/*` is unchanged, byte for byte.
- **Auth: the pairing the hub already has, ending in a token instead of a cookie.** The token is a paired device of
  kind `app` in `devices.json`, kept as a salted hash exactly like a browser's cookie, sent as
  `Authorization: Bearer <id>.<secret>`, removed from Settings › Access like any device. It has a paired browser's
  rights, with the few app rules in §2.6.
- **Live updates: the hub's own SSE feed** (`/api/stream`, `hub_push.stream`) over the same alias and bearer, with
  the reconnect rules in §5. The chat polls its record with the hub's `have` sign, as the page does.
- **Push: APNs straight from the Mac** (no relay). The payload carries no session text by default; a Notification
  Service Extension on the phone fetches the text from the hub over Tailscale when the person has turned that on
  (§8).
- **New routes** are few: `hello`, `push/*`, and the `as: "app"` form of `access/pair/finish`. Everything else the app
  needs exists (§4).

Notation: paths below are written without the prefix. `GET state` means `GET /api/app/v1/state`, which is
`hub.state()` through `server.route` as `GET /api/state` is. "(new)" marks a route that does not exist today; "(+)"
marks an existing route that gains fields (additive only).

## 1. Versioning: a path prefix, and why

Chosen: the version is in the path, `/api/app/v1/`, plus `GET hello` (§3) that lists the versions this hub speaks.

- **Why a prefix and not a header.** The prefix is where the app's admission lives (§2): a request is an app request
  because of its path, so the browser rules on `/api/*` need no new branch at all, and a reviewer can see from a
  path which rules apply. A version header would put the same decision inside every `/api` request and leave the
  browser path carrying app logic.
- **Why an alias and not a fork.** About 57 routes already return what the app needs. Copying them under
  `/api/app/v1` would make two handlers per route that drift. The alias strips the prefix and dispatches into the
  same `route()` and the same special handlers in `server.handle`; every guard sees the canonical path.
- **What "v1" pins.** The fields the app reads, listed per route in §4 and checked by
  `hub/tests/app_contract_check.py` (plan H1) on fixture data. A change to the web UI that renames or removes one of
  them fails that check. Adding fields or routes never bumps the version. The app decodes leniently: unknown fields
  are ignored, an unknown enum value becomes `.unknown`, never a decoding failure.
- **A breaking change** (a field the app reads changes meaning or goes) is made as `/api/app/v2/<route>`, beside v1,
  for at least one app release; `hub_app.adapt(version, parts, result)` is the one place an old shape is rebuilt from
  the new. `hello.api` lists `[1, 2]` while both are served. The app refuses to talk to a hub whose `hello.api` lacks
  its version, with "This hub is newer than this app. Update the app." or "…older…. Update the hub in Settings ›
  About on the Mac."

## 2. Auth

### 2.1 What every app request carries

| Header | Value | Why |
|---|---|---|
| `Host` | the hub's host (`<mac>.<tailnet>.ts.net`) | `server.identified()` checks it, as today |
| `Tailscale-User-Login` | **set by Tailscale Serve**, never by the app | `identified()` checks it is the owner's login, as today. Serve strips any value a client sends |
| `Authorization` | `Bearer <16 hex>.<43 base64url>` | the app token (§2.3); absent only on the open routes of §2.4 |
| `User-Agent` | `ContextHub-iOS/<app version> (iPhone; iOS <x>)` | `hub_access.short_ua` names it "Context Hub app on iPhone" (+) |
| `Accept` | `application/json`, or `text/event-stream` for the stream | |
| `Content-Type` | `application/json` on JSON bodies; exactly `application/octet-stream` on uploads | the server's existing checks |
| no `Origin`, no `Sec-Fetch-*`, no `Cookie` | the app's `URLSession` has no cookie storage and never sets these | §2.2 |

So the app works only with a hub in `"login"` mode behind Tailscale Serve, and only when the iPhone's Tailscale is
signed in as the owner. A `"key"`-only hub listens on loopback and can't be reached from a phone at all.
`identified()` is not changed and runs first for every request, the alias too: the bearer is a second proof on top
of the Tailscale identity, never a replacement.

### 2.2 Admission (new: `hub_app.admit`, called from `server.handle` for `/api/app/v1/*` only)

In this order, after `identified()`:

1. `Origin` present, any value, `null` too → `403 {"error": "Wrong origin.", "app": "origin"}`.
2. Any `Sec-Fetch-Site`, `Sec-Fetch-Mode` or `Sec-Fetch-Dest` present → the same 403.
3. A `Cookie` header present → the same 403.
4. The open routes (§2.4) go on without a bearer. Everything else needs one:
   - none → `401 {"error": "This iPhone isn't paired.", "unpaired": true}`
   - malformed, unknown id, wrong secret, or a device whose kind isn't `app` → `401 {"error": "This iPhone was
     removed from your hub.", "removed": true}`
   - more than 20 failed bearers in a minute from anywhere → `429` for a minute (a 256-bit secret makes guessing moot;
     this keeps the log quiet). A well-formed bearer whose id was an app device this server removed still gets
     `401 removed`, limiter or not (H2), so a removed phone always learns it was removed.
5. The prefix is stripped (`parts = ["api", *parts[3:]]`), the request is marked `app` with its device, and it goes
   on through the existing code: the preview-listener guard, the `hub_access.gate` (which returns the app's device,
   so "Changes only from paired devices" passes exactly as for a paired browser), the app rules (§2.6), then the
   route.

**Why this keeps the browser guards whole.** The Origin check on writes exists against a page in some browser
spending the owner's ambient credentials (the Tailscale identity is ambient at the network level; the device cookie
is ambient in the browser). Every browser sends `Origin` on every non-GET request and `Sec-Fetch-*` on every fetch,
and can't remove them; so steps 1 to 3 shut out every page, including the hub's own and a sandboxed artifact. A
bearer is not ambient: a page can't send one it doesn't know, and a cross-site `Authorization` header needs a CORS
preflight, which the hub never answers. A program running as the owner on the Mac could already forge `Origin` and
`Tailscale-User-Login` on loopback; it still can't forge the bearer, because only its salted hash is on disk. The
write's `same_origin()` check on `/api/*` is not touched; on the alias, steps 1 to 4 stand in for it.

Two credentials stay disjoint: `device_of()` reads only cookies on `/api/*` and skips devices of kind `app`; it reads
only the bearer on the alias and skips devices of kind `browser`. A browser's cookie secret can't be replayed as a
bearer, nor the other way round.

### 2.3 The token: issued, kept, sent, revoked

- **Issued** by the existing pairing (`hub_access.start` / `finish` / `give`), unchanged in its rules: 6 digits, 120 s,
  3 wrong tries, the back-off after runs that went nowhere, the Mac's dialog via `osascript` (`HUB_PAIR_SHOW` on a
  second instance). `finish` over the alias with `{"as": "app"}` makes a device of kind `app` and returns the
  credential **in the body, once**, with no `Set-Cookie`. Over `/api/*` the `as` field is ignored (a browser always
  gets its cookie). The Mac's dialog names the requester from the user agent: "“Context Hub app on iPhone” asked for
  it at 14:05: type it only into the Context Hub app on that iPhone, never into a session, a terminal or a chat." (+,
  `_dialog_words` by kind).
- **Kept on the hub** in `<state>/access/devices.json` as today: `{id, name, claim, kind: "app", salt, hash,
  paired_at, used_at, renewed}`, `hash = sha256("context-hub device\n{salt}\n{secret}")`, compared in constant time,
  file 0600, marked with the hub's MAC in `devices.json.hub`. The secret is never written anywhere. `_clean_rec` keeps
  `kind` (`"browser"` when absent, so every existing record reads as before).
- **Kept on the phone** in the Keychain: generic password, service `contexthub.token`, account = the hub's origin,
  `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly` (the Notification Service Extension needs it while the phone is
  locked; never in iCloud Keychain), access group `K473AV4NLD.com.christianalmurr.contexthub.shared` (app and NSE
  only; widgets don't fetch).
- **Rights**: a paired device's, so the same as a paired browser's: it passes `hub_access.refuses()`, its writes mark
  it used, `mine()` reports `paired: true`. Minus §2.6.
- **Revoked** from Paired devices on any paired device: `DELETE /api/access/devices/<id>` (or "Remove all others"),
  unchanged. On removal the hub also (+): closes every open stream of that device after an `event: bye` (§5), stops
  sending it pushes at once, sends its Live Activity one `end`, and drops its push registration once the 10 s undo
  window has passed (an undo brings it back whole, as it does the device).
- **The app on a 401 `removed`**: stops the stream, wipes its caches (records, thumbnails, the App Group snapshot,
  delivered notices), ends the Live Activity, shows "This iPhone was removed from your hub" (spec §4.10). It checks
  once more after 12 s, so an Undo on the Mac within its 10 s brings it straight back; after that it deletes the token.
- **First device.** Pairing the very first device turns "Changes only from paired devices" on (`first: true, on: true`,
  existing). If that is the phone, the Mac's browser can then read but not change until it is paired; the app says so
  on the last pairing screen: "Changes now come only from paired devices. Pair your Mac's browser too, in Settings ›
  Access."

### 2.4 Routes open without a bearer (on the alias)

| Route | Handler | Note |
|---|---|---|
| `GET hello` (new) | `hub_app.hello` | §3 |
| `POST access/pair/start` `{}` | `hub_access.start` | the Mac shows a code |
| `POST access/pair/finish` `{pairing?, code, name, as: "app"}` | `hub_access.finish` (+) | §2.5 |
| `POST access/pair/cancel` `{pairing}` | `hub_access.cancel` | |
| `GET access/pair/poll/<pairing>` | `hub_access.poll` | never the code |
| `POST access/devices/<id>/undo` `{token}` | `hub_access.undo` | (H1) the removal's undo token is its proof, as on `/api` |

These are already exempt from "Changes only from paired devices" (`hub_access.OPEN`); each has its own proof. (H1) On the
alias every `finish` makes an app device, with or without `as`; a valid bearer on an open route is named (`hello`'s
`device`), an invalid one is ignored there.

### 2.5 Pairing, request by request

```
POST access/pair/start            {}
200 {"pairing": "Qm…", "until": 1766153220.5, "claim": "Context Hub app on iPhone"}
409 {"error": "The Mac is already showing a code for another request. Try again in a moment.", "busy": true}
429 {"error": "…no new code until 14:22.", "again_at": 1766154120.0, "waits": true}
503 {"error": "The Mac couldn't show the code: its screen is locked or nobody is logged in at it. …", "nodialog": true}

POST access/pair/finish           {"pairing": "Qm…", "code": "123456", "name": "iPhone", "as": "app"}
200 {"ok": true, "token": "3fa1c0d2e4b5a697.Xy…43 chars", "on": true, "first": false,
     "device": {"id": "3fa1c0d2e4b5a697", "name": "iPhone", "claim": "Context Hub app on iPhone", "kind": "app",
                "paired_at": 1766153101.2, "used_at": 1766153101.2, "this": true}}
409 {"error": "That isn't the code. 2 tries left.", "wrong": true, "left": 2}
409 {"error": "Three wrong codes, so that code is cancelled. You can ask for a new code at 14:08.", "cancelled": true, "again_at": …}
409 {"error": "That code ran out at 14:07. Nothing was paired.", "ran_out": true, "until": …}
409 {"error": "The request was refused at the Mac. Nothing was paired.", "refused": true}
409 {"error": "That code was used already.", "used": true}
400 {"error": "Type the six digits."}
```

A code shown by a paired device ("Pair another device", `POST access/pair/code`, existing) is finished the same way
with no `pairing`. **The QR** (owner's decision: one QR, address and code): the hub's Access page in a paired
browser gets "Pair an iPhone", which asks for that same code and draws
`contexthub://pair?hub=<origin, url-encoded>&code=<6 digits>&until=<epoch>` as a QR (new `hub/hub_qr.py`, stdlib).
Without a paired browser it draws `contexthub://pair?hub=<origin>` only, and the code comes from the Mac's dialog.
The phone's camera or the app's own scanner opens the scheme; the app checks that `hub` is an `https://….ts.net`
origin, calls `hello`, then `finish` with the code. The code in the picture lives 120 s and takes 3 wrong tries, as
typed codes do.

### 2.6 The app rules (new: `hub_app.refuses(method, parts, body, device)`, after the gate)

Equal to a paired browser, except where the owner's decisions or the phone's shape say otherwise. Each refusal is
`403 {"error": "<sentence>", "desk": true}` unless noted.

| What | Rule | Sentence |
|---|---|---|
| `/ws/*` over the alias | 404: no terminal in the app | (none) |
| `POST terminal/*` | refused | "The terminal is on the Mac." |
| `POST sessions` with `kind: "shell"` | refused | "A shell is opened on the Mac." |
| Any change under `roles/`: every method but `GET` (create, copy, save, its project's copy, reset, back, keep, delete, duplicate, restore, project/clear, project/back, starters) | refused (owner: read-only in v1; H2 widened it from the texts to every change, after the review of H1) | "Roles are changed on the Mac for now." |
| `POST sync/setup`, `sync/join`, `sync/recover`, `sync/rotate` | refused: they show a recovery key on the Mac | "Set this up on the Mac: it shows a recovery key there." |
| `POST sessions/<id>/reveal`, `browser/*` | refused | "That opens on the Mac." |
| **Skip permissions** (D37) | allowed with an explicit confirm, see below | |

**Skip permissions from the phone (D37, the owner's change of 19 Dec).** Offered where the web hub offers it, never
suggested, never the default, and never without the confirm:

- Where it is offered: a session's Mode sheet (`POST sessions/<id>/mode`), and New session's own Mode choice when the
  person sets it up themselves (`POST sessions` with `mode`). As on the web.
- Never suggested: the Suggested setup can't produce it, and that already holds on the hub: the advice and brief
  schemas allow only `plan`, `manual`, `acceptEdits`, `auto` (`hub_brief.py` lines 428 and 507); the app's picture
  never draws it as a suggestion.
- Never the default: the phone never pre-selects it. New session on the phone starts from the hub's default chain
  with Skip permissions passed over (to `auto`, the web's own fallback). The phone's Settings › New sessions › Mode
  doesn't list it; if the hub's `default_mode` is already `bypassPermissions` (set on the Mac), the row reads "Skip
  permissions · set on the Mac" and the phone still starts with `auto` unless the person chooses again.
- **Enforced on the hub for app callers** (`hub_app.refuses`, using the resolved mode, so a default or a role can't
  smuggle it in):
  - (H1) A hub-wide session (`project: "@hub"`) always runs with permissions skipped (`hub_data.hub_flags`), so from the
    app its start resolves to `bypassPermissions` and needs the confirm too.
  - `POST sessions/<id>/mode {"mode": "bypassPermissions"}` and `POST sessions {…}` whose resolved mode is
    `bypassPermissions` (given, or from the hub's `default_mode` when `mode` is empty) are refused unless the body
    carries `"confirm": "skip-permissions"`:
    `409 {"error": "Skip permissions needs your yes on the iPhone first.", "confirm": "skip-permissions"}`.
  - `PUT settings {"default_mode": "bypassPermissions"}` from the app is refused: `409 {"error": "Skip permissions
    can't be the default from the iPhone. Choose it for each session.", "name": "default_mode"}`.
  - (H2, after the review of H1) **Enforced where the mode is decided, not per route**: `hub_data.start_sessions` and
    `hub_data.resume_session` call `hub_app.confirm_skip()` when the session would run with permissions skipped, and
    refuse an app caller with the same 409 unless its request carried `"confirm": "skip-permissions"` (the server
    puts `confirm` on the caller it hands the executor). So every route that starts or resumes one needs it: a dream's
    apply and its waiting session (`dream/apply`, `dream/session`, which start with the hub's default mode), a pull
    request's "send to a new session", `sessions/<id>/resume` and `lost/resume` of a session saved in Skip
    permissions (or a hub-wide one), and `catcher/run` (the Dream Catcher's session always skips permissions;
    `hub_catcher.start`).
  - A start, resume or mode change that passes is written to the project's action log as "Skip permissions, from
    “iPhone”" (`hub.record_action`), so the Mac shows who chose it.
  - Notices, widgets and the Live Activity never carry a mode change at all.
- **The confirm on the phone** (exact words; `spec.md` §4.4 had them): an alert, title "Skip permissions?", message
  "Claude will run every command without asking, on your Mac.", buttons "Cancel" (the default, bold) and "Skip
  permissions" (destructive role, rose). Its buttons arm 450 ms after it shows (D11). Only that button's action can
  build the request with `confirm`; the networking layer has no other way to set the field (a type only the alert
  makes).
- Browsers are unchanged: the web sends no `confirm` and needs none.

Everything else a paired browser may do, the app may do, behind the same guards: answering, Stop, Clear the error,
mode and model, close, delete, resume, Update now, the access switch, removing devices, Dream Catcher's "Act on its
verdicts" (with the app's own confirm, spec §4.13).

## 3. `GET hello` (new)

Open without a bearer (§2.4), read-only, cheap. It tells "a Context Hub that knows this iPhone" from "something else
at that address".

```json
{"hub": "context-hub", "api": [1], "name": "Mac mini",
 "version": {"commit": "3d1da8c", "date": "2026-12-19"}, "build": "a1b2c3d4e5f6",
 "origin": "https://mac-mini.tail4d2a.ts.net",
 "features": {"orch": true, "roles": true, "prs": true, "advise": true, "templates": false, "learn": true, "catcher": true, "batch": true},
 "push": {"ready": true, "topic": "com.christianalmurr.contexthub"},
 "device": {"id": "3fa1c0d2e4b5a697", "name": "iPhone"}}
```

`device` is present only when the request carries a valid bearer (then also `paired: true`). `push.ready` is false
until the owner's APNs config is in place (§8.1); the app then says "Your hub can't send notices yet. Set it up in
Settings › Notifications on the Mac." `features` mirrors the feature switches, so the app hides a place whose routes
would 404.

## 4. The endpoints the app uses

Every row is an existing route unless marked. "Handler" is where the work is done; the app reaches it through the
alias. Request bodies are the ones the page sends today; the contract check pins the fields named here.

### 4.1 The whole state

| Route | Handler | The app reads |
|---|---|---|
| `GET state` | `server.cached_state` + `reads_of`, `hub_terminal.hits`, `hub_access.summary` | `sessions[]`, `projects[]`, `groups`, `catcher`, `reads`, `access`, `prs`, `version`, `at` |
| `GET stream` | `hub_push.stream` (+ device binding, `bye`) | §5 |
| `GET home` | `hub.platform` | the hub-wide Home facts (lost sessions, what happened) |

(H1, measured) `asking` is on `needs` rows only, and `branch, error, decisive, tree, orch, role, resumable` only when they
apply: `app_contract_check.py` checks them typed-if-present. A session row (pinned fields): `id, project, title, kind, created, mode, model, effort, pinned, isolate, branch,
alive, state` (`working | needs | finished | error | ended | closing | closed | …`), `orb, activity, asking`
(≤ 200 chars), `asks, error, turn, decisive, tree, orch, role, resumable`, and its pull request part when PRs are
on. (+) H2 adds to a `needs` row: `"ask": {"kind": "question|choice|review|permission|plan|menu|first-run|gate",
"sign": "<sign_of(dialog)>", "answerable": bool}` (§8.3). Unknown `state` and `kind` values are shown with the
hub's own words from the row, never dropped.

### 4.2 A session

| Route | Handler | Request → response (pinned) |
|---|---|---|
| `GET sessions/<id>/record?n=60&have=<sign>` | `hub.session_record` | `{title, note, closedAt, closeResult, created, folder, kept, running[] (H1: a list, the servers still running), items[], earlier, sign}` or `{same: true, sign}`. Item: `{kind: you|claude|tools|ask, text, at, media?[]}`; tools: `{steps[{k, what}], count, errors}`. (H3, built) every item `id` (`<line>.<block>` of the entry it starts at: the same on every read and kept as the transcript grows), every step `n` (its place in its run, from 1), Edit/Write/MultiEdit/NotebookEdit steps `path` (the file as the tool was given it) |
| `GET sessions/<id>/peek` | `hub_status.peek` | `{id, title, state, orb, activity, turn, error, asking, text, at, live, typed, menu, options[], dialog}`; dialog `{kind, question, detail?, multi, options[{n, label, description?, checked?, text?, value?, row?, apart?}], steps?[], step?, next?, rows?[], review?[], warning?, sign, held?}`. `held` (asks-r7): a prompt Claude Code holds back because words sit unsent in its input ("Send or clear your message to answer"): `dialog.held: true` when its rows can be read, and `held: {typed}` on the peek whenever one is held back, also when they can't (a long command folds them away); null otherwise. An older app ignores both |
| `POST sessions/<id>/answer` | `hub_status.answer` | `{choice}` · `{choice, text}` · `{picks[], text?, next?}` · `{step}` · `{row}` · `{text}`, each with `seen: <dialog.sign>` (`""` when answering no dialog) → `{ok, sent?}`. A question of several, all at once (`features.batch`): `{answers: [{step, label?, choice \| text \| picks[] (+text)}], steps: [labels], submit?, seen}`, typed in order, each once its question is open, then the review's Submit → `{ok, sent: n, submitted}`; a refusal part way carries `answered: n`. One answer at a time per session: another while keys go in is refused with `busy: true` ("Answers are going in on the Mac…"). Words are pasted with control characters taken out (a new line or a tab is a space). Round 2026-12-22 (asks-r7, `features.interrupt`): `{text, interrupt: true}` presses Escape first when Claude is working, waits for it to stop (3 s), then sends → `{ok, stopped, joined?}` (`joined`: Claude Code put the type-ahead back in its input and the words go after it). `{release: true}` clears words left in Claude's input that hold a prompt back (Ctrl+U, a line at a time, only while the hint shows) → `{ok, released, cleared?}`; refused with "Words typed at the Mac hold this question back…" when they won't clear. An answer to a held prompt (`dialog.held`) clears them itself first |
| `POST sessions/<id>/key` | `hub_status.press` | `{key: esc|enter|up|down|left|right|tab|btab|space|ctrl-c}`: a menu Claude shows, answered with its keys (the hub's phone path) |
| `POST sessions/<id>/stop` · `/clear` · `/resume` · `/dismiss` · `/delete` | `hub.stop_session`, `hub_status.clear`, `hub.resume_session`, `hub.dismiss_session`, `hub.delete_session` | `{}` |
| `GET sessions/<id>/closing` · `POST /close` | `hub.close_check`, `hub.close_session` | the close sheet's choices |
| `GET sessions/<id>/deleting` | `hub.delete_check` | |
| `POST sessions/<id>/mode` | `hub.set_mode` | `{mode, confirm?}` → `{mode}`; refusals carry the hub's sentence ("This session can't switch to Plan. …") |
| `POST sessions/<id>/model` · `/rename` · `/pin` · `/keep-title` · `/port-stop` | `hub.set_model`, `rename_session`, `pin_session`, `keep_title`, `hub_status.stop_port` | as the page sends |
| `GET sessions/<id>/diff[?path=]` · `POST /review` | `hub_diff.diff`, `hub_diff.review` | Changes sheet; `review {comments[]}` |
| `GET sessions/<id>/agents` · `/crew` · `/shared` · `/artifacts` · `/artifact-text?path=` · `/overview` · `/preview?path=` · `/info?path=` | `hub.session_agents`, `session_crew`, `shared_items`, `artifacts.session_list`, `artifacts.text_of`, `hub_overview.overview`, `hub.preview`, `preview.file_info` (+ H3) | the Details sheet |
| `POST reads` | `hub.set_reads` | Mark read / unread (bookkeeping: allowed from a notice action) |
| `POST lost/resume` · `lost/dismiss` | `hub.resume_lost`, `hub.dismiss_lost` | `{ids?}` |
| `POST sessions` | `hub.start_sessions` | `{project, tasks[], titles?[], mode, model, effort, agent?, role?, orchestrator?, isolate?, code?, repo?, confirm?}` → the started rows |

Errors the app must tell apart, all `409 {"error": …}` from `hub.Refused`: "The question changed before your answer
arrived, so nothing was sent. Read it again." (gets `"moved": true`, +), "That choice is no longer on screen."
(`"gone": true`, +), "Something is already typed in this session. Send or clear it there first.", "That session has
ended." The two flags are additive; the sentence stays the hub's.

### 4.3 Projects, memory, dreams, Dream Catcher

| Route | Handler |
|---|---|
| `GET folders` · `POST projects` · `GET projects/progress` (H3, built: `{name, step, plan[{key, text}], done[], last}`; `plan` is `hub.create_plan`, the page's own lines for the hub's steps folder, memory, commit, in its words; `last` is `{name, display, at, plan, done, ok, fresh?}` or, refused, `{…, ok: false, error, plain?, detail?, folder?, git?}`, kept 10 minutes, else `null`) | `hub.folders`, `hub.create_project`, `hub.create_progress` |
| `GET p/<name>/home` · `/day?day=` · `/agents` · `/worktrees` · `/artifacts` · `/map` · `/map-find?q=` · `/icon` | `hub.home_of`, `day_of`, `project_agents`, `hub_worktrees.route_list`, `artifacts.project_list`, `hub.map_page`, `map_find`, `icon_file` |
| `GET p/<name>/memory` · `/lessons` · `/file?path=` · `/search?q=` · `/pins` | `hub.memory_files`, `lessons_of`, `read_memory` (with `history`), `search_memory`, `pins_of` |
| `POST p/<name>/file` (ORG.md and Steering only, with the hub's conflict check) | `hub.write_memory` |
| `GET p/<name>/dreams` · `/dream?file=` | `hub.dreams_of`, `read_dream` |
| `POST p/<name>/dream/{tick, fact, done, approve, reject, apply, dismiss, forget, release, yours, session, withdraw, run, fix}` | the `hub.*` named in `server.route` |
| `POST p/<name>/{schedule, profile, start, commit-kit, map, map/retry}` · `POST p/<name>/worktrees/{remove, branch, clean}` | as named in `server.route` |

H4, built: `GET p/<name>/home` gives each `repos[]` a `url` (its origin remote as https, `git@` turned into https, no name or token kept), left out when there is no remote or it is a folder on disk. Home's `GET home` doesn't, so it runs no extra git per project. The project profile, and so each `state.projects[]`, has `site`: an https address with a host, at most 200 characters, or `null`. `POST p/<name>/profile {site}` sets it (`""` or `null` takes it away; anything else is refused in words); a field the body leaves out (display, icon or site) keeps what was saved.
| `POST groups` | `hub.set_groups` (reorder, hide, colour) |
| `GET catcher` · `POST catcher/{run, accept, decide, auto}` | `hub_catcher` |

### 4.4 Starting, orchestrating, pull requests, the prompt

| Route | Handler |
|---|---|
| `GET advise?project=` · `/sources` · `/job/<id>` · `POST advise/{start, cancel, close}` | `hub_advise.route`. Per-source gather progress needs no change (H3, checked): while a job reads, `job/<id>` gives `sources[{id, label, state: waiting → reading → found\|missing\|unreadable, fact, items, cut, at?}]`, each row updated as it is read |
| `GET brief?project=` · `brief/job/<id>` · `POST brief/{write, stop, forget, refresh, link}` | `hub_brief` |
| `GET orch/<sid>` · `POST orch/<sid>/plan` · `/gates/<gid>` · `/runs/<rid>/stop` · `/runs/<rid>/resume` · `/stop` | `hub_orch.route` (the person's answer stays the person's: `hub.the_person` passes for a paired device) |
| `GET prs?project=` · `prs/<host>/<owner>/<repo>/<n>` · `POST …/{check, stop, follow, message, send, why}` · `POST prs` | `hub_prs.route` (no merge, ever) |
| `GET roles…` (all reads), `POST roles/<id>/{keep, back, restore, reset, duplicate, delete}`, `POST roles/starters` | `hub_roles.route` (text writes refused, §2.6) |
| `GET templates…` · `POST templates/…` · `GET learn` · `POST learn/…` | `hub_templates.route`, `hub_learn.route` |

### 4.5 Settings, access, sync, updates

| Route | Handler |
|---|---|
| `GET settings` · `PUT settings` · `GET settings/health[?fresh=1]` · `GET settings/about` · `POST settings/{seen, forget-starts}` | `hub_settings` (`PUT` passes `hub_access.refuses_setting` and §2.6) |
| `GET access` · `POST access/pair/code` · `POST access/devices/<id>` (rename) · `DELETE access/devices/<id>` · `POST access/devices/others/remove` · `POST access/devices/<id>/undo` · `POST access/attempts/seen` | `hub_access.route`; `view()` rows gain `kind` (+) so the list shows "iPhone app" and tags `this` |
| `GET sync` · `POST sync/{now, store, device/remove, off, pair, pair/cancel, pair/confirm, rotation/ack, rotation/reject}` | `server.sync_route` (setup, join, recover, rotate: Mac only, §2.6) |
| `GET update` · `POST update/check` · `POST update/apply` | `hub_update` |

### 4.6 Media (§7) and push (§8)

Media: `GET sessions/<id>/thumb`, `/file`, `/blob`, `/info`, `POST sessions/<id>/upload`, `GET preview/link`,
`preview/cached`, `preview/image`. Push: the `push/*` routes, all new.

### 4.7 Pagination and sizes

- The record: newest `n` items (20 to 1500), `earlier` counts the rest. The chat asks `n=60`, and 60 more each time
  "Show earlier" is pressed. The `sign` covers `n`, so a new `n` is a new sign. `have` makes an unchanged chat cost
  `{same: true}`.
- `delta=1` with `have` (feat/chat-fast): a changed chat answers only what changed since the answer signed `have`,
  when the hub still holds that one (its last six per session): `{…, delta: true, after: <id>, first: <id>, items[]}`.
  Keep your items up to and including `after`, add `items`, then drop items before `first`; the result is the newest
  `n`. A hub that can't say (it restarted, the change starts at the first item) sends the whole answer, without
  `delta`, as a hub without this does. The hub reads a transcript once and then only what was added to it.
- An API answer over 1 KB goes gzipped to a caller that sends `Accept-Encoding: gzip` (URLSession does).
- Bounded by the hub: memory search 80 hits, a file's history 30 changes, access attempts 50, a tool run 60 steps,
  media 24 per item, asking 200 characters, a reply 20,000 characters. Everything else is small and unpaginated.
- JSON bodies at most 1 MB (`MAX_BODY`); uploads 40 MB (`MAX_UPLOAD`); a file response 64 MB, more by Range.

### 4.8 Errors, in one table

| Seen | Means | The app shows |
|---|---|---|
| DNS failure for the `.ts.net` name, connect or TLS failure | Tailscale off here, or the Mac off | "Can't reach your Mac" (spec §4.10), "Tailscale is off on this iPhone" when DNS fails |
| `502`/`503`/`504` with a non-JSON body | Serve answers, the hub doesn't | "Your hub is restarting" if an update was applied in the last 5 minutes (the app saw `update/apply`, or `GET update` said so); else "Your hub isn't answering. The Mac is on, but the hub isn't running." |
| `403 {"error": "Not yours."}` | the request lacked the owner's Tailscale login | "This iPhone's Tailscale isn't signed in as the hub's owner." |
| `403 {"app": "origin"}` | a bug in the app's client | logged, "Something went wrong." |
| `401 {"unpaired": true}` / `{"removed": true}` | no token / removed | pairing / the removed screen (§2.3) |
| `403 {"desk": true}` | an app rule | its sentence |
| `409 {"confirm": "skip-permissions"}` | Skip permissions without the confirm | never shown: the app always confirms first; a bug if seen |
| `409 {"error": …}` | the hub refused, with its reason | the sentence, verbatim |
| `400 {"error": …}` | a malformed request | the sentence |
| `404 {"error": "Not found"}` | a feature switched off, or gone | hide the place; re-read `hello` |
| `413` | an upload over 40 MB | "That file is over 40 MB." |
| `429 {"again_at"}` | a pairing back-off | the sentence and the time |
| `500 {"error": "Something went wrong."}` | the hub's own failure (details in its log) | the sentence and "Try again" where the action is idempotent |

## 5. The live channel

`GET stream` with `Accept: text/event-stream`. It is `hub_push.stream`, unchanged apart from the device binding.

- **Events**: `full {seq, state}` once on connect (or when the stream falls behind), then `diff {seq, base, at,
  rows[], gone[], order|null, set{}, unset[]}`, and `ping {seq}` at least every 10 s. `retry: 2000` is sent first.
  (+) `bye {why: "removed"}` just before the hub closes the stream of a device that was removed.
- **Gzip** (+): to an app that sends `Accept-Encoding: gzip` (URLSession does by itself) the feed is gzipped, flushed
  after every event, so the first state is a quarter of the bytes and nothing waits for the next event.
- **Applying**: a `diff` is applied only when `base == the seq held`; otherwise the app drops the stream and
  reconnects (it gets a `full`). `rows` replace rows by `id`; `gone` removes; `order` reorders; `set` / `unset` touch
  the top-level parts.
- **Reconnect**: no byte for 25 s (two and a half pings) means dead. Back-off 0.5, 1, 2, 4, 8, then 15 s, ±20%, reset
  by a `full`. `503` (the hub's 32 streams are taken) waits 5 s. `401` goes to §2.3. After three failed connects in a
  row the app polls `GET state` every 3 s and keeps trying the stream every 30 s.
- **Foreground only.** The stream is opened when the app becomes active and closed when it goes to the background;
  notices and the Live Activity cover the rest. While the stream is open the hub's loop runs at the in-view rate.
- **The chat** is not on the stream: when a `diff` changes the open session's row, or every 2.5 s while that row is
  `working`, the app asks `record?n=…&have=<sign>`; while the row is `needs`, or its `ask.sign` changed, it asks
  `peek`. That is the page's own rhythm (`app.js` `loadRecord` / `loadPeek`).
- **Device binding** (+): the stream remembers its device; the hub checks the device is still paired once right after
  the stream registers (a removal between admission and then gets `bye` before any state) and every 10 s however
  busy the feed, and if not, sends `bye` and closes. Removal also kicks the streams at once.

## 6. Uploads

`POST sessions/<id>/upload?name=<file name>`, `Content-Type: application/octet-stream` exactly, `Content-Length` ≤
40,000,000, the raw bytes as the body → `200 {"path": "/Users/…/uploads/<sid>/<4 hex>-<name>", "name": "<clean
name>"}`. Refusals: `413 "That file is over 40 MB."`, `409 "Share images, audio, video, PDFs or text files."`
(`hub.kind_of` by extension). Then the message is sent as the page does: `POST sessions/<id>/answer {"text":
"<what was typed>\n\n<path with spaces escaped as \\ >", "seen": ""}`. On the phone first: HEIC becomes JPEG, a
picture over 2.5 MB is shrunk to 2400 px on its long side (as `asJpeg` in `app.js`). The bubble shows at once with a
ring while it uploads (spec motion #35). The hub keeps the upload as a separate file and the path in the text, as
today (spec §9.4 left that choice open; keeping it means no hub change).

## 7. Media

**Where bytes come from: only the hub's routes, with the token.** The app never fetches a URL found in a transcript
(D33).

| Route | Gives | Caps |
|---|---|---|
| `GET sessions/<id>/thumb?path=…` or `?ref=…`, `&px=320|640|960`, `&as=heic` (2026-12-22; an older hub ignores it) | with `as=heic` a PNG's, a WebP's or a PDF's small copy is a HEIC (about a quarter of the PNG's bytes at the same size; the PNG where the Mac can't write one); it carries an `ETag`, and `If-None-Match` gets a 304 when the picture is the same; else a JPEG or PNG made once with `sips` and cached; a PDF's first page; (H3, built) a video's poster frame, always a JPEG: Quick Look's (`qlmanage -t -s <px>`, never larger than the video) made a JPEG with `sips`; refused "That video has no frame to show." for an MP4/MOV with no video track or a WebM that doesn't start as one, never handed to Quick Look | small images come back whole; SVG comes back as SVG and the app shows it as a file card, never as a picture |
| `GET sessions/<id>/file?path=…` | the file, with `Range` (`206`), `nosniff`, a sandbox CSP | at most 64 MB per response; more by Range |
| `GET sessions/<id>/blob?ref=<line>.<block>[.<inner>]` | a pasted image or a screenshot from a tool result | |
| `GET sessions/<id>/info?path=…` | `{name, path, folder, kind, size, modified, lines?, more?, head?, width?, height?}`; (H3, built) `duration` (s, 2 decimals) for video and audio, `width`/`height` for video (turned upright by its track matrix), from the MP4/MOV boxes else Spotlight; `poster` (bool) on every video; `pages` for a PDF when its page tree says | |
| `GET preview/link?url=…` | a card `{url, host, title, description, site, image, icon, kind, asked}` or `{refused: "<sentence>"}` | the hub's guards: public addresses only, ports 80, 8080, 443, 8443, 2 s, 512 KB, 4 redirects |
| `GET preview/cached?url=…&url=…` | the cards it already has | |
| `GET preview/image?id=…` | a card's picture | |

All are guarded by `hub.resolve_shared` (the session's owner, the allowed roots, no secrets). The preview guard in
`server.handle` requires `Sec-Fetch-Site` to be `same-origin` or `none` **when present**; the app sends none, which
passes as it is: spec §9.1's worry about the link route needs no change.

The record's `media` entries: `{kind: image|video|audio|pdf, path, name, w?, h?}`, `{kind: image, blob, name, w?,
h?}`, `{kind: link, url}`. (H3, built) `size` in bytes on `path` and `blob` entries, `w`/`h` on blob images when the
record had none. The app reads `size` to say "Too large to show here · Open on the Mac" (over 200 MB, or over 64 MB
for anything but video) without another call.

**Playing video with a bearer.** `AVPlayer` can't add headers to its requests by public API, so the app gives it a
`chmedia://` URL and an `AVAssetResourceLoaderDelegate` that turns each of its range requests into an authorised
`GET file` with `Range`. A video only ever plays on tap, muted (spec §4.15 rule 5). Fallback if that proves
unreliable: download whole (≤ 64 MB) to the cache, then play the local file.

**In-app Safari views** (artifacts, links) carry no token. Links go to the web as any link does. An artifact opens at
the hub's canonical `/api/sessions/<id>/raw/<path>`, which a read with the Tailscale identity alone may open (reads
are open to the signed-in person, as for any browser on the tailnet); its sandbox CSP is the hub's.

**On the phone**: thumbnails cached with the session's record and wiped with it, and all of it on removal (D26).

## 8. Push: notices and the Live Activity

### 8.1 The sender (new `hub/hub_apns.py`), and the key

- **Config**, written by the owner in `~/.config/agent-hub/config.json`; the hub never writes it:
  ```json
  "apns": {"team": "K473AV4NLD", "key_id": "<the key's 10-character id>", "key": "/full/path/to/AuthKey_<id>.p8",
           "topic": "com.christianalmurr.contexthub"}
  ```
  The key is the APNs auth key the owner's team already has (APNs keys are per team and serve every app of the team);
  `key` points at it where it already lives. If it is kept only in the Keychain, `"sign": ["<command>", "<args>…"]`
  replaces `key`: a command that reads the JWT's signing input on stdin and writes the DER signature on stdout. The
  hub never opens the key: `/usr/bin/openssl dgst -sha256 -sign <key>` does, with the input on stdin.
  `server.py --check` checks the block's shape and that `key` exists, is the owner's, is not group or world
  readable, and is not inside a project, a memory store or the hub's own clone; it prints no path contents.
- **Provider token**: ES256 JWT `{"alg": "ES256", "kid": key_id}.{"iss": team, "iat": now}`, the DER signature turned
  into raw r‖s (as `~/projects/dashboard/bin/push.py` does), kept **in memory only**, made again after 50 minutes or
  on `ExpiredProviderToken`.
- **Sending**: `curl -s --http2 -m 20 -K -` with the authorization, `apns-topic`, `apns-push-type`, `apns-priority`,
  `apns-collapse-id`, `apns-expiration` headers and the JSON body all on stdin, never in argv;
  `https://api.push.apple.com` or `api.sandbox.push.apple.com` by the device token's `env`. One sender thread with a
  queue: the state loop never waits on Apple.
- **Answers**: 200 sent; 400 `BadDeviceToken` / `DeviceTokenNotForTopic` and 410 `Unregistered` drop that token;
  403 `ExpiredProviderToken` / `InvalidProviderToken` sign again once, then mark push "not ready" with the reason for
  Settings; 429 back off a minute; 5xx retry after 2, 10 and 60 s, then drop the notice (a stale notice is worse than
  none).
- **Kept** in `<state>/push/` (0700; added to `hub_shell.NAMES`, so sessions can't write it): `devices.json` (0600,
  §8.2) and `sent.jsonl` (when, device id, kind, session id, collapse id, status, reason; the first 8 characters of
  the token; never a title, a body or a JWT; trimmed past 2000 lines). Every hub session also gets a `Read(<key>)`
  deny rule (+ `hub_shell`), so Claude in a session doesn't read the key either.
- **Stand-ins**: `HUB_PUSH_DRY=1` runs the whole path and writes what would have gone to `<state>/push/dry.jsonl`;
  `HUB_APNS_URL=http://127.0.0.1:<lab port>` (honoured only on a second instance, like `HUB_PAIR_SHOW`) sends to a
  stand-in APNs; tests sign with a throwaway key made by `openssl ecparam` in a temporary folder.

### 8.2 Device registration (new routes; bearer only, and the device is the bearer's)

| Route | Body → answer |
|---|---|
| `POST push/register` | `{"token": "<hex APNs device token>", "env": "production"|"sandbox", "app": "1.0 (42)"}` → `{"ok": true, "prefs": {…}}`. A new token replaces the old one |
| `DELETE push/register` | → `{"ok": true}` (notices off in iOS, or signing out) |
| `GET push/prefs` · `PUT push/prefs` | `{"needs": true, "finished": false, "error": true, "catcher": true, "prs": true, "activity": true, "activity_text": true, "text": false, "quiet": {"from": "22:30", "to": "07:30"} or null}` (spec §4.9, owner's defaults) |
| `POST push/activity` | `{"start_token": "<hex>", "env": …}`: the Live Activity's push-to-start token |
| `POST push/activity/<activity id>` · `DELETE push/activity/<activity id>` | `{"token": "<hex>"}`: one running activity's update token |
| `GET push/notice/<ref>` | §8.4 (the NSE) |
| `POST push/test` | `{}` → `{"ok": true}` or `{"error": "<Apple's reason in words>"}`: one passive notice "Context Hub · Notices work." |

For the web's Settings (canonical `/api`, a paired browser): `GET /api/push` → `{"ready", "problem"?, "devices":
[{"id", "name", "prefs", "registered_at", "last_sent", "last_error"}]}`, `PUT /api/push/devices/<id>/prefs`,
`POST /api/push/test {"device"}`. `devices.json` holds per device id: `{apns: {token, env}, activity: {start_token,
tokens{}}, prefs, registered_at, app}`. The sender sends only to device ids that `hub_access` still lists as paired
apps, checked at send time.

### 8.3 What makes a notice (new `hub/hub_notify.py`, fed by `hub_push._publish`)

The hub's loop runs only while something watches. (+) A registered phone with notices on counts as a hidden page:
the slow lane (`PROBE_BG` 2 s; a hook's write still shows within a couple of seconds; screens every 10 s at most).
(H2, measured) With only the phone watching (no stream, no poll), the look-again-anyway and the projects come every
5 minutes instead of 20 s and 60 s: 12 idle lab sessions cost about 6% of a core at 20 s (mostly the git and tmux
the hub runs per row) and 1.65% so over 10 minutes; a hook's `needs` is a queued notice in about 2.2 s either way
(`tests/notify_cost_check.py`).

| Event | Fires when | Kind · level · collapse id · expiry | Actions (category) |
|---|---|---|---|
| A question | a row turns `needs` with `ask.kind` `question`/`choice`/`review` and its `ask.sign` isn't the last one notified, held ≥ 2 s | `question` · time-sensitive · `n-<sid>` · 1 h | `CH_QUESTION`: "Answer" (opens the answer sheet); when `answerable` and the text is fetched, up to two of Claude's options (§8.4) |
| A permission | `ask.kind` `permission`, or a `PermissionRequest` hook before the dialog is drawn | `permission` · time-sensitive · `n-<sid>` · 1 h | `CH_LOOK`: "Look" (opens the session). Never Yes |
| A plan | `ask.kind` `plan`, or an orchestrator's plan waits (`row.orch`) | `plan` · time-sensitive · `n-<sid>` · 1 h | `CH_REVIEW`: "Review" |
| A role gate | `row.orch.needs` gains a gate | `gate` · time-sensitive · `n-<sid>` · 1 h | `CH_ANSWER`: "Answer" (opens the gate in the session) |
| A menu Claude shows | `ask.kind` `menu`/`first-run` | `look` · time-sensitive · `n-<sid>` · 1 h | `CH_LOOK` |
| Stopped with an error | a row turns `error`, once per turn | `error` · active · `e-<sid>` · 6 h | `CH_LOOK` |
| Finished (off by default) | a decisive finish, once per turn | `finished` · passive · `f-<sid>` · 24 h | `CH_FINISHED`: "Reply" (text input; sends with `seen: ""`), "Mark read" |
| Dream Catcher finished | its run ends and something waits | `catcher` · passive · `catcher` · 24 h | `CH_REVIEW` |
| A pull request waits for you | a followed PR's wait becomes yours | `pr` · active · `pr-<rid>` · 24 h | `CH_LOOK` |

- **Answerable** (a plain question, owner's rule): `ask.kind == "question"`, one answer (not `multi`), at most one
  question (no `steps` beyond one), 2 to 4 numbered options, and the first two plain (no `text` row). Permissions,
  plans, gates, menus and reviews never are. The answer carries `seen: <sign>`, and the sign includes the dialog's
  kind, so an answer meant for a question can never land on a permission that took its place: the hub answers
  "The question changed…" and sends nothing.
- **Quiet**: one alert per session per 20 s unless the kind changes; the project's `muted_projects` setting sends
  nothing; inside the device's quiet hours every notice is passive with no sound.
- **Withdrawn** when the thing is answered elsewhere: the row leaves `needs`, or it is marked read. A background push
  `{"aps": {"content-available": 1}, "ch": {"v": 1, "withdraw": ["n-<sid>"]}}` (priority 5) asks the app to remove
  it; Apple may delay these, so the app also clears stale notices every time it opens.

### 8.4 The payload, and the text that never goes through Apple

Default (title: the project; body: "A session needs you", no session text):

```json
{"aps": {"alert": {"title": "tidepool", "body": "A session needs you"}, "sound": "default",
         "interruption-level": "time-sensitive", "relevance-score": 1.0, "thread-id": "s-1a2b3c4d",
         "category": "CH_QUESTION", "mutable-content": 1, "badge": 2},
 "ch": {"v": 1, "kind": "question", "sid": "1a2b3c4d", "project": "tidepool", "ref": "Zk3…", "answerable": true,
        "counts": {"needs": 2, "working": 3}, "at": 1766153300}}
```

Bodies by kind: "A session needs you" (question, permission, plan, gate, look), "A session stopped with an error",
"A session finished", "Dream Catcher · 3 wait for you", "#12 waits for you". Project names and PR numbers do go
through Apple; nothing Claude or the person wrote does.

**"Show what Claude asks in notices"** (`prefs.text`, off by default) is done on the phone: the Notification Service
Extension (`mutable-content: 1`) calls `GET push/notice/<ref>` over Tailscale with the token from the shared Keychain
and rewrites the notice in place:

```json
{"current": true, "kind": "question", "sid": "1a2b3c4d", "project": "tidepool", "session": "Notifications page",
 "title": "tidepool · Notifications page", "body": "Which layout should the settings page use?",
 "options": [{"n": 1, "label": "Sidebar"}, {"n": 2, "label": "Tabs"}], "sign": "9f3e…", "until": 1766156900}
```

(Round 7, D-R7-13) Every needs-you text also says how it can be answered outside the app (`hub_notify.answer_fields`,
from the dialog whose sign the row carries; nothing when they differ): `sign`; `options` `[{n, label ≤ 80}]`, the
choices that take no words (≤ 4; a permission's every one, so the phone finds its plain "Yes" and "No"); `words`, the
n of the option that takes words (`0`: a reply that asks, with no dialog: a reply in words); `multi`; `count`
(questions at once, when more than one); `review`; `held` (a destructive action the hub holds: the app only); a
permission's `what` (`command`, `edit`, `fetch`, `other`) and `run`, the whole command when it is one line ≤ 300 (never
cut), or `show`, `head`, `lines`, `whole`, `added`, `removed` and `risk` (2026-12-22, §8.5). The phone shows Claude's options as buttons, "Allow once" / "Don't allow" for an ordinary command, "Approve" for
a plan, and opens the app for the rest.

A permission's `body` is "Asks to run: npm test -- rate-limit" (≤ 300 characters); a plan's "Claude's plan is
ready". `options` only when answerable. The ref works for the device it was sent to, for one hour, and answers
`{"current": false}` once the question is gone, so the extension shows "tidepool · Answered elsewhere". If the fetch
fails within 5 s (Tailscale not connected), the notice stays as Apple brought it. For the options the extension
registers a category `CH_Q.<sign 8>` with one action per option (authentication required, not foreground); the app,
woken in the background, sends `POST sessions/<sid>/answer {"choice": n, "seen": "<sign>"}`. If the hub answers
"The question changed…", the app posts a local notice saying so. Spec §5.1's notice text moves to this route. The
Live Activity can't fetch, so its text goes in its payload, through Apple, which the owner accepted for it (D38,
§8.5); notices keep the "needs you"-only default.

### 8.5 The Live Activity (one for the hub, D17)

- Attributes type `HubActivityAttributes {hub: String}`; content state (≤ 4 KB):
  `{"v": 1, "needs": 2, "working": 3, "top": {"sid": "1a2b3c4d", "project": "tidepool", "session": "Notifications
  page", "kind": "question", "line": "Which layout should the settings page use?", "since": 1766153180}, "calm":
  false}`. `kind` is one of the notice kinds or `working`.
- **Text in the activity (D38, owner's decision of 19 Dec)**: `session` is the session's name (≤ 60 characters) and
  `line` what it waits on or does: the question (question, gate; ≤ 160), "Asks to run: <command>" (permission;
  ≤ 160), "Claude's plan is ready" (plan), "Stopped with an error", or the current step while working (≤ 80). This
  text passes through Apple, which the owner accepted for the Live Activity only. It is on by default, under its own
  switch `prefs.activity_text` ("Show names and questions in the Live Activity"); off, `session` and `line` are left
  out and the activity shows project, kind and counts. (Round 7) With the text on, `top` also carries the answer
  fields of §8.4 for its buttons, shorter: `options` ≤ 3 of ≤ 40 characters, `run` only when ≤ 150 whole.
  (2026-12-22) For a permission, `options` always keeps Claude Code's plain "Yes" and "No". What it asks comes whole
  or not as something to allow: `run` (a command of one line), else `show` (≤ 200 characters and 5 lines: a command of
  several lines, an edit's path, a fetch's address, a search's words), else `head` (its first line, ≤ 80) and `lines`.
  `whole`: the hub saw all of it on the screen (nothing folded or wrapped away, no letters that draw as nothing, and
  not a dialog the command drew itself); an edit also has `added` and `removed`, its changed lines. `risk` is the line
  that keeps the yes in the app (hub_status.glance_risk, edit_risk). **The app offers Allow only for a command, an edit
  or a fetch that is `whole`, without a risk, and that fits on the activity in full; else Deny and Open, with why.** At
  the press it reads the dialog again (`peek`, whose permission dialog carries the same fields as `glance`): the same
  sign, whole, no risk, or nothing is sent. The hub's `glance_risk` is stricter than the chat's line (any `rm`, quoted
  text, a script piped to a shell). A new activity token gets the state at once. Notices are unaffected: `prefs.text` stays off by default and
  their text is still fetched by the NSE, never put in an alert's payload.
- Started by the app (`Activity.request(…, pushType: .token)`) while it is open and something works or waits; it
  registers the activity's token with `POST push/activity/<id>`. Started by the hub with the push-to-start token when
  the app isn't open (`event: start`, `attributes-type`, `attributes`, and an `alert` "A session needs you").
- Updates (`apns-push-type: liveactivity`, topic `<bundle id>.push-type.liveactivity`, `event: update`,
  `timestamp`, `stale-date` +15 min) only when the counts, the top session, its kind or its `ask.sign` change (a step
  line alone never triggers one; it rides along with the next update): priority 10 when
  something new needs you, 5 otherwise, at most one routine update per 15 s.
- When nothing works or waits: one calm `update`, and after 15 quiet minutes `event: end` with `dismissal-date` now. An
  ask in between updates that activity. Never end it and let it linger: the next ask would start a second one, iOS
  stacks the two, and the first tap on Allow only spreads the stack (seen on the simulator, 2026-12-22). iOS ends an activity after 8 hours;
  if sessions still run the hub starts a new one with the start token.

### 8.6 What the phone keeps for widgets

Widgets read only the App Group snapshot (`group.com.christianalmurr.contexthub`), written by the app on every state
it applies and by the NSE from `ch.counts`. They never fetch. The snapshot is wiped on removal.

## 9. Identifiers the app is built with

| | |
|---|---|
| Bundle id | `com.christianalmurr.contexthub` (team K473AV4NLD) |
| Extensions | `.widgets` (widgets and the Live Activity), `.notify` (Notification Service Extension) |
| App Group | `group.com.christianalmurr.contexthub` |
| Keychain group | `K473AV4NLD.com.christianalmurr.contexthub.shared` |
| URL scheme | `contexthub://` (`pair`, `session/<sid>`, `project/<name>`) |
| Capabilities | Push Notifications, Time Sensitive Notifications, App Groups, Keychain Sharing |
| User agent | `ContextHub-iOS/<version> (iPhone; iOS <x>)` |
