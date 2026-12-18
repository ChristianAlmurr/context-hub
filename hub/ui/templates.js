"use strict";
// Templates (Settings › Features › Templates): Brief's third tab #/brief/templates (g t) with the list, a waiting
// proposal as a sheet and the Find patterns side; a template's own page #/brief/templates/<id>; a template picked into
// Brief (#/brief?t=<id>: the request with each blank a field, nothing starts by itself); the one quiet line in Brief
// when what is typed matches a template; one row on Home for a waiting proposal (it opens the Templates page); Go to's
// entries; New session's "From a template". Everything reads /api/templates (hub_templates.py). Every word in a template,
// a proposal or a quote is the person's own or the model's: set as text only. While the switch is off, or before the
// settings have answered, nothing here asks for anything (hubKit.client). app.js and brief.js reach this file through
// window.hubTemplates (the list is at the end); each hook there is one line.
(() => {
  const K = window.hubKit;
  const hk = K.h;
  const plural = K.plural;
  const api = K.client("templates");
  const on = () => K.featureOn("templates") === true;
  const P_ = (s) => encodeURIComponent(s);
  const NUM = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
  const word = (n) => (n >= 0 && n < NUM.length ? NUM[n] : String(n));
  const times = (n) => (n === 1 ? "once" : n === 2 ? "twice" : `${word(n)} times`);
  const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
  const lowerLead = (s) => (s && !/^[A-Z]{2}/.test(s) ? s[0].toLowerCase() + s.slice(1) : s);
  const BLANK = /\{([^{}\n]{1,40})\}/g;

  // PUT and DELETE, with the same guard as hubKit.client: nothing is sent while the switch is off or not yet known.
  const send = async (method, path, body) => {
    if (!on()) throw Object.assign(new Error("Switched off."), { known: true, off: true });
    const r = await fetch(path, { method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) })
      .catch(() => { throw Object.assign(new Error("The hub didn't answer. Check the connection and try again."), { known: true }); });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(typeof data.error === "string" && data.error ? data.error : "The hub didn't answer. Check the connection and try again."), { known: true, status: r.status });
    return data;
  };

  // ── Marks ──
  const GLYPH = {
    orchestrator: "2,0 2,1 0,2 1,2 2,2 3,2 4,2 2,3 2,4",
    designer: "0,0 1,0 2,0 3,0 4,0 0,2 1,2 3,2 4,2 0,3 1,3 3,3 4,3 0,4 1,4 3,4 4,4",
    coder: "1,1 3,1 0,2 4,2 1,3 3,3 2,0 2,4",
    researcher: "1,0 2,0 0,1 3,1 0,2 3,2 1,3 2,3 3,3 4,4",
    reviewer: "4,0 4,1 3,2 0,2 2,3 1,3 1,4",
  };
  const ROLE_NAME = { orchestrator: "Orchestrator", designer: "Designer", coder: "Coder", researcher: "Researcher", reviewer: "Reviewer" };
  const roleName = (id) => K.own(ROLE_NAME, id) || cap(String(id || "").replace(/-/g, " "));
  const roleMark = (id) => {
    const glyph = K.own(GLYPH, id), cells = glyph ? glyph.split(" ").map((c) => c.split(",").map(Number)) : glyphCells(String(id || "role"));
    const ns = "http://www.w3.org/2000/svg", s = document.createElementNS(ns, "svg");
    s.setAttribute("viewBox", "0 0 5 5"); s.setAttribute("fill", "currentColor"); s.setAttribute("shape-rendering", "crispEdges"); s.setAttribute("aria-hidden", "true");
    cells.forEach(([x, y]) => { const r = document.createElementNS(ns, "rect"); [["x", x], ["y", y], ["width", 1], ["height", 1]].forEach(([k, v]) => r.setAttribute(k, v)); s.append(r); });
    const el = hk("span", { class: "mark role tp-rmark", title: roleName(id), "aria-hidden": "true" });
    el.append(s);
    return el;
  };
  const projectOf = (name) => (name && typeof project === "function" && project(name)) || null;
  const projMark = (name, size = 15) => { const p = projectOf(name); return p ? mark(p, size) : hk("span", { class: "tp-nomark", "aria-hidden": "true" }); };
  const display = (name) => (projectOf(name) || {}).display || String(name || "");
  const andList = (names) => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  const dayWords = (at) => (at ? (typeof dayOf === "function" ? dayOf(at) : new Date(at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })) : "");
  const isoDay = (iso) => { const d = new Date(`${iso}T12:00:00`); return isNaN(d) ? String(iso || "") : d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }); };

  // ── The request, with its blanks: as text and chips, or as fields inside the sentence ──
  const pieces = (request) => {
    const out = [];
    let at = 0;
    String(request || "").replace(BLANK, (all, name, i) => { if (!name.trim()) return all; if (i > at) out.push({ text: request.slice(at, i) }); out.push({ blank: name.trim() }); at = i + all.length; return all; });
    if (at < String(request || "").length) out.push({ text: request.slice(at) });
    return out;
  };
  const reqView = (request) => hk("p", { class: "tp-req", dir: "auto" }, pieces(request).map((p) => (p.blank !== undefined ? hk("span", { class: "tp-blank" }, p.blank) : p.text)));

  // ── Data: one list for every place ──
  const F = { data: null, err: "", status: 0, at: 0, busy: false };
  const load = async (then) => {
    if (!api.on() || F.busy) return;
    F.busy = true;
    try { F.data = await api.get("/api/templates"); F.err = ""; F.status = 200; } catch (e) { if (!e.off) { F.err = e.message; F.status = e.status || 0; } }
    F.busy = false; F.at = Date.now();
    if (then) then();
  };
  const freshen = () => {
    if (!api.on() || F.busy || (F.at && Date.now() - F.at < 20000)) return;
    const before = JSON.stringify(F.data && F.data.proposals);
    load(() => { if (JSON.stringify(F.data && F.data.proposals) !== before && typeof page !== "undefined" && page.update && route().tab !== "templates") page.update(); });
  };
  window.addEventListener("hub:settings", () => { if (K.featureOn("templates") === false) { F.data = null; F.at = 0; } });

  // ── The tabs: Brief's three, drawn here the same way for this page ──
  const tabs = (current) => {
    const ids = [["write", "br-t-write", "#/brief", "Write a brief"], ["playbook", "br-t-book", "#/brief/playbook", "Playbook"], ["templates", "br-t-tpl", "#/brief/templates", "Templates"]];
    const waiting = F.data && F.data.proposals ? F.data.proposals.length : 0;
    const row = hk("div", { class: "br-tabs", role: "tablist", "aria-label": "Brief" });
    const move = (by) => { const i = ids.findIndex((x) => x[0] === current); const next = ids[(i + by + ids.length) % ids.length]; go(next[2]); requestAnimationFrame(() => { const el = document.getElementById(next[1]); if (el) el.focus(); }); };
    ids.forEach(([id, at, href, text]) => row.append(hk("button", { type: "button", role: "tab", id: at, "aria-selected": current === id ? "true" : "false", tabIndex: current === id ? 0 : -1, "aria-label": id === "write" ? text : null,
      onclick: () => go(href), onkeydown: (e) => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); move(e.key === "ArrowRight" ? 1 : -1); } } },
      id === "write" && matchMedia("(max-width: 359px)").matches ? "Write" : text,
      id === "templates" && waiting ? hk("span", { class: "tp-count", "aria-label": `, ${plural(waiting, "proposal")} waiting` }, String(waiting)) : null)));
    showCurrent(row);
    return row;
  };
  // The strip scrolls so the current tab is in view, on every draw (at 320 px "Templates" would be cut).
  const showCurrent = (row) => requestAnimationFrame(() => {
    const cur = row.querySelector("[aria-selected=true]");
    if (!row.isConnected || !cur) return;
    const a = row.getBoundingClientRect(), b = cur.getBoundingClientRect();
    if (b.right > a.right) row.scrollLeft += b.right - a.right + 8;
    else if (b.left < a.left) row.scrollLeft -= a.left - b.left + 8;
  });
  // For brief.js: its tab row gets this third tab while the switch is on.
  const tabFor = (selected) => (!on() ? null : (() => { const waiting = F.data && F.data.proposals ? F.data.proposals.length : 0; freshen();
    return hk("button", { type: "button", role: "tab", id: "br-t-tpl", "aria-selected": selected ? "true" : "false", tabIndex: selected ? 0 : -1, onclick: () => go("#/brief/templates"),
      onkeydown: (e) => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); go(e.key === "ArrowLeft" ? "#/brief/playbook" : "#/brief"); requestAnimationFrame(() => { const el = document.getElementById(e.key === "ArrowLeft" ? "br-t-book" : "br-t-write"); if (el) el.focus(); }); } } },
      "Templates", waiting ? hk("span", { class: "tp-count", "aria-label": `, ${plural(waiting, "proposal")} waiting` }, String(waiting)) : null); })());

  // ══ #/brief/templates ══
  const listPage = () => {
    const mine = page;
    const here = () => page === mine;
    const root = hk("div", { class: "rv-page tp-page" });
    const line = hk("h2", { class: "rv-line", id: "tp-line" }, "Templates");
    const lead = hk("p", { class: "br-lead" }, "A request you make often, kept with its blanks. Picking one opens it in Brief. Nothing starts by itself.");
    const said = hk("div", { class: "tp-said" });
    const sheetBox = hk("div", { class: "tp-sheetbox" });
    const listBox = hk("section", { class: "rv-sec tp-yours", "aria-labelledby": "tp-yours-h" });
    const notesBox = hk("section", { class: "rv-sec tp-notes", "aria-labelledby": "tp-notes-h" });
    const side = hk("aside", { class: "tp-find", "aria-labelledby": "tp-find-h" });
    root.append(line, lead, hk("div", { class: "rv-two tp-two" }, hk("div", { class: "tp-main" }, said, sheetBox, listBox, notesBox), side));
    view.append(root);
    const st = { editing: null, filter: "", job: null, saidKind: "", saidText: "", saidUndo: null, saidOpen: null, noneSaid: false, findErr: "", ticking: false };
    let timer = 0;

    const top = () => setTop([tail("Brief"), tabs("templates")], [], true);
    top();

    // ── the proposal sheet (4.2) ──
    const proposal = () => (F.data && F.data.proposals && F.data.proposals[0]) || null;
    const answer = async (kind, p, edits) => {
      if (window.hubAccess && hubAccess.keyBlocked(sheetBox)) return;
      try {
        if (kind === "yes") {
          const t = await api.post(`/api/templates/proposals/${P_(p.id)}/yes`, edits ? { edits } : {});
          Object.assign(st, { editing: null, saidKind: "yes", saidText: `Kept as “${t.name}”.`, saidOpen: `#/brief/templates/${t.id}`, saidUndo: p.id });
        } else {
          await api.post(`/api/templates/proposals/${P_(p.id)}/no`, {});
          Object.assign(st, { editing: null, saidKind: "no", saidText: "Not kept. After two noes to the same pattern it stays away.", saidOpen: null, saidUndo: null });
        }
      } catch (e) { explain(e); return; }
      await load();
      if (!here()) return;
      paint(true);
      requestAnimationFrame(() => { const el = said.querySelector("a, button") || said.querySelector(".or-said"); if (el) el.focus(); });
    };
    const undoYes = async (pid) => {
      try { await api.post(`/api/templates/proposals/${P_(pid)}/undo`, {}); } catch (e) { explain(e); return; }
      Object.assign(st, { saidKind: "", saidText: "", saidUndo: null, saidOpen: null });
      await load();
      if (here()) { paint(true); requestAnimationFrame(() => { const b = sheetBox.querySelector("[data-key=tp-yes]"); if (b) b.focus(); }); }
    };
    const drawSaid = () => {
      if (!st.saidKind) { fill(said); return; }
      fill(said, hk("p", { class: "or-said", role: "status", tabindex: "-1" }, icon_("check"), hk("span", {}, hk("span", { dir: "auto" }, st.saidText), " ",
        st.saidOpen ? hk("a", { class: "rv-link", href: st.saidOpen, "data-key": "tp-open-kept" }, "Open it") : null,
        st.saidOpen && st.saidUndo ? " · " : null,
        st.saidUndo ? hk("button", { type: "button", class: "rv-link", "data-key": "tp-undo", onclick: () => undoYes(st.saidUndo) }, "Undo") : null)));
    };
    const quoteRow = (q) => hk("div", { class: "tp-quote", role: "listitem" }, projMark(q.project, 15), hk("q", { dir: "auto" }, String(q.words || "")), hk("time", {}, isoDay(q.date)));
    const startsWords = (x) => (x.starts === "orchestrator" ? `It would start with ${(x.roles || []).length ? `${andList((x.roles || []).map((r) => `a ${roleName(r)}`))}, as those sessions did` : "an orchestrator"}.` : "It would start as one session.");
    const belongsWords = (x) => (x.project ? `It belongs to ${display(x.project)}.` : `It was seen in ${andList(((x.seen || {}).projects || []).map(display))}, so it is offered in every project.`);
    const drawSheet = () => {
      const p = proposal();
      if (!p) { fill(sheetBox); return; }
      const n = (p.seen || {}).sessions || (p.quotes || []).length, d = (p.seen || {}).days || 0;
      const head = hk("p", { class: "tp-k" }, "Template proposal");
      if (st.editing && st.editing.id === p.id) {
        const e = st.editing;
        const nameIn = hk("input", { class: "inp tp-in", type: "text", value: e.name, maxLength: 120, "aria-label": "Name", "data-key": "tp-edit-name", oninput: (ev) => { e.name = ev.currentTarget.value; } });
        const whenIn = hk("input", { class: "inp tp-in", type: "text", value: e.use_when, maxLength: 300, "aria-label": "When to use it", "data-key": "tp-edit-when", oninput: (ev) => { e.use_when = ev.currentTarget.value; } });
        const reqIn = hk("textarea", { class: "inp tp-area", rows: 4, value: e.request, maxLength: 6000, "aria-label": "The request", "aria-describedby": "tp-edit-help", "data-key": "tp-edit-req", oninput: (ev) => { e.request = ev.currentTarget.value; } });
        const cancel = () => { st.editing = null; paint(true); requestAnimationFrame(() => { const b = sheetBox.querySelector("[data-key=tp-edit]"); if (b) b.focus(); }); };
        fill(sheetBox, hk("section", { class: "rv-sheet tp-sheet", "aria-label": "A proposal for a template", onkeydown: (ev) => { if (ev.key === "Escape" && !ev.isComposing) { ev.preventDefault(); ev.stopPropagation(); cancel(); } } }, head,
          hk("h2", { class: "dr-title" }, "Edit it before you keep it"),
          hk("label", { class: "tp-field" }, hk("span", {}, "Name"), nameIn),
          hk("label", { class: "tp-field" }, hk("span", {}, "When to use it"), whenIn),
          hk("label", { class: "tp-field" }, hk("span", {}, "The request"), reqIn),
          hk("p", { class: "or-note", id: "tp-edit-help" }, "Write a blank as {name}: it becomes a field when you use the template."),
          hk("div", { class: "tp-acts" }, hk("button", { type: "button", class: "btn primary big", "data-key": "tp-keep-edited", onclick: () => answer("yes", p, { name: e.name, use_when: e.use_when, request: e.request }) }, "Keep it"),
            hk("button", { type: "button", class: "btn big", "data-key": "tp-edit-cancel", onclick: cancel }, "Cancel"))));
        return;
      }
      fill(sheetBox, hk("section", { class: "rv-sheet tp-sheet", "aria-label": "A proposal for a template", "data-proposal": p.id }, head,
        hk("h2", { class: "dr-title", dir: "auto" }, `A template for “${p.name}”`),
        hk("p", { class: "dr-lead" }, `You asked for this ${times(n)}, on ${d === 1 ? "one day" : `${word(d)} days`}. These are your own words:`),
        hk("div", { class: "tp-quotes", role: "list" }, (p.quotes || []).map(quoteRow)),
        hk("div", { class: "dr-why" }, hk("b", {}, "It would read"), reqView(p.request),
          hk("p", { class: "dr-from" }, `The blanks are what differed between your ${word(n)} requests. ${startsWords(p)} ${belongsWords(p)}`)),
        window.hubAccess ? hubAccess.need("answer", sheetBox) : null,  // not paired: said before the press (ui/access.js)
        hk("div", { class: "tp-acts" },
          hk("button", { type: "button", class: "btn primary big", "data-key": "tp-yes", "aria-disabled": (window.hubAccess && hubAccess.locked()) ? "true" : undefined, onclick: () => answer("yes", p) }, "Yes, keep it", hk("kbd", {}, "y")),
          hk("button", { type: "button", class: "btn big", "data-key": "tp-edit", onclick: () => { st.editing = { id: p.id, name: p.name, use_when: p.use_when || "", request: p.request }; paint(true); requestAnimationFrame(() => { const f = sheetBox.querySelector("[data-key=tp-edit-name]"); if (f) f.focus(); }); } }, "Edit first"),
          hk("button", { type: "button", class: "btn big", "data-key": "tp-no", "aria-disabled": (window.hubAccess && hubAccess.locked()) ? "true" : undefined, onclick: () => answer("no", p) }, "No", hk("kbd", {}, "n"))),
        hk("p", { class: "or-note" }, "After two noes to the same pattern, it stays away."),
        F.data.proposals.length > 1 ? hk("p", { class: "or-note" }, `${plural(F.data.proposals.length - 1, "more proposal")} after this one.`) : null));
    };

    // ── Yours ──
    const usedWords = (t) => (t.used ? `Used ${t.used === 1 ? "once" : `${t.used} times`}, last ${dayWords(t.last_used)}` : "Not used yet");
    const useIt = async (t) => { try { await api.post(`/api/templates/${P_(t.id)}/used`, {}); } catch { /* counting is not worth stopping for */ } go(`#/brief?t=${P_(t.id)}`); };
    const row = (t) => hk("div", { class: "rv-row tp-item", role: "listitem", "data-id": t.id },
      hk("div", { class: "tp-item-main" },
        hk("p", { class: "tp-item-name" }, hk("a", { href: `#/brief/templates/${P_(t.id)}`, dir: "auto", "data-key": `tp-open-${t.id}` }, String(t.name || "")),
          !t.used && t.kept_at && Date.now() / 1000 - t.kept_at < 3 * 86400 ? hk("span", { class: "tag" }, "New") : null),
        t.use_when ? hk("p", { class: "tp-when", dir: "auto" }, String(t.use_when)) : null,
        hk("p", { class: "m" }, t.project ? [projMark(t.project, 15), hk("span", { dir: "auto" }, display(t.project))] : hk("span", {}, "Every project"), hk("span", { class: "tp-sep", "aria-hidden": "true" }, "·"), hk("span", {}, usedWords(t)),
          t.starts === "orchestrator" && (t.roles || []).length ? [hk("span", { class: "tp-sep", "aria-hidden": "true" }, "·"), hk("span", { class: "tp-roles", role: "img", "aria-label": `Starts with ${andList(t.roles.map(roleName))}` }, t.roles.map(roleMark))] : null)),
      hk("button", { type: "button", class: "btn", "data-key": `tp-use-${t.id}`, "aria-label": `Use it: ${String(t.name || "").slice(0, 80)}`, onclick: () => useIt(t) }, "Use it"));
    const drawList = () => {
      const all = (F.data && F.data.templates) || [];
      const head = hk("header", {}, hk("h2", { id: "tp-yours-h" }, "Yours"), all.length ? hk("span", { class: "n" }, String(all.length)) : null);
      if (!all.length) {
        fill(listBox, head, hk("div", { class: "empty" }, hk("b", {}, "No templates yet"),
          "Press Find patterns and it looks for a request you made three times, then proposes a template in your own words. You can also keep any brief as one.",
          hk("div", {}, hk("a", { class: "btn", href: "#/brief", "data-key": "tp-write" }, "Write a brief"))));
        return;
      }
      const filterIn = all.length >= 12 ? (listBox.querySelector(".tp-filter input") || hk("input", { class: "br-in", type: "search", placeholder: "Filter by name", "aria-label": "Filter your templates", "data-key": "tp-filter",
        oninput: (e) => { st.filter = e.currentTarget.value; st.drawRows(); },
        onkeydown: (e) => { if (e.key === "Escape" && !e.isComposing) { e.preventDefault(); e.stopPropagation(); const f = e.currentTarget; f.value = ""; st.filter = ""; st.drawRows(); f.focus(); } } })) : null;  // app.js blurs a field on Esc first: the focus comes back
      const rows = hk("div", { class: "tp-rows", role: "list", "aria-label": "Your templates" });
      if (filterIn && filterIn.value !== (st.filter || "")) filterIn.value = st.filter || "";
      const drawRows = () => {
        const list = st.filter ? all.filter((t) => `${t.name} ${t.use_when || ""}`.toLowerCase().includes(st.filter.toLowerCase())) : all;
        fill(rows, list.length ? list.map(row) : hk("p", { class: "or-note", role: "listitem" }, "None has those words in its name."));
      };
      st.drawRows = drawRows;  // the filter field is kept across redraws; it always filters the rows drawn last
      fill(listBox, head, filterIn ? hk("div", { class: "tp-filter" }, filterIn) : null, rows);
      drawRows();
    };
    const drawNotes = () => {
      const notes = (F.data && F.data.notes) || [];
      notesBox.hidden = !notes.length;
      fill(notesBox, notes.length ? [hk("header", {}, hk("h2", { id: "tp-notes-h" }, "Other patterns it saw"), hk("span", { class: "n" }, String(notes.length))),
        hk("div", { role: "list" }, notes.map((n) => hk("p", { class: "or-note tp-note", role: "listitem", dir: "auto" }, n.project ? [projMark(n.project, 15), " "] : null, String(n.line || ""))))] : null);
    };

    // ── Find patterns (the side) ──
    const findBtn = hk("button", { type: "button", class: "btn primary", "data-key": "tp-find", onclick: () => find() }, "Find patterns", hk("kbd", {}, "f"));
    const findNote = hk("div", { class: "tp-result", "aria-live": "polite" });
    const mayBox = hk("div", { class: "tp-may", role: "group", "aria-labelledby": "tp-may-h" });
    const weeklyNote = hk("p", { class: "or-note" });
    side.append(hk("h2", { id: "tp-find-h" }, "Find patterns"),
      hk("p", { class: "or-note" }, "It reads only what you typed, in the projects you tick, on this Mac. It proposes; you decide."),
      hk("p", { class: "tp-may-h", id: "tp-may-h" }, "Projects it may read"), mayBox, findBtn, findNote, weeklyNote);
    const allowedNow = () => new Set((F.data && F.data.allowed) || []);
    const tick = async (name, checked) => {
      const now = allowedNow();
      if (checked) now.add(name); else now.delete(name);
      st.ticking = true;
      try { const got = await api.post("/api/templates/allowed", { projects: [...now] }); if (F.data) F.data.allowed = got.allowed; st.noneSaid = false; } catch (e) { explain(e); }
      st.ticking = false;
      paint();
    };
    const drawMay = () => {
      const names = (F.data && F.data.projects) || [], ok = allowedNow();
      const have = [...mayBox.querySelectorAll("input")].map((i) => i.value).join("\n");
      if (have === names.join("\n")) { mayBox.querySelectorAll("input").forEach((i) => { i.checked = ok.has(i.value); }); return; }  // keep the boxes: a press is never eaten
      fill(mayBox, names.length ? names.map((n) => hk("label", { class: "tp-tick" }, hk("input", { type: "checkbox", value: n, checked: ok.has(n), "data-key": `tp-may-${n}`, onchange: (e) => tick(n, e.currentTarget.checked) }), projMark(n, 15), hk("span", { dir: "auto" }, display(n))))
        : hk("p", { class: "or-note" }, "There is no project yet."));
    };
    const running = () => !!(F.data && F.data.job && F.data.job.state === "finding") || !!st.job;
    const sinceWords = () => { const last = F.data && F.data.last; return last && !last.failed && last.at ? `since ${dayWords(last.at)}` : "in the projects you ticked"; };
    const drawFind = () => {
      const last = F.data && F.data.last, none = !allowedNow().size;
      if (running()) { findBtn.setAttribute("aria-busy", "true"); findBtn.setAttribute("aria-disabled", "true"); } else { findBtn.removeAttribute("aria-busy"); findBtn.removeAttribute("aria-disabled"); }
      let kids;
      if (running()) kids = hk("p", { class: "tp-finding" }, hk("span", { class: "tp-orb", "aria-hidden": "true" }, typeof orbOf === "function" ? orbOf("templates:find", "working", 14) : null), hk("span", {}, `Reading what you asked ${sinceWords()}. Usually a minute or two; you can leave this page.`));
      else if (none) kids = hk("p", { class: "tp-none", role: st.noneSaid ? "alert" : null }, hk("b", {}, "None is ticked."), " It reads nothing until you tick one.");
      else if (st.findErr) kids = hk("div", { class: "fail-line" }, hk("span", {}, st.findErr), hk("button", { type: "button", class: "btn", "data-key": "tp-retry", onclick: () => { findBtn.focus(); find(); } }, "Try again"));
      else if (last && last.failed) kids = hk("div", { class: "fail-line" }, hk("span", { dir: "auto" }, String(last.said || "It stopped before it finished. Nothing was changed.")), hk("button", { type: "button", class: "btn", "data-key": "tp-retry", onclick: () => { findBtn.focus(); find(); } }, "Try again"));
      else if (last && last.found) kids = hk("p", { class: "or-note" }, `Last looked ${dayWords(last.at)}: ${plural(last.lines || 0, "request")} read, ${plural(last.found, "pattern")} found.`);
      else if (last && /^It hasn't seen enough/.test(last.said || "")) kids = hk("p", { class: "or-note tp-enough" }, hk("b", {}, "It hasn't seen enough yet."), " ", String(last.said).replace(/^It hasn't seen enough yet\.\s*/, ""), hk("span", { class: "tp-when-ran" }, ` Last looked ${dayWords(last.at)}: ${plural(last.lines || 0, "request")} read.`));
      else if (last) kids = hk("p", { class: "or-note" }, `Last looked ${dayWords(last.at)}: ${lowerLead(String(last.said || "nothing found."))}`);
      else kids = null;
      K.redrawIfChanged("tp:find", [running(), none, st.findErr, st.noneSaid, last && [last.at, last.said, last.found, last.lines, last.failed], sinceWords()], () => fill(findNote, kids), findNote);
      K.text(weeklyNote, F.data && F.data.weekly ? "It also looks once a week by itself, on the projects you ticked. That is a switch in Settings › Features." : "Looking every week is a switch in Settings › Features. It is off.");
    };
    const find = async () => {
      if (running()) return;
      if (!allowedNow().size) {
        st.noneSaid = true; K.forget("tp:find"); drawFind();
        const first = mayBox.querySelector("input");
        if (first) first.focus();
        say("None is ticked. It reads nothing until you tick one.");
        return;
      }
      st.findErr = "";
      try { const got = await api.post("/api/templates/find", {}); st.job = got.job; } catch (e) { st.findErr = e.message; }
      paint();
      watch();
    };
    const watch = () => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        if (!here()) return;
        if (st.job) { try { const j = await api.get(`/api/templates/job/${P_(st.job)}`); if (j.state !== "finding") st.job = null; } catch { st.job = null; } }
        await load();
        if (!here()) return;
        paint();
        if (running()) watch();
      }, 1500);
    };

    const paint = (force) => {
      if (!here()) return;
      if (force) ["tp:list", "tp:sheet", "tp:notes", "tp:said"].forEach(K.forget);
      top();
      const d = F.data;
      const n = d && d.proposals ? d.proposals.length : 0;
      K.text(line, n === 1 ? "1 template is proposed" : n ? `${n} templates are proposed` : "Templates");
      if (!d) {
        if (F.err) { fill(listBox, hk("div", { class: "fail-line" }, hk("span", {}, F.err), hk("button", { type: "button", class: "btn", onclick: () => load(() => paint(true)) }, "Try again"))); return; }
        fill(listBox, hk("div", { "aria-busy": "true" }, hk("span", { class: "sr-only" }, "Loading your templates"), hk("span", { class: "skel tp-skel-a" }), hk("span", { class: "skel tp-skel-b" }), hk("span", { class: "skel tp-skel-c" })));
        return;
      }
      K.redrawIfChanged("tp:said", [st.saidKind, st.saidText, st.saidOpen, st.saidUndo], drawSaid, said);
      K.redrawIfChanged("tp:sheet", [d.proposals, st.editing && st.editing.id, window.hubAccess ? hubAccess.locked() : false], drawSheet, sheetBox);
      K.redrawIfChanged("tp:list", d.templates, drawList, listBox);
      K.redrawIfChanged("tp:notes", d.notes, drawNotes, notesBox);
      if (!st.ticking) drawMay();
      drawFind();
    };

    bind([["f", "find patterns"], ...(proposal() ? [["y", "keep it"], ["n", "no"]] : [])], {
      f: () => find(),
      y: () => { const p = proposal(); if (p && !st.editing) answer("yes", p); },
      n: () => { const p = proposal(); if (p && !st.editing) answer("no", p); },
    });
    paint(true);
    load(() => { paint(true); if (running()) watch(); });
    const poll = setInterval(() => { if (!document.hidden && !running()) load(() => paint()); }, 8000);
    page.update = () => paint();
    page.leave = () => { clearTimeout(timer); clearInterval(poll); ["tp:list", "tp:sheet", "tp:notes", "tp:find", "tp:said"].forEach(K.forget); };
  };

  const icon_ = (name) => (typeof uiIcon === "function" ? uiIcon(name) : null);

  // ══ #/brief/templates/<id> ══
  const onePage = (id) => {
    const mine = page;
    const here = () => page === mine;
    const root = hk("div", { class: "rv-page tp-page tp-one" });
    view.append(root);
    // t: what the page shows: the hub's copy (server) with what the person changed and the hub hasn't confirmed (pending)
    // laid over it. A poll only moves `server`; a field in `pending` or with the focus is never written over (M3).
    let t = null, server = null, err = "", status = 0, timer = 0;
    const pending = {};
    const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
    const st = { editReq: false, versions: false };
    const top = () => setTop([tail("Brief"), tabs("templates")], [], true);
    top();
    const savedNote = hk("p", { class: "tp-saved", "aria-live": "polite" });
    // A save sends only the fields the person changed (S8: two tabs never wipe each other's other fields), and says
    // Saved only when the hub has taken every change.
    const save = async () => {
      clearTimeout(timer);
      timer = 0;
      const sending = { ...pending };
      if (!Object.keys(sending).length) return;
      try {
        const got = await send("PUT", `/api/templates/${P_(id)}`, sending);
        Object.keys(sending).forEach((k) => { if (same(pending[k], sending[k])) delete pending[k]; });
        server = got;
        t = { ...got, ...pending };
        K.text(savedNote, Object.keys(pending).length ? "Saving…" : "Saved.");
        K.redrawIfChanged("tp1:facts", [t.versions, t.project, t.used], drawFacts, facts);
      } catch (e) { K.text(savedNote, e.message); }
    };
    const queue = (fields) => {
      Object.assign(t, fields);
      Object.assign(pending, fields);
      clearTimeout(timer);
      K.text(savedNote, "Saving…");
      timer = setTimeout(save, 500);
    };
    const nameIn = hk("textarea", { class: "rv-line tp-name-in", rows: 1, maxLength: 120, "aria-label": "Name", "data-key": "tp-name", spellcheck: true, oninput: (e) => { e.currentTarget.value = e.currentTarget.value.replace(/\n/g, " "); queue({ name: e.currentTarget.value }); } });
    const whenIn = hk("textarea", { class: "br-lead tp-when-in", rows: 1, maxLength: 300, placeholder: "When to use it", "aria-label": "When to use it", "data-key": "tp-when", oninput: (e) => queue({ use_when: e.currentTarget.value.replace(/\n/g, " ") }) });
    const reqBox = hk("div", { class: "tp-reqbox" });
    const startsBox = hk("p", { class: "tp-starts" });
    const doneIn = hk("textarea", { class: "inp tp-area", rows: 2, placeholder: "One line for each thing that proves it is done", "aria-label": "Done means", "data-key": "tp-done", oninput: (e) => queue({ done: e.currentTarget.value.split("\n") }) });
    const facts = hk("dl", { class: "ro-facts tp-facts" });
    const fromBox = hk("section", { class: "rv-sec tp-from-sec", "aria-labelledby": "tp-from-h" });
    const failBox = hk("div", { class: "tp-fail" });
    const main = hk("div", { class: "tp-main" },
      hk("section", { class: "rv-sheet br-sheet tp-onesheet", "aria-label": "The template" },
        hk("div", { class: "br-part" }, hk("h3", {}, "The request"), reqBox),
        hk("div", { class: "br-part" }, hk("h3", {}, "Starts"), startsBox),
        hk("div", { class: "br-part" }, hk("h3", {}, "Done means"), doneIn),
        hk("div", { class: "tp-acts" },
          hk("button", { type: "button", class: "btn primary big", "data-key": "tp-use", onclick: () => useIt() }, "Use it", hk("kbd", {}, "↵")),
          hk("button", { type: "button", class: "btn big", "data-key": "tp-dup", onclick: () => duplicate() }, "Duplicate"),
          hk("button", { type: "button", class: "btn quiet big", "data-key": "tp-delete", onclick: () => remove() }, "Delete")),
        savedNote),
      fromBox);
    root.append(failBox, nameIn, whenIn, hk("div", { class: "rv-two tp-two" }, main, hk("aside", { class: "tp-side" }, facts)));

    const drawReq = () => {
      if (st.editReq) {
        const area = reqBox.querySelector("textarea") || hk("textarea", { class: "inp tp-area tp-req-in", rows: 4, maxLength: 6000, "aria-label": "The request", "aria-describedby": "tp-req-help", "data-key": "tp-req-in",
          oninput: (e) => queue({ request: e.currentTarget.value }), onblur: () => { st.editReq = false; drawReq(); },
          onkeydown: (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); e.currentTarget.blur(); requestAnimationFrame(() => { const b = reqBox.querySelector("button"); if (b) b.focus(); }); } } });
        if (!area.isConnected) { area.value = t.request; fill(reqBox, area, hk("p", { class: "or-note", id: "tp-req-help" }, "Write a blank as {name}. Esc or leaving the field shows it again.")); }
        return;
      }
      fill(reqBox, hk("button", { type: "button", class: "tp-req-btn", "data-key": "tp-req", "aria-label": "The request. Press to edit it", onclick: () => { st.editReq = true; drawReq(); const a = reqBox.querySelector("textarea"); if (a) { a.focus(); a.setSelectionRange(a.value.length, a.value.length); } } }, reqView(t.request)),
        t.blanks && t.blanks.length ? hk("p", { class: "or-note" }, `${plural(t.blanks.length, "blank")}: ${t.blanks.map((b) => b.name).join(", ")}. Each becomes a field when you use it.`) : hk("p", { class: "or-note" }, "No blanks. Write one as {name} to make a field of it."));
    };
    const drawStarts = () => K.text(startsBox, t.starts === "orchestrator" ? `With an orchestrator, which is asked to plan ${(t.roles || []).length ? andList(t.roles.map(roleName)) : "the team"}. You still see the plan first.` : "As one session.");
    const drawFrom = () => {
      fromBox.hidden = !(t.quotes && t.quotes.length);
      if (fromBox.hidden) { fill(fromBox); return; }
      fill(fromBox, hk("header", {}, hk("h2", { id: "tp-from-h" }, "Where it came from")),
        hk("p", { class: "or-note" }, `Your own words, ${times(t.quotes.length)}. The blanks are what differed.`), hk("div", { class: "tp-quotes", role: "list" }, t.quotes.map((q) => hk("div", { class: "tp-quote", role: "listitem" }, projMark(q.project, 15), hk("q", { dir: "auto" }, String(q.words || "")), hk("time", {}, isoDay(q.date))))));
    };
    const share = async (every) => { try { t = { ...t, ...(await api.post(`/api/templates/${P_(id)}/share`, { every })) }; drawFacts(); say(every ? "Offered in every project." : `Only in ${display(t.project)} now.`); } catch (e) { explain(e); } };
    const drawFacts = () => {
      const versions = t.versions || [];
      const seenIn = ((t.seen || {}).projects || []).map(display);
      fill(facts,
        hk("div", {}, hk("dt", {}, "Belongs to"), hk("dd", {}, t.project ? [hk("span", { class: "tp-proj" }, projMark(t.project, 15), hk("span", { dir: "auto" }, display(t.project))), hk("small", {}, hk("button", { type: "button", class: "rv-link", "data-key": "tp-share", onclick: () => share(true) }, "Offer it in every project"))]
          : [hk("span", {}, "Every project"), seenIn.length > 1 ? hk("small", {}, `Seen in ${andList(seenIn)}.`) : null, t.home ? hk("small", {}, hk("button", { type: "button", class: "rv-link", "data-key": "tp-unshare", onclick: () => share(false) }, `Only in ${display(t.home)}`)) : null])),
        hk("div", {}, hk("dt", {}, "Used"), hk("dd", {}, t.used ? `${t.used === 1 ? "Once" : `${t.used} times`}, last ${dayWords(t.last_used)}` : "Not used yet")),
        hk("div", {}, hk("dt", {}, "Kept"), hk("dd", {}, `${dayWords(t.kept_at)}, ${t.from === "proposal" ? "from a proposal" : t.from === "brief" ? "from a brief" : "by you"}`,
          hk("small", {}, "Changes save by themselves. Nothing runs by it until you press Start in Brief."),
          versions.length ? hk("small", {}, hk("button", { type: "button", class: "rv-link", "aria-expanded": st.versions ? "true" : "false", "data-key": "tp-versions", onclick: () => { st.versions = !st.versions; drawFacts(); } }, st.versions ? "Hide earlier versions" : `See earlier versions (${versions.length})`)) : null,
          st.versions ? hk("ol", { class: "tp-versions" }, [...versions].reverse().map((v) => hk("li", {}, hk("span", { class: "mono" }, K.clock(v.at)), hk("span", { dir: "auto" }, String(v.name || "")),
            hk("button", { type: "button", class: "rv-link", onclick: () => { nameIn.value = v.name; whenIn.value = v.use_when || ""; doneIn.value = (v.done || []).join("\n"); queue({ name: v.name, use_when: v.use_when || "", request: v.request, done: v.done || [] }); drawReq(); drawStarts(); say("That version is back. It saves as the newest."); } }, "Bring it back")))) : null)));
    };
    const useIt = async () => { await save(); try { await api.post(`/api/templates/${P_(id)}/used`, {}); } catch { /* not worth stopping for */ } go(`#/brief?t=${P_(id)}`); };
    const duplicate = async () => {
      try { const c = await api.post("/api/templates", { name: `Copy of ${t.name}`.slice(0, 120), request: t.request, use_when: t.use_when, done: t.done, starts: t.starts, roles: t.roles, project: t.project || "" });
        go(`#/brief/templates/${P_(c.id)}`); say("A copy, saved."); } catch (e) { explain(e); }
    };
    const remove = async () => {
      try { await send("DELETE", `/api/templates/${P_(id)}`); } catch (e) { explain(e); return; }
      const name = t.name;
      go("#/brief/templates");
      toast(`Deleted “${name.length > 60 ? `${name.slice(0, 60)}…` : name}”.`, false, { href: `#/brief/templates/${P_(id)}`, text: "Undo" });
      const undo = toastEl.querySelector("a");
      if (undo) undo.addEventListener("click", async (e) => { e.preventDefault(); try { await api.post(`/api/templates/${P_(id)}/restore`, {}); F.at = 0; go(`#/brief/templates/${P_(id)}`); } catch (er) { explain(er); } }, { once: true });
      F.at = 0;
    };
    const draw = () => {
      if (!here()) return;
      if (!t) {
        if (err) {
          fill(failBox, status === 404 ? [hk("h2", { class: "rv-line" }, "That template isn't here."), hk("div", { class: "empty" }, hk("b", {}, "It may have been deleted"), "Deleted templates can be brought back with Undo, right after.", hk("div", {}, hk("a", { class: "btn", href: "#/brief/templates", "data-key": "tp-all" }, "All templates")))]
            : hk("div", { class: "fail-line" }, hk("span", {}, err), hk("button", { type: "button", class: "btn", onclick: () => fetchOne() }, "Try again")));
          nameIn.hidden = whenIn.hidden = true; root.querySelector(".tp-two").hidden = true;
        } else fill(failBox, hk("div", { "aria-busy": "true" }, hk("span", { class: "sr-only" }, "Loading the template"), hk("span", { class: "skel tp-skel-a" }), hk("span", { class: "skel tp-skel-b" })));
        if (!err) { nameIn.hidden = whenIn.hidden = true; root.querySelector(".tp-two").hidden = true; }
        return;
      }
      fill(failBox);
      nameIn.hidden = whenIn.hidden = false; root.querySelector(".tp-two").hidden = false;
      const put = (el, key, value) => { if (document.activeElement !== el && !(key in pending) && el.value !== value) el.value = value; };
      put(nameIn, "name", t.name);
      put(whenIn, "use_when", t.use_when || "");
      put(doneIn, "done", (t.done || []).join("\n"));
      drawReq(); drawStarts(); drawFrom(); drawFacts();
      bind([["↵", "use it"]], { Enter: () => useIt() });
    };
    const fetchOne = async () => {
      try { const got = await api.get(`/api/templates/${P_(id)}`); err = ""; status = 200;
        if (server && (got.edited || 0) < (server.edited || 0)) return;  // an answer older than the copy a save brought back
        server = got;
        if (!t) { t = { ...got }; draw(); return; }
        // Held while a field has the focus; when it runs, it takes the hub's copy as it is then, under what is pending.
        K.redrawIfChanged(`tp1:${id}`, [got.name, got.use_when, got.request, got.done, got.project, got.used, got.versions && got.versions.length], () => { t = { ...server, ...pending }; draw(); }, root);
      } catch (e) { if (e.off) return; err = e.message; status = e.status || 0; if (!t) draw(); }
    };
    bind([["↵", "use it"]], { Enter: () => { if (t) useIt(); } });
    draw();
    fetchOne();
    const poll = setInterval(() => { if (!document.hidden) fetchOne(); }, 6000);
    page.update = () => top();
    page.leave = () => { clearInterval(poll); K.forget(`tp1:${id}`); K.forget("tp1:facts"); if (Object.keys(pending).length) save(); };  // what the fields hold, and only that
  };

  // ── A page of this feature: #/brief/templates[/<id>] ──
  const pageOf = (r) => {
    if (!on()) {
      setTop([tail("Brief")], [], true);
      view.append(hk("div", { class: "rv-page tp-wait", "aria-busy": "true" }, hk("span", { class: "sr-only" }, "Loading"), hk("span", { class: "skel tp-skel-line" }), hk("span", { class: "skel tp-skel-a" }), hk("span", { class: "skel tp-skel-b" })));
      return;
    }
    if (r.id) return onePage(r.id);
    return listPage();
  };
  // app.js's route(): #/brief/templates[/<id>] (Brief's tab "templates": the nav marks Brief) while the switch is on or not yet
  // known; #/brief?t=<id> as Brief itself, with a template.
  const routeOf = (parts) => {
    const first = parts[0] || "";
    if (first.startsWith("brief?")) { const t = new URLSearchParams(first.slice(6)).get("t") || ""; return { name: "brief", tab: "", template: /^[a-f0-9]{10}$/.test(t) && K.featureOn("templates") !== false ? t : "" }; }
    if (first === "brief" && parts[1] === "templates" && K.featureOn("templates") !== false) return { name: "brief", tab: "templates", id: /^[a-f0-9]{10}$/.test(parts[2] || "") ? parts[2] : parts[2] ? "0000000000" : "" };
    return null;
  };
  const pickedId = () => { const m = /^#\/?brief\?(.*)$/.exec(location.hash); const t = m ? new URLSearchParams(m[1]).get("t") || "" : ""; return /^[a-f0-9]{10}$/.test(t) ? t : ""; };

  // ══ Inside Brief: a template picked (4.4) and the one quiet line when what is typed matches one ══
  // brief.js calls inBrief({ box, sheet, project, choose }) once per page, then .update() on each of its updates.
  const inBrief = ({ box, sheet, project: projectNow, choose, write }) => {
    let shown = "", tpl = null, matchTimer = 0, asked = "", leaving = false;
    const values = new Map();  // a blank's name → what is typed: a Map, so {constructor} or {__proto__} is a name like any
    const from = hk("div", { class: "tp-from", role: "status", hidden: true });
    const fillBox = hk("div", { class: "tp-fill", hidden: true });
    const quiet = hk("p", { class: "quiet-line tp-quiet", "aria-live": "off" });
    // Put in place only while the switch is on, and taken away when it goes off: no trace in Brief while it is off.
    const place = (yes) => { if (yes && !from.isConnected) { sheet.before(from); box.before(fillBox); sheet.after(quiet); } else if (!yes && from.isConnected) { from.remove(); fillBox.remove(); quiet.remove(); } };
    const compose = () => pieces(tpl.request).map((p) => (p.blank !== undefined ? (values.get(p.blank) || `{${p.blank}}`) : p.text)).join("");
    const empties = () => [...new Set(pieces(tpl.request).filter((p) => p.blank !== undefined && !(values.get(p.blank) || "").trim()).map((p) => p.blank))];
    const alertNote = hk("p", { class: "or-note tp-empty", role: "alert" });
    const sayEmpty = () => {
      const left = tpl ? empties() : [];
      fillBox.querySelectorAll("input[data-blank]").forEach((i) => { if (left.includes(i.dataset.blank)) i.setAttribute("aria-invalid", "true"); else i.removeAttribute("aria-invalid"); });
      K.text(alertNote, !left.length ? "" : left.length === 1 ? `Fill “${left[0]}” first, or press Edit as text to take it out.` : `${left.length} blanks are empty: ${left.join(", ")}. Fill them first, or press Edit as text.`);
      alertNote.hidden = !left.length;
      return left;
    };
    // Brief asks this before it sends: with a blank left empty nothing is sent, and the first empty blank gets the focus.
    const stops = () => {
      if (!tpl || fillBox.hidden || !fillBox.isConnected) return false;
      const left = sayEmpty();
      if (!left.length) return false;
      const first = [...fillBox.querySelectorAll("input[data-blank]")].find((i) => i.dataset.blank === left[0]);
      if (first) first.focus();
      return true;
    };
    const push = () => { box.value = compose(); box.dispatchEvent(new Event("input")); };
    // The composed words stay in the box: Clear lets you write over them.
    const clear = () => { shown = ""; tpl = null; values.clear(); from.hidden = true; fillBox.hidden = true; box.hidden = false; fill(from); fill(fillBox); };
    const draw = () => {
      fill(from, hk("span", {}, "From the template ", hk("b", { dir: "auto" }, String(tpl.name || "")), ". Fill the blanks, or edit it as text."),
        hk("a", { class: "rv-link", href: `#/brief/templates/${P_(tpl.id)}`, "data-key": "tp-open-tpl" }, "Open the template"),
        hk("button", { type: "button", class: "rv-link", "data-key": "tp-clear", onclick: () => { clear(); go("#/brief"); requestAnimationFrame(() => box.focus()); } }, "Edit as text"));
      const blanksSeen = new Set();
      const kids = pieces(tpl.request).map((p) => {
        if (p.blank === undefined) return p.text;
        const first = !blanksSeen.has(p.blank);
        blanksSeen.add(p.blank);
        const hint = ((tpl.blanks || []).find((b) => b.name === p.blank) || {}).hint || "";
        return hk("input", { class: "tp-blank", type: "text", value: values.get(p.blank) || "", placeholder: p.blank, "aria-label": p.blank, title: hint || p.blank, "data-blank": p.blank,
          oninput: (e) => { values.set(p.blank, e.currentTarget.value); fillBox.querySelectorAll("input[data-blank]").forEach((other) => { if (other !== e.currentTarget && other.dataset.blank === p.blank) other.value = e.currentTarget.value; }); push(); if (!alertNote.hidden) sayEmpty(); },
          onkeydown: (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && !e.isComposing && write) { e.preventDefault(); write(); } },
          tabIndex: first ? 0 : -1 });
      });
      const roles = (tpl.roles || []).length;
      alertNote.hidden = true;
      K.text(alertNote, "");
      fill(fillBox, hk("p", { class: "tp-fill-req", dir: "auto" }, kids), alertNote,
        hk("p", { class: "or-note" }, tpl.starts === "orchestrator" ? `This template starts with an orchestrator${roles ? ` and ${plural(roles, "role")}` : ""}; you see the plan first.` : "This template starts as one session."));
      from.hidden = false; fillBox.hidden = false; box.hidden = true;
      push();
      requestAnimationFrame(() => { const f = fillBox.querySelector("input"); if (f && !phone.matches) f.focus({ preventScroll: true }); });
    };
    const pick = async (id) => {
      shown = id;
      try { tpl = await api.get(`/api/templates/${P_(id)}`); } catch (e) { if (shown === id && !e.off) { shown = ""; explain(e); } return; }
      if (shown !== id || leaving) return;
      values.clear();
      if (tpl.project && typeof project === "function" && project(tpl.project) && tpl.project !== projectNow()) choose(tpl.project);
      quiet.replaceChildren();
      draw();
    };
    const offer = () => {
      clearTimeout(matchTimer);
      if (!api.on() || shown) { quiet.replaceChildren(); return; }
      const q = box.value.trim();
      if (q.length < 8) { quiet.replaceChildren(); return; }
      matchTimer = setTimeout(async () => {
        const key = `${projectNow()}\n${q}`;
        if (key === asked) return;
        asked = key;
        let got = {};
        try { got = await api.get(`/api/templates/match?project=${P_(projectNow() || "")}&q=${P_(q.slice(0, 600))}`); } catch { return; }
        if (leaving || shown || box.value.trim() !== q) return;
        if (!got.id) { quiet.replaceChildren(); return; }
        quiet.replaceChildren("This looks like ", hk("b", { dir: "auto" }, String(got.name || "")), ". ", hk("a", { class: "rv-link", href: `#/brief?t=${P_(got.id)}`, "data-key": "tp-offer" }, "Use the template"));
      }, 400);
    };
    box.addEventListener("input", () => { if (!shown || box.hidden) offer(); });
    const update = () => {
      place(on());
      const id = on() ? pickedId() : "";
      if (id && id !== shown) pick(id);
      else if (!id && shown) clear();
      if (!on()) quiet.replaceChildren();
    };
    update();
    return { update, stops, leave: () => { leaving = true; clearTimeout(matchTimer); } };
  };

  // ── Home: one row for a waiting proposal; it opens the Templates page (decision 12) ──
  const needRows = () => {
    if (!on()) return [];
    freshen();
    const props = (F.data && F.data.proposals) || [];
    return props.map((p) => ({ nav: `tp:${p.id}`, kind: "tp", go: true, href: "#/brief/templates", state: "needs", title: `A template for “${p.name}”`, what: "Template proposal",
      say: `Template proposal · you asked for this ${times((p.seen || {}).sessions || 0)}`, lineP: p.project ? projectOf(p.project) : null, at: p.at }));
  };
  const needs = () => (on() && F.data && F.data.proposals ? F.data.proposals.length : 0);

  // ── Go to, keys, New session ──
  const palette = () => {
    if (!on()) return [];
    freshen();
    return [{ text: "Templates", where: "Requests you make often", icon: "brief", keys: "g t", run: () => go("#/brief/templates") },
      ...((F.data && F.data.templates) || []).slice(0, 40).map((t) => ({ text: String(t.name || ""), where: `Template · ${t.project ? display(t.project) : "every project"}`, icon: "brief", run: () => go(`#/brief?t=${P_(t.id)}`) }))];
  };
  const keyGroup = () => ["Templates", [["g t", "Templates"], ["f", "On Templates: find patterns"], ["y n", "On Templates: keep a proposal, or not"], ["↵", "On a template: use it"]]];
  const chord = () => { if (on()) go("#/brief/templates"); };
  // New session's quiet row under the box, after "Add one in another project".
  const newSessionLink = () => (on() ? hk("a", { class: "quiet tp-ns", href: "#/brief/templates", "data-key": "tp-from-template" }, icon_("brief"), "From a template") : null);

  window.hubTemplates = { routeOf, page: pageOf, tabFor, inBrief, needRows, needs, palette, keyGroup, chord, on, newSessionLink };
})();
