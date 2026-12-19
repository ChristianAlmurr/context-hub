# Context Hub for iPhone: the build plan

Architect (`ios-plan`), 19 Dec 2026, against `main` 3d1da8c. The contract is `api.md`; the design is `spec.md`,
`inventory.md`, `decisions.md`. Phases H1 to H3 grow the hub; I1 to I6 build the SwiftUI app. Each phase lists the
files it touches, its tests, its exit criteria, what can run beside it, and its risks.

## Ground rules for every phase

- **Browsers see no change.** Every hub change is either on the app's alias (`/api/app/v1/*`, `api.md` §2), a new
  route, or an additive field. `/api/*` keeps its guards as they are: `identified()`, the Origin check on writes, the
  sandbox and preview guards, `hub_access.gate`, "Changes only from paired devices". Nothing is weakened; the app's
  admission adds a second proof (the bearer) on top of the Tailscale identity.
- **Offline tests only, on stand-ins.** Lab hubs are second instances (the six `HUB_*` variables, `tests/instance.py`)
  on lab ports 8880 to 8899, each agent with its own state folder, `HUB_TMUX` and `HUB_CDP_PORT` (gotcha: two labs on
  one socket end each other). `HUB_PAIR_SHOW` stand-in always set (gotcha: a test that drops it opens real dialogs).
  Lab config: `"updates": false`, theme dark, no `reduce_motion`. Never run `tests/test_hub.py` or
  `worktrees_check.py`; `questions_check.py` and the `*_claude_check.py` suites start real Claude sessions and run
  only with the owner's yes. Nothing touches port 8491, `~/.config/agent-hub`, `~/.local/state/agent-hub`,
  `~/.claude`, `~/.almurr` or `~/projects/agent-hub-public-sync`.
- **Ports**, so parallel agents never share one: H1 lab 8880 (+8881 preview), Serve stand-in 8882; H2 lab 8884
  (+8885), APNs stand-in 8886; H3 lab 8888 (+8889); app end-to-end lab 8892 (+8893), Serve stand-in 8894. Check a
  port is free with `lsof -ti tcp:PORT -sTCP:LISTEN` first.
- **A Serve stand-in** (`hub/tests/serve_standin.py`, H1): a small reverse proxy on a lab port that does what
  Tailscale Serve does for the hub: strips any client `Tailscale-User-*` header, sets `Tailscale-User-Login` to the
  lab's login and `Host` to the lab origin's, passes the rest (streaming SSE unbuffered). curl checks and the
  simulator use it; the hub itself has no test-only path.
- **One or two review rounds per phase at most** (owner's standing preference); parallel work where the files don't
  meet.

## H1: the app's auth and API spine

**Builds**: the alias and its admission, the app token from the existing pairing, the app rules (with Skip
permissions behind its confirm, D37), `hello`, the stream's device binding, the contract check and the fixtures the
app is built on.

Files:
- `hub/hub_app.py` (new): `admit(method, parts, headers)` (`api.md` §2.2), `refuses(method, parts, body, device)`
  (§2.6, including the Skip permissions rule on the resolved mode), `hello()`, `adapt()` (empty in v1).
- `hub/server.py`: in `handle()`, right after `identified()`: if `parts[:3] == ["api", "app", "v1"]`, run
  `hub_app.admit` in the executor, strip the prefix, carry `app` and the device; skip the `same_origin` check only for
  admitted app requests; refuse WebSocket upgrades on the alias; pass the device to `hub_push.stream`; call
  `hub_app.refuses` before `route()`; set `base.CALLER` (a `contextvars.ContextVar`, run with `copy_context().run`
  in the executor) to `{"kind": "app", "device": …}` so `hub_data` can write "from “iPhone”" in the action log.
- `hub/hub_access.py`: `kind` kept by `_clean_rec` (default `"browser"`), shown by `_public`/`view`; `device_of` reads
  cookies for browser devices and, for app requests, the bearer for app devices only; `finish(…, app=True)` returns
  the token in the body and no cookie; `short_ua` names "Context Hub app on iPhone"; `_dialog_words` by kind; a
  removal hook list (`on_removed`) that `hub_push` and later `hub_notify` subscribe to; undo restores through the same
  hook.
- `hub/hub_base.py`: `CALLER`.
- `hub/hub_data.py`: `start_sessions` and `set_mode` read `base.CALLER` for the action log line only (the refusal
  lives in `hub_app`, so the handlers stay as they are).
- `hub/hub_status.py`: `Refused(MOVED_ON, moved=True)`, `Refused(GONE_CHOICE, gone=True)` (additive flags).
- `hub/hub_push.py`: `stream(…, device=None)`; each ping checks the device is still paired, else `bye` and close;
  removal kicks the streams.
- `hub/hub_browser.py`: the preview proxy drops `Authorization` along with the hub's cookies (`OURS`), so a bearer
  could never reach a dev server (gotcha: the cookie that reached dev servers).
- `hub/ui/access.js`: Paired devices shows the kind ("iPhone app" under the name). No other web change in H1.
- `hub/README.md`: an "The iPhone app" section: the alias, the token, what a removal does.
- Tests: `hub/tests/app_check.py` (new), `hub/tests/app_contract_check.py` (new), `hub/tests/serve_standin.py` (new),
  `hub/tests/access_check.py` (cases added, none changed).

Tests (all offline, lab 8880, Serve stand-in 8882):
- `app_check.py`: the alias refuses a request with `Origin` (each of: the hub's own, another site, `null`), with any
  `Sec-Fetch-*`, with a `Cookie`; without the owner's login (`Not yours.`); without a bearer outside §2.4; with a
  browser device's secret as a bearer; with a well-formed unknown bearer (`removed`). Pairing through the alias with
  the stand-in dialog: a token comes back once, never in `devices.json`, `attempts.jsonl`, the server log or any file
  under the lab state (grep for the secret: 0 hits). The same code typed over `/api` gives a cookie and no token.
  With "Changes only from paired devices" on, an app write passes and an unpaired browser's is still refused.
  Removal: the next request is 401 `removed`, an open stream gets `bye` and closes within one ping; Undo within 10 s
  brings the same token back. Each app rule of §2.6 refuses with its sentence; a paired browser doing the same is not
  refused. **Skip permissions**: `POST sessions/<id>/mode {"mode": "bypassPermissions"}` from the app is 409
  `confirm` without the field and passes with `"confirm": "skip-permissions"`; a start whose mode is empty and whose
  `default_mode` is `bypassPermissions` is 409 without it; `PUT settings {"default_mode": "bypassPermissions"}` from
  the app is refused; the same three from a paired browser behave as today; the action log line names the device.
  (`set_mode` needs a live Claude for the pass case: that case is checked on the guard in process, and through the
  server only up to the refusal.)
- **Browsers unchanged**: `access_check.py`, `guards_check.py`, `header_check.py`, `media_check.py`, `sessions_check.py`,
  `settings_check.py` and `push_check.py` (the last two against the running lab) pass with no change to what they
  expect. `app_check.py` also replays a fixed list of browser requests (reads, writes, a stream, a WebSocket upgrade,
  a sandboxed artifact's GET) against the lab and compares status and refusal body with the same list run on
  `main` 3d1da8c in a second lab: identical.
- `app_contract_check.py`: builds a throwaway project with fixture sessions (a transcript with text, steps, media, an
  `AskUserQuestion`; the `.ansi` screens in `tests/screens/` for peeks), calls every route of `api.md` §4 through the
  alias, and checks the pinned fields and their types. `--write <dir>` saves each answer as the app's fixtures
  (into the app repo: `~/projects/context-hub-ios/Fixtures/hub/*.json`), plus scripted SSE sequences (`full`, `diff`s, `ping`, `bye`).

Exit criteria: every check above passes; `server.py --check` passes on the lab config; a curl session through the
Serve stand-in pairs, reads `state`, follows `stream`, sends `answer` to a fixture and is cut off by a removal; the
fixtures are written. Review: one round on the diff, aimed at §2.2.

Runs beside: I1 (from `api.md` and hand-written fixtures until H1's are written).

Risks: (1) the alias strip must happen before every `parts`-based guard and after `identified()`; a guard that reads
the raw path would miss it, so `app_check` covers each guard through the alias. (2) A pre-H1 hub reading a
`devices.json` with app devices keeps them as browser devices; an app secret then works as a cookie on that old hub.
Low risk (the owner runs one hub), noted in the README. (3) `contextvars` don't cross `run_in_executor` by
themselves: the caller is passed with `copy_context().run`, checked by a test that reads it inside a handler.

## H2: push, the live channel's always-on loop, and the web's settings

**Builds**: the APNs sender, the notice rules, device and Live Activity registration, the QR, and the web's
"Notifications" block and "Pair an iPhone".

Files:
- `hub/hub_apns.py` (new): config, JWT via `openssl` (in memory), `curl --http2 -K -`, the answer table, the sender
  thread, `sent.jsonl`, dry run, the stand-in URL on second instances only (`api.md` §8.1).
- `hub/hub_notify.py` (new): transitions to notices (§8.3), debounce, quiet hours, muted projects, withdraw, notice
  refs for the NSE (in memory, one hour, per device), Live Activity content and its update rate (§8.5).
- `hub/hub_push.py`: `watched()` counts a registered phone with notices on as a hidden page (slow lane); `_publish`
  hands the new state to `hub_notify.observe` (it only compares and queues; sending is on the sender thread).
- `hub/hub_status.py`: the `ask` part of a `needs` row (`kind`, `sign`, `answerable`), computed where the screen is
  already read (`dialog_in` on the captured screen; hook-only permissions get `kind: "permission"`, `sign: ""`).
- `hub/server.py`: the `push/*` routes and `/api/push` for the web.
- `hub/hub_settings.py`: `cli_check` validates the `apns` block (shape, the key file's owner and mode, not inside a
  repo, store or the clone; nothing printed from it).
- `hub/hub_shell.py`: `"push"` in `NAMES`; a `Read(<apns key>)` deny for hub sessions when a key path is set.
- `hub/hub_qr.py` (new): a stdlib QR encoder (byte mode, ECC M, versions 1 to 6) to SVG.
- `hub/hub_access.py`: the removal hook drops the device's push registration after the undo window.
- `hub/ui/access.js`, `access.css`: "Pair an iPhone": the code as today plus its QR, the address-only QR when this
  browser isn't paired.
- `hub/ui/app.js` (Settings › Notifications & sound): an "On your iPhone" block: each registered phone with its
  switches (the phone's prefs), "Send a test notice", and the push setup state ("Ready" or what is missing, in the
  hub's voice: "Add an apns block to config.json: team, key_id, key, topic."). Nothing in it polls while the section
  is closed.
- `hub/README.md`: push set-up for the owner (see "Owner steps").
- Tests: `hub/tests/apns_check.py`, `hub/tests/notify_check.py` (new), additions to `access_browser_check.py` and
  `settings_check.py`.

Tests (lab 8884, APNs stand-in 8886):
- `apns_check.py`: a throwaway EC P-256 key made with `openssl ecparam` in a temp folder; a stand-in APNs on 8886
  (plain HTTP: curl's `--http2` falls back to HTTP/1.1 against it) records each request. Checks: the JWT verifies
  with the key's public half, `kid`/`iss`/`iat` right, reused within 50 minutes, renewed after; headers (`apns-topic`,
  push type, priority, collapse id ≤ 64 bytes, expiry) per kind; the body per §8.4; nothing but the topic and the
  token in curl's argv (read from `ps` during a slow stand-in answer); 410 drops the token; 403 `ExpiredProviderToken`
  signs again once; 429 and 5xx back off and then give up; no key path, JWT or body text in `sent.jsonl`, the log or
  the state folder; `HUB_APNS_URL` ignored on an instance that isn't a second one; dry run writes `dry.jsonl` and
  sends nothing.
- `notify_check.py` (in process, a clock of its own): fed sequences of states, it checks the notices that come out:
  each kind of §8.3 with its level and actions; `answerable` true only for a plain single question and false for
  permission, plan, gate, menu, review, multi, several steps; a question replaced by a permission in the same
  session sends a new notice whose sign differs, and an answer with the old sign is refused by `answer()`;
  flapping `needs` under 2 s sends nothing; one alert per 20 s; finished off by default; quiet hours make everything
  passive; a muted project sends nothing; a removed device gets nothing from that moment, an undone one again;
  withdraw on answer elsewhere and on mark read; the payload never holds `asking`, `text`, a title or a command;
  `push/notice/<ref>` gives the text only to its own device, only within the hour, and `current: false` once the
  question is gone; the Live Activity sends no more than one routine update per 15 s and one `end` when all is quiet;
  its content carries the session's name and the question (or command) only while `activity_text` is on (the
  default, D38), and never more than the caps of `api.md` §8.5; with it off, project, kind and counts only.
- **Loop cost**: with 12 fixture sessions and nobody watching but a registered phone, the loop's CPU time over 10
  minutes stays under 2% of one core on average (`time.thread_time` sampled), and a hook's `needs` event becomes a
  queued notice within 3 s.
- Browser checks (`HUB_CDP_PORT` of the lab's own): Access shows "Pair an iPhone"; its QR decodes (Chrome's
  `BarcodeDetector`) to the right `contexthub://pair` URL; the code row behaves as before. Settings' Notifications
  block passes the shared page check (a poll keeps typed text, focus and a press; zero requests with the section
  closed; 44 px targets); its switches save to the phone's prefs; "Send a test notice" says "Sent" or Apple's reason.

Exit criteria: the above pass; H1's checks still pass; `push_check.py` (the web's live feed) passes unchanged. A real
send to a real phone is I3's exit, not H2's.

Runs beside: H3 (different files but `server.py` routes, merged in order H2 then H3); I2.

Risks: (1) the slow lane always on when a phone is registered: measured above; if over budget, watch only the hook
and status folders (no screen captures) when no page is open. (2) The dialog's kind comes from reading the screen;
the `sign` carries the kind, so a misread can't make a permission answerable from a notice without the hub refusing
the answer, but a misread question would only offer "Look". (3) Background withdraw pushes are throttled by Apple:
the app also clears stale notices when it opens. (4) The QR encoder is new code with no reference library on the
Mac: Chrome's decoder in the browser check is the test oracle.

## H3: media, record ids, progress

**Builds**: what spec §9.4 to §9.6 asked for.

Files:
- `hub/hub_data.py`: record items get `id` (`<line>.<block>` of the transcript entry, stable as the transcript only
  grows), steps `n`, Edit/Write/MultiEdit/NotebookEdit steps `path`; `media` path and blob entries get `size`, blob
  images `w`/`h` when missing; `create_progress()` gains `plan` (the step list, from the same code the page's plan
  comes from), `done`, and `last` (the result of the last create, kept 10 minutes, so a phone that lost the long
  `POST projects` answer still learns how it ended).
- `hub/hub_preview.py`: a video's poster via `/usr/bin/qlmanage -t -s <px>` into the thumbs cache; duration and size
  for MP4/MOV/M4A/M4V by reading the `mvhd`/`tkhd` atoms (stdlib, about 50 lines), else `mdls`, else none; `pages`
  for a PDF (best effort from its page tree); `info` reports them.
- `hub/hub_advise.py` (worth having, not required): sources report as each is read, so the phone's list ticks.
- Tests: `media_check.py`, `newproject_check.py`, `chat_check.py` gain cases; a small committed fixture video
  (`hub/tests/screens/clip.mov`, made once with an AVFoundation script, a few KB).

Tests (lab 8888): the poster comes back as a JPEG at each `px`, cached; duration, width and height of the fixture
match; a non-media file gets no poster ("That file isn't an image." as today); `size` in the record equals the file's;
ids are the same on two reads and unchanged for old items after the transcript grows; `progress` shows `plan`,
`done`, then `last` with the outcome after the request ended, also for a create that failed and was put back. The
web's `media_browser_check.py` and `chat_browser_check.py` pass unchanged.

Exit criteria: the above; H1's contract check extended to the new fields, fixtures written again.

Runs beside: H2; I2 to I5.

Risks: `qlmanage` may not make thumbnails from a launchd job without a GUI session; checked under launchd in the lab
(a `launchctl bootstrap gui/<uid>` job with the lab's plist in a throwaway folder). Fallback: no poster, the card
shows the type's icon.

## The app: shared ground for I1 to I6

- **Where it lives** (owner, 19 Dec): its own private repo, `~/projects/context-hub-ios` (GitHub
  `ChristianAlmurr/context-hub-ios`). The hub repo keeps only the contract (`docs/design/ios/api.md`) and the checks
  that write the fixtures; `app_contract_check.py --write ~/projects/context-hub-ios/Fixtures/hub` and
  `app_words_golden.py` write into the app repo, and a fixture change lands there as its own commit naming the hub
  commit it came from (`Fixtures/hub/SOURCE`). `context-hub-ios/project.yml` (xcodegen, as hq-ios), Xcode 27.3 on the mini, iOS 27.0
  deployment target, Swift 6 language mode with strict concurrency, zero warnings (`bin/ci.sh` fails on one, as
  hq-ios's does), no third-party code.
- **Targets**: `ContextHub` (the app), `CHKit` sources compiled into each target (no framework, as HQKit:
  models, the client, the stream, the store, tokens, design tokens, the orb and pixel marks), `CHWidgets` (widgets
  and the Live Activity), `CHNotify` (the Notification Service Extension), `ContextHubTests`, `ContextHubUITests`.
- **Modules inside the app**: `Pairing/`, `Home/`, `Sessions/`, `Chat/` (record, folds, composer, answer tray, media),
  `NewSession/` (setup picture), `Projects/`, `NewProject/`, `Memory/`, `Dreams/`, `Catcher/`, `Orchestrator/`,
  `PullRequests/`, `Brief/`, `Settings/`, `Link/` (reachability and the banner states).
- **The networking layer** (`CHKit/Net/`): `HubClient` (an actor; one `URLSession` with no cookie storage, the bearer
  from the Keychain, the `/api/app/v1` prefix, JSON with lenient decoding, the error table of `api.md` §4.8 as a
  Swift enum, idempotent GETs retried, writes never retried by themselves); `HubStream` (SSE over `bytes(for:)`, the
  seq/base rules, reconnect and fallback of §5); `HubStore` (`@Observable`, applies `full`/`diff`, derives Home's
  bands and the Now bar); `MediaLoader` (thumbnails, the `chmedia://` resource loader for video); `Snapshot` (App
  Group, for widgets).
- **The hub's words.** Headlines, cue words, status sentences and the setup's steps are made in `hub/ui/*.js` today,
  not on the server. The app ports them, and `hub/tests/app_words_golden.py` (I2) runs the page's own functions in
  headless Chrome over the contract fixtures and writes `context-hub-ios/Fixtures/words.json`; a Swift test checks the port gives
  the same strings. A web change to the words then fails the app's test, not the owner's eye.
- **MockHub** (`CHKit/Mock/`): a `URLProtocol` that answers from `context-hub-ios/Fixtures/hub/*.json` and plays scripted SSE
  sequences with timings; it backs every SwiftUI preview, the unit tests and the UI tests, so none of them needs the
  Mac. An end-to-end lane (the simulator through the Serve stand-in on 8894 to a lab hub on 8892) runs pairing, the
  stream and the record; answering real dialogs end to end stays with the hub's `questions_check.py` (real Claude,
  with the owner's yes).
- **CI and shipping**: `context-hub-ios/bin/ci.sh` as hq-ios's (motion lint, the logic that needs no simulator, xcodegen, a clean
  build that fails on a warning, unit tests, UI tests with screenshots, the `xctest-resume` helper hq-ios needs on
  macOS 27.2) and `context-hub-ios/bin/ship-ios.sh` as hq-ios's `bin/ship-ios.sh` (archive, sign with automatic signing and the
  owner's App Store Connect key read where hq-ios reads it, upload to TestFlight, internal group). No agent reads the
  key or the keys file; the script does, on the owner's run. Debug builds allow `http://127.0.0.1` (ATS local
  networking) for the stand-in; Release builds don't.

## I1: foundations, pairing, the link, and TestFlight

Builds: the project and targets, design tokens, the orb (all five states and their Reduce Motion forms), pixel
project marks, `HubClient`, `HubStream`, `HubStore`, `MockHub`, the Keychain and App Group, pairing (address, QR
scan and `contexthub://pair`, the code with every state of spec §4.1, notices permission), the link states of
§4.10 (connected, connecting, unreachable, restarting, removed), the Settings sheet shell, and a first TestFlight
build that registers for push (entitlements proven on a real phone early).

Tests: unit tests for the SSE parser (split lines, `retry`, comments, a `diff` whose base doesn't match), the reconnect
schedule, the error mapping of each row of §4.8, lenient decoding of every fixture, the removal flow (wipe, the 12 s
re-check); UI tests on MockHub for pairing's states and the link banner; the end-to-end lane pairs with the lab hub
through the stand-in (the code read from the `HUB_PAIR_SHOW` stand-in's file).

Exit: `context-hub-ios/bin/ci.sh` green with zero warnings; a TestFlight build installed on the owner's phone pairs with his real
hub (the owner types the code) and shows the live session count; removing it on the Mac turns it to the removed screen.

Runs beside: H1 (until H1's fixtures land, hand-written ones), H2.

Risks: entitlements for time-sensitive notices and push need the App ID configured (automatic signing with
`-allowProvisioningUpdates` creates it); the App Store Connect app record must be made by hand once (see owner
steps). `simctl` can hang on this Mac (seen during this planning): CI runs each simulator step with a timeout.

## I2: Home, Sessions and the chat

Builds: Home (headline, Needs you cards with cues, Working, Finished, What happened, lost-to-a-restart card), the Now
bar, Sessions (bands, segments, swipes, the touch-and-hold menu), the session chat (record rendering, folds and the
live fold, finished and error cards, Handoff and Resume), the composer in its three forms, Stop, the answer tray
(options as given, arming at 450 ms, the `seen` sign, "the question changed"), the answer sheet over Home, Mode and
Model sheets (**Skip permissions in the Mode sheet with the D37 confirm**), Changes, Details, the session menu, and
`app_words_golden.py`.

Tests: unit tests of the tray's arming and of every dialog fixture (single, multi, steps, review, permission, plan,
menu) mapped to the request it sends; the Skip permissions path: the request carries `confirm` only from the alert's
button, and a MockHub 409 `confirm` is shown as a bug; the words golden test; UI tests on MockHub for each spec §4.4
state with screenshots in light and dark, Dynamic Type AX5, Reduce Motion.

Exit: ci green; on the owner's phone against his hub, a question answered from the tray and from Home's sheet, a
permission answered in the session, Stop, and a mode change (Skip permissions refused without the confirm, shown in
the action log with the confirm).

Runs beside: H2, H3, and once I2's `Chat/` is in, I4 and I5.

Risks: the words port is the largest drift surface (mitigated by the golden test); the record can be large for long
sessions (`n=60` and "Show earlier").

## I3: notices, the Live Activity, widgets

Builds: registration (`push/register`, the prefs), the categories and actions, the Notification Service Extension
(`push/notice/<ref>` with the shared token, the dynamic option category), answering from a notice in the background
with `seen`, withdraw handling and the clean-up on open, Settings › Notices and Live Activity (the owner's defaults),
the one Live Activity (local start, push-to-start token, update token), the two Home Screen widgets and the Lock
Screen one from the App Group snapshot.

Tests: unit tests of the payload decoding for every kind, the category chosen per kind (a permission never gets an
answering action, checked over every fixture), the NSE's fallback when the fetch fails or answers `current: false`;
widget and Live Activity previews from fixtures.

Exit: on the owner's phone, from his hub: a question notice, answered from its button with "Show what Claude asks"
on, and only "Answer" with it off; a permission notice offers only "Look"; a notice withdrawn when answered on the
Mac; the Live Activity follows two sessions, shows the waiting session's name and question, and ends when all is quiet; `POST push/test` arrives.

Runs beside: I4, I5.

Risks: the dynamic notification category from the extension is the least certain piece of iOS behaviour here;
fallback: "Answer" opens the answer sheet, which is the spec's own primary action. The NSE needs Tailscale up; on
demand VPN may be slow, so the fetch times out at 5 s and the notice stays plain. Live Activity updates are budgeted
by iOS: the hub's 15 s floor keeps well inside it.

## I4: projects, starting, orchestrating, pull requests

Builds: Projects and a project (top, pulse, About cards, Worktrees, Code map as a list, Artifacts), New project (three
steps, the plan ticking from `projects/progress`, every error, put back, partial), New session as a picture (ask,
reading, the run drawn, why-here, a part changed, Start; Mode offers Skip permissions only in "set it up myself",
never in the suggestion, never preselected, with the D37 confirm), the orchestrator's Chat | Team with role gates,
pull requests (list, page, actions with "The message that will be sent").

Tests: unit tests of the step picture's layout from the advice fixtures, the redraw diff when a part changes, New
project's state machine over the progress fixtures (also `last` after a lost answer); UI tests with screenshots.

Exit: on the owner's phone: a project made with a new folder, a session started from a suggested setup, an
orchestrator plan approved and a role gate answered, a pull request's "Fix checks" message sent.

Runs beside: I3, I5. Needs H3 for `progress.plan` (until then the plan list comes from the fixture).

## I5: memory, dreams, Dream Catcher, the prompt, roles, the rest of Settings

Builds: the Memory tab, a project's lessons and files, a file and its history, editing ORG.md and Steering with the
hub's conflict handling, search, "memory changed while you read"; dreams one change at a time and Apply; the Dream
Catcher with verdicts and "Act on its verdicts" (with the app's confirm); Brief, Playbook and a technique with the
hub's drawings; Templates and Learning; Roles read-only (switches and drafts allowed, text writes refused by the hub);
Settings: New sessions (Mode without Skip permissions as a default, D37), Roles, Dream Catcher, Features, Sync status,
Health (fixes offered as Copy), Access (paired devices, Pair another device, Remove all others, the switch), About and
Update now with the restarting state.

Tests: unit tests of the memory editor's conflict path, the dream review's yes and no counting; UI tests with
screenshots for spec §4.12 to §4.14 and §4.9.

Exit: on the owner's phone: a dream reviewed and applied, a Catcher verdict carried out, Steering edited, the hub
updated from the phone and the app coming back by itself.

Runs beside: I3, I4.

## I6: media, accessibility and polish, then the TestFlight that counts

Builds: thumbnails in the chat with their reserved sizes, the viewer (zoom, swipe, Share), video with the resource
loader, audio, file cards and Quick Look, link cards from the hub, uploads (Photo Library, Take Photo, Choose File,
HEIC to JPEG, the 2.5 MB shrink, the ring), "Show in chat" from the viewer (needs H3's ids), Settings › Privacy (link
previews, media on mobile data); then the accessibility pass (VoiceOver labels of spec §10, AX5, contrast measured on
the opaque fallback, Reduce Motion and Reduce Transparency forms of every motion and glass surface).

Tests: unit tests of the media layout rules (one, two, three or more), the size caps, the resource loader's range
arithmetic; a UI test plays the fixture video from MockHub; an accessibility audit test (`performAccessibilityAudit`)
on every screen.

Exit: ci green; a TestFlight build the owner uses for a day with his real hub; nothing in `sent.jsonl` or the hub log
he didn't expect.

## What runs in parallel

```
H1 ──────────┬── H2 ─────────┐
             ├── H3 ─────┐   │
I1 (mocks) ──┴── I2 ─────┼───┼── I3 ──┐
                         ├── I4 ──────┤── I6
                         └── I5 ──────┘
```

- H1 and I1 at once: I1 needs only `api.md` and fixtures.
- H2 and H3 at once after H1 (they meet only in `server.py`'s route table: H2 merges first).
- I3 needs H2 and a real phone; I4 needs H3's progress for its last step; I6 needs H3's ids and posters.
- I4 and I5 at once after I2 (separate modules; `CHKit` changes go through one owner per phase to avoid clashes).
- Two repos: hub phases commit in this repo (the H1 builder in `~/projects/ctx-ios-hub`, branch `feat/ios-hub`);
  app phases commit in `~/projects/context-hub-ios`. A hub change that alters a pinned field lands first, then its
  fixtures are written into the app repo in a commit naming the hub commit; the app's CI never reaches the Mac's hub.

## Flags: what the design asks that the hub can't do cleanly, and the smallest change

| # | In the design | The problem | Smallest change |
|---|---|---|---|
| F1 | spec §9.1, §4.10 "Not paired for changes (this token is read-only)" | A token is a paired device, so it always has a paired device's rights; that state can't happen | Drop the state from the app; a token is either paired (full rights) or removed |
| F2 | spec §9.1 "the link-preview route insists on a same-origin header" | It refuses only a `Sec-Fetch-Site` that is present and not same-origin; the app sends none | None |
| F3 | spec §9.3 dialog kinds in the notice | A row has `state` and `asking` but not the dialog's kind or sign | `ask: {kind, sign, answerable}` on `needs` rows, from the screen the loop already captured (H2) |
| F4 | spec §5 notices at all | The state loop does nothing when no page watches, so nothing would notice a change | A registered phone counts as a hidden page: the slow lane (H2), with a measured CPU budget |
| F5 | spec §5.1 notice text, §5.2 the Live Activity's question | Owner: no session text through Apple by default. A notice can fetch its text over Tailscale (the NSE); a Live Activity can't fetch at all | Notice text via `push/notice/<ref>` (H2, I3). The Live Activity carries the session's name and the question in its payload, through Apple, which the owner accepted for it (D38), under its own switch, on by default |
| F6 | spec §4.1 QR with address and code | The hub has no QR encoder | `hub/hub_qr.py`, stdlib (H2) |
| F7 | Headline, cues, status sentences, setup steps "in the hub's words" | They are composed in `hub/ui/*.js`, not served | Port to Swift with `app_words_golden.py` as the guard (I2); moving them server-side would touch the web for no browser gain |
| F8 | spec §4.11 New project "resumes from progress" | `POST projects` holds the whole create in one request; a phone that loses the answer can't learn the end | `progress.last` kept 10 minutes, `progress.plan` and `done` (H3) |
| F9 | spec §4.4 "The question changed…" | The refusal is a sentence only | `moved: true` and `gone: true` flags on the existing refusals (H1) |
| F10 | spec §4.15 video, PDF pages, sizes, "Show in chat" | No poster, duration, pages, sizes or item ids | H3 as listed; video plays through a resource loader so `/file` needs no ticket |
| F11 | spec §4.1 the Mac dialog's words | It tells the person to type the code "into the hub's page in that browser" | Words by the requester's kind (H1) |
| F12 | D37 Skip permissions "never the default" | The web lets `default_mode` be Skip permissions, and "last used" can carry it | For the app: the hub refuses that default from the app and needs `confirm` when a start would resolve to it (H1). The web is left as it is (owner, 19 Dec: browsers unchanged) |
| F13 | spec §4.9 Notices "Pull requests (on)", "Quiet between" | Per-phone, not the hub's own notify settings | Kept per device in `<state>/push/devices.json` (H2); the web's own notification settings stay the browser's |

## Owner steps (things only he can do; no agent touches them)

1. Add the `apns` block to `~/.config/agent-hub/config.json`, pointing `key` at the team's existing APNs key file
   (where hq-ios's set-up keeps it), or `sign` at a command that signs with it from the Keychain; `key_id` and `team`
   from the same place. Then `server.py --check`.
2. Create the app record "Context Hub" in App Store Connect for `com.christianalmurr.contexthub` (Apple's API can't
   create an app record), and add the internal TestFlight group.
3. Sign the phone's Tailscale in as the hub's owner (it is, if it already opens the hub in Safari).
4. Note: the same APNs key now serves Almurr HQ and Context Hub; revoking it stops both.

## Decisions taken here (for the record)

- The version is a path prefix; the prefix is an alias, not a fork (`api.md` §1).
- The token is a device of kind `app` in the existing `devices.json`; the bearer and the cookie are disjoint.
- Notice text, when turned on, is fetched by the phone over Tailscale, never put in the APNs payload.
- Uploads stay as the page does them (a file, and its path in the message): no hub change.
- Video plays through a resource loader with the bearer: no signed media URLs.
- Skip permissions on the phone (D37): offered where the web offers it, never suggested, never the default, only
  after the confirm, and the confirm is checked by the hub for app callers. The web's own default stays as it is.
- The app lives in its own private repo, `~/projects/context-hub-ios`; this repo keeps the contract (owner).
- The Live Activity shows session names and questions, through Apple (D38, owner); notices stay "needs you" only by
  default.
