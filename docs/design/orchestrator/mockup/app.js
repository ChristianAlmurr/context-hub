"use strict";
// The screens where things are set (Brief, Templates, Settings › Roles, Features, Health), the mock-up's own pages
// (directions, states, motion), and the shell: sidebar, routes, keys, and what each press does.

const LOCAL = () => ({ edits: {}, struct: 0, gates: {}, modes: {}, tried: false, way: "orch", wayOpen: false, alone: false, teamSeen: true, find: "", read: false, stepEdit: -1, rm: false });
Object.assign(S, LOCAL());
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const words = (n) => n.toLocaleString("en-GB");
const ed = (path, text, cls = "", label = "") => { const now = S.edits[path]; return `<span class="${cls}${now != null ? " dirty" : ""}" data-edit="${path}" contenteditable="plaintext-only" spellcheck="false" role="textbox" aria-label="${esc(label || "Change this text")}">${esc(now != null ? now : text)}</span>`; };

// ── Brief ──
const briefTabs = (on, cls) => `<nav class="br-tabs ${cls}" aria-label="Brief"><a href="#/brief"${on === "write" ? ' aria-current="page"' : ""}>Write</a><a href="#/brief/playbook"${on === "playbook" ? ' aria-current="page"' : ""}>Playbook</a>${F.tpl ? `<a href="#/brief/templates"${on === "templates" ? ' aria-current="page"' : ""} data-key="tabTpl">Templates${S.tpl === "waiting" ? ' <span class="n" style="color:var(--trouble);font:12px var(--mono);margin-inline-start:6px">1</span>' : ""}</a>` : ""}</nav>`;
const phoneTabs = (on) => briefTabs(on, "only-phone").replace('class="br-tabs', 'style="min-height:44px;margin:-8px 0 12px;box-shadow:inset 0 -1px 0 var(--line)" class="br-tabs');
function briefWrite(q) {
  const t = F.tpl && TEMPLATES.find((x) => x.id === q.t);
  return { crumbs: `<span class="tail">Brief</span>`, tabs: briefTabs("write", "only-desk"), top: "", hints: [["⌘↵", "improve it"], ["g t", "templates"]],
    html: `<div class="rv-page" style="max-width:860px">${phoneTabs("write")}<h1 class="rv-line">What do you want done?</h1><p class="br-lead">Say it roughly. Brief asks what it needs, then writes the request Claude works best from.</p>
    ${t ? `<div class="tp-from" style="margin-bottom:12px"><span>From the template <b style="font-weight:500">${t.name}</b>. Fill the blanks, or write over it.</span><span class="sp"></span><a class="rv-link" href="#/brief/templates/${t.id}">Open the template</a><a class="rv-link" href="#/brief">Clear</a></div>` : ""}
    <div class="rv-sheet br-ask">${t ? `<div class="tp-req" style="padding:20px 20px 8px;min-height:104px" role="group" aria-label="The request, with its blanks">${fillReq(t.req, true)}</div>` : `<textarea aria-label="What do you want done?" placeholder="For example: add a notifications page to settings" data-key="briefText">${S.step <= 1 ? "add a notifications page to settings. people should choose what tells them and how" : ""}</textarea>`}
      <div class="br-bar"><button type="button" class="pill" data-act="noop">${pmark("tidepool")}<span>tidepool</span></button><button type="button" class="pill" data-act="noop"><span>Opus 5.5</span></button><button type="button" class="btn primary big" data-act="improve" data-key="improve">Improve it <kbd>⌘↵</kbd></button></div></div>
    <p class="br-note">Brief reads this project’s memory, so it doesn’t ask what it already knows.${t && t.team.length ? ` This template starts with an orchestrator and ${t.team.length} roles; you see the plan first.` : ""}</p>
    ${F.tpl && !t ? `<section class="rv-sec" aria-labelledby="bt-h"><header><h2 id="bt-h">Or start from a template</h2><a class="rv-link" href="#/brief/templates">All templates</a></header>${tplRows(2)}</section>` : ""}</div>` };
}
function briefDoc() {
  // Brief suggests one session far more often than a team. Then "How to start" is one quiet line, and the two-row
  // choice opens only when the person asks for it: with the switch on by default, a brief stays as calm as today.
  const sugOne = V() === "one", choice = !sugOne || S.wayOpen, orch = F.orch && choice && S.way === "orch";
  return { crumbs: `<a href="#/brief">Brief</a><span class="sep">/</span><span class="tail">Add a notifications page to settings</span>`, top: "", back: "#/brief", hints: [["⌘↵", "start"], ["e", "change a part"]],
    html: `<div class="rv-page"><h1 class="rv-line">Add a notifications page to settings</h1><p class="br-said" style="margin-top:8px">Written from what you said and two answers. Change any part in place.</p>
    <div class="br-doc"><div><div class="rv-sheet br-sheet">
      <div class="br-part"><p class="br-label">Goal</p><p contenteditable="plaintext-only" spellcheck="false">A page in Settings where a person chooses what notifies them and how: e-mail, the system notification, the phone.</p></div>
      <div class="br-part lit"><p class="br-label">Context <span class="tag mem">From memory</span></p><p contenteditable="plaintext-only" spellcheck="false">Settings pages in tidepool save by themselves and say “Saved”. There is no Save button anywhere.</p></div>
      <div class="br-part"><p class="br-label">Done means</p><p contenteditable="plaintext-only" spellcheck="false">Every state is designed: empty, loading, one, very many, long names, failed, offline. Tests pass. One pull request.</p></div>
      <div class="br-part"><p class="br-label">Not included</p><p contenteditable="plaintext-only" spellcheck="false">Quiet hours. Changing how notifications are sent.</p></div></div>
      ${F.orch && !choice ? `<p class="quiet-line" style="margin-top:16px">Starts as one session. <button type="button" class="rv-link" data-act="wayOpen" data-key="wayOpen">Use an orchestrator instead</button></p>` : F.orch ? `<section class="rv-sec" aria-labelledby="bw-h"><header><h2 id="bw-h">How to start</h2></header><div role="radiogroup" aria-labelledby="bw-h">
        <button type="button" class="rv-row br-way" role="radio" aria-checked="${orch}" data-act="way" data-a="orch" data-key="wayOrch"><input type="radio" tabindex="-1" aria-hidden="true"${orch ? " checked" : ""}><span><strong>With an orchestrator</strong>${sugOne ? "" : ' <span class="tag">Suggested</span>'}<small>${sugOne ? "" : "This is three parts that can each be judged alone: a design, a build, a review. "}It plans a small team and shows you the plan before anyone starts.</small></span></button>
        <button type="button" class="rv-row br-way" role="radio" aria-checked="${!orch}" data-act="way" data-a="one" data-key="wayOne"><input type="radio" tabindex="-1" aria-hidden="true"${orch ? "" : " checked"}><span><strong>One session</strong><small>Claude works alone, as today. Right for one small change.</small></span></button></div></section>` : ""}
      <div class="br-foot"><span class="used">Used 2 lessons from tidepool’s memory</span><button type="button" class="btn" data-act="noop">Copy</button><button type="button" class="btn primary big" data-act="start" data-key="start">${orch ? "Start with an orchestrator" : "Start"} <kbd>⌘↵</kbd></button></div></div>
    <aside class="br-side"><div class="rv-sheet br-why">${orch ? `<p class="br-k">Why an orchestrator</p><h2>Three parts, each judged alone</h2><p>A design you approve before code is written costs less than code you send back.</p><p>A Reviewer that never saw the builder’s reasoning finds what the builder excused.</p><p class="or-note">You see the plan first. Nothing starts until you approve it, and one session is always a choice.</p>` : `<p class="br-k">Why this wording</p><h2>It says what done means</h2><p>Claude stops when the list is true, not when it runs out of ideas.</p><p class="or-note">The line from memory keeps it from adding a Save button.</p>`}</div></aside></div></div>` };
}
function tplRows(limit) {
  const v = V(); let a = TEMPLATES.filter((t) => !t.fresh || S.tpl === "yes");
  if (v === "empty" || v === "consent") a = [];
  if (limit) a = a.slice(0, limit);
  return a.map((t) => `<div class="rv-row tp-item" data-nav><div><a class="t" href="#/brief/templates/${t.id}" data-key="tpl-${t.id}"><span>${t.name}</span>${t.fresh ? '<span class="tag">New</span>' : ""}</a><p class="w">${t.when}</p><p class="m">${t.project ? `${pmark(t.project)}<span>${t.project}</span>` : `<span>Every project</span>`}<i class="hm-dot" aria-hidden="true"></i><span>${t.used ? `Used ${t.used} times, last ${t.last}` : "Not used yet"}</span>${t.team.length ? `<i class="hm-dot" aria-hidden="true"></i>${t.team.map((r) => rmark(r)).join("")}` : ""}</p></div><a class="btn" href="#/brief?t=${t.id}">Use it</a></div>`).join("");
}
function templates() {
  const v = V(), n = TEMPLATES.filter((t) => !t.fresh || S.tpl === "yes").length, none = v === "empty" || v === "consent";
  const find = v === "finding" || S.find === "finding" ? `<p class="or-note" role="status" style="display:flex;gap:8px;align-items:center">${orb("working", 14)}Reading what you asked since 10 Dec. Usually a minute or two; you can leave this page.</p>`
    : v === "few" || S.find === "few" ? `<p class="or-note" role="status"><b>It hasn’t seen enough yet.</b> Two requests looked alike. A pattern needs three sessions on two different days.</p>`
    : v === "failed" ? `<div class="fail-line" role="alert"><span>It stopped before it finished: Claude couldn’t be started. Nothing was changed.</span><button type="button" class="btn" data-act="find">Try again</button></div>`
    : none ? "" : `<p class="or-note">Last looked 17 Dec: 41 requests read, 1 pattern found.</p>`;
  return { crumbs: `<span class="tail">Brief</span>`, tabs: briefTabs("templates", "only-desk"), top: "", hints: [["j k", "move"], ["↵", "use it"], ["f", "find patterns"]],
    html: `<div class="rv-page">${phoneTabs("templates")}<h1 class="rv-line">${S.tpl === "waiting" ? "1 template is proposed" : "Templates"}</h1><p class="br-lead" style="max-width:64ch">A request you make often, kept with its blanks. Picking one opens it in Brief. Nothing starts by itself.</p>
    <div class="rv-two"><div>
      ${S.said ? `<p class="or-said m-answered" role="status" style="margin-bottom:16px">${ic("check")}<span>${S.said}</span></p>` : ""}
      ${S.tpl === "waiting" ? `<section class="rv-sheet lp-sheet" data-need="tpl" aria-label="A proposal for a template" style="margin-bottom:24px"><p class="or-kicker">${orb("needs", 14)}Template proposal<i class="hm-dot" aria-hidden="true"></i>${pmark("tidepool")}tidepool</p>${tplBody()}</section>` : ""}
      ${none ? `<div class="empty"><b>No templates yet</b>${v === "consent" ? "Tick the projects it may read, then press Find patterns. Or keep any brief as a template from its page." : "Press Find patterns and it looks for a request you made three times, then proposes a template in your own words. You can also keep any brief as one."}<br><a class="btn" href="#/brief">Write a brief</a></div>`
      : `<section class="rv-sec" style="margin-top:0" aria-labelledby="tp-h"><header><h2 id="tp-h">Yours</h2><span class="n">${n}</span></header>${tplRows()}</section>`}
    </div><aside><div class="tp-find"><h2>Find patterns</h2><p class="or-note">It reads only what you typed, in the projects you tick, on this Mac. It proposes; you decide.</p>
      <div class="tp-may" role="group" aria-label="Projects it may read">${PROJECTS.map((p, i) => `<label><input type="checkbox"${!none && i < 2 ? " checked" : ""}>${pmark(p.name)}<span>${p.name}</span></label>`).join("")}</div>
      ${v === "consent" ? `<p class="or-note"><b>None is ticked.</b> It reads nothing until you tick one.</p>` : ""}
      <div><button type="button" class="btn" data-act="find" data-key="find"${v === "finding" || S.find === "finding" ? ' aria-busy="true"' : ""}>Find patterns <kbd>f</kbd></button></div>${find}
      <p class="or-note">Looking every week is a switch in <a class="rv-link" href="#/settings/features">Settings › Features</a>. It is ${F.weekly ? "on" : "off"}.</p></div></aside></div></div>` };
}
function templatePage(id) {
  const t = TEMPLATES.find((x) => x.id === id) || TEMPLATES[0];
  return { crumbs: `<a href="#/brief/templates">Templates</a><span class="sep">/</span><span class="tail">${t.name}</span>`, tabs: "", top: "", back: "#/brief/templates", hints: [["↵", "use it"], ["e", "change it"]],
    html: `<div class="rv-page"><h1 class="rv-line">${ed(`tpl.${t.id}.name`, t.name, "", "The template’s name")}</h1><p class="br-lead" style="margin-bottom:20px">${ed(`tpl.${t.id}.when`, t.when, "", "When to use it")}</p>
    <div class="rv-two"><div><div class="rv-sheet br-sheet">
      <div class="br-part"><p class="br-label">The request</p><p class="tp-req">${fillReq(t.req)}</p></div>
      <div class="br-part"><p class="br-label">Starts</p><p>${t.team.length ? `With an orchestrator, which is asked to plan ${t.team.map((r) => `${rmark(r)} ${role(r).name}`).join(", ")}. You still see the plan first.` : "As one session."}</p></div>
      <div class="br-part"><p class="br-label">Done means</p><p>${ed(`tpl.${t.id}.done`, t.done, "", "Done means")}</p></div>
      <div class="hm-acts" style="margin-top:16px"><a class="btn primary big" href="#/brief?t=${t.id}" data-key="useTpl">Use it <kbd>↵</kbd></a><button type="button" class="btn big" data-act="noop">Duplicate</button><button type="button" class="btn quiet big" data-act="tplDelete">Delete</button></div></div>
      ${t.fresh ? `<section class="rv-sec" aria-labelledby="tq-h"><header><h2 id="tq-h">Where it came from</h2></header><p class="or-note" style="margin-bottom:4px">Your own words, three times. The blanks are what differed.</p>${TPL_QUOTES.map((q) => `<div class="tp-quote">${pmark(q.project)}<q>${esc(q.q)}</q><time>${q.when}</time></div>`).join("")}</section>` : ""}
    </div><aside><dl class="ro-facts"><div><dt>Belongs to</dt><dd>${t.project ? `${pmark(t.project)} ${t.project}<small><button type="button" class="rv-link" data-act="noop">Offer it in every project</button></small>` : `Every project<small>The pattern was seen in ${t.shared}.</small>`}</dd></div>
      <div><dt>Used</dt><dd>${t.used ? `${t.used} times, last ${t.last}` : "Not yet"}</dd></div><div><dt>Kept</dt><dd>${t.fresh ? "17 Dec, from a proposal" : "2 Dec, from a brief"}<small>Changes save by themselves. <button type="button" class="rv-link" data-act="noop">See earlier versions</button></small></dd></div></dl></aside></div></div>` };
}

// ── Settings ──
const SET = [["You", [["appearance", "Appearance"], ["notifications", "Notifications & sound"], ["keyboard", "Keyboard"]]], ["Sessions", [["sessions", "New sessions"], ["roles", "Roles"], ["terminal", "Terminal"], ["sidebar", "Sidebar & navigation"], ["catcher", "Dream Catcher"], ["features", "Features"]]], ["System", [["sync", "Sync"], ["health", "Health"], ["access", "Access"], ["about", "About"]]]];
function settings(sec, rest, q) {
  const hv = sec === "health" ? V() : "", bad = !!(HEALTH[hv] && !HEALTH[hv][0]);
  const nav = `<nav class="set-nav" aria-label="Settings">${SET.map(([g, items]) => `<div class="set-group"><div class="set-group-t">${g}</div>${items.filter(([id]) => id !== "roles" || F.orch).map(([id, t]) => `<a href="#/settings/${id}" class="${id === sec ? "on" : ""}"${id === sec ? ' aria-current="page"' : ""}><span>${t}</span>${id === "roles" && F.learn && S.prop === "waiting" ? '<span class="n" style="color:var(--trouble);font:12px var(--mono)" aria-label=", 1 proposal">1</span>' : ""}${id === "health" && bad ? '<span class="n" style="color:var(--trouble);font:12px var(--mono)" aria-label=", 1 problem">1</span>' : ""}</a>`).join("")}</div>`).join("")}</nav>`;
  let body, sheet = "", wide = false, title = (SET.flatMap((g) => g[1]).find(([id]) => id === sec) || [0, "Settings"])[1], back = "#/settings", crumbs = `<a href="#/settings">Settings</a><span class="sep">/</span><span class="tail">${title}</span>`, hints = [["g ,", "settings"]];
  if (sec === "roles" && F.orch) { const r = rest[0] && role(rest[0]) ? rolePage(rest[0], rest[1]) : rolesList(); body = r.html; sheet = r.sheet || ""; wide = true; if (r.crumbs) { crumbs = r.crumbs; back = "#/settings/roles"; } hints = r.hints; }
  else if (sec === "features") body = features();
  else if (sec === "health") body = health(hv);
  else body = `<h1 class="set-title">${title}</h1><p class="set-lead">As it is today. This design doesn’t change it.</p>`;
  return { crumbs, top: "", back: sec ? back : "", hints, sheet, html: `<div class="set-page${sec ? " in" : ""}">${nav}<div class="set-body${wide ? " wide" : ""}">${body}</div></div>` };
}
function features() {
  const sw = (k, name, desc, extra = "", sub = false) => `<div class="set-row"${sub ? ' style="padding-inline-start:24px"' : ""}><div><div class="set-name" id="f-${k}">${name}${extra}</div><div class="set-desc">${desc}</div></div><button type="button" class="switch" role="switch" aria-checked="${F[k]}" aria-labelledby="f-${k}" data-act="feat" data-a="${k}" data-key="f-${k}"></button></div>`;
  const today = (name, desc) => `<div class="set-row"><div><div class="set-name">${name}</div><div class="set-desc">${desc}</div></div><button type="button" class="switch" role="switch" aria-checked="true" aria-label="${name}" data-act="noop"></button></div>`;
  return `<h1 class="set-title">Features</h1><p class="set-lead">Each one can be switched off. Off means no trace: nothing in the sidebar, on Home or in a session, and no work behind the scenes.</p>
    <p class="set-sub">Working with a team</p>
    ${sw("orch", "Orchestrator and roles", "A session can plan a small team of roles and show you the plan first. Off: sessions start as today, and Settings › Roles is hidden. Your roles are kept.", ' <span class="tag">Trial</span>')}
    ${F.orch ? sw("small", "Small plans start by themselves", "A plan with one role besides a Reviewer, working only in the session’s folder, starts without asking. Larger plans always ask.", "", true) : ""}
    ${sw("prs", "Pull requests", "Follows the pull requests your sessions open: checks, comments, and what waits for you. Asks GitHub only about open ones. Off: nothing is asked, and what was followed is kept.")}
    ${F.orch ? sw("learn", "Roles learn", "Dreams look at how each role’s work ended and may propose a change to it. Nothing changes without your yes. Off: no proposals, and no “How it is doing” on a role.") : ""}
    ${sw("tpl", "Templates", "Keep a request you make often, with its blanks. Off: no Templates tab in Brief, and no offers.")}
    ${F.tpl ? sw("weekly", "Look for patterns every week", "Reads what you typed in the projects you allowed, on this Mac, and proposes at most a few templates.", "", true) : ""}
    <p class="set-sub">As today</p>
    ${today("Side panel", "Overview, Changes and Files beside a session.")}${today("Subagents under their session", "The helpers a session started, in the sidebar.")}${today("Jump numbers", "The keys that go somewhere by number show that number.")}
    <p class="set-said" style="margin-top:12px" role="status" id="feat-said"></p>`;
}
// Phase 0's row. The hub only reads files for it; where a project lacks the settings the fix is a command the person
// runs, shown as Health's existing Fix line. The hub never changes a project's settings itself.
const HEALTH = {
  ok: [true, "They reach memory and start from your commit. Proven with Claude Code 2.1.346."],
  bad: [false, "In tidepool, helpers started outside the hub can’t reach memory and start from the default branch, not your commit. Hub sessions are fine.", ["Fix:", "sh ~/agent-memory-kit/sync-kit.sh tidepool"]],
  several: [false, "In 3 projects, helpers started outside the hub can’t reach memory: tidepool, atlas-notes, ferry-times. Hub sessions are fine.", ["Fix:", "sh ~/agent-memory-kit/sync-kit.sh tidepool atlas-notes ferry-times"]],
  tree: [false, "2 worktrees of tidepool have no link to memory.", ["Fix:", "sh ~/agent-memory-kit/sync-kit.sh tidepool"]],
  note: [true, "They reach memory and start from your commit. atlas-notes chose otherwise: outside the hub, its helpers start from the default branch."],
  newer: [true, "The settings are in place. Proven with Claude Code 2.1.346; this Mac now has 2.1.350.", ["To prove it again:", "python3 ~/agent-memory-kit/tests/test-worktrees.py"]],
  hand: [false, "tidepool’s .claude/settings.json isn’t valid JSON, so the sync skips it. Put it right by hand."],
  unknown: [false, "Couldn’t check: the kit didn’t answer in time.", ["Fix:", "python3 ~/agent-memory-kit/scripts/worktree_context.py check"]],
};
function health(v) {
  const ok = (b, t) => `<div class="health-row">${ic("check")}<div><b>${b}</b><span>${t}</span></div></div>`;
  const [fine, text, fix] = HEALTH[v] || HEALTH.ok;
  return `<h1 class="set-title">Health</h1><p class="set-lead">What’s wrong with the config, and whether the parts the hub needs are in place.</p>
    <p class="set-sub">Parts</p>${ok("tmux", "Found, 3.5a")}${ok("Claude Code", v === "newer" ? "Found, 2.1.350" : "Found, 2.1.346")}${ok("git", "Found, 2.50")}${!F.prs ? "" : v === "gh" ? `<div class="health-row"><span></span><div><b>GitHub command line</b><span>Not found. Needed only to follow pull requests, and none is followed.</span></div></div>` : ok("GitHub command line", "Signed in. Needed for pull requests only.")}
    <div class="health-row${fine ? "" : " bad"}">${ic(fine ? "check" : "x")}<div><b>Helpers in worktrees</b><span>${text}</span>${fix ? `<div class="health-fix"><span class="faint">${fix[0]}</span><code>${pathw(fix[1])}</code><button type="button" class="rv-link" data-act="copyFix">Copy</button></div>` : ""}</div></div>
    <div style="margin-top:16px"><button type="button" class="btn" data-act="noop">Check again</button> <span class="set-said">Checked 14:02</span></div>`;
}

// ── Settings › Roles ──
// Room: the role's own compiled text (instructions, steps, proof; no skills) in characters, against its limit.
const ROOM = 8000, roomOf = (ro, v) => Math.round((v === "full" ? 96 : ro.size) * ROOM / 100);
const gateOf = (ro, i) => S.gates[`${ro.id}.${i}`] || ro.steps[i].gate;
const rolePix = (ro) => ro.steps.map((s, i) => "t" + (gateOf(ro, i) === "wait" ? "!" : "")).join("");
const learned = () => F.learn && (S.prop === "yes" || S.prop === "project");
function rolesList() {
  const v = V();
  let list = ROLES.map((r) => ({ ...r }));
  if (v === "many") list = list.concat(Array.from({ length: 14 }, (_, i) => ({ ...ROLES[i % 4], id: ROLES[i % 4].id, name: ["Migration writer for the ledger’s older database versions", "Release notes", "Docs", "Accessibility checker", "Copy editor", "Data analyst", "Performance tester"][i % 7], draft: false, when: ROLES[i % 4].when })));
  const row = (r) => { const waits = r.steps.filter((s, i) => gateOf(r, i) === "wait").length, ver = r.version + (r.id === "designer" && learned() ? 1 : 0);
    return `<a class="rv-row ro-item" href="#/settings/roles/${r.id}" data-nav data-key="role-${r.id}">${rmark(r.id)}<span style="min-width:0"><span class="t"><span>${esc(r.name)}</span>${r.draft ? '<span class="tag">Draft</span>' : ""}${r.missing ? '<span class="tag warn">1 skill missing</span>' : ""}${r.id === "designer" && F.learn && S.prop === "waiting" ? '<span class="tag warn">1 proposal</span>' : ""}</span><span class="w">${esc(r.when)}</span></span><span class="m"><span>${pix(rolePix(r), `${r.steps.length} steps, waits for you ${waits ? (waits === 1 ? "once" : waits + " times") : "nowhere"}`)}</span><span>${r.steps.length} steps · version ${ver}</span></span></a>`; };
  const body = v === "loading" ? `<div aria-busy="true"><span class="skel" style="--w:64%"></span><span class="skel" style="--w:52%"></span><span class="skel" style="--w:58%"></span><span class="sr-only">Loading the roles</span></div>`
    : v === "empty" ? `<div class="empty"><b>No roles yet</b>A role is a way of working an orchestrator can hand a part of the job to. Start from the four drafts and change them until they work the way you do.<br><button type="button" class="btn primary" data-act="noop">Add the four starter roles</button> <button type="button" class="btn" data-act="noop">Write one from nothing</button></div>`
    : `${v === "failed" ? `<div class="fail-line" role="alert" style="margin-bottom:12px"><span>The Researcher couldn’t be read: its file isn’t valid (<code>${pathw("roles/researcher/role.json")}</code>, line 14). The others are fine. Its last good version is in its history.</span><button type="button" class="btn" data-act="noop">Go back to version 1</button></div>` : ""}
      <div class="ro-list">${list.filter((r) => !(v === "failed" && r.id === "researcher")).map(row).join("")}</div>
      <section class="rv-sec" aria-labelledby="rl-a"><header><h2 id="rl-a">Agents Claude Code already has</h2><span class="n">${AGENT_FILES.length}</span></header><p class="or-note" style="margin-bottom:4px">Files in <code>.claude/agents</code>. An orchestrator can use them as they are. They have no steps here until you make one a role.</p>
      ${AGENT_FILES.map((a) => `<div class="rv-row ro-item plain">${rmark("plain")}<span style="min-width:0"><span class="t"><span class="mono" style="font-size:13px">${a.name}</span></span><span class="w">${a.when}</span></span><span class="m"><span>${a.from}</span><button type="button" class="rv-link" data-act="noop">Make it a role</button></span></div>`).join("")}</section>`;
  return { hints: [["j k", "move"], ["↵", "open"], ["n", "new role"]], html: `<div style="display:flex;align-items:center;gap:12px"><h1 class="set-title" style="flex:1">Roles</h1><button type="button" class="btn" data-act="noop">New role</button></div>
    <p class="set-lead">A role is a way of working: its steps, where it waits for you, and the skills it brings. An orchestrator picks from these. The four here are drafts. Change them until they work the way you do.</p>${body}` };
}
function rolePage(id, part) {
  const ro = role(id), v = V(), L = id === "designer" && learned(), ver = ro.version + (L ? 1 : 0);
  if (v === "dirty" && !S.struct && !Object.keys(S.edits).length) { S.edits[`${id}.s0.do`] = "Read the brief and the pages it touches. Say back in two lines what is wanted, for whom, and what would make it wrong."; S.gates[`${id}.4`] = "wait"; S.struct = 2; }
  if (v === "pick") { S.sheet = "skills"; if (ro.skills.some((x) => x.id === S.pickSkill)) S.pickSkill = "plain-words"; } if (v === "try") S.sheet = "try";
  const waits = ro.steps.map((s, i) => gateOf(ro, i) === "wait" ? s.name : "").filter(Boolean), withSkill = ro.steps.filter((s) => s.skill).length;
  const num = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven"];
  const sum = `${num[ro.steps.length]} steps. ${waits.length ? `It waits for you ${waits.length === 1 ? "once" : "twice"}, after “${waits.join("” and “")}”.` : "It never stops to ask: it reports at the end."}${L ? " It checks a list after “Design every state”." : ""} ${withSkill ? `${num[withSkill]} step${withSkill > 1 ? "s bring their" : " brings its"} own skill.` : ""}`;
  const propose = id === "designer" && F.learn && (S.prop === "waiting" || v === "full");
  const line = ro.steps.map((s, i) => {
    const g = gateOf(ro, i), sk = ro.skills.find((k) => k.id === s.skill), open = S.stepEdit === i;
    const gate = g === "wait" ? `<li class="ro-gate wait"><span class="ro-cut" aria-hidden="true"></span><div><p class="ro-gate-t">Waits for you</p><p class="ro-gate-d">${esc(s.gateNote || "It stops here with what it produced. Your answer goes back to the same " + ro.name + ".")}</p></div><span></span></li>`
      : L && i === 3 ? `<li class="ro-gate check${FX === "settle" ? " m-settle" : ""}" id="lesson"><span class="ro-cut" aria-hidden="true"></span><div><p class="ro-gate-t">Checks the list <span class="tag">New in version 4</span></p><p class="ro-gate-d">It can’t finish the step until each one is designed.</p><ul class="ro-checks">${["Empty", "Loading", "One item", "Very many", "Long names", "Failed", "Offline"].map((c) => `<li class="tag">${c}</li>`).join("")}</ul></div><span></span></li>`
      : g === "check" ? `<li class="ro-gate check"><span class="ro-cut" aria-hidden="true"></span><div><p class="ro-gate-t">Checks the list</p><p class="ro-gate-d">It can’t finish the step until each line of its list is true.</p></div><span></span></li>` : "";
    return `<li class="ro-step" data-i="${i}"><span class="ro-num" aria-hidden="true">${i + 1}</span><div><p class="ro-name"><span class="sr-only">Step ${i + 1}: </span>${ed(`${id}.s${i}.name`, s.name, "", `Step ${i + 1}, its name`)}</p><p class="ro-do">${ed(`${id}.s${i}.do`, s.doIt, "", `Step ${i + 1}, what to do`)}</p>
      <p class="ro-makes"><span><b>Produces</b>${ed(`${id}.s${i}.makes`, s.makes, "", `Step ${i + 1}, what it produces`)}</span>${s.skill ? `<a class="tag mono${sk && sk.missing ? " warn" : ""}" href="#/settings/roles/${id}/skills" title="${sk && sk.missing ? "Not installed on this Mac" : "A skill opened at this step"}">${sk && sk.missing ? "missing: " : ""}${s.skill}</a>` : ""}</p>
      ${open ? `<div class="or-edit" style="grid-column:auto"><label id="se-g">After this step</label><div class="seg" role="radiogroup" aria-labelledby="se-g">${[["go", "Carry on"], ["check", "Check the list"], ["wait", "Wait for me"]].map(([k, t]) => `<button type="button" role="radio" aria-checked="${g === k}" data-act="stepGate" data-i="${i}" data-a="${k}" data-key="sg-${k}">${t}</button>`).join("")}</div>
        <label for="se-s">Skill at this step</label><select class="inp" id="se-s" data-change="struct"><option>None</option>${ro.skills.map((k) => `<option${k.id === s.skill ? " selected" : ""}>${k.id}</option>`).join("")}</select>
        <div class="or-edit-acts"><button type="button" class="btn" data-act="struct" data-a="A step was added below “${esc(s.name)}”">Add a step below</button><button type="button" class="btn" data-act="struct" data-a="“${esc(s.name)}” will be removed">Remove step</button><button type="button" class="btn primary" data-act="stepEdit" data-i="${i}">Done</button></div></div>` : ""}</div>
      <button type="button" class="or-grip" data-act="stepEdit" data-i="${i}" data-key="sgrip${i}" aria-expanded="${open}" aria-label="Step ${i + 1}, ${esc(s.name)}. Enter changes what happens after it, Space lifts it to move">${ic(phone() ? "dots" : "grip")}</button></li>${gate}`;
  }).join("");
  const n = Object.keys(S.edits).filter((k) => k.startsWith(id + ".")).length + S.struct;
  const total = ro.skills.filter((k) => (S.modes[k.id] || k.mode) === "always").reduce((a, k) => a + ((SKILLS.find((x) => x.id === k.id) || {}).words || 0), 0), always = ro.skills.filter((k) => (S.modes[k.id] || k.mode) === "always").length;
  const skills = ro.skills.length ? ro.skills.map((k) => { const sk = SKILLS.find((x) => x.id === k.id), mode = S.modes[k.id] || k.mode, st = k.step != null ? k.step : 0;
    return `<div class="ro-skill${k.missing ? " missing" : ""}"><div><p class="nm"><span>${k.id}</span>${k.missing ? '<span class="tag warn">Not installed</span>' : `<span class="tag">${sk.from}${sk.plugin ? ": " + sk.plugin : ""}</span>`}</p><p class="ds">${k.missing ? "Named by the step “" + ro.steps[st].name + "”, but not on this Mac. The role would start without it and say nothing." : sk.what}</p></div>
      ${k.missing ? `<span></span>` : `<div class="seg" role="radiogroup" aria-label="How the ${ro.name} gets ${k.id}">${[["always", "Always"], ["may", "May use"], ["step", mode === "step" ? `At step ${st + 1}` : "At a step"]].map(([m, t]) => `<button type="button" role="radio" aria-checked="${mode === m}" data-act="skillMode" data-s="${k.id}" data-a="${m}" data-key="sm-${k.id}-${m}">${t}</button>`).join("")}</div>`}
      <button type="button" class="icon" data-act="struct" data-a="${k.id} will be removed" aria-label="Remove ${k.id} from the ${ro.name}">${ic("close")}</button>
      <p class="cost">${k.missing ? `<button type="button" class="rv-link" data-act="skillPick">Choose another skill</button> · <button type="button" class="rv-link" data-act="struct" data-a="The step no longer names source-check">Take it out of the step</button>` : mode === "always" ? `Read whole at every start: about ${words(sk.words)} words, in every session that uses this role, whether it needs them or not.` : mode === "may" ? "Only its one line is read at the start. The role opens the rest if it needs it." : `Opened at step ${st + 1}, “${ro.steps[st].name}”. Nothing is read before that.`}</p></div>`; }).join("")
    : `<p class="empty">No skills. The ${ro.name} works from its steps alone.</p>`;
  const receives = [["Who it is", `Its name, when to use it, what it cares about`, 96, `You are the ${ro.name} on a small team. An orchestrator gave you one part of a job.\n\nWhat you care about: ${ro.cares}`],
    ["Its steps", `${ro.steps.length} steps${waits.length ? ", " + waits.length + " where it waits" : ""}`, 240, ro.steps.map((s, i) => `${i + 1}. ${s.name}. ${s.doIt}\n   Produce: ${s.makes}${gateOf(ro, i) === "wait" ? "\n   Then stop and wait for the person." : ""}`).join("\n")],
    ["Skills", always ? `${always} read whole, ${ro.skills.length - always} by name` : ro.skills.length ? `${ro.skills.length} by name only` : "None", total - 620 + 40, ro.skills.map((k) => `${k.id}: ${(S.modes[k.id] || k.mode) === "always" ? "the whole skill, read now" : "one line; open it when you need it"}`).join("\n") || "(none)"],
    ["Done means", `${ro.done.length} lines it must be able to show`, 48, ro.done.map((d) => "- " + d).join("\n")],
    ["From the hub", "Its run, its scratchpad, how to record a step", 150, "Your run and scratchpad names, and the command that records a finished step with what it produced.\nThe project’s memory index and rules, as every helper gets."],
    ["The task", "Written by the orchestrator when it starts the role", 0, "Not part of the role. The orchestrator writes it at launch: the brief, word for word, as a file, and this role’s row of the approved plan.\n\nLast time, in tidepool:\n  “Design the notifications page in two directions, then every state of the one that is picked. Brief: brief.md.”"]];
  const cases = id === "researcher" ? [] : CASES;
  const help = !L ? "" : S.age >= 8 ? (v === "back" ? `<div class="lp-help"><b style="color:var(--trouble)">It came back twice in 8 runs</b><span class="lp-runs" role="img" aria-label="8 runs since: 6 without it, 2 where it came back">${"oobooboo".split("").map((c) => `<i class="${c === "o" ? "ok" : "back"}"></i>`).join("")}</span></div><p class="from">The change didn’t stop it. The next dream looks at this again. <button type="button" class="rv-link" data-act="verBack" data-a="3">Go back to version 3</button></p>`
      : `<div class="lp-help"><b>It hasn’t come back in 8 runs</b><span class="lp-runs" role="img" aria-label="8 runs since, none with a missing state">${"<i class=\"ok\"></i>".repeat(8)}</span></div><p class="from">8 runs is few. It reads as cases, not as a rate. <button type="button" class="rv-link" data-act="verBack" data-a="3">Go back to version 3</button></p>`)
      : `<div class="lp-help"><b>Too early to say</b><span>No run has used version 4 yet.</span></div>`;
  const vers = (L ? [[4, "A check after “Design every state”", "A dream proposed it and you said yes · 17 Dec", ROLE_CHANGE, true]] : []).concat(id === "designer" ? [[3, "It hands over the file, never a summary", "You · 12 Dec", "", !L], [2, "The skill access-check, at step 5", "You · 8 Dec", ""], [1, "Starter role", "Came with the hub · 1 Dec", ""]] : ro.version === 2 ? [[2, "It waits after “Plan” only when the plan is large", "You · 10 Dec", "", true], [1, "Starter role", "Came with the hub · 1 Dec", ""]] : [[1, "Starter role", "Came with the hub · 1 Dec", "", true]]);
  const html = `<div class="ro-head">${rmark(id)}<h1 class="set-title">${ed(`${id}.name`, ro.name, "", "The role’s name")}${ro.draft ? '<span class="tag">Draft</span>' : ""}<span class="mono" style="color:var(--faint)">Version ${ver}</span></h1>
      <div class="acts"><button type="button" class="btn" data-act="tryRole" data-key="tryRole">Try it <kbd>t</kbd></button><button type="button" class="icon" aria-label="More: duplicate, turn off, delete" data-act="noop">${ic("dots")}</button></div>
      <p class="ro-when"><b>Use when</b>${ed(`${id}.when`, ro.when, "", "When an orchestrator should use this role")}</p></div>
    ${ro.missing ? `<div class="or-warn" role="alert" style="margin-top:16px">${ic("warn")}<span>Step 2 names the skill <code>source-check</code>, which isn’t installed on this Mac. The role would start without it and say nothing. <a class="rv-link" href="#/settings/roles/${id}/skills">Choose another, or take it out</a></span></div>` : ""}
    ${v === "project" ? `<div class="fail-line calm" style="margin-top:16px"><span>${pmark("tidepool")} In tidepool this role differs in one place. Everywhere else it is as shown here.</span><button type="button" class="btn" data-act="noop">Use this one in tidepool too</button></div><div class="dr-diff" style="margin-top:2px"><div class="dr-row del"><span class="dr-sign" aria-label="Everywhere">−</span><span class="dr-words">Test: run the tests it touched and the ones the brief names.</span></div><div class="dr-row add"><span class="dr-sign" aria-label="In tidepool">+</span><span class="dr-words">Test: run the tests it touched and the ones the brief names, <ins>then the slow end-to-end set</ins>.</span></div></div>` : ""}
    ${propose ? `<section class="rv-sheet lp-sheet" data-need="prop" aria-label="A proposal for this role" style="margin-top:16px"><p class="or-kicker">${orb("needs", 14)}Proposal<i class="hm-dot" aria-hidden="true"></i>from the dream in ${pmark("tidepool")}tidepool</p>${propBody(v === "full" ? "full" : "role")}</section>` : ""}
    <p class="ro-sum">${sum}</p>
    <nav class="ro-jump" aria-label="On this page"><a class="rv-link" href="#/settings/roles/${id}/skills">Skills <span class="mono">${ro.skills.length}</span></a><a class="rv-link" href="#/settings/roles/${id}/receives">What it receives</a>${F.learn ? `<a class="rv-link" href="#/settings/roles/${id}/doing">How it is doing</a>` : ""}<a class="rv-link" href="#/settings/roles/${id}/history">History <span class="mono">${vers.length}</span></a></nav>
    <div class="ro-two"><div><p class="ro-cares"><b>What it cares about</b>${ed(`${id}.cares`, ro.cares, "", "What it cares about")}</p>
      <ol class="ro-line" aria-label="The ${ro.name}’s steps, in order">${line}<li class="ro-end"><span class="ro-num" aria-hidden="true">${ic("check")}</span><div><p class="ro-name">Done means</p><ul>${ro.done.map((d, i) => `<li>${ed(`${id}.d${i}`, d, "", "Done means, line " + (i + 1))}</li>`).join("")}</ul></div><span></span></li></ol></div>
      <dl class="ro-facts"><div><dt><label for="rf-m">Model</label></dt><dd><select class="inp" id="rf-m" data-change="struct">${["Default: the session’s", "Opus 5.5", "Fable 5.2", "Haiku 5"].map((m) => `<option${m.startsWith(ro.model) ? " selected" : ""}>${m}</option>`).join("")}</select></dd></div>
        <div><dt><label for="rf-e">Effort</label></dt><dd><select class="inp" id="rf-e" data-change="struct">${["Default", "Low", "Medium", "High"].map((m) => `<option${m === ro.effort ? " selected" : ""}>${m}</option>`).join("")}</select></dd></div>
        <div><dt>Tools</dt><dd>${ro.tools}<small><button type="button" class="rv-link" data-act="noop">Change</button></small></dd></div>
        <div><dt>Room</dt><dd><span class="mono">${words(roomOf(ro, v))}</span> of <span class="mono">${words(ROOM)}</span> characters<span class="meter" style="--v:${Math.round(roomOf(ro, v) / ROOM * 100)}%" aria-hidden="true"></span><small>Its instructions, steps and proof. Skills aren’t counted here. ${v === "full" ? "It is nearly full: a change must also take something out." : "When it is full, a change must also take something out."}</small></dd></div>
        <div><dt>Used</dt><dd>${ro.ran}<small>${id === "coder" ? `<a class="rv-link" href="#/settings/roles/coder?state=project">tidepool has its own version</a>` : "The same in every project."}</small></dd></div></dl></div>
    <section class="rv-sec" id="ro-skills" aria-labelledby="rs-h"><header><h2 id="rs-h">Skills</h2><span class="n">${ro.skills.length}</span></header><p class="or-note" style="margin-bottom:8px;max-width:64ch">A skill is a set of instructions the role can bring. Always is read whole at every start. May use and At a step cost one line until they are needed.</p>${skills}
      <div class="ro-total"><span>${always ? `Skills read at every start add about <b style="color:var(--ink);font-weight:500">${words(total)} words</b> to each one, beside the role’s own text.` : "No skill is read at every start. Only the role’s own text is."}</span><button type="button" class="btn" data-act="skillPick" data-key="skillPick">Add a skill</button></div></section>
    <section class="rv-sec" id="ro-receives" aria-labelledby="rr-h"><header><h2 id="rr-h">What it receives</h2></header><p class="or-note" style="margin-bottom:8px;max-width:64ch">The text a ${ro.name} starts with, in this order. Nothing else is added.</p>
      ${receives.map(([t, d, w, txt], i) => `<details class="ro-part"${part === "receives" && i === 1 ? " open" : ""}><summary>${ic("chev")}<b>${i + 1}. ${t}</b><span>${d}</span><time>${w ? "about " + words(w) + " words" : "varies"}</time></summary><pre class="txt" tabindex="0">${esc(txt)}</pre></details>`).join("")}</section>
    ${F.learn ? `<section class="rv-sec" id="ro-doing" aria-labelledby="rd-h"><header><h2 id="rd-h">How it is doing</h2></header>
      ${cases.length ? `<p class="lp-sum">${cases.length} runs so far. That is too few for a percentage, so here is each one.</p><div style="margin-top:8px">${cases.map((c) => `<div class="lp-case ${c.k}"><i aria-hidden="true"></i><span><b>${c.t}</b> in ${c.p}. ${c.r}.</span><time>${c.w}</time></div>`).join("")}</div>
        <h3 class="set-sub">What it learned</h3>${L ? `<div class="lp-lesson"><p class="what">Check the list after “Design every state”</p><p class="from">A dream saw the empty state left out twice, in two projects. You said yes on 17 Dec. Version 4.</p><p class="set-sub" style="margin:10px 0 0">Did it help?</p>${help}</div>` : `<p class="empty">Nothing yet. When a dream sees the same trouble more than once it proposes a change here, as old and new words, and you decide.</p>`}`
      : `<p class="empty"><b>It hasn’t run yet</b>After its first run, each one is listed here with how it ended: accepted, sent back, or changed by you.</p>`}</section>` : ""}
    <section class="rv-sec" id="ro-history" aria-labelledby="rh-h"><header><h2 id="rh-h">History</h2><span class="n">${vers.length}</span></header><p class="or-note" style="margin-bottom:4px">Going back makes a new version, so nothing is lost. Sessions already running keep the version they started with.</p>
      ${vers.map(([n_, what, from, diff, cur]) => `<div class="ro-ver"><span class="v">v${n_}</span><div><p class="what">${what}</p><p class="from">${from}</p></div>${cur ? '<span class="tag">In use</span>' : `<button type="button" class="btn" data-act="verBack" data-a="${n_}">Go back to this</button>`}${diff ? diff.replace('class="dr-diff"', 'class="dr-diff" style="margin-top:8px"') : ""}</div>`).join("")}</section>
    <div class="ro-bar" id="ro-bar" role="region" aria-label="Changes not in use yet"${n ? "" : " hidden"}><b id="ro-bar-n">${n} change${n === 1 ? "" : "s"}, not in use yet</b><input class="inp" type="text" aria-label="What changed, in a few words" placeholder="What changed, in a few words"><button type="button" class="btn" data-act="roleDiscard">Discard</button><button type="button" class="btn primary" data-act="roleUse" data-key="roleUse">Use them</button></div>`;
  return { html, sheet: S.sheet === "skills" ? skillSheet(ro) : S.sheet === "try" ? trySheet(ro) : "", crumbs: `<a href="#/settings">Settings</a><span class="sep">/</span><a href="#/settings/roles">Roles</a><span class="sep">/</span><span class="tail">${ro.name}</span>`, hints: [["e", "change the text in focus"], ["space", "lift a step"], ["⌥↑ ⌥↓", "move it"], ["t", "try it"]] };
}
function skillSheet(ro) {
  const sk = SKILLS.find((x) => x.id === S.pickSkill) || SKILLS[0], have = (id) => ro.skills.some((k) => k.id === id);
  const groups = ["Yours", "tidepool", "Plugins"];
  return `<div class="scrim" data-act="closeSheet"></div><div class="sheet center" role="dialog" aria-modal="true" aria-labelledby="sk-h" style="height:min(640px,84vh)"><div class="sheet-head"><h2 id="sk-h">Add a skill to the ${ro.name}</h2><button type="button" class="icon" data-act="closeSheet" aria-label="Close">${ic("close")}</button></div>
    <div class="ro-search">${ic("search")}<input type="text" aria-label="Find a skill" placeholder="Find a skill by name or what it does" data-key="skillFind"></div>
    <div class="ro-pick${S.read ? " reading" : ""}"><div class="ro-pick-list" role="listbox" aria-label="Skills on this Mac">${groups.map((g) => `<h3>${g === "tidepool" ? "This project, tidepool" : g}</h3>${SKILLS.filter((s) => s.from === g).map((s) => `<button type="button" class="ro-opt${have(s.id) ? " have" : ""}" role="option" aria-selected="${s.id === sk.id}" data-act="pickSkill" data-a="${s.id}" data-key="opt-${s.id}"><b>${s.id}</b><small>${s.what}</small></button>`).join("")}`).join("")}</div>
      <div class="ro-read"><button type="button" class="rv-link only-phone" data-act="unread" style="margin-bottom:8px">All skills</button><h3>${sk.id}</h3><p class="from">${sk.from === "Plugins" ? "From the plugin " + sk.plugin : sk.from === "Yours" ? "Yours, in ~/.claude/skills" : "In tidepool"} · about ${words(sk.words)} words</p>
        <p class="set-sub" style="margin:0 0 4px" id="sk-how">How the ${ro.name} gets it</p><div class="seg" role="radiogroup" aria-labelledby="sk-how">${[["may", "May use"], ["step", "At a step"], ["always", "Always"]].map(([m, t]) => `<button type="button" role="radio" aria-checked="${(S.pickMode || "may") === m}" data-act="pickMode" data-a="${m}" data-key="pm-${m}">${t}</button>`).join("")}</div>
        <p class="or-note" style="margin:8px 0 12px">${(S.pickMode || "may") === "always" ? `<b>Always has a cost.</b> Its ${words(sk.words)} words are read at every start of this role, in every session, whether they are needed or not.` : (S.pickMode || "may") === "step" ? `Opened when the role reaches the step you choose: <select class="inp" style="width:auto;display:inline-block" aria-label="Which step">${ro.steps.map((s, i) => `<option>${i + 1}. ${s.name}</option>`).join("")}</select>` : "Only its one line is read at the start. The role opens the rest if it needs it."}</p>
        <pre class="txt" tabindex="0" aria-label="The skill’s own text">${esc(sk.id === "interface-craft" ? SKILL_TEXT : `---\nname: ${sk.id}\ndescription: ${sk.what}\n---\n\n# ${sk.id}\n\n(The skill’s own text, as its file has it.)`)}</pre></div></div>
    <div class="sheet-foot"><span class="or-note only-desk" style="flex:1">${have(sk.id) ? "The " + ro.name + " already has this one." : "It joins your other changes until you press Use them."}</span><button type="button" class="btn" data-act="closeSheet">Cancel</button><button type="button" class="btn primary" data-act="addSkill" data-a="${sk.id}"${have(sk.id) ? " disabled" : ""}>Add ${sk.id}</button></div></div>`;
}
function trySheet(ro) {
  return `<div class="scrim" data-act="closeSheet"></div><div class="sheet center" role="dialog" aria-modal="true" aria-labelledby="try-h" style="width:min(640px,calc(100vw - 48px));margin-left:calc(min(640px,100vw - 48px) / -2)"><div class="sheet-head"><h2 id="try-h">Try the ${ro.name}</h2><button type="button" class="icon" data-act="closeSheet" aria-label="Close">${ic("close")}</button></div>
    <div class="sheet-body" style="padding:16px 20px 20px;display:flex;flex-direction:column;gap:12px">${S.tried ? `<p class="or-note" role="status">Running as version ${ro.version}${Object.keys(S.edits).length + S.struct ? ", with your changes that aren’t in use yet" : ""}.</p><ol class="or-trail"><li class="d"><i></i><span><b>${ro.steps[0].name}</b>Produced: ${ro.steps[0].makes.toLowerCase()}</span></li><li class="n"><i></i><span><b>${ro.steps[1].name}</b>In hand · 0 m 41 s</span></li>${ro.steps.slice(2).map((s, i) => `<li class="t"><i></i><span><b>${s.name}</b>${gateOf(ro, i + 2) === "wait" ? "It will stop here and wait for you, as in a real run" : ""}</span></li>`).join("")}</ol>`
      : `<p class="or-note" style="max-width:60ch">Give it one small task and watch it go through its steps. It works in a scratch folder, changes nothing in a project, and its result doesn’t count in “How it is doing”.</p><label class="sr-only" for="try-t">A small task</label><textarea class="inp" id="try-t" rows="3" data-key="tryText">Design the empty state for a list of saved searches.</textarea><label class="or-note" for="try-p">It may read</label><select class="inp" id="try-p"><option>Nothing: a scratch folder</option><option>tidepool, read only</option><option>atlas-notes, read only</option></select>`}</div>
    <div class="sheet-foot"><span style="flex:1"></span>${S.tried ? `<button type="button" class="btn" data-act="closeSheet">Leave it running</button><button type="button" class="btn" data-act="tryStop">Stop it</button>` : `<button type="button" class="btn" data-act="closeSheet">Cancel</button><button type="button" class="btn primary" data-act="tryStart" data-key="tryStart">Start the try</button>`}</div></div>`;
}

// ── Plain pages kept as they are ──
function sessionsPage() { const has = S.plan !== "none" || S.run; return { crumbs: `<span class="tail">Sessions</span>`, top: `<a class="btn" href="#/brief">New session</a>`, hints: [["j k", "move"], ["↵", "open"]], html: `<div class="rv-page"><h1 class="rv-line">${has ? 3 : 2} sessions</h1><section class="rv-sec"><header><h2>Open</h2></header>${has ? sessionRow("s1") : ""}${sessionRow("s2")}${sessionRow("s3")}</section></div>` }; }
function projectPage(name) { const mine = PRS.filter((p) => p.project === name && !p.story).length + (name === "tidepool" && (S.pr === "open" || S.pr === "failed") ? 1 : 0); const sid = { tidepool: "s1", "atlas-notes": "s2", "ferry-times": "s3" }[name];
  return { crumbs: `<span class="tail">${name}</span>`, top: `<a class="btn" href="#/brief">New session</a>`, hints: [["j k", "move"]], html: `<div class="rv-page"><h1 class="rv-line" style="display:flex;gap:12px;align-items:center">${pmark(name).replace('class="mark"', 'class="mark" style="width:25px;height:25px"')}${name}</h1><div class="rv-two" style="margin-top:20px"><div><section class="rv-sec" style="margin-top:0"><header><h2>Sessions</h2></header>${sid && (sid !== "s1" || S.plan !== "none" || S.run) ? sessionRow(sid) : `<p class="empty">No session is open here.</p>`}</section>
    ${F.prs && mine ? `<section class="rv-sec"><header><h2>Pull requests</h2><span class="n">${mine}</span><a class="rv-link" href="#/prs/${name}">All in ${name}</a></header><p class="or-note">The same rows as on Home, for this project only.</p></section>` : ""}</div><aside><section class="rv-sec" style="margin-top:0"><header><h2>Memory</h2></header><p class="or-note">As today. This design doesn’t change a project’s tabs.</p></section></aside></div></div>` }; }

// ── The mock-up's own pages ──
function directionsPage() {
  const fr = (k) => ({
    planA: `<div class="r"><b>1</b>${rmark("designer")}<b>Designer</b> Designs the page in two directions</div><div class="r"><b>2</b>${rmark("coder")}<b>Coder</b> Builds it from the mock-up file</div><div class="r"><b>3</b>${rmark("reviewer")}<b>Reviewer</b> Checks it. Changes nothing</div><div class="bx" style="left:12px;bottom:12px;background:var(--accent);color:var(--on-accent)">Approve and start</div><div class="bx" style="left:128px;bottom:12px">Work alone instead</div>`,
    planB: `<div class="bx" style="left:16px;top:84px">Orchestrator</div><div class="ln" style="left:96px;top:94px;width:40px;height:1px"></div><div class="bx" style="left:136px;top:28px">Designer</div><div class="bx" style="left:136px;top:84px">Coder</div><div class="bx" style="left:136px;top:140px">Reviewer</div><div class="ln" style="left:116px;top:38px;width:1px;height:112px"></div><div class="ln" style="left:116px;top:38px;width:20px;height:1px"></div><div class="ln" style="left:116px;top:150px;width:20px;height:1px"></div><div class="bx" style="right:12px;bottom:12px">− 100% +</div><div class="bx" style="right:12px;top:12px">Approve</div>`,
    planC: `<p style="color:var(--ink);font-size:12px;line-height:17px;max-width:30ch">I’ll have a Designer draw two directions, then a Coder build the one you pick, and a Reviewer check it at the end. Shall I go ahead?</p><div class="bx" style="left:12px;bottom:12px">Yes</div><div class="bx" style="left:52px;bottom:12px">No</div>`,
    roleA: `<div style="display:grid;grid-template-columns:14px 1fr;gap:5px 8px;align-items:center">${["Understand the need", "Research patterns", "Offer directions"].map((s, i) => `<span style="width:14px;height:14px;box-shadow:inset 0 0 0 1px var(--edge);display:grid;place-items:center;font:9px var(--mono);color:var(--ink)">${i + 1}</span><b style="color:var(--ink)">${s}</b><span></span><span>What to do, what it produces</span>`).join("")}<span style="width:14px;height:4px;background:var(--trouble)"></span><span style="color:var(--trouble)">Waits for you</span><span style="width:14px;height:14px;box-shadow:inset 0 0 0 1px var(--edge);display:grid;place-items:center;font:9px var(--mono);color:var(--ink)">4</span><b style="color:var(--ink)">Design every state</b></div>`,
    roleB: `<div class="ln" style="left:20px;right:20px;top:40px;height:1px"></div>${[0, 1, 2, 3, 4].map((i) => `<div class="bx" style="left:${12 + i * 54}px;top:30px;width:46px">${i + 1}</div>`).join("")}<div class="bx" style="left:12px;right:12px;top:72px;bottom:12px;white-space:normal;color:var(--soft)"><b style="color:var(--ink)">3. Offer directions</b><br>The step’s text opens down here, away from the step it belongs to.</div>`,
    roleC: `<span>Name</span><div class="f"></div><span>Use when</span><div class="f"></div><span>Instructions</span><div class="f" style="height:44px"></div><span>Steps (JSON)</span><div class="f" style="height:30px"></div>`,
    prA: `<p style="color:var(--ink);font-size:13px;font-weight:600;margin-bottom:6px">1 pull request waits for you</p><div class="r"><i style="width:6px;height:6px;background:var(--trouble)"></i><b>Add a notifications page</b><span style="margin-left:auto;color:var(--trouble)">A check failed</span></div><div class="r"><i style="width:6px;height:6px;box-shadow:inset 0 0 0 1px var(--mark)"></i><b>Sync: retry once</b><span style="margin-left:auto">Waits for a reviewer</span></div><div class="r"><i style="width:6px;height:6px;background:var(--go)"></i><b>Import the winter timetable</b><span style="margin-left:auto">Waits for checks</span></div>`,
    prB: `<div class="r"><b>Conversation</b> Commits 4 · Checks 4 · Files 12</div><div class="bx" style="left:12px;right:12px;top:44px;height:58px;white-space:normal;color:var(--soft)">mara-k commented 2 days ago…</div><div class="bx" style="left:12px;right:12px;bottom:12px;height:54px;white-space:normal"><b>Merge pull request</b><br><span style="color:var(--soft)">A second GitHub, and a merge button the hub must never have.</span></div>`,
    prC: `<div style="display:flex;gap:6px;height:100%">${["Draft", "In review", "Failing", "Ready"].map((c, i) => `<div class="col" style="position:static;width:auto;flex:1"><span>${c}</span>${Array.from({ length: [1, 2, 1, 0][i] }, (_, j) => `<div class="cd">#${100 + i * 7 + j}</div>`).join("")}</div>`).join("")}</div>`,
  }[k]);
  const part = (h, intro, items) => `<section class="rv-sec"><header><h2>${h}</h2></header><p class="or-note" style="max-width:72ch">${intro}</p><div class="dir-grid">${items.map(([k, t, why, chosen, href]) => `<div class="dir${chosen ? " chosen" : ""}"><h3>${t}${chosen ? ' <span class="tag">Chosen</span>' : ""}</h3><div class="dir-frame" aria-hidden="true">${fr(k)}</div><p>${why}</p>${href ? `<a class="rv-link" href="${href}">See it in the mock-up</a>` : ""}</div>`).join("")}</div></section>`;
  return { crumbs: `<span class="tail">Directions</span>`, top: "", hints: [], html: `<div class="rv-page"><h1 class="rv-line">Three parts, the directions considered</h1><p class="br-lead" style="max-width:72ch">Small still frames of what was weighed. The chosen one is built in full in this mock-up; the reasons are in <code>directions.md</code>.</p>
    ${part("The orchestrator’s plan", "The plan is a question: may this team start? It is answered where every other question is answered.", [["planA", "A. A short document, answered in place", "One row per role: what it does, what it may touch, what done means, where it waits. Reads in ten seconds, edits in place, works the same on a phone.", 1, "#/s/s1?step=2"], ["planB", "B. A graph on a canvas", "Looks like orchestration, but three roles in a row don’t need a map, a canvas can’t be answered from a phone, and the text that matters is hidden in nodes.", 0], ["planC", "C. A message in the conversation", "The calmest, but nothing can be changed without typing it, and what each role may touch is lost in prose."]])}
    ${part("A role’s page", "The main view is the role’s way of working, readable in order, not its fields.", [["roleA", "A. The line, read downward", "Steps in order with what each produces. A wait cuts the line. The same line shrinks to pixels in the list, the plan and Crew.", 1, "#/settings/roles/designer"], ["roleB", "B. Stations across, with a drawer", "Handsome with five steps, but the text sits away from its step, it scrolls sideways at seven, and it is a different thing on a phone."], ["roleC", "C. A form", "Everything editable and nothing readable. You can’t see how the role works, only what it stores."]])}
    ${part("The pull request tracker", "The question is never “what is this pull request?” but “does it need me?”", [["prA", "A. One line each, by who it waits for", "A sentence says the state. The one thing to do sits in one sheet. Fix checks shows the message before it goes.", 1, "#/pr/saltmarsh/tidepool/128?step=12"], ["prB", "B. A mirror of GitHub", "Tabs for conversation, commits and files rebuild a site that already exists, and invite a merge button the hub must never have."], ["prC", "C. A board of columns", "Sorts pull requests by stage, which is GitHub’s view. With four open it is mostly empty columns; on a phone it is one column at a time."]])}</div>` };
}
function statesPage() {
  return { crumbs: `<span class="tail">Every state</span>`, top: "", hints: [], html: `<div class="rv-page"><h1 class="rv-line">Every state of the main screens</h1><p class="br-lead" style="max-width:72ch">Each link opens the screen in that state. Use the theme switch and the phone button above on any of them.</p>
    <table class="st-index"><tbody>${STATES.map(([screen, links]) => `<tr><th scope="row">${screen}</th><td>${links.map(([t, href]) => `<a class="rv-link" href="${href}">${t}</a>`).join("")}</td></tr>`).join("")}</tbody></table></div>` };
}
const MOTION = [
  ["team", "The team appears", "When a plan is approved, once. Tiles rise in the plan’s order, 60 ms apart, and each role’s mark prints itself pixel by pixel. Over by 480 ms, however large the team. Opening Crew later shows it still.", () => `<div class="crew-grid m-team" style="--cols:3">${["designer", "coder", "reviewer"].map((r, i) => `<article class="crew-tile ${i ? "" : "s-running"}" style="--i:${i}"><header>${rmark(r, i)}<span class="crew-open">${role(r).name}</span></header><p class="crew-now">${i ? "After the " + role(["designer", "coder"][i - 1]).name : "Understand the need"}</p><footer>${pix(i ? rolePix(role(r)) : "nt" + rolePix(role(r)).slice(2))}</footer></article>`).join("")}</div>`],
  ["pass", "Work passes on", "When one role hands over to the next, once. One pixel travels the rail in six steps, 300 ms, and the next role’s cell wakes as it lands. Over by 460 ms.", () => `<ol class="or-rail">${["designer", "coder", "reviewer"].map((r, i) => `<li class="${["done", "run m-took", ""][i]}" data-role="${r}"><span class="who">${rmark(r)}<span class="t">${role(r).name}</span></span><span class="st">${pix(["ddd|ddd", "n t|ttt".replace(" ", ""), "tttt"][i])}<span>${["Done", "Step 1 of 5", "After the Coder"][i]}</span></span></li>`).join("")}<i class="or-cube" aria-hidden="true"></i></ol>`],
  ["gate", "A gate opens", "When you approve a plan or answer a role, once. The rose bar parts from its middle in 360 ms and the line of what you said rises in beside it. Nothing waits for it: the answer is already sent.", () => `<div style="max-width:420px"><span class="or-gatebar open m-open"></span><p class="or-said m-answered" style="margin-top:10px">${ic("check")}You answered the Designer: B, a switch per channel.</p></div>`],
  ["merge", "A pull request merges", "When GitHub says merged, once, and only if the row is on screen. Its check squares draw together into one, the row leaves, the list closes up. 180 + 140 + 160 ms: over by 480 ms.", () => `<div id="mo-merge"><div class="rv-row qrow pr-row m-merge m-leave"><i class="pr-sq merged"></i><span class="q-main"><span class="q-t">Add a notifications page to settings</span></span><span class="pr-sum"><span class="pr-dots"><i></i><i></i><i></i><i></i></span><span class="pr-waits">Merged</span></span><span></span></div><div>${["Sync: retry once when the connection drops", "Import the winter timetable"].map((t) => `<div class="rv-row qrow pr-row"><i class="pr-sq"></i><span class="q-main"><span class="q-t">${t}</span></span><span class="pr-waits">Waits for a reviewer</span><span></span></div>`).join("")}</div></div>`],
  ["settle", "A lesson settles", "When you say yes to a change to a role, once, on the role’s page. The new words come down into the line in three steps, lit, and the light fades. 280 ms, then a 200 ms fade: over by 480 ms.", () => `<ol class="ro-line" style="max-width:520px"><li class="ro-step"><span class="ro-num">4</span><div><p class="ro-name">Design every state</p></div><span></span></li><li class="ro-gate check m-settle"><span class="ro-cut"></span><div><p class="ro-gate-t">Checks the list</p><ul class="ro-checks"><li class="tag">Empty</li><li class="tag">Loading</li><li class="tag">One item</li><li class="tag">Very many</li></ul></div><span></span></li><li class="ro-step" style="padding-bottom:0"><span class="ro-num">5</span><div><p class="ro-name">Check accessibility, widths and motion</p></div><span></span></li></ol>`],
];
function motionPage() {
  return { crumbs: `<span class="tail">Motion</span>`, top: "", hints: [], html: `<div class="rv-page" style="max-width:860px"><h1 class="rv-line">The five moments that move</h1><p class="br-lead" style="max-width:72ch">Everything else keeps the contract’s 120 to 200 ms. These play once, when the thing happens, never when a page redraws, and never hold up a press. Each runs for at most 500 ms. With reduced motion you get the end state at once. The rule is in the contract, under “Special moments”; the detail is in <code>motion.md</code>.</p>
    ${MOTION.map(([k, t, d, f], i) => `<section class="rv-sec"><header><h2>${i + 1}. ${t}</h2><button type="button" class="btn" data-act="play" data-a="${k}" data-key="play-${k}">Play</button></header><p class="or-note" style="max-width:72ch">${d}</p><div class="mo-stage" id="mo-${k}">${f().replace(/ m-(team|took|open|answered|merge|leave|settle)/g, "")}</div></section>`).join("")}</div>` };
}

// ── The shell ──
function sidebar() {
  const p = R.path, tl = teamLine(), has = S.plan !== "none" || S.run > 0, team = F.orch && S.plan === "approved" && S.run >= 1 && S.run <= 4, runs = RUNS();
  const n = needs().length;
  const nav = (href, icon, label, extra = "") => `<a class="nav${p === href.slice(1) || (href !== "#/" && p.startsWith(href.slice(1))) ? " on" : ""}" href="${href}"><span class="slot">${ic(icon)}</span><span class="label">${label}</span>${extra}</a>`;
  const sess = (id, name, st, line, t) => `<div class="side-row two${p.startsWith("/s/" + id) ? " on" : ""}"><a class="nav session" href="#/s/${id}"><span class="slot">${orb(st, 14)}</span><span class="lines"><span class="label">${name}</span><span class="sub"><span class="what${st === "needs" ? " st-needs" : st === "working" ? " st-working" : ""}">${line}</span><time>${t}</time></span></span></a></div>`;
  return `<div class="brand"><span class="slot"><i></i></span>Context Hub</div><button type="button" class="goto" data-act="noop">${ic("search")}<span>Go to</span><kbd>⌘K</kbd></button>
    <div class="side-list">${nav("#/", "home", "Home", n ? `<span class="n" aria-label=", ${n} need you">${n}</span>` : "")}${nav("#/brief", "brief", "Brief")}${nav("#/sessions", "sessions", "Sessions")}${nav("#/catcher", "catcher", "Dream Catcher")}
    <div class="side-title">Projects</div>
    ${PROJECTS.map((pr) => `<div class="side-row project${p === "/p/" + pr.name ? " on" : ""}"><a class="nav" href="#/p/${pr.name}"><span class="slot">${pmark(pr.name)}</span><span class="label">${pr.name}</span></a></div>
      ${pr.name === "tidepool" && has ? sess("s1", "Notifications page", F.orch ? tl[0] : "working", F.orch ? tl[1] : "Reading hub/settings", S.run >= 5 ? "2 d" : "1 m") + (team ? `<ul class="crew-list" aria-label="The team of Notifications page">${["designer", "coder", "reviewer"].map((r) => { const x = runs[r]; return `<li class="crew-row ${{ run: "c-running", waits: "c-waits", done: "c-done" }[x.st] || ""}"><i class="crew-mark" aria-hidden="true"></i><span class="crew-what">${role(r).name}</span><span class="crew-state">${x.st === "run" ? `${x.n}/${role(r).steps.length}` : x.st === "waits" ? "waits" : x.st === "done" ? "done" : ""}</span></li>`; }).join("")}</ul>` : "") : ""}
      ${pr.name === "atlas-notes" ? sess("s2", "Fix the flaky sync test", "working", "Running pytest tests/sync", "4 m") : ""}${pr.name === "ferry-times" ? sess("s3", "Timetable import", "needs", "Asks you a question", "1 h") : ""}`).join("")}</div>
    <div class="side-end">${nav("#/settings", "gear", "Settings")}</div>`;
}
function phoneBar() {
  const p = R.path, n = needs().length, it = (href, icon, label, on, badge = "") => `<a class="pb-item${on ? " on" : ""}" href="${href}"${on ? ' aria-current="page"' : ""}><span class="pb-icon">${ic(icon)}${badge}</span><span>${label}</span></a>`;
  return it("#/", "home", "Home", p === "/", n ? `<span class="pb-badge" aria-label="${n} need you">${n}</span>` : "") + it("#/sessions", "sessions", "Sessions", /^\/s(\/|essions)/.test(p)) + it("#/brief", "plus", "New", false) + it("#/p/tidepool", "folder", "Projects", p.startsWith("/p/")) + it("#/brief", "brief", "Brief", p.startsWith("/brief"));
}
function pageFor() {
  const seg = R.path.split("/").filter(Boolean), q = R.q;
  if (!seg.length) return home();
  if (seg[0] === "brief") return seg[1] === "templates" && F.tpl ? (seg[2] ? templatePage(seg[2]) : templates()) : seg[1] === "b1" ? briefDoc() : seg[1] === "playbook" ? { crumbs: `<span class="tail">Brief</span>`, tabs: briefTabs("playbook", "only-desk"), top: "", hints: [], html: `<div class="rv-page">${phoneTabs("playbook")}<h1 class="rv-line">Playbook</h1><p class="br-lead">As it is today. This design doesn’t change it.</p></div>` } : briefWrite(q);
  if (seg[0] === "s") return session(seg[1] || "s1", seg[2] || "", q);
  if (seg[0] === "prs" && F.prs) return prs();
  if (seg[0] === "pr" && F.prs) return prPage(seg[seg.length - 1] || "128");  // #/pr/<owner>/<repo>/<number>, or with a host in front
  if (seg[0] === "settings") return settings(seg[1] || (phone() ? "" : "features"), seg.slice(2), q);
  if (seg[0] === "sessions") return sessionsPage();
  if (seg[0] === "p") return projectPage(seg[1] || "tidepool");
  if (seg[0] === "directions") return directionsPage();
  if (seg[0] === "states") return statesPage();
  if (seg[0] === "motion") return motionPage();
  return { crumbs: `<span class="tail">${seg[0] === "catcher" ? "Dream Catcher" : "Not here"}</span>`, top: "", hints: [], html: `<div class="rv-page"><h1 class="rv-line">${seg[0] === "catcher" ? "Dream Catcher" : "This page isn’t in the mock-up"}</h1><p class="br-lead">${seg[0] === "catcher" ? "As it is today. This design doesn’t change it." : "It may belong to a feature that is switched off."} <a class="rv-link" href="#/">Home</a></p></div>` };
}
let lastPath = null;
function draw() {
  const act = document.activeElement, keep = act && act.dataset ? act.dataset.key : "", view = $("#view"), top0 = view.scrollTop, samePage = lastPath === R.path;
  if (/^\/s\/s1\/crew/.test(R.path) && !S.teamSeen && S.run === 1 && !still()) { FX = "team"; S.teamSeen = true; }
  const pg = pageFor();
  $("#side").innerHTML = sidebar();
  $("#top").innerHTML = `${pg.back ? `<a class="icon menu-btn" href="${pg.back}" aria-label="Back">${ic("chev").replace("<svg", '<svg style="transform:scaleX(-1)"')}</a>` : `<button type="button" class="icon menu-btn" data-act="drawer" aria-label="Menu">${ic("menu")}</button>`}<div class="crumbs"${pg.tabs ? ' style="flex:none"' : ""}>${pg.crumbs}</div>${pg.tabs ? pg.tabs.replace('class="br-tabs', 'style="flex:1;margin-inline-start:16px" class="br-tabs') : ""}<div class="actions-top">${pg.top || ""}</div>`;
  view.innerHTML = pg.html;
  $("#sheets").innerHTML = pg.sheet || "";
  $("#status").innerHTML = (pg.hints || []).map(([k, t]) => `<span><kbd>${k}</kbd> ${t}</span>`).join("") + `<span style="margin-inline-start:auto">A mock-up. Nothing here is real.</span>`;
  $("#phone-bar").innerHTML = phoneBar();
  $("#phone-bar").hidden = /^\/s\//.test(R.path);
  document.body.classList.toggle("typing", R.q.kb === "1");
  document.body.classList.remove("drawer");
  $("#mock-n").textContent = `${S.step + 1}/${STORY.length}`; $("#mock-cap").textContent = STORY[S.step].cap;
  document.title = `${(view.querySelector("h1") || { textContent: "Session" }).textContent.trim()} · Context Hub mock-up`;
  if (samePage) view.scrollTop = top0; else { view.scrollTop = 0; lastPath = R.path; }
  afterDraw(keep, samePage);
  FX = "";
}
function afterDraw(keep, samePage) {
  const seg = R.path.split("/").filter(Boolean);
  if (FX === "pass") { const a = $('.or-rail [data-role="designer"]'), b = $('.or-rail [data-role="coder"]'), cube = $(".or-rail .or-cube"); if (a && b && cube) passCube(a, b, cube); }
  if (FX === "merge") mergeRow($("#merging"));
  if (seg[0] === "settings" && seg[1] === "roles" && seg[3]) { const t = $("#ro-" + seg[3]); if (t) t.scrollIntoView({ block: "start" }); }
  if (FX === "settle") { const l = $("#lesson"); if (l) l.scrollIntoView({ block: "center" }); }
  if (R.q.kb === "1") { const i = $(".qa-input"); if (i) i.focus({ preventScroll: true }); return; }
  const sheet = $("#sheets .sheet") || $("#view > .sheet");
  const el = keep && $(`[data-key="${keep}"]`);
  if (el) el.focus({ preventScroll: true });
  else if (sheet) { const desk = matchMedia("(min-width: 761px)").matches, f = (desk && sheet.querySelector(".ro-search input, textarea")) || sheet.querySelector("[data-key], button, input, textarea, select, a[href]"); if (f) f.focus({ preventScroll: true }); }
  else if (!samePage) $("#view").focus({ preventScroll: true });
}
function passCube(a, b, cube) {
  const r = cube.parentElement.getBoundingClientRect(), ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
  cube.style.setProperty("--x0", ra.right - r.left - 16 + "px"); cube.style.setProperty("--y0", ra.bottom - r.top - 4 + "px");
  cube.style.setProperty("--x1", rb.left - r.left + 10 + "px"); cube.style.setProperty("--y1", rb.bottom - r.top - 4 + "px");
  cube.classList.remove("go"); void cube.offsetWidth; cube.classList.add("go");
}
function mergeRow(row) {
  if (!row) return;
  if (still()) return row.remove();
  // Everything under the row closes up on a fixed delay, not on the row's animationend: an event and a frame of waiting
  // would push the end past the budget. The row is taken out when the last of it has landed, which nobody sees.
  const h = row.offsetHeight, after = [];
  for (let n = row.nextElementSibling; n; n = n.nextElementSibling) after.push(n);
  const sec = row.closest("section");
  if (sec) for (let n = sec.nextElementSibling; n; n = n.nextElementSibling) after.push(n);
  after.forEach((n) => { n.style.setProperty("--dy", -h + "px"); n.classList.add("m-up"); });
  const done = () => { if (!row.isConnected) return; row.remove(); after.forEach((n) => { n.classList.remove("m-up"); n.style.removeProperty("--dy"); }); };
  (after[0] || row).addEventListener("animationend", (e) => { if (e.animationName === (after[0] ? "m-up" : "m-leave") && e.target === (after[0] || row)) done(); });
}
function route() {
  R = parse();
  if (R.q.step != null && STORY[+R.q.step] && +R.q.step !== S.step) { applyStep(+R.q.step); Object.assign(S, LOCAL()); }
  draw();
}
function stepTo(n) {
  n = Math.max(0, Math.min(STORY.length - 1, n)); applyStep(n); Object.assign(S, LOCAL());
  FX = still() ? "" : STORY[n].fx || ""; if (FX === "team") { S.teamSeen = false; FX = ""; }
  lastPath = null; go(STORY[n].route);
  if (STORY[n].phone && !phone() && !document.body.classList.contains("bare")) openFrame(); else closeFrame();
}
const setTheme = window.setTheme = (t) => { document.documentElement.dataset.theme = t === "light" ? "light" : "dark"; $("#mock-theme").textContent = t === "light" ? "Midnight ink" : "Paper"; const f = $("#frame iframe"); try { if (f) f.contentWindow.setTheme(t); } catch (e) { /* the frame is still loading */ } };
const openFrame = () => { const f = $("#frame"); f.hidden = false; f.innerHTML = `<iframe title="The same page on a phone, 390 wide" src="${location.pathname.split("/").pop() || "index.html"}?frame=1&theme=${document.documentElement.dataset.theme}#${R.path}?${Object.entries({ ...R.q, step: S.step }).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&")}"></iframe>`; $("#mock-phone").textContent = "Desk"; $("#mock-phone").setAttribute("aria-pressed", "true"); };
const closeFrame = () => { const f = $("#frame"); if (f.hidden) return; f.hidden = true; f.innerHTML = ""; $("#mock-phone").textContent = "Phone"; $("#mock-phone").setAttribute("aria-pressed", "false"); };

// ── What each press does ──
const sid = () => (R.path.match(/^\/s\/(\w+)/) || [0, "s1"])[1];
const bar = () => { const b = $("#ro-bar"); if (!b) return; const id = R.path.split("/")[3], n = Object.keys(S.edits).filter((k) => k.startsWith(id + ".")).length + S.struct; b.hidden = !n; $("#ro-bar-n").textContent = `${n} change${n === 1 ? "" : "s"}, not in use yet`; };
const ACT = {
  noop: () => toast("Not part of this mock-up"),
  drawer: () => document.body.classList.toggle("drawer"),
  prev: () => stepTo(S.step - 1), next: () => stepTo(S.step + 1),
  theme: () => { setTheme(document.documentElement.dataset.theme === "light" ? "dark" : "light"); try { localStorage.setItem("mock-theme", document.documentElement.dataset.theme); } catch (e) { /* file:// may refuse */ } },
  phone: () => ($("#frame").hidden ? openFrame() : closeFrame()),
  improve: () => go("#/brief/b1"),
  way: (el) => { S.way = el.dataset.a; draw(); },
  wayOpen: () => { S.wayOpen = true; S.way = "orch"; draw(); const r = document.querySelector('[data-key="wayOrch"]'); if (r) r.focus(); },
  start: () => { if (F.orch && S.way === "orch") { S.plan = "waiting"; S.run = 0; S.alone = false; } go("#/s/s1"); },
  openNeed: (el) => { S.open = el.dataset.a; draw(); const s = $(`[data-need="${S.open}"]`); if (s) s.focus(); },
  planEdit: (el) => { planKeep(); S.edit = S.edit === +el.dataset.i ? -1 : +el.dataset.i; draw(); },
  planDone: () => { planKeep(); const i = S.edit; S.edit = -1; draw(); const g = $(`[data-key="grip${i}"]`); if (g) g.focus(); },
  planMove: (el) => { planKeep(); const i = +el.dataset.i, j = i + +el.dataset.d; if (j < 0 || j >= S.rows.length) return; [S.rows[i], S.rows[j]] = [S.rows[j], S.rows[i]]; S.edit = j; draw(); say(`${role(S.rows[j].role).name} is now step ${j + 1} of ${S.rows.length}`); },
  planRemove: (el) => { const [r] = S.rows.splice(+el.dataset.i, 1); S.edit = -1; draw(); toast(`${role(r.role).name} taken out of the plan. Add a role brings it back.`); },
  planAdd: () => { S.rows.push({ role: "researcher", does: "Finds how three notification systems group their events.", touch: "docs/research/", done: "An answer with its sources", wait: "after “Agree the question”" }); S.edit = S.rows.length - 1; draw(); },
  approve: () => { if (!S.rows.length) return toast("The plan has no roles. Add one, or choose Work alone instead."); S.plan = "approved"; S.run = 1; S.edit = -1; S.teamSeen = false; FX = still() ? "" : "gate"; S.said = `§You approved the plan. The Designer started. <a class="rv-link" href="#/s/s1/crew">Open the crew</a>`; if (R.path === "/s/s1/plan") go("#/s/s1/crew"); else draw(); say("Plan approved. The Designer started."); },
  alone: () => { S.plan = "none"; S.alone = true; S.said = "The orchestrator works alone on this one. Nothing else was started."; draw(); },
  gate: (el) => { S.gate = el.dataset.a; S.run = 3; FX = still() ? "" : R.path === "/" ? "gate" : "pass"; S.said = `§You answered the Designer: ${S.gate === "A" ? "A, one list grouped by kind" : S.gate === "B" ? "B, a switch per channel" : "in your own words"}. It carries on with that.`; if (/^\/s\/s1\/crew/.test(R.path)) go("#/s/s1/crew"); else draw(); say("Your answer was sent to the Designer."); },
  fix: () => { S.msg = true; draw(); const t = $(".pr-msg textarea"); if (t) t.focus(); },
  fixGo: () => { S.msg = true; go("#/pr/saltmarsh/tidepool/128"); },
  cancelMsg: () => { S.msg = false; draw(); const b = $('[data-key="fix"]'); if (b) b.focus(); },
  send: () => { S.sent = true; S.msg = false; S.said = `Sent. The same Coder was woken and is fixing the check on <a class="rv-link" href="#/pr/saltmarsh/tidepool/128">#128</a>.`; draw(); toast("Sent to the Coder"); },
  prop: (el) => { const a = el.dataset.a; S.prop = a; if (a !== "no") { S.age = 0; FX = still() ? "" : "settle"; }
    S.said = a === "no" ? "The Designer stays as it was. The same proposal won’t come back unless it happens again." : `The Designer is at version 4${a === "project" ? " in tidepool only" : ""}. New sessions use it; running ones keep theirs. <button type="button" class="rv-link" data-act="propUndo">Undo</button> · <a class="rv-link" href="#/settings/roles/designer">Open the role</a>`;
    if (R.path === "/") FX = ""; draw(); if (a !== "no") toast("The Designer is now version 4"); },
  propUndo: () => { S.prop = "waiting"; S.said = null; draw(); toast("Back to version 3. The proposal waits again."); },
  tpl: (el) => { const a = el.dataset.a; if (a === "edit") { S.tpl = "yes"; S.said = null; return go("#/brief/templates/settings-page"); } S.tpl = a; S.said = a === "yes" ? `Kept as “New settings page”. <a class="rv-link" href="#/brief/templates/settings-page">Open it</a> · <button type="button" class="rv-link" data-act="tplUndo">Undo</button>` : "Not kept. After two noes to the same pattern it stays away."; draw(); },
  tplUndo: () => { S.tpl = "waiting"; S.said = null; draw(); },
  tplDelete: () => { toast("Deleted. Undo"); go("#/brief/templates"); },
  find: () => { S.find = "finding"; draw(); setTimeout(() => { if (S.find === "finding") { S.find = "few"; if (R.path === "/brief/templates") draw(); } }, 2200); },
  pick: (el) => go(`#/s/${sid()}/crew?pick=${el.dataset.a}${R.q.v ? "&v=" + R.q.v : ""}`),
  crewBy: (el) => { S.crewBy = el.dataset.a; go(`#/s/${sid()}/crew${el.dataset.a === "map" ? "?v=map" : ""}`); },
  toCrew: () => go(`#/s/${sid()}/crew`), toChat: () => go(`#/s/${sid()}`), closePlan: () => go("#/s/s1/crew"),
  stopRole: (el) => toast(`${el.dataset.a} stopped. Its work so far is kept on its branch.`),
  stopAll: () => toast("In the hub this asks once, then stops every role and keeps their work."),
  rmCheckout: () => { S.rm = true; toast("Checkout removed. The branch stays on GitHub."); },
  why: (el) => { S.why = S.why === el.dataset.a ? "" : el.dataset.a; draw(); },
  whySave: () => toast(S.why ? `Kept as evidence: “${S.why}”` : "Skipped"),
  untrack: () => toast("Stopped following it. Undo"),
  feat: (el) => { const k = el.dataset.a; F[k] = !F[k]; draw(); const names = { orch: "Orchestrator and roles", small: "Small plans start by themselves", prs: "Pull requests", learn: "Roles learn", tpl: "Templates", weekly: "Look for patterns every week" }; const s = $("#feat-said"); if (s) s.textContent = `Saved. ${names[k]} is ${F[k] ? "on" : "off"}.`; },
  copyFix: () => toast("Copied"),
  stepEdit: (el) => { S.stepEdit = S.stepEdit === +el.dataset.i ? -1 : +el.dataset.i; draw(); const g = $(`[data-key="sgrip${el.dataset.i}"]`); if (g && S.stepEdit < 0) g.focus(); },
  stepGate: (el) => { const id = R.path.split("/")[3], k = `${id}.${el.dataset.i}`; if ((S.gates[k] || role(id).steps[+el.dataset.i].gate) !== el.dataset.a) { S.gates[k] = el.dataset.a; S.struct++; } draw(); },
  struct: (el) => { S.struct++; S.stepEdit = -1; draw(); toast(`${el.dataset.a}. Not in use until you press Use them.`); },
  skillMode: (el) => { if ((S.modes[el.dataset.s] || "") !== el.dataset.a) { S.modes[el.dataset.s] = el.dataset.a; S.struct++; } draw(); },
  skillPick: () => { const ro = role(R.path.split("/")[3]); S.sheet = "skills"; S.read = false; S.pickMode = "may"; S.pickSkill = (SKILLS.find((k) => !ro.skills.some((x) => x.id === k.id)) || SKILLS[0]).id; draw(); },
  pickSkill: (el) => { S.pickSkill = el.dataset.a; S.read = true; draw(); },
  pickMode: (el) => { S.pickMode = el.dataset.a; draw(); },
  unread: () => { S.read = false; draw(); },
  addSkill: (el) => { S.sheet = ""; S.struct++; stripState(); draw(); toast(`${el.dataset.a} added. Not in use until you press Use them.`); },
  tryRole: () => { S.sheet = "try"; S.tried = false; draw(); },
  tryStart: () => { S.tried = true; draw(); },
  tryStop: () => { S.tried = false; S.sheet = ""; stripState(); draw(); toast("Stopped. Its scratch folder was removed."); },
  closeSheet: () => { const was = S.sheet; S.sheet = ""; stripState(); draw(); const b = $(`[data-key="${was === "try" ? "tryRole" : "skillPick"}"]`); if (b) b.focus(); },
  roleUse: () => { const id = R.path.split("/")[3], ro = role(id); S.edits = {}; S.struct = 0; stripState(); draw(); toast(`${ro.name}: a new version is in use. New sessions get it; running ones keep theirs.`); },
  roleDiscard: () => { S.edits = {}; S.struct = 0; S.gates = {}; S.modes = {}; stripState(); draw(); toast("Changes discarded"); },
  verBack: (el) => toast(`Back to version ${el.dataset.a}, as a new version. Nothing is lost.`),
  play: (el) => { const m = MOTION.find((x) => x[0] === el.dataset.a), st = $("#mo-" + m[0]); st.innerHTML = m[3](); if (m[0] === "pass") passCube(st.querySelector('[data-role="designer"]'), st.querySelector('[data-role="coder"]'), st.querySelector(".or-cube")); if (m[0] === "merge") mergeRow(st.querySelector(".m-merge")); if (still()) toast("Reduced motion is on: you see the end state."); },
};
const stripState = () => { if (R.q.state === "pick" || R.q.state === "try") { delete R.q.state; history.replaceState(null, "", "#" + R.path); } };
function planKeep() { if (S.edit < 0 || !S.rows[S.edit]) return; $$(".or-row .or-edit [data-f]").forEach((f) => { S.rows[S.edit][f.dataset.f] = f.value; }); }

document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-act]"); if (!el || el.getAttribute("aria-disabled") === "true") return;
  const f = ACT[el.dataset.act]; if (f) { e.preventDefault(); f(el); }
});
document.addEventListener("submit", (e) => { e.preventDefault(); toast("Added. It is followed from now on."); });
document.addEventListener("change", (e) => { if (e.target.dataset.change === "struct") { S.struct++; bar(); } });
document.addEventListener("input", (e) => {
  const t = e.target;
  if (t.dataset.edit) { S.edits[t.dataset.edit] = t.textContent; t.classList.add("dirty"); bar(); }
  if (t.dataset.typed != null) { const o = $("#tpl-offer"); if (o) o.hidden = !(F.tpl && S.tpl === "yes" && /setting/i.test(t.value) && /page/i.test(t.value)); }
});
document.addEventListener("focusin", (e) => { if (phone() && e.target.matches("input[type=text], textarea, [contenteditable]")) document.body.classList.add("typing"); });
document.addEventListener("focusout", () => { if (R.q.kb !== "1") document.body.classList.remove("typing"); });

let chord = 0, lifted = null;
document.addEventListener("keydown", (e) => {
  const t = e.target, typing = t.matches("input:not([type=checkbox]):not([type=radio]), textarea, select, [contenteditable]"), k = e.key;
  const sheet = $("#sheets .sheet") || $("#view > .sheet");
  if (k === "Escape") {
    if (typing && !sheet) { if (t.dataset.edit) t.blur(); else if (t.closest(".pr-msg")) ACT.cancelMsg(); else t.blur(); return; }
    if (!$("#frame").hidden) return closeFrame();
    if (sheet) return R.path === "/s/s1/plan" ? ACT.closePlan() : ACT.closeSheet();
    if (lifted) { lifted.classList.remove("lift"); lifted = null; return say("Put back where it was"); }
    if (S.edit >= 0) return ACT.planDone(); if (S.stepEdit >= 0) { S.stepEdit = -1; return draw(); } if (S.msg) return ACT.cancelMsg();
    if (/^\/s\/\w+\/crew/.test(R.path)) return go(R.q.pick ? `#/s/${sid()}/crew` : `#/s/${sid()}`);
    return;
  }
  if (k === "Tab" && sheet) { const f = $$("button:not([disabled]), input, textarea, select, a[href], [tabindex='0']", sheet).filter((x) => x.offsetParent); if (!f.length) return; if (e.shiftKey && t === f[0]) { e.preventDefault(); f[f.length - 1].focus(); } else if (!e.shiftKey && t === f[f.length - 1]) { e.preventDefault(); f[0].focus(); } return; }
  if (k === "Enter" && (e.metaKey || e.ctrlKey)) { const b = t.closest(".pr-msg") ? $('[data-key="send"]') : $('[data-key="start"]') || $('[data-key="improve"]'); if (b) { e.preventDefault(); b.click(); } return; }
  if (k === "Enter" && t.dataset.edit) { e.preventDefault(); return t.blur(); }
  if (k === "Enter" && t.dataset.key === "gateWords" && t.value.trim()) return ACT.gate({ dataset: { a: "words" } });
  if (k === "Enter" && t.dataset.key === "planWords" && t.value.trim()) { t.value = ""; return toast("Sent to the orchestrator. It shows the plan again when it has changed it."); }
  // a row of the plan or a step of a role: Space lifts, arrows move, Space drops
  if (t.classList.contains("or-grip")) {
    const row = t.closest(".or-row, .ro-step"), plan = row.classList.contains("or-row"), i = +row.dataset.i, last = plan ? S.rows.length - 1 : role(R.path.split("/")[3]).steps.length - 1;
    const move = (d) => { const j = i + d; if (j < 0 || j > last) return; if (plan) { [S.rows[i], S.rows[j]] = [S.rows[j], S.rows[i]]; } else { S.struct++; } draw(); const g = $(`[data-key="${plan ? "grip" : "sgrip"}${plan ? j : i}"]`); if (g) { g.focus(); if (lifted) { lifted = g.closest(".or-row, .ro-step"); lifted.classList.add("lift"); } } say(plan ? `Step ${j + 1} of ${last + 1}` : "Moved. Not in use until you press Use them."); };
    if (k === " ") { e.preventDefault(); if (lifted) { lifted.classList.remove("lift"); lifted = null; say("Dropped"); } else { lifted = row; row.classList.add("lift"); say("Lifted. Arrow keys move it, Space drops it, Escape puts it back."); } return; }
    if ((k === "ArrowUp" || k === "ArrowDown") && (lifted || e.altKey)) { e.preventDefault(); return move(k === "ArrowUp" ? -1 : 1); }
  }
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  if (chord) { const to = { h: "#/", b: "#/brief", s: "#/sessions", p: F.prs && "#/prs", r: F.orch && "#/settings/roles", t: F.tpl && "#/brief/templates", ",": "#/settings" }[k]; chord = 0; if (to) { e.preventDefault(); go(to); } return; }
  if (k === "g") { chord = 1; setTimeout(() => { chord = 0; }, 900); return; }
  if (k === "[") return ACT.prev(); if (k === "]") return ACT.next();
  if (k === "j" || k === "k") { const rows = $$("#view [data-nav]").map((r) => r.matches("a, button") ? r : r.querySelector("a, button")).filter(Boolean); if (!rows.length) return; const i = rows.indexOf(document.activeElement); rows[Math.max(0, Math.min(rows.length - 1, i < 0 ? 0 : i + (k === "j" ? 1 : -1)))].focus(); return; }
  const need = $("[data-need]"), press = (sel) => { const b = $(sel); if (b) { e.preventDefault(); b.click(); return true; } };
  if (need && /^[1-9]$/.test(k) && !t.closest("[role=radiogroup]")) { const opts = $$("kbd", need).filter((x) => x.textContent === k).map((x) => x.closest("button, a")); if (opts[0]) { e.preventDefault(); return opts[0].click(); } const o = $$(".qa-opt", need)[+k - 1]; if (o) { e.preventDefault(); const inp = o.querySelector("input"); return inp ? inp.focus() : o.click(); } }
  if (k === "y") return press('[data-key="propYes"]') || press('[data-key="tplYes"]');
  if (k === "n" && need) return press('[data-need] [data-a="no"]');
  if (k === "f") return press('[data-key="fix"]') || press('[data-key="find"]');
  if (k === "p" && /^\/s\/s1\/crew/.test(R.path)) return go("#/s/s1/plan");
  if (k === "t") return press('[data-key="tryRole"]');
  if (k === "e") { const f = document.activeElement.closest(".ro-step, .br-part, .ro-head, .ro-cares"), x = f && f.querySelector("[data-edit], [contenteditable]"); if (x) { e.preventDefault(); x.focus(); } }
});
document.addEventListener("keyup", (e) => { if (e.key === " " && e.target.classList.contains("or-grip")) e.preventDefault(); });
window.addEventListener("hashchange", route);

// start
(() => {
  const p = new URLSearchParams(location.search);
  if (p.get("frame")) document.body.classList.add("bare");
  let theme = p.get("theme"); try { theme = theme || localStorage.getItem("mock-theme"); } catch (e) { /* file:// may refuse */ }
  setTheme(theme === "light" ? "light" : "dark");
  if (!location.hash) { applyStep(+p.get("step") || 0); history.replaceState(null, "", location.pathname + location.search + STORY[S.step].route); }
  route();
})();
