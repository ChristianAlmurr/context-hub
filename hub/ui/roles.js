"use strict";
// Settings › Roles (#/settings/roles, g r): the roles an orchestrator picks from, and one role's page, where its way of
// working reads as a line of steps from start to finish and is changed in place. Edits gather on this device and become
// one version when you press Use them (hub_roles.py keeps the versions). Every word from a role, a skill or an agent file
// is put in as text. While Settings › Features › Orchestrator and roles is off, app.js never calls in here, so nothing is
// asked of the server. app.js reaches this file through window.hubRoles (the list is at the end).
(() => {
  // ── marks and small drawings ──
  const GLYPH = {  // the four starters' and the orchestrator's 5×5 marks, from the design (mockup/data.js)
    orchestrator: "2,0 2,1 0,2 1,2 2,2 3,2 4,2 2,3 2,4",
    designer: "0,0 1,0 2,0 3,0 4,0 0,2 1,2 3,2 4,2 0,3 1,3 3,3 4,3 0,4 1,4 3,4 4,4",
    coder: "1,1 3,1 0,2 4,2 1,3 3,3 2,0 2,4",
    researcher: "1,0 2,0 0,1 3,1 0,2 3,2 1,3 2,3 3,3 4,4",
    reviewer: "4,0 4,1 3,2 0,2 2,3 1,3 1,4",
    plain: "0,0 4,0 0,4 4,4 2,2",
  };
  const IC = {
    grip: '<g fill="currentColor" stroke="none"><rect x="5" y="3" width="2" height="2"/><rect x="9" y="3" width="2" height="2"/><rect x="5" y="7" width="2" height="2"/><rect x="9" y="7" width="2" height="2"/><rect x="5" y="11" width="2" height="2"/><rect x="9" y="11" width="2" height="2"/></g>',
    warn: '<path d="M8 2.5 14 13H2Z"/><path d="M8 6.5v3M8 11.2v.1"/>',
    search: '<circle cx="7" cy="7" r="4.25"/><path d="m10.2 10.2 3.3 3.3"/>',
  };
  const icon = (name) => svg(IC[name] || UI[name]);
  // Role ids, marks, skill and project names come from data: anything keyed by one is a map with no prototype, and a
  // constant table is read only through its own properties, so "constructor" or "__proto__" is just a name.
  const bag = () => Object.create(null);
  const own = (o, k) => o != null && Object.prototype.hasOwnProperty.call(o, k) ? o[k] : undefined;
  const roleMark = (markId, size) => {
    const cells = typeof own(GLYPH, markId) === "string" ? own(GLYPH, markId).split(" ").map((c) => c.split(",").map(Number)) : glyphCells(markId || "role");
    const tile = h("span", { class: "mark role", style: `width:${size}px;height:${size}px` });
    tile.innerHTML = `<svg viewBox="0 0 5 5" fill="currentColor" shape-rendering="crispEdges" aria-hidden="true">${cells.map(([x, y]) => `<rect x="${x}" y="${y}" width="1" height="1"/>`).join("")}</svg>`;
    return tile;
  };
  const tag = (text, cls = "") => h("span", { class: `tag${cls ? " " + cls : ""}`, textContent: text });
  const NUM = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen", "Twenty"];
  const times = (n) => n === 1 ? "once" : n === 2 ? "twice" : `${n} times`;
  const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
  const q = (text) => `“${text}”`;
  const andList = (items) => items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
  const thousands = (n) => Number(n).toLocaleString("en-GB");
  const aboutWords = (n) => { const r = n < 1000 ? Math.round(n / 10) * 10 : Math.round(n / 100) * 100; return `about ${thousands(Math.max(r, n ? 10 : 0))} words`; };
  const chars = (text) => Array.from(text || "").length;  // as Python counts them
  const EFFORT = [["", "Default"], ["low", "Low"], ["medium", "Medium"], ["high", "High"], ["xhigh", "Extra high"], ["max", "Max"]];
  const EDITABLE = ["id", "name", "mark", "use_when", "draft", "off", "instructions", "steps", "done", "skills", "model", "effort", "tools", "worktree", "limit"];
  const STEP_KEYS = ["name", "do", "skill", "produces", "gate", "checklist", "wait_if"];
  const LIMIT = 8000;
  const same = (a, b) => JSON.stringify(a === undefined ? null : a) === JSON.stringify(b === undefined ? null : b);
  const copy = (x) => JSON.parse(JSON.stringify(x));
  // Steps on a phone get a "more" button, on a desk a grip.
  const gripIcon = () => icon(phone.matches ? "dots" : "grip");

  // ── the server ──
  // PUT and the refusal's own fields (reason, field, step, version) are needed here, so this is api() with a method.
  const call = async (method, path, body) => {
    const options = body === undefined && method === "GET" ? {} : { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) };
    const response = await fetch(path, options).catch(() => { throw Object.assign(known(NO_ANSWER), { offline: true }); });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Object.assign(known(data.error || NO_ANSWER), { status: response.status, reason: data.reason || "", field: data.field || "", step: data.step || 0, version: data.version || 0 });
    return data;
  };
  const get = (path) => call("GET", path);
  const post = (path, body) => call("POST", path, body);

  // ── what this page holds ──
  const R = {
    root: null, host: null, key: null, part: "", timer: 0,
    list: null, listErr: "", listAt: 0, listOff: "",
    detail: bag(), detailErr: bag(), detailOff: bag(),
    inv: null, invErr: "", invAt: 0,
    ed: bag(),  // role id → { base, draft, why, open, tools, stale, err, said, left }
    lift: null,  // { sid, from }: the step lifted by its handle
    undo: null,  // the role deleted last, while its Undo is offered
    recv: bag(), recvOpen: bag(), recvFor: "", recvBusy: "",
    texts: bag(),  // skill name → its text, or { err }
    caresOpen: bag(),  // role id → "What it cares about" shown whole
    slow: 0,
  };
  const where = () => {
    const p = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map((x) => { try { return decodeURIComponent(x); } catch { return x; } });
    return p[0] === "settings" && p[1] === "roles" ? { id: p[2] || "", part: p[3] || "" } : { id: "", part: "" };
  };
  const nameOf = (id) => { const e = R.ed[id], d = R.detail[id], listed = R.list && R.list.roles.find((r) => r.id === id); return (e && e.draft.name) || (d && d.role && d.role.name) || (listed && listed.name) || ""; };
  const theName = (id) => nameOf(id) ? `the ${nameOf(id)}` : "this role";

  // ── a role as it reads: its own text, counted as hub_roles.size() counts it (render without the hub's lines or skills) ──
  const ownText = (role) => {
    const out = [];
    if (role.instructions) out.push(role.instructions);
    const lines = ["## Your steps", "Do them in order."];
    (role.steps || []).forEach((s, i) => {
      lines.push(`${i + 1}. ${s.name} (step ${s.id})`, `   ${s.do || ""}`.split("\n").join("\n   "), `   It must produce: ${s.produces || ""}`);
      if (s.skill) lines.push(`   Open the ${s.skill} skill for this step, with the Skill tool, when you get here.`);
      if (s.gate === "check") { lines.push("   Before you record it, check each of these, and say in what it produced any you couldn't:"); (s.checklist || []).forEach((c) => lines.push(`   - ${c}`)); }
      if (s.gate === "wait") lines.push(s.wait_if ? `   Wait for the person only if ${s.wait_if}. Otherwise record it as done and carry on.` : "   Then wait for the person.");
    });
    out.push(lines.join("\n"));
    out.push("## Done means\nYour final message gives each of these as proof:\n" + (role.done || []).filter((d) => d.trim()).map((d) => `- ${d}`).join("\n"));
    return out.join("\n\n");
  };
  // What differs between two versions, part by part, steps by their ids: the same list hub_roles.differences() makes.
  const differences = (was, now) => {
    const out = [];
    for (const key of EDITABLE.slice(1)) {
      if (key !== "steps") { if (!same(was[key], now[key])) out.push(key); continue; }
      const old = new Map((was.steps || []).map((s) => [s.id, s])), fresh = new Map((now.steps || []).map((s) => [s.id, s]));
      (was.steps || []).forEach((s) => { if (!fresh.has(s.id)) out.push(`steps.${s.id}`); });
      (now.steps || []).forEach((s) => { if (!old.has(s.id)) { out.push(`steps.${s.id}`); return; } STEP_KEYS.forEach((k) => { if (!same(old.get(s.id)[k], s[k])) out.push(`steps.${s.id}.${k}`); }); });
      const kept = (was.steps || []).map((s) => s.id).filter((id) => fresh.has(id)), order = (now.steps || []).map((s) => s.id).filter((id) => old.has(id));
      if (!same(kept, order)) out.push("steps.order");
    }
    return out;
  };
  const editable = (role) => { const out = {}; EDITABLE.forEach((k) => { if (k in role) out[k] = copy(role[k]); }); return out; };
  const blank = () => ({ id: "", name: "", mark: "", use_when: "", draft: true, off: false, instructions: "", steps: [{ id: "work", name: "", do: "", produces: "", gate: "go" }], done: [""],
    skills: { always: [], may: [] }, model: "", effort: "", tools: [], worktree: false, limit: LIMIT, version: 0 });
  const slug = (text) => String(text || "").toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^[^a-z]+/, "").replace(/-+$/, "").slice(0, 40).replace(/-+$/, "");
  const freshStepId = (role) => { const ids = new Set(role.steps.map((s) => s.id)); let n = role.steps.length + 1; while (ids.has(`step-${n}`)) n++; return `step-${n}`; };

  // ── edits: gathered here, kept on this device until Use them ──
  const store = (id) => `hub.roleDraft.${id}`;
  const keep = (id) => {
    const e = R.ed[id];
    if (!e || id === "new") return;
    clearTimeout(e.saveTimer);
    e.saveTimer = setTimeout(() => { if (count(id)) saved.set(store(id), { v: e.base.version, draft: e.draft, at: Math.floor(Date.now() / 1000) }); else localStorage.removeItem(store(id)); }, 250);
  };
  const edOf = (id) => {
    if (R.ed[id]) return R.ed[id];
    if (id === "new") return (R.ed.new = { base: blank(), draft: blank(), why: "", open: null, tools: false, stale: null, err: null, said: null, left: null });
    const d = R.detail[id];
    if (!d || !d.role) return null;
    const base = { ...editable(d.role), version: d.version };
    const e = R.ed[id] = { base, draft: editable(d.role), why: "", open: null, tools: false, stale: null, err: null, said: null, left: null };
    const left = saved.get(store(id), null);
    if (left && left.draft && Array.isArray(left.draft.steps)) {
      e.draft = { ...editable(d.role), ...left.draft };
      const n = count(id);
      if (!n) localStorage.removeItem(store(id));
      else { e.left = { n, at: left.at }; if (left.v !== d.version) e.stale = { version: d.version, from: left.v, text: `${d.role.name} changed since you left these changes: it is at version ${d.version} now, and they were made on version ${left.v}.` }; }
    }
    return e;
  };
  const count = (id) => { const e = R.ed[id]; return e ? differences(e.base, e.draft).length : 0; };
  // Where a path of the page's text lives in a role.
  const read = (role, path) => {
    const [a, b, c] = path.split(".");
    if (a === "steps") { const s = role.steps.find((x) => x.id === b); return s ? s[c] || "" : null; }
    if (a === "done") return role.done[Number(b)] != null ? role.done[Number(b)] : null;
    return role[a] || "";
  };
  const write = (role, path, value) => {
    const [a, b, c] = path.split(".");
    if (a === "steps") { const s = role.steps.find((x) => x.id === b); if (s) { if (c === "wait_if" && !value) delete s.wait_if; else s[c] = value; } }
    else if (a === "done") role.done[Number(b)] = value;
    else role[a] = value;
  };

  // A piece of text you press and change in place.
  const ed = (id, path, label, ph, multi) => {
    const e = R.ed[id], now = read(e.draft, path), was = read(e.base, path);
    const el = h("span", { "data-edit": path, "data-key": `ed-${path}`, dir: "auto", contenteditable: "plaintext-only", spellcheck: "true", role: "textbox", "aria-label": label, "data-ph": ph || "",
      "aria-multiline": multi ? "true" : undefined, class: now !== was && !(was === null && !now) ? "dirty" : "", textContent: now || "" });
    el.addEventListener("input", () => {
      let value = el.innerText.replace(/ /g, " ");
      if (!multi) value = value.replace(/\s*\n\s*/g, " ");
      if (value === "\n") value = "";
      write(e.draft, path, multi ? value.replace(/\n$/, "") : value.trim() === "" ? "" : value);
      el.classList.toggle("dirty", read(e.draft, path) !== read(e.base, path));
      if (!el.textContent) el.replaceChildren();  // :empty shows the hint again
      changed(id, false);
    });
    // Enter (Shift+Enter for a new line where there can be one) or Esc leaves the text, and focus goes somewhere you can
    // carry on from: the step's handle, the head for its name and the rest of the role, or Add a line under Done means.
    el.addEventListener("keydown", (ev) => {
      if ((ev.key === "Enter" && !(multi && ev.shiftKey)) || ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); leaveText(path); }
    });
    el.addEventListener("blur", () => { if (path.endsWith(".name") || path === "name") syncNames(id); });
    return el;
  };
  // After a change: the bar's count, the room, and this device's copy. A change to the structure draws the page again.
  const changed = (id, redraw = true) => {
    const e = R.ed[id];
    if (e) { e.said = null; e.err = null; e.undoDraft = null; }  // a new change ends the Undo of a Discard
    keep(id);
    if (redraw) draw(); else { syncBar(id); syncRoom(id); }
  };
  const leaveText = (path) => {
    const [a, b] = path.split(".");
    const to = a === "steps" ? `grip-${b}` : a === "done" ? "ro-add-done" : "ro-head";
    const el = R.root && R.root.querySelector(`[data-key="${CSS.escape(to)}"]`);
    if (el) el.focus(); else if (document.activeElement) document.activeElement.blur();
  };
  const syncNames = (id) => { if (where().id === id) drawTop(); };

  // ── the page's frame ──
  const show = (body) => {
    const w = where();
    R.host = body;
    body.classList.add("wide");
    const fresh = !R.root || R.root.parentNode !== body;
    // Back on the list from a role, that row is marked. Kept apart from R.key: Settings may hand over a new body.
    if (R.was && R.was !== "new" && !w.id && R.was !== w.id) R.cameFrom = R.was;
    R.was = w.id;
    if (fresh) { R.root = h("div", { class: "ro-page" }); fill(body, R.root); R.key = null; }
    if (R.key !== w.id) {
      if (R.key !== null) { view.scrollTop = 0; if (R.key !== w.id) R.lift = null; }
      if (w.id === "new") R.focusAfter = { key: "ed-name", at: "new" };  // n, New role: straight into its name
      R.key = w.id; R.part = w.part;
      load(true);
      draw();
      if (w.part) requestAnimationFrame(() => toPart(w.part));
    } else if (R.part !== w.part) { R.part = w.part; toPart(w.part); }
    drawTop();
    setKeys();
    if (!R.timer) R.timer = setInterval(poll, 20000);
  };
  // Leaving the page: true when it was showing, so Settings takes its keys back.
  const hide = () => { const was = !!R.root; clearInterval(R.timer); R.timer = 0; R.root = null; R.key = null; R.lift = null; return was; };
  const live = () => !!R.root && R.root.isConnected;
  const toPart = (part) => { const t = R.root && R.root.querySelector(`#ro-${CSS.escape(part)}`); if (t) { t.scrollIntoView({ block: "start" }); const d = t.querySelector("details"); if (part === "receives" && d) d.open = true; } };
  const drawTop = () => {
    const id = where().id;
    if (!id) { if (phone.matches) setTop([h("a", { class: "crumb", href: "#/settings", "data-key": "settings-back" }, h("span", { class: "t", textContent: "Settings" })), tail("Roles")]); else setTop([h("a", { href: "#/settings", "data-key": "crumb-settings", textContent: "Settings" }), tail("Roles")]); return; }
    const name = id === "new" ? "New role" : nameOf(id);
    // While a role loads its name isn't known: no slash with nothing after it.
    if (phone.matches) setTop([h("a", { class: "crumb", href: "#/settings/roles", "data-key": "roles-back" }, h("span", { class: "t", textContent: "Roles" })), name ? tail(name) : null].filter(Boolean));
    else setTop([h("a", { href: "#/settings", "data-key": "crumb-settings", textContent: "Settings" }), h("a", { href: "#/settings/roles", "data-key": "crumb-roles", textContent: "Roles" }), name ? tail(name) : null].filter(Boolean));
  };
  // Keys: on the list j k ↵ (rows are data-nav) and n; on a role e, j k between steps, and Esc up a level.
  const setKeys = () => {
    const id = where().id;
    const up = () => go(id ? "#/settings/roles" : phone.matches ? "#/settings" : "#/");
    if (!id) { bind([["j k", "move"], ["↵", "open"], ["n", "new role"], ["esc", "back"]], { n: () => go("#/settings/roles/new"), Escape: up }); return; }
    const grips = () => [...R.root.querySelectorAll(".ro-step .or-grip")];
    const step = (by) => { const all = grips(); if (!all.length) return; const at = all.indexOf(document.activeElement.closest && document.activeElement.closest(".ro-step") ? document.activeElement.closest(".ro-step").querySelector(".or-grip") : null); const next = all[at < 0 ? (by > 0 ? 0 : all.length - 1) : Math.max(0, Math.min(all.length - 1, at + by))]; next.focus(); next.scrollIntoView({ block: "nearest" }); };
    const learn = window.hubLearn && hubLearn.keys(id);  // y and n while a dream's proposal waits here (ui/learn.js)
    bind(() => [...(learn ? hubLearn.keys(id).hints : []), ["e", "change the text in focus"], ["t", "try it"], ["j k", "steps"], ["space", "lift a step"], ["⌥↑ ⌥↓", "move it"], ["esc", "back"]], {
      ...(learn ? learn.map : {}),
      e: () => { const at = document.activeElement, box = at && at.closest && at.closest(".ro-step, .ro-head, .ro-cares, .ro-end, .ro-gate"); const t = (box || R.root).querySelector("[data-edit]"); if (t) { t.focus(); caretEnd(t); } },
      j: () => step(1), k: () => step(-1), Escape: up,
      t: () => { const b = R.root.querySelector("[data-key=ro-try]:not([disabled])"); if (b) b.click(); },
    });
  };
  const caretEnd = (el) => { const r = document.createRange(); r.selectNodeContents(el); r.collapse(false); const s = getSelection(); s.removeAllRanges(); s.addRange(r); };

  // ── loading, and staying up to date without moving what you read ──
  const load = async (first) => {
    const id = where().id;
    if (!id) {
      if (first || !R.list || Date.now() - R.listAt > 15000) await loadList();
      return;
    }
    if (id === "new") { edOf("new"); if (!R.inv) loadInv(); return; }
    if (!R.inv || Date.now() - R.invAt > 60000) loadInv();
    if (first || !R.detail[id]) await loadRole(id);
  };
  const slowly = (key) => { const timer = setTimeout(() => { R.slow = key; if (live()) draw(); }, 4000); return () => { clearTimeout(timer); if (R.slow === key) R.slow = 0; }; };
  const loadList = async () => {
    const done = slowly("list");
    try { R.list = await get("/api/roles"); R.listErr = ""; R.listOff = ""; R.listAt = Date.now(); }
    catch (error) { if (R.list) R.listOff = error.message; else R.listErr = error.message; }
    done();
    if (live() && !where().id) settle(draw);
    if (R.list) R.list.roles.filter((r) => r.broken && !R.detail[r.id]).forEach((r) => get(`/api/roles/${encodeURIComponent(r.id)}`).then((d) => { R.detail[r.id] = d; if (live() && !where().id) settle(draw); }, () => {}));
  };
  const loadRole = async (id) => {
    const done = slowly(`role:${id}`);
    try {
      const d = await get(`/api/roles/${encodeURIComponent(id)}`);
      took(id, d);
      R.detailErr[id] = ""; R.detailOff[id] = "";
    } catch (error) {
      if (R.detail[id]) R.detailOff[id] = error.message; else R.detailErr[id] = error.status === 404 ? "gone" : error.message;
    }
    done();
    if (live() && where().id === id) { settle(draw); drawTop(); }
  };
  // A role's detail as the server has it now. With no edits waiting, the page follows it; with edits, a newer version
  // is said in the bar and nothing you typed is touched.
  const took = (id, d) => {
    const before = R.detail[id];
    R.detail[id] = d;
    const e = R.ed[id];
    if (!e || !d.role) { if (d.role) edOf(id); return; }
    if (e.base.version === d.version && before && before.outside === d.outside) return;
    if (!count(id)) { e.base = { ...editable(d.role), version: d.version }; e.draft = editable(d.role); e.stale = null; return; }
    if (d.version !== e.base.version && !e.stale) e.stale = { version: d.version, from: e.base.version, text: `${d.role.name} changed since you opened it: it is at version ${d.version} now, and your changes were made on version ${e.base.version}.` };
  };
  const loadInv = async () => {
    try { R.inv = (await get("/api/roles/skills")).skills; R.invErr = ""; R.invAt = Date.now(); }
    catch (error) { R.invErr = error.message; }
    if (live() && where().id) settle(draw);
  };
  const inv = (name) => (R.inv || []).find((s) => s.name === name) || null;
  // Something you are in the middle of: a field, an open step, a lifted one, a sheet. A poll waits until it is over.
  const busy = () => {
    const at = document.activeElement;
    return !!(R.lift || document.querySelector("dialog[open]") || (at && R.root && R.root.contains(at) && at.matches("[data-edit], input, textarea, select")));
  };
  // Redraw, keeping the first thing in view where it was.
  const settle = (fn) => {
    const top = view.getBoundingClientRect().top;
    const anchor = R.root ? [...R.root.querySelectorAll("[data-key]")].find((el) => el.getBoundingClientRect().bottom > top + 1) : null;
    const key = anchor && anchor.dataset.key, was = anchor ? anchor.getBoundingClientRect().top : 0;
    fn();
    if (!key || !R.root) return;
    const now = R.root.querySelector(`[data-key="${CSS.escape(key)}"]`);
    if (now) view.scrollTop += now.getBoundingClientRect().top - was;
  };
  const poll = async () => {
    if (!live()) { hide(); return; }
    if (document.visibilityState !== "visible" || !feature("orchestrator")) return;
    const id = where().id;
    if (!id) {
      const before = JSON.stringify(R.list), off = R.listOff;
      try { R.list = await get("/api/roles"); R.listOff = ""; R.listAt = Date.now(); } catch (error) { if (R.list) R.listOff = error.message; }
      if ((JSON.stringify(R.list) !== before || off !== R.listOff) && live() && !where().id && !busy()) settle(draw);
      return;
    }
    if (id === "new") return;
    const before = JSON.stringify(R.detail[id] || null), off = R.detailOff[id] || "";
    try { const d = await get(`/api/roles/${encodeURIComponent(id)}`); took(id, d); R.detailOff[id] = ""; } catch (error) { if (R.detail[id]) R.detailOff[id] = error.message; }
    if (JSON.stringify(R.detail[id] || null) === before && off === (R.detailOff[id] || "")) return;
    if (!live() || where().id !== id) return;
    if (busy()) syncBar(id); else settle(draw);
  };

  // ── drawing ──
  // A draw never lands between a press and its release: what was pressed must still be there when the press ends (a
  // field's change fires as the pointer goes down on a button).
  const draw = () => {
    if (!live()) return;
    if (R.pressing) { R.heldDraw = true; return; }
    const w = where();
    // fill keeps focus on controls only; the head (focus after leaving a text, after Use them) is kept here.
    const at = document.activeElement, keep = at && R.root.contains(at) && at.dataset && (at.dataset.key === "ro-head" || at.matches("[data-edit]")) ? at.dataset.key : null;
    const kept = at && at.closest && at.closest(".lp-box");  // ui/learn.js's sheet is kept and put back by the draw: so is its focus
    fill(R.root, ...(w.id ? rolePage(w.id) : listPage()));
    if (kept && at.isConnected && document.activeElement !== at) at.focus({ preventScroll: true });
    // fill keeps focus on controls only: the head and a text changed in place get theirs back here.
    if (keep && document.activeElement !== R.root.querySelector(`[data-key="${CSS.escape(keep)}"]`)) { const el = R.root.querySelector(`[data-key="${CSS.escape(keep)}"]`); if (el) { el.focus({ preventScroll: true }); if (el.matches("[data-edit]")) caretEnd(el); } }
    // A focus asked for before the page could draw it (n, Make it) lands once it is there.
    if (R.focusAfter && R.focusAfter.at === (w.id || "")) { const el = R.root.querySelector(`[data-key="${CSS.escape(R.focusAfter.key)}"]`); if (el) { const key = R.focusAfter.key; R.focusAfter = null; requestAnimationFrame(() => { const now = R.root && R.root.querySelector(`[data-key="${CSS.escape(key)}"]`); if (!now) return; now.focus(); if (now.matches("[data-edit]")) caretEnd(now); }); } }  // looked up again: a draw may have replaced it
    if (!w.id && R.cameFrom) markCame();
    else if (!w.id && typeof markNav === "function") markNav();  // a redraw keeps the marked row marked
    if (w.id && R.ed[w.id]) { syncBar(w.id); syncRoom(w.id); }
  };
  const markCame = () => {
    const row = R.root.querySelector(`[data-nav="role-${CSS.escape(R.cameFrom)}"]`);
    if (!row) return;
    R.cameFrom = null;
    navKey = row.dataset.nav;
    if (typeof markNav === "function") markNav();
    row.focus({ preventScroll: true });
    row.scrollIntoView({ block: "nearest" });
  };
  const skeleton = (words) => h("div", { "aria-busy": "true" }, h("span", { class: "skel", style: "--w:64%" }), h("span", { class: "skel", style: "--w:52%" }), h("span", { class: "skel", style: "--w:58%" }), h("span", { class: "sr-only", role: "status", textContent: words }),
    R.slow ? h("p", { class: "or-note", textContent: "Still loading: the hub is slow to answer." }) : null);
  const failLine = (text, act, label, calm) => h("div", { class: `fail-line${calm ? " calm" : ""}`, role: calm ? "status" : "alert" }, h("span", {}, text), act ? h("button", { type: "button", class: "btn", textContent: label, onclick: once("…", act) }) : null);
  const stepsLine = (gates, label) => h("span", { class: "or-steps", role: "img", "aria-label": label }, gates.flatMap((g) => [h("i"), g === "wait" ? h("b", { class: "w" }) : null]));
  const stepsWords = (n, waits) => `${plural(n, "step")}, ${waits ? `waits for you ${times(waits)}` : "never waits for you"}`;

  // The list: each role with its mark, when it is used, its steps and its version, then the agent files Claude Code has.
  const listPage = () => {
    const L = R.list;
    const head = [
      h("div", { class: "ro-top" }, h("h2", { class: "set-title", textContent: "Roles" }), h("a", { class: "btn", href: "#/settings/roles/new", "data-key": "ro-new", textContent: "New role" })),
      // "The four here are drafts" only while it is true: every role listed is a starter still marked Draft.
      h("p", { class: "set-lead", textContent: `A role is a way of working: its steps, where it waits for you, and the skills it brings. An orchestrator picks from these.${L && L.roles.length && L.roles.every((r) => r.starter && r.draft) ? ` The ${L.roles.length === 4 ? "four" : plural(L.roles.length, "role").replace(/ roles?$/, "")} here are drafts. Change them until they work the way you do.` : ""}` }),
    ];
    const undo = R.undo ? h("div", { class: "set-undo", role: "status" }, h("span", { textContent: R.undo.said }), h("button", { type: "button", class: "btn", "data-key": "ro-undo", textContent: "Undo", onclick: once("Bringing it back…", async () => {
      const a = await post(`/api/roles/${encodeURIComponent(R.undo.id)}/restore`);
      const id = R.undo.id; R.undo = null; R.detail[id] = a; await loadList(); say(a.said); go(`#/settings/roles/${id}`);
    }) })) : null;
    if (!L && R.listErr) return [...head, failLine(`The roles couldn't be loaded: ${R.listErr}`, async () => { R.listErr = ""; draw(); await loadList(); }, "Try again")];
    if (!L) return [...head, skeleton("Loading the roles")];
    const fails = L.roles.filter((r) => r.broken);
    const fine = L.roles.filter((r) => !r.broken);
    const body = [];
    if (R.listOff) body.push(failLine(`The hub can't be reached. These are the roles as they were at ${clock(R.listAt)}; nothing is guessed since.`, async () => { await loadList(); }, "Try again", true));
    if (fails.length) body.push(h("div", { class: "ro-fails" }, fails.map((r) => {
      const d = R.detail[r.id], good = d && (d.history || []).find((v) => !v.broken && !v.in_use) || (d && (d.history || []).find((v) => !v.broken));
      return failLine(`${r.broken} The others are fine.`, good ? async () => { const a = await post(`/api/roles/${encodeURIComponent(r.id)}/back`, { version: good.version, base: d.version }); R.detail[r.id] = a; delete R.ed[r.id]; say(a.said); await loadList(); } : () => go(`#/settings/roles/${r.id}`), good ? `Go back to version ${good.version}` : "Open it");
    })));
    if (!L.roles.length) body.push(h("div", { class: "empty" }, h("b", { textContent: "No roles yet" }), "A role is a way of working an orchestrator can hand a part of the job to. Start from the four drafts and change them until they work the way you do.", h("br"),
      h("button", { type: "button", class: "btn primary", "data-key": "ro-starters", textContent: "Add the four starter roles", onclick: once("Adding…", async () => { const a = await post("/api/roles/starters"); R.list = a; R.listAt = Date.now(); say(a.said); draw(); }) }),
      h("a", { class: "btn", href: "#/settings/roles/new", "data-key": "ro-new-empty", textContent: "Write one from nothing" })));
    else if (fine.length) body.push(h("div", { class: "ro-list" }, fine.map(roleRow)));
    body.push(agentsSection(L.agents || []));
    return [...head, undo, ...body];
  };
  const clock = (ms) => new Date(ms).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const roleRow = (r) => {
    const missingN = new Set((r.missing || []).map((m) => m.skill)).size;
    const runs = typeof r.runs === "number" && r.runs > 0 ? r.runs : null;  // never "0 runs"
    const label = [`${r.name}${r.draft ? ", draft" : ""}${r.off ? ", turned off" : ""}.`, `${stepsWords(r.steps, r.waits)}.`, `Version ${r.version}.`,
      missingN ? `${plural(missingN, "skill")} missing.` : "", r.outside ? "Changed outside the hub." : "", runs !== null ? `Ran ${plural(runs, "time")} in the last 30 days.` : "", r.use_when].filter(Boolean).join(" ");
    return h("a", { class: "rv-row ro-item", href: `#/settings/roles/${encodeURIComponent(r.id)}`, "data-nav": `role-${r.id}`, "data-key": `role-${r.id}`, "aria-label": label },
      roleMark(r.mark, 30),
      h("span", { class: "ro-txt" },
        h("span", { class: "t" }, h("span", { dir: "auto", textContent: r.name }), r.draft ? tag("Draft") : null, r.off ? tag("Off") : null,
          missingN ? tag(`${plural(missingN, "skill")} missing`, "warn") : null, r.outside ? tag("Changed outside the hub", "warn") : null, window.hubLearn ? hubLearn.tagFor(r.id) : null),
        h("span", { class: "w", dir: "auto", textContent: r.use_when })),
      h("span", { class: "m", "aria-hidden": "true" }, stepsLine(r.gates || [], stepsWords(r.steps, r.waits)),
        h("span", {}, `${plural(r.steps, "step")} · version `, h("span", { class: "mono", textContent: r.version }), runs !== null ? [" · ", h("span", { class: "mono", textContent: runs }), runs === 1 ? " run" : " runs"] : null)));
  };
  const agentsSection = (agents) => h("section", { class: "rv-sec", "aria-labelledby": "ro-agents-h" },
    h("header", {}, h("h2", { id: "ro-agents-h", textContent: "Agents Claude Code already has" }), h("span", { class: "n", textContent: agents.length })),
    h("p", { class: "or-note" }, "Files in ", h("code", { textContent: ".claude/agents" }), ". An orchestrator can use them as they are. They have no steps here until you make one a role."),
    agents.length ? h("div", { class: "ro-list" }, agents.map((a) => {
      const place = a.from === "yours" ? "~/.claude/agents" : `${a.from}/.claude/agents`;
      return h("div", { class: "rv-row ro-item plain", "data-key": `agent-${a.file}` }, roleMark("plain", 30),
        h("span", { class: "ro-txt" }, h("span", { class: "t" }, h("button", { type: "button", class: "ro-read-btn mono", "aria-label": `Read the agent file ${a.name}`, onclick: () => readAgent(a), textContent: a.name })),
          h("span", { class: "w", dir: "auto", textContent: a.description || "No description in its file." })),
        h("span", { class: "m" }, h("span", { title: a.shown, textContent: place }), h("button", { type: "button", class: "rv-link", "aria-label": `Make ${a.name} a role`, textContent: "Make it a role", onclick: once("Making it…", () => makeRole(a)) })));
    })) : h("p", { class: "empty", textContent: "None on this Mac. Agent files are Markdown files in ~/.claude/agents or a project's .claude/agents." }));
  const makeRole = async (a) => {
    const answer = await post("/api/roles/copy", { path: a.file });
    R.detail[answer.id] = answer; delete R.ed[answer.id];
    edOf(answer.id).said = [answer.said, ...(answer.notes || [])].join(" ");
    say(answer.said);
    R.list = null;
    go(`#/settings/roles/${answer.id}`);
  };
  const readAgent = async (a) => {
    const back = document.activeElement;
    const pre = h("pre", { class: "txt", tabIndex: 0, "aria-label": "The file as it is", textContent: "Loading…" });
    const dialog = h("dialog", { class: "ro-sheet short", "aria-labelledby": "ro-agent-h" },
      h("div", { class: "ro-sheet-head" }, h("h2", { id: "ro-agent-h", class: "mono", textContent: a.name }), h("button", { type: "button", class: "icon", "aria-label": "Close", onclick: () => dialog.close() }, uiIcon("close"))),
      h("div", { class: "ro-sheet-body" }, h("p", { class: "or-note", style: "margin-bottom:12px", textContent: `${a.shown}. Claude Code reads it as it is; the hub never changes it.` }), pre),
      h("div", { class: "ro-sheet-foot" }, h("span", { class: "or-note", textContent: "Making it a role copies its text. The file stays as it is." }), h("button", { type: "button", class: "btn", textContent: "Close", onclick: () => dialog.close() }),
        h("button", { type: "button", class: "btn primary", textContent: "Make it a role", onclick: once("Making it…", async () => { await makeRole(a); dialog.close(); }) })));
    dialog.addEventListener("close", () => { if (back && back.isConnected) back.focus(); });
    sheet(dialog);
    dialog.querySelector(".ro-sheet-head .icon").focus();
    try { pre.textContent = (await get(`/api/roles/agents/read?path=${encodeURIComponent(a.file)}`)).text; } catch (error) { pre.textContent = error.message; }
  };

  // ── one role's page ──
  const rolePage = (id) => {
    if (id === "new") return newPage();
    const d = R.detail[id];
    if (!d && R.detailErr[id] === "gone") return [h("div", { class: "empty" }, h("b", { textContent: "There's no role called that." }), "It may have been deleted, or the address is wrong.", h("br"), h("a", { class: "btn", href: "#/settings/roles", textContent: "All roles" }))];
    if (!d && R.detailErr[id]) return [failLine(`The role couldn't be loaded: ${R.detailErr[id]}`, async () => { R.detailErr[id] = ""; draw(); await loadRole(id); }, "Try again")];
    if (!d) return [h("div", { class: "ro-head", "aria-busy": "true" }, h("span", { class: "skel", style: "width:40px;height:40px;margin:0" }), h("span", { class: "skel", style: "--w:40%;height:20px;margin:0" })), skeleton("Loading the role")];
    if (!d.role) return [failLine(`${nameOf(id) || id} couldn't be read: ${d.broken}. Its last good version is in its history.`), historySection(id, d)];
    const e = edOf(id), r = e.draft;
    const learn = window.hubLearn;  // a dream's proposal at the top, and "How it is doing" (ui/learn.js)
    return [learn ? learn.sheet(id) : null, head(id, d, e), warnings(id, d, e), summary(r), jump(id, d, e),
      h("div", { class: "ro-two" }, h("div", { style: "min-width:0" }, cares(id), line(id)), facts(id, d, e)),
      skillsSection(id), receivesSection(id), learn ? learn.doing(id) : null, historySection(id, d), bar(id)];
  };
  const head = (id, d, e) => {
    const r = e.draft, saved_ = d.role;
    const more = h("button", { type: "button", class: "icon", "data-key": "ro-more", "aria-label": "More: duplicate, turn off, delete", "aria-haspopup": "menu", onclick: (ev) => popover(ev.currentTarget, [
      { name: "Duplicate", icon: "copy", say: "A copy, as a draft", run: guard(() => duplicate(id)) },
      { name: r.off ? "Turn on" : "Turn off", icon: "stop", say: r.off ? "An orchestrator can pick it again" : "An orchestrator can't pick it. It is kept", run: () => { r.off = !r.off; changed(id); } },
      d.starter ? { name: "Reset to the starter", icon: "move", say: "As it came with the hub, as a new version", run: guard(() => reset(id)) } : null,
      { name: "Delete", icon: "close", say: "Kept with its history: Undo brings it back", run: guard(() => remove(id)) },
    ].filter(Boolean)) }, uiIcon("dots"));
    return h("div", { class: "ro-head", "data-key": "ro-head", tabIndex: -1, role: "group", "aria-label": r.name || id }, roleMark(r.mark || id, 40),
      h("h2", { class: "set-title" }, ed(id, "name", "The role's name", "Name it"), r.draft ? tag("Draft") : null, h("span", { class: "ver", textContent: `Version ${d.version}` })),
      h("div", { class: "acts" }, h("button", { type: "button", class: "btn ro-try", "data-key": "ro-try", disabled: !!saved_.off || !!d.unusable, title: saved_.off ? "Turned off: turn it on to try it." : d.unusable ? `It can't run: ${d.unusable}` : undefined,
        onclick: () => tryIt(id) }, "Try it", h("kbd", { textContent: "t" })), more),
      h("p", { class: "ro-when" }, h("b", { textContent: "Use when" }), ed(id, "use_when", "When an orchestrator should use this role", "Say when an orchestrator should use it")),
      saved_.off ? h("p", { class: "ro-off", role: "status" }, h("span", {}, h("b", { textContent: "Off:" }), " an orchestrator can't pick it."), r.off ? h("button", { type: "button", class: "rv-link", "data-key": "ro-turn-on", textContent: "Turn on", onclick: () => { r.off = false; changed(id); } }) : h("span", { textContent: "On again when you press Use them." })) : null);
  };
  const warnings = (id, d, e) => {
    const out = [];
    if (d.outside) out.push(failLine(d.outside, null), h("div", { class: "fail-line", style: "box-shadow:none;padding-top:0;margin-top:-8px" },
      !(d.outside_can ? d.outside_can.keep : !/can't be used|its file is gone|none of its versions/.test(d.outside)) ? null : h("button", { type: "button", class: "btn", "data-key": "ro-keep", textContent: "Keep it as a new version", onclick: once("Keeping…", async () => { const a = await post(`/api/roles/${encodeURIComponent(id)}/keep`); afterWrite(id, a); }) }),
      (d.outside_can ? typeof d.outside_can.back === "number" : d.history && d.history[0]) ? h("button", { type: "button", class: "btn", "data-key": "ro-back-out", textContent: `Go back to version ${d.outside_can ? d.outside_can.back : d.version}`, onclick: once("Going back…", async () => { const to = d.outside_can ? d.outside_can.back : d.version; const a = await post(`/api/roles/${encodeURIComponent(id)}/back`, { version: to, base: d.version }); afterWrite(id, a); }) }) : null));
    // A role no session can run (hub_roles._usable): said once, unless the change made outside already says it.
    if (d.unusable && !(d.outside || "").includes(d.unusable)) out.push(h("div", { class: "or-warn", "data-key": "ro-unusable", role: "alert" }, icon("warn"), h("span", {}, `No session can start as this role. ${d.unusable}`)));
    if (R.detailOff[id]) out.push(failLine(`The hub can't be reached. This is the role as it was when it last answered; your changes are kept on this device.`, async () => { await loadRole(id); }, "Try again", true));
    const missing = missingOf(id);
    missing.forEach((m) => out.push(h("div", { class: "or-warn", "data-key": `warn-${m.skill}` }, icon("warn"), h("span", {}, missingWords(id, m), " The role would start without it and say nothing. ", h("a", { class: "rv-link ro-warn-act", href: `#/settings/roles/${id}/skills`, textContent: "Choose another, or take it out" })))));
    Object.entries(d.projects || {}).forEach(([p, own]) => {
      const n = own.differences.length, shown = (project(p) || {}).display || p;
      // A project's own version the hub left out (changed outside, can't be read, breaks a rule): why, and what runs.
      const wrong = own.problem || own.outside;
      if (wrong) out.push(h("div", { class: "or-warn", "data-key": `own-problem-${p}` }, icon("warn"), h("span", {}, `${wrong} Sessions in ${shown} start with the role as it is everywhere. `,
        h("a", { class: "rv-link ro-warn-act", href: `#/settings/roles/${id}/history`, textContent: `Go back to one of ${shown}'s versions` }))));
      if (!n) return;
      out.push(h("div", { class: "fail-line calm", id: `ro-own-${p}`, "data-key": `own-${p}` }, h("span", {}, `In ${shown} this role differs in ${n === 1 ? "one place" : `${n} places`}. Everywhere else it is as shown here.`),
        h("button", { type: "button", class: "btn", textContent: `Use this one in ${shown} too`, onclick: once("…", async () => { const a = await post(`/api/roles/${encodeURIComponent(id)}/project/clear`, { project: p }); afterWrite(id, a); }) })));
      out.push(h("div", { class: "dr-diff" }, own.differences.flatMap((x) => [
        h("div", { class: "dr-row del" }, h("span", { class: "dr-sign", "aria-label": "Everywhere", textContent: "−" }), h("span", { class: "dr-words", textContent: `${x.label}: ${partWords(x.was, x.part)}` })),
        h("div", { class: "dr-row add" }, h("span", { class: "dr-sign", "aria-label": `In ${shown}`, textContent: "+" }), h("span", { class: "dr-words", textContent: `${x.label}: ${partWords(x.now, x.part)}` }))])));
    });
    if (e.left && count(id)) out.push(h("p", { class: "or-note", role: "status", textContent: `You left ${plural(e.left.n, "change")} here on ${dayOf(e.left.at)}. They aren't in use until you press Use them.` }));
    return out.length ? h("div", { class: "ro-warns" }, out) : null;
  };
  // An empty model or effort is the session's default, so it reads "Default", never "nothing".
  const partWords = (v, part) => (part === "model" || part === "effort") && !v ? "Default" : part === "model" && typeof v === "string" ? (MODELS.find((m) => m.id === v) || {}).name || v : v === null || v === undefined ? "nothing" : typeof v === "string" ? v || "nothing" : typeof v === "boolean" ? (v ? "yes" : "no") : Array.isArray(v) ? (v.join(", ") || "none")
    : v.name ? `${v.name}: ${v.do}` : v.always ? `always ${v.always.join(", ") || "none"}; may use ${v.may.join(", ") || "none"}` : JSON.stringify(v);
  const missingOf = (id) => {
    if (!R.inv) return (R.detail[id] && R.detail[id].missing) || [];
    const r = R.ed[id].draft, out = [];
    const add = (skill, how) => { if (!inv(skill) && !out.some((m) => m.skill === skill && m.how === how)) out.push({ skill, how }); };
    r.skills.always.forEach((s) => add(s, "always")); r.skills.may.forEach((s) => add(s, "may")); r.steps.forEach((s) => { if (s.skill) add(s.skill, "step"); });
    return out;
  };
  const missingWords = (id, m) => {
    const r = R.ed[id].draft;
    if (m.how === "step") { const at = r.steps.findIndex((s) => s.skill === m.skill); return [`Step ${at + 1} names the skill `, h("code", { textContent: m.skill }), ", which isn't installed on this Mac."]; }
    return [`It ${m.how === "always" ? "reads" : "may use"} the skill `, h("code", { textContent: m.skill }), ", which isn't installed on this Mac."];
  };
  // The sentence that leads the page, made from the role, so it is always true.
  const summary = (r) => {
    const n = r.steps.length, waits = r.steps.filter((s) => s.gate === "wait"), checks = r.steps.filter((s) => s.gate === "check"), skilled = r.steps.filter((s) => s.skill).length;
    const named = (list) => andList(list.map((s) => q(s.name || "a step without a name")));
    let text = `${NUM[n] || n} ${n === 1 ? "step" : "steps"}. `;
    if (!waits.length) text += "It never stops to ask: it reports at the end.";
    else if (waits.length === 1 && waits[0].wait_if) text += `It waits for you after ${named(waits)} only if ${waits[0].wait_if.replace(/\.$/, "")}.`;
    else text += `It waits for you ${times(waits.length)}, after ${named(waits)}.`;
    if (checks.length) text += ` It checks a list after ${named(checks)}.`;
    if (skilled) text += ` ${NUM[skilled] || skilled} ${skilled === 1 ? "step brings its" : "steps bring their"} own skill.`;
    return h("p", { class: "ro-sum", "data-key": "ro-sum", textContent: text });
  };
  const skillNames = (r) => [...new Set([...r.skills.always, ...r.skills.may, ...r.steps.map((s) => s.skill).filter(Boolean)])];
  const jump = (id, d, e) => h("nav", { class: "ro-jump", "aria-label": "On this page" },
    h("a", { class: "rv-link", href: `#/settings/roles/${id}/skills`, "data-key": "jump-skills" }, "Skills", h("span", { class: "mono", textContent: skillNames(e.draft).length })),
    h("a", { class: "rv-link", href: `#/settings/roles/${id}/receives`, "data-key": "jump-receives", textContent: "What it receives" }),
    window.hubLearn ? hubLearn.jumpLink(id) : null,  // ui/learn.js
    h("a", { class: "rv-link", href: `#/settings/roles/${id}/history`, "data-key": "jump-history" }, "History", h("span", { class: "mono", textContent: (d.history || []).length })));
  // Five lines until asked for more (decision 89); focus in the text shows all of it.
  const cares = (id) => {
    const open = !!R.caresOpen[id];
    const box = h("div", { class: `ro-cares-t${open ? "" : " clamp"}`, onfocusin: () => { if (!R.caresOpen[id]) { R.caresOpen[id] = true; box.classList.remove("clamp"); more.textContent = "Show less"; more.setAttribute("aria-expanded", "true"); } } },
      ed(id, "instructions", "What it cares about", "What it cares about, and what good looks like", true));
    const more = h("button", { type: "button", class: "rv-link ro-cares-more", "data-key": "ro-cares-more", "aria-expanded": open ? "true" : "false", hidden: true, textContent: open ? "Show less" : "Show all",
      onclick: () => { R.caresOpen[id] = !R.caresOpen[id]; box.classList.toggle("clamp", !R.caresOpen[id]); more.textContent = R.caresOpen[id] ? "Show less" : "Show all"; more.setAttribute("aria-expanded", R.caresOpen[id] ? "true" : "false"); } });
    requestAnimationFrame(() => { if (!more.isConnected) return; const clamped = box.classList.contains("clamp"); box.classList.remove("clamp"); const tall = box.scrollHeight > lineHeight(box) * 5 + 2; box.classList.toggle("clamp", clamped); more.hidden = !tall; });
    return h("div", { class: "ro-cares", "data-key": "ro-cares" }, h("b", { textContent: "What it cares about" }), box, more);
  };
  const lineHeight = (el) => parseFloat(getComputedStyle(el).lineHeight) || 20;

  // The line of steps, read downward. A wait cuts it; a list it checks sits in it; carrying on draws nothing.
  const line = (id) => {
    const e = R.ed[id], r = e.draft, n = r.steps.length;
    const ol = h("ol", { class: "ro-line", "aria-label": `${theName(id)[0].toUpperCase()}${theName(id).slice(1)}'s steps, in order`, onkeydown: (ev) => lineKeys(id, ev) },
      r.steps.flatMap((s, i) => [stepLi(id, s, i, n), gateLi(id, s)]),
      h("li", { class: "ro-end", "data-key": "ro-end" }, h("span", { class: "ro-num", "aria-hidden": "true" }, uiIcon("check")),
        h("div", {}, h("p", { class: "ro-name", textContent: "Done means" }),
          h("ul", {}, r.done.map((x, i) => h("li", {}, ed(id, `done.${i}`, `Done means, line ${i + 1}`, "What proves it is done")))),
          h("button", { type: "button", class: "ro-add", "data-key": "ro-add-done", onclick: () => { r.done.push(""); changed(id); focusEd(`done.${r.done.length - 1}`); } }, uiIcon("plus"), "Add a line")), h("span")));
    return ol;
  };
  const focusEd = (path) => requestAnimationFrame(() => { const el = R.root && R.root.querySelector(`[data-edit="${CSS.escape(path)}"]`); if (el) { el.focus(); caretEnd(el); } });
  const stepLi = (id, s, i, n) => {
    const e = R.ed[id], open = e.open === s.id, isNew = !e.base.steps.some((x) => x.id === s.id);
    const sk = s.skill, have = sk && inv(sk);
    return h("li", { class: `ro-step${R.lift && R.lift.sid === s.id ? " lift" : ""}${isNew ? " new" : ""}`, "data-sid": s.id, "data-key": `step-${s.id}` },
      h("span", { class: "ro-num", "aria-hidden": "true", textContent: i + 1 }),
      h("div", {},
        h("p", { class: "ro-name" }, h("span", { class: "sr-only", textContent: `Step ${i + 1}: ` }), ed(id, `steps.${s.id}.name`, `Step ${i + 1}, its name`, "Name this step")),
        h("p", { class: "ro-do" }, ed(id, `steps.${s.id}.do`, `Step ${i + 1}, what to do`, "Say what to do at this step", true)),
        h("p", { class: "ro-makes" }, h("span", {}, h("b", { textContent: "Produces" }), ed(id, `steps.${s.id}.produces`, `Step ${i + 1}, what it produces`, "What it must produce")),
          sk ? h("a", { class: "ro-skill-at", href: `#/settings/roles/${id}/skills`, title: R.inv && !have ? "Not installed on this Mac" : "A skill opened at this step" }, h("span", { class: `tag mono${R.inv && !have ? " warn" : ""}`, textContent: `${R.inv && !have ? "missing: " : ""}${sk}` })) : null),
        open ? stepEdit(id, s, i, n) : null),
      h("button", { type: "button", class: "or-grip", "data-key": `grip-${s.id}`, "aria-expanded": open ? "true" : "false",
        "aria-label": `Step ${i + 1}, ${s.name || "without a name"}. Enter changes what happens after it, Space lifts it to move`,
        onclick: () => { if (R.dragged) return; e.open = open ? null : s.id; draw(); focusGrip(s.id, !open); },
        onpointerdown: (ev) => dragStart(id, s.id, ev) }, gripIcon()));
  };
  const gateLi = (id, s) => {
    if (s.gate === "wait") return h("li", { class: "ro-gate wait", "data-key": `gate-${s.id}` }, h("span", { class: "ro-cut", "aria-hidden": "true" }),
      h("div", {}, h("p", { class: "ro-gate-t", textContent: "Waits for you" }), h("p", { class: "ro-gate-d", textContent: s.wait_if ? `Only if ${s.wait_if.replace(/\.$/, "")}. Otherwise it carries on.` : `It stops here with what it produced. Your answer, in your own words, goes back to ${theName(id)}.` })), h("span"));
    if (s.gate === "check") return h("li", { class: "ro-gate check", "data-key": `gate-${s.id}` }, h("span", { class: "ro-cut", "aria-hidden": "true" }),
      h("div", {}, h("p", { class: "ro-gate-t", textContent: "Checks the list" }), h("p", { class: "ro-gate-d", textContent: "It can't finish the step until each one is done." }),
        (s.checklist || []).length ? h("ul", { class: "ro-checks" }, s.checklist.map((c) => h("li", { class: "tag", textContent: c }))) : h("p", { class: "ro-gate-d", style: "color:var(--trouble)", textContent: "The list is empty. Add what it checks in the step's edit." })), h("span"));
    return null;
  };
  const focusGrip = (sid, intoEdit) => requestAnimationFrame(() => {
    if (!R.root) return;
    const into = intoEdit && R.root.querySelector(`.ro-step[data-sid="${CSS.escape(sid)}"] .or-edit [role=radio][aria-checked=true]`);
    const g = into || R.root.querySelector(`[data-key="grip-${CSS.escape(sid)}"]`);
    if (g) g.focus({ preventScroll: !!into });
    // The panel opens in view: all of it if it fits, else its top with the control in focus, above the bar.
    const panel = into && into.closest(".or-edit");
    // Too tall to show whole (a phone): the choice in focus goes to the middle, clear of the bar and anything above.
    if (panel) (panel.offsetHeight + 160 < view.clientHeight ? panel : into).scrollIntoView({ block: panel.offsetHeight + 160 < view.clientHeight ? "nearest" : "center" });
  });
  // A step's own edit: what happens after it, the skill it opens, and moving, adding or taking out a step.
  const stepEdit = (id, s, i, n) => {
    const e = R.ed[id], r = e.draft, gid = `se-g-${s.id}`;
    const setGate = (g) => {
      s.gate = g;
      if (g !== "check") delete s.checklist; else if (!s.checklist) s.checklist = [];
      if (g !== "wait") delete s.wait_if;
      changed(id);
      requestAnimationFrame(() => { const f = R.root.querySelector(g === "check" ? `#se-l-${CSS.escape(s.id)}` : `[data-key="sg-${CSS.escape(s.id)}-${g}"]`); if (f) f.focus(); });
    };
    const owned = skillNames(r);
    return h("div", { class: "or-edit" },
      h("span", { class: "lbl", id: gid, textContent: "After this step" }),
      h("div", { class: "seg", role: "radiogroup", "aria-labelledby": gid }, [["go", "Carry on"], ["check", "Check the list"], ["wait", "Wait for me"]].map(([g, text]) =>
        h("button", { type: "button", role: "radio", class: s.gate === g ? "on" : "", "aria-checked": s.gate === g ? "true" : "false", tabIndex: s.gate === g ? 0 : -1, "data-key": `sg-${s.id}-${g}`, textContent: text,
          onclick: () => { if (s.gate !== g) setGate(g); }, onkeydown: radios }))),
      s.gate === "check" ? [h("label", { for: `se-l-${s.id}`, textContent: "The list it checks" }), h("textarea", { class: "inp", id: `se-l-${s.id}`, "data-key": `se-l-${s.id}`, rows: 4, placeholder: "One thing to check on each line",
        value: (s.checklist || []).join("\n"), oninput: (ev) => { s.checklist = ev.target.value.split("\n").map((x) => x.trim()).filter(Boolean); changed(id, false); }, onchange: () => changed(id) })] : null,
      s.gate === "wait" ? [h("label", { for: `se-w-${s.id}`, textContent: "Only if" }), h("input", { type: "text", class: "inp", id: `se-w-${s.id}`, "data-key": `se-w-${s.id}`, maxLength: 300, placeholder: "Leave empty to always wait",
        value: s.wait_if || "", oninput: (ev) => { const v = ev.target.value; if (v.trim()) s.wait_if = v; else delete s.wait_if; changed(id, false); }, onchange: () => changed(id) })] : null,
      h("label", { for: `se-s-${s.id}`, textContent: "Skill at this step" }),
      h("select", { class: "inp", id: `se-s-${s.id}`, "data-key": `se-s-${s.id}`, onchange: (ev) => { const v = ev.target.value; if (v) s.skill = v; else delete s.skill; changed(id); focusEl(`se-s-${s.id}`); } },
        h("option", { value: "", textContent: "None", selected: !s.skill }), owned.map((k) => h("option", { value: k, textContent: k, selected: s.skill === k }))),
      h("div", { class: "or-edit-acts" },
        h("button", { type: "button", class: "btn", "data-key": `se-up-${s.id}`, disabled: i === 0, textContent: "Move up", onclick: () => { moveStep(id, s.id, -1); focusEl(`se-up-${s.id}`, `grip-${s.id}`); } }),
        h("button", { type: "button", class: "btn", "data-key": `se-down-${s.id}`, disabled: i === n - 1, textContent: "Move down", onclick: () => { moveStep(id, s.id, 1); focusEl(`se-down-${s.id}`, `grip-${s.id}`); } }),
        h("button", { type: "button", class: "btn", "data-key": `se-add-${s.id}`, disabled: n >= 20, textContent: "Add a step below", onclick: () => {
          const fresh = { id: freshStepId(r), name: "", do: "", produces: "", gate: "go" };
          r.steps.splice(i + 1, 0, fresh); e.open = null; changed(id); focusEd(`steps.${fresh.id}.name`); say("A step was added. Name it, then say what it does.");
        } }),
        h("button", { type: "button", class: "btn", "data-key": `se-rm-${s.id}`, disabled: n <= 1, title: n <= 1 ? "A role needs at least one step." : undefined, textContent: "Remove step", onclick: () => {
          r.steps.splice(i, 1); e.open = null; changed(id);
          const next = r.steps[Math.min(i, r.steps.length - 1)]; focusGrip(next.id); say(`${q(s.name || "The step")} taken out. Not in use until you press Use them.`);
        } }),
        h("button", { type: "button", class: "btn primary", "data-key": `se-done-${s.id}`, textContent: "Done", onclick: () => { e.open = null; draw(); focusGrip(s.id); } })));
  };
  const focusEl = (key, fallback) => requestAnimationFrame(() => { const el = R.root && (R.root.querySelector(`[data-key="${CSS.escape(key)}"]:not([disabled])`) || (fallback && R.root.querySelector(`[data-key="${CSS.escape(fallback)}"]`))); if (el) el.focus(); });
  const radios = (ev) => {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(ev.key)) return;
    ev.preventDefault(); ev.stopPropagation();
    const group = [...ev.currentTarget.parentNode.querySelectorAll("[role=radio]")], at = group.indexOf(ev.currentTarget);
    const next = group[(at + (["ArrowRight", "ArrowDown"].includes(ev.key) ? 1 : group.length - 1)) % group.length];
    next.focus(); next.click();
  };
  const moveStep = (id, sid, by) => {
    const r = R.ed[id].draft, at = r.steps.findIndex((s) => s.id === sid), to = at + by;
    if (at < 0 || to < 0 || to >= r.steps.length) return false;
    const [s] = r.steps.splice(at, 1); r.steps.splice(to, 0, s);
    changed(id);
    say(`${s.name || "The step"} is now step ${to + 1} of ${r.steps.length}. Not in use until you press Use them.`);
    return true;
  };
  // Keys on a step's handle: Space lifts and drops, arrows move what is lifted, ⌥↑ ⌥↓ move without lifting, Esc puts back.
  const lineKeys = (id, ev) => {
    const t = ev.target;
    if (ev.key === "Escape") {
      ev.preventDefault();
      if (t.matches("[data-edit]")) { t.blur(); return; }
      const e = R.ed[id];
      if (R.lift) { const { sid, from } = R.lift, r = e.draft, at = r.steps.findIndex((s) => s.id === sid); R.lift = null; if (at !== from) { const [s] = r.steps.splice(at, 1); r.steps.splice(from, 0, s); changed(id); } else draw(); focusGrip(sid); say("Put back where it was."); return; }
      if (e.open) { const sid = e.open; e.open = null; draw(); focusGrip(sid); return; }
      go("#/settings/roles");
      return;
    }
    if (!t.classList.contains("or-grip")) return;
    const sid = t.closest(".ro-step").dataset.sid, r = R.ed[id].draft;
    if (ev.key === " ") {
      ev.preventDefault();
      if (R.lift) { R.lift = null; draw(); focusGrip(sid); say("Dropped."); }
      else { R.lift = { sid, from: r.steps.findIndex((s) => s.id === sid) }; draw(); focusGrip(sid); say("Lifted. Arrow keys move it, Space drops it, Escape puts it back."); }
      return;
    }
    if ((ev.key === "ArrowUp" || ev.key === "ArrowDown") && (R.lift || ev.altKey)) {
      ev.preventDefault();
      if (R.lift && R.lift.sid !== sid) return;
      moveStep(id, sid, ev.key === "ArrowUp" ? -1 : 1);
      focusGrip(sid);
    }
  };
  document.addEventListener("pointerdown", (ev) => { if (R.root && R.root.contains(ev.target)) R.pressing = true; }, true);
  const released = () => { if (!R.pressing) return; R.pressing = false; if (R.heldDraw) setTimeout(() => { if (R.heldDraw && !R.pressing) { R.heldDraw = false; draw(); } }); };
  document.addEventListener("pointerup", released, true);
  document.addEventListener("pointercancel", released, true);
  document.addEventListener("keyup", (ev) => { if (ev.key === " " && ev.target.classList && ev.target.classList.contains("or-grip") && ev.target.closest(".ro-line")) ev.preventDefault(); }, true);
  // Dragging a step by its handle, with the pointer. The step and what happens after it travel together; the order is
  // kept when the pointer lets go. A press that doesn't travel is a click, and opens the step's edit.
  const dragStart = (id, sid, ev) => {
    if (ev.button !== 0) return;
    const grip = ev.currentTarget, li = grip.closest(".ro-step"), ol = li.parentNode, y0 = ev.clientY;
    let moving = false;
    const pair = () => { const g = li.nextElementSibling; return g && g.classList.contains("ro-gate") ? [li, g] : [li]; };
    let lastY = y0, scroller = 0;
    const place = (y) => {
      const steps = [...ol.querySelectorAll(":scope > .ro-step")], at = steps.indexOf(li);
      const prev = steps[at - 1], next = steps[at + 1];
      if (prev && y < prev.getBoundingClientRect().top + prev.getBoundingClientRect().height / 2) { pair().forEach((x) => ol.insertBefore(x, prev)); }
      else if (next) {
        const r2 = next.getBoundingClientRect();
        if (y > r2.top + r2.height / 2) { const after = next.nextElementSibling && next.nextElementSibling.classList.contains("ro-gate") ? next.nextElementSibling : next; const mine = pair(); ol.insertBefore(mine[0], after.nextSibling); if (mine[1]) ol.insertBefore(mine[1], mine[0].nextSibling); }
      }
    };
    // Near the top or bottom of the page (48 px, above the bar when it shows), the page scrolls under the step.
    const edgeScroll = () => {
      const box = view.getBoundingClientRect(), bar = R.root.querySelector(".ro-bar:not([hidden])");
      const bottom = bar ? Math.min(box.bottom, bar.getBoundingClientRect().top) : box.bottom;
      const by = lastY < box.top + 48 ? -Math.ceil((box.top + 48 - lastY) / 4) : lastY > bottom - 48 ? Math.ceil((lastY - bottom + 48) / 4) : 0;
      if (by) { const was = view.scrollTop; view.scrollTop += by; if (view.scrollTop !== was) place(lastY); }
    };
    const move = (e2) => {
      if (!moving && Math.abs(e2.clientY - y0) < 6) return;
      if (!moving) { moving = true; R.dragged = true; li.classList.add("lift", "dragging"); grip.setPointerCapture(ev.pointerId); scroller = setInterval(edgeScroll, 16); }
      e2.preventDefault();
      lastY = e2.clientY;
      place(lastY);
    };
    const up = () => {
      window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", up);
      clearInterval(scroller);
      if (!moving) return;
      const order = [...ol.querySelectorAll(":scope > .ro-step")].map((x) => x.dataset.sid), r = R.ed[id].draft;
      const before = r.steps.map((s) => s.id).join();
      r.steps.sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
      setTimeout(() => { R.dragged = false; }, 0);
      if (r.steps.map((s) => s.id).join() !== before) { const at = order.indexOf(sid); changed(id); say(`${(r.steps[at] || {}).name || "The step"} is now step ${at + 1} of ${r.steps.length}. Not in use until you press Use them.`); }
      else draw();
      focusGrip(sid);
    };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up); window.addEventListener("pointercancel", up);
  };

  // The facts at the side, each with its one control.
  const facts = (id, d, e) => {
    const r = e.draft, models = MODELS.map((m) => [m.id, m.name]);
    if (r.model && !models.some(([m]) => m === r.model)) models.push([r.model, r.model]);
    const runs = typeof d.runs === "number" ? d.runs : null, own = Object.keys(d.projects || {});
    return h("dl", { class: "ro-facts", "data-key": "ro-facts" },
      h("div", {}, h("dt", {}, h("label", { for: "ro-model", textContent: "Model" })), h("dd", {}, h("select", { class: "inp", id: "ro-model", "data-key": "ro-model", onchange: (ev) => { r.model = ev.target.value; changed(id); focusEl("ro-model"); } },
        h("option", { value: "", textContent: "Default: the session's", selected: !r.model }), models.map(([v, t]) => h("option", { value: v, textContent: t, selected: r.model === v }))))),
      h("div", {}, h("dt", {}, h("label", { for: "ro-effort", textContent: "Effort" })), h("dd", {}, h("select", { class: "inp", id: "ro-effort", "data-key": "ro-effort", onchange: (ev) => { r.effort = ev.target.value; changed(id); focusEl("ro-effort"); } },
        EFFORT.map(([v, t]) => h("option", { value: v, textContent: t, selected: (r.effort || "") === v }))))),
      h("div", {}, h("dt", { id: "ro-tools-h", textContent: "Tools" }), h("dd", {}, r.tools.length ? h("span", { class: "mono", textContent: r.tools.join(", ") }) : "All tools",
        e.tools ? h("div", { class: "ro-tools" }, h("input", { type: "text", class: "inp", "data-key": "ro-tools-in", "aria-labelledby": "ro-tools-h", value: r.tools.join(", "), placeholder: "Read, Grep, Bash(git *)",
          oninput: (ev) => { r.tools = ev.target.value.split(/,(?![^()]*\))/).map((x) => x.trim()).filter(Boolean); changed(id, false); },
          onkeydown: (ev) => { if (ev.key === "Enter") { ev.preventDefault(); e.tools = false; changed(id); focusEl("ro-tools-change"); } } }),
          h("small", { textContent: "Names, with commas between. Empty means every tool. A role with no write tool can't change files, in any mode." }),
          h("button", { type: "button", class: "btn", "data-key": "ro-tools-done", textContent: "Done", onclick: () => { e.tools = false; changed(id); focusEl("ro-tools-change"); } }))
          : h("small", {}, h("button", { type: "button", class: "rv-link", "data-key": "ro-tools-change", textContent: "Change", onclick: () => { e.tools = true; draw(); focusEl("ro-tools-in"); } })))),
      h("div", {}, h("dt", { textContent: "Room" }), h("dd", { "data-room": "" })),
      h("div", {}, h("dt", { textContent: "Used" }), h("dd", {}, runs === null ? null : runs ? `Ran ${plural(runs, "time")} in the last 30 days` : "It hasn't run in the last 30 days",
        h("small", {}, own.length ? own.map((p, i) => [i ? ", " : "", h("a", { class: "rv-link", href: `#/settings/roles/${id}`, onclick: (ev) => { ev.preventDefault(); const t = R.root.querySelector(`#ro-own-${CSS.escape(p)}`); if (t) t.scrollIntoView({ block: "center" }); }, textContent: `${(project(p) || {}).display || p} has its own version` })]) : "The same in every project."))));
  };
  // Room: the role's own text against its limit. Skills are never added to it.
  const syncRoom = (id) => {
    const dd = R.root && R.root.querySelector("[data-room]");
    if (!dd || !R.ed[id]) return;
    const r = R.ed[id].draft, used = chars(ownText(r)), limit = r.limit || LIMIT, pct = Math.min(100, Math.round(used / limit * 100));
    const over = used > limit, near = used > limit * 0.9;
    fill(dd, h("span", { class: "mono", textContent: thousands(used) }), " of ", h("span", { class: "mono", textContent: thousands(limit) }), " characters",
      h("span", { class: `meter${over ? " full" : ""}`, style: `--v:${pct}%`, "aria-hidden": "true" }),
      h("small", { class: over ? "bad" : "", textContent: over ? `It is over its limit by ${thousands(used - limit)} characters: take something out before you use the changes.`
        : `Its instructions, steps and proof. Skills aren't counted here. ${near ? "It is nearly full: a change must also take something out." : "When it is full, a change must also take something out."}` }));
  };

  // ── skills ──
  const modeOf = (r, name) => r.skills.always.includes(name) ? "always" : r.skills.may.includes(name) ? "may" : "step";
  const setMode = (id, name, mode, stepIndex) => {
    const r = R.ed[id].draft;
    r.skills.always = r.skills.always.filter((x) => x !== name);
    r.skills.may = r.skills.may.filter((x) => x !== name);
    if (mode === "always" || mode === "may") { r.skills[mode].push(name); r.steps.forEach((s) => { if (s.skill === name) delete s.skill; }); }
    if (mode === "step") {
      const at = stepIndex !== undefined ? stepIndex : Math.max(0, r.steps.findIndex((s) => s.skill === name) >= 0 ? r.steps.findIndex((s) => s.skill === name) : r.steps.findIndex((s) => !s.skill));
      r.steps.forEach((s, i) => { if (s.skill === name && i !== at) delete s.skill; });
      r.steps[at].skill = name;
    }
  };
  const dropSkill = (id, name) => { const r = R.ed[id].draft; r.skills.always = r.skills.always.filter((x) => x !== name); r.skills.may = r.skills.may.filter((x) => x !== name); r.steps.forEach((s) => { if (s.skill === name) delete s.skill; }); };
  const skillsSection = (id) => {
    const e = R.ed[id], r = e.draft, names = skillNames(r), who = theName(id);
    const rows = names.map((name) => {
      const it = inv(name), missing = R.inv && !it, mode = modeOf(r, name), at = r.steps.map((s, i) => s.skill === name ? i : -1).filter((i) => i >= 0);
      const where_ = it ? (it.from === "yours" ? "Yours" : it.where) : "";
      const stepWord = at.length ? `At step ${at.map((i) => i + 1).join(" and ")}` : "At a step";
      const cost = missing
        ? [h("button", { type: "button", class: "rv-link", "data-key": `sk-other-${name}`, textContent: "Choose another skill", onclick: () => openPicker(id, { replace: name }) }), " · ",
          h("button", { type: "button", class: "rv-link", "data-key": `sk-out-${name}`, textContent: mode === "step" ? "Take it out of the step" : "Take it out", onclick: () => { dropSkill(id, name); changed(id); focusEl("ro-add-skill"); say(`${name} taken out. Not in use until you press Use them.`); } })]
        : mode === "always" ? `Read whole at every start: ${it ? it.about_words : "its words"}, in every session that uses this role, whether it needs them or not.`
        : mode === "may" ? "Only its one line is read at the start. The role opens the rest if it needs it."
        : [`Opened at step ${at[0] + 1}, ${q(r.steps[at[0]].name || "a step without a name")}. Nothing is read before that.`,
          h("select", { class: "inp", "aria-label": `Which step opens ${name}`, "data-key": `sk-step-${name}`, onchange: (ev) => { setMode(id, name, "step", Number(ev.target.value)); changed(id); focusEl(`sk-step-${name}`); } },
            r.steps.map((s, i) => h("option", { value: i, textContent: `${i + 1}. ${s.name || "A step without a name"}`, selected: i === at[0] })))];
      const how = missing ? (mode === "step" ? `Named by the step ${q((r.steps[at[0]] || {}).name || "")}, but not on this Mac.` : `${mode === "always" ? "Read at every start" : "Offered to it"}, but not on this Mac.`) + " The role would start without it and say nothing." : !it ? "" : (it.about || "Its file says nothing about what it is for.");  // no row text until the skills on this Mac are read
      return h("div", { class: `ro-skill${missing ? " missing" : ""}`, "data-key": `skill-${name}` },
        h("div", {}, h("p", { class: "nm" }, h("span", { textContent: name }), missing ? tag("Not installed", "warn") : it ? tag(where_) : null), h("p", { class: "ds", textContent: how })),
        missing ? null : h("div", { class: "seg", role: "radiogroup", "aria-label": `How ${who} gets ${name}` }, [["always", "Always"], ["may", "May use"], ["step", stepWord]].map(([m, t]) =>
          h("button", { type: "button", role: "radio", class: mode === m ? "on" : "", "aria-checked": mode === m ? "true" : "false", tabIndex: mode === m ? 0 : -1, "data-key": `sm-${name}-${m}`, textContent: t, onkeydown: radios,
            onclick: () => { if (mode === m) return; setMode(id, name, m); changed(id); focusEl(`sm-${name}-${m}`); } }))),
        missing ? null : h("button", { type: "button", class: "icon", "data-key": `sk-rm-${name}`, "aria-label": `Remove ${name} from ${who}`, title: `Remove ${name}`, onclick: () => { dropSkill(id, name); changed(id); focusEl("ro-add-skill"); say(`${name} taken out. Not in use until you press Use them.`); } }, uiIcon("close")),
        h("p", { class: "cost" }, cost));
    });
    const always = r.skills.always.filter((n) => inv(n)), total = always.reduce((a, n) => a + inv(n).words, 0);
    return h("section", { class: "rv-sec", id: "ro-skills", "aria-labelledby": "ro-skills-h", "data-key": "sec-skills" },
      h("header", {}, h("h2", { id: "ro-skills-h", textContent: "Skills" }), h("span", { class: "n", textContent: names.length })),
      h("p", { class: "or-note", textContent: "A skill is a set of instructions the role can bring. Always is read whole at every start. May use and At a step cost one line until they are needed." }),
      R.invErr && !R.inv ? failLine(`The skills on this Mac couldn't be read: ${R.invErr}`, async () => { await loadInv(); }, "Try again") : null,
      rows.length ? rows : h("p", { class: "empty", textContent: id === "new" ? "No skills. It works from its steps alone." : `No skills. ${theName(id)[0].toUpperCase()}${theName(id).slice(1)} works from its steps alone.` }),
      h("div", { class: "ro-total" }, h("span", {}, always.length ? ["Skills read at every start add ", h("b", { textContent: aboutWords(total) }), " to each one, beside the role's own text."] : "No skill is read at every start. Only the role's own text is."),
        h("button", { type: "button", class: "btn", "data-key": "ro-add-skill", textContent: "Add a skill", onclick: () => openPicker(id) })));
  };
  // The picker: every skill on this Mac, searchable, with its own text beside it.
  const openPicker = (id, opts = {}) => {
    const e = R.ed[id], r = e.draft, back = document.activeElement, who = theName(id);
    const P_ = { query: "", sel: "", mode: "may", step: 0, reading: false };
    const has = (n) => skillNames(r).includes(n);
    const title = opts.replace ? `Instead of ${opts.replace}` : `Add a skill to ${who}`;
    const input = h("input", { type: "text", "aria-label": "Find a skill", placeholder: "Find a skill by name or what it does", "data-key": "pick-find", autocomplete: "off", spellcheck: false, oninput: () => { P_.query = input.value; paintList(); },
      onkeydown: (ev) => { if (ev.key === "ArrowDown") { ev.preventDefault(); const f = list.querySelector("[aria-selected=true]") || list.querySelector(".ro-opt"); if (f) f.focus(); } if (ev.key === "Enter") { ev.preventDefault(); add(); } } });
    const list = h("div", { class: "ro-pick-list", role: "listbox", "aria-label": "Skills on this Mac", onkeydown: (ev) => {
      const opts_ = [...list.querySelectorAll(".ro-opt")], at = opts_.indexOf(document.activeElement);
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") { ev.preventDefault(); const n = opts_[Math.max(0, Math.min(opts_.length - 1, at + (ev.key === "ArrowDown" ? 1 : -1)))]; if (n) { pick(n.dataset.name, false); n.focus(); } }
      if (ev.key === "Enter") { ev.preventDefault(); add(); }
    } });
    const read = h("div", { class: "ro-read", "aria-live": "polite" });
    const pickBox = h("div", { class: "ro-pick" }, list, read);
    const addBtn = h("button", { type: "button", class: "btn primary", "data-key": "pick-add", onclick: () => add() });
    const note = h("span", { class: "or-note" });
    const dialog = h("dialog", { class: "ro-sheet", "aria-labelledby": "ro-pick-h" },
      h("div", { class: "ro-sheet-head" }, h("h2", { id: "ro-pick-h", textContent: title }), h("button", { type: "button", class: "icon", "data-key": "pick-close", "aria-label": "Close", onclick: () => dialog.close() }, uiIcon("close"))),
      h("div", { class: "ro-search" }, icon("search"), input), pickBox,
      h("div", { class: "ro-sheet-foot" }, note, h("button", { type: "button", class: "btn", textContent: "Cancel", onclick: () => dialog.close() }), addBtn));
    const shownList = () => (R.inv || []).filter((s) => { const t = P_.query.trim().toLowerCase(); return !t || s.name.toLowerCase().includes(t) || (s.about || "").toLowerCase().includes(t); });
    const groups = (rows) => {
      const out = [], put = (label, items) => { if (items.length) out.push([label, items]); };
      put("Yours", rows.filter((s) => s.from === "yours"));
      [...new Set(rows.filter((s) => s.from === "project").map((s) => s.where))].forEach((p) => put(`In ${(project(p) || {}).display || p}`, rows.filter((s) => s.from === "project" && s.where === p)));
      put("Plugins", rows.filter((s) => s.from === "plugin"));
      return out;
    };
    const paintList = () => {
      if (!R.inv) { fill(list, h("p", { class: "or-note", role: "status", textContent: R.invErr ? `The skills couldn't be read: ${R.invErr}` : "Loading the skills on this Mac…" })); paintRead(); return; }
      if (!R.inv.length) { fill(list, h("p", { class: "or-note", textContent: "No skills are installed. A skill is a folder with a SKILL.md." })); P_.sel = ""; paintRead(); return; }
      const rows = shownList();
      // Nothing shown, nothing chosen: Enter and Add can't add a skill the list doesn't show.
      if (!rows.length) { fill(list, h("p", { class: "or-note", role: "status", textContent: `Nothing matches ${q(P_.query.trim())}.` })); P_.sel = ""; paintRead(); return; }
      if (!rows.some((s) => s.name === P_.sel)) P_.sel = (rows.find((s) => !has(s.name)) || rows[0]).name;
      fill(list, groups(rows).map(([label, items]) => [h("h3", { textContent: label, "aria-hidden": "true" }), items.map((s) =>
        h("button", { type: "button", class: `ro-opt${has(s.name) ? " have" : ""}`, role: "option", "aria-selected": s.name === P_.sel ? "true" : "false", tabIndex: s.name === P_.sel ? 0 : -1, "data-name": s.name, "data-key": `opt-${s.name}`,
          "aria-label": `${s.name}${has(s.name) ? ", on this role" : ""}. ${s.about || ""}`, onclick: () => pick(s.name, true) }, h("b", { textContent: s.name }), h("small", { textContent: s.about || "" })))]));
      paintRead();
    };
    const pick = (name, open) => {
      P_.sel = name;
      list.querySelectorAll(".ro-opt").forEach((o) => { const on = o.dataset.name === name; o.setAttribute("aria-selected", on ? "true" : "false"); o.tabIndex = on ? 0 : -1; });
      if (open && phone.matches) { P_.reading = true; pickBox.classList.add("reading"); }
      paintRead();
      if (open && phone.matches) { const b = read.querySelector(".back"); if (b) b.focus(); }
    };
    const paintRead = () => {
      const s = (R.inv || []).find((x) => x.name === P_.sel);
      const owned = s && has(s.name);
      addBtn.textContent = s ? (opts.replace ? `Use ${s.name} instead` : `Add ${s.name}`) : "Add";
      addBtn.disabled = !s || owned;
      note.textContent = owned ? `${who[0].toUpperCase()}${who.slice(1)} already has this one.` : "It joins your other changes until you press Use them.";
      if (!s) { fill(read); return; }
      const t = R.texts[s.name];
      if (t === undefined) { R.texts[s.name] = null; get(`/api/roles/skills/read?name=${encodeURIComponent(s.name)}`).then((x) => { R.texts[s.name] = x.text; }, (err) => { R.texts[s.name] = { err: err.message }; }).then(() => { if (dialog.open && P_.sel === s.name) paintRead(); }); }
      const how = opts.replace ? modeOf(r, opts.replace) : P_.mode;
      fill(read,
        h("button", { type: "button", class: "rv-link back", textContent: "All skills", onclick: () => { P_.reading = false; pickBox.classList.remove("reading"); const o = list.querySelector("[aria-selected=true]"); if (o) o.focus(); } }),
        h("h3", { textContent: s.name }), h("p", { class: "from", textContent: `${s.from === "plugin" ? `From the plugin ${s.plugin}` : s.from === "yours" ? "Yours, in ~/.claude/skills" : `In ${(project(s.where) || {}).display || s.where}`} · ${s.about_words}` }),
        s.from === "project" ? h("p", { class: "or-note", "data-key": "pick-only", textContent: `Only ${(project(s.where) || {}).display || s.where} has it. In another project the role starts without it.` }) : null,
        opts.replace ? h("p", { class: "or-note", textContent: `It takes the place of ${opts.replace}, the same way: ${how === "always" ? "always" : how === "may" ? "may use" : "at its step"}.` }) : [
          h("p", { class: "set-sub", id: "ro-pick-how", textContent: `How ${who} gets it` }),
          h("div", { class: "seg", role: "radiogroup", "aria-labelledby": "ro-pick-how" }, [["may", "May use"], ["step", "At a step"], ["always", "Always"]].map(([m, text]) =>
            h("button", { type: "button", role: "radio", class: P_.mode === m ? "on" : "", "aria-checked": P_.mode === m ? "true" : "false", tabIndex: P_.mode === m ? 0 : -1, "data-key": `pm-${m}`, textContent: text, onkeydown: radios,
              onclick: () => { P_.mode = m; paintRead(); const b = read.querySelector(`[data-key="pm-${m}"]`); if (b) b.focus(); } }))),
          h("p", { class: "or-note" }, P_.mode === "always" ? [h("b", { textContent: "Always has a cost." }), ` Its ${s.about_words.replace(/^about /, "")} are read at every start of this role, in every session, whether they are needed or not.`]
            : P_.mode === "step" ? ["Opened when the role reaches the step you choose: ", h("select", { class: "inp", style: "width:auto;display:inline-block", "aria-label": "Which step", "data-key": "pm-step", onchange: (ev) => { P_.step = Number(ev.target.value); } },
              r.steps.map((st, i) => h("option", { value: i, textContent: `${i + 1}. ${st.name || "A step without a name"}`, selected: i === P_.step })))]
            : "Only its one line is read at the start. The role opens the rest if it needs it.")],
        R.texts[s.name] && R.texts[s.name].err ? h("p", { class: "or-note", role: "alert", textContent: "Its file couldn't be read." })
          : h("pre", { class: "txt", tabIndex: 0, "aria-label": "The skill's own text", textContent: typeof R.texts[s.name] === "string" ? R.texts[s.name] : "Loading…" }));
    };
    const add = () => {
      const s = shownList().find((x) => x.name === P_.sel);
      if (!s || has(s.name)) return;
      if (opts.replace) {
        const old = opts.replace;
        r.skills.always = r.skills.always.map((x) => x === old ? s.name : x); r.skills.may = r.skills.may.map((x) => x === old ? s.name : x);
        r.steps.forEach((st) => { if (st.skill === old) st.skill = s.name; });
        say(`${s.name} takes the place of ${old}. Not in use until you press Use them.`);
      } else { setMode(id, s.name, P_.mode, P_.mode === "step" ? P_.step : undefined); say(`${s.name} added. Not in use until you press Use them.`); }
      dialog.close();
      changed(id);
      focusEl(`skill-${s.name}`, "ro-add-skill");
      requestAnimationFrame(() => { const row = R.root && R.root.querySelector(`[data-key="skill-${CSS.escape(s.name)}"] [role=radio][aria-checked=true], [data-key="skill-${CSS.escape(s.name)}"] .icon`); if (row) row.focus(); });
    };
    dialog.addEventListener("close", () => { if (back && back.isConnected && !R.root.contains(document.activeElement)) back.focus(); });
    sheet(dialog);
    paintList();
    if (phone.matches) dialog.querySelector("[data-key=pick-close]").focus(); else input.focus();
    if (!R.inv) loadInv().then(() => { if (dialog.open) paintList(); });
  };

  // ── what it receives, in a project you pick ──
  const receivesSection = (id) => {
    const key = `${id}|${R.recvFor}`, got = R.recv[key], d = R.detail[id];
    if (got === undefined) { R.recv[key] = null; get(`/api/roles/${encodeURIComponent(id)}/receives${R.recvFor ? `?project=${encodeURIComponent(R.recvFor)}` : ""}`).then((x) => { R.recv[key] = x; }, (err) => { R.recv[key] = { err: err.message }; }).then(() => { if (live() && where().id === id) settle(draw); }); }
    const projects = S.projects.filter((p) => !p.hub);
    const parts = got && got.parts ? got.parts : null;
    // The API's sentence for the role says "gates"; the interface never does (spec 1.5).
    const plain = (text) => String(text || "").replace(/steps and gates/g, "steps and where it waits").replace(/\bgates?\b/g, "waits");
    const part = (p, i) => {
      const words = typeof p.words === "number" && p.words > 0 && (p.text || (p.items && p.items.length)) ? aboutWords(p.words) : p.key === "task" ? "varies" : p.key === "claude" ? "not shown" : "";
      const inner = p.key === "skills" ? (p.items.length ? p.items.map((it) => it.missing ? h("div", { class: "or-warn" }, icon("warn"), h("span", {}, h("code", { textContent: it.name }), ` ${it.about}`))
        : [h("h4", { textContent: `${it.name} · ${it.about_words}` }), h("pre", { class: "txt", tabIndex: 0, "aria-label": `The skill ${it.name}, whole`, textContent: it.text })]) : h("p", { textContent: p.about }))
        : p.key === "claude" ? h("p", { textContent: "Named, not shown: it is Claude Code's own, and the hub doesn't change it. Every session starts with it." })
        // The role's sentence is its summary's at a desk; on a phone the summary drops it, so the body says it there.
        : typeof p.text === "string" && p.text ? [p.about ? h("p", { class: p.key === "role" ? "ro-part-about" : undefined, textContent: plain(p.about) }) : null, h("pre", { class: "txt", tabIndex: 0, "aria-label": p.label, textContent: p.text })]
        : h("p", { textContent: p.about || "Nothing." });
      return h("details", { class: "ro-part", "data-key": `recv-${p.key}`, open: R.recvOpen[p.key] ? true : undefined, ontoggle: (ev) => { R.recvOpen[p.key] = ev.target.open; } },
        h("summary", {}, svg(UI.chev), h("b", { textContent: p.label }), h("span", { textContent: p.key === "role" ? plain(p.about) : p.key === "memory" ? (p.text ? "From the project's memory kit" : "") : p.key === "skills" ? (p.items.length ? `${plural(p.items.length, "skill")}, read whole` : "None read whole") : "" }), words ? h("time", { textContent: words }) : null),
        h("div", { class: "in" }, inner));
    };
    return h("section", { class: "rv-sec", id: "ro-receives", "aria-labelledby": "ro-recv-h", "data-key": "sec-receives", "aria-busy": got === null ? "true" : undefined },
      h("header", {}, h("h2", { id: "ro-recv-h", textContent: "What it receives" })),
      h("p", { class: "or-note", textContent: `Everything ${theName(id)} starts with. Nothing else is added.${count(id) ? " It is the version in use: your changes aren't in it until you press Use them." : ""}` }),
      h("div", { class: "ro-for" }, h("label", { for: "ro-recv-p", textContent: "In the project" }),
        h("select", { class: "inp", id: "ro-recv-p", "data-key": "ro-recv-p", onchange: (ev) => { R.recvFor = ev.target.value; draw(); focusEl("ro-recv-p"); } },
          h("option", { value: "", textContent: "None picked: the role alone", selected: !R.recvFor }), projects.map((p) => h("option", { value: p.name, textContent: p.display || p.name, selected: R.recvFor === p.name })))),
      got && got.err ? failLine(`What it receives couldn't be read: ${got.err}`, async () => { delete R.recv[key]; draw(); }, "Try again")
        : !parts ? h("div", { "aria-busy": "true" }, h("span", { class: "skel", style: "--w:70%" }), h("span", { class: "skel", style: "--w:50%" }), h("span", { class: "sr-only", textContent: R.recvFor ? "Running the project's start script" : "Loading" }))
        : parts.map(part));
  };

  // ── History: each version, what changed, and one press back ──
  const historySection = (id, d) => {
    const rows = d.history || [];
    return h("section", { class: "rv-sec", id: "ro-history", "aria-labelledby": "ro-hist-h", "data-key": "sec-history" },
      h("header", {}, h("h2", { id: "ro-hist-h", textContent: "History" }), h("span", { class: "n", textContent: rows.length })),
      h("p", { class: "or-note", textContent: "Going back makes a new version, so nothing is lost. Sessions already running keep the version they started with." }),
      rows.map((v) => verRow(id, v, () => goBack(id, v.version))),
      Object.entries(d.projects || {}).filter(([, own]) => (own.history || []).length).map(([p, own]) => {
        const shown = (project(p) || {}).display || p;
        return h("div", { class: "ro-own-hist", "data-key": `own-hist-${p}` }, h("h3", { class: "set-sub", textContent: `${shown}'s own version` }),
          own.history.map((v) => verRow(`${id}@${p}`, { ...v, changes: v.parts || [], why: v.why || (v.cleared ? "Cleared: the role as it is everywhere" : "") },
            async () => { const a = await post(`/api/roles/${encodeURIComponent(id)}/project/back`, { project: p, version: v.version, base: own.version }); afterWrite(id, a); }, `own-${p}-`)));
      }));
  };
  // One version in History: what changed, where from, and Go back; one the hub didn't write says so.
  const verRow = (id, v, back, pre = "") => {
        if (v.broken) return h("div", { class: "ro-ver", "data-key": `${pre}ver-${v.version}` }, h("span", { class: "v", textContent: `v${v.version}` }), h("div", {}, h("p", { class: "what", textContent: "This version can't be read" }), h("p", { class: "from", textContent: v.broken })), v.outside ? tag("Changed outside the hub", "warn") : h("span"));
        const changes = v.changes || [], open = R.verOpen === `${id}:${v.version}`, what = v.why || (changes.length ? changes.slice(0, 2).join("; ") : "No change");
        return h("div", { class: `ro-ver${v.outside ? " outside" : ""}`, "data-key": `${pre}ver-${v.version}` }, h("span", { class: "v", textContent: `v${v.version}` }),
          h("div", {}, h("p", { class: "what", dir: "auto", textContent: what }),
            h("p", { class: "from" }, v.outside ? tag("Changed outside the hub", "warn") : null, `${v.outside ? "" : v.from}${v.changed ? `${v.outside ? "" : " · "}${dayOf(v.changed)}` : ""}`, changes.length ? h("button", { type: "button", class: "rv-link", "aria-expanded": open ? "true" : "false", "data-key": `${pre}ver-what-${v.version}`, textContent: open ? "Hide what changed" : `What changed (${changes.length})`,
              onclick: () => { R.verOpen = open ? null : `${id}:${v.version}`; draw(); focusEl(`${pre}ver-what-${v.version}`); } }) : null)),
          v.in_use ? tag("In use") : h("button", { type: "button", class: "btn", "data-key": `${pre}ver-back-${v.version}`, "aria-label": `Go back to version ${v.version}`, textContent: "Go back to this", onclick: once("Going back…", back) }),
          open ? h("ul", {}, changes.map((c) => h("li", { textContent: c }))) : null);
  };
  const goBack = async (id, n) => {
    const e = R.ed[id];
    if (e && count(id) && !await confirmStep({ title: `Go back to version ${n}?`, body: `Your ${plural(count(id), "change")} not in use yet are put back first. Going back makes a new version, so nothing else is lost.`, yes: "Go back", no: "Keep my changes" })) return;
    const a = await post(`/api/roles/${encodeURIComponent(id)}/back`, { version: n, base: R.detail[id].version });
    afterWrite(id, a);
  };
  // A write the server made one version of: the page shows it, this device forgets its copy, and the bar says so.
  const afterWrite = (id, a) => {
    R.detail[id] = a;
    localStorage.removeItem(store(id));
    delete R.ed[id];
    const e = edOf(id);
    e.said = [a.said, ...(a.notes || [])].filter(Boolean).join(" ");
    R.list = null;
    Object.keys(R.recv).forEach((k) => { if (k.startsWith(`${id}|`)) delete R.recv[k]; });
    say(a.said || "");
    if (live() && where().id === id) {
      const lost = !document.activeElement || document.activeElement === document.body || !document.activeElement.isConnected || (R.root.querySelector(".ro-bar") || R.root).contains(document.activeElement);
      draw(); drawTop();
      // After Use them focus is on the role, never lost to the page; the page stays where it was read.
      if (lost) requestAnimationFrame(() => { const head = R.root && R.root.querySelector("[data-key=ro-head]"); if (head) head.focus({ preventScroll: true }); });
    }
  };
  const duplicate = async (id) => {
    const a = await post(`/api/roles/${encodeURIComponent(id)}/duplicate`, {});
    R.detail[a.id] = a; delete R.ed[a.id]; edOf(a.id).said = a.said; R.list = null; say(a.said);
    go(`#/settings/roles/${a.id}`);
  };
  const reset = async (id) => {
    const n = count(id);
    if (!await confirmStep({ title: `Reset ${nameOf(id)} to the starter?`, body: `It becomes the role as it came with the hub, as a new version. Every earlier version stays in History.${n ? ` Your ${plural(n, "change")} not in use yet are put back.` : ""}`, yes: "Reset it", no: "Keep it" })) return;
    const a = await post(`/api/roles/${encodeURIComponent(id)}/reset`, { base: R.detail[id].version });
    afterWrite(id, a);
  };
  const remove = async (id) => {
    const name = nameOf(id) || id;
    const a = await post(`/api/roles/${encodeURIComponent(id)}/delete`, {});
    localStorage.removeItem(store(id)); delete R.ed[id]; delete R.detail[id];
    R.undo = { id, said: a.said || `${name} is deleted.` };
    if (R.list) R.list = { ...R.list, roles: R.list.roles.filter((r) => r.id !== id) };
    say(a.said);
    go("#/settings/roles");
    loadList();
  };

  // ── Try it: one small task, as a session that is this role (POST /api/sessions with role, hub_orch.begin_role) ──
  // The spec's try runs in a scratch folder with the run's trail live in the sheet; what exists today is a normal
  // session in a project, working with you as the role. The sheet says so, and names any skill the role would start
  // without there, before it starts.
  const tryIt = async (id) => {
    const d = R.detail[id], back = document.activeElement, who = theName(id);
    if (!d || !d.role) return;
    const projects = S.projects.filter((p) => !p.hub);
    const T = { project: R.recvFor || (projects[0] || {}).name || "", skills: bag() };
    const pick = h("select", { class: "inp", id: "ro-try-p", "data-key": "try-project", onchange: () => { T.project = pick.value; paintMissing(); } },
      projects.map((p) => h("option", { value: p.name, textContent: p.display || p.name, selected: p.name === T.project })));
    const task = h("textarea", { class: "inp", id: "ro-try-t", "data-key": "try-task", rows: 4, placeholder: "One small task, as you would give it to a person",
      onkeydown: (ev) => { if (ev.key === "Enter" && (ev.metaKey || ev.ctrlKey)) { ev.preventDefault(); start.click(); } } });
    const missingBox = h("div", { class: "ro-warns", "aria-live": "polite" });
    const tree = h("input", { type: "checkbox", "data-key": "try-tree", checked: !!pref("default_worktree", false) });
    const said = h("p", { class: "ro-bar-say bad", role: "alert", hidden: true });
    const start = h("button", { type: "button", class: "btn primary", "data-key": "try-start", textContent: "Start it", disabled: !projects.length, onclick: once("Starting…", async () => {
      if (!task.value.trim()) { said.hidden = false; said.textContent = "Give it a task first."; task.focus(); return; }
      try {
        const a = await api("/api/sessions", { project: T.project, tasks: [task.value.trim()], isolate: tree.checked, kind: "claude", role: id });
        dialog.close();
        say(`${nameOf(id)} is starting in ${(project(T.project) || {}).display || T.project}.`);
        go(`#/s/${a.ids[0]}`);
      } catch (error) { said.hidden = false; said.textContent = error.known ? error.message : NO_ANSWER; start.focus(); }
    }) });
    const used = [...new Set([...d.role.skills.always, ...d.role.skills.may, ...d.role.steps.map((s) => s.skill).filter(Boolean)])];
    const paintMissing = async () => {
      const at = T.project;
      if (!at || !used.length) { fill(missingBox); return; }
      if (!T.skills[at]) { try { T.skills[at] = new Set((await get(`/api/roles/skills?project=${encodeURIComponent(at)}`)).skills.map((x) => x.name)); } catch { T.skills[at] = null; } }
      if (T.project !== at || !dialog.open) return;
      const have = T.skills[at], shown = (project(at) || {}).display || at;
      fill(missingBox, have ? used.filter((n) => !have.has(n)).map((n) => h("div", { class: "or-warn", "data-key": `try-missing-${n}` }, icon("warn"), h("span", {}, "It names the skill ", h("code", { textContent: n }), `, which ${shown} doesn't have. It would start without it.`)))
        : h("p", { class: "or-note", textContent: "The skills there couldn't be checked." }));
    };
    const dialog = h("dialog", { class: "ro-sheet short", "aria-labelledby": "ro-try-h" },
      h("div", { class: "ro-sheet-head" }, h("h2", { id: "ro-try-h", textContent: `Try ${who}` }), h("button", { type: "button", class: "icon", "data-key": "try-close", "aria-label": "Close", onclick: () => dialog.close() }, uiIcon("close"))),
      h("div", { class: "ro-sheet-body ro-try-body" },
        h("p", { class: "or-note", textContent: `Give it one small task. It starts as a session of its own in the project you pick, working with you as ${who}: where a step waits for you, it stops and asks you there. It works in the project's own folder, as any session does.` }),
        count(id) ? h("p", { class: "or-note", textContent: `It runs as version ${d.version}. Your changes that aren't in use yet aren't in it.` }) : null,
        projects.length ? [h("label", { for: "ro-try-p", class: "lbl", textContent: "In the project" }), pick, missingBox] : h("p", { class: "or-note", textContent: "There's no project to try it in yet." }),
        h("label", { for: "ro-try-t", class: "lbl", textContent: "The task" }), task,
        // New session's worktree, by its rule (app.js wantsTree: not the hub, one task, the default_worktree setting)
        projects.length ? h("label", { class: "check ro-try-tree" }, tree, h("span", {}, h("b", { textContent: "In a worktree of its own" }), h("span", { class: "or-note", textContent: " The project's folder isn't touched." }))) : null,
        said),
      h("div", { class: "ro-sheet-foot" }, h("span", { class: "or-note", textContent: "The session opens when it starts." }), h("button", { type: "button", class: "btn", textContent: "Cancel", onclick: () => dialog.close() }), start));
    dialog.addEventListener("close", () => { if (back && back.isConnected && document.activeElement === document.body) back.focus(); });
    sheet(dialog);
    (phone.matches ? dialog.querySelector("[data-key=try-close]") : task).focus();
    paintMissing();
  };

  // ── the bar: what you changed, and Use them ──
  const bar = (id) => h("div", { class: "ro-bar", id: "ro-bar", role: "region", "aria-label": "Changes not in use yet", hidden: true, "data-bar": id });
  const syncBar = (id) => {
    const el = R.root && R.root.querySelector(`[data-bar="${CSS.escape(id)}"]`);
    const e = R.ed[id];
    if (!el || !e) return;
    const n = count(id), isNew = id === "new";
    const sig = JSON.stringify([n, !!e.stale, e.err && e.err.text, e.said, isNew, e.undoDraft ? 1 : 0, !!e.noting]);
    if (el.dataset.sig === sig) return;
    el.dataset.sig = sig;
    paintBar(id, el, e, n, isNew);
    // It comes in once, when it first shows, and never again while it stays (a redraw makes a new node: no replay).
    const up = !el.hidden;
    if (up && !e.barUp) { el.classList.add("enter"); el.addEventListener("animationend", () => el.classList.remove("enter"), { once: true }); }
    e.barUp = up;
  };
  const paintBar = (id, el, e, n, isNew) => {
    el.classList.remove("said");
    el.classList.toggle("new", isNew);
    el.classList.toggle("noting", !!e.noting);
    if (e.stale) {
      el.hidden = false;
      fill(el, h("span", { class: "ro-bar-say bad", role: "alert", textContent: `${e.stale.text} Your changes are kept here.` }),
        h("button", { type: "button", class: "btn primary", "data-key": "ro-rebase", textContent: `Keep my changes on version ${e.stale.version}`, onclick: once("…", () => rebase(id)) }),
        h("button", { type: "button", class: "btn", "data-key": "ro-drop-mine", textContent: "Discard mine", onclick: once("…", () => rebase(id, true)) }));
      return;
    }
    if (!n && e.said) {
      el.hidden = false; el.classList.add("said");
      fill(el, h("span", { role: "status", textContent: e.said }), h("button", { type: "button", class: "icon", "aria-label": "Dismiss", onclick: () => { e.said = null; syncBar(id); } }, uiIcon("close")));
      return;
    }
    if (!n && e.undoDraft) {
      el.hidden = false; el.classList.add("said");
      fill(el, h("span", { role: "status", textContent: "Your changes were discarded." }), h("button", { type: "button", class: "btn", "data-key": "ro-undo-discard", textContent: "Undo", onclick: () => { e.draft = e.undoDraft; e.undoDraft = null; changed(id); } }));
      return;
    }
    if (!n && !isNew) { el.hidden = true; fill(el); return; }
    el.hidden = false;
    fill(el, h("b", { textContent: isNew ? "A new role, not made yet" : `${plural(n, "change")}, not in use yet` }),
      isNew ? null : h("button", { type: "button", class: "rv-link ro-note-link", "data-key": "ro-note", "aria-expanded": e.noting ? "true" : "false", textContent: "Add a note",
        onclick: () => { e.noting = !e.noting; syncBar(id); if (e.noting) focusEl("ro-why"); } }),
      isNew ? null : h("input", { class: "inp", type: "text", "data-key": "ro-why", "aria-label": "What changed, in a few words", placeholder: "What changed, in a few words", maxLength: 200, value: e.why, oninput: (ev) => { e.why = ev.target.value; } ,
        onkeydown: (ev) => { if (ev.key === "Enter") { ev.preventDefault(); el.querySelector("[data-key=ro-use]").click(); } } }),
      h("button", { type: "button", class: "btn", "data-key": "ro-discard", textContent: "Discard", onclick: () => discard(id) }),
      h("button", { type: "button", class: "btn primary", "data-key": "ro-use", textContent: isNew ? "Make it" : "Use them", onclick: once(isNew ? "Making it…" : "Using them…", () => isNew ? make() : useThem(id)) }),
      e.err ? h("span", { class: "ro-bar-say bad", role: "alert", textContent: e.err.text }) : null);
  };
  const discard = (id) => {
    const e = R.ed[id];
    if (id === "new") { delete R.ed.new; go("#/settings/roles"); return; }
    e.undoDraft = e.draft; e.draft = copy(editable(e.base)); e.open = null; e.noting = false; e.why = ""; e.tools = false; e.err = null; e.left = null; R.lift = null;
    localStorage.removeItem(store(id));
    draw(); say("Your changes were discarded.");
    focusEl("ro-undo-discard");
    clearTimeout(e.undoTimer); e.undoTimer = setTimeout(() => { e.undoDraft = null; syncBar(id); }, 8000);
  };
  const useThem = async (id) => {
    const e = R.ed[id];
    try {
      const a = await call("PUT", `/api/roles/${encodeURIComponent(id)}`, { base: e.base.version, role: { ...editable(e.draft), id: undefined }, why: e.why.trim() });
      afterWrite(id, a);
      focusEl("ro-head");
    } catch (error) { refused(id, error); }
  };
  // A refusal says what to do: a newer version (stale), a change made outside (outside), or a part that isn't right.
  const refused = (id, error) => {
    const e = R.ed[id];
    if (error.reason === "stale") { e.stale = { version: error.version, from: e.base.version, text: error.message.replace(/ Open it again to see what changed\.$/, "") }; syncBar(id); focusEl("ro-rebase"); return; }
    if (error.reason === "outside") { e.err = { text: error.message }; syncBar(id); loadRole(id).then(() => focusEl("ro-keep", "ro-use")); return; }
    e.err = { text: error.offline ? "The hub didn't answer. Your changes are kept on this device: press Use them again when it is back." : error.message };
    syncBar(id);
    const r = e.draft, s = error.step ? r.steps[error.step - 1] : null;
    const path = s ? (/what to do/.test(error.message) ? `steps.${s.id}.do` : /produces/.test(error.message) ? `steps.${s.id}.produces` : `steps.${s.id}.name`)
      : { name: "name", use_when: "use_when", instructions: "instructions", done: "done.0" }[error.field];
    if (s && /list|condition|waits/.test(error.message)) { e.open = s.id; draw(); focusGrip(s.id, true); return; }
    if (path) focusEd(path); else focusEl("ro-use");
  };
  // Your changes over the version the server has now: each part you changed is yours, the rest is theirs.
  const rebase = async (id, dropMine) => {
    const e = R.ed[id];
    const d = await get(`/api/roles/${encodeURIComponent(id)}`);
    R.detail[id] = d;
    const now = { ...editable(d.role), version: d.version };
    if (dropMine) { e.base = now; e.draft = editable(d.role); }
    else { const merged = editable(d.role); EDITABLE.forEach((k) => { if (k in e.draft && !same(e.draft[k], e.base[k])) merged[k] = copy(e.draft[k]); }); e.base = now; e.draft = merged; }
    e.stale = null; e.left = null; e.err = null;
    e.said = dropMine ? `You see version ${d.version} now.` : null;
    keep(id);
    draw();
    if (!dropMine) { say(`Your changes sit on version ${d.version} now. Look them over, then use them.`); focusEl("ro-use"); }
  };

  // ── a new role: the same page, made when you press Make it ──
  const newPage = () => {
    const e = edOf("new");
    if (!R.inv) loadInv();
    return [
      h("div", { class: "ro-head", "data-key": "ro-head" }, roleMark(slug(e.draft.name) || "role", 40),
        h("h2", { class: "set-title" }, ed("new", "name", "The role's name", "Name it"), tag("Draft")), h("span"),
        h("p", { class: "ro-when" }, h("b", { textContent: "Use when" }), ed("new", "use_when", "When an orchestrator should use this role", "Say when an orchestrator should use it"))),
      h("p", { class: "ro-sum", textContent: "Name it, say when it is used, and write its steps: what each does and what it must produce. It is made when you press Make it, as a draft." }),
      h("div", { class: "ro-two" }, h("div", { style: "min-width:0" }, cares("new"), line("new")), h("dl", { class: "ro-facts" }, h("div", {}, h("dt", { textContent: "Room" }), h("dd", { "data-room": "" })))),
      skillsSection("new"), bar("new")];
  };
  const make = async () => {
    const e = R.ed.new, r = e.draft;
    const id = slug(r.name);
    if (!id || id.length < 2) { e.err = { text: "Give it a name first." }; syncBar("new"); focusEd("name"); return; }
    // Everything a role must have, said at once before anything is sent (hub_roles.check asks for one at a time).
    const blankOf = (v) => !String(v || "").trim(), gaps = [];
    if (blankOf(r.use_when)) gaps.push(["use_when", "“Use when”"]);
    r.steps.forEach((st, i) => {
      const parts = [["name", "name"], ["do", "what to do"], ["produces", "what it produces"]].filter(([k]) => blankOf(st[k]));
      if (parts.length) gaps.push([`steps.${st.id}.${parts[0][0]}`, `step ${i + 1}'s ${parts.map(([, w]) => w).join(", ").replace(/, ([^,]*)$/, " and $1")}`]);
    });
    if (!r.done.some((x) => !blankOf(x))) gaps.push(["done.0", "what done means"]);
    if (gaps.length) {
      const words = gaps.map(([, w]) => w);
      e.err = { text: `Still to fill in: ${words.length > 1 ? `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}` : words[0]}.` };
      syncBar("new"); focusEd(gaps[0][0]); return;
    }
    try {
      const a = await post("/api/roles", { role: { ...editable(r), id, mark: id } });
      delete R.ed.new;
      R.detail[a.id] = a;
      edOf(a.id).said = [a.said, ...(a.notes || [])].join(" ");
      R.list = null;
      say(a.said);
      R.focusAfter = { key: "ro-head", at: a.id };  // on the role made, not on the page it was made from
      location.replace(`#/settings/roles/${a.id}`);
    } catch (error) { refused("new", error); }
  };

  // Go to and the key sheet, while the feature is on.
  const keyGroup = () => ["Roles", [["g r", "Roles, in Settings"], ["n", "On the list: a new role"], ["e", "On a role: change the text in focus"], ["j k", "On a role: the next or previous step"], ["space", "On a step's handle: lift it, then drop it"], ["↑ ↓", "Move the lifted step"], ["⌥↑ ⌥↓", "Move a step without lifting it"], ["esc", "Put a lifted step back"]]];

  // ui/learn.js: draw again when its proposals change (never under a press or typed text); read a role again after a yes.
  const redraw = () => { if (live() && !busy()) settle(draw); };
  const reload = async (id) => { R.list = null; if (!live()) return; if (where().id === id) { await loadRole(id); if (live() && where().id === id && !busy()) settle(draw); } else if (!where().id) { await loadList(); } };
  window.hubRoles = { show, hide, keyGroup, ownText, differences, redraw, reload };
})();
