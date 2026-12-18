"use strict";
// The orchestrator's pages: its plan and your answer to it, a role's question, the team in Crew and Map, the quiet line
// under the session, Home's card for each thing that needs you, and how New session starts one.
// Everything reads GET /api/orch/<sid> (hub_orch.view) and answers through POST /api/orch/<sid>/plan, /gates/<id>,
// /runs/<id>/stop and /stop. Nothing here runs, draws or asks for anything unless the feature is on (Settings ›
// Features › Orchestrator and roles) and the session is an orchestrator's (its /api/state row carries `orch`). Off, a
// session and Home look exactly as they did before. app.js and crew.js reach it through window.hubOrch (the list is at
// the end); each of their hooks is one line that falls back to what they did before.
(() => {
  // Never assumed on: until GET /api/settings has answered (app.js's settingsData), nothing here asks for anything
  // [R4-S10]. app.js's feature() is true until then.
  const known = () => typeof settingsData !== "undefined" && !!settingsData;
  const on = () => known() && feature("orchestrator");
  // The server says itself when the switch is off (orch.off): the page's own copy of the setting may still be loading.
  const has = (s) => !!(s && s.orch) && !s.orch.off && on();
  // An orchestrator's row while the settings haven't answered: never drawn as a plain session, never answered as one
  // (a plain card's words would reach the session as chat, past the question's own answer) [R4b].
  const pending = (s) => !known() && !!(s && s.orch && !s.orch.off);
  const SID = /^[a-f0-9]{8}$/;
  // A role id, a session id, a question's id or a mark is the person's text: it never reaches Object.prototype
  // ("constructor", "__proto__", "toString"…). Plain objects keyed by one are read through own() [R4-M3].
  const own = (o, k) => (o && typeof k === "string" && Object.prototype.hasOwnProperty.call(o, k) ? o[k] : undefined);

  // ── Marks and icons ──
  // A role's 5×5 mark, the same drawings Settings › Roles shows (ui/roles.js); an unknown mark gets its name's glyph.
  const GLYPH = {
    orchestrator: "2,0 2,1 0,2 1,2 2,2 3,2 4,2 2,3 2,4",
    designer: "0,0 1,0 2,0 3,0 4,0 0,2 1,2 3,2 4,2 0,3 1,3 3,3 4,3 0,4 1,4 3,4 4,4",
    coder: "1,1 3,1 0,2 4,2 1,3 3,3 2,0 2,4",
    researcher: "1,0 2,0 0,1 3,1 0,2 3,2 1,3 2,3 3,3 4,4",
    reviewer: "4,0 4,1 3,2 0,2 2,3 1,3 1,4",
    plain: "0,0 4,0 0,4 4,4 2,2",
  };
  const roleMark = (id, size = 15, i = null) => {
    const glyph = own(GLYPH, id);
    const cells = glyph ? glyph.split(" ").map((c) => c.split(",").map(Number)) : glyphCells(id || "role");
    const el = h("span", { class: "mark role", "aria-hidden": "true", style: `width:${size}px;height:${size}px${i !== null ? `;--i:${i}` : ""}` });
    el.innerHTML = `<svg viewBox="0 0 5 5" fill="currentColor" shape-rendering="crispEdges" aria-hidden="true">${cells.map(([x, y], p) => `<rect x="${x}" y="${y}" width="1" height="1" style="--p:${p}"/>`).join("")}</svg>`;
    return el;
  };
  const markOf = (v, roleId) => { const r = ((v && v.roles) || []).find((x) => x.id === roleId); return own(GLYPH, roleId) ? roleId : (r && r.mark) || roleId; };
  const ICON = {
    grip: '<g fill="currentColor" stroke="none"><rect x="5" y="3" width="2" height="2"/><rect x="9" y="3" width="2" height="2"/><rect x="5" y="7" width="2" height="2"/><rect x="9" y="7" width="2" height="2"/><rect x="5" y="11" width="2" height="2"/><rect x="9" y="11" width="2" height="2"/></g>',
    warn: '<path d="M8 2.5 14 13H2Z"/><path d="M8 6.5v3M8 11.2v.1"/>',
    file: '<path d="M4 2.5h5l3 3v8H4Z"/><path d="M9 2.5v3h3"/>',
    check: '<path d="m3.5 8.5 3 3 6-7"/>',
    up: '<path d="M8 13V3.5M4 7.5l4-4 4 4"/>',
  };
  const icon = (name) => svg(own(ICON, name) || own(UI, name) || "");

  // ── Words ──
  const NUM = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"];
  const lower = (w) => w.toLowerCase();
  const q = (text) => `“${text}”`;
  const andList = (items) => items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
  // A time, with its day when it isn't today [R4-21]: "23:01", "yesterday 23:01", "16 Dec 23:01". In a sentence, atClock:
  // "at 23:01", "yesterday at 23:01", "on 16 Dec at 23:01".
  const dayGap = (at) => { const d = new Date(at * 1000), n = new Date(), day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(); return Math.round((day(n) - day(d)) / 86400000); };
  const hhmm = (at) => new Date(at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const clockAt = (at) => { if (!at) return ""; const g = dayGap(at); return g === 0 ? hhmm(at) : g === 1 ? `yesterday ${hhmm(at)}` : `${dayOf(at)} ${hhmm(at)}`; };
  const atClock = (at) => { if (!at) return ""; const g = dayGap(at); return g === 0 ? `at ${hhmm(at)}` : g === 1 ? `yesterday at ${hhmm(at)}` : `on ${dayOf(at)} at ${hhmm(at)}`; };
  // A reason after a colon starts in lower case, unless it starts with a name or a code ("The plan didn't load: the plan
  // store…") [R4-d].
  const lowerLead = (text) => /^[A-Z][a-z]/.test(text || "") ? text[0].toLowerCase() + text.slice(1) : text || "";
  const howLong = (secs) => { const m = Math.max(1, Math.round(secs / 60)); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min`; };
  const base = (path) => String(path || "").split("/").filter(Boolean).pop() || String(path || "");
  const the = (name) => `the ${name}`;
  const The = (name) => `The ${name}`;
  // Running text with file names in it: the names in <code>, the sentence one block (never a flex row of columns).
  // Up to four names; more are counted: "a, b, c, d and 2 more" (one "and") [R4-22].
  const withFiles = (before, all, end, most = 4) => {
    const files = all.slice(0, most), more = all.length - files.length;
    return [before, ...files.flatMap((f, i) => [i ? (i === files.length - 1 && !more ? " and " : ", ") : "", h("code", { textContent: base(f), title: f })]), more ? ` and ${more} more` : "", end];
  };
  const offline = () => hub.down || navigator.onLine === false;

  // ── One feed per session: /api/orch/<sid>, asked every 2.5 s while something on screen shows it ──
  // A session with nothing left to happen (it works alone, or every role has ended and nothing waits) isn't asked
  // again until its /api/state row says something changed: the row is read every tick anyway.
  const feeds = new Map();
  const sawApproved = new Set();  // sessions whose plan went from waiting to approved while this page was open
  const needsOf = (x) => Array.isArray(x) ? x : x ? [x] : [];
  const rowSig = (sid) => { const s = session(sid); return JSON.stringify(s && s.orch ? [s.orch, s.alive, s.state] : null); };
  const quiet = (v, sid) => {
    if (!v) return false;
    const p = v.plan || {};
    if (needsOf(v.needs).length) return false;
    if (p.state === "alone" || p.state === "refused") return true;
    if (p.state === "none") { const s = session(sid); return !(s && s.alive && s.state === "working"); }  // no plan, none being written [R4-S8]
    const runs = v.runs || [];
    return (p.state === "approved" || p.state === "stopped") && runs.length > 0 && runs.every((r) => r.end) && runs.length >= ((p.rows || []).length || 1);
  };
  const feed = (sid) => {
    let f = feeds.get(sid);
    if (f) return f;
    f = { sid, data: null, prev: null, error: "", fns: new Set(), timer: 0, busy: null, at: 0, raw: "", row: "" };
    f.load = () => {
      if (!on() || !SID.test(sid)) return Promise.resolve(null);
      if (f.busy) return f.busy;
      const row = rowSig(sid);
      f.busy = api(`/api/orch/${sid}`).then((d) => {
        const raw = JSON.stringify(d), changed = raw !== f.raw;
        if (changed) {
          const was = f.data && f.data.plan && f.data.plan.state;
          if (was === "waits" && d.plan && d.plan.state === "approved") sawApproved.add(sid);
          f.prev = f.data; f.raw = raw; f.data = d;
        }
        f.error = ""; f.at = Date.now(); f.row = row;
        return changed;
      }, (e) => { const was = f.error; f.error = e.known ? e.message : NO_ANSWER; return was !== f.error; })
        .then((changed) => { f.busy = null; f.fns.forEach((fn) => fn(f, changed)); return f.data; });
      return f.busy;
    };
    feeds.set(sid, f);
    return f;
  };
  // Paired or not changed (ui/access.js): every plan and question on screen draws again, so its answers come alive or
  // its line says why not.
  window.addEventListener("hub:access", () => { feeds.forEach((f) => f.fns.forEach((fn) => fn(f, true))); editors.forEach((ed) => ed.fns.forEach((fn) => fn(true))); });
  const watch = (sid, fn) => {
    const f = feed(sid);
    f.fns.add(fn);
    if (f.data || f.error) fn(f, true);
    if (!f.data || Date.now() - f.at > 1500) f.load();
    if (!f.timer) f.timer = setInterval(() => {
      if (!f.fns.size) { clearInterval(f.timer); f.timer = 0; return; }
      if (document.hidden || (quiet(f.data, sid) && !f.error && rowSig(sid) === f.row)) return;
      f.load();
    }, 2500);
    return () => f.fns.delete(fn);
  };

  // Each role's steps, as the session has them (GET carries them from the session's own copy, never today's role).
  const roleOf = (v, roleId) => ((v && v.roles) || []).find((r) => r.id === roleId) || null;
  const versionOf = (v, roleId) => (roleOf(v, roleId) || {}).version;
  const nameOf = (v, roleId) => (roleOf(v, roleId) || {}).name || roleId || "A role";
  const gateKind = (step) => { const g = step && step.gate; return typeof g === "object" && g ? g.kind || g.type : g; };
  const stepsOf = (v, roleId) => { const r = roleOf(v, roleId); return r && Array.isArray(r.steps) && r.steps.length ? r.steps.filter((s) => s && s.id) : null; };
  // Where a role stops for you: always, or only when its step's condition holds (`wait_if`) [R4-S7].
  const waitsAfter = (v, roleId) => { const steps = stepsOf(v, roleId); return steps ? steps.filter((s) => gateKind(s) === "wait").map((s) => ({ name: s.name || s.id, when: typeof s.wait_if === "string" ? s.wait_if.trim().replace(/\.$/, "") : "" })) : null; };
  const waitWords = (waits) => {
    const sure = waits.filter((w) => !w.when), maybe = waits.filter((w) => w.when);
    return [sure.length ? `Waits for you after ${andList(sure.map((w) => q(w.name)))}` : "", ...maybe.map((w) => `May wait for you after ${q(w.name)}, if ${lowerLead(w.when)}`)].filter(Boolean).join(". ");
  };
  // A run waits on a question you have already answered: it carries on with your answer at its next step.
  const answeredFor = (v, run) => run && run.state === "waits" && run.waits ? ((v.gates || {}).answered || []).find((g) => g.id === run.waits.gate) || null : null;
  const answerWords = (g) => { const a = (g && g.answer) || {}; return [a.choice, a.words].filter(Boolean).join(". "); };

  // ── A run, in words: its rail cell's class, its short word, and its now-line ──
  // A role that ended (stopped, not finished) with its question still open: the server refuses to resume it until you
  // answer ("Answer its question first"), so it shows as waiting for you, with its question.
  const openAskOf = (v, run) => run && run.end ? ((v.gates || {}).open || []).find((g) => g.run === run.id || (run.waits && g.id === run.waits.gate)) || null : null;
  const FIRST = "Answer its question first: your answer is what lets it go on.";
  const runWords = (v, run, prevName) => {
    const asked = openAskOf(v, run);
    if (asked) return { cls: "waits", tile: "s-waits", word: "Waits for you", now: asked.question || "Waits for your answer", ended: run.end };
    if (!run) return { cls: "", tile: "", word: prevName ? `After ${the(prevName)}` : "To come", now: prevName ? `After ${the(prevName)}` : "Not started yet" };
    const step = run.step;
    const told = answeredFor(v, run);
    if (told) return { cls: "run", tile: "s-running", word: "Carries on", now: `You answered: ${answerWords(told)}`, passing: true };
    if (run.state === "waits") return { cls: "waits", tile: "s-waits", word: "Waits for you", now: (run.waits && run.waits.question) || `Waits for your answer${step ? "" : ""}` };
    if (run.state === "working") return { cls: "run", tile: "s-running", word: step ? `Step ${step.n} of ${step.of}` : "Working", now: step ? step.name : "Working" };
    if (run.end === "finished") return { cls: "done", tile: "s-done", word: `Done${run.started && run.ended ? ` · ${howLong(run.ended - run.started)}` : ""}`, now: run.handed && run.handed.length ? "" : "Finished" };
    if (run.end === "not finished") return { cls: "bad", tile: "s-bad", word: "Not finished", now: `Ended without a report${step ? ` at ${q(step.name)}` : ""}. Nothing is marked done.` };
    if (run.end === "stopped when the session closed") return { cls: "bad", tile: "s-stop", word: "Stopped", now: `Stopped when the session closed. Its work so far is kept${run.worktree && run.worktree.branch ? " on its branch" : ""}.` };
    if (run.end === "stopped") return { cls: "bad", tile: "s-stop", word: "Stopped", now: `${run.stopped_by === "person" ? "You stopped it" : "Stopped"}. Its work so far is kept${run.worktree && run.worktree.branch ? " on its branch" : ""}.` };
    return { cls: "", tile: "", word: run.end || run.state || "", now: run.end || "" };
  };
  // The small step line: one square per step (done, in hand, waits, not finished, to come) and a bar after each step
  // that waits for you. Without the role's steps it is the squares alone, from what the run says.
  const stepLine = (v, run, roleId, label) => {
    const steps = stepsOf(v, roleId);
    const done = new Set(((run && run.steps) || []).map((s) => s.id));
    const total = steps ? steps.length : (run && run.of) || 0;
    if (!total) return null;
    const cells = [];
    for (let i = 0; i < total; i++) {
      const id = steps ? steps[i].id : null;
      const isDone = id ? done.has(id) : i < done.size;
      const inHand = run && run.step && (id ? run.step.id === id : run.step.n === i + 1);
      const cls = isDone ? "d" : inHand && run.state === "working" ? "n" : inHand && run.end === "not finished" ? "x" : "";
      cells.push(h("i", { class: cls }));
      if (steps && gateKind(steps[i]) === "wait" && i < total - 1) {
        const waiting = run && run.state === "waits" && !answeredFor(v, run) && run.waits && run.waits.gate && isDone && !(id && run.step && run.step.id === id) && (run.step ? steps.findIndex((s) => s.id === run.step.id) === i + 1 : i === total - 1);
        cells.push(h("b", { class: waiting ? "w" : "" }));
      }
    }
    return h("span", { class: "or-steps", role: "img", "aria-label": label || `${countOf(total, "step")}` }, cells);
  };

  // Plan rows: which come at the same time (they share a number), from each row's `after` (row numbers, from 1).
  const levels = (rows) => {
    const memo = new Map();
    const level = (n, seen = new Set()) => {
      if (memo.has(n)) return memo.get(n);
      if (seen.has(n)) return 1;
      seen.add(n);
      const after = ((rows[n - 1] || {}).after || []).filter((a) => a >= 1 && a <= rows.length && a !== n);
      const out = after.length ? 1 + Math.max(...after.map((a) => level(a, seen))) : 1;
      memo.set(n, out);
      return out;
    };
    return rows.map((_, i) => level(i + 1));
  };
  const planTitle = (rows) => {
    if (!rows.length) return "No roles";
    const steps = Math.max(...stepsFrom(rows)), same = steps < rows.length;
    if (rows.length === 1) return `${NUM[1]} role`;
    if (!same) return `${NUM[rows.length] || rows.length} roles, one after another`;
    if (steps === 1) return `${NUM[rows.length] || rows.length} roles, all at the same time`;
    return `${NUM[rows.length] || rows.length} roles in ${steps} steps`;
  };
  const ROW_KEYS = ["role", "does", "touches", "reads", "done", "after", "worktree"];
  const cleanRow = (r) => Object.fromEntries(ROW_KEYS.filter((k) => r[k] !== undefined).map((k) => [k, r[k]]));
  // While you change a plan, the order on screen is the order that runs [98]: each row's step, rising from the top; rows
  // side by side in one step run at the same time. `after` is written back from the steps, so the plan sent is the plan
  // seen. A plan as the orchestrator wrote it is read as its runs of equal levels.
  const stepsFrom = (rows) => { let n = 0, last = null; return levels(rows).map((l) => { if (l !== last) { n += 1; last = l; } return n; }); };
  const renumber = (st) => { const seen = new Map(); return st.map((x) => { if (!seen.has(x)) seen.set(x, seen.size + 1); return seen.get(x); }); };
  const setSteps = (rows, st) => { const n = renumber(st); rows.forEach((r, k) => { r.after = n[k] > 1 ? n.map((x, j) => x === n[k] - 1 ? j + 1 : 0).filter(Boolean) : []; }); return n; };
  // The same role twice in a plan is told apart by its step: "the Coder of step 4".
  const whoIn = (v, rows, i, st) => { const r = rows[i] || {}, name = nameOf(v, r.role); return rows.filter((x) => x.role === r.role).length > 1 ? `${name} of step ${(st || stepsFrom(rows))[i]}` : name; };
  // Two rows of one step may both touch the same files: said at once while you change the plan (hub_plan.overlaps).
  const normPath = (p) => String(p || "").trim().replace(/^\.\//, "").replace(/\/+$/, "");
  const within = (a, b) => a === b || !b || a.startsWith(`${b}/`);
  const overlapsOf = (rows) => {
    const st = stepsFrom(rows), out = [];
    rows.forEach((a, i) => rows.forEach((b, j) => {
      if (j <= i || st[i] !== st[j]) return;
      const paths = new Set();
      (a.touches || []).forEach((p) => (b.touches || []).forEach((q) => { const x = normPath(p), y = normPath(q); if (within(x, y) || within(y, x)) { paths.add(p); paths.add(q); } }));
      if (paths.size) out.push({ rows: [i + 1, j + 1], roles: [a.role, b.role], paths: [...paths].sort() });
    }));
    return out;
  };

  // ── Moments: each plays once, when the thing happens on this screen, never on a poll or a redraw ──
  // `first` is "this happened, once, on this page" (also what is said aloud); `once` is that and motion allowed.
  const played = new Set();
  const first = (key) => { if (played.has(key)) return false; played.add(key); return true; };
  const once = (key) => first(key) && !stillMotion();
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k) => { try { localStorage.setItem(k, "1"); } catch { /* private mode: this page remembers */ } } };
  const answeredNow = new Map();  // gate or plan → { words, at }: what you just answered here, said at once and once
  // The line that says what you answered: one element per answer for as long as the page is open, so a redraw moves
  // it and never builds it again; the gate parts on its first showing only, and focus can be sent to it.
  const saidEls = new Map();
  const saidLine = (key, place, text, ...more) => {
    let kept = saidEls.get(`${key}@${place}`);
    if (!kept) {
      const words = h("span", { dir: "auto" });
      const bar = h("span", { class: "or-gatebar open", "aria-hidden": "true" });
      const el = h("p", { class: "or-said", role: "status", tabindex: "-1", "data-said": key }, bar, words);
      kept = { el, words, text: null };
      saidEls.set(`${key}@${place}`, kept);
      if (answeredNow.has(key) && once(`open:${key}`)) {
        bar.classList.add("m-open"); el.classList.add("m-answered");
        setTimeout(() => { bar.classList.remove("m-open"); el.classList.remove("m-answered"); }, 600);
      }
    }
    const sig = JSON.stringify([text, more.map((m) => m && (m.textContent || m))]);
    if (kept.text !== sig) { kept.text = sig; fill(kept.words, text, ...more); }
    return kept.el;
  };
  // Focus goes to the answered line once it is drawn (after Approve, after an answer), when it was in what was answered
  // or had dropped to the page.
  const focusSaid = (key, from) => setTimeout(() => requestAnimationFrame(() => {
    const a = document.activeElement;
    if (from && a && a !== document.body && from.isConnected && !from.contains(a)) return;
    // Where it was answered first (the sheet over Crew, over a conversation that also draws it); an open sheet is
    // modal, so nothing behind it can take the focus.
    const scope = (from && from.isConnected && from) || document.querySelector("dialog.or-sheet[open]") || document;
    const all = [...scope.querySelectorAll(`.or-said[data-said="${CSS.escape(key)}"]`), ...document.querySelectorAll(`.or-said[data-said="${CSS.escape(key)}"]`)];
    const el = all.find((x) => x.offsetParent && !x.closest("[inert]") && (!document.querySelector("dialog[open]:modal") || x.closest("dialog[open]")));
    if (el) el.focus({ preventScroll: false });
  }), 0);
  // Bring a block fully into view in whatever scrolls it, above anything stuck over that scroller's foot (the composer,
  // the plan's own action row) [M15].
  const intoView = (el) => requestAnimationFrame(() => {
    if (!el || !el.isConnected) return;
    let box = el.parentElement;
    while (box && box !== document.body && !(box.scrollHeight > box.clientHeight + 1 && /(auto|scroll)/.test(getComputedStyle(box).overflowY))) box = box.parentElement;
    const r = el.getBoundingClientRect();
    const view = box && box !== document.body ? box.getBoundingClientRect() : { top: 0, bottom: window.innerHeight };
    let bottom = Math.min(view.bottom, window.innerHeight);
    const pane = el.closest(".pane, dialog, .hm-needs, #view");
    const dock = pane && pane.querySelector(".chat-dock, .chat-input, .composer");
    if (dock && dock.offsetParent && !el.contains(dock)) { const d = dock.getBoundingClientRect(); if (d.top < bottom && d.bottom > r.top) bottom = Math.min(bottom, d.top); }
    const top = Math.max(view.top, 0);
    const by = r.bottom > bottom - 8 ? Math.min(r.bottom - bottom + 12, r.top - top - 8) : r.top < top ? r.top - top - 8 : 0;
    if (!by) return;
    if (box && box !== document.body) box.scrollTop += by; else window.scrollBy(0, by);
  });

  // ── The rule for every draw a poll asks for [R4-M1]: it draws only when what it shows changed (each draw keeps a
  // signature of its data); never while you type in it, while a confirmation in it is open, or while a control in it is
  // pressed (between press and release, so the release lands on what you pressed); what it owes is drawn when you let
  // go or leave. A field you typed in is one element for as long as its box lives, so a redraw moves it, never empties
  // it. And a redraw leaves in place what didn't change, so the focus stays where it is and is never announced again.
  let pressedEl = null;
  const afterPress = new Set();
  const pressOn = (el) => { pressedEl = el; };
  const pressOff = () => {
    if (!pressedEl) return;
    pressedEl = null;
    setTimeout(() => { const due = [...afterPress]; afterPress.clear(); due.forEach((fn) => fn()); }, 0);  // after the click the release makes
  };
  window.addEventListener("pointerdown", (e) => pressOn(e.target), true);
  ["pointerup", "pointercancel"].forEach((name) => window.addEventListener(name, pressOff, true));
  window.addEventListener("blur", pressOff);
  window.addEventListener("keydown", (e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat && e.target.closest && e.target.closest("button, [role=radio], [role=menuitemradio]")) pressOn(e.target); }, true);
  window.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") pressOff(); }, true);
  const busyIn = (box) => { const a = document.activeElement; return !!((box.contains(a) && (isTyping(a) || a.closest(".or-confirm"))) || (pressedEl && box.contains(pressedEl))); };
  // A draw held back: done when the press ends or the focus leaves the box. `fn` draws again (it checks busyIn itself).
  const owe = (box, fn) => { afterPress.add(fn); if (!box.dataset.owes) { box.dataset.owes = "1"; box.addEventListener("focusout", () => setTimeout(fn, 0)); } };
  // Put the box's children in place: what stays is never taken out (so it keeps the focus), what goes is removed, what
  // is new is put in where it belongs.
  const settle = (box, kids) => {
    const want = clean(kids).map((k) => (typeof k === "string" || typeof k === "number" ? document.createTextNode(String(k)) : k));
    const keep = new Set(want);
    [...box.childNodes].forEach((n) => { if (!keep.has(n)) n.remove(); });
    want.forEach((n, i) => { if (box.childNodes[i] !== n) box.insertBefore(n, box.childNodes[i] || null); });
  };
  // Keep a box's focus when it is refilled: where it was if that is still there, else by data-key or data-said, else the
  // newest line that says what happened, else `fallback` (a heading): never the page.
  // `had`: what had the focus when the draw began (taken before the new children were built, since building can move a
  // kept element, and its focus, out of the box).
  const focusIn = (box) => { const a = document.activeElement; return a && a !== box && box.contains(a) ? a : null; };
  const refillKeep = (box, ...kids) => {
    const opts = kids.length && kids[kids.length - 1] && (kids[kids.length - 1].fallback || "had" in kids[kids.length - 1]) ? kids.pop() : {};
    const fallback = opts.fallback || null;
    const a = "had" in opts ? opts.had : focusIn(box), mine = !!a && a.dataset;
    const key = mine && a.dataset.key ? `[data-key="${CSS.escape(a.dataset.key)}"]` : mine && a.dataset.said ? `[data-said="${CSS.escape(a.dataset.said)}"]` : "";
    const scroll = box.scrollTop;
    settle(box, kids);
    if (scroll && box.scrollTop !== scroll) box.scrollTop = scroll;
    if (!mine || box.contains(document.activeElement) && document.activeElement !== box) return;
    if (a.isConnected && box.contains(a) && a.offsetParent) { a.focus({ preventScroll: true }); return; }
    const again = key && box.querySelector(key);
    if (again) { again.focus({ preventScroll: true }); return; }
    // What had the focus is gone (Approve, once the plan is approved; an option, once answered): the newest line that
    // says what happened takes it, so it never drops to the page [M7].
    const said = [...box.querySelectorAll(".or-said[tabindex]")].filter((x) => x.offsetParent).pop();
    const to = said || (fallback && fallback());
    if (to) to.focus({ preventScroll: true });
  };

  // ── The plan: what you change stays here while you change it, whatever the polls bring ──
  const editors = new Map();
  const editorOf = (sid) => {
    let ed = editors.get(sid);
    if (!ed) { ed = { sid, version: 0, rows: [], dirty: false, open: -1, lifted: -1, liftFrom: -1, note: "", stale: "", newer: 0, said: "", sending: "", removed: null, fns: new Set() }; editors.set(sid, ed); }
    return ed;
  };
  // What you changed is kept for this tab, per session and plan version, until it is approved or dropped [R4-S6]: the hub
  // has no way yet to save rows without approving them (POST /api/orch/<sid>/plan takes approve, alone or say), so the
  // plan says "Not saved yet: it goes with Approve".
  const editKey = (sid, version) => `orch.edit.${sid}.${version}`;
  const keepEdit = (ed) => { if (!ed.version || ed.version < 1) return; try { sessionStorage.setItem(editKey(ed.sid, ed.version), JSON.stringify(ed.rows)); } catch { /* kept while the page is open */ } };
  const dropEdit = (ed, version) => { try { sessionStorage.removeItem(editKey(ed.sid, version || ed.version)); } catch { /* nothing kept */ } };
  const keptEdit = (sid, version) => { try { const rows = JSON.parse(sessionStorage.getItem(editKey(sid, version)) || "null"); return Array.isArray(rows) && rows.every((r) => r && typeof r === "object" && typeof r.role === "string") ? rows : null; } catch { return null; } };
  const sync = (ed, v) => {
    const plan = v.plan || {};
    if (ed.version === plan.version) return;
    if (ed.dirty && ed.version) { ed.newer = plan.version; return; }
    const kept = plan.state === "waits" ? keptEdit(ed.sid, plan.version) : null;
    ed.version = plan.version; ed.rows = kept || JSON.parse(JSON.stringify(plan.rows || [])); ed.dirty = !!kept; ed.open = -1; ed.lifted = -1; ed.newer = 0;
  };
  const changed = (ed) => { ed.dirty = true; keepEdit(ed); ed.fns.forEach((fn) => fn()); };
  const roleChoices = (v) => (v.roles || []).filter((r) => r.id);

  // One row of the plan. `can`: it can still be changed (the plan waits for you). `st`: each row's step.
  const planRow = (sid, v, ed, r, i, can, st, warns) => {
    const name = nameOf(v, r.role), open = can && ed.open === i, many = st.filter((x) => x === st[i]).length > 1;
    const waits = waitsAfter(v, r.role);
    const steps = st.length ? Math.max(...st) : 0;
    const facts = h("dl", { class: "or-facts" },
      (r.touches || []).length ? h("div", {}, h("dt", { textContent: "May touch" }), h("dd", {}, (r.touches || []).flatMap((p, k) => [k ? ", " : "", h("code", { textContent: p })]))) : h("div", {}, h("dt", { textContent: "May touch" }), h("dd", { textContent: "Nothing" })),
      r.done ? h("div", {}, h("dt", { textContent: "Done means" }), h("dd", { textContent: r.done })) : null,
      waits && waits.length ? h("div", { class: "wait" }, h("dt", { class: "sr-only", textContent: "Where it stops" }), h("dd", { textContent: waitWords(waits) })) : null,
      r.worktree ? h("div", {}, h("dd", { textContent: "Its own worktree" })) : null,
      many ? h("div", {}, h("dd", { textContent: "At the same time" })) : null);
    // On a phone the handle is a ⋯ that opens the edit (moving is done there); at a desk it drags, Enter opens it.
    const who = whoIn(v, ed.rows, i, st);
    const grip = can ? h("button", { type: "button", class: "or-grip", "data-key": `grip:${i}`, "aria-expanded": open ? "true" : "false",
      "aria-label": phone.matches ? `Change ${the(who)}'s row` : `${who}, step ${st[i]} of ${steps}. Enter changes it, Space lifts it to move`, title: phone.matches ? "Change or move it" : "Drag to move. Enter changes it",
      onclick: () => { if (ed.dragged) { ed.dragged = false; return; } toggleEdit(ed, i); },
      onkeydown: (e) => gripKey(ed, i, e), onkeyup: (e) => { if (e.key === " ") e.preventDefault(); },
      onpointerdown: (e) => dragStart(ed, i, e) }, icon(phone.matches ? "dots" : "grip")) : h("span");
    const edit = open ? editBox(v, ed, r, i, st) : null;
    return h("li", { class: `or-row${can ? " can" : ""}${many ? " tog" : ""}${ed.lifted === i ? " lift" : ""}`, "data-i": i },
      h("span", { class: "or-n", "aria-hidden": "true", textContent: st[i] }),
      // A role's name opens the role, except on a phone, where a 20 px link is no target: the role opens from its edit.
      h("span", { class: "or-who" }, roleMark(markOf(v, r.role), 15), phone.matches ? h("span", { class: "t", textContent: name }) : h("a", { class: "t", href: `#/settings/roles/${encodeURIComponent(r.role)}`, title: "Open the role", textContent: name })),
      h("div", { class: "or-does" }, h("p", { class: r.does ? "" : "empty-does", dir: "auto", textContent: r.does || "Say what it does." }), open ? null : facts),
      grip, warns, edit);
  };
  let editSeq = 0;
  const editBox = (v, ed, r, i, st) => {
    const id = `${ed.sid}-${i}-${++editSeq}`;  // the same row may be open in the conversation and in the sheet: each label finds its own field
    const set = (key, value) => { ed.rows[i][key] = value; ed.dirty = true; keepEdit(ed); };
    const roleSel = h("select", { class: "inp", id: `pe-r-${id}`, "data-key": `pe-role:${i}`, onchange: (e) => { set("role", e.target.value); changed(ed); } },
      roleChoices(v).map((x) => h("option", { value: x.id, selected: x.id === r.role, textContent: x.name || x.id })));
    const does = h("textarea", { class: "inp", id: `pe-d-${id}`, rows: 2, "data-key": `pe-does:${i}`, maxLength: 400, value: r.does || "", oninput: (e) => set("does", e.target.value) });
    const touch = h("input", { class: "inp mono", type: "text", id: `pe-t-${id}`, "data-key": `pe-touch:${i}`, value: (r.touches || []).join(", "), spellcheck: false, autocapitalize: "off", placeholder: "Folders, by commas", oninput: (e) => set("touches", e.target.value.split(/[,\n]/).map((x) => x.trim()).filter(Boolean)), onchange: () => changed(ed) });
    const done = h("input", { class: "inp", type: "text", id: `pe-o-${id}`, "data-key": `pe-done:${i}`, maxLength: 400, value: r.done || "", oninput: (e) => set("done", e.target.value) });
    const together = i > 0 ? h("label", { class: "or-together" }, h("input", { type: "checkbox", "data-key": `pe-same:${i}`, checked: st[i] === st[i - 1], onchange: (e) => sameTime(ed, i, e.target.checked) }), "At the same time as the row above") : null;
    return h("div", { class: "or-edit", role: "group", "aria-label": `Change ${the(nameOf(v, r.role))}'s row`, onkeydown: (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeEdit(ed, true); } } },
      h("label", { for: roleSel.id, textContent: "Role" }), roleSel,
      h("label", { for: does.id, textContent: "What it does" }), does,
      h("label", { for: touch.id, textContent: "May touch" }), touch,
      h("label", { for: done.id, textContent: "Done means" }), done,
      together,
      h("div", { class: "or-edit-acts" },
        h("button", { type: "button", class: "btn", "data-key": `pe-up:${i}`, disabled: i === 0, textContent: "Move up", onclick: () => move(ed, i, -1, true) }),
        h("button", { type: "button", class: "btn", "data-key": `pe-down:${i}`, disabled: i === ed.rows.length - 1, textContent: "Move down", onclick: () => move(ed, i, 1, true) }),
        h("button", { type: "button", class: "btn", "data-key": `pe-remove:${i}`, textContent: "Remove", onclick: () => remove(ed, i, v) }),
        phone.matches ? h("a", { class: "rv-link", href: `#/settings/roles/${encodeURIComponent(r.role)}`, textContent: "Open the role" }) : null,
        h("button", { type: "button", class: "btn primary", "data-key": `pe-done-btn:${i}`, textContent: "Done", onclick: () => closeEdit(ed, true) })));
  };
  // The element with that key where the person is: in the open sheet if there is one (the conversation behind it draws
  // the same plan, with the same keys), else the first one shown; a disabled one hands over to `instead`.
  const byKey = (key, ...instead) => {
    const sel = `[data-key="${CSS.escape(key)}"]`, sheetOpen = document.querySelector("dialog.or-sheet[open]");
    const el = (sheetOpen && sheetOpen.querySelector(sel)) || [...document.querySelectorAll(sel)].find((x) => x.offsetParent && !x.closest("[inert]")) || document.querySelector(sel);
    return el && el.disabled && instead.length ? byKey(...instead) : el;
  };
  const focusKey = (key, ...instead) => requestAnimationFrame(() => { const el = byKey(key, ...instead); if (el) el.focus({ preventScroll: false }); });
  // An edit opens in view: the whole of it, its Done included, above the composer and the plan's own action row.
  const openInView = (key, ...instead) => requestAnimationFrame(() => { const el = byKey(key, ...instead); if (!el) return; el.focus({ preventScroll: true }); intoView(el.closest(".or-edit")); });
  const toggleEdit = (ed, i) => { if (ed.open === i) return closeEdit(ed, true); ed.open = i; ed.lifted = -1; ed.fns.forEach((fn) => fn(true)); openInView(`pe-role:${i}`); };
  const closeEdit = (ed, focus) => { const i = ed.open; ed.open = -1; ed.fns.forEach((fn) => fn(true)); if (focus && i >= 0) focusKey(`grip:${i}`); };
  const sayStep = (ed, j) => { const v = feed(ed.sid).data || { roles: [] }, st = stepsFrom(ed.rows); say(`${whoIn(v, ed.rows, j, st)} is now step ${st[j]} of ${Math.max(...st)}`); };
  // A move changes when the role runs [98]: landing between two rows of one step it joins that step; anywhere else it
  // is a step of its own, and the numbers after it count on.
  const reorder = (ed, from, to) => {
    const st = stepsFrom(ed.rows);
    const [row] = ed.rows.splice(from, 1); st.splice(from, 1);
    ed.rows.splice(to, 0, row);
    const above = st[to - 1], below = st[to];
    st.splice(to, 0, above !== undefined && above === below ? above : (above !== undefined ? above : 0) + 0.5);
    setSteps(ed.rows, st);
  };
  const move = (ed, i, by, fromEdit) => {
    const j = i + by;
    if (j < 0 || j >= ed.rows.length) return;
    reorder(ed, i, j);
    if (ed.open === i) ed.open = j;
    if (ed.lifted === i) ed.lifted = j;
    changed(ed);
    ed.fns.forEach((fn) => fn(true));
    sayStep(ed, j);
    if (fromEdit) openInView(`pe-${by < 0 ? "up" : "down"}:${j}`, `pe-${by < 0 ? "down" : "up"}:${j}`, `pe-done-btn:${j}`); else focusKey(`grip:${j}`);  // at the top or the bottom its own button is disabled: the other one
  };
  // "At the same time as the row above": the row joins the step above it, or, unticked, starts a step of its own there.
  const sameTime = (ed, i, on) => {
    const st = stepsFrom(ed.rows);
    if (on) st[i] = st[i - 1];
    else { const was = st[i]; for (let k = i; k < st.length && st[k] === was; k++) st[k] = was + 0.5; }
    setSteps(ed.rows, st);
    changed(ed);
    ed.fns.forEach((fn) => fn(true));
    sayStep(ed, i);
    focusKey(`pe-same:${i}`);
  };
  const remove = (ed, i, v) => {
    const before = JSON.parse(JSON.stringify(ed.rows));
    const st = stepsFrom(ed.rows), who = whoIn(v, ed.rows, i, st);
    ed.rows.splice(i, 1); st.splice(i, 1);
    setSteps(ed.rows, st);
    ed.open = -1; ed.lifted = -1;
    ed.removed = { rows: before, at: i };
    changed(ed);
    ed.fns.forEach((fn) => fn(true));
    toast(`${The(who)} taken out of the plan. Add a role brings it back.`);
    toastEl.append(h("button", { type: "button", class: "btn", "data-key": "plan-undo", textContent: "Undo", onclick: () => { undoRemove(ed); toastEl.classList.remove("show"); } }));
    say(`Took ${the(who)} out of the plan.`);
    focusKey(ed.rows[Math.min(i, ed.rows.length - 1)] ? `grip:${Math.min(i, ed.rows.length - 1)}` : "plan-add");
  };
  const undoRemove = (ed) => {
    const r = ed.removed;
    if (!r) return;
    ed.removed = null;
    ed.rows = r.rows;
    changed(ed);
    ed.fns.forEach((fn) => fn(true));
    say("Put back");
    focusKey(`grip:${Math.min(r.at, ed.rows.length - 1)}`);
  };
  const addRole = (ed, v) => {
    if (ed.rows.length >= 12) { say("A plan has at most 12 rows."); return; }
    const used = new Set(ed.rows.map((r) => r.role));
    const pick = roleChoices(v).find((r) => !used.has(r.id)) || roleChoices(v)[0];
    if (!pick) { say("This session has no roles to add."); return; }
    const st = stepsFrom(ed.rows);
    ed.rows.push({ role: pick.id, does: "", touches: [], done: "", after: [] });
    st.push((st.length ? Math.max(...st) : 0) + 1);  // a step of its own, last; "At the same time" joins the one above
    setSteps(ed.rows, st);
    ed.open = ed.rows.length - 1; ed.lifted = -1;
    changed(ed);
    ed.fns.forEach((fn) => fn(true));
    openInView(`pe-role:${ed.open}`);
  };
  // Space lifts a row, the arrows move it, Space drops it, Escape puts it back; ⌥↑ ⌥↓ move it without lifting.
  const gripKey = (ed, i, e) => {
    if (e.key === " ") {
      e.preventDefault(); e.stopPropagation();
      if (ed.lifted === i) { ed.lifted = -1; ed.liftFrom = -1; ed.liftRows = null; ed.fns.forEach((fn) => fn(true)); say("Dropped"); focusKey(`grip:${i}`); }
      else { ed.open = -1; ed.lifted = i; ed.liftFrom = i; ed.liftRows = JSON.parse(JSON.stringify(ed.rows)); ed.fns.forEach((fn) => fn(true)); say("Lifted. Arrow keys move it, Space drops it, Escape puts it back."); focusKey(`grip:${i}`); }
      return;
    }
    if ((e.key === "ArrowUp" || e.key === "ArrowDown") && (ed.lifted === i || e.altKey)) { e.preventDefault(); e.stopPropagation(); move(ed, i, e.key === "ArrowUp" ? -1 : 1, false); return; }
    if (e.key === "Escape" && ed.lifted === i) {
      e.preventDefault(); e.stopPropagation();
      const back = ed.liftFrom; ed.lifted = -1;
      if (ed.liftRows && back !== i) { ed.rows = ed.liftRows; changed(ed); }  // back where it was, in the step it had
      ed.liftFrom = -1; ed.liftRows = null; ed.fns.forEach((fn) => fn(true)); say("Put back where it was"); focusKey(`grip:${back >= 0 ? back : i}`);
      return;
    }
    if (e.key === "Escape" && ed.open >= 0) { e.preventDefault(); e.stopPropagation(); closeEdit(ed, true); }
  };
  // A mouse drags a row by its handle; a click without a move opens it. On touch the handle is a "more" button.
  const dragStart = (ed, i, e) => {
    if (e.pointerType === "touch" || e.button !== 0) return;
    const list = e.currentTarget.closest(".or-rows"), startY = e.clientY;
    let over = i, moved = false;
    const rowsEls = () => [...list.children];
    const onMove = (ev) => {
      if (!moved && Math.abs(ev.clientY - startY) < 5) return;
      moved = true;
      rowsEls().forEach((el, k) => { el.classList.toggle("drag", k === i); el.classList.remove("over"); });
      over = rowsEls().findIndex((el) => { const r = el.getBoundingClientRect(); return ev.clientY < r.top + r.height / 2; });
      if (over < 0) over = rowsEls().length;
      const target = rowsEls()[over];
      if (target && over !== i && over !== i + 1) target.classList.add("over");
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove); window.removeEventListener("pointerup", onUp);
      rowsEls().forEach((el) => el.classList.remove("drag", "over"));
      if (!moved) return;
      ed.dragged = true;
      const to = over > i ? over - 1 : over;
      if (to !== i && to >= 0 && to < ed.rows.length) { reorder(ed, i, to); changed(ed); ed.fns.forEach((fn) => fn(true)); sayStep(ed, to); focusKey(`grip:${to}`); }
      setTimeout(() => { ed.dragged = false; }, 0);
    };
    window.addEventListener("pointermove", onMove); window.addEventListener("pointerup", onUp);
  };

  // What the plan's warnings say: a skill that isn't installed, and two rows that may touch the same files at once.
  const warningsFor = (v, ed, i, r) => {
    const out = [];
    const missing = ((v.plan || {}).missing || []).filter((m) => m && m.role === r.role && ed.rows.findIndex((x) => x.role === r.role) === i);
    missing.forEach((m) => out.push(h("div", { class: "or-warn" }, icon("warn"), h("span", {}, `${The(nameOf(v, m.role))} names the skill `, h("code", { textContent: m.skill }), ", which isn't installed on this Mac. It would start without it and say nothing. ", h("a", { class: "rv-link", href: `#/settings/roles/${encodeURIComponent(m.role)}`, textContent: "Open the role" })))));
    (ed.dirty ? overlapsOf(ed.rows) : (v.plan || {}).overlaps || []).filter((o) => o.rows && o.rows[1] === i + 1).forEach((o) => {
      const [a, b] = (o.roles || []).map((x) => nameOf(v, x));
      out.push(h("div", { class: "or-warn" }, icon("warn"), h("span", {}, `${The(a)} and ${the(b)} may both touch `, (o.paths || []).flatMap((p, k) => [k ? ", " : "", h("code", { textContent: p })]), ". Two roles never edit the same files at once: change one of them, or let them run one after another.")));
    });
    return out;
  };

  // The person's answers to the plan. Each sends what is on screen, with the version it was read at.
  const post = (sid, path, body) => api(`/api/orch/${sid}/${path}`, body);
  // Not paired, with the protection on (ui/access.js): an answer does nothing, and the focus goes to the line that says why.
  const unpairedHere = (within) => !!(window.hubAccess && hubAccess.keyBlocked(within));
  const approve = async (sid) => {
    const ed = editorOf(sid), f = feed(sid);
    if (ed.sending || unpairedHere(document.activeElement && document.activeElement.closest(".or-plan, .hm-sheet, dialog, .or-ask"))) return;
    if (offline()) { ed.note = "offline"; ed.fns.forEach((fn) => fn(true)); return; }
    if (!ed.rows.length) { ed.note = "The plan has no roles. Add one, or choose Work alone instead."; ed.fns.forEach((fn) => fn(true)); say(ed.note); return; }
    const blank = ed.rows.findIndex((r) => !(r.does || "").trim());
    if (blank >= 0) { ed.note = `Say what ${the(nameOf(f.data || {}, ed.rows[blank].role))} does, in row ${blank + 1}.`; ed.open = blank; ed.fns.forEach((fn) => fn(true)); focusKey(`pe-does:${blank}`); return; }
    const from = document.activeElement && document.activeElement.closest && document.activeElement.closest(".or-plan");
    ed.open = -1; ed.sending = "approve"; ed.note = ""; ed.stale = ""; ed.fns.forEach((fn) => fn(true));
    let ok = false;
    try {
      await post(sid, "plan", { action: "approve", version: ed.version, roles: ed.rows.map(cleanRow) });
      dropEdit(ed); ed.dirty = false; ed.version = 0; ok = true;
      answeredNow.set(`plan:${sid}`, { words: "approve", at: Date.now() });
      sawApproved.add(sid);
      say("Plan approved. The orchestrator starts the roles.");
    } catch (e) { failed(ed, e); }
    finally { ed.sending = ""; await f.load(); ed.fns.forEach((fn) => fn(true)); tick(); if (ok) focusSaid(`plan:${sid}`, from); }
  };
  const alone = async (sid) => {
    const ed = editorOf(sid), f = feed(sid);
    if (ed.sending || unpairedHere(document.activeElement && document.activeElement.closest(".or-plan, .hm-sheet, dialog, .or-ask"))) return;
    if (offline()) { ed.note = "offline"; ed.fns.forEach((fn) => fn(true)); return; }
    const from = document.activeElement && document.activeElement.closest && document.activeElement.closest(".or-plan");
    ed.sending = "alone"; ed.note = ""; ed.fns.forEach((fn) => fn(true));
    let ok = false;
    try { await post(sid, "plan", { action: "alone", version: ed.version }); dropEdit(ed); ed.dirty = false; ok = true; answeredNow.set(`plan:${sid}`, { words: "alone", at: Date.now() }); say("The orchestrator works alone. Nothing else was started."); }
    catch (e) { failed(ed, e); }
    finally { ed.sending = ""; await f.load(); ed.fns.forEach((fn) => fn(true)); tick(); if (ok) focusSaid(`plan:${sid}`, from); }
  };
  const sayChange = async (sid, input) => {
    if (unpairedHere(input.closest(".or-plan, .hm-sheet, dialog, .or-ask"))) return;
    const ed = editorOf(sid), f = feed(sid), words = input.value.trim();
    if (!words || ed.sending) { if (!words) input.focus(); return; }
    if (offline()) { ed.note = "offline"; ed.fns.forEach((fn) => fn(true)); return; }
    ed.sending = "say"; ed.fns.forEach((fn) => fn(true));
    try { await post(sid, "plan", { action: "say", version: ed.version, words }); input.value = ""; try { sessionStorage.removeItem(`orch.words.${sid}`); } catch { /* nothing kept */ } ed.said = "Sent to the orchestrator. It shows you the plan again when it has changed it."; say(ed.said); }
    catch (e) { failed(ed, e); }
    finally { ed.sending = ""; await f.load(); ed.fns.forEach((fn) => fn(true)); }
  };
  const failed = (ed, e) => {
    if (/changed since you looked/i.test(e.message || "")) { ed.stale = e.message; dropEdit(ed); ed.dirty = false; ed.version = -1; ed.open = -1; say(e.message); return; }
    ed.note = e.message === NO_ANSWER ? "offline" : e.message;
    say(ed.note === "offline" ? "You're offline." : ed.note);
  };

  // ── Changed outside the hub [109]: the hub found something other than the person changed this session's decisions
  // or files, and put its own back. A note per change in the conversation; one warning above the plan in Crew and in
  // the plan's sheet, with the list behind "What changed". Never on Home or in the session's line. ──
  const outsideOpen = new Set();  // sessions whose "What changed" list is open: kept across redraws
  const outsideSeen = new Map();  // sid → how many changes the page knew at its first look; later ones are announced
  const outsideOf = (v) => (Array.isArray(v && v.outside) ? v.outside : []).filter((x) => x && x.at);
  const outsideSplit = (x) => { const m = /^([\w.-]+):\s*(.*)$/.exec(x.what || ""); return m ? [m[1], m[2]] : [x.file || "", x.what || ""]; };
  const outsideWarn = (sid, v, redraw) => {
    const list = outsideOf(v);
    if (!list.length) return null;
    const last = list[list.length - 1], open = outsideOpen.has(sid);
    return h("div", { class: "or-warn or-outside", "data-key": "outside-warn" }, icon("warn"),
      // The sentence and its button are one run of text, so the space between them is kept [R4-b].
      h("div", {}, h("span", {}, `Changed outside the hub${list.length > 1 ? `, ${countOf(list.length, "time")}, last` : ""} ${atClock(last.at)}: not your approval. The hub put its own record back. `,
        h("button", { type: "button", class: "rv-link", "data-key": "outside-what", "aria-expanded": open ? "true" : "false", textContent: "What changed",
          onclick: () => { if (open) outsideOpen.delete(sid); else outsideOpen.add(sid); redraw(); focusKey("outside-what"); } })),
        open ? h("ul", { class: "or-outside-list" }, list.map((x) => { const [file, what] = outsideSplit(x); return h("li", {}, h("span", { class: "mono", textContent: clockAt(x.at) }), " · ", file ? h("code", { textContent: file }) : null, what ? `: ${what}` : ""); })) : null));
  };
  // A role left out of the team [111], in the server's own words (hub_orch.dropped_said), one line each.
  const droppedLines = (v) => (((v && v.plan) || {}).dropped || []).filter((d) => d && d.role).map((d) => {
    const who = d.name || nameOf(v, d.role) || d.role;
    return h("p", { class: "or-note or-dropped", dir: "auto", textContent: d.what === "project"
      ? `The ${who} role's own version for ${d.project || "this project"} was left out (${d.why || "no reason given"}): it runs as it is everywhere.`
      : `The ${who} role was left out: ${d.why || "no reason given"}` });
  });

  // The plan's body: the same in Home's card, under the orchestrator's turn, and in its own sheet. `where`: "home",
  // "chat" or "sheet". Returns { el, draw(force), stop }.
  const planBody = (sid, where) => {
    const ed = editorOf(sid), el = h("div", { class: "or-plan", "data-own-digits": where === "chat" ? undefined : "" });
    let sig = "", owed = false, slow = false, words = null;
    const born = performance.now();
    const failLine = (words) => h("div", { class: "fail-line", role: "alert" }, h("span", { textContent: words }),
      h("button", { type: "button", class: "btn", "data-key": "plan-reload", textContent: "Try again", onclick: () => { slow = false; feed(sid).load(); } }));
    const draw = (force) => {
      const f = feed(sid), v = f.data;
      if (!v) {
        // Never an empty box under a head that says "Needs you": the skeleton while it loads, and the reason if it can't.
        if (f.error || slow) { el.removeAttribute("aria-busy"); sig = ""; refillKeep(el, failLine(f.error && f.error !== NO_ANSWER ? `The plan didn't load: ${lowerLead(f.error.replace(/\.$/, ""))}.` : "The plan didn't load: the hub didn't answer.")); }
        else loading(el);
        return;
      }
      sync(ed, v);
      const plan = v.plan || {}, state = plan.state, can = state === "waits";
      const said = answeredNow.get(`plan:${sid}`);
      // In the conversation an answer folds the rows into one line, which stays while the page is open [107].
      const folded = where === "chat" && !can && (said || sawApproved.has(sid));
      const writing = state === "none" && !!(session(sid) || {}).alive && (session(sid) || {}).state === "working";
      const key = JSON.stringify([v.plan, v.runs && v.runs.map((r) => [r.id, r.state, r.name]), v.roles, where === "sheet" ? [outsideOf(v).length, outsideOpen.has(sid)] : 0, ed.rows, ed.dirty, ed.open, ed.lifted, ed.note, ed.stale, ed.newer, ed.said, ed.sending, offline(), phone.matches, folded, writing]);
      if (!force && key === sig) return;
      if (!force && busyIn(el)) { owed = true; owe(el, redo); return; }
      sig = key; owed = false;
      // No plan, and the orchestrator isn't writing one: said, not shown as loading forever, and not asked again until the
      // session's row changes (quiet) [R4-S8].
      if (state === "none" && !writing) { el.removeAttribute("aria-busy"); refillKeep(el, h("p", { class: "qa-q", id: `plan-q-${sid}-${where}`, textContent: "No plan yet" }), h("p", { class: "hm-said", "data-key": "no-plan", textContent: "The orchestrator ended its turn without proposing one. Say what you want in the session's message box." })); return; }
      if (state === "none" || (!plan.rows.length && !plan.alone && state !== "waits")) { loading(el); return; }
      el.removeAttribute("aria-busy");
      el.classList.toggle("editing", can && ed.open >= 0);
      const rows = can ? ed.rows : plan.rows, st = stepsFrom(rows);
      const off = offline() || ed.note === "offline";
      const lead = (v.runs || []).slice().sort((a, b) => (a.started || 0) - (b.started || 0))[0];
      const answered = state === "approved" ? saidLine(`plan:${sid}`, where, plan.by === "hub" ? `It started by itself ${atClock(plan.at)}: the plan is small. ` : `You approved the plan ${atClock(plan.at)}. ${lead ? `${The(lead.name)} started.` : "The orchestrator starts the roles."} `,
          where === "sheet" ? null : h("a", { class: "rv-link", href: `#/s/${sid}/plan`, "data-orch-plan": sid, textContent: "Open the plan" }))
        : state === "refused" || state === "alone" ? saidLine(`plan:${sid}`, where, "You asked the orchestrator to work alone. Nothing else was started.")
        : state === "stopped" ? h("p", { class: "or-said", role: "status" }, h("span", { textContent: `You stopped everything${plan.halted ? ` ${atClock(plan.halted)}` : ""}. Their work so far is kept.` }))
        : null;
      if (folded) { refillKeep(el, answered); return; }
      const list = h("ol", { class: "or-rows", "aria-label": "The roles, in order" }, rows.map((r, i) => planRow(sid, v, ed, r, i, can, st, can ? warningsFor(v, ed, i, r) : [])));
      const keys = where !== "chat" && !phone.matches;  // a number is drawn only where it is a key [106]
      refillKeep(el,
        where === "sheet" ? outsideWarn(sid, v, () => draw(true)) : null,
        h("p", { class: "qa-q", id: `plan-q-${sid}-${where}`, textContent: planTitle(rows) }),
        plan.summary ? h("p", { class: "hm-said", dir: "auto", textContent: plan.summary }) : null,
        ed.stale ? h("div", { class: "fail-line", role: "alert" }, h("span", { textContent: `${ed.stale} This is the new version; what you had changed wasn't sent.` })) : null,
        ed.newer && can ? h("div", { class: "fail-line calm", role: "status" }, h("span", { textContent: "The orchestrator wrote a new version of the plan while you changed this one." }),
          h("button", { type: "button", class: "btn", "data-key": "plan-newer", textContent: "Read the new version", onclick: () => { dropEdit(ed); ed.dirty = false; ed.version = -1; ed.newer = 0; draw(true); focusKey("plan-approve"); } })) : null,
        off && can ? h("div", { class: "fail-line", role: "alert" }, h("span", { textContent: `You're offline. The plan is as it was ${f.at ? atClock(f.at / 1000) : "at your last look"}; approving waits until the hub can be reached.` }),
          h("button", { type: "button", class: "btn", "data-key": "plan-retry", textContent: "Try again", onclick: async () => { ed.note = ""; await f.load(); draw(true); } })) : null,
        ed.note && ed.note !== "offline" && can ? h("div", { class: "fail-line", role: "alert" }, h("span", { textContent: ed.note })) : null,
        ed.dirty && can && !ed.stale ? h("p", { class: "or-note", role: "status", "data-key": "plan-unsaved", textContent: "Not saved yet: it goes with Approve." }) : null,
        list,
        can ? h("button", { type: "button", class: "or-add", "data-key": "plan-add", "aria-disabled": ed.rows.length >= 12 ? "true" : undefined, onclick: () => addRole(ed, v) }, icon("plus"), "Add a role") : null,
        plan.why || droppedLines(v).length ? h("div", { class: "or-why-box" }, h("p", { class: "or-why", dir: "auto" }, h("b", { textContent: "Why this team" }), plan.why || ""), droppedLines(v)) : null,
        can ? [
          h("p", { class: "or-gate" }, h("span", { class: "or-gatebar", "aria-hidden": "true" }), "Nothing starts until you approve."),
          h("div", { class: "hm-acts or-acts-foot" },
            window.hubAccess ? hubAccess.need("answer", el) : null,  // not paired: said before the press, in the foot so it is in view at any height [177]
            h("button", { type: "button", class: "btn primary big", "data-key": "plan-approve", "aria-disabled": off || ed.sending || (window.hubAccess && hubAccess.locked()) ? "true" : undefined, "aria-busy": ed.sending === "approve" ? "true" : undefined, onclick: () => approve(sid) }, ed.sending === "approve" ? "Approving…" : "Approve and start", keys ? h("kbd", { textContent: "1" }) : null),
            h("button", { type: "button", class: "btn big", "data-key": "plan-alone", "aria-disabled": off || ed.sending || (window.hubAccess && hubAccess.locked()) ? "true" : undefined, onclick: () => alone(sid) }, ed.sending === "alone" ? "Sending…" : "Work alone instead", keys ? h("kbd", { textContent: "2" }) : null)),
          where === "chat" ? null : h("div", { class: "qa-list" }, lockWords((words = words || wordsField(sid, keys)).el)),
          ed.said ? h("p", { class: "or-said", role: "status" }, icon("check"), h("span", { textContent: ed.said })) : null,
        ] : answered);
      if (ed.lifted >= 0) { const g = el.querySelector(`[data-key="grip:${ed.lifted}"]`); if (g && document.activeElement !== g) g.focus({ preventScroll: true }); }
    };
    const fn = (force) => draw(force);
    ed.fns.add(fn);
    const stop = watch(sid, () => draw());
    const late = setTimeout(() => { if (!feed(sid).data) { slow = true; draw(true); } }, 10000);
    function redo() { if (owed && !busyIn(el)) draw(); }
    el.setAttribute("aria-labelledby", `plan-q-${sid}-${where}`);
    // 1 approves, 2 works alone, 3 goes to the words: in the sheet, with focus in it, not while typing, and not in the
    // moment it came up. Home's card has the same keys on the whole card (homeSheet).
    if (where === "sheet") el.closestKeys = (e) => planDigits(el, e, born);
    draw(true);
    return { el, draw, stop: () => { clearTimeout(late); stop(); ed.fns.delete(fn); } };
  };
  const CALM = 400;  // ms: a number pressed as something came up was meant for what was there before
  const planDigits = (root, e, born) => {
    if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target) || !/^[1-3]$/.test(e.key)) return false;
    e.preventDefault(); e.stopPropagation();
    if (e.timeStamp < born + CALM || e.repeat) return true;
    const b = root.querySelector(e.key === "1" ? '[data-key="plan-approve"]' : e.key === "2" ? '[data-key="plan-alone"]' : '[data-key="plan-words"]');
    if (b) { if (e.key === "3") b.focus(); else b.click(); }
    return true;
  };
  const loading = (el) => {
    if (el.getAttribute("aria-busy") === "true") return;
    el.setAttribute("aria-busy", "true");
    fill(el, h("p", { class: "qa-q", textContent: "The orchestrator is writing its plan" }), h("p", { class: "hm-said", textContent: "It reads the brief and the code first. This usually takes under a minute." }),
      h("span", { class: "skel", style: "--w:72%" }), h("span", { class: "skel", style: "--w:64%" }), h("span", { class: "skel", style: "--w:48%" }));
  };
  // "Or say what to change": one field for as long as its plan box lives, so a redraw or a failed send keeps the words
  // [R4-S5]. Kept for this tab too, per session, until they are sent.
  // Not paired: the typed answer is dimmed and read-only like the buttons beside it (what is in it stays).
  const lockWords = (box) => {
    const locked = !!(window.hubAccess && hubAccess.locked());
    box.toggleAttribute("data-locked", locked);
    box.querySelectorAll("input, textarea").forEach((x) => { x.readOnly = locked; });
    box.querySelectorAll(".qa-go").forEach((x) => { if (locked) x.setAttribute("aria-disabled", "true"); else x.removeAttribute("aria-disabled"); });
    return box;
  };
  const wordsField = (sid, keys) => {
    const store = `orch.words.${sid}`;
    let had = "";
    try { had = sessionStorage.getItem(store) || ""; } catch { had = ""; }
    const input = h("input", { class: "qa-input", type: "text", "data-key": "plan-words", "aria-label": "Tell the orchestrator what to change", placeholder: "Or say what to change", maxLength: 4000, enterkeyhint: "send", value: had,
      oninput: () => { try { if (input.value) sessionStorage.setItem(store, input.value); else sessionStorage.removeItem(store); } catch { /* kept in the field */ } },
      onkeydown: (e) => { if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); sayChange(sid, input); } } });
    const n = h("span", { class: "qa-n", "aria-hidden": "true", textContent: "3" });
    const el = h("div", { class: "qa-opt qa-words" }, keys ? n : null, input,
      h("button", { type: "button", class: "qa-go", "data-key": "plan-say", "aria-label": "Send it to the orchestrator", title: "Send", onclick: () => sayChange(sid, input) }, icon("up")));
    return { el, input };
  };

  // ── A role's question: its choices, or your own words, sent to the same role ──
  const gateBody = (sid, gate, where) => {
    const el = h("div", { class: "or-ask-body", "data-own-digits": "" });
    const born = performance.now();
    let sig = "", owed = false, words = null;
    // The words field is made once: a redraw moves it and never empties it [R4-M1].
    const wordsOf = (g, name, opts) => {
      if (!words) words = h("input", { class: "qa-input", type: "text", "data-key": `gate-words:${g.id}`, maxLength: 4000, enterkeyhint: "send",
        onkeydown: (e) => { if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); answer(sid, current(), { words: words.value }, el, draw); } } });
      words.setAttribute("aria-label", `Answer ${the(name)} in your own words`);
      words.placeholder = opts.length ? "Or in your own words" : "Your answer";
      return words;
    };
    const current = () => { const v = feed(sid).data || {}; return ((v.gates || {}).open || []).find((g) => g.id === gate.id) || gate; };
    function redo() { if (owed && !busyIn(el)) draw(); }
    const draw = (force) => {
      const v = feed(sid).data || {};
      const live = ((v.gates || {}).open || []).find((g) => g.id === gate.id);
      const done = ((v.gates || {}).answered || []).find((g) => g.id === gate.id) || (answeredNow.get(gate.id) && { ...gate, answer: answeredNow.get(gate.id) });
      const g = live || done || gate, name = g.name || nameOf(v, g.role);
      const steps = stepsOf(v, g.role);
      const n = steps ? steps.findIndex((s) => s.id === g.step) + 1 : 0;
      const stepName = g.step_name || (steps && n ? steps[n - 1].name : "") || g.step;
      const where_ = n ? `Step ${n} of ${steps.length}, ${q(stepName)}.` : stepName ? `At ${q(stepName)}.` : "";
      const run = ((v.runs || []).find((r) => r.id === g.run)) || null;
      const ended = run && run.end ? run.end : "";
      // Drawn again only when the question's own data changed: a poll that brings the same question leaves it alone.
      const key = JSON.stringify([live ? "open" : done && done.answer ? "done" : "", g.question, g.options, g.proposal, name, where_, done && done.answer, ended, el.dataset.sending || "", el.dataset.fail || "", phone.matches, window.hubAccess ? hubAccess.locked() : false]);
      if (!force && key === sig) return;
      if (!force && busyIn(el)) { owed = true; owe(el, redo); return; }
      sig = key; owed = false;
      if (done && done.answer && !live) {
        const a = done.answer, said = [a.choice, a.words].filter(Boolean).join(". ");
        // What happens next, as it is [R4-29]: a role that was stopped or ended doesn't carry on by itself.
        const next = ended === "stopped" || ended === "stopped when the session closed" ? "It is stopped: your answer is kept for when the orchestrator wakes it."
          : ended === "not finished" ? "It ended without finishing: your answer is kept for when the orchestrator wakes it." : "It carries on with that.";
        refillKeep(el, h("p", { class: "qa-q", dir: "auto", textContent: g.question || `${The(name)} asked you something` }),
          saidLine(g.id, where, `You answered ${the(name)}: ${said}. ${next}`));
        return;
      }
      const sending = el.dataset.sending === "1";
      const opts = g.options || [];
      const keys = !phone.matches;  // a number is drawn only where it is a key [106]
      const input = wordsOf(g, name, opts);
      // The proposal's file is a link inside its sentence, and the full stop stays with it.
      const file = g.proposal ? h("span", { class: "or-nowrap" }, h("button", { type: "button", class: "rv-link", "data-key": `gate-file:${g.id}`, title: g.proposal, onclick: () => openPreview({ sid, path: g.proposal }) }, h("code", { textContent: base(g.proposal) })), ".") : null;
      refillKeep(el,
        h("p", { class: "qa-q", dir: "auto", textContent: g.question || `${The(name)} waits for your answer` }),
        h("p", { class: "hm-said", dir: "auto" }, where_, file ? [" Its proposal is ", file] : null),
        el.dataset.fail ? h("div", { class: "fail-line", role: "alert" }, h("span", { textContent: el.dataset.fail })) : null,
        window.hubAccess ? hubAccess.need("answer", el) : null,  // not paired: said before the press (ui/access.js)
        h("div", { class: "qa-list", "data-cols": opts.length > 1 && opts.every((o) => o.length <= 44) ? "2" : "1", role: "radiogroup", "aria-label": "Your answer" },
          opts.map((o, i) => h("button", { type: "button", class: "qa-opt", role: "radio", "aria-checked": "false", "data-key": `gate-opt:${g.id}:${i + 1}`, "aria-disabled": sending || (window.hubAccess && hubAccess.locked()) ? "true" : undefined,
            onclick: () => answer(sid, g, { choice: i + 1 }, el, draw), onkeydown: (e) => radioKeys(e) },
            keys ? h("span", { class: "qa-n", "aria-hidden": "true", textContent: i + 1 }) : null, h("span", { class: "qa-text" }, h("span", { class: "qa-label", dir: "auto", textContent: o })))),
          lockWords(h("div", { class: "qa-opt qa-words" }, keys ? h("span", { class: "qa-n", "aria-hidden": "true", textContent: opts.length + 1 }) : null, input,
            h("button", { type: "button", class: "qa-go", "data-key": `gate-send:${g.id}`, "aria-label": `Send your answer to ${the(name)}`, title: "Send", onclick: () => answer(sid, g, { words: input.value }, el, draw) }, icon("up"))))),
        h("p", { class: "or-gate" }, h("span", { class: "or-gatebar", "aria-hidden": "true" }), `${The(name)} stops here until you answer. Your words go back to the same ${name}.`));
      const radios = [...el.querySelectorAll(".qa-opt[role=radio]")];
      const at = radios.indexOf(document.activeElement);
      radios.forEach((b, k) => { b.tabIndex = k === (at >= 0 ? at : 0) ? 0 : -1; });
    };
    // A choice by its number, with focus in the question, not while typing, not in the moment it came up [106].
    el.addEventListener("keydown", (e) => {
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target) || !/^[1-9]$/.test(e.key)) return;
      e.preventDefault(); e.stopPropagation();
      if (e.timeStamp < born + CALM || e.repeat) return;
      const opt = el.querySelector(`[data-key^="gate-opt:"][data-key$=":${e.key}"]`);
      if (opt) opt.click(); else { const w = el.querySelector(".qa-input"); if (w && Number(e.key) === el.querySelectorAll(".qa-opt[role=radio]").length + 1) w.focus(); }
    });
    const stop = watch(sid, () => draw());
    draw(true);
    return { el, draw, stop };
  };
  const radioKeys = (e) => {
    if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"].includes(e.key)) return;
    const all = [...e.currentTarget.parentNode.querySelectorAll(".qa-opt[role=radio]")], i = all.indexOf(e.currentTarget);
    const to = all[(i + (e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : all.length - 1)) % all.length];
    e.preventDefault(); e.stopPropagation();
    all.forEach((b) => { b.tabIndex = b === to ? 0 : -1; });
    to.focus();
  };
  const answer = async (sid, g, body, el, draw) => {
    if (el.dataset.sending === "1" || unpairedHere(el)) return;
    if (body.words !== undefined && !String(body.words).trim()) { const w = el.querySelector(".qa-input"); if (w) w.focus(); return; }
    if (offline()) { el.dataset.fail = "You're offline. Your answer waits until the hub can be reached."; draw(true); return; }
    el.dataset.sending = "1"; delete el.dataset.fail;
    const name = g.name || g.role;
    let ok = false;
    try {
      await post(sid, `gates/${g.id}`, body.choice ? { choice: body.choice } : { words: String(body.words).trim() });
      const choice = body.choice ? (g.options || [])[body.choice - 1] : null;
      answeredNow.set(g.id, { choice, words: body.choice ? "" : String(body.words).trim(), at: Date.now() });
      ok = true;
      say(`Your answer was sent to ${the(name)}.`);
    } catch (e) {
      if (/already answered/i.test(e.message || "")) say(e.message);
      else el.dataset.fail = e.message === NO_ANSWER ? "Your answer wasn't sent: the hub didn't answer. Try again." : e.message;
    } finally { el.dataset.sending = ""; await feed(sid).load(); draw(true); tick(); if (ok && !el.closest(".hm-ask")) focusSaid(g.id, el); }
  };

  // ── Under the orchestrator's turn in the conversation: the plan, what you answered, what was handed over, and the
  // question a role waits on. One box at the end of the log; app.js puts it there. ──
  // "Ask the orchestrator to carry on" [103]: the conversation, its composer focused, the words typed and not sent.
  const carryOn = (sid, run) => {
    const words = `Carry on with ${the(run.name)}${run.step ? ` from ${q(run.step.name)}` : ""}.`;
    const pane = document.querySelector(`.pane[data-sid="${sid}"]`);
    if (!pane) return;
    const layer = pane.querySelector(".crew-layer:not([hidden])");
    if (layer && layer.crewLeave) layer.crewLeave();
    const chatTab = pane.querySelector(`#view-${sid}-chat`);
    if (chatTab && chatTab.getAttribute("aria-selected") !== "true") chatTab.click();
    const put = (tries) => {
      const input = pane.querySelector(".chat-dock textarea");
      if (!input || !input.offsetParent) { if (tries < 30) setTimeout(() => put(tries + 1), 100); return; }
      if (!input.value.includes(words)) input.value = input.value.trim() ? `${input.value.replace(/\s+$/, "")}\n${words}` : words;  // pressed twice: once in the box [S1]
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
      say("Typed in the message box, not sent. Send it when it says what you want.");
    };
    put(0);
  };
  const carryButton = (sid, run, key) => h("button", { type: "button", class: "btn", "data-key": key, textContent: "Ask the orchestrator to carry on", onclick: () => carryOn(sid, run) });

  // ── Under the orchestrator's turn in the conversation: the plan, what you answered, what was handed over, and the
  // question a role waits on. One box at the end of the log; app.js puts it there. ──
  // Before the settings have answered, an orchestrator's conversation gets an empty place that fills itself once they
  // say the feature is on (and stays empty if it is off): nothing is asked for meanwhile [R4-S10].
  const untilKnown = (make) => {
    const slot = h("div", { class: "or-slot", hidden: "" });
    const then = () => { if (!known()) return; window.removeEventListener("hub:settings", then); const real = make(); if (real && slot.isConnected) slot.replaceWith(real); };
    window.addEventListener("hub:settings", then);
    return slot;
  };
  const chatBox = (sid) => {
    const s = session(sid);
    if (!known() && s && s.orch && !s.orch.off) return untilKnown(() => chatBox(sid));
    if (offWaits(s)) return h("p", { class: "turn note or-off", "data-orch-off": sid }, icon("warn"), "This session waits for your answer, and Orchestrator and roles is switched off. ",
      h("a", { class: "rv-link", href: "#/settings/features", "data-key": "orch-turn-on", textContent: "Turn it on to answer" }));
    if (!has(s)) return null;
    const box = h("div", { class: "or-box", "data-orch": sid });
    let plan = null, sig = "", owed = false;
    const gates = new Map();  // gate id → its body: the open one, and each you answered here (they stay while the page is open)
    const gateOf = (g) => { if (!gates.has(g.id)) gates.set(g.id, gateBody(sid, g, "chat")); return gates.get(g.id); };
    // The plan's and each question's section is one element for as long as the box lives: a redraw changes its head in
    // place and never takes the body (and its focus) out of the page [R4-M1].
    const holders = new Map();
    const hold = (key, attrs, kicker, body) => {
      let x = holders.get(key);
      if (!x) { const k = h("p", { class: "or-kicker" }); x = { el: h("section", {}, k), k }; holders.set(key, x); }
      Object.entries(attrs).forEach(([n, val]) => { if (n === "class") x.el.className = val; else if (val === undefined) x.el.removeAttribute(n); else x.el.setAttribute(n, val); });
      if (differs(x.k, kicker.map((part) => (part && part.nodeType ? part.outerHTML : part)))) x.k.replaceChildren(...clean(kicker));
      if (x.body !== body) { if (x.body) x.body.remove(); x.body = body; }
      if (body.parentNode !== x.el) x.el.append(body);
      return x.el;
    };
    const planHead = (waits) => [roleMark("orchestrator", 14), "Plan", waits ? h("span", { class: "tag", textContent: "waits for you" }) : null];
    const draw = (force) => {
      if (!box.isConnected && !force) return;
      const had = focusIn(box);
      const f = feed(sid), v = f.data;
      if (!v) {
        // Never an empty box: while the plan waits (the row says so) its own body shows the skeleton and then why it
        // didn't load, with Try again; otherwise a failure says what didn't load [M2].
        const row = (session(sid) || {}).orch || {};
        if (row.plan === "waits" || needsOf(row.needs).some((n) => n.kind === "plan")) {
          if (!plan) plan = planBody(sid, "chat");
          if (!box.contains(plan.el)) { sig = ""; refillKeep(box, hold("plan", { class: "turn-ask rv-sheet", "aria-label": "The orchestrator's plan", "data-need": "plan" }, planHead(true), plan.el), { had }); }
          plan.draw();
        } else if (f.error) { sig = ""; refillKeep(box, h("div", { class: "fail-line", role: "alert" }, h("span", { textContent: f.error !== NO_ANSWER ? `The orchestrator's plan didn't load: ${lowerLead(f.error.replace(/\.$/, ""))}.` : "The orchestrator's plan didn't load: the hub didn't answer." }),
          h("button", { type: "button", class: "btn", "data-key": "orch-reload", textContent: "Try again", onclick: () => feed(sid).load() }))); }
        return;
      }
      const key = JSON.stringify([v.plan && [v.plan.state, v.plan.at, v.plan.version, v.plan.why], v.runs.map((r) => [r.id, r.state, r.end, r.handed, r.step && r.step.id]), v.gates, v.needs, outsideOf(v).length, (session(sid) || {}).alive, (session(sid) || {}).state === "working", [...answeredNow.keys()]]);
      if (!force && key === sig) return;
      if (!force && busyIn(box)) { owed = true; owe(box, redo); return; }
      sig = key; owed = false;
      const p = v.plan || {}, alive = (session(sid) || {}).alive;
      const parts = [];
      // The plan: while it waits, and, answered here or seen approved, as its one answered line for as long as the page is
      // open [107]. A page opened later shows the note.
      const keepPlan = answeredNow.has(`plan:${sid}`) || (sawApproved.has(sid) && p.state === "approved");
      const working = (session(sid) || {}).state === "working";
      if (p.state === "none" && !(alive && working)) {
        if (plan) { plan.stop(); plan = null; }
        parts.push(h("p", { class: "turn note", "data-key": "no-plan" }, roleMark("orchestrator", 14), "No plan yet: the orchestrator ended its turn without proposing one. Say what you want in the message box."));
      } else if (p.state === "waits" || (p.state === "none" && alive) || (keepPlan && p.state !== "none")) {
        if (!plan) plan = planBody(sid, "chat");
        parts.push(hold("plan", { class: "turn-ask rv-sheet", "aria-label": "The orchestrator's plan", "data-need": p.state === "waits" ? "plan" : undefined }, planHead(p.state === "waits"), plan.el));
        plan.draw();
      } else {
        if (plan) { plan.stop(); plan = null; }
        if (p.state === "approved") parts.push(h("p", { class: "turn note" }, icon("check"), p.by === "hub" ? `The plan started by itself ${atClock(p.at)}: it is small. ` : `You approved the plan ${atClock(p.at)}. `, h("a", { class: "rv-link", href: `#/s/${sid}/plan`, "data-orch-plan": sid, textContent: "Open the plan" })));
        if (p.state === "alone") parts.push(h("p", { class: "turn note" }, roleMark("orchestrator", 14), `Working alone${p.why ? `: ${p.why}` : "."}`));
        if (p.state === "refused") parts.push(h("p", { class: "turn note" }, icon("check"), "You asked the orchestrator to work alone. Nothing else was started."));
        if (p.state === "stopped") parts.push(h("p", { class: "turn note" }, roleMark("orchestrator", 14), `You stopped everything${p.halted ? ` ${atClock(p.halted)}` : ""}. Their work so far is kept.`));
      }
      // What happened since, in order: answers you gave (those given here keep their question, answered), what a
      // finished role handed over, and a role that ended without finishing, with the one thing to do about it.
      const events = [];
      ((v.gates || {}).answered || []).forEach((g) => {
        const a = g.answer || {};
        const here = answeredNow.has(g.id);
        events.push({ at: a.at || 0, el: here ? hold(`gate:${g.id}`, { class: "turn-ask rv-sheet or-ask", "aria-label": `You answered ${the(g.name)}`, "data-need": undefined }, [roleMark(markOf(v, g.role), 14), g.name], gateOf(g).el)
          : h("p", { class: "turn note" }, icon("check"), `You answered ${the(g.name)}: ${[a.choice, a.words].filter(Boolean).join(". ")}.`), body: here ? gateOf(g) : null });
      });
      (v.runs || []).filter((r) => r.end === "finished" && (r.handed || []).length).forEach((r) => events.push({ at: r.ended || 0, el: h("p", { class: "turn note" }, icon("file"), ...withFiles(`${The(r.name)} handed over `, r.handed, ".")) }));
      (v.runs || []).filter((r) => r.end === "not finished").forEach((r) => events.push({ at: r.ended || 0, el: h("div", { class: "turn note or-carry" }, h("p", {}, roleMark(markOf(v, r.role), 14), `${The(r.name)} ended without finishing${r.step ? ` at ${q(r.step.name)}` : ""}. It isn't marked done.`), openAskOf(v, r) ? h("p", { class: "or-note", "data-key": "answer-first", textContent: FIRST }) : alive ? carryButton(sid, r, `carry-${r.id}`) : null) }));
      const known = outsideSeen.has(sid) ? outsideSeen.get(sid) : outsideOf(v).length;
      outsideSeen.set(sid, Math.max(known, outsideOf(v).length));
      outsideOf(v).forEach((x, i) => { const [file, what] = outsideSplit(x); events.push({ at: x.at, el: h("p", { class: "turn note or-outside", role: i >= known ? "alert" : undefined, "data-outside": String(i) }, icon("warn"),
        `${clockAt(x.at)} · Something other than you changed this session's record (`, file ? h("code", { textContent: file }) : null, `${file && what ? ": " : ""}${what}). The hub put its own back: it doesn't count as your approval.`) }); });
      events.sort((a, b) => a.at - b.at).forEach((e) => { parts.push(e.el); if (e.body) e.body.draw(); });
      const closed = !alive ? (v.runs || []).filter((r) => r.end === "stopped when the session closed") : [];
      if (closed.length) {
        const s_ = session(sid);
        parts.push(h("div", { class: "fail-line calm", role: "status" }, h("span", { textContent: `The session closed while ${andList(closed.map((r) => the(r.name)))} worked. Nothing was lost: ${closed.some((r) => r.worktree && r.worktree.branch) ? "its commits are on its branch" : "its work is kept"}, and the orchestrator can wake the same ${closed.length === 1 ? closed[0].name : "roles"}.` }),
          s_ && canResume(s_) ? h("button", { type: "button", class: "btn", "data-key": "orch-resume", textContent: "Resume the session", onclick: guard(() => resumeSession(s_)) }) : null));
      }
      // The question that waits: the oldest open one, in full.
      const asks = needsOf(v.needs).filter((n) => n.kind === "gate").sort((a, b) => (a.since || 0) - (b.since || 0));
      const need = asks[0];
      const open = need ? ((v.gates || {}).open || []).find((g) => g.id === need.gate) : null;
      if (open) {
        const body = gateOf(open);
        parts.push(hold(`gate:${open.id}`, { class: "turn-ask rv-sheet or-ask", "aria-label": `${The(open.name)} waits for you`, "data-need": "gate" }, [roleMark(markOf(v, open.role), 14), `${open.name} waits for you${asks.length > 1 ? ` · 1 of ${asks.length}` : ""}`], body.el));
        body.draw();
      }
      gates.forEach((body, id) => { if (!(open && open.id === id) && !answeredNow.has(id)) { body.stop(); gates.delete(id); holders.delete(`gate:${id}`); } });
      const log = box.closest(".chat-log, .record"), stuck = log && log.dataset.stuck !== "0";
      refillKeep(box, parts, { had });
      if (stuck && log) log.scrollTop = log.scrollHeight;
    };
    const stop = watch(sid, () => draw());
    function redo() { if (owed && !busyIn(box)) draw(); }
    // The log goes when the pane does: the feed stops with it.
    const gone = new MutationObserver(() => { if (!box.isConnected && !document.contains(box)) { setTimeout(() => { if (!box.isConnected) { stop(); if (plan) plan.stop(); gates.forEach((b) => b.stop()); gone.disconnect(); } }, 1000); } });
    requestAnimationFrame(() => { draw(true); if (box.parentNode) gone.observe(document.body, { childList: true, subtree: true }); });
    return box;
  };
  // While the plan waits, the message box below the conversation says what a message there does.
  const placeholder = (sid) => { const s = session(sid); return has(s) && s.orch.plan === "waits" ? "Or say what to change" : ""; };

  // ── Home: one card per session, whatever waits in it [102]: the plan first, then each role's question, oldest
  // first, "1 of 2" in its head; answering one brings the next into the same card. app.js's askSheet hands over to it. ──
  const ordered = (list) => needsOf(list).slice().sort((a, b) => (a.kind === "plan" ? 0 : 1) - (b.kind === "plan" ? 0 : 1) || (a.since || 0) - (b.since || 0));
  const homeSheet = (first, opts) => {
    const s = first && first.sid && session(first.sid);
    return pending(s) && needsOf(s.orch.needs).length ? heldSheet(first, opts) : realSheet(first, opts);
  };
  // Home's card for an orchestrator before the settings answer: its head and a loading body, nothing to answer; once
  // they answer it becomes the orchestrator's card in place (or, the feature off, the plain one), keeping the focus.
  const heldSheet = (first, opts) => {
    let row = first, cur = null, left = false;
    const el = h("section", { class: "hm-ask rv-sheet", "data-nav": row.nav, "data-sid": row.sid, "data-state": "needs", "data-held": "", tabindex: "-1", "aria-busy": "true", "aria-label": `${row.name}, loading` },
      h("span", { class: "hm-orb" }, rowOrb("needs", ROW_ORB)),
      h("div", { class: "hm-ask-head" }, h("span", { class: "hm-head" }, h("a", { class: "q-t", href: `#/s/${row.sid}`, "data-key": `sheet:${row.nav}`, dir: "auto", textContent: row.name }))),
      h("div", { class: "hm-ask-body or-ask" }, h("div", { class: "or-skel", "aria-hidden": "true" }, h("span", { class: "skel", style: "--w:70%" }), h("span", { class: "skel", style: "--w:100%;height:44px" }), h("span", { class: "skel", style: "--w:100%;height:44px" }))));
    const swap = () => {
      if (cur || left || !known()) return;
      window.removeEventListener("hub:settings", swap);
      cur = realSheet(row, opts) || askSheet(row, opts);
      const had = el.contains(document.activeElement);
      if (el.isConnected) el.replaceWith(cur.el);
      if (had) cur.focus();
      if (opts && opts.changed) opts.changed();
    };
    window.addEventListener("hub:settings", swap);
    return {
      get el() { return cur ? cur.el : el; },
      nav: row.nav,
      inside: () => cur ? cur.inside() : el.contains(document.activeElement),
      focus: () => cur ? cur.focus() : el.focus({ preventScroll: true }),
      press: () => cur ? cur.press() : el.focus({ preventScroll: true }),
      update(next) { row = next; if (cur) cur.update(next); else swap(); },
      leave() { left = true; window.removeEventListener("hub:settings", swap); if (cur) cur.leave(); },
      outcome: () => cur ? cur.outcome() : null,
      holds: () => cur ? cur.holds() : false,
      asks: () => cur ? cur.asks() : false,
    };
  };
  const realSheet = (first, { inProject, changed: redraw, auto = false }) => {
    const s = first && first.sid && session(first.sid);
    if (!has(s) || !needsOf(s.orch.needs).length) return null;
    let row = first, body = null, kind = "", gateId = "", left = false, swapTimer = 0, doneHere = 0, headName = "";
    const sid = row.sid;
    const orb = h("span", { class: "hm-orb" }), head = h("div", { class: "hm-ask-head" }), inner = h("div", { class: "hm-ask-body or-ask" });
    const el = h("section", { class: "hm-ask rv-sheet", "data-nav": row.nav, "data-sid": sid, "data-state": "needs", "data-own-digits": "", tabindex: "-1", "aria-label": "The orchestrator's plan" }, orb, head, inner);
    let calm = performance.now() + (auto ? 800 : 400);
    const drawHead = (v) => {
      const p = !inProject && row.p;
      const gate = kind === "gate" && v ? [...((v.gates || {}).open || []), ...((v.gates || {}).answered || [])].find((g) => g.id === gateId) : null;
      const list = ordered(v ? v.needs : s.orch.needs), at = Math.max(0, list.findIndex((n) => (n.kind === "plan" ? kind === "plan" : n.gate === gateId)));
      const total = doneHere + list.length, nth = doneHere + at + 1;
      // The role's name stays while your answer shows, after its question has left the open list [S5].
      if (gate) headName = gate.name || nameOf(v, gate.role) || headName;
      const word = `${kind === "gate" ? `${headName || "A role"} waits for you` : "Plan"}${total > 1 ? ` · ${nth} of ${total}` : ""}`;
      el.setAttribute("aria-label", `${kind === "gate" ? `${The(headName || "role")} waits for you` : "The orchestrator's plan"}${total > 1 ? `, ${nth} of ${total}` : ""}`);
      if (!differs(head, word, row.name, row.at && ago(row.at), p && [p.name, p.display, p.icon], gate && gate.role)) return;
      orb.replaceChildren(rowOrb("needs", ROW_ORB));
      fill(head, h("span", { class: "hm-head" }, h("span", { class: "or-kind" }, roleMark(kind === "gate" && gate ? markOf(v, gate.role) : "orchestrator", 14), word),
        h("a", { class: "q-t", href: `#/s/${sid}`, "data-key": `sheet:${row.nav}`, dir: "auto", textContent: row.name }), p ? whose(p) : null),
        row.at ? h("time", { title: "Waiting since", textContent: ago(row.at) }) : null);
    };
    const show = (v, need, focus) => {
      if (body) body.stop();
      kind = need.kind; headName = ""; gateId = need.gate || "";
      const gate = kind === "gate" ? ((v.gates || {}).open || []).find((g) => g.id === gateId) : null;
      body = kind === "gate" && gate ? gateBody(sid, gate, "home") : planBody(sid, "home");
      fill(inner, body.el);
      body.draw(true);
      calm = performance.now() + 400;
      drawHead(v);
      if (focus) {
        if (gate) say(`${The(gate.name)} waits for you: ${gate.question || "it asks you something"}`);
        requestAnimationFrame(() => { const b = el.querySelector('.pd-need [data-key="pd-need-pair"], [data-key="plan-approve"], .qa-opt[role=radio], .qa-input'); if (b) b.focus({ preventScroll: true }); });
      }
    };
    const draw = () => {
      const f = feed(sid), v = f.data;
      if (!v) {  // before the feed: the row says what waits first; a plan shows its own loading (and its failure), a question a skeleton
        if (!body && !inner.firstChild) {
          const n = ordered(s.orch && s.orch.needs)[0] || { kind: "plan" };
          kind = n.kind; headName = ""; gateId = n.gate || "";
          drawHead(null);
          if (kind === "plan") { body = planBody(sid, "home"); body.placeholder = true; fill(inner, body.el); }
          else fill(inner, h("div", { "aria-busy": "true" }, h("span", { class: "sr-only", textContent: "Loading the question" }), h("span", { class: "skel", style: "--w:80%;height:20px" }), h("span", { class: "skel", style: "--w:100%;height:96px" })));
        }
        return;
      }
      const list = ordered(v.needs);
      const still = list.find((n) => (n.kind === "plan" ? kind === "plan" : n.gate === gateId));
      if (!list.length) {  // answered: the card says what you did, once, and Home takes it away
        if (body) body.draw(true);
        if (redraw) setTimeout(() => !left && redraw(true), 900);
        return;
      }
      if (!body || (!still && !swapTimer && !answeredNow.has(kind === "plan" ? `plan:${sid}` : gateId) && body.placeholder)) { show(v, list[0], false); return; }
      if (!still) {
        // What you answered stays a moment, answered; then the next one comes into the same card, announced, with the
        // focus on its first choice if the focus was in the card.
        const answeredHere = kind === "plan" ? answeredNow.has(`plan:${sid}`) : answeredNow.has(gateId);
        if (!swapTimer) {
          body.draw(true);
          const wait = answeredHere ? Math.max(0, 900 - (Date.now() - (answeredNow.get(kind === "plan" ? `plan:${sid}` : gateId) || {}).at || 0)) : 0;
          swapTimer = setTimeout(() => { swapTimer = 0; if (left) return; doneHere += 1; const now = feed(sid).data; const next = ordered(now && now.needs)[0]; if (next) show(now, next, el.contains(document.activeElement) || document.activeElement === document.body); }, wait);
        }
        return;
      }
      drawHead(v);
    };
    const stop = watch(sid, () => draw());
    draw();
    // Keys, in the card: 1 approves, 2 works alone, 3 goes to the words; for a role's question a number is its choice.
    // A number pressed in the moment the card came up was meant for what was there before.
    el.addEventListener("keydown", (e) => {
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target) || !/^[1-9]$/.test(e.key)) return;
      e.preventDefault(); e.stopPropagation();
      if (e.timeStamp < calm || e.repeat || swapTimer) return;
      const n = Number(e.key);
      if (kind === "plan") { if (n > 3) return; const b = el.querySelector(n === 1 ? '[data-key="plan-approve"]' : n === 2 ? '[data-key="plan-alone"]' : '[data-key="plan-words"]'); if (b) n === 3 ? b.focus() : b.click(); return; }
      const opt = el.querySelector(`[data-key^="gate-opt:"][data-key$=":${n}"]`);
      if (opt) opt.click(); else { const w = el.querySelector(".qa-input"); if (w && n === el.querySelectorAll(".qa-opt[role=radio]").length + 1) w.focus(); }
    }, true);
    const into = () => { const b = el.querySelector('.pd-need [data-key="pd-need-pair"], [data-key="plan-approve"], .qa-opt[role=radio], .qa-input'); (b || el).focus({ preventScroll: true }); };
    el.addEventListener("click", (e) => { if (e.detail === 0 && e.target === el) into(); });
    return { el, nav: row.nav, inside: () => el.contains(document.activeElement), focus: into, press: into,
      update(next) { row = next; drawHead(feed(sid).data); },
      holds: () => false, asks: () => true,
      outcome: () => { const a = (kind === "plan" && answeredNow.get(`plan:${sid}`)) || (gateId && answeredNow.get(gateId)); return a ? (a.words === "approve" ? "You approved the plan" : a.words === "alone" ? "You asked it to work alone" : [a.choice, a.words].filter(Boolean).join(". ")) : null; },
      leave() { left = true; clearTimeout(swapTimer); stop(); if (body) body.stop(); } };
  };
  // Home's folded row for a session that waits on you: what waits leads (the mark, "Plan" and the plan's title, or the
  // role that asks and its question), and "· 2 waiting" when more than one thing does [102].
  const needRow = (s, row) => {
    if (!has(s)) return row;
    const list = ordered(s.orch.needs);
    if (!list.length) return row;
    const f = feed(s.id), v = f.data, top = list[0];
    if (!v && !f.busy && !f.error) f.load().then((d) => { if (d && typeof page !== "undefined" && page.update) page.update(); });  // Home draws the row again with the plan's title
    const title = top.kind === "plan" ? (v && v.plan && (v.plan.rows || []).length ? planTitle(v.plan.rows) : top.asking || "The plan waits for you") : top.question || top.asking || row.title;
    const word = top.kind === "plan" ? "Plan" : `${top.name || "A role"} waits for you`;
    const mk = top.kind === "plan" ? "orchestrator" : markOf(v, top.role);
    // The lead and the title are read as one name: "Plan: Three roles, one after another" [R4-18].
    return { ...row, title, name: list.length > 1 ? `${row.name} · ${list.length} waiting` : row.name, lead: () => h("span", { class: "or-kind" }, roleMark(mk, 14), word, h("span", { class: "sr-only", textContent: ": " })) };
  };
  // Home's count counts what waits, not sessions: a session with a plan and a question is two.
  const moreNeeds = (sessions) => (sessions || []).reduce((n, s) => n + (has(s) && s.state === "needs" ? Math.max(0, needsOf(s.orch.needs).length - 1) : 0), 0);

  // ── The plan in its own sheet: #/s/<id>/plan, or p in Crew ──
  let planDialog = null;
  const planRoute = () => {
    const m = location.hash.match(/^#\/s\/([a-f0-9]{8})\/plan$/);
    if (!m) { if (planDialog) planDialog.close(); return; }
    const sid = m[1], s = session(sid);
    if (!has(s) || (planDialog && planDialog.dataset.sid === sid)) return;
    if (planDialog) planDialog.close();
    const body = planBody(sid, "sheet");
    const dialog = h("dialog", { class: "or-sheet", "aria-labelledby": `plan-h-${sid}`, "data-sid": sid },
      h("div", { class: "sheet-head" }, h("h2", { id: `plan-h-${sid}`, tabindex: "-1", autofocus: "" }, roleMark("orchestrator", 15), "The plan"),
        h("button", { type: "button", class: "icon", "data-key": "plan-close", "aria-label": "Close", title: "Close (esc)", onclick: () => dialog.close() }, uiIcon("close"))),
      h("div", { class: "sheet-body" }, body.el));
    planDialog = dialog;
    // Until you move the focus yourself, it goes to Approve as soon as the plan is there to approve.
    let placed = false;
    const place = () => { if (placed) return; const b = dialog.querySelector('.pd-need [data-key="pd-need-pair"], [data-key="plan-approve"]'); if (b) { placed = true; b.focus({ preventScroll: true }); } };
    const wait = watch(sid, () => requestAnimationFrame(() => { const a = document.activeElement; if (!a || a === document.body || a === dialog || a.dataset.key === "plan-close" || (a.matches("h2[tabindex='-1']") && dialog.contains(a))) place(); }));
    dialog.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") placed = placed || e.key === "Tab";
      if (body.el.closestKeys) body.el.closestKeys(e);
      // One Esc closes it, whatever opened it [M9]: the dialog's own cancel can be held back by the browser when the
      // sheet came up without a press of its own (p in Crew goes through the address).
      if (e.key === "Escape" && !e.defaultPrevented && !(e.target.closest && e.target.closest(".or-edit, .or-row.lift"))) { e.preventDefault(); dialog.close(); }
    });
    dialog.addEventListener("close", () => { wait(); body.stop(); if (planDialog === dialog) planDialog = null; if (location.hash === `#/s/${sid}/plan`) history.replaceState(null, "", `#/s/${sid}`); setTimeout(() => { const all = [...document.querySelectorAll(`.crew-layer:not([hidden]) [data-orch-plan="${sid}"]`), ...document.querySelectorAll(`[data-orch-plan="${sid}"]`)]; for (const back of all) { if (!back.offsetParent || back.closest("[inert], [hidden]")) continue; back.focus({ preventScroll: true }); if (document.activeElement === back) break; } }, 0); });
    sheet(dialog);
    body.draw(true);
    requestAnimationFrame(() => { const b = dialog.querySelector('.pd-need [data-key="pd-need-pair"], [data-key="plan-approve"]'); if (b) { placed = true; b.focus({ preventScroll: true }); } else { const t = dialog.querySelector("h2"); if (t) t.focus({ preventScroll: true }); } });  // not Close: its tooltip would take the first Esc [M9]
  };
  // The address may be read before the hub has said the session is an orchestrator's (a cold load, a slow first poll):
  // planRoute then finds nothing to open. So while the address still ends in /plan and no sheet is up, it is asked again
  // for a while, and the sheet opens however late the session's plan arrives.
  let planTry = 0;
  const planSoon = () => {
    const mine = ++planTry, until = Date.now() + 30000;
    (function again() {
      if (mine !== planTry || !/^#\/s\/[a-f0-9]{8}\/plan$/.test(location.hash)) return;
      if (hub.ready) planRoute();
      if (!planDialog && Date.now() < until) setTimeout(again, 250);
    })();
  };
  window.addEventListener("hashchange", () => setTimeout(() => { planRoute(); planSoon(); }, 0));
  window.addEventListener("load", () => setTimeout(planSoon, 0));
  // p in Crew opens the plan; anywhere else it stays the side panel's key (app.js asks first).
  // `dry`: only whether p means the plan here (the key line at the foot says "p plan" then).
  // In Crew means the focus is in the team's layer, or on its pane's own controls while that layer shows (the Crew tab,
  // the head) [R4-14].
  const planKey = (target, dry) => {
    const pane = target && target.closest && target.closest(".pane");
    const layer = target && target.closest && (target.closest(".crew-layer[data-orch]:not([hidden])") || (pane && !target.closest(".chat-log, .chat-dock, .term, .xterm") && [...pane.querySelectorAll(".crew-layer[data-orch]:not([hidden])")].find((x) => x.offsetParent)));
    if (!layer || !on()) return false;
    if (!dry) go(`#/s/${layer.dataset.orch}/plan`);
    return true;
  };

  // ── The team in Crew and Map (crew.js hands its view over to this one for an orchestrator with an approved plan) ──
  // The plan's state as the freshest source has it: this page's feed, else the session's /api/state row.
  const planNow = (sid) => { const f = feeds.get(sid), s = session(sid); return (f && f.data && f.data.plan && f.data.plan.state) || (s && s.orch && s.orch.plan) || ""; };
  const teamPlan = (sid) => ["approved", "stopped"].includes(planNow(sid));
  const crew = (sid, mode, { onJump, onMode, session: sessionOf }, kit) => {
    const s = sessionOf(sid);
    if (!has(s) || !teamPlan(sid) || !kit) return null;
    const el = h("div", { class: "crew-layer", role: "tabpanel", id: `crew-${sid}`, "aria-labelledby": `view-${sid}-crew`, tabindex: "-1", "data-orch": sid });
    const top = h("div", { class: "crew-top" }), main = h("div", { class: "crew-main" }), side = h("div", { class: "crew-side" }), rail = h("div", { class: "crew-rail-box" });
    const seg = h("div", { class: "seg crew-modes", role: "radiogroup", "aria-label": "Show the crew as" });
    const ctx = { mode, picked: null, crew: null, confirm: null, stopping: "", gate: null };
    const confirms = new Map();  // an open confirmation is one element, kept across redraws
    // Tiles | Map, at a desk. A phone has no switch: Crew and Map each open from the session's ⋯ menu [105].
    const drawSeg = () => { seg.hidden = phone.matches; if (phone.matches) { seg.replaceChildren(); return; } fill(seg, [["crew", "Tiles", "grid"], ["map", "Map", "flow"]].map(([m, word, ic]) => h("button", { type: "button", role: "radio", class: ctx.mode === m ? "on" : "", "aria-checked": ctx.mode === m ? "true" : "false",
      tabindex: ctx.mode === m ? "0" : "-1", "data-key": `mode-${m}`, onclick: () => setMode(m, true),
      onkeydown: (e) => { if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) { e.preventDefault(); setMode(ctx.mode === "map" ? "crew" : "map", true); seg.querySelector(".on").focus(); } } },
      uiIcon(ic), h("span", { class: "crew-mode-word", textContent: word })))); };
    top.append(rail, seg);
    el.append(top, h("div", { class: "crew-split" }, main, side));
    let sig = "", dsig = "", owed = false, teamNow = false, passFrom = null, railLeft = 0, railRun = "", heldDraw = false;
    // Moment 1 [99] plays on the first draw that is on screen, and while it plays nothing redraws the board: a redraw
    // replaces the tiles and their rise starts over or, without the class, never runs. A draw asked for meanwhile
    // (a poll, a refresh) is held and done when it ends, as roles.js holds its redraws while a pointer is down.
    const onScreen = () => el.isConnected && !el.hidden && !!el.offsetParent;
    // The moment ends when its last tile and mark have finished (about 460 ms by their own timings), never cut short:
    // the class taken off mid-way would cancel what is still playing. A second, at most, if the browser plays nothing.
    const momentEnds = () => requestAnimationFrame(() => {
      const playing = main.getAnimations ? main.getAnimations({ subtree: true }).filter((a) => /^m-(rise|print)$/.test(a.animationName || "")) : [];
      let ended = false;
      const end = () => { if (!ended) { ended = true; endMoment(); } };
      setTimeout(end, 1000);
      Promise.all(playing.map((a) => a.finished.catch(() => null))).then(() => setTimeout(end, 0));
    });
    const endMoment = () => {
      teamNow = false;
      main.querySelectorAll(".m-team").forEach((n) => n.classList.remove("m-team"));
      if (heldDraw) { heldDraw = false; draw("held"); }
    };
    // A detail opens with the focus on its heading, not on Close: Close's tooltip would take the first Esc [M9].
    const pick = (id) => {
      const was = ctx.picked;
      ctx.picked = ctx.picked === id ? null : id;
      draw(true);
      const t = ctx.picked ? side.querySelector('[data-key="detail-head"]') : was && main.querySelector(`.crew-open[data-id="${CSS.escape(was)}"], .map-node[data-id="${CSS.escape(was)}"]`);
      if (t && t.offsetParent) t.focus({ preventScroll: true });
    };
    const askStop = (key, words, yes, run) => {
      if (confirms.has(key)) return confirms.get(key);
      const box = h("div", { class: "or-confirm", role: "group", "aria-label": words, onkeydown: (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); keep(); } } },
        h("span", { textContent: words }),
        h("button", { type: "button", class: "btn primary", "data-key": `${key}-yes`, textContent: yes, onclick: () => doStop(key, run) }),
        h("button", { type: "button", class: "btn", "data-key": `${key}-no`, textContent: "Keep going", onclick: () => keep() }));
      const keep = () => { confirms.delete(key); ctx.confirm = null; draw(true); focusKey(key); };
      confirms.set(key, box);
      return box;
    };
    const doStop = async (key, run) => {
      if (ctx.stopping) return;
      ctx.stopping = key;
      const btn = confirms.get(key) && confirms.get(key).querySelector(".btn.primary");
      if (btn) { btn.setAttribute("aria-busy", "true"); btn.textContent = "Stopping…"; }
      try {
        if (run) { await post(sid, `runs/${run.id}/stop`, {}); say(`${The(run.who || run.name)} stopped. Its work so far is kept.`); }
        else { const r = await post(sid, "stop", {}); say(`Everything stopped: ${countOf((r.stopped || []).length, "role")}. Their work so far is kept.`); }
      } catch (e) { explain(e); }
      finally { ctx.stopping = ""; confirms.delete(key); ctx.confirm = null; await feed(sid).load(); draw(true); tick(); focusKey(run ? "detail-head" : "stop-all"); }
    };
    const runFor = (v, i) => (v.runs || []).filter((r) => r.row === i + 1).pop() || null;
    const roster = (v) => {
      const rows = (v.plan || {}).rows || [], st = stepsFrom(rows);
      const out = rows.map((r, i) => ({ key: `row-${i}`, role: r.role, name: nameOf(v, r.role), who: whoIn(v, rows, i, st), row: r, i, run: runFor(v, i) }));
      (v.runs || []).filter((r) => !(r.row >= 1 && r.row <= rows.length)).forEach((r) => {  // a run the plan's rows don't place: its role's row, else its own
        const at = out.find((x) => x.role === r.role && !x.run);
        if (at) at.run = r; else out.push({ key: `run-${r.id}`, role: r.role, name: r.name || nameOf(v, r.role), who: r.name || nameOf(v, r.role), row: null, i: out.length, run: r });
      });
      // Who hands over to whom follows the plan's rows (`after`), never the order on screen [R4-S9].
      out.forEach((x) => { x.from = x.row ? (x.row.after || []).map((n) => out[n - 1]).filter(Boolean) : []; x.to = x.row ? out.filter((t) => t.row && (t.row.after || []).includes(x.i + 1)) : []; });
      out.forEach((x) => { x.w = runWords(v, x.run, (x.row && (x.row.after || []).length) ? whoIn(v, rows, x.row.after[x.row.after.length - 1] - 1, st) : ""); x.mk = markOf(v, x.role); if (x.run) x.run = { ...x.run, who: x.who }; });
      return out;
    };
    const leadWords = (v, team, data) => {
      const waits = team.filter((x) => x.w.cls === "waits"), passing = team.filter((x) => x.w.passing), working = team.filter((x) => x.w.cls === "run" && !x.w.passing);
      if (waits.length) return `Waiting with ${the(waits[0].who)} for your answer`;
      if (passing.length) return `Passing your answer to ${the(passing[0].who)}`;
      if (working.length) return `Following ${andList(working.map((x) => the(x.who)))}`;
      const lead = (data && data.lead) || {};
      if ((sessionOf(sid) || {}).state === "working") return lead.now || "Working";
      return lead.said ? lead.said.replace(/\s+/g, " ").slice(0, 160) : team.every((x) => x.run && x.run.end) ? `Every role has ended` : "Waiting";
    };
    const tile = (v, x, k) => {
      const run = x.run, w = x.w, id = x.key;
      const steps = stepsOf(v, x.role);
      const count = run ? run.of : steps ? steps.length : 0;
      const label = `${x.who}: ${w.word}${w.now && w.now !== w.word ? `. ${w.now}` : ""}`;
      return h("article", { class: `crew-tile or-tile ${w.tile} ${ctx.picked === id ? "picked" : ""}${passFrom && passFrom.to === id ? " m-took" : ""}`, style: `--i:${k + 1}` },
        h("header", {}, roleMark(x.mk, 15, k + 1), h("button", { type: "button", class: "crew-open", "data-id": id, "data-key": `tile:${id}`, "aria-expanded": ctx.picked === id ? "true" : "false", "aria-controls": `crew-detail-${sid}`, "aria-label": label, onclick: () => pick(id) }, x.who),
          run && run.started ? h("span", { class: "crew-meta mono", textContent: clockAt(run.started) }) : null),
        w.now ? h("p", { class: `crew-now${w.cls === "waits" || w.cls === "bad" ? " strong" : ""}`, dir: "auto", textContent: w.now }) : null,
        run && run.end === "finished" && (run.handed || []).length ? h("p", { class: "or-over" }, icon("file"), h("code", { title: run.handed[run.handed.length - 1], textContent: base(run.handed[run.handed.length - 1]) }), run.handed.length > 1 ? ` and ${run.handed.length - 1} more` : null) : null,
        w.cls === "waits" ? h("div", { class: "over" }, h("button", { type: "button", class: "btn primary", "data-key": `answer:${id}`, textContent: "Answer", onclick: () => pick(id) })) : null,
        run && run.end === "not finished" && w.cls !== "waits" && (sessionOf(sid) || {}).alive ? h("div", { class: "over" }, carryButton(sid, run, `carry:${id}`)) : null,
        h("footer", {}, stepLine(v, run, x.role, w.word), h("span", { textContent: run ? w.word : count ? countOf(count, "step") : "To come" })));
    };
    const board = (v, data) => {
      const team = roster(v), p = v.plan || {};
      const anyLive = team.some((x) => x.run && !x.run.end);
      const s_ = sessionOf(sid) || {};
      const closed = !s_.alive && team.filter((x) => x.run && x.run.end === "stopped when the session closed");
      const many = team.length > 8;
      const head = h("div", { class: "or-run" },
        h("header", {}, h("b", { textContent: "Plan" }), h("span", { textContent: `${p.state === "stopped" ? "Stopped" : p.by === "hub" ? "Started by itself" : "Approved"} ${clockAt(p.state === "stopped" ? p.halted : p.at)} · ${planTitle(p.rows || []).replace(/^(\w)/, (c) => lower(c))}` }), h("span", { class: "sp" }),
          h("a", { class: "rv-link", href: `#/s/${sid}/plan`, "data-key": "open-plan", "data-orch-plan": sid, textContent: "Open the plan" }),
          anyLive && !confirms.has("stop-all") ? h("button", { type: "button", class: "btn", "data-key": "stop-all", textContent: "Stop everything", onclick: () => { draw(true, "stop-all"); focusKey("stop-all-no"); } }) : null),
        confirms.has("stop-all") ? confirms.get("stop-all") : null,
        // Over eight roles the rail scrolls inside itself: one tab stop, the arrows scroll it [S4].
        h("ol", { class: `or-rail${many ? " many" : ""}`, "aria-label": many ? "The plan's steps" : "The plan, as it runs", tabindex: many ? "0" : undefined, "data-key": "or-rail",
          onkeydown: many ? (e) => railKeys(e) : undefined }, team.map((x, k) => h("li", { class: `${x.w.cls}${passFrom && passFrom.to === x.key ? " m-took" : ""}`, style: `--i:${k}`, "data-role": x.key },
          h("span", { class: "who" }, roleMark(x.mk, 10, k), h("span", { class: "t", title: x.who, textContent: x.who })),
          h("span", { class: "st" }, stepLine(v, x.run, x.role, x.w.word), h("span", { textContent: x.w.word })))),
          h("i", { class: "or-cube", "aria-hidden": "true" })));
      if (ctx.mode === "map") return h("div", { class: `crew-board${teamNow ? " m-team" : ""}` }, closed && closed.length ? closedLine(closed) : null, outsideWarn(sid, v, () => draw(true)), head, mapOf(v, team, data));
      // The lead's edge follows what the orchestrator does: jade while a role works, rose while it waits with a role
      // for you, none when all is done.
      const leadEdge = team.some((x) => x.w.cls === "waits") ? "s-waits" : anyLive || s_.state === "working" ? "s-running" : "";
      const lead = h("div", { class: "crew-grid top" }, h("article", { class: `crew-tile lead or-lead ${leadEdge}`, style: "--i:0", "aria-label": "Orchestrator" },
        h("header", {}, roleMark("orchestrator", 15, 0), h("b", { textContent: "Orchestrator" }), h("span", { class: "crew-meta mono", textContent: modelName(s_.model) || "" })),
        h("p", { class: "crew-big", dir: "auto", textContent: leadWords(v, team, data) }),
        h("footer", {}, h("span", { textContent: v.started ? `Started ${clockAt(v.started)}` : "" }), h("span", { textContent: countOf(team.length, "role") }))));
      // Rose for what waits for you, jade only for "Working now"; what didn't finish comes before what is still to come [100].
      const groups = [["Waits for you", (x) => x.w.cls === "waits", "waits"], ["Working now", (x) => x.w.cls === "run", "go"], ["Not finished", (x) => x.w.cls !== "waits" && x.run && x.run.end && x.run.end !== "finished", ""], ["To come", (x) => !x.run, ""], ["Done", (x) => x.run && x.run.end === "finished", ""]];
      return h("div", { class: `crew-board${teamNow ? " m-team" : ""}` }, closed && closed.length ? closedLine(closed) : null, outsideWarn(sid, v, () => draw(true)), head, lead,
        groups.map(([title, test, cls]) => { const list = team.filter(test); return list.length ? h("section", { class: "crew-sec" }, h("h3", { class: cls, textContent: `${title} · ${list.length}` }), h("div", { class: "crew-grid" }, list.map((x) => tile(v, x, team.indexOf(x))))) : null; }));
    };
    const railKeys = (e) => {
      const ol = e.currentTarget, step = 138;
      const by = e.key === "ArrowRight" || e.key === "ArrowDown" ? step : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -step : e.key === "Home" ? -ol.scrollWidth : e.key === "End" ? ol.scrollWidth : 0;
      if (!by) return;
      e.preventDefault(); e.stopPropagation();
      ol.scrollLeft += by;
      railLeft = ol.scrollLeft;
    };
    const closedLine = (closed) => {
      const s_ = sessionOf(sid) || {};
      return h("div", { class: "fail-line calm", role: "status" }, h("span", { textContent: `The session closed while ${andList(closed.map((x) => the(x.who)))} worked. Nothing was lost: ${closed.some((x) => x.run.worktree && x.run.worktree.branch) ? "its commits are on its branch" : "its work is kept"}, and the orchestrator can wake the same ${closed.length === 1 ? closed[0].name : "roles"}.` }),
        canResume(s_) ? h("button", { type: "button", class: "btn", "data-key": "resume-session", textContent: "Resume the session", onclick: guard(() => resumeSession(s_)) }) : null);
    };
    const mapOf = (v, team, data) => h("div", { class: "or-map" },
      h("div", {}, h("div", { class: `map-node ${team.some((x) => x.w.cls === "waits") ? "s-waits" : team.some((x) => x.run && !x.run.end) ? "s-running" : ""}` }, h("b", {}, roleMark("orchestrator", 12), "Orchestrator"), h("small", { dir: "auto", textContent: leadWords(v, team, data) }))),
      h("div", { class: "or-map-roles" }, team.map((x, k) => {
        const run = x.run, handed = run && run.end === "finished" ? run.handed || [] : [], to = andList(x.to.map((t) => the(t.who)));
        return [h("button", { type: "button", class: `map-node ${x.w.cls === "run" ? "s-running" : x.w.cls === "waits" ? "s-waits" : ""} ${ctx.picked === x.key ? "picked" : ""}`, "data-id": x.key, "data-key": `node:${x.key}`, "aria-label": `${x.who}: ${x.w.word}`, onclick: () => pick(x.key) },
          h("b", {}, roleMark(x.mk, 12), x.who), h("small", {}, stepLine(v, run, x.role, x.w.word), h("span", { textContent: run ? `${x.w.word}${x.w.now && x.w.now !== x.w.word ? ` · ${x.w.now}` : ""}` : x.w.word }))),
          x.to.length ? h("div", { class: `or-hand${handed.length ? " go" : ""}` }, ...(handed.length ? withFiles("Handed over ", handed, ` to ${to}`) : [run && run.end ? `Handed nothing over to ${to}` : `Hands over to ${to} when it is done`]),
            run && run.sent_back ? ` · ${countOf(run.sent_back, "finding")} came back` : null) : null];
      })));
    const detailOf = (v, team) => {
      const x = team.find((t) => t.key === ctx.picked);
      if (!x) return null;
      const run = x.run, w = x.w;
      const steps = stepsOf(v, x.role);
      const done = new Map(((run && run.steps) || []).map((s) => [s.id, s]));
      const told = answeredFor(v, run);
      const gate = run && !told ? (run.waits && ((v.gates || {}).open || []).find((g) => g.id === run.waits.gate)) || openAskOf(v, run) : null;
      if (gate && (!ctx.gate || ctx.gate.id !== gate.id)) { if (ctx.gate) ctx.gate.body.stop(); ctx.gate = { id: gate.id, body: gateBody(sid, gate, "crew") }; }
      if (!gate && ctx.gate && !answeredNow.has(ctx.gate.id)) { ctx.gate.body.stop(); ctx.gate = null; }
      if (ctx.gate) ctx.gate.body.draw();
      const given = x.from.flatMap((t) => (t.run && t.run.end === "finished" ? t.run.handed || [] : []));
      const trail = steps ? steps.map((st) => { const d = done.get(st.id), inHand = run && run.step && run.step.id === st.id;
        const cls = d ? "d" : inHand && (run.state === "working" || told) ? "n" : inHand && run.end === "not finished" ? "x" : "t";
        return h("li", { class: cls }, h("i"), h("span", {}, h("b", { dir: "auto", textContent: st.name || st.id }), d && d.produced ? h("span", {}, "Produced: ", h("code", { title: d.produced, textContent: base(d.produced) })) : cls === "n" ? "In hand" : cls === "x" ? "Not finished" : null,
          gateKind(st) === "wait" && run && run.state === "waits" && !told && run.waits && d && gate && gate.step === st.id ? [h("br"), h("span", { class: "wait", textContent: "Waits for you here" })] : null)); })
        : ((run && run.steps) || []).map((st) => h("li", { class: "d" }, h("i"), h("span", {}, h("b", { dir: "auto", textContent: st.name || st.id }), st.produced ? h("span", {}, "Produced: ", h("code", { textContent: base(st.produced) })) : null)));
      if (!steps && run && run.step) trail.push(h("li", { class: run.state === "working" ? "n" : "t" }, h("i"), h("span", {}, h("b", { textContent: run.step.name }), run.state === "working" ? "In hand" : null)));
      const live = run && !run.end;
      const stopKey = `stop-${x.key}`;
      const version = run && run.version ? run.version : versionOf(v, x.role);
      const answeredHere = ctx.gate && answeredNow.has(ctx.gate.id);
      return h("aside", { class: "crew-detail or-detail", id: `crew-detail-${sid}`, "aria-labelledby": `crew-detail-${sid}-h` },
        h("header", {}, roleMark(x.mk, 15), h("h2", { id: `crew-detail-${sid}-h`, tabindex: "-1", "data-key": "detail-head", textContent: x.who }), h("button", { type: "button", class: "icon", "data-key": "detail-close", "aria-label": "Close", title: "Close (esc)", onclick: () => pick(null) }, uiIcon("close"))),
        h("p", { class: "crew-meta" }, version ? `Version ${version} · ` : "", h("a", { class: "rv-link", href: `#/settings/roles/${encodeURIComponent(x.role)}`, textContent: "Open the role" })),
        (gate || answeredHere) && ctx.gate ? h("div", { class: "crew-block or-ask" }, h("h4", { textContent: gate ? "Waits for you" : "You answered" }), gate && run.end ? h("p", { class: "or-note", "data-key": "answer-first", textContent: `${run.end === "not finished" ? "It ended without finishing" : "It was stopped"}. ${FIRST}` }) : null, ctx.gate.body.el)
          : h("div", { class: "crew-block" }, h("h4", { textContent: run ? (run.end ? "How it ended" : "Now") : "To come" }), h("p", { dir: "auto", textContent: w.now || w.word }),
            run && run.end === "not finished" && !gate && (sessionOf(sid) || {}).alive ? h("div", { class: "hm-acts" }, carryButton(sid, run, `carry-detail:${x.key}`)) : null),
        trail.length ? h("div", { class: "crew-block" }, h("h4", { textContent: "Its steps" }), h("ol", { class: "or-trail" }, trail)) : null,
        run && run.end === "finished" && (run.handed || []).length ? h("div", { class: "crew-block" }, h("h4", { textContent: x.to.length ? `Handed over to ${andList(x.to.map((t) => the(t.who)))}` : "Handed over" }), run.handed.map((f) => h("p", { class: "or-over" }, icon("file"), h("code", { title: f, textContent: f })))) : null,
        given.length ? h("div", { class: "crew-block" }, h("h4", { textContent: "Was handed" }), given.map((f) => h("p", { class: "or-over" }, icon("file"), h("code", { title: f, textContent: f })))) : null,
        run && run.sent_back ? h("div", { class: "crew-block" }, h("h4", { textContent: "Sent back to it" }), h("p", { textContent: `${countOf(run.sent_back, "time")}. The same ${x.name} continues, with what it already knows.` })) : null,
        x.row ? h("div", { class: "crew-block" }, h("h4", { textContent: "What it was given" }), h("p", { dir: "auto", textContent: `The brief, word for word, and the plan's row for this role: ${x.row.does}` })) : null,
        live ? h("div", { class: "crew-block" }, confirms.has(stopKey) ? confirms.get(stopKey) : h("div", { class: "hm-acts" }, h("button", { type: "button", class: "btn", "data-key": stopKey, textContent: "Stop this role", onclick: () => { draw(true, stopKey, run, x.who); focusKey(`${stopKey}-no`); } })), h("p", { class: "or-note", textContent: `Its work so far is kept${run.worktree && run.worktree.branch ? " on its branch" : ""}.` })) : null);
    };
    // Moment 1 [99]: the plan was approved while this page was open and Crew is on screen; or this is the first look on
    // this device at a run that still works or waits. Never for a team whose roles have all ended or stopped.
    const teamMoment = (v, team) => {
      const key = `orch.team.${sid}.${(v.plan || {}).at || 0}`;
      if (played.has(key) || !el.isConnected || el.hidden || !el.offsetParent) return false;
      const ended = team.length > 0 && team.every((x) => x.run && x.run.end);
      const live = team.some((x) => x.run && !x.run.end);
      const firstLook = first(`look:${sid}`);
      const yes = !ended && (sawApproved.has(sid) || (firstLook && live && !store.get(key)));
      if (yes || ended || live) { played.add(key); store.set(key); }
      return yes;
    };
    const draw = (force, confirmKey, run, name) => {
      const f = feed(sid), v = f.data;
      el.dataset.mode = ctx.mode;
      const live = ((v && v.runs) || []).filter((r) => !r.end);
      if (confirmKey) askStop(confirmKey, confirmKey === "stop-all" ? (live.length === 1 ? `Stop ${the(live[0].name)}, and everything with it? Its work so far is kept.` : `Stop all ${NUM[live.length] ? lower(NUM[live.length]) : live.length} roles? Their work so far is kept.`) : `Stop ${the(name)}? Its work so far is kept${run && run.worktree && run.worktree.branch ? " on its branch" : ""}.`, confirmKey === "stop-all" ? "Stop everything" : `Stop ${the(name)}`, run);
      if (!v) {
        if (f.error) fill(main, retryLine(f.error === NO_ANSWER ? "The team didn't load: the hub didn't answer." : f.error, () => f.load()));
        else if (!main.firstChild) fill(main, h("div", { class: "crew-board or-skel", "aria-busy": "true" }, h("span", { class: "sr-only", textContent: "Loading the team" }), h("span", { class: "skel", style: "--w:100%;height:52px" }), h("span", { class: "skel", style: "--w:100%;height:120px" }), h("span", { class: "skel", style: "--w:100%;height:120px" })));
        return;
      }
      // Moment 2: a role ended and the next one started since the last look, on this screen. Said aloud always; the
      // square travels only with motion on.
      if (f.prev && !passFrom) {
        const before = new Map((f.prev.runs || []).map((r) => [r.id, r]));
        const started = (v.runs || []).find((r) => !before.has(r.id) && r.state === "working");
        const ended = (v.runs || []).find((r) => r.end === "finished" && before.has(r.id) && !before.get(r.id).end);
        if (started && ended && first(`pass:${started.id}`)) { const team = roster(v); const a = team.find((x) => x.run && x.run.id === ended.id), b = team.find((x) => x.run && x.run.id === started.id); if (a && b) { say(`${The(a.who)} handed over to ${the(b.who)}.`); if (!stillMotion()) passFrom = { from: a.key, to: b.key }; } }
      }
      // Nothing is drawn off screen: the first draw on screen is the team's first, so it can carry the moment.
      if (!onScreen()) { sig = ""; return; }
      if (teamNow && force !== true) { heldDraw = true; return; }  // the moment plays: only your own press redraws
      const team = roster(v);
      if (!teamNow && teamMoment(v, team)) {
        teamNow = !stillMotion(); force = true;
        if (teamNow) { el.dataset.teams = Number(el.dataset.teams || 0) + 1; momentEnds(); }  // how many times the team appeared here: once
      }
      const key = JSON.stringify([ctx.mode, ctx.picked, [...confirms.keys()], ctx.stopping, v.plan, v.runs, v.gates, v.roles, outsideOf(v).length, outsideOpen.has(sid), (sessionOf(sid) || {}).state, (sessionOf(sid) || {}).alive, ctx.crew && ctx.crew.lead, phone.matches]);
      if (!force && key === sig) return;
      if (!force && busyIn(el)) { owed = true; owe(el, redo); return; }
      sig = key; owed = false;
      drawSeg();
      const keep = main.scrollTop;
      const oldRail = main.querySelector(".or-rail");
      if (oldRail) railLeft = oldRail.scrollLeft;
      refillKeep(main, board(v, ctx.crew));
      // The detail is drawn again only when what it shows changed, and keeps its focus: a question in it is the same
      // element across polls, as in the conversation [R4-M1].
      const x = team.find((t) => t.key === ctx.picked);
      const dkey = JSON.stringify([ctx.picked, x && [x.run, x.w, x.row, x.who], v.gates, v.roles, [...confirms.keys()].filter((k) => k !== "stop-all"), ctx.stopping, ctx.gate && answeredNow.has(ctx.gate.id), team.map((t) => [t.key, t.who, t.run && t.run.end, t.run && t.run.handed]), (sessionOf(sid) || {}).alive, phone.matches]);
      if (force === true || dkey !== dsig || !side.firstChild !== !x) {
        dsig = dkey;
        const had = focusIn(side);
        const more = detailOf(v, team);
        refillKeep(side, more, { had, fallback: () => side.querySelector('[data-key="detail-head"]') });
        el.classList.toggle("with-detail", !!more);
      }
      main.scrollTop = keep;
      // The rail keeps where you scrolled it; when another role starts working it is brought into view.
      const ol = main.querySelector(".or-rail");
      if (ol) {
        ol.scrollLeft = railLeft;
        const running = team.find((x) => x.w.cls === "run" || x.w.cls === "waits");
        if (running && running.key !== railRun && ol.scrollWidth > ol.clientWidth) {
          const cell = ol.querySelector(`[data-role="${running.key}"]`);
          if (cell) { const r = ol.getBoundingClientRect(), c = cell.getBoundingClientRect(); if (c.left < r.left || c.right > r.right) { ol.scrollLeft += c.left < r.left ? c.left - r.left - 8 : c.right - r.right + 8; railLeft = ol.scrollLeft; } }
        }
        railRun = running ? running.key : "";
      }
      if (passFrom) {
        const move = passFrom; passFrom = null;
        const a = main.querySelector(`.or-rail [data-role="${move.from}"]`), b = main.querySelector(`.or-rail [data-role="${move.to}"]`), cube = main.querySelector(".or-rail .or-cube");
        if (a && b && cube && a.offsetParent) {
          const r = cube.parentElement.getBoundingClientRect(), ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
          const sl = cube.parentElement.scrollLeft;
          cube.style.setProperty("--x0", `${ra.right - r.left + sl - 16}px`); cube.style.setProperty("--y0", `${ra.bottom - r.top - 4}px`);
          cube.style.setProperty("--x1", `${rb.left - r.left + sl + 10}px`); cube.style.setProperty("--y1", `${rb.bottom - r.top - 4}px`);
          cube.classList.add("go");
          el.dataset.passes = Number(el.dataset.passes || 0) + 1;  // how many handovers played here: once each
          setTimeout(() => cube.classList.remove("go"), 400);
        }
        setTimeout(() => main.querySelectorAll(".m-took").forEach((n) => n.classList.remove("m-took")), 600);
      }
    };
    const setMode = (m, told) => { if (m !== ctx.mode) { ctx.mode = m; } drawSeg(); draw(true); if (told && onMode) onMode(m); };
    drawSeg();
    // The timeline of your prompts and the lead's words come from crew.js's own feed, as for any session.
    let stopCrew = null, stopOrch = null;
    const start = () => {
      if (!stopOrch) stopOrch = watch(sid, () => draw());
      if (!stopCrew) stopCrew = kit.watch(sid, (data) => { if (!data) return; ctx.crew = data; const place = kit.railPlace(rail); kit.refill(rail, kit.timeline(data, { onJump, size: el.dataset.size || "", was: place })); draw(); });
    };
    const resize = new ResizeObserver(() => { if (!sig && onScreen()) draw("sys"); const w = main.clientWidth || el.clientWidth; const size = w >= 1100 ? "xl" : w >= 720 ? "l" : w >= 420 ? "m" : "s"; if (size !== el.dataset.size) el.dataset.size = size; });
    resize.observe(el);
    start();
    requestAnimationFrame(() => draw("sys"));  // the first draw that is on screen: where moment 1 can play
    function redo() { if (owed && !busyIn(el)) draw(); }
    // The key line says what p does here: the plan, not the panel.
    el.addEventListener("focusin", () => { if (typeof drawStatus === "function") drawStatus(); });
    el.addEventListener("focusout", () => setTimeout(() => { if (typeof drawStatus === "function") drawStatus(); }, 0));
    el.crewClose = () => pick(null);
    return {
      el,
      get picked() { return ctx.picked; },
      setMode: (m) => setMode(m, false),
      pick: (id) => { const team = feed(sid).data ? roster(feed(sid).data) : []; const x = team.find((t) => t.key === id || (t.run && t.run.id === id) || t.role === id); ctx.picked = x ? x.key : null; draw(true); },
      pause: () => { if (stopCrew) { stopCrew(); stopCrew = null; } if (stopOrch) { stopOrch(); stopOrch = null; } },
      resume: () => { start(); requestAnimationFrame(() => draw("sys")); },
      refresh: () => draw("sys"),
      destroy: () => { if (stopCrew) stopCrew(); if (stopOrch) stopOrch(); if (ctx.gate) ctx.gate.body.stop(); resize.disconnect(); el.remove(); },
    };
  };
  // A Crew opened while the plan still waits is the plain one; it becomes the team's the moment the plan is approved,
  // in place, without a reload [M1]. crew.js hands its plain view here; app.js keeps the object it got.
  const later = (sid, plain, make) => {
    const s = session(sid);
    const pending = !known() && s && s.orch && !s.orch.off;  // the settings haven't answered: wait for them [R4-S10]
    if (!pending && (!has(s) || !["none", "waits", ""].includes(planNow(sid)))) return plain;
    let cur = plain, mode = null, paused = false, swapped = false;
    const stop = watch(sid, (f) => {
      if (swapped || !f.data || !["approved", "stopped"].includes((f.data.plan || {}).state)) return;
      const team = make(mode);
      if (!team) return;
      swapped = true;
      setTimeout(stop, 0);
      const old = cur.el, had = old.contains(document.activeElement);
      team.el.crewLeave = old.crewLeave;
      team.el.hidden = old.hidden;
      if (old.parentNode) old.replaceWith(team.el);
      cur.destroy();
      cur = team;
      if (paused) team.pause(); else team.refresh();
      if (had) team.el.focus({ preventScroll: true });
    });
    return {
      get el() { return cur.el; },
      get picked() { return cur.picked; },
      setMode: (m) => { mode = m; cur.setMode(m); },
      pick: (id) => cur.pick(id),
      pause: () => { paused = true; cur.pause(); },
      resume: () => { paused = false; cur.resume(); },
      destroy: () => { stop(); cur.destroy(); },
    };
  };

  // ── New session: how it starts, a .seg under Mode; One session is chosen ──
  const picker = (projectName, repaint) => {
    if (!on()) return null;
    let orch = false, check = null, asked = "";
    const ask = (mode) => {
      const key = `${projectName}|${mode || ""}`;
      if (asked === key) return;
      asked = key;
      api(`/api/orch/check?project=${encodeURIComponent(projectName)}&mode=${encodeURIComponent(mode || "")}`).then((d) => { check = d; repaint(); }, () => { check = { failed: true }; repaint(); });
    };
    const choose = (value) => { orch = value; repaint(); };
    const keys = (e) => { if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) { e.preventDefault(); choose(!orch); requestAnimationFrame(() => { const b = document.querySelector('.or-start [aria-checked="true"]'); if (b) b.focus(); }); } };
    return {
      el: ({ tasks, agent, mode }) => {
        if (!on()) return null;
        if (orch) ask(mode);
        const blocked = tasks > 1 ? "An orchestrator is one session with one task: take the other agents out first." : "";  // Run as steps aside by itself [108]
        const names = check && check.roles ? check.roles.map((r) => r.name || r.id) : [];
        return h("div", { class: "choice or-start" }, h("h2", { id: `or-start-${projectName}`, textContent: "How it starts" }),
          h("div", { class: "seg", role: "radiogroup", "aria-labelledby": `or-start-${projectName}` },
            [[false, "One session"], [true, "With an orchestrator"]].map(([value, word]) => h("button", { type: "button", role: "radio", class: orch === value ? "on" : "", "aria-checked": orch === value ? "true" : "false", tabIndex: orch === value ? 0 : -1, "data-key": `start-${value ? "orch" : "one"}`, textContent: word, onclick: () => choose(value), onkeydown: keys }))),
          h("p", { class: "or-note", textContent: orch ? `It plans a small team${names.length ? ` from ${andList(names)}` : ""} and shows you the plan before anyone starts.` : "Claude works alone, as today. Right for one small change." }),
          orch && blocked ? h("div", { class: "or-warn", role: "alert" }, icon("warn"), h("span", { textContent: blocked })) : null,
          orch && check && check.failed ? h("p", { class: "or-note", textContent: "The roles couldn't be checked. Starting still works; the plan says what is missing." }) : null,
          orch && check && (check.missing || []).length ? h("div", { class: "or-warn", role: "status" }, icon("warn"), h("span", {}, `${countOf(check.missing.length, "skill")} the roles name ${check.missing.length === 1 ? "isn't" : "aren't"} installed on this Mac: `,
            check.missing.flatMap((m, i) => [i ? "; " : "", h("code", { textContent: m.skill }), ` (${(check.roles.find((r) => r.id === m.role) || {}).name || m.role})`]), ". Those roles would start without them. ", h("a", { class: "rv-link", href: "#/settings/roles", textContent: "Open Roles" }))) : null);
      },
      body: () => orch && on() ? { orchestrator: true } : {},
      chosen: () => orch && on(),
    };
  };

  // ── New session's "Run as" [108, spec 1.7]: Claude, the hub's roles, the person's agent files. A role starts a normal
  // session with its text added (POST /api/sessions {role}); an agent file runs with --agent, as today. app.js's composer
  // asks this for its pill, its row in More options, the preview's flag, the line under the box and the start's body;
  // with the feature off it isn't asked and the composer is exactly as before. ──
  // Kept for this tab (sessionStorage), so a reload or the trip to Settings › Roles and back keeps what was chosen [113].
  const tabKept = (key) => { let o = {}; try { o = JSON.parse(sessionStorage.getItem(key)) || {}; } catch { o = {}; } return Object.assign(Object.create(null), o && typeof o === "object" ? o : {}); };  // keyed by project: no prototype
  const tabKeep = (key, o) => { try { sessionStorage.setItem(key, JSON.stringify(o)); } catch { /* kept until the page goes */ } };
  const RUN_ROLE = tabKept("runAs.role");  // the role chosen per project, so the box and More options agree, as prefs.agent does
  let rolesList = null, rolesAsk = null, rolesAt = 0, openMenu = null;  // null: not asked; "loading"; "failed"; or the roles that are on, in Settings' order
  const RUN_FILE = tabKept("runAs.file");  // the agent file chosen per project: kept on the way to Make it a role and back [S2]
  const loadRoles = (then, fresh) => {
    if (fresh && rolesAsk && Date.now() - rolesAt > 3000) rolesAsk = null;  // each new box asks again: a role turned off since isn't offered [M8]
    if (rolesAsk) return rolesAsk.then(then);
    rolesAt = Date.now();
    rolesList = "loading";
    rolesAsk = api("/api/roles").then((d) => { rolesList = ((d && d.roles) || []).filter((r) => !r.off && !r.broken && r.name); },
      () => { rolesList = "failed"; rolesAsk = null; });
    return rolesAsk.then(then);
  };
  const runAs = (projectName, { paint, setAgent, orch }) => {
    if (known() && !on()) return null;
    // A composer made before the settings answered: it offers nothing of Run as until they do, then paints again with it
    // or, the feature off, is made again as it was before the feature (app.js's own pill and menu) [R4-S10].
    if (!known()) {
      const then = () => { if (!known()) return; window.removeEventListener("hub:settings", then); if (on()) paint(); else if (typeof page !== "undefined" && typeof render === "function") { page.key = ""; render(); } };
      window.addEventListener("hub:settings", then);
    }
    const checks = new Map();  // project|mode → /api/orch/check, for the skills a role names that this project lacks
    let aside = false;
    const roles = () => Array.isArray(rolesList) ? rolesList : [];
    // The roles are asked for only once something shows them: New session's More options, the list, or a role already
    // chosen. A page load that doesn't show any asks nothing [R4-24].
    let asked = false, full = false;
    const ensure = () => { if (asked) return; asked = true; loadRoles(() => paint(), true); };
    const chosenRole = () => { const id = own(RUN_ROLE, projectName); if (!id) return null; ensure(); if (!Array.isArray(rolesList)) return rolesList === "failed" ? null : { id, name: id, pending: true }; return roles().find((r) => r.id === id) || null; };
    const pickRole = (id) => { if (id) RUN_ROLE[projectName] = id; else delete RUN_ROLE[projectName]; tabKeep("runAs.role", RUN_ROLE); };
    if (own(RUN_FILE, projectName) && !own(RUN_ROLE, projectName)) setAgent(own(RUN_FILE, projectName));
    const chooseFile = (name) => { if (name) RUN_FILE[projectName] = name; else delete RUN_FILE[projectName]; tabKeep("runAs.file", RUN_FILE); setAgent(name); };
    const value = (agent) => { const r = chosenRole(); return r ? { kind: "role", text: r.name } : agent ? { kind: "file", text: agent } : { kind: "claude", text: "Claude" }; };
    const isAside = () => !!(orch && orch());
    const watchAside = (agent) => {
      const now = isAside();
      if (now && !aside && value(agent).kind !== "claude") say("Run as is set aside: the orchestrator hands the work to roles itself.");
      aside = now;
    };
    const menu = (anchor, agent, agents) => {
      if (openMenu) openMenu.close(false);
      ensure();
      const v = value(agent), rect = anchor.getBoundingClientRect();
      let popup = null;
      // Pressing the pill again closes it [R4-15]; aria-expanded says whether it is open.
      const close = (refocus = true) => {
        popup.remove(); document.removeEventListener("mousedown", away, true); window.removeEventListener("hashchange", left);
        if (openMenu && openMenu.popup === popup) openMenu = null;
        document.querySelectorAll('[data-key="runas"]').forEach((b) => b.setAttribute("aria-expanded", "false"));
        if (refocus && anchor.isConnected) anchor.focus();
      };
      const left = () => close(false);
      const away = (e) => { if (!popup.contains(e.target) && !(e.target.closest && e.target.closest('[data-key="runas"]'))) close(); };
      const choose = (run) => () => { run(); close(); paint(); };
      const row = (on, label, more, body, run, key) => h("button", { type: "button", role: "menuitemradio", "aria-checked": on ? "true" : "false", class: on ? "on" : "", "data-key": key, onclick: choose(run) },
        body, h("span", { class: "menu-text" }, label, more ? h("small", { dir: "auto", textContent: more }) : null), on ? svg(UI.check) : null);
      const group = (id, title, line, rows) => h("div", { role: "group", "aria-labelledby": `${id}-h`, "aria-describedby": line ? `${id}-d` : undefined },
        h("div", { class: "menu-group", id: `${id}-h`, textContent: title }), line ? h("div", { class: "or-runas-line", id: `${id}-d`, textContent: line }) : null, rows);
      const roleRows = rolesList === "loading" ? [h("div", { class: "or-runas-skel", "aria-busy": "true" }, h("span", { class: "sr-only", textContent: "Loading the roles" }), h("span", { class: "skel", style: "--w:70%;height:14px" }))]
        : rolesList === "failed" ? [h("button", { type: "button", role: "menuitem", "data-key": "runas-roles-retry", onclick: (e) => { e.stopPropagation(); loadRoles(() => { close(false); menu(anchor, agent, agents); }); rolesList = "loading"; fill(e.currentTarget, h("span", { class: "menu-text" }, h("b", { textContent: "Loading the roles…" }))); } },
          h("span", { class: "menu-text" }, h("b", { textContent: "The roles didn't load. Try again" })))]
        : roles().map((r) => row(v.kind === "role" && chosenRole().id === r.id, h("b", { dir: "auto" }, r.name, r.draft ? h("span", { class: "tag", textContent: "Draft" }) : null), r.use_when,
          roleMark(r.mark || r.id, 14), () => { pickRole(r.id); chooseFile(""); }, `runas-role:${r.id}`));
      const hasRoles = rolesList === "loading" || rolesList === "failed" || roles().length > 0;
      popup = h("div", { class: "popup menu or-runas", role: "menu", "aria-label": "Run as", style: `left:${Math.max(8, Math.min(rect.left, window.innerWidth - 340))}px`,
        onkeydown: (e) => {
          const rows = [...popup.querySelectorAll("button")];
          const at = rows.indexOf(document.activeElement);
          if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); return; }
          if (e.key === "Tab") { close(); return; }
          const to = e.key === "ArrowDown" ? (at + 1) % rows.length : e.key === "ArrowUp" ? (at - 1 + rows.length) % rows.length : e.key === "Home" ? 0 : e.key === "End" ? rows.length - 1 : -1;
          if (to >= 0) { e.preventDefault(); rows[to].focus(); }
        } },
        row(v.kind === "claude", h("b", { textContent: "Claude" }), "The main agent, with no special role", null, () => { pickRole(""); chooseFile(""); }, "runas-claude"),
        hasRoles ? group("runas-roles", "Roles", "", roleRows) : null,
        agents.length ? group("runas-files", "Agent files", "Each runs in place of Claude Code's own instructions.",
          agents.map((a) => row(v.kind === "file" && agent === a.name, h("b", { class: "mono", dir: "auto", textContent: a.name }), a.description, null, () => { pickRole(""); chooseFile(a.name); }, `runas-file:${a.name}`))) : null);
      (anchor.closest("dialog") || document.body).append(popup);
      openMenu = { popup, close };
      anchor.setAttribute("aria-expanded", "true");
      // Opened before the roles came: drawn again with them, where it was.
      if (!Array.isArray(rolesList) && rolesList !== "failed") loadRoles(() => { if (popup.isConnected) { const at = document.querySelector('[data-key="runas"]') || anchor; close(false); menu(at, agent, agents); } });
      const under = window.innerHeight - rect.bottom - 14, over = rect.top - 14, above = under < Math.min(popup.scrollHeight, window.innerHeight * 0.6) && over > under;
      popup.style.setProperty("--menu-room", `${Math.round(Math.max(120, above ? over : under))}px`);
      if (above) popup.style.bottom = `${window.innerHeight - rect.top + 6}px`; else popup.style.top = `${rect.bottom + 6}px`;
      document.addEventListener("mousedown", away, true);
      window.addEventListener("hashchange", left);
      const first = popup.querySelector("button.on") || popup.querySelector("button");
      if (first && !phone.matches) first.focus(); else { popup.tabIndex = -1; popup.focus(); if (first) first.scrollIntoView({ block: "nearest" }); }
    };
    const pillOf = (agent, agents) => {
      const v = value(agent);
      return h("button", { type: "button", class: "pill or-runas-pill", title: "Run as", "aria-haspopup": "menu", "aria-expanded": openMenu ? "true" : "false", "aria-label": `Run as: ${v.text}`, "data-key": "runas",
        onclick: (e) => { if (openMenu) openMenu.close(true); else menu(e.currentTarget, agent, agents); }, onkeydown: (e) => { if (e.key === "ArrowDown" && !openMenu) { e.preventDefault(); menu(e.currentTarget, agent, agents); } } },
      h("span", { class: v.kind === "file" ? "mono" : "", dir: "auto", textContent: v.text }), svg(UI.updown));
    };
    const offered = (agents) => agents.length > 0 || roles().length > 0;
    return {
      // The box's toolbar: today's rule (an agent file exists), or whatever isn't Claude is chosen; never while an
      // orchestrator is chosen (the box has no such choice, so only More options sets it aside).
      pill: (agent, agents) => { if (!on()) return null; watchAside(agent); return !isAside() && (agents.length || value(agent).kind !== "claude") ? pillOf(agent, agents) : null; },
      // More options: a row beside How it starts when there is anything to run as.
      row: (agent, agents) => {
        if (!on()) return null;
        full = true; ensure();  // More options is only on New session
        watchAside(agent);
        if (!offered(agents) && value(agent).kind === "claude") return null;
        return h("div", { class: "choice or-runas-row" }, h("h2", { textContent: "Run as" }),
          isAside() ? h("p", { class: "or-note", "data-key": "runas-aside", textContent: "The orchestrator hands the work to roles itself. You see its plan first." }) : pillOf(agent, agents));
      },
      // The preview prints what the hub will run: the role's file is written at the start, in the session's own folder.
      // With an orchestrator the hub adds its own text and the team (hub_orch: orchestrator.md, agents.json) [R4-12].
      flag: (agent) => !on() ? (agent ? `--agent ${agent}` : null) : isAside() ? "--append-system-prompt-file …/<session id>/orchestrator.md --agents …" : chosenRole() ? "--append-system-prompt-file …/<session id>/role.md" : agent ? `--agent ${agent}` : null,
      note: (agent, mode, display) => {
        if (!on() || isAside()) return null;
        const r = chosenRole();
        if (agent && !r) return h("span", { class: "or-runas-note" }, h("code", { textContent: agent }), " is an agent file: it runs in place of Claude Code's own instructions. A role adds to them instead. ",
          h("a", { class: "rv-link", href: "#/settings/roles", "data-key": "runas-make", textContent: "Make it a role", onclick: (e) => { e.preventDefault(); go("#/settings/roles"); focusMake(agent); } }));
        if (!r || r.pending || !full) return null;  // what a project lacks is checked on New session only
        const key = `${projectName}|${mode || ""}`;
        if (!checks.has(key)) { checks.set(key, { asking: true }); api(`/api/orch/check?project=${encodeURIComponent(projectName)}&mode=${encodeURIComponent(mode || "")}`).then((d) => { checks.set(key, d || {}); paint(); }, () => { checks.set(key, {}); }); }
        const lacks = ((checks.get(key) || {}).missing || []).filter((m) => m.role === r.id).map((m) => m.skill);
        if (!lacks.length) return null;
        return h("div", { class: "or-warn", role: "status", "data-key": "runas-missing" }, icon("warn"), h("span", {}, `${The(r.name)} names the ${lacks.length === 1 ? "skill" : "skills"} `,
          lacks.flatMap((sk, i) => [i ? (i === lacks.length - 1 ? " and " : ", ") : "", h("code", { textContent: sk })]),
          `, which ${lacks.length === 1 ? "isn't" : "aren't"} installed for ${display}. It would start without ${lacks.length === 1 ? "it" : "them"} and say nothing. `,
          h("a", { class: "rv-link", href: `#/settings/roles/${encodeURIComponent(r.id)}`, textContent: "Open the role" })));
      },
      // What the start sends: the role, or the agent file (today's field), and neither beside an orchestrator.
      body: (agent, here) => { if (!on()) return { agent: here ? agent || "" : "" }; const r = chosenRole(); if (!here || isAside()) return { agent: "" }; return r && !r.pending ? { role: r.id, agent: "" } : { agent: agent || "" }; },
    };
  };
  // Settings › Roles, with the focus on that file's "Make it a role": nothing is made from New session.
  const focusMake = (name) => {
    let tries = 0;
    const find = () => { const b = document.querySelector(`button[aria-label="Make ${name.replace(/["\\]/g, "\\$&")} a role"]`); if (b) { b.scrollIntoView({ block: "center" }); b.focus(); return; } if (++tries < 40) setTimeout(find, 100); };
    setTimeout(find, 60);
  };
  // The session panel's Session block: what a session was started as.
  const runAsRow = (s, spRow) => {
    if (!on() || !s || s.kind !== "claude") return null;
    if (s.role && s.role.id) return spRow("Run as", h("a", { class: "rv-link", href: `#/settings/roles/${encodeURIComponent(s.role.id)}`, "data-key": "sp-runas", textContent: `${s.role.name || s.role.id}${s.role.version ? `, version ${s.role.version}` : ""}` }));
    if (s.agent) return spRow("Run as", h("span", {}, h("code", { textContent: s.agent }), ", an agent file"));
    return null;
  };

  // ── The quiet line under the session, in the sidebar and on Home ──
  // With the switch off [110] a session that waits for your answer says so in the sidebar (where: "side") and in its
  // own conversation, and nowhere else. The server's row says it ("… switched off: turn it on to answer").
  const offWaits = (s) => !!(s && s.orch && s.orch.off && /turn it on to answer/.test(s.orch.line || ""));
  const line = (s, where) => has(s) && s.orch.line ? s.orch.line : where === "side" && offWaits(s) ? "Orchestrator is switched off" : null;

  // The sidebar keeps a finished orchestrator's second line while a role of it works or waits, or something waits for you.
  // The line takes the place of the last message while there is something to say: what needs you, a role at work, or
  // that it stopped without a plan ("No plan yet", which would otherwise look like a session that finished).
  const busy = (s) => offWaits(s) || has(s) && (s.orch.line === "No plan yet" || needsOf(s.orch.needs).length > 0 || (s.orch.roles || []).some((r) => r.state === "working" || r.state === "waits"));

  // ── The session's head: an orchestrator that needs you leads to what it waits on, whatever view is open [R4-S13] ──
  // The plan opens as its sheet (over Terminal too); a role's question opens the conversation with the focus on it.
  const openAsk = (sid) => {
    const pane = document.querySelector(`.pane[data-sid="${sid}"]`);
    if (!pane) return;
    const layer = pane.querySelector(".crew-layer:not([hidden])");
    if (layer && layer.crewLeave) layer.crewLeave();
    const chatTab = pane.querySelector(`#view-${sid}-chat`);
    if (chatTab && chatTab.getAttribute("aria-selected") !== "true") chatTab.click();
    const put = (tries) => {
      const b = pane.querySelector('.chat-log .or-ask[data-need="gate"] .qa-opt[role=radio], .chat-log .or-ask[data-need="gate"] .qa-input');
      if (!b || !b.offsetParent) { if (tries < 30) setTimeout(() => put(tries + 1), 100); return; }
      b.closest(".or-ask").scrollIntoView({ block: "nearest" });
      b.focus({ preventScroll: true });
    };
    put(0);
  };
  const headAct = (s) => {
    if (!has(s)) return null;
    const top = ordered(s.orch.needs)[0];
    if (!top) return null;
    if (top.kind === "plan") return h("button", { type: "button", class: "strip-act", "data-key": "head-plan", "data-orch-plan": s.id, onclick: () => go(`#/s/${s.id}/plan`) }, "Open the plan");
    return h("button", { type: "button", class: "strip-act", "data-key": "head-ask", onclick: () => openAsk(s.id) }, `Answer ${the(top.name || "role")}`);
  };

  // ── The team's moment is remembered per session and plan (localStorage orch.team.<sid>.<at>): what was kept for a
  // session that is gone or closed is taken away, and all of it while the feature is off [R4-23]. ──
  const prune = () => {
    if (!known() || typeof S === "undefined" || !S || !Array.isArray(S.sessions)) return;
    const live = new Set(S.sessions.filter((x) => x.alive).map((x) => x.id));
    try {
      const keys = [];
      for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (k && k.startsWith("orch.team.")) keys.push(k); }
      keys.forEach((k) => { const sid = k.split(".")[2]; if (!on() || !live.has(sid)) localStorage.removeItem(k); });
    } catch { /* nothing kept */ }
  };
  window.addEventListener("hub:settings", () => setTimeout(prune, 0));
  // Settings arrived: everything drawn before them as if there were no orchestrator (Home's rows and card, the sidebar's
  // line, a session's head and its box's placeholder) is drawn again, once [R4b]. Parts that wait by themselves (the
  // conversation's box, Crew, Run as, New session) do so on the same event.
  let arrived = false;
  window.addEventListener("hub:settings", () => {
    if (arrived || !known()) return;
    arrived = true;
    if (!on() || !(S.sessions || []).some((s) => s.orch && !s.orch.off)) return;
    setTimeout(() => {
      if (typeof page !== "undefined" && page.update) page.update();
      if (typeof drawSide === "function") { sideKey = ""; drawSide(); }
    }, 0);
  });
  window.addEventListener("load", () => setTimeout(function wait() { if (hub.ready && known()) prune(); else setTimeout(wait, 500); }, 2000));

  window.hubOrch = { on, has, line, busy, chatBox, placeholder, sheet: homeSheet, needRow, moreNeeds, crew, later, planKey, picker, runAs, runAsRow, headAct, mark: roleMark, feed, watch };
})();
