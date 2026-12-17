"use strict";
// The orchestrator's pages: its plan and your answer to it, a role's question, the team in Crew and Map, the quiet line
// under the session, Home's card for each thing that needs you, and how New session starts one.
// Everything reads GET /api/orch/<sid> (hub_orch.view) and answers through POST /api/orch/<sid>/plan, /gates/<id>,
// /runs/<id>/stop and /stop. Nothing here runs, draws or asks for anything unless the feature is on (Settings ›
// Features › Orchestrator and roles) and the session is an orchestrator's (its /api/state row carries `orch`). Off, a
// session and Home look exactly as they did before. app.js and crew.js reach it through window.hubOrch (the list is at
// the end); each of their hooks is one line that falls back to what they did before.
(() => {
  const on = () => feature("orchestrator");
  const has = (s) => !!(s && s.orch) && on();
  const SID = /^[a-f0-9]{8}$/;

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
    if (window.hubRoles && typeof hubRoles.mark === "function") { const m = hubRoles.mark(id, size); if (i !== null) m.style.setProperty("--i", i); return m; }
    const cells = GLYPH[id] ? GLYPH[id].split(" ").map((c) => c.split(",").map(Number)) : glyphCells(id || "role");
    const el = h("span", { class: "mark role", "aria-hidden": "true", style: `width:${size}px;height:${size}px${i !== null ? `;--i:${i}` : ""}` });
    el.innerHTML = `<svg viewBox="0 0 5 5" fill="currentColor" shape-rendering="crispEdges" aria-hidden="true">${cells.map(([x, y], p) => `<rect x="${x}" y="${y}" width="1" height="1" style="--p:${p}"/>`).join("")}</svg>`;
    return el;
  };
  const markOf = (v, roleId) => { const r = ((v && v.roles) || []).find((x) => x.id === roleId); return GLYPH[roleId] ? roleId : (r && r.mark) || roleId; };
  const ICON = {
    grip: '<g fill="currentColor" stroke="none"><rect x="5" y="3" width="2" height="2"/><rect x="9" y="3" width="2" height="2"/><rect x="5" y="7" width="2" height="2"/><rect x="9" y="7" width="2" height="2"/><rect x="5" y="11" width="2" height="2"/><rect x="9" y="11" width="2" height="2"/></g>',
    warn: '<path d="M8 2.5 14 13H2Z"/><path d="M8 6.5v3M8 11.2v.1"/>',
    file: '<path d="M4 2.5h5l3 3v8H4Z"/><path d="M9 2.5v3h3"/>',
    check: '<path d="m3.5 8.5 3 3 6-7"/>',
    up: '<path d="M8 13V3.5M4 7.5l4-4 4 4"/>',
  };
  const icon = (name) => svg(ICON[name] || UI[name] || "");

  // ── Words ──
  const NUM = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"];
  const lower = (w) => w.toLowerCase();
  const q = (text) => `“${text}”`;
  const andList = (items) => items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
  const clockAt = (at) => at ? new Date(at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "";
  const howLong = (secs) => { const m = Math.max(1, Math.round(secs / 60)); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min`; };
  const base = (path) => String(path || "").split("/").filter(Boolean).pop() || String(path || "");
  const the = (name) => `the ${name}`;
  const The = (name) => `The ${name}`;
  // Running text with file names in it: the names in <code>, the sentence one block (never a flex row of columns).
  const withFiles = (before, files, after) => [before, ...files.flatMap((f, i) => [i ? (i === files.length - 1 ? " and " : ", ") : "", h("code", { textContent: base(f), title: f })]), after];
  const offline = () => hub.down || navigator.onLine === false;

  // ── One feed per session: /api/orch/<sid>, asked every 2.5 s while something on screen shows it ──
  const feeds = new Map();
  const feed = (sid) => {
    let f = feeds.get(sid);
    if (f) return f;
    f = { sid, data: null, prev: null, error: "", fns: new Set(), timer: 0, busy: null, at: 0, raw: "" };
    f.load = () => {
      if (!on() || !SID.test(sid)) return Promise.resolve(null);
      if (f.busy) return f.busy;
      f.busy = api(`/api/orch/${sid}`).then((d) => {
        const raw = JSON.stringify(d), changed = raw !== f.raw;
        if (changed) { f.prev = f.data; f.raw = raw; f.data = d; }
        f.error = ""; f.at = Date.now();
        return changed;
      }, (e) => { const was = f.error; f.error = e.known ? e.message : NO_ANSWER; return was !== f.error; })
        .then((changed) => { f.busy = null; f.fns.forEach((fn) => fn(f, changed)); return f.data; });
      return f.busy;
    };
    feeds.set(sid, f);
    return f;
  };
  const watch = (sid, fn) => {
    const f = feed(sid);
    f.fns.add(fn);
    if (f.data || f.error) fn(f, true);
    if (!f.data || Date.now() - f.at > 1500) f.load();
    if (!f.timer) f.timer = setInterval(() => { if (!f.fns.size) { clearInterval(f.timer); f.timer = 0; return; } if (!document.hidden) f.load(); }, 2500);
    return () => f.fns.delete(fn);
  };
  const redrawAll = () => feeds.forEach((f) => f.fns.forEach((fn) => fn(f, true)));

  // A role as it is now (GET /api/roles/<id>), for its steps' names and where it waits. Used only while it is the
  // version the session runs; a role changed since then has steps the session doesn't, so they are left unsaid.
  const roleFull = new Map();
  const roleNow = (id, version) => {
    const kept = roleFull.get(id);
    if (kept && kept.role) return version == null || kept.version === version ? kept.role : null;
    if (!kept && on() && id) {
      roleFull.set(id, { loading: true });
      api(`/api/roles/${encodeURIComponent(id)}`).then((d) => { roleFull.set(id, { version: d.version, role: d.role || null }); redrawAll(); }, () => roleFull.set(id, { none: true }));
    }
    return null;
  };
  const versionOf = (v, roleId) => ((v.roles || []).find((r) => r.id === roleId) || {}).version;
  const nameOf = (v, roleId) => ((v.roles || []).find((r) => r.id === roleId) || {}).name || roleId || "A role";
  const gateKind = (step) => { const g = step && step.gate; return typeof g === "object" && g ? g.kind || g.type : g; };
  const stepsOf = (v, roleId, version) => { const role = roleNow(roleId, version == null ? versionOf(v, roleId) : version); return role && Array.isArray(role.steps) ? role.steps.filter((s) => s && s.id) : null; };
  const waitsAfter = (v, roleId) => { const steps = stepsOf(v, roleId); return steps ? steps.filter((s) => gateKind(s) === "wait").map((s) => s.name || s.id) : null; };

  // ── A run, in words: its rail cell's class, its short word, and its now-line ──
  const runWords = (v, run, prevName) => {
    if (!run) return { cls: "", tile: "", word: prevName ? `After ${the(prevName)}` : "To come", now: prevName ? `After ${the(prevName)}` : "Not started yet" };
    const step = run.step;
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
    const steps = stepsOf(v, roleId, run ? run.version : undefined);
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
        const waiting = run && run.state === "waits" && run.waits && run.waits.gate && isDone && !(id && run.step && run.step.id === id) && (run.step ? steps.findIndex((s) => s.id === run.step.id) === i + 1 : i === total - 1);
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
    const lv = levels(rows), steps = Math.max(...lv), same = steps < rows.length;
    if (rows.length === 1) return `${NUM[1]} role`;
    if (!same) return `${NUM[rows.length] || rows.length} roles, one after another`;
    if (steps === 1) return `${NUM[rows.length] || rows.length} roles, all at the same time`;
    return `${NUM[rows.length] || rows.length} roles in ${steps} steps`;
  };
  const isChain = (rows) => rows.every((r, i) => { const a = r.after || []; return i === 0 ? !a.length : a.length === 1 && a[0] === i; });
  const ROW_KEYS = ["role", "does", "touches", "reads", "done", "after", "worktree"];
  const cleanRow = (r) => Object.fromEntries(ROW_KEYS.filter((k) => r[k] !== undefined).map((k) => [k, r[k]]));

  // ── Moments: each plays once, when the thing happens on this screen, never on a poll or a redraw ──
  const played = new Set();
  const once = (key) => { if (played.has(key)) return false; played.add(key); return !stillMotion(); };
  const seenTeam = (sid) => { try { return sessionStorage.getItem(`orch.team.${sid}`) === "1"; } catch { return played.has(`team:${sid}`); } };
  const markTeam = (sid) => { played.add(`team:${sid}`); try { sessionStorage.setItem(`orch.team.${sid}`, "1"); } catch { /* private mode: this tab's memory is enough */ } };
  const answeredNow = new Map();  // gate or plan → { words, at }: what you just answered here, said at once and once
  const fresh = (key) => { const a = answeredNow.get(key); return a && Date.now() - a.at < 700 && once(`open:${key}:${a.at}`); };

  // Keep a box's focus when it is refilled, by data-key; and never refill while you type or a confirmation is open.
  const busyIn = (box) => { const a = document.activeElement; return !!(box.contains(a) && (isTyping(a) || a.closest(".or-confirm"))); };
  const refillKeep = (box, ...kids) => {
    const a = document.activeElement, key = box.contains(a) && a.dataset ? a.dataset.key : "";
    fill(box, ...kids);
    if (key) { const again = box.querySelector(`[data-key="${CSS.escape(key)}"]`); if (again) again.focus({ preventScroll: true }); }
  };

  // ── The plan: what you change stays here while you change it, whatever the polls bring ──
  const editors = new Map();
  const editorOf = (sid) => {
    let ed = editors.get(sid);
    if (!ed) { ed = { sid, version: 0, rows: [], dirty: false, open: -1, lifted: -1, liftFrom: -1, note: "", stale: "", newer: 0, said: "", sending: "", removed: null, fns: new Set() }; editors.set(sid, ed); }
    return ed;
  };
  const sync = (ed, v) => {
    const plan = v.plan || {};
    if (ed.version === plan.version) return;
    if (ed.dirty && ed.version) { ed.newer = plan.version; return; }
    ed.version = plan.version; ed.rows = JSON.parse(JSON.stringify(plan.rows || [])); ed.dirty = false; ed.open = -1; ed.lifted = -1; ed.newer = 0;
  };
  const changed = (ed) => { ed.dirty = true; ed.fns.forEach((fn) => fn()); };
  const roleChoices = (v) => (v.roles || []).filter((r) => r.id);

  // One row of the plan. `can`: it can still be changed (the plan waits for you).
  const planRow = (sid, v, ed, r, i, can, lv, warns) => {
    const name = nameOf(v, r.role), open = can && ed.open === i, many = lv.filter((x) => x === lv[i]).length > 1;
    const waits = waitsAfter(v, r.role);
    const facts = h("dl", { class: "or-facts" },
      (r.touches || []).length ? h("div", {}, h("dt", { textContent: "May touch" }), h("dd", {}, (r.touches || []).flatMap((p, k) => [k ? ", " : "", h("code", { textContent: p })]))) : h("div", {}, h("dt", { textContent: "May touch" }), h("dd", { textContent: "Nothing" })),
      r.done ? h("div", {}, h("dt", { textContent: "Done means" }), h("dd", { textContent: r.done })) : null,
      waits && waits.length ? h("div", { class: "wait" }, h("dt", { class: "sr-only", textContent: "Where it stops" }), h("dd", { textContent: `Waits for you after ${andList(waits.map(q))}` })) : null,
      r.worktree ? h("div", {}, h("dd", { textContent: "Its own worktree" })) : null,
      many ? h("div", {}, h("dd", { textContent: "At the same time" })) : null);
    const grip = can ? h("button", { type: "button", class: "or-grip", "data-key": `grip:${i}`, "aria-expanded": open ? "true" : "false",
      "aria-label": `${name}, step ${i + 1} of ${ed.rows.length}. Enter changes it, Space lifts it to move`, title: phone.matches ? "Change or move it" : "Drag to move. Enter changes it",
      onclick: () => { if (ed.dragged) { ed.dragged = false; return; } toggleEdit(ed, i); },
      onkeydown: (e) => gripKey(ed, i, e), onkeyup: (e) => { if (e.key === " ") e.preventDefault(); },
      onpointerdown: (e) => dragStart(ed, i, e) }, icon(phone.matches ? "dots" : "grip")) : h("span");
    const edit = open ? editBox(v, ed, r, i) : null;
    return h("li", { class: `or-row${can ? " can" : ""}${many ? " tog" : ""}${ed.lifted === i ? " lift" : ""}`, "data-i": i },
      h("span", { class: "or-n", "aria-hidden": "true", textContent: lv[i] }),
      h("span", { class: "or-who" }, roleMark(markOf(v, r.role), 15), h("a", { class: "t", href: `#/settings/roles/${encodeURIComponent(r.role)}`, title: "Open the role", textContent: name })),
      h("div", { class: "or-does" }, h("p", { class: r.does ? "" : "empty-does", dir: "auto", textContent: r.does || "Say what it does." }), open ? null : facts),
      grip, warns, edit);
  };
  const editBox = (v, ed, r, i) => {
    const id = `${ed.sid}-${i}`;
    const set = (key, value) => { ed.rows[i][key] = value; ed.dirty = true; };
    const roleSel = h("select", { class: "inp", id: `pe-r-${id}`, "data-key": `pe-role:${i}`, onchange: (e) => { set("role", e.target.value); changed(ed); } },
      roleChoices(v).map((x) => h("option", { value: x.id, selected: x.id === r.role, textContent: x.name || x.id })));
    const does = h("textarea", { class: "inp", id: `pe-d-${id}`, rows: 2, "data-key": `pe-does:${i}`, maxLength: 400, value: r.does || "", oninput: (e) => set("does", e.target.value) });
    const touch = h("input", { class: "inp mono", type: "text", id: `pe-t-${id}`, "data-key": `pe-touch:${i}`, value: (r.touches || []).join(", "), spellcheck: false, autocapitalize: "off", placeholder: "Folders, by commas", oninput: (e) => set("touches", e.target.value.split(/[,\n]/).map((x) => x.trim()).filter(Boolean)) });
    const done = h("input", { class: "inp", type: "text", id: `pe-o-${id}`, "data-key": `pe-done:${i}`, maxLength: 400, value: r.done || "", oninput: (e) => set("done", e.target.value) });
    return h("div", { class: "or-edit", role: "group", "aria-label": `Change ${the(nameOf(v, r.role))}'s row`, onkeydown: (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeEdit(ed, true); } } },
      h("label", { for: roleSel.id, textContent: "Role" }), roleSel,
      h("label", { for: does.id, textContent: "What it does" }), does,
      h("label", { for: touch.id, textContent: "May touch" }), touch,
      h("label", { for: done.id, textContent: "Done means" }), done,
      h("div", { class: "or-edit-acts" },
        h("button", { type: "button", class: "btn", "data-key": `pe-up:${i}`, disabled: i === 0, textContent: "Move up", onclick: () => move(ed, i, -1, true) }),
        h("button", { type: "button", class: "btn", "data-key": `pe-down:${i}`, disabled: i === ed.rows.length - 1, textContent: "Move down", onclick: () => move(ed, i, 1, true) }),
        h("button", { type: "button", class: "btn", "data-key": `pe-remove:${i}`, textContent: "Remove", onclick: () => remove(ed, i, v) }),
        h("button", { type: "button", class: "btn primary", "data-key": `pe-done-btn:${i}`, textContent: "Done", onclick: () => closeEdit(ed, true) })));
  };
  const focusKey = (key) => requestAnimationFrame(() => { const el = document.querySelector(`[data-key="${CSS.escape(key)}"]`); if (el) el.focus({ preventScroll: false }); });
  const toggleEdit = (ed, i) => { if (ed.open === i) return closeEdit(ed, true); ed.open = i; ed.lifted = -1; ed.fns.forEach((fn) => fn(true)); focusKey(`pe-role:${i}`); };
  const closeEdit = (ed, focus) => { const i = ed.open; ed.open = -1; ed.fns.forEach((fn) => fn(true)); if (focus && i >= 0) focusKey(`grip:${i}`); };
  // Moving keeps what waits on what: a plan read one after another stays one after another in its new order; any other
  // plan keeps each row's own `after`, renumbered to where those rows went.
  const move = (ed, i, by, fromEdit) => {
    const j = i + by;
    if (j < 0 || j >= ed.rows.length) return;
    reorder(ed, i, j);
    if (ed.open === i) ed.open = j;
    if (ed.lifted === i) ed.lifted = j;
    changed(ed);
    ed.fns.forEach((fn) => fn(true));
    const v = feed(ed.sid).data || { roles: [] };
    say(`${nameOf(v, ed.rows[j].role)} is now step ${j + 1} of ${ed.rows.length}`);
    focusKey(fromEdit ? `pe-${by < 0 ? "up" : "down"}:${j}` : `grip:${j}`);
  };
  const reorder = (ed, from, to) => {
    const chain = isChain(ed.rows);
    const ids = ed.rows.map((_, k) => k + 1);
    const [row] = ed.rows.splice(from, 1); ed.rows.splice(to, 0, row);
    const [id] = ids.splice(from, 1); ids.splice(to, 0, id);
    const where = new Map(ids.map((old, k) => [old, k + 1]));
    ed.rows.forEach((r, k) => { r.after = chain ? (k ? [k] : []) : (r.after || []).map((a) => where.get(a)).filter((a) => a && a !== k + 1); });
  };
  const remove = (ed, i, v) => {
    const chain = isChain(ed.rows);
    const [row] = ed.rows.splice(i, 1);
    ed.rows.forEach((r, k) => { r.after = chain ? (k ? [k] : []) : (r.after || []).filter((a) => a !== i + 1).map((a) => a > i + 1 ? a - 1 : a); });
    ed.open = -1; ed.lifted = -1;
    ed.removed = { row, at: i, chain };
    changed(ed);
    ed.fns.forEach((fn) => fn(true));
    const name = nameOf(v, row.role);
    toast(`${name} taken out of the plan. Add a role brings it back.`);
    toastEl.append(h("button", { type: "button", class: "btn", "data-key": "plan-undo", textContent: "Undo", onclick: () => { undoRemove(ed); toastEl.classList.remove("show"); } }));
    focusKey(ed.rows[Math.min(i, ed.rows.length - 1)] ? `grip:${Math.min(i, ed.rows.length - 1)}` : "plan-add");
  };
  const undoRemove = (ed) => {
    const r = ed.removed;
    if (!r) return;
    ed.removed = null;
    ed.rows.splice(Math.min(r.at, ed.rows.length), 0, r.row);
    if (r.chain) ed.rows.forEach((x, k) => { x.after = k ? [k] : []; });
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
    const chain = isChain(ed.rows);
    ed.rows.push({ role: pick.id, does: "", touches: [], done: "", after: chain && ed.rows.length ? [ed.rows.length] : [] });
    ed.open = ed.rows.length - 1; ed.lifted = -1;
    changed(ed);
    ed.fns.forEach((fn) => fn(true));
    focusKey(`pe-role:${ed.open}`);
  };
  // Space lifts a row, the arrows move it, Space drops it, Escape puts it back; ⌥↑ ⌥↓ move it without lifting.
  const gripKey = (ed, i, e) => {
    if (e.key === " ") {
      e.preventDefault(); e.stopPropagation();
      if (ed.lifted === i) { ed.lifted = -1; ed.liftFrom = -1; ed.fns.forEach((fn) => fn(true)); say("Dropped"); focusKey(`grip:${i}`); }
      else { ed.open = -1; ed.lifted = i; ed.liftFrom = i; ed.fns.forEach((fn) => fn(true)); say("Lifted. Arrow keys move it, Space drops it, Escape puts it back."); focusKey(`grip:${i}`); }
      return;
    }
    if ((e.key === "ArrowUp" || e.key === "ArrowDown") && (ed.lifted === i || e.altKey)) { e.preventDefault(); e.stopPropagation(); move(ed, i, e.key === "ArrowUp" ? -1 : 1, false); return; }
    if (e.key === "Escape" && ed.lifted === i) {
      e.preventDefault(); e.stopPropagation();
      const back = ed.liftFrom; ed.lifted = -1;
      if (back >= 0 && back !== i) { reorder(ed, i, back); changed(ed); }
      ed.liftFrom = -1; ed.fns.forEach((fn) => fn(true)); say("Put back where it was"); focusKey(`grip:${back >= 0 ? back : i}`);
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
      if (to !== i && to >= 0 && to < ed.rows.length) { reorder(ed, i, to); changed(ed); ed.fns.forEach((fn) => fn(true)); const v = feed(ed.sid).data || { roles: [] }; say(`${nameOf(v, ed.rows[to].role)} is now step ${to + 1} of ${ed.rows.length}`); focusKey(`grip:${to}`); }
      setTimeout(() => { ed.dragged = false; }, 0);
    };
    window.addEventListener("pointermove", onMove); window.addEventListener("pointerup", onUp);
  };

  // What the plan's warnings say: a skill that isn't installed, and two rows that may touch the same files at once.
  const warningsFor = (v, ed, i, r) => {
    const out = [];
    const missing = ((v.plan || {}).missing || []).filter((m) => m && m.role === r.role && ed.rows.findIndex((x) => x.role === r.role) === i);
    missing.forEach((m) => out.push(h("div", { class: "or-warn" }, icon("warn"), h("span", {}, `${The(nameOf(v, m.role))} names the skill `, h("code", { textContent: m.skill }), ", which isn't installed on this Mac. It would start without it and say nothing. ", h("a", { class: "rv-link", href: `#/settings/roles/${encodeURIComponent(m.role)}`, textContent: "Open the role" })))));
    if (!ed.dirty) ((v.plan || {}).overlaps || []).filter((o) => o.rows && o.rows[1] === i + 1).forEach((o) => {
      const [a, b] = (o.roles || []).map((x) => nameOf(v, x));
      out.push(h("div", { class: "or-warn" }, icon("warn"), h("span", {}, `${The(a)} and ${the(b)} may both touch `, (o.paths || []).flatMap((p, k) => [k ? ", " : "", h("code", { textContent: p })]), ". Two roles never edit the same files at once: change one of them, or let them run one after another.")));
    });
    return out;
  };

  // The person's answers to the plan. Each sends what is on screen, with the version it was read at.
  const post = (sid, path, body) => api(`/api/orch/${sid}/${path}`, body);
  const approve = async (sid) => {
    const ed = editorOf(sid), f = feed(sid);
    if (ed.sending) return;
    if (offline()) { ed.note = "offline"; ed.fns.forEach((fn) => fn(true)); return; }
    if (!ed.rows.length) { ed.note = "The plan has no roles. Add one, or choose Work alone instead."; ed.fns.forEach((fn) => fn(true)); say(ed.note); return; }
    const blank = ed.rows.findIndex((r) => !(r.does || "").trim());
    if (blank >= 0) { ed.note = `Say what ${the(nameOf(f.data || {}, ed.rows[blank].role))} does, in row ${blank + 1}.`; ed.open = blank; ed.fns.forEach((fn) => fn(true)); focusKey(`pe-does:${blank}`); return; }
    ed.open = -1; ed.sending = "approve"; ed.note = ""; ed.stale = ""; ed.fns.forEach((fn) => fn(true));
    try {
      await post(sid, "plan", { action: "approve", version: ed.version, roles: ed.rows.map(cleanRow) });
      ed.dirty = false; ed.version = 0;
      answeredNow.set(`plan:${sid}`, { words: "approve", at: Date.now() });
      say("Plan approved. The orchestrator starts the roles.");
    } catch (e) { failed(ed, e); }
    finally { ed.sending = ""; await f.load(); ed.fns.forEach((fn) => fn(true)); tick(); }
  };
  const alone = async (sid) => {
    const ed = editorOf(sid), f = feed(sid);
    if (ed.sending) return;
    if (offline()) { ed.note = "offline"; ed.fns.forEach((fn) => fn(true)); return; }
    ed.sending = "alone"; ed.note = ""; ed.fns.forEach((fn) => fn(true));
    try { await post(sid, "plan", { action: "alone", version: ed.version }); ed.dirty = false; answeredNow.set(`plan:${sid}`, { words: "alone", at: Date.now() }); say("The orchestrator works alone. Nothing else was started."); }
    catch (e) { failed(ed, e); }
    finally { ed.sending = ""; await f.load(); ed.fns.forEach((fn) => fn(true)); tick(); }
  };
  const sayChange = async (sid, input) => {
    const ed = editorOf(sid), f = feed(sid), words = input.value.trim();
    if (!words || ed.sending) { if (!words) input.focus(); return; }
    if (offline()) { ed.note = "offline"; ed.fns.forEach((fn) => fn(true)); return; }
    ed.sending = "say"; ed.fns.forEach((fn) => fn(true));
    try { await post(sid, "plan", { action: "say", version: ed.version, words }); input.value = ""; ed.said = "Sent to the orchestrator. It shows you the plan again when it has changed it."; say(ed.said); }
    catch (e) { failed(ed, e); }
    finally { ed.sending = ""; await f.load(); ed.fns.forEach((fn) => fn(true)); }
  };
  const failed = (ed, e) => {
    if (/changed since you looked/i.test(e.message || "")) { ed.stale = e.message; ed.dirty = false; ed.version = -1; ed.open = -1; say(e.message); return; }
    ed.note = e.message === NO_ANSWER ? "offline" : e.message;
    say(ed.note === "offline" ? "You're offline." : ed.note);
  };

  // The plan's body: the same in Home's card, under the orchestrator's turn, and in its own sheet. `where`: "home",
  // "chat" or "sheet". Returns { el, draw(force), stop }.
  const planBody = (sid, where) => {
    const ed = editorOf(sid), el = h("div", { class: "or-plan" });
    let sig = "", owed = false;
    const draw = (force) => {
      const f = feed(sid), v = f.data;
      if (!v) {
        if (f.error && !f.busy) refillKeep(el, h("div", { class: "fail-line", role: "alert" }, h("span", { textContent: f.error === NO_ANSWER ? "The plan didn't load: the hub didn't answer." : f.error }), h("button", { type: "button", class: "btn", textContent: "Try again", onclick: () => f.load() })));
        else loading(el);
        return;
      }
      sync(ed, v);
      const plan = v.plan || {}, state = plan.state, can = state === "waits";
      const key = JSON.stringify([v.plan, v.runs && v.runs.map((r) => [r.id, r.state]), ed.rows, ed.open, ed.lifted, ed.note, ed.stale, ed.newer, ed.said, ed.sending, offline(), [...roleFull.keys()].map((k) => !!(roleFull.get(k) || {}).role), phone.matches]);
      if (!force && key === sig) return;
      if (!force && busyIn(el)) { owed = true; return; }
      sig = key; owed = false;
      if (state === "none" || (!plan.rows.length && !plan.alone && state !== "waits")) { loading(el); return; }
      el.removeAttribute("aria-busy");
      const rows = can ? ed.rows : plan.rows, lv = levels(rows);
      const list = h("ol", { class: "or-rows", "aria-label": "The roles, in order" }, rows.map((r, i) => planRow(sid, v, ed, r, i, can, lv, can ? warningsFor(v, ed, i, r) : [])));
      const off = offline() || ed.note === "offline";
      const said = answeredNow.get(`plan:${sid}`);
      const first = (v.runs || [])[0];
      refillKeep(el,
        h("p", { class: "qa-q", id: `plan-q-${sid}-${where}`, textContent: planTitle(rows) }),
        plan.summary ? h("p", { class: "hm-said", dir: "auto", textContent: plan.summary }) : null,
        ed.stale ? h("div", { class: "fail-line", role: "alert" }, h("span", { textContent: `${ed.stale} This is the new version; what you had changed wasn't sent.` })) : null,
        ed.newer && can ? h("div", { class: "fail-line calm", role: "status" }, h("span", { textContent: "The orchestrator wrote a new version of the plan while you changed this one." }),
          h("button", { type: "button", class: "btn", "data-key": "plan-newer", textContent: "Read the new version", onclick: () => { ed.dirty = false; ed.version = -1; ed.newer = 0; draw(true); focusKey("plan-approve"); } })) : null,
        off && can ? h("div", { class: "fail-line", role: "alert" }, h("span", { textContent: `You're offline. The plan is as it was at ${clockAt(f.at / 1000) || "your last look"}; approving waits until the hub can be reached.` }),
          h("button", { type: "button", class: "btn", "data-key": "plan-retry", textContent: "Try again", onclick: async () => { ed.note = ""; await f.load(); draw(true); } })) : null,
        ed.note && ed.note !== "offline" && can ? h("div", { class: "fail-line", role: "alert" }, h("span", { textContent: ed.note })) : null,
        list,
        can ? h("button", { type: "button", class: "or-add", "data-key": "plan-add", "aria-disabled": ed.rows.length >= 12 ? "true" : undefined, onclick: () => addRole(ed, v) }, icon("plus"), "Add a role") : null,
        plan.why ? h("p", { class: "or-why", dir: "auto" }, h("b", { textContent: "Why this team" }), plan.why) : null,
        can ? [
          h("p", { class: "or-gate" }, h("span", { class: "or-gatebar", "aria-hidden": "true" }), "Nothing starts until you approve."),
          h("div", { class: "hm-acts or-acts-foot" },
            h("button", { type: "button", class: "btn primary big", "data-key": "plan-approve", "aria-disabled": off || ed.sending ? "true" : undefined, "aria-busy": ed.sending === "approve" ? "true" : undefined, onclick: () => approve(sid) }, ed.sending === "approve" ? "Approving…" : "Approve and start", where === "chat" ? null : h("kbd", { textContent: "1" })),
            h("button", { type: "button", class: "btn big", "data-key": "plan-alone", "aria-disabled": off || ed.sending ? "true" : undefined, onclick: () => alone(sid) }, ed.sending === "alone" ? "Sending…" : "Work alone instead", where === "chat" ? null : h("kbd", { textContent: "2" }))),
          where === "chat" ? null : h("div", { class: "qa-list" }, wordsField(sid, where)),
          ed.said ? h("p", { class: "or-said", role: "status" }, icon("check"), h("span", { textContent: ed.said })) : null,
        ] : state === "approved" ? h("p", { class: `or-said${said && fresh(`plan:${sid}`) ? " m-answered" : ""}`, role: "status" }, h("span", { class: `or-gatebar open${said && Date.now() - said.at < 700 ? " m-open" : ""}`, "aria-hidden": "true" }),
          h("span", { textContent: plan.by === "hub" ? `It started by itself at ${clockAt(plan.at)}: the plan is small.` : `You approved the plan at ${clockAt(plan.at)}. ${first ? `${The(first.name)} started.` : "The orchestrator starts the roles."}` }))
          : state === "refused" ? h("p", { class: "or-said", role: "status" }, icon("check"), h("span", { textContent: "You asked the orchestrator to work alone. Nothing else was started." }))
          : state === "stopped" ? h("p", { class: "or-said", role: "status" }, h("span", { textContent: `You stopped everything${plan.halted ? ` at ${clockAt(plan.halted)}` : ""}. Their work so far is kept.` }))
          : null);
      if (ed.lifted >= 0) { const g = el.querySelector(`[data-key="grip:${ed.lifted}"]`); if (g && document.activeElement !== g) g.focus({ preventScroll: true }); }
    };
    const fn = (force) => draw(force);
    ed.fns.add(fn);
    const stop = watch(sid, () => draw());
    el.addEventListener("focusout", () => setTimeout(() => { if (owed && !busyIn(el)) draw(true); }, 0));
    el.setAttribute("aria-labelledby", `plan-q-${sid}-${where}`);
    return { el, draw, stop: () => { stop(); ed.fns.delete(fn); } };
  };
  const loading = (el) => {
    if (el.getAttribute("aria-busy") === "true") return;
    el.setAttribute("aria-busy", "true");
    fill(el, h("p", { class: "qa-q", textContent: "The orchestrator is writing its plan" }), h("p", { class: "hm-said", textContent: "It reads the brief and the code first. This usually takes under a minute." }),
      h("span", { class: "skel", style: "--w:72%" }), h("span", { class: "skel", style: "--w:64%" }), h("span", { class: "skel", style: "--w:48%" }));
  };
  const wordsField = (sid, where) => {
    const input = h("input", { class: "qa-input", type: "text", "data-key": "plan-words", "aria-label": "Tell the orchestrator what to change", placeholder: "Or say what to change", maxLength: 4000, enterkeyhint: "send",
      onkeydown: (e) => { if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); sayChange(sid, input); } } });
    return h("div", { class: "qa-opt qa-words" }, where === "home" || where === "sheet" ? h("span", { class: "qa-n", "aria-hidden": "true", textContent: "3" }) : null, input,
      h("button", { type: "button", class: "qa-go", "data-key": "plan-say", "aria-label": "Send it to the orchestrator", title: "Send", onclick: () => sayChange(sid, input) }, icon("up")));
  };

  // ── A role's question: its choices, or your own words, sent to the same role ──
  const gateBody = (sid, gate, where) => {
    const el = h("div", { class: "or-ask-body" });
    const draw = () => {
      const v = feed(sid).data || {};
      const live = ((v.gates || {}).open || []).find((g) => g.id === gate.id);
      const done = ((v.gates || {}).answered || []).find((g) => g.id === gate.id) || (answeredNow.get(gate.id) && { ...gate, answer: answeredNow.get(gate.id) });
      const g = live || done || gate, name = g.name || nameOf(v, g.role);
      const run = (v.runs || []).find((r) => r.id === g.run);
      const steps = stepsOf(v, g.role, run && run.version);
      const n = steps ? steps.findIndex((s) => s.id === g.step) + 1 : 0;
      const where_ = n ? `Step ${n} of ${steps.length}, ${q(g.step_name || g.step)}.` : g.step_name ? `At ${q(g.step_name)}.` : "";
      if (done && done.answer && !live) {
        const a = done.answer, words = [a.choice, a.words].filter(Boolean).join(". ");
        const now = answeredNow.get(g.id);
        refillKeep(el, h("p", { class: "qa-q", dir: "auto", textContent: g.question || `${The(name)} asked you something` }),
          h("p", { class: `or-said${now && fresh(g.id) ? " m-answered" : ""}`, role: "status" }, h("span", { class: `or-gatebar open${now && Date.now() - now.at < 700 ? " m-open" : ""}`, "aria-hidden": "true" }), h("span", { dir: "auto", textContent: `You answered ${the(name)}: ${words}. It carries on with that.` })));
        return;
      }
      const sending = el.dataset.sending === "1";
      const opts = g.options || [];
      const words = h("input", { class: "qa-input", type: "text", "data-key": `gate-words:${g.id}`, "aria-label": `Answer ${the(name)} in your own words`, placeholder: opts.length ? "Or in your own words" : "Your answer", maxLength: 4000, enterkeyhint: "send",
        onkeydown: (e) => { if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); answer(sid, g, { words: words.value }, el, draw); } } });
      refillKeep(el,
        h("p", { class: "qa-q", dir: "auto", textContent: g.question || `${The(name)} waits for your answer` }),
        h("p", { class: "hm-said", dir: "auto" }, where_, g.proposal ? [" Its proposal is ", h("button", { type: "button", class: "rv-link", "data-key": `gate-file:${g.id}`, title: g.proposal, onclick: () => openPreview({ sid, path: g.proposal }) }, h("code", { textContent: base(g.proposal) })), "."] : null),
        el.dataset.fail ? h("div", { class: "fail-line", role: "alert" }, h("span", { textContent: el.dataset.fail })) : null,
        h("div", { class: "qa-list", "data-cols": opts.length > 1 && opts.every((o) => o.length <= 44) ? "2" : "1", role: "radiogroup", "aria-label": "Your answer" },
          opts.map((o, i) => h("button", { type: "button", class: "qa-opt", role: "radio", "aria-checked": "false", "data-key": `gate-opt:${g.id}:${i + 1}`, "aria-disabled": sending ? "true" : undefined,
            onclick: () => answer(sid, g, { choice: i + 1 }, el, draw), onkeydown: (e) => radioKeys(e) },
            h("span", { class: "qa-n", "aria-hidden": "true", textContent: i + 1 }), h("span", { class: "qa-text" }, h("span", { class: "qa-label", dir: "auto", textContent: o })))),
          h("div", { class: "qa-opt qa-words" }, h("span", { class: "qa-n", "aria-hidden": "true", textContent: opts.length + 1 }), words,
            h("button", { type: "button", class: "qa-go", "data-key": `gate-send:${g.id}`, "aria-label": `Send your answer to ${the(name)}`, title: "Send", onclick: () => answer(sid, g, { words: words.value }, el, draw) }, icon("up")))),
        h("p", { class: "or-gate" }, h("span", { class: "or-gatebar", "aria-hidden": "true" }), `${The(name)} stops here until you answer. Your words go back to the same ${name}.`));
      const first = el.querySelector(".qa-opt[role=radio]");
      if (first) first.tabIndex = 0;
      el.querySelectorAll(".qa-opt[role=radio]").forEach((b, k) => { if (k) b.tabIndex = -1; });
    };
    const stop = watch(sid, () => { if (!busyIn(el)) draw(); });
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
    if (el.dataset.sending === "1") return;
    if (body.words !== undefined && !String(body.words).trim()) { const w = el.querySelector(".qa-input"); if (w) w.focus(); return; }
    if (offline()) { el.dataset.fail = "You're offline. Your answer waits until the hub can be reached."; draw(); return; }
    el.dataset.sending = "1"; delete el.dataset.fail;
    const name = g.name || g.role;
    try {
      await post(sid, `gates/${g.id}`, body.choice ? { choice: body.choice } : { words: String(body.words).trim() });
      const choice = body.choice ? (g.options || [])[body.choice - 1] : null;
      answeredNow.set(g.id, { choice, words: body.choice ? "" : String(body.words).trim(), at: Date.now() });
      say(`Your answer was sent to ${the(name)}.`);
    } catch (e) {
      if (/already answered/i.test(e.message || "")) say(e.message);
      else el.dataset.fail = e.message === NO_ANSWER ? "Your answer wasn't sent: the hub didn't answer. Try again." : e.message;
    } finally { el.dataset.sending = ""; await feed(sid).load(); draw(); tick(); }
  };

  // ── Under the orchestrator's turn in the conversation: the plan, what you answered, what was handed over, and the
  // question a role waits on. One box at the end of the log; app.js puts it there. ──
  const chatBox = (sid) => {
    const s = session(sid);
    if (!has(s)) return null;
    const box = h("div", { class: "or-box", "data-orch": sid });
    let plan = null, gate = null, gateId = "", sig = "", owed = false;
    const draw = (force) => {
      if (!box.isConnected && !force) return;
      const f = feed(sid), v = f.data;
      if (!v) return;
      const key = JSON.stringify([v.plan && [v.plan.state, v.plan.at, v.plan.version], v.runs.map((r) => [r.id, r.state, r.end, r.handed]), v.gates, v.needs, (session(sid) || {}).alive]);
      if (!force && key === sig) return;
      if (!force && busyIn(box)) { owed = true; return; }
      sig = key; owed = false;
      const p = v.plan || {}, alive = (session(sid) || {}).alive;
      const parts = [];
      // The question you just answered here stays where it was, answered, so you see your answer land; a later look
      // shows it as one line among the rest.
      const just = gateId && answeredNow.has(gateId) && Date.now() - answeredNow.get(gateId).at < 4000 ? ((v.gates || {}).answered || []).find((g) => g.id === gateId) : null;
      if (p.state === "waits" || (p.state === "none" && alive)) {
        if (!plan) plan = planBody(sid, "chat");
        parts.push(h("section", { class: "turn-ask rv-sheet", "aria-label": "The orchestrator's plan", "data-need": "plan" },
          h("p", { class: "or-kicker" }, roleMark("orchestrator", 14), "Plan", p.state === "waits" ? h("span", { class: "tag", textContent: "waits for you" }) : null), plan.el));
        plan.draw(true);
      } else {
        if (plan) { plan.stop(); plan = null; }
        if (p.state === "approved") parts.push(h("p", { class: "turn note" }, icon("check"), p.by === "hub" ? `The plan started by itself at ${clockAt(p.at)}: it is small. ` : `You approved the plan at ${clockAt(p.at)}. `, h("a", { class: "rv-link", href: `#/s/${sid}/plan`, textContent: "Open the plan" })));
        if (p.state === "alone") parts.push(h("p", { class: "turn note" }, roleMark("orchestrator", 14), `Working alone${p.why ? `: ${p.why}` : "."}`));
        if (p.state === "refused") parts.push(h("p", { class: "turn note" }, icon("check"), "You asked the orchestrator to work alone. Nothing else was started."));
        if (p.state === "stopped") parts.push(h("p", { class: "turn note" }, roleMark("orchestrator", 14), `You stopped everything${p.halted ? ` at ${clockAt(p.halted)}` : ""}. Their work so far is kept.`));
      }
      // What happened since, in order: answers you gave, and what a finished role handed over.
      const events = [];
      ((v.gates || {}).answered || []).filter((g) => !just || g.id !== just.id).forEach((g) => { const a = g.answer || {}; events.push({ at: a.at || 0, el: h("p", { class: "turn note" }, icon("check"), `You answered ${the(g.name)}: ${[a.choice, a.words].filter(Boolean).join(". ")}.`) }); });
      (v.runs || []).filter((r) => r.end === "finished" && (r.handed || []).length).forEach((r) => events.push({ at: r.ended || 0, el: h("p", { class: "turn note" }, icon("file"), ...withFiles(`${The(r.name)} handed over `, r.handed.slice(0, 4), r.handed.length > 4 ? ` and ${r.handed.length - 4} more.` : ".")) }));
      (v.runs || []).filter((r) => r.end === "not finished").forEach((r) => events.push({ at: r.ended || 0, el: h("p", { class: "turn note" }, roleMark(markOf(v, r.role), 14), `${The(r.name)} ended without finishing${r.step ? ` at ${q(r.step.name)}` : ""}. It isn't marked done.`) }));
      events.sort((a, b) => a.at - b.at).forEach((e) => parts.push(e.el));
      const closed = !alive ? (v.runs || []).filter((r) => r.end === "stopped when the session closed") : [];
      if (closed.length) {
        const s_ = session(sid);
        parts.push(h("div", { class: "fail-line calm", role: "status" }, h("span", { textContent: `The session closed while ${andList(closed.map((r) => the(r.name)))} worked. Nothing was lost: ${closed.some((r) => r.worktree && r.worktree.branch) ? "its commits are on its branch" : "its work is kept"}, and the orchestrator can wake the same ${closed.length === 1 ? closed[0].name : "roles"}.` }),
          s_ && canResume(s_) ? h("button", { type: "button", class: "btn", "data-key": "orch-resume", textContent: "Resume the session", onclick: guard(() => resumeSession(s_)) }) : null));
      }
      const open = just || (v.needs && v.needs.kind === "gate" ? ((v.gates || {}).open || []).find((g) => g.id === v.needs.gate) : null);
      if (open) {
        if (!gate || gateId !== open.id) { if (gate) gate.stop(); gate = gateBody(sid, open, "chat"); gateId = open.id; }
        parts.push(h("section", { class: "turn-ask rv-sheet or-ask", "aria-label": just ? `You answered ${the(open.name)}` : `${The(open.name)} waits for you`, "data-need": just ? undefined : "gate" },
          h("p", { class: "or-kicker" }, roleMark(markOf(v, open.role), 14), just ? open.name : `${open.name} waits for you`), gate.el));
        gate.draw();
      } else if (gate) { gate.stop(); gate = null; gateId = ""; }
      const log = box.closest(".chat-log, .record"), stuck = log && log.dataset.stuck !== "0";
      refillKeep(box, parts);
      if (stuck && log) log.scrollTop = log.scrollHeight;
    };
    const stop = watch(sid, () => draw());
    box.addEventListener("focusout", () => setTimeout(() => { if (owed && !busyIn(box)) draw(true); }, 0));
    // The log goes when the pane does: the feed stops with it.
    const gone = new MutationObserver(() => { if (!box.isConnected && !document.contains(box)) { setTimeout(() => { if (!box.isConnected) { stop(); if (plan) plan.stop(); if (gate) gate.stop(); gone.disconnect(); } }, 1000); } });
    requestAnimationFrame(() => { draw(true); if (box.parentNode) gone.observe(document.body, { childList: true, subtree: true }); });
    return box;
  };
  // While the plan waits, the message box below the conversation says what a message there does.
  const placeholder = (sid) => { const s = session(sid); return has(s) && s.orch.plan === "waits" ? "Or say what to change" : ""; };

  // ── Home: one card for each thing that needs you, answered in place (app.js's askSheet hands over to this one) ──
  const homeSheet = (first, { inProject, changed: redraw, auto = false }) => {
    const s = first && first.sid && session(first.sid);
    if (!has(s) || !s.orch.needs) return null;
    let row = first, body = null, kind = "", gateId = "", outcome = null, left = false;
    const sid = row.sid;
    const orb = h("span", { class: "hm-orb" }), head = h("div", { class: "hm-ask-head" }), inner = h("div", { class: "hm-ask-body or-ask" });
    const el = h("section", { class: "hm-ask rv-sheet", "data-nav": row.nav, "data-sid": sid, "data-state": "needs", tabindex: "-1", "aria-label": "The orchestrator's plan" }, orb, head, inner);
    const calm = performance.now() + (auto ? 800 : 400);
    const drawHead = (v) => {
      const p = !inProject && row.p;
      const gate = kind === "gate" && v ? ((v.gates || {}).open || []).find((g) => g.id === gateId) : null;
      const word = kind === "gate" ? `${(gate && gate.name) || "A role"} waits for you` : "Plan";
      el.setAttribute("aria-label", kind === "gate" ? `${The((gate && gate.name) || "role")} waits for you` : "The orchestrator's plan");
      if (!differs(head, word, row.name, row.at && ago(row.at), p && [p.name, p.display, p.icon], gate && gate.role)) return;
      orb.replaceChildren(rowOrb("needs", ROW_ORB));
      fill(head, h("span", { class: "hm-head" }, h("span", { class: "or-kind" }, roleMark(kind === "gate" && gate ? markOf(v, gate.role) : "orchestrator", 14), word),
        h("a", { class: "q-t", href: `#/s/${sid}`, "data-key": `sheet:${row.nav}`, dir: "auto", textContent: row.name }), p ? whose(p) : null),
        row.at ? h("time", { title: "Waiting since", textContent: ago(row.at) }) : null);
    };
    const draw = () => {
      const f = feed(sid), v = f.data;
      if (!v) { if (!body) { kind = "plan"; drawHead(null); body = planBody(sid, "home"); fill(inner, body.el); } return; }
      const need = v.needs;
      if (!need) {  // answered: the card says what you did, once, and Home takes it away
        if (body) body.draw(true);
        if (redraw) setTimeout(() => !left && redraw(true), 900);
        return;
      }
      const nextKind = need.kind, nextGate = need.gate || "";
      if (!body || nextKind !== kind || nextGate !== gateId) {
        if (body) body.stop();
        kind = nextKind; gateId = nextGate;
        const gate = kind === "gate" ? ((v.gates || {}).open || []).find((g) => g.id === gateId) : null;
        body = kind === "gate" && gate ? gateBody(sid, gate, "home") : planBody(sid, "home");
        fill(inner, body.el);
        body.draw(true);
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
      if (e.timeStamp < calm || e.repeat) return;
      const n = Number(e.key);
      if (kind === "plan") { const b = el.querySelector(n === 1 ? '[data-key="plan-approve"]' : n === 2 ? '[data-key="plan-alone"]' : '[data-key="plan-words"]'); if (b) n === 3 ? b.focus() : b.click(); return; }
      const opt = el.querySelector(`[data-key^="gate-opt:"][data-key$=":${n}"]`);
      if (opt) opt.click(); else { const w = el.querySelector(".qa-input"); if (w) w.focus(); }
    }, true);
    const into = () => { const b = el.querySelector('[data-key="plan-approve"], .qa-opt[role=radio], .qa-input'); (b || el).focus({ preventScroll: true }); };
    el.addEventListener("click", (e) => { if (e.detail === 0 && e.target === el) into(); });
    return { el, nav: row.nav, inside: () => el.contains(document.activeElement), focus: into, press: into,
      update(next) { row = next; drawHead(feed(sid).data); },
      holds: () => false, asks: () => true,
      outcome: () => { const a = answeredNow.get(`plan:${sid}`) || (gateId && answeredNow.get(gateId)); return a ? (a.words === "approve" ? "You approved the plan" : a.words === "alone" ? "You asked it to work alone" : [a.choice, a.words].filter(Boolean).join(". ")) : outcome; },
      leave() { left = true; stop(); if (body) body.stop(); } };
  };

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
      h("div", { class: "sheet-head" }, h("h2", { id: `plan-h-${sid}` }, roleMark("orchestrator", 15), "The plan"),
        h("button", { type: "button", class: "icon", "data-key": "plan-close", "aria-label": "Close", title: "Close (esc)", onclick: () => dialog.close() }, uiIcon("close"))),
      h("div", { class: "sheet-body" }, body.el));
    planDialog = dialog;
    dialog.addEventListener("close", () => { body.stop(); if (planDialog === dialog) planDialog = null; if (location.hash === `#/s/${sid}/plan`) history.replaceState(null, "", `#/s/${sid}`); const back = document.querySelector(`[data-orch-plan="${sid}"]`); if (back) back.focus({ preventScroll: true }); });
    sheet(dialog);
    body.draw(true);
    requestAnimationFrame(() => { const b = dialog.querySelector('[data-key="plan-approve"]') || dialog.querySelector('[data-key="plan-close"]'); if (b) b.focus({ preventScroll: true }); });
  };
  window.addEventListener("hashchange", () => setTimeout(planRoute, 0));
  window.addEventListener("load", () => setTimeout(function wait() { if (hub.ready) planRoute(); else setTimeout(wait, 200); }, 0));
  // p in Crew opens the plan; anywhere else it stays the side panel's key (app.js asks first).
  const planKey = (target) => {
    const layer = target && target.closest && target.closest(".crew-layer[data-orch]");
    if (!layer || !on()) return false;
    go(`#/s/${layer.dataset.orch}/plan`);
    return true;
  };

  // ── The team in Crew and Map (crew.js hands its view over to this one for an orchestrator with an approved plan) ──
  const crew = (sid, mode, { onJump, onMode, session: sessionOf }, kit) => {
    const s = sessionOf(sid);
    if (!has(s) || !["approved", "stopped"].includes(s.orch.plan) || !kit) return null;
    const el = h("div", { class: "crew-layer", role: "tabpanel", id: `crew-${sid}`, "aria-labelledby": `view-${sid}-crew`, tabindex: "-1", "data-orch": sid });
    const top = h("div", { class: "crew-top" }), main = h("div", { class: "crew-main" }), side = h("div", { class: "crew-side" }), rail = h("div", { class: "crew-rail-box" });
    const seg = h("div", { class: "seg crew-modes", role: "radiogroup", "aria-label": "Show the crew as" });
    const ctx = { mode, picked: null, crew: null, confirm: null, stopping: "" };
    const confirms = new Map();  // an open confirmation is one element, kept across redraws
    const drawSeg = () => fill(seg, [["crew", "Tiles", "grid"], ["map", "Map", "flow"]].map(([m, word, ic]) => h("button", { type: "button", role: "radio", class: ctx.mode === m ? "on" : "", "aria-checked": ctx.mode === m ? "true" : "false",
      tabindex: ctx.mode === m ? "0" : "-1", "data-key": `mode-${m}`, onclick: () => setMode(m, true),
      onkeydown: (e) => { if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) { e.preventDefault(); setMode(ctx.mode === "map" ? "crew" : "map", true); seg.querySelector(".on").focus(); } } },
      uiIcon(ic), h("span", { class: "crew-mode-word", textContent: word }))));
    top.append(rail, seg);
    el.append(top, h("div", { class: "crew-split" }, main, side));
    let sig = "", owed = false, teamNow = false, passFrom = null;
    const pick = (id) => { const was = ctx.picked; ctx.picked = ctx.picked === id ? null : id; draw(true); requestAnimationFrame(() => { const t = ctx.picked ? side.querySelector('[data-key="detail-close"]') : was && main.querySelector(`[data-id="${CSS.escape(was)}"]`); if (t && t.offsetParent) t.focus({ preventScroll: true }); }); };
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
        if (run) { await post(sid, `runs/${run.id}/stop`, {}); say(`${The(run.name)} stopped. Its work so far is kept.`); }
        else { const r = await post(sid, "stop", {}); say(`Everything stopped: ${countOf((r.stopped || []).length, "role")}. Their work so far is kept.`); }
      } catch (e) { explain(e); }
      finally { ctx.stopping = ""; confirms.delete(key); ctx.confirm = null; await feed(sid).load(); draw(true); tick(); focusKey(run ? "detail-close" : "stop-all"); }
    };
    const runFor = (v, i) => (v.runs || []).filter((r) => r.row === i + 1).pop() || null;
    const roster = (v) => {
      const rows = (v.plan || {}).rows || [];
      const out = rows.map((r, i) => ({ key: `row-${i}`, role: r.role, name: nameOf(v, r.role), row: r, i, run: runFor(v, i) }));
      (v.runs || []).filter((r) => !(r.row >= 1 && r.row <= rows.length)).forEach((r) => {  // a run the plan's rows don't place: its role's row, else its own
        const at = out.find((x) => x.role === r.role && !x.run);
        if (at) at.run = r; else out.push({ key: `run-${r.id}`, role: r.role, name: r.name || nameOf(v, r.role), row: null, i: out.length, run: r });
      });
      out.forEach((x, k) => { x.prev = k ? out[k - 1].name : ""; x.w = runWords(v, x.run, (x.row && (x.row.after || []).length) ? nameOf(v, (rows[x.row.after[x.row.after.length - 1] - 1] || {}).role) : ""); x.mk = markOf(v, x.role); });
      return out;
    };
    const leadWords = (v, team, data) => {
      const waits = team.filter((x) => x.w.cls === "waits"), working = team.filter((x) => x.w.cls === "run");
      if (waits.length) return `Waiting with ${the(waits[0].name)} for your answer`;
      if (working.length) return `Following ${andList(working.map((x) => the(x.name)))}`;
      const lead = (data && data.lead) || {};
      if ((sessionOf(sid) || {}).state === "working") return lead.now || "Working";
      return lead.said ? lead.said.replace(/\s+/g, " ").slice(0, 160) : team.every((x) => x.run && x.run.end) ? `Every role has ended` : "Waiting";
    };
    const tile = (v, x, k) => {
      const run = x.run, w = x.w, id = x.key;
      const steps = stepsOf(v, x.role, run ? run.version : undefined);
      const count = run ? run.of : steps ? steps.length : 0;
      const label = `${x.name}: ${w.word}${w.now && w.now !== w.word ? `. ${w.now}` : ""}`;
      return h("article", { class: `crew-tile or-tile ${w.tile} ${ctx.picked === id ? "picked" : ""}${passFrom && passFrom.to === id ? " m-took" : ""}`, style: `--i:${k + 1}` },
        h("header", {}, roleMark(x.mk, 15, k + 1), h("button", { type: "button", class: "crew-open", "data-id": id, "aria-expanded": ctx.picked === id ? "true" : "false", "aria-controls": `crew-detail-${sid}`, "aria-label": label, onclick: () => pick(id) }, x.name),
          run && run.started ? h("span", { class: "crew-meta mono", textContent: clockAt(run.started) }) : null),
        w.now ? h("p", { class: `crew-now${w.cls === "waits" || w.cls === "bad" ? " strong" : ""}`, dir: "auto", textContent: w.now }) : null,
        run && run.end === "finished" && (run.handed || []).length ? h("p", { class: "or-over" }, icon("file"), h("code", { title: run.handed[run.handed.length - 1], textContent: base(run.handed[run.handed.length - 1]) }), run.handed.length > 1 ? ` and ${run.handed.length - 1} more` : null) : null,
        w.cls === "waits" ? h("div", { class: "over" }, h("button", { type: "button", class: "btn primary", "data-key": `answer:${id}`, textContent: "Answer", onclick: () => pick(id) })) : null,
        h("footer", {}, stepLine(v, run, x.role, w.word), h("span", { textContent: run ? w.word : count ? countOf(count, "step") : "To come" })));
    };
    const board = (v, data) => {
      const team = roster(v), p = v.plan || {};
      const anyLive = team.some((x) => x.run && !x.run.end);
      const s_ = sessionOf(sid) || {};
      const closed = !s_.alive && team.filter((x) => x.run && x.run.end === "stopped when the session closed");
      const head = h("div", { class: "or-run" },
        h("header", {}, h("b", { textContent: "Plan" }), h("span", { textContent: `${p.state === "stopped" ? "Stopped" : p.by === "hub" ? "Started by itself" : "Approved"} ${clockAt(p.state === "stopped" ? p.halted : p.at)} · ${planTitle(p.rows || []).replace(/^(\w)/, (c) => lower(c))}` }), h("span", { class: "sp" }),
          h("a", { class: "rv-link", href: `#/s/${sid}/plan`, "data-key": "open-plan", "data-orch-plan": sid, textContent: "Open the plan" }),
          anyLive && !confirms.has("stop-all") ? h("button", { type: "button", class: "btn", "data-key": "stop-all", textContent: "Stop everything", onclick: () => { draw(true, "stop-all"); focusKey("stop-all-no"); } }) : null),
        confirms.has("stop-all") ? confirms.get("stop-all") : null,
        h("ol", { class: `or-rail${team.length > 8 ? " many" : ""}`, "aria-label": "The plan, as it runs" }, team.map((x, k) => h("li", { class: `${x.w.cls}${passFrom && passFrom.to === x.key ? " m-took" : ""}`, style: `--i:${k}`, "data-role": x.key },
          h("span", { class: "who" }, roleMark(x.mk, 10, k), h("span", { class: "t", textContent: x.name })),
          h("span", { class: "st" }, stepLine(v, x.run, x.role, x.w.word), h("span", { textContent: x.run ? x.w.word : x.w.word })))),
          h("i", { class: "or-cube", "aria-hidden": "true" })));
      if (ctx.mode === "map") return h("div", { class: `crew-board${teamNow ? " m-team" : ""}` }, closed && closed.length ? closedLine(closed) : null, head, mapOf(v, team, data));
      const lead = h("div", { class: "crew-grid top" }, h("article", { class: `crew-tile lead or-lead ${anyLive || s_.state === "working" ? "s-running" : ""}`, style: "--i:0", "aria-label": "Orchestrator" },
        h("header", {}, roleMark("orchestrator", 15, 0), h("b", { textContent: "Orchestrator" }), h("span", { class: "crew-meta mono", textContent: modelName(s_.model) || "" })),
        h("p", { class: "crew-big", dir: "auto", textContent: leadWords(v, team, data) }),
        h("footer", {}, h("span", { textContent: v.started ? `Started ${clockAt(v.started)}` : "" }), h("span", { textContent: countOf(team.length, "role") }))));
      const groups = [["Waits for you", (x) => x.w.cls === "waits", "go"], ["Working now", (x) => x.w.cls === "run", "go"], ["Not finished", (x) => x.run && x.run.end && x.run.end !== "finished", ""], ["To come", (x) => !x.run, ""], ["Done", (x) => x.run && x.run.end === "finished", ""]];
      return h("div", { class: `crew-board${teamNow ? " m-team" : ""}` }, closed && closed.length ? closedLine(closed) : null, head, lead,
        groups.map(([title, test, cls]) => { const list = team.filter(test); return list.length ? h("section", { class: "crew-sec" }, h("h3", { class: cls, textContent: `${title} · ${list.length}` }), h("div", { class: "crew-grid" }, list.map((x) => tile(v, x, team.indexOf(x))))) : null; }));
    };
    const closedLine = (closed) => {
      const s_ = sessionOf(sid) || {};
      return h("div", { class: "fail-line calm", role: "status" }, h("span", { textContent: `The session closed while ${andList(closed.map((x) => the(x.name)))} worked. Nothing was lost: ${closed.some((x) => x.run.worktree && x.run.worktree.branch) ? "its commits are on its branch" : "its work is kept"}, and the orchestrator can wake the same ${closed.length === 1 ? closed[0].name : "roles"}.` }),
        canResume(s_) ? h("button", { type: "button", class: "btn", "data-key": "resume-session", textContent: "Resume the session", onclick: guard(() => resumeSession(s_)) }) : null);
    };
    const mapOf = (v, team, data) => h("div", { class: "or-map" },
      h("div", {}, h("div", { class: `map-node ${team.some((x) => x.run && !x.run.end) ? "s-running" : ""}` }, h("b", {}, roleMark("orchestrator", 12), "Orchestrator"), h("small", { dir: "auto", textContent: leadWords(v, team, data) }))),
      h("div", { class: "or-map-roles" }, team.map((x, k) => {
        const next = team[k + 1], run = x.run, handed = run && run.end === "finished" ? run.handed || [] : [];
        return [h("button", { type: "button", class: `map-node ${x.w.cls === "run" ? "s-running" : ""} ${ctx.picked === x.key ? "picked" : ""}`, "data-id": x.key, "aria-label": `${x.name}: ${x.w.word}`, onclick: () => pick(x.key) },
          h("b", {}, roleMark(x.mk, 12), x.name), h("small", {}, stepLine(v, run, x.role, x.w.word), h("span", { textContent: run ? `${x.w.word}${x.w.now && x.w.now !== x.w.word ? ` · ${x.w.now}` : ""}` : x.w.word }))),
          next ? h("div", { class: `or-hand${handed.length ? " go" : ""}` }, ...(handed.length ? withFiles("Handed over ", handed.slice(0, 4), handed.length > 4 ? ` and ${handed.length - 4} more` : "") : [run && run.end ? "Handed over nothing" : `Hands over to ${the(next.name)} when it is done`]),
            run && run.sent_back ? ` · ${countOf(run.sent_back, "finding")} came back` : null) : null];
      })));
    const detailOf = (v, team) => {
      const x = team.find((t) => t.key === ctx.picked);
      if (!x) return null;
      const run = x.run, w = x.w, role = roleNow(x.role, run ? run.version : versionOf(v, x.role));
      const steps = stepsOf(v, x.role, run ? run.version : undefined);
      const done = new Map(((run && run.steps) || []).map((s) => [s.id, s]));
      const gate = run && run.waits ? ((v.gates || {}).open || []).find((g) => g.id === run.waits.gate) : null;
      if (gate && (!ctx.gate || ctx.gate.id !== gate.id)) { if (ctx.gate) ctx.gate.body.stop(); ctx.gate = { id: gate.id, body: gateBody(sid, gate, "crew") }; }
      if (!gate && ctx.gate) { ctx.gate.body.stop(); ctx.gate = null; }
      if (ctx.gate) ctx.gate.body.draw();
      const k = team.indexOf(x), next = team[k + 1], prev = team[k - 1];
      const given = prev && prev.run && prev.run.end === "finished" ? prev.run.handed || [] : [];
      const trail = steps ? steps.map((st) => { const d = done.get(st.id), inHand = run && run.step && run.step.id === st.id;
        const cls = d ? "d" : inHand && run.state === "working" ? "n" : inHand && run.end === "not finished" ? "x" : "t";
        return h("li", { class: cls }, h("i"), h("span", {}, h("b", { dir: "auto", textContent: st.name || st.id }), d && d.produced ? h("span", {}, "Produced: ", h("code", { title: d.produced, textContent: base(d.produced) })) : cls === "n" ? "In hand" : cls === "x" ? "Not finished" : null,
          gateKind(st) === "wait" && run && run.state === "waits" && run.waits && d && gate && gate.step === st.id ? [h("br"), h("span", { class: "wait", textContent: "Waits for you here" })] : null)); })
        : ((run && run.steps) || []).map((st) => h("li", { class: "d" }, h("i"), h("span", {}, h("b", { dir: "auto", textContent: st.name || st.id }), st.produced ? h("span", {}, "Produced: ", h("code", { textContent: base(st.produced) })) : null)));
      if (!steps && run && run.step) trail.push(h("li", { class: run.state === "working" ? "n" : "t" }, h("i"), h("span", {}, h("b", { textContent: run.step.name }), run.state === "working" ? "In hand" : null)));
      const live = run && !run.end;
      const stopKey = `stop-${x.key}`;
      return h("aside", { class: "crew-detail or-detail", id: `crew-detail-${sid}`, "aria-labelledby": `crew-detail-${sid}-h` },
        h("header", {}, roleMark(x.mk, 15), h("h2", { id: `crew-detail-${sid}-h`, textContent: x.name }), h("button", { type: "button", class: "icon", "data-key": "detail-close", "aria-label": "Close", title: "Close (esc)", onclick: () => pick(null) }, uiIcon("close"))),
        h("p", { class: "crew-meta" }, [run && run.version ? `Version ${run.version}` : versionOf(v, x.role) ? `Version ${versionOf(v, x.role)}` : "", role && role.model ? `${modelName(role.model) || role.model}${role.effort ? `, ${role.effort}` : ""}` : ""].filter(Boolean).join(" · "), " · ", h("a", { class: "rv-link", href: `#/settings/roles/${encodeURIComponent(x.role)}`, textContent: "Open the role" })),
        gate && ctx.gate ? h("div", { class: "crew-block or-ask" }, h("h4", { textContent: "Waits for you" }), ctx.gate.body.el) : h("div", { class: "crew-block" }, h("h4", { textContent: run ? (run.end ? "How it ended" : "Now") : "To come" }), h("p", { dir: "auto", textContent: w.now || w.word })),
        trail.length ? h("div", { class: "crew-block" }, h("h4", { textContent: "Its steps" }), h("ol", { class: "or-trail" }, trail)) : null,
        run && run.end === "finished" && (run.handed || []).length ? h("div", { class: "crew-block" }, h("h4", { textContent: next ? `Handed over to ${the(next.name)}` : "Handed over" }), run.handed.map((f) => h("p", { class: "or-over" }, icon("file"), h("code", { title: f, textContent: f })))) : null,
        given.length ? h("div", { class: "crew-block" }, h("h4", { textContent: "Was handed" }), given.map((f) => h("p", { class: "or-over" }, icon("file"), h("code", { title: f, textContent: f })))) : null,
        run && run.sent_back ? h("div", { class: "crew-block" }, h("h4", { textContent: "Sent back to it" }), h("p", { textContent: `${countOf(run.sent_back, "time")}. The same ${x.name} continues, with what it already knows.` })) : null,
        x.row ? h("div", { class: "crew-block" }, h("h4", { textContent: "What it was given" }), h("p", { dir: "auto", textContent: `The brief, word for word, and the plan's row for this role: ${x.row.does}` })) : null,
        live ? h("div", { class: "crew-block" }, confirms.has(stopKey) ? confirms.get(stopKey) : h("div", { class: "hm-acts" }, h("button", { type: "button", class: "btn", "data-key": stopKey, textContent: "Stop this role", onclick: () => { draw(true, stopKey, run, x.name); focusKey(`${stopKey}-no`); } })), h("p", { class: "or-note", textContent: `Its work so far is kept${run.worktree && run.worktree.branch ? " on its branch" : ""}.` })) : null);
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
      // Moment 2: a role ended and the next one started since the last look, on this screen.
      if (f.prev && !passFrom) {
        const before = new Map((f.prev.runs || []).map((r) => [r.id, r]));
        const started = (v.runs || []).find((r) => !before.has(r.id) && r.state === "working");
        const ended = (v.runs || []).find((r) => r.end === "finished" && before.has(r.id) && !before.get(r.id).end);
        if (started && ended && once(`pass:${started.id}`)) { const team = roster(v); const a = team.find((x) => x.run && x.run.id === ended.id), b = team.find((x) => x.run && x.run.id === started.id); if (a && b) { passFrom = { from: a.key, to: b.key }; say(`${The(ended.name)} handed over to ${the(started.name)}.`); } }
      }
      const key = JSON.stringify([ctx.mode, ctx.picked, [...confirms.keys()], ctx.stopping, v.plan, v.runs, v.gates, (sessionOf(sid) || {}).state, (sessionOf(sid) || {}).alive, ctx.crew && ctx.crew.lead, [...roleFull.values()].map((r) => !!r.role)]);
      if (!force && key === sig) return;
      if (!force && busyIn(el)) { owed = true; return; }
      sig = key; owed = false;
      if (!teamNow && !seenTeam(sid) && el.isConnected && !el.hidden) { markTeam(sid); teamNow = !stillMotion(); if (teamNow) setTimeout(() => { teamNow = false; }, 600); }
      const team = roster(v);
      const keep = main.scrollTop;
      refillKeep(main, board(v, ctx.crew));
      const more = detailOf(v, team);
      refillKeep(side, more);
      el.classList.toggle("with-detail", !!more);
      main.scrollTop = keep;
      if (passFrom) {
        const move = passFrom; passFrom = null;
        const a = main.querySelector(`.or-rail [data-role="${move.from}"]`), b = main.querySelector(`.or-rail [data-role="${move.to}"]`), cube = main.querySelector(".or-rail .or-cube");
        if (a && b && cube && a.offsetParent) {
          const r = cube.parentElement.getBoundingClientRect(), ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
          cube.style.setProperty("--x0", `${ra.right - r.left - 16}px`); cube.style.setProperty("--y0", `${ra.bottom - r.top - 4}px`);
          cube.style.setProperty("--x1", `${rb.left - r.left + 10}px`); cube.style.setProperty("--y1", `${rb.bottom - r.top - 4}px`);
          cube.classList.add("go");
          el.dataset.passes = Number(el.dataset.passes || 0) + 1;  // how many handovers played here: once each
          setTimeout(() => cube.classList.remove("go"), 400);
        }
        setTimeout(() => main.querySelectorAll(".m-took").forEach((n) => n.classList.remove("m-took")), 600);
      }
      if (teamNow) setTimeout(() => main.querySelectorAll(".m-team").forEach((n) => n.classList.remove("m-team")), 600);
    };
    const setMode = (m, told) => { if (m !== ctx.mode) { ctx.mode = m; } drawSeg(); draw(true); if (told && onMode) onMode(m); };
    drawSeg();
    // The timeline of your prompts and the lead's words come from crew.js's own feed, as for any session.
    let stopCrew = null, stopOrch = null;
    const start = () => {
      if (!stopOrch) stopOrch = watch(sid, () => draw());
      if (!stopCrew) stopCrew = kit.watch(sid, (data) => { if (!data) return; ctx.crew = data; const place = kit.railPlace(rail); kit.refill(rail, kit.timeline(data, { onJump, size: el.dataset.size || "", was: place })); draw(); });
    };
    const resize = new ResizeObserver(() => { const w = main.clientWidth || el.clientWidth; const size = w >= 1100 ? "xl" : w >= 720 ? "l" : w >= 420 ? "m" : "s"; if (size !== el.dataset.size) el.dataset.size = size; });
    resize.observe(el);
    start();
    el.addEventListener("focusout", () => setTimeout(() => { if (owed && !busyIn(el)) draw(true); }, 0));
    el.crewClose = () => pick(null);
    return {
      el,
      get picked() { return ctx.picked; },
      setMode: (m) => setMode(m, false),
      pick: (id) => { const team = feed(sid).data ? roster(feed(sid).data) : []; const x = team.find((t) => t.key === id || (t.run && t.run.id === id) || t.role === id); ctx.picked = x ? x.key : null; draw(true); },
      pause: () => { if (stopCrew) { stopCrew(); stopCrew = null; } if (stopOrch) { stopOrch(); stopOrch = null; } },
      resume: () => start(),
      destroy: () => { if (stopCrew) stopCrew(); if (stopOrch) stopOrch(); if (ctx.gate) ctx.gate.body.stop(); resize.disconnect(); el.remove(); },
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
        const blocked = tasks > 1 ? "An orchestrator is one session with one task: take the other agents out first." : agent ? "An orchestrator runs as Claude itself: set Run as back to Claude first." : "";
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

  // ── The quiet line under the session, in the sidebar and on Home ──
  const line = (s) => has(s) && s.orch.line ? s.orch.line : null;

  window.hubOrch = { on, has, line, chatBox, placeholder, sheet: homeSheet, crew, planKey, picker, mark: roleMark, feed, watch };
})();
