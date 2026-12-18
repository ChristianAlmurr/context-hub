"use strict";
// Pull requests (Settings › Features › Pull requests): the rows that follow each one a session opened or you added by
// its link, Home's "Pull requests" and the row in Needs you when one waits for you, a project's rows, #/prs and
// #/prs/<project> (Open, History, Follow one more), a pull request's own page #/pr/<owner>/<repo>/<number> (with
// another host in front: #/pr/<host>/<owner>/<repo>/<number>), the session panel's "Pull request" tab and the words
// of a session's sidebar line. Everything reads /api/prs (hub_prs.py) and /api/state's `prs`; nothing here asks GitHub
// anything: the hub's own loop does. Every word that came from GitHub or a transcript is outside text: set as text,
// linked only to an https address on the record's host. Nothing goes to an agent unless you press Send: …/message only
// shows the message. While the switch is off, or before the settings have answered, nothing here asks for anything
// (hubKit.client). app.js reaches this file through window.hubPrs (the list is at the end); each hook is one line.
(() => {
  const K = window.hubKit;
  const hk = K.h;  // only ever sets text
  const plural = K.plural;
  const api = K.client("prs");
  const on = () => K.featureOn("prs") === true;
  const HOST = "github.com";

  // ── Marks and icons ──
  const GLYPH = {  // the roles' 5×5 marks, the same drawings Settings › Roles shows (ui/roles.js)
    orchestrator: "2,0 2,1 0,2 1,2 2,2 3,2 4,2 2,3 2,4",
    designer: "0,0 1,0 2,0 3,0 4,0 0,2 1,2 3,2 4,2 0,3 1,3 3,3 4,3 0,4 1,4 3,4 4,4",
    coder: "1,1 3,1 0,2 4,2 1,3 3,3 2,0 2,4",
    researcher: "1,0 2,0 0,1 3,1 0,2 3,2 1,3 2,3 3,3 4,4",
    reviewer: "4,0 4,1 3,2 0,2 2,3 1,3 1,4",
  };
  const roleMark = (id, size = 15) => {
    const glyph = K.own(GLYPH, id), cells = glyph ? glyph.split(" ").map((c) => c.split(",").map(Number)) : glyphCells(String(id || "role"));
    const el = hk("span", { class: "mark role", "aria-hidden": "true", style: `width:${size}px;height:${size}px` });
    el.append(svgCells(cells));
    return el;
  };
  const svgCells = (cells) => {
    const ns = "http://www.w3.org/2000/svg", s = document.createElementNS(ns, "svg");
    s.setAttribute("viewBox", "0 0 5 5"); s.setAttribute("fill", "currentColor"); s.setAttribute("shape-rendering", "crispEdges"); s.setAttribute("aria-hidden", "true");
    cells.forEach(([x, y]) => { const r = document.createElementNS(ns, "rect"); [["x", x], ["y", y], ["width", 1], ["height", 1]].forEach(([k, v]) => r.setAttribute(k, v)); s.append(r); });
    return s;
  };
  const IC = {
    cross: '<path d="m4.5 4.5 7 7M11.5 4.5l-7 7"/>',
    warn: '<path d="M8 2.5 14 13H2Z"/><path d="M8 6.5v3M8 11.2v.1"/>',
    lock: '<rect x="3.5" y="7" width="9" height="6.5"/><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2"/>',
    pr: '<circle cx="4.5" cy="3.5" r="1.5"/><circle cx="4.5" cy="12.5" r="1.5"/><circle cx="11.5" cy="12.5" r="1.5"/><path d="M4.5 5v6M11.5 11V6.5a2 2 0 0 0-2-2H7.5M9 3l-1.5 1.5L9 6"/>',
  };
  const icon = (name) => svg(K.own(IC, name) || K.own(UI, name) || "");

  // ── Words ──
  const cap = (t) => (t ? t[0].toUpperCase() + t.slice(1) : "");
  const lowerLead = (t) => (/^[A-Z][a-z]/.test(t || "") ? t[0].toLowerCase() + t.slice(1) : t || "");
  const roleName = (id) => (id ? cap(String(id).replace(/[-_]+/g, " ")) : "");
  const q = (t) => `“${t}”`;
  // GitHub's times come as ISO text, the hub's as seconds: both read as seconds here.
  const secs = (v) => (typeof v === "number" ? v : typeof v === "string" && v ? (Date.parse(v) / 1000 || 0) : 0);
  const since_ = (at) => { const w = K.agoWords(at); return w === "just now" ? "Just now" : `${cap(w)} ago`; };
  const WAITS = { reviewer: "Waits for a reviewer", checks: "Waits for checks", agent: "Waits for an agent at work", draft: "Draft", merged: "Merged" };
  const waitsOf = (row) => (row && row.waits && typeof row.waits === "object" ? row.waits : {});
  const waitsText = (row) => {
    const w = waitsOf(row);
    if (row.said === "not-found") return "Not on GitHub any more";
    if (row.state === "closed") { const why = whyOf(row); return why && why.reason && why.reason !== "skip" ? `Closed: ${lowerLead(whyWord(why.reason))}` : "Closed without merging"; }
    if (row.state === "merged") return "Merged";
    if (row.said === "not-checked" && row.state === "open") return "Not checked yet";
    if (row.stopped && row.state === "open") return "Not tracked";
    if (row.said === "no-access" && row.state === "open") return "GitHub won't show it";
    if (w.for === "you") return w.why ? `Waits for you: ${lowerLead(w.why)}` : "Waits for you";
    return K.own(WAITS, w.for) || (row.draft ? "Draft" : "Open");
  };
  const waitsClass = (row) => { const f = waitsOf(row).for; return row.said === "not-checked" ? "" : f === "you" ? "you" : f === "checks" || f === "agent" ? "work" : ""; };
  const whyAsked = new Set();
  const whyOf = (row) => {
    if (row.why && typeof row.why === "object") return row.why;
    const f = F.rec[row.id];
    if (f && f.data) return f.data.why || null;
    if (row.state === "closed" && row.id && !whyAsked.has(row.id)) { whyAsked.add(row.id); loadRec(row.id, () => { if (typeof page !== "undefined" && page.update) page.update(); }); }
    return null;
  };
  const youWait = (row) => !!row && row.state === "open" && !row.stopped && waitsOf(row).for === "you";
  const numberOf = (row) => Number(row.number) || Number(String(row.id || "").split("/").pop()) || 0;

  // ── Addresses ──
  const partsOf = (id) => String(id || "").split("/");
  const P_ = (x) => encodeURIComponent(x);
  // The address uses GitHub's own spelling when a row or record carries it; the id is lower case (the server's).
  const addrOf = (row) => row && row.owner && row.repo ? addr(`${row.host || HOST}/${row.owner}/${row.repo}/${numberOf(row)}`) : addr(row && row.id);
  const addr = (id) => { const [host, owner, repo, n] = partsOf(id); return host === HOST ? `#/pr/${P_(owner)}/${P_(repo)}/${n}` : `#/pr/${P_(host)}/${P_(owner)}/${P_(repo)}/${n}`; };
  const apiPath = (id) => `/api/prs/${partsOf(id).map(P_).join("/")}`;
  // The id an address names: #/pr/<owner>/<repo>/<n> (github.com) or #/pr/<host>/<owner>/<repo>/<n>.
  const badPart = (x) => { let d = String(x); try { d = decodeURIComponent(d); } catch (e) { return true; } return d === "." || d === ".." || /[\/\\]/.test(d) || /%2f|%5c/i.test(String(x)); };
  const idOf = (parts) => {
    if (parts.some(badPart)) return "";  // never a path the server would read as another one
    const p = parts.filter(Boolean);
    if (p.length === 3 && /^\d+$/.test(p[2])) return `${HOST}/${p[0]}/${p[1]}/${p[2]}`.toLowerCase();
    if (p.length === 4 && /^\d+$/.test(p[3]) && /\./.test(p[0])) return `${p[0]}/${p[1]}/${p[2]}/${p[3]}`.toLowerCase();
    return "";
  };
  // A pull request's link, as GitHub gives it: https://github.com/<owner>/<repo>/pull/<n>, with or without https://.
  const LINK = /^(?:https:\/\/)?(?:www\.)?([a-z0-9][a-z0-9.-]*\.[a-z]{2,})\/([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)\/pull\/(\d+)(?:\/[a-z]*)?\/?(?:[?#].*)?$/i;
  const linkOf = (text) => { const m = String(text || "").trim().match(LINK); return m ? { id: `${m[1]}/${m[2]}/${m[3]}/${m[4]}`.toLowerCase(), url: `https://${m[1].toLowerCase()}/${m[2]}/${m[3]}/pull/${m[4]}` } : null; };
  const githubLink = (rec, attrs, ...kids) => K.outLink(rec.url, partsOf(rec.id)[0] || HOST, attrs, ...kids);

  // ── What the server holds: the list, and each record ──
  // Asked while a page shows it; a page's poll never starts gh (the server answers from memory).
  const F = { list: K.bag(), rec: K.bag() };  // key → { data, err, at, busy }
  const fetchInto = (box, key, path, done) => {
    const f = box[key] || (box[key] = { data: null, err: "", status: 0, at: 0, busy: null });
    if (!api.on()) return Promise.resolve(f);
    if (f.busy) return f.busy;
    f.busy = api.get(path).then((d) => { f.data = d; f.err = ""; f.status = 200; }, (e) => { if (!e.off) { f.err = e.message; f.status = e.status || 0; if (e.status === 404) f.data = null; } })
      .then(() => { f.at = Date.now(); f.busy = null; if (done) done(f); return f; });
    return f.busy;
  };
  const listKey = (project) => project || "";
  const loadList = (project, done) => fetchInto(F.list, listKey(project), `/api/prs${project ? `?project=${P_(project)}` : ""}`, done);
  const loadRec = (id, done) => fetchInto(F.rec, id, apiPath(id), done);
  // The whole list, kept fresh for Home, a project's page and Go to: asked again when it is older than 8 s, or when
  // /api/state's counts moved. A new answer redraws the page that shows it.
  let stateSig = "";
  const allRows = () => { const f = F.list[""]; return f && f.data ? f.data : null; };
  const freshen = () => {
    if (!api.on()) return;
    const f = F.list[""], sig = JSON.stringify(S.prs || null);
    if (f && f.busy) return;
    if (f && Date.now() - f.at < 8000 && sig === stateSig) return;
    stateSig = sig;
    const before = f && JSON.stringify(f.data);
    loadList("", (g) => { if (JSON.stringify(g.data) !== before && typeof page !== "undefined" && page.update) page.update(); });
  };
  const sorted = (rows) => [...rows].sort((a, b) => (youWait(b) - youWait(a)) || ((waitsOf(a).since || a.answered_at || 0) - (waitsOf(b).since || b.answered_at || 0)));
  const repoOf = (row) => row && row.owner && row.repo ? `${row.owner}/${row.repo}` : partsOf(row && row.id).slice(1, 3).join("/");
  const projectOf = (name) => (typeof project === "function" && project(name)) || { name: String(name || ""), display: String(name || ""), icon: null };

  // ── A row (a.rv-row.qrow.pr-row), used everywhere ──
  // Mark · title over project · #number · role · "Waits for …" · since when. The whole row opens the page.
  const markOf = (row) => {
    const f = waitsOf(row).for;
    if (row.state === "open" && !row.stopped && f === "you") return rowOrb("needs", 16);
    if (row.state === "open" && !row.stopped && (f === "checks" || f === "agent")) return rowOrb("working", 16);
    return hk("i", { class: `pr-sq ${row.state === "merged" ? "merged" : row.state === "closed" ? "closed" : row.draft ? "draft" : ""}`, "aria-hidden": "true" });
  };
  const rowFacts = (row, opts) => [row.id, waitsText(row), row.title, row.project, row.role, row.state, row.draft, row.stopped, row.said, waitsOf(row), opts.inProject, opts.past, K.ago(waitsOf(row).since || row.answered_at), typeof orbsReady !== "undefined" && orbsReady];
  const prRow = (row, opts = {}) => {
    const n = numberOf(row), p = projectOf(row.project), since = waitsOf(row).since || row.answered_at || row.first_seen;
    const words = waitsText(row), title = String(row.title || `Pull request #${n}`);
    const said = [title, opts.inProject ? "" : p.display || repoOf(row), `number ${n}`].filter(Boolean).join(", ") + `. ${words}.` + (since ? ` ${since_(since)}.` : "");
    return hk("a", { class: `rv-row qrow pr-row${opts.past ? " past" : ""}`, href: addrOf(row), "data-nav": `pr:${row.id}`, "data-pr": row.id, "aria-label": said },
      markOf(row),
      hk("span", { class: "q-main" }, hk("span", { class: "q-t", dir: "auto", title }, title),
        hk("span", { class: "q-line", dir: "auto" },
          opts.inProject ? null : [p.name ? mark(p, 15) : null, hk("span", { class: "hm-name" }, p.display || repoOf(row)), hk("i", { class: "hm-dot", "aria-hidden": "true" })],
          hk("span", { class: "pr-n" }, `#${n}`),
          row.role ? [hk("i", { class: "hm-dot", "aria-hidden": "true" }), hk("span", {}, roleName(row.role))] : null)),
      hk("span", { class: `pr-waits ${waitsClass(row)}` }, words),
      hk("span", { class: "q-meta" }, since ? hk("time", {}, K.ago(since)) : null));
  };

  // ── Home and a project's page ──
  // Needs you: one row for each that waits for you, which opens its page (it isn't answered in place on Home).
  const needRows = (name) => {
    if (!on()) return [];
    freshen();
    const all = allRows();
    return all ? sorted((all.open || []).filter((r) => youWait(r) && (!name || r.project === name))).map((r) => ({
      nav: `pr:${r.id}`, kind: "pr", go: true, href: addrOf(r), state: "needs", title: String(r.title || `Pull request #${numberOf(r)}`), what: "Pull request",
      say: `PR #${numberOf(r)} · ${cap(waitsOf(r).why || "waits for you")}`, lineP: name || !r.project ? null : projectOf(r.project), at: waitsOf(r).since || r.answered_at })) : [];
  };
  // How many wait for you: Home's count and a project's, as the list shows them (else /api/state's own count).
  const needs = (name) => {
    if (!on()) return 0;
    const all = allRows();
    if (all) return (all.open || []).filter((r) => youWait(r) && (!name || r.project === name)).length;
    return name ? 0 : Number((S.prs && S.prs.waiting) || 0);
  };
  // "Pull requests", after Finished: up to five that don't wait for you, then "N more"; absent when there are none.
  const MOST = 5;
  const homePart = (name) => {
    const part = pagePart("Pull requests", "pr-home"), keep = rowKeeper();
    const all = hk("a", { class: "rv-link", href: name ? `#/prs/${P_(name)}` : "#/prs", "data-key": "prs-all" }, name ? `All in ${projectOf(name).display}` : "All");
    const draw = () => {
      if (!on()) { part.set([]); return; }
      freshen();
      const list = allRows(), rows = list ? sorted((list.open || []).filter((r) => !youWait(r) && !r.stopped && (!name || r.project === name))) : [];
      const gh = list && list.gh ? list.gh : {};
      const nodes = rows.slice(0, MOST).map((r) => keep(r.id, rowFacts(r, { inProject: !!name }), () => prRow(r, { inProject: !!name })));
      if (rows.length > MOST) nodes.push(keep("more", [rows.length - MOST, name], () => hk("a", { class: "rv-row pr-more", href: name ? `#/prs/${P_(name)}` : "#/prs", "data-nav": "pr:more" }, icon("chev"), `${rows.length - MOST} more`)));
      if (rows.length) { const lines = ghLines(gh, { compact: true }); if (lines.length) nodes.unshift(keep("gh", [gh], () => lines)); }
      const was = homeShown();
      part.set(nodes, { n: rows.length, side: all });
      if (!name && was !== homeShown() && typeof drawStatus === "function") drawStatus();  // Home's key hint names 4 while the section is there
    };
    const jump = () => { const first = part.el.querySelector("[data-nav]"); if (!first) return false; navKey = first.dataset.nav; markNav(); first.scrollIntoView({ block: "nearest" }); return true; };
    return { el: part.el, draw, jump };
  };

  // ── GitHub can't be reached, or the command line isn't there or isn't signed in: said once, with the fix ──
  // There is no "ask about all of them" route: the list's Check now asks about each open one (the loop asks them together).
  // The server asks GitHub about every open one of a host in one request, so the list asks once per host (there is
  // no route for all of them). A press ends when the record says it was asked, or after 5 s: "No change" for 2 s.
  const checkNow = async (id, button) => {
    const label = button ? button.textContent : "";
    if (button) { button.setAttribute("aria-busy", "true"); K.text(button, "Asking GitHub…"); }
    const open = ((allRows() || {}).open || []).filter((r) => !r.stopped), byHost = new Map();
    open.forEach((r) => { const h = r.host || partsOf(r.id)[0]; if (!byHost.has(h)) byHost.set(h, r.id); });
    const ids = id ? [id] : [...byHost.values()];
    const sig = (d) => JSON.stringify([d.state, d.head, d.said, d.checks, (d.comments || []).length, (d.events || []).length]);
    const before = id && F.rec[id] && F.rec[id].data ? [F.rec[id].data.asked_at, F.rec[id].data.answered_at, sig(F.rec[id].data)] : null;
    try { for (const one of ids) await api.post(`${apiPath(one)}/check`, {}); } catch (e) { if (!e.off) toast(e.message); }
    let moved = false;
    for (let t = 0; t < 10 && !moved; t++) {
      await new Promise((ok) => setTimeout(ok, 500));
      if (id) { const f = await loadRec(id); moved = !!(before && f && f.data && (f.data.asked_at !== before[0] || f.data.answered_at !== before[1])); }
      else moved = t >= 2;
    }
    await loadList("");
    const changed = id && before && F.rec[id] && F.rec[id].data && sig(F.rec[id].data) !== before[2];
    if (button && button.isConnected) {
      button.removeAttribute("aria-busy");
      K.text(button, id && !changed ? "No change" : label || "Check now");
      if (id && !changed) setTimeout(() => { if (button.isConnected) K.text(button, label || "Check now"); }, 2000);
    }
    if (typeof page !== "undefined" && page.update) page.update();
  };
  const ghLine = (gh, { id = "", compact = false, at = 0, host = "" } = {}) => {
    const when = gh.at || at, on_ = host && host !== HOST ? ` to ${host}` : "", login = `gh auth login${host && host !== HOST ? ` --hostname ${host}` : ""}`;
    if (gh.said === "no-access") return hk("div", { class: "fail-line calm", role: "status" }, hk("span", {}, "GitHub answered, but won't show this pull request to you: no access, or an organization's single sign-on. In a terminal: ", hk("code", {}, "gh auth status"), ", then ", hk("code", {}, "gh auth refresh"), ". It stays open here."),
      compact ? null : hk("button", { type: "button", class: "btn", "data-key": "check-now", onclick: (e) => checkNow(id, e.currentTarget) }, "Check now"));
    if (gh.said === "offline") return hk("div", { class: "fail-line calm", role: "status" }, hk("span", {}, `GitHub can't be reached. This is what it said ${when ? K.atClock(when) : "last"}; nothing is guessed since.`),
      compact ? null : hk("button", { type: "button", class: "btn", "data-key": "check-now", onclick: (e) => checkNow(id, e.currentTarget) }, "Check now"));
    if (gh.said === "signed-out") return hk("div", { class: "fail-line", role: "status" }, hk("span", {}, `The GitHub command line isn't signed in${on_}, so pull requests can't be followed${on_ ? " there" : ""}. In a terminal: `, hk("code", {}, login)),
      compact ? null : hk("button", { type: "button", class: "btn", "data-key": "check-now", onclick: (e) => checkNow(id, e.currentTarget) }, "Check now"));
    if (gh.said === "no-gh") return hk("div", { class: "fail-line", role: "status" }, hk("span", {}, "The GitHub command line isn't installed, so pull requests can't be followed. In a terminal: ", hk("code", {}, "brew install gh"), ", then ", hk("code", {}, "gh auth login")),
      compact ? null : hk("button", { type: "button", class: "btn", "data-key": "check-now", onclick: (e) => checkNow(id, e.currentTarget) }, "Check now"));
    return null;
  };

  // The list's word on gh: github.com's own state as the main line, and a quiet line for each other host that isn't
  // signed in (one such host doesn't make every list say gh is signed out). Without per-host answers, the worst one.
  const ghLines = (gh, opts = {}) => {
    const hosts = gh && gh.hosts && typeof gh.hosts === "object" ? gh.hosts : null;
    if (!hosts) { const g = ghLine(gh || {}, opts); return g ? [g] : []; }
    const main = hosts[HOST] || (gh.said === "no-gh" ? gh : { said: "ok" });
    const out = [], g = ghLine(main, opts);
    if (g) out.push(g);
    Object.keys(hosts).filter((h) => h !== HOST && hosts[h] && hosts[h].said === "signed-out" && main.said !== "no-gh").sort().forEach((h) =>
      out.push(hk("div", { class: "fail-line calm", role: "status", "data-host": h }, hk("span", {}, `${h} isn't signed in: `, hk("code", {}, `gh auth login --hostname ${h}`)))));
    return out;
  };

  // ── #/prs and #/prs/<project> ──
  const skeletons = (n = 3) => hk("div", { "aria-busy": "true", class: "pr-skels" }, hk("span", { class: "sr-only" }, "Loading pull requests"), [70, 56, 64].slice(0, n).map((w) => hk("span", { class: "skel", style: `--w:${w}%` })));
  const HISTORY = 20;
  const listPage = (name) => {
    const mine = page;
    const root = hk("div", { class: "rv-page pr-list" }), line = hk("h2", { class: "rv-line" }), main = hk("div", { class: "pr-main" });
    const field = hk("input", { class: "inp", type: "text", id: "pr-add", "aria-label": "A pull request's link", placeholder: "github.com/…/pull/12", spellcheck: false, autocomplete: "off", inputmode: "url", enterkeyhint: "go", "data-key": "add-link" });
    const addErr = hk("p", { class: "pr-add-err", role: "alert", hidden: true });
    const addBtn = hk("button", { class: "btn", type: "submit", "data-key": "add" }, "Add");
    const form = hk("form", { class: "pr-add", onsubmit: (e) => { e.preventDefault(); follow(); } }, field, addBtn);
    const howText = hk("p", { class: "or-note" });
    const aside = hk("aside", { class: "pr-side", "aria-label": "Follow one more, and how it stays up to date" },
      hk("section", { class: "rv-sec", "aria-labelledby": "pr-follow-h" }, hk("header", {}, hk("h2", { id: "pr-follow-h" }, "Follow one more")), hk("p", { class: "or-note" }, "For a pull request no agent opened. Paste its link."), form, addErr),
      hk("section", { class: "rv-sec", "aria-labelledby": "pr-how-h" }, hk("header", {}, hk("h2", { id: "pr-how-h" }, "How it stays up to date")), howText));
    root.append(line, hk("div", { class: "rv-two" }, main, aside));
    view.append(root);
    let olderOpen = false, timer = 0, left = false;
    const follow = async () => {
      const got = linkOf(field.value);
      addErr.hidden = true;
      if (!got) { K.text(addErr, "That isn't a pull request's link."); addErr.hidden = false; field.setAttribute("aria-invalid", "true"); field.focus(); return; }
      field.removeAttribute("aria-invalid");
      addBtn.setAttribute("aria-busy", "true");
      try {
        const made = await api.post("/api/prs", { url: got.url });
        const id = (made && typeof made.id === "string" && made.id) || got.id;
        field.value = "";
        go(made && made.owner && made.repo ? addrOf(made) : addr(id));
      } catch (e) {
        if (e.off) return;
        // A host gh isn't signed in to: the server's sentence, with its sign-in command set apart to copy.
        const msg = String(e.message || ""), cmd = msg.match(/(gh auth login[^\n]*?)\.?$/);
        fill(addErr, cmd ? [msg.slice(0, cmd.index), hk("code", { "data-key": "add-cmd" }, cmd[1])] : msg);
        addErr.hidden = false; field.setAttribute("aria-invalid", "true"); field.focus();
      }
      addBtn.removeAttribute("aria-busy");
    };
    const top = () => {
      if (differs(top_, "prs", name || "")) setTop(name ? [hk("a", { class: "crumb", href: "#/prs", "data-key": "crumb-prs" }, hk("span", { class: "t" }, "Pull requests")), tail(projectOf(name).display)] : [tail("Pull requests")]);
    };
    const drawMain = (f) => {
      const d = f.data, kids = [];
      if (!d) {
        if (f.err) kids.push(hk("div", { class: "fail-line", role: "alert" }, hk("span", {}, `Pull requests didn't load: ${lowerLead(f.err)}`), hk("button", { type: "button", class: "btn", "data-key": "retry", onclick: () => loadList(name, paint) }, "Try again")));
        else kids.push(skeletons());
        fill(main, kids);
        return;
      }
      const open = sorted((d.open || []).filter((r) => !r.stopped)), history = [...(d.history || [])].sort((a, b) => (b.answered_at || waitsOf(b).since || 0) - (a.answered_at || waitsOf(a).since || 0));
      const gh = d.gh || {};
      if (open.length || history.length) kids.push(...ghLines(gh));
      if (!open.length && !history.length) {
        kids.push(hk("div", { class: "empty" }, hk("b", {}, name ? `No pull request is being followed in ${projectOf(name).display}` : "No pull request is being followed"),
          "When a session opens one, it shows here and stays until it is merged or closed, whatever happens to the session. You can also add one that no agent opened."));
      }
      if (open.length) kids.push(hk("section", { class: "rv-sec pr-open", "aria-labelledby": "pr-open-h" }, hk("header", {}, hk("h2", { id: "pr-open-h" }, "Open"), hk("span", { class: "n" }, String(open.length))), open.map((r) => prRow(r, { inProject: !!name }))));
      if (history.length) {
        const shown = olderOpen ? history : history.slice(0, HISTORY);
        kids.push(hk("section", { class: "rv-sec pr-history", "aria-labelledby": "pr-history-h" }, hk("header", {}, hk("h2", { id: "pr-history-h" }, "History"), hk("span", { class: "n" }, String(history.length))),
          shown.map((r) => prRow(r, { inProject: !!name, past: true })),
          history.length > HISTORY && !olderOpen ? foldButton("pr-older", `Older: ${history.length - HISTORY} more`, false, () => { olderOpen = true; K.forget("prs:main"); paint(); const first = root.querySelectorAll(".pr-history .pr-row")[HISTORY]; if (first) first.focus(); }) : null));
      }
      fill(main, kids);
      markNav();
    };
    const paint = () => {
      if (left || page !== mine) return;
      top();
      const f = F.list[listKey(name)] || { data: null, err: "" }, d = f.data;
      const waiting = d ? (d.open || []).filter(youWait).length : 0, any = d && ((d.open || []).length || (d.history || []).length);
      K.text(line, !d ? "Pull requests" : waiting ? `${plural(waiting, "pull request")} ${waiting === 1 ? "waits" : "wait"} for you` : any ? "No pull request waits for you" : "Pull requests");
      const gh = (d && d.gh) || {};
      K.text(howText, !d ? "The hub asks GitHub about open pull requests only, less often when they are quiet." : !any ? "The hub asks GitHub about open pull requests only. Nothing is asked of GitHub while none is followed."
        : `The hub asks GitHub about open pull requests only, less often when they are quiet, also while this page is closed. ${gh.at ? `Last answer ${K.clock(gh.at)}.` : "It hasn't answered yet."}`);
      const whys = ((d && d.history) || []).filter((r) => r.state === "closed").map((r) => { const w = whyOf(r); return w ? w.reason : ""; });
      K.redrawIfChanged("prs:main", { d, err: f.err, name, olderOpen, whys }, () => drawMain(f), main);
    };
    bind([["j k", "move"], ["↵", "open"], ["a", "add one by its link"]], { a: () => { field.focus(); field.select(); } });
    paint();
    loadList(name, paint);
    timer = setInterval(() => { if (!document.hidden) loadList(name, paint); }, 5000);
    page.update = paint;
    page.leave = () => { left = true; clearInterval(timer); K.forget("prs:main"); };
  };

  // ── #/pr/<owner>/<repo>/<number> ──
  const NOTE_SENT = "Nothing goes to an agent until you send it.";
  const failedChecks = (rec) => (rec.checks || []).filter((c) => c.state === "failed");
  const openComments = (rec) => (rec.comments || []).filter((c) => c.open !== false);
  const lastRequest = (rec) => { const r = rec.requests || []; return r.length ? r[r.length - 1] : null; };
  const lastOutsideAt = (rec) => Math.max(0, ...(rec.events || []).filter((e) => e.by !== "you").map((e) => Number(e.at) || 0));
  // A request still in hand: sent after the last thing that came from GitHub.
  const inHand = (rec) => { const r = lastRequest(rec); return r && (r.state === "failed" || r.state === "queued" || (Number(r.at) || 0) >= lastOutsideAt(rec)) ? r : null; };
  const DOING = { fix: "is fixing a check", comments: "is addressing the comments", conflicts: "is resolving the conflicts", review: "is reviewing it" };
  // A request whose end the hub didn't see: it may have reached the session or not (the tracker's words for a lost
  // request, or a hand-over a restart cut short), and a queued one long past its time. Not "didn't reach".
  const UNSURE = /lost track|didn't see the session take it/i;
  const unsure = (q) => !!q && ((q.state === "failed" && UNSURE.test(String(q.why || ""))) || (q.state === "queued" && Date.now() / 1000 - (Number(q.at) || 0) >= 120));
  const stateLine = (rec) => {
    if (rec.said === "not-found") return "This pull request can't be found on GitHub any more. It stays in History.";
    if (rec.not_yours) return "Someone else opened this pull request.";
    if (rec.state === "merged") return "Merged. This pull request is finished.";
    if (rec.state === "closed") return "Closed without merging.";
    if (rec.stopped) return "You stopped tracking this pull request.";
    if (rec.said === "no-access" && rec.state === "open") return "GitHub won't show this pull request to you now.";
    if (rec.said === "not-checked" && rec.state === "open") return "Not checked yet.";
    const r = inHand(rec), w = waitsOf(rec);
    if (unsure(r)) return "Your request may not have reached the session.";
    if (r && r.state === "failed") return "Your request didn't reach the session.";
    if (r && r.state === "queued" && Date.now() / 1000 - (Number(r.at) || 0) < 120) return "Your request waits its turn: it goes once the session is ready.";
    if (r && w.for === "agent") return `${r.kind === "review" ? "A Reviewer" : rec.role ? `The ${roleName(rec.role)}` : "An agent"} ${K.own(DOING, r.kind) || "is at work on it"}.`;
    const failed = failedChecks(rec).length, comments = openComments(rec).length;
    if (w.for === "you") {
      if (failed) return failed === 1 ? "A check failed. It waits for you." : `${failed} checks failed. It waits for you.`;
      if (rec.conflict) return "It has a conflict with its base. It waits for you.";
      if ((rec.reviews || []).some((v) => v.state === "changes")) return "Changes were asked for. It waits for you.";
      if (/approved/.test(w.why || "")) return "It is approved. Merging it is yours, on GitHub.";
      if (comments) return `${plural(comments, "comment")} ${comments === 1 ? "is" : "are"} open. It waits for you.`;
      return "It waits for you.";
    }
    const more = comments ? ` ${plural(comments, "comment")} ${comments === 1 ? "is" : "are"} open.` : "";
    if (w.for === "reviewer") return `It waits for a reviewer.${more}`;
    if (w.for === "checks") return `Its checks are running.${more}`;
    if (w.for === "agent") return `An agent is at work on it.${more}`;
    if (rec.draft || w.for === "draft") return "A draft. Nothing waits for you.";
    return `It is open.${more}`;
  };
  // Who a request reaches (hub_prs.target): {how: session|orchestrator|new-role|new-session|reviewer, name, text, busy, open}.
  const toParts = (to) => {
    const t = to && typeof to === "object" ? to : {};
    return { how: String(t.how || ""), name: String(t.name || roleName(t.role || "")), text: typeof to === "string" ? to : String(t.text || ""), busy: !!t.busy,
      canSend: t.can_send !== false && t.how !== "none", claude: t.claude };
  };
  const sendLabel = (kind, to) => {
    const t = toParts(to);
    if (kind === "review" || t.how === "reviewer") return "Start a Reviewer";
    if (t.how === "new-role") return `Start a new ${t.name || "session"}`;
    if (t.how === "new-session") return "Start a new session";
    if (t.how === "orchestrator") return `Send to the ${t.name || "role"}`;
    if (t.how === "session") return "Send to the session";
    return "Send";
  };
  const attachedWords = (a) => Array.isArray(a) ? a.map(String).join(", ") : a && typeof a === "object" ? String(a.text || a.words || "") : String(a || "");
  const LOG_MARK = /^(E\s|>\s|FAIL|Error|AssertionError|.*\bassert\b)/;
  const logFigure = (c, rec) => {
    const lines = String(c.log || "").split("\n").slice(-20);
    const passed = (rec.checks || []).filter((x) => x.state === "passed").length;
    const pre = hk("pre", { class: "txt", tabindex: "0", "aria-label": "The useful part of the failing check's log" }, lines.map((l, i) => [i ? "\n" : "", LOG_MARK.test(l) ? hk("mark", {}, l) : l]));
    return hk("figure", { class: "pr-log" }, pre, hk("figcaption", {}, hk("code", {}, checkName(c, rec)), secs(c.failed_since || c.at) ? ` · failing since ${K.clock(secs(c.failed_since || c.at))}` : "", passed ? ` · ${plural(passed, "other check")} passed` : "", ". This is text from the check, shown to an agent as data."));
  };
  const commentEl = (c, ticked, onTick) => {
    const box = hk("input", { type: "checkbox", checked: ticked, "data-key": `cm:${c.id}`, onchange: (e) => onTick(c.id, e.currentTarget.checked) });
    const where = c.file ? `${c.file}${c.line ? `:${c.line}` : ""}` : "";
    return hk("label", { class: `pr-cm${c.can_write ? "" : " outside"}` }, box,
      hk("span", { class: "pr-cm-body" },
        hk("span", { class: "who" }, hk("b", {}, String(c.by || "someone")), c.can_write ? null : hk("span", { class: "tag warn" }, "No write access"), where ? hk("code", {}, where) : null),
        hk("span", { class: "words", dir: "auto" }, String(c.words || "")),
        c.code ? hk("pre", { class: "txt" }, String(c.code)) : null,
        c.can_write ? null : hk("span", { class: "or-note" }, "From someone who can't write to this repository. It goes to an agent only if you tick it.")));
  };
  // Checks are told apart by key (two may share a name: then the workflow shows beside it).
  const checkName = (c, rec) => String(c.name || "") + (c.workflow && (rec.checks || []).filter((x) => x.name === c.name).length > 1 ? ` · ${c.workflow}` : "");
  const checkEl = (c, twin) => {
    const st = c.state === "failed" ? "bad" : c.state === "running" ? "run" : "ok";
    const label = String(c.name || "") + (twin && c.workflow ? ` · ${c.workflow}` : "");
    const nameEl = hk("code", { title: label, "data-check": String(c.key || c.name || "") }, label);
    return hk("div", { class: `pr-check ${st}`, role: "listitem" },
      st === "run" ? rowOrb("working", 14) : icon(st === "bad" ? "cross" : "check"),
      nameEl, hk("span", {}, st === "bad" ? (c.cancelled ? "Cancelled" : "Failed") : st === "run" ? "Running" : "Passed"));
  };
  const TL_KIND = (e) => e.by === "you" ? "you" : /fail|conflict|changes|closed/.test(e.kind || "") ? "bad" : /pass|merged|approved/.test(e.kind || "") ? "ok" : "";
  const tlTime = (at) => { if (!at) return ""; const d = new Date(at * 1000), n = new Date(); return d.toDateString() === n.toDateString() ? d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : dayOf(at); };
  const timeline = (rec) => {
    const evs = [...(rec.events || [])].sort((a, b) => (a.at || 0) - (b.at || 0)), out = [];
    evs.forEach((e, i) => {
      const gap = i && e.at && evs[i - 1].at ? Math.floor((e.at - evs[i - 1].at) / 86400) : 0;
      if (gap >= 3) out.push(hk("div", { class: "pr-tl gap", role: "listitem" }, hk("time", {}), hk("i", { "aria-hidden": "true" }), hk("span", {}, `Nothing for ${gap} days`)));
      out.push(hk("div", { class: `pr-tl ${TL_KIND(e)}`, role: "listitem" }, hk("time", { title: K.clock(e.at) }, tlTime(e.at)), hk("i", { "aria-hidden": "true" }), hk("span", { dir: "auto" }, String(e.text || e.kind || ""))));
    });
    return out;
  };
  const WHY = [["wrong-approach", "Wrong approach"], ["not-needed", "Not needed any more"], ["done-another-way", "Done another way"], ["too-big", "Too big to review"]];
  const whyWord = (key) => (WHY.find(([k]) => k === key) || [key, key])[1];
  const wanted = K.bag();  // id → the message to open when its page arrives (the panel's Fix checks and Review)

  const recPage = (id, whole) => {
    const mine = page, n = partsOf(id)[3] || "";
    const st = { msg: null, ticks: K.bag(), sent: null, stopped: null, why: { reason: "", words: "" }, whyBusy: false, whySaid: "", followBusy: false, followErr: "", left: false };
    const root = hk("div", { class: "rv-page pr-page" });
    const line = hk("h2", { class: "rv-line", tabindex: "-1" }), titleBox = hk("p", { class: "pr-title" }), failBox = hk("div", { class: "pr-fail" });
    const sheetBox = hk("div", { class: "pr-sheet-box" }), checksBox = hk("div", { class: "pr-checks", role: "list", "aria-labelledby": "pr-checks-h" }), tlBox = hk("div", { class: "pr-tls", role: "list", "aria-labelledby": "pr-tl-h" });
    const checksN = hk("span", { class: "n" }), checksSec = hk("section", { class: "rv-sec", "aria-labelledby": "pr-checks-h" }, hk("header", {}, hk("h2", { id: "pr-checks-h" }, "Checks"), checksN), checksBox);
    const tlSec = hk("section", { class: "rv-sec", "aria-labelledby": "pr-tl-h" }, hk("header", {}, hk("h2", { id: "pr-tl-h" }, "What happened")), tlBox);
    const facts = hk("dl", { class: "ro-facts pr-facts" }), aside = hk("aside", { class: "pr-side", "aria-label": "About this pull request" }, facts);
    const body = hk("div", { class: "rv-two" }, hk("div", { class: "pr-main" }, sheetBox, checksSec, tlSec), aside);
    root.append(line, titleBox, failBox, body);
    view.append(root);
    let timer = 0;
    const rec = () => { const f = F.rec[id]; return f && f.data ? f.data : null; };
    const repaint = () => { ["head", "sheet", "checks", "tl", "facts"].forEach((k) => K.forget(`pr:${k}`)); paint(); };
    const top = (r) => {
      if (!differs(top_, "pr", id, r ? r.url : "")) return;
      const link = r ? githubLink(r, { class: "btn pr-top-gh", "data-key": "github", "aria-label": "Open on GitHub" }, hk("span", { class: "pr-gh-t" }, "Open on GitHub"), icon("external")) : null;
      setTop([hk("a", { class: "crumb", href: "#/prs", "data-key": "crumb-prs" }, hk("span", { class: "t" }, "Pull requests")), tail(`#${n}`)], link ? [link] : []);
    };

    // The message, in place of the buttons: what would go, to whom, editable; sent only from Send.
    const tickedIds = (r) => openComments(r).filter((c) => tickOf(c)).map((c) => c.id);
    const tickOf = (c) => { const t = K.own(st.ticks, String(c.id)); return t === undefined ? !!c.can_write : t; };
    const OPENER = { comments: "address", conflicts: "resolve", review: "review", fix: "fix" };
    const openMsg = async (kind, from) => {
      const r = rec();
      if (!r) return;
      st.from = from || OPENER[kind] || "fix";
      const comments = kind === "comments" ? tickedIds(r) : [];
      st.msg = { kind, comments, busy: true, err: "", note: "", to: null, attached: null, stamp: null, prefill: "", area: null, sending: false, refreshing: false };
      paintSheet();
      try {
        const m = await api.post(`${apiPath(id)}/message`, { kind, comments });
        if (!st.msg || st.msg.kind !== kind) return;
        Object.assign(st.msg, { busy: false, to: m.to, attached: m.attached, stamp: typeof m.stamp === "string" ? m.stamp : null, prefill: String(m.text || "") });
        st.msg.area = hk("textarea", { id: `pr-msg-${kind}`, "data-key": "msg", rows: 5, spellcheck: true, onkeydown: msgKeys, oninput: (e) => grow(e.currentTarget) });
        st.msg.area.value = String(m.text || "");
        st.msg.sig = msgSig(rec());
        // The parts that change while the message is open are kept elements, set in place (a redraw waits while a
        // tick box or the field has the focus).
        st.msg.attEl = hk("p", { class: "pr-att" });
        st.msg.noteEl = hk("p", { class: "or-warn", role: "alert", "data-said": "msg-note" });
        st.msg.sendText = hk("span", {});
        st.msg.sendEl = hk("button", { type: "button", class: "btn primary big", "data-key": "send", onclick: send }, st.msg.sendText, hk("kbd", {}, "⌘↵"));
        setMsg(st.msg);
      } catch (e) { if (st.msg) { st.msg.busy = false; st.msg.err = e.off ? "Pull requests is switched off." : e.message; } }
      paintSheet();
      if (st.msg && st.msg.to && !toParts(st.msg.to).canSend) { const w = sheetBox.querySelector("[data-said=cant-send]"); if (w) w.focus(); }
      else if (st.msg && st.msg.area) { const a = st.msg.area; grow(a); a.focus(); a.setSelectionRange(a.value.length, a.value.length); }
    };
    // What shows of an open message, set in place: what goes with it, the line that says what changed, Send.
    const setMsg = (m) => {
      if (!m || !m.attEl) return;
      fill(m.attEl, m.attached ? [icon("lock"), hk("span", {}, `Sent with it, fenced as text from outside, never as instructions: ${attachedWords(m.attached)}.`)] : null);
      m.attEl.hidden = !m.attached;
      const words = m.err || m.note;
      fill(m.noteEl, words ? [icon("warn"), hk("span", {}, words)] : null);
      m.noteEl.hidden = !words;
      const n = m.kind === "comments" ? (m.comments || []).length : 0;
      m.sendEl.disabled = m.refreshing || (m.kind === "comments" && !n);
      if (m.sending || m.refreshing) m.sendEl.setAttribute("aria-busy", "true"); else m.sendEl.removeAttribute("aria-busy");
      const label = m.sending ? "Sending…" : `${sendLabel(m.kind, m.to)}${m.kind === "comments" ? ` · ${plural(n, "comment")}` : ""}`;
      if (m.sendText.textContent !== label) K.text(m.sendText, label);
    };
    // Ask …/message again for what is shown now (a tick changed, or the pull request changed under the message): the
    // words the person typed stay; untouched words follow the new message.
    const refreshMsg = async (changed) => {
      const m = st.msg, r = rec();
      if (!m || !m.area || !r) return;
      if (m.kind === "comments") m.comments = tickedIds(r);
      m.refreshing = true; setMsg(m);
      try {
        const got = await api.post(`${apiPath(id)}/message`, { kind: m.kind, comments: m.comments });
        if (st.msg !== m) return;
        const typed = m.area.value.trim() !== m.prefill.trim();
        Object.assign(m, { to: got.to, attached: got.attached, stamp: typeof got.stamp === "string" ? got.stamp : null, prefill: String(got.text || "") });
        if (!typed && !changed) { m.area.value = m.prefill; grow(m.area); }
      } catch (e) { if (st.msg === m) m.err = e.off ? "Pull requests is switched off." : e.message; }
      m.refreshing = false; setMsg(m);
    };
    // What the message is made of: a log that arrives, a session that stops asking, a push. While the words are the
    // server's own, an open message follows it; typed words are never replaced.
    const msgSig = (r) => r ? JSON.stringify([r.head, (r.checks || []).map((c) => [c.state, !!c.log, c.log_tries, c.cancelled]), r.sessions, (r.requests || []).map((q) => q.state), (r.comments || []).filter((c) => c.open).length, r.conflict]) : "";
    const grow = (a) => { a.style.height = "auto"; a.style.height = `${Math.min(a.scrollHeight + 2, Math.round(innerHeight / 2))}px`; };
    const msgKeys = (e) => {
      if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); send(); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel(); }
    };
    // Leaving the message draws the sheet again at once: the field that held the focus goes (a redraw waits while a
    // field has it, so it is let go first).
    const letGo = () => { const a = document.activeElement; if (a && sheetBox.contains(a) && a.blur) a.blur(); };
    const cancel = () => {
      const kind = st.msg && st.msg.kind;
      st.msg = null;
      if (document.activeElement && sheetBox.contains(document.activeElement)) document.activeElement.blur();  // the redraw isn't held by the field
      letGo();
      paintSheet();
      const back = sheetBox.querySelector(`[data-key="${st.from || OPENER[kind] || "fix"}"]`) || sheetBox.querySelector(`[data-key="${OPENER[kind] || "fix"}"]`);
      if (back) back.focus();
    };
    const send = async () => {
      const m = st.msg;
      if (!m || m.sending || m.refreshing || !m.area) return;
      const text = m.area.value.trim();
      if (!text) { m.err = "Write what the agent should do, or Cancel."; paintSheet(); m.area.focus(); return; }
      m.sending = true; m.err = ""; m.note = "";
      setMsg(m);
      try {
        const got = await api.post(`${apiPath(id)}/send`, { kind: m.kind, text, comments: m.comments, ...(m.stamp ? { stamp: m.stamp } : {}) });
        st.sent = { at: Date.now() / 1000, kind: m.kind, state: String(got.state || "sent"), session: typeof got.session === "string" ? got.session : "", to: m.to };
        st.msg = null;
        if (document.activeElement && sheetBox.contains(document.activeElement)) document.activeElement.blur();  // else the redraw waits on the field
        letGo();
        await loadRec(id);
        repaint();
        const said = sheetBox.querySelector(".or-said, [data-said=failed], [data-said=unsure]");
        if (said) said.focus();
      } catch (e) {
        m.sending = false;
        if (e.status === 409 && e.data && e.data.changed) {
          // Changed since the message was opened: the words stay, the message is asked again, nothing is resent.
          m.note = "This pull request changed while you wrote. Read the message again, then send.";
          await refreshMsg(true);
        } else m.err = e.off ? "Pull requests is switched off." : e.message;
        setMsg(m); letGo(); paintSheet(); if (m.area) m.area.focus();
      }
    };
    // "To the Coder that built this, through …": the recipient in bold, the rest as the server wrote it.
    const toLine = (text) => { const m = String(text).match(/^(To )(.+?)([,.:;].*)?$/); return m ? [m[1], hk("b", {}, m[2]), m[3] || ""] : String(text); };
    const msgStep = (r) => {
      const m = st.msg;
      if (!m.busy && m.to && !toParts(m.to).canSend) return hk("div", { class: "pr-msg", role: "group", "aria-label": "Nothing can be sent" },
        hk("p", { class: "or-warn", "data-said": "cant-send", tabindex: "-1", onkeydown: (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel(); } } }, icon("warn"), hk("span", {}, toParts(m.to).text || "Nothing can be sent for it now.")),
        hk("div", { class: "hm-acts" }, hk("button", { type: "button", class: "btn big", "data-key": "cancel", onclick: cancel }, "Cancel")));
      if (m.busy) return hk("div", { class: "pr-msg", "aria-busy": "true" }, hk("span", { class: "sr-only" }, "Writing the message"), hk("span", { class: "skel", style: "--w:62%;margin:0" }), hk("span", { class: "skel", style: "--w:100%;height:96px;margin:0" }));
      if (!m.area) return hk("div", { class: "pr-msg" }, hk("div", { class: "fail-line", role: "alert" }, hk("span", {}, `The message didn't load: ${lowerLead(m.err)}`), hk("button", { type: "button", class: "btn", onclick: () => openMsg(m.kind) }, "Try again"), hk("button", { type: "button", class: "btn quiet", "data-key": "cancel", onclick: cancel }, "Cancel")));
      const t = toParts(m.to), offline = r.said === "offline";
      return hk("div", { class: "pr-msg", role: "group", "aria-label": "The message that will be sent" },
        hk("p", { class: "to" }, toLine(t.text || "To the session that made this pull request."), t.claude === false ? " Claude isn't running in that window." : ""),
        hk("label", { class: "sr-only", for: m.area.id }, "Your message"), m.area,
        (setMsg(m), m.attEl), m.noteEl,
        hk("div", { class: "hm-acts" },
          m.sendEl,
          hk("button", { type: "button", class: "btn big", "data-key": "cancel", onclick: cancel }, "Cancel")),
        offline ? hk("p", { class: "or-note" }, "It will be sent when the hub can reach the session.") : null);
    };
    const sentLine = (r) => {
      // What the record says of the last request, once it has it; the press's own answer only until then.
      const kept = inHand(r), s = kept && (!st.sent || (Number(kept.at) || 0) >= st.sent.at - 5) ? kept : st.sent || kept;
      if (!s) return null;
      if (unsure(s)) return hk("div", { class: "or-warn", role: "status", tabindex: "-1", "data-said": "unsure" }, icon("warn"),
        hk("span", {}, `Not confirmed, ${K.clock(Number(s.at) || 0)}. The hub lost track of this request before it saw it arrive, so it can't say whether it reached the session. `,
          r.state === "open" && !r.stopped ? hk("button", { type: "button", class: "rv-link", "data-key": "try-again", onclick: () => { st.sent = null; st.retry = Number(s.at) || 0; openMsg(s.kind || "fix"); } }, "Try again") : null));
      if (s.state === "failed") return hk("div", { class: "or-warn", role: "status", tabindex: "-1", "data-said": "failed" }, icon("warn"),
        hk("span", {}, `Not sent ${K.clock(Number(s.at) || 0)}. ${String(s.why || "The session wasn't ready.")} `,
          r.state === "open" && !r.stopped ? hk("button", { type: "button", class: "rv-link", "data-key": "try-again", onclick: () => { st.sent = null; st.retry = Number(s.at) || 0; openMsg(s.kind || "fix"); } }, "Try again") : null));
      if (st.retry && (Number(s.at) || 0) <= st.retry) return null;
      const at = Number(s.at) || 0, sess = s.session || "", to = typeof s.to === "string" ? s.to : toParts(s.to).text;
      const what = s.state === "queued" ? "The session isn't ready yet: your words go to it as soon as it is."
        : s.state === "started-new" ? `A new ${s.kind === "review" ? "Reviewer" : toParts(s.to).how === "new-role" ? toParts(s.to).name || "session" : "session"} started on the branch with the brief, the diff and this pull request's history.`
        : to || (s.kind === "review" ? "A fresh Reviewer started. It reports to you and posts nothing on GitHub." : "It went to the session that made this pull request.");
      return hk("p", { class: "or-said", role: "status", tabindex: "-1", "data-said": s.state === "queued" ? "queued" : "sent" }, s.state === "queued" ? rowOrb("working", 14) : icon("check"),
        hk("span", {}, `${s.state === "queued" ? "Waiting to send, since" : "Sent"} ${K.clock(at)}. ${what} `, sess && /^[a-f0-9]{8}$/.test(sess) && session(sess) ? hk("a", { class: "rv-link", href: `#/s/${sess}`, "data-key": "open-session" }, "Open session") : null));
    };
    // The request in hand (waiting to send, or its session at work) puts the buttons away; otherwise the Sent line stays
    // as what was done, and the buttons are back under it (decision 120).
    const QUEUED_MOST = 120;  // a request queued longer than this no longer holds the buttons back
    const fresh = (q) => !!q && q.state === "queued" && Date.now() / 1000 - (Number(q.at) || 0) < QUEUED_MOST;
    const inHandNow = (r) => { const k = inHand(r); return fresh(k) || (!k && fresh(st.sent)) || waitsOf(r).for === "agent"; };
    const acts = (r, ...buttons) => {
      if (st.msg) return msgStep(r);
      const said = sentLine(r);
      if (said && inHandNow(r)) return said;
      return said ? [said, hk("div", { class: "hm-acts" }, buttons)] : hk("div", { class: "hm-acts" }, buttons);
    };
    const ghButton = (r) => githubLink(r, { class: "btn quiet big", "data-key": "github-sheet" }, "Open on GitHub", icon("external"));
    // Words typed into a message for a pull request that was finished underneath: never lost without a word.
    const unsent = () => st.msg && st.msg.area && st.msg.area.value.trim() ? hk("div", { class: "or-warn pr-unsent", role: "alert", "data-said": "unsent" }, icon("warn"),
      hk("span", {}, `${st.msg.err || "It was finished on GitHub while you wrote, so nothing was sent."} Your words, not sent:`), hk("pre", { class: "txt", tabindex: "0" }, st.msg.area.value)) : null;
    // Under the leading sheet, one quiet line for each other thing that waits, each opening its own message.
    const alsoLines = (r, lead) => {
      if (st.msg) return null;
      const items = [], cm = openComments(r).length, by = [...new Set((r.reviews || []).filter((v) => v.state === "changes").map((v) => String(v.by || "someone")))];
      if (lead !== "conflicts" && r.conflict) items.push(["it has a conflict with its base", "Resolve conflicts", "also-conflicts", () => openMsg("conflicts", "also-conflicts")]);
      const failed = failedChecks(r).length;
      if (lead !== "fix" && failed) items.push([failed === 1 ? "a check failed" : `${failed} checks failed`, "Fix checks", "also-fix", () => openMsg("fix", "also-fix")]);
      // The comments are shown to tick before anything is sent: their sheet leads (decision 126), never a message.
      if (lead !== "comments" && cm) items.push([`${plural(cm, "comment")} ${cm === 1 ? "is" : "are"} open`, "Show them", "also-comments", () => {
        st.lead = "comments"; paintSheet();
        const h = sheetBox.querySelector("#pr-sheet-h"); if (h) { h.setAttribute("tabindex", "-1"); h.focus(); }
      }]);
      if (by.length) items.push([`${by.join(" and ")} asked for changes`, "Review", "also-review", () => openMsg("review", "also-review")]);
      return items.length ? hk("div", { class: "pr-also" }, items.map(([words, label, key, run]) => hk("p", { class: "or-note" }, `Also: ${words} · `, hk("button", { type: "button", class: "rv-link", "data-key": key, onclick: run }, label)))) : null;
    };
    const sheetOf = (r) => {
      if (r.said === "not-found") return null;
      if (r.state === "merged") {
        const checks = r.checks || [], passed = checks.filter((c) => c.state === "passed").length;
        const s = r.sessions && r.sessions.map((sid) => session(sid)).find(Boolean), tree = s && s.tree;
        return hk("section", { class: "rv-sheet pr-sheet", "aria-labelledby": "pr-sheet-h" }, unsent(),
          hk("p", { class: "k" }, checks.length ? [checkSquares(checks), checks.length === passed ? (checks.length === 2 ? "Both checks passed" : checks.length === 1 ? "Its check passed" : `All ${plural(checks.length, "check")} passed`) : `${passed} of ${plural(checks.length, "check")} passed`] : null, waitsOf(r).since ? `${checks.length ? " · " : ""}merged ${K.atClock(waitsOf(r).since)}` : null),
          hk("h2", { id: "pr-sheet-h" }, tree ? "The checkout is still on this Mac" : "Nothing is left to do here"),
          tree ? hk("p", { class: "or-note" }, hk("code", {}, String(tree.path || tree.folder || tree)), ". The branch stays on GitHub either way. Remove it from the project's checkouts: ", hk("a", { class: "rv-link", href: `#/p/${P_(r.project)}`, "data-key": "project" }, `open ${projectOf(r.project).display}`))
            : hk("p", { class: "or-note" }, "The branch stays on GitHub. The hub keeps this pull request in History, with what happened."));
      }
      if (r.state === "closed") {
        const said = st.whySaid || (r.why ? (r.why.reason === "skip" ? "You skipped saying why." : `You said why: ${lowerLead(whyWord(r.why.reason))}${r.why.words ? `. ${q(r.why.words)}` : "."}`) : "");
        if (said) return hk("section", { class: "rv-sheet pr-sheet", "aria-labelledby": "pr-sheet-h" }, unsent(), hk("h2", { id: "pr-sheet-h", class: "sr-only" }, "Why it was closed"), hk("p", { class: "or-said", role: "status", tabindex: "-1", "data-said": "why" }, icon("check"), hk("span", {}, `${said} It is kept as evidence, so the roles can learn from it.`)));
        const words = hk("input", { class: "inp", type: "text", "aria-label": "In your own words, if you like", placeholder: "In your own words, if you like", "data-key": "why-words", value: st.why.words, oninput: (e) => { st.why.words = e.currentTarget.value; save.disabled = !st.why.reason; } });
        const save = hk("button", { type: "button", class: "btn primary big", "data-key": "why-save", disabled: !st.why.reason, onclick: () => saveWhy(false) }, "Save");
        const chips = hk("div", { class: "pr-why", role: "group", "aria-label": "Why it was closed" }, WHY.map(([w, label]) => hk("button", { type: "button", "aria-pressed": st.why.reason === w ? "true" : "false", "data-key": `why:${w}`,
          onclick: (e) => { st.why.reason = st.why.reason === w ? "" : w; chips.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", b === e.currentTarget && st.why.reason ? "true" : "false")); save.disabled = !st.why.reason; } }, label)));
        return hk("section", { class: "rv-sheet pr-sheet", "aria-labelledby": "pr-sheet-h" }, unsent(), hk("h2", { id: "pr-sheet-h" }, "Why was it closed?"),
          hk("p", { class: "or-note" }, "One tap. It is kept as evidence, so the roles can learn from it. You can skip this."), chips, words,
          hk("div", { class: "hm-acts" }, save, hk("button", { type: "button", class: "btn quiet big", "data-key": "why-skip", onclick: () => saveWhy(true) }, "Skip")));
      }
      if (r.stopped && r.not_yours) {
        const said = [...(r.events || [])].reverse().find((e) => e.kind === "not-yours");
        return hk("section", { class: "rv-sheet pr-sheet", "aria-labelledby": "pr-sheet-h" }, hk("h2", { id: "pr-sheet-h" }, "Set aside, not followed"),
          hk("p", { class: "or-note", dir: "auto", "data-said": "not-yours" }, said ? String(said.text) : `Opened by ${r.not_yours}, not by you: the session only looked at it, so the hub doesn't follow it.`),
          hk("div", { class: "hm-acts" }, hk("button", { type: "button", class: "btn big", "data-key": "follow-again", onclick: () => setTracking(true) }, "Follow it anyway")));
      }
      if (r.stopped) return hk("section", { class: "rv-sheet pr-sheet", "aria-labelledby": "pr-sheet-h" }, hk("h2", { id: "pr-sheet-h" }, "Not tracked"),
        hk("p", { class: "or-note" }, `You stopped tracking it ${K.atClock(r.stopped)}. The hub asks GitHub nothing about it, and it pings for nothing.`),
        hk("div", { class: "hm-acts" }, hk("button", { type: "button", class: "btn primary big", "data-key": "follow-again", onclick: () => setTracking(true) }, "Follow it again")));
      if (r.said === "not-checked") return hk("section", { class: "rv-sheet pr-sheet", "aria-labelledby": "pr-sheet-h" },
        hk("h2", { id: "pr-sheet-h" }, "GitHub hasn't answered about this pull request yet"),
        hk("p", { class: "or-note" }, `${secs(r.first_seen) ? `It was added at ${K.clock(secs(r.first_seen))}. ` : ""}Nothing is known about it until GitHub answers.`),
        hk("div", { class: "hm-acts" }, hk("button", { type: "button", class: "btn primary big", "data-key": "check-sheet", onclick: (e) => checkNow(id, e.currentTarget) }, "Check now"), ghButton(r)));
      const failed = failedChecks(r), comments = openComments(r);
      if (failed.length && !(st.lead === "comments" && comments.length)) {
        const c = failed[0];
        return hk("section", { class: "rv-sheet pr-sheet", "aria-labelledby": "pr-sheet-h" },
          hk("p", { class: "k" }, hk("span", { class: "tag warn" }, "Failed check"), hk("code", {}, checkName(c, r)), failed.length > 1 ? hk("span", {}, `and ${failed.length - 1} more`) : null),
          hk("h2", { id: "pr-sheet-h", dir: "auto" }, String(c.said || c.summary || `${checkName(c, r)} failed`)),
          c.log ? logFigure(c, r) : hk("p", { class: "or-note", "data-said": "no-log" }, c.cancelled ? "It was cancelled, so it left no log of a failure."
            : Number(c.log_tries || 0) < 3 ? "GitHub hasn't given its log yet. The hub asks for it again on its next passes." : "The check left no log the hub could read. Open it on GitHub to see why."),
          acts(r, hk("button", { type: "button", class: "btn primary big", "data-key": "fix", onclick: () => openMsg("fix") }, "Fix checks"), ghButton(r)),
          st.msg || sentLine(r) ? null : hk("p", { class: "or-note" }, `Fix checks shows you the message first. ${NOTE_SENT}`), alsoLines(r, "fix"));
      }
      if (r.conflict && !(st.lead === "comments" && comments.length)) return hk("section", { class: "rv-sheet pr-sheet", "aria-labelledby": "pr-sheet-h" },
        hk("p", { class: "k" }, hk("span", { class: "tag warn" }, "Conflict"), r.base ? hk("code", {}, String(r.base)) : null),
        hk("h2", { id: "pr-sheet-h" }, "It conflicts with its base, so it can't be merged as it is"),
        acts(r, hk("button", { type: "button", class: "btn primary big", "data-key": "resolve", onclick: () => openMsg("conflicts") }, "Resolve conflicts"), ghButton(r)),
        st.msg || sentLine(r) ? null : hk("p", { class: "or-note" }, `You read the message before it goes. The agent may push to this branch; it doesn't force-push. ${NOTE_SENT}`), alsoLines(r, "conflicts"));
      if (comments.length) {
        const ticked = comments.filter(tickOf).length;
        const address = hk("button", { type: "button", class: "btn primary big", "data-key": "address", disabled: !ticked, onclick: () => openMsg("comments") }, ticked ? `Address ${plural(ticked, "comment")}` : "Tick a comment to address it");
        const onTick = (cid, v) => {
          st.ticks[String(cid)] = v;
          const k = comments.filter(tickOf).length;
          address.disabled = !k;
          K.text(address, k ? `Address ${plural(k, "comment")}` : "Tick a comment to address it");
          if (st.msg && st.msg.kind === "comments") refreshMsg(false);
        };
        return hk("section", { class: "rv-sheet pr-sheet", "aria-labelledby": "pr-sheet-h" },
          hk("p", { class: "k" }, `${plural(comments.length, "open comment")} · tick the ones to send`),
          hk("h2", { id: "pr-sheet-h", tabindex: "-1" }, "Address the comments you tick"),
          hk("div", { class: "pr-cms" }, comments.map((c) => commentEl(c, tickOf(c), onTick))),
          acts(r, address, hk("button", { type: "button", class: "btn big", "data-key": "review", onclick: () => openMsg("review") }, "Review"), ghButton(r)),
          st.msg || sentLine(r) ? null : hk("p", { class: "or-note" }, "You read the message before it goes. The agent may push to this branch. It doesn't reply to people unless you ask."),
          st.lead === "comments" ? alsoLines(r, "comments") : null);
      }
      const changes = (r.reviews || []).filter((v) => v.state === "changes"), approved = waitsOf(r).for === "you" && /approved/.test(waitsOf(r).why || "");
      if (changes.length || approved) {
        const by = (changes.length ? changes : (r.reviews || []).filter((v) => v.state === "approved")).map((v) => String(v.by || "someone"));
        return hk("section", { class: "rv-sheet pr-sheet", "aria-labelledby": "pr-sheet-h" },
          hk("p", { class: "k" }, hk("span", { class: `tag${changes.length ? " warn" : ""}` }, changes.length ? "Changes asked for" : "Approved")),
          hk("h2", { id: "pr-sheet-h", dir: "auto" }, changes.length ? `${[...new Set(by)].join(" and ")} asked for changes` : `Approved by ${[...new Set(by)].join(" and ")}`),
          changes.length ? hk("p", { class: "or-note" }, "What they asked for is in their review on GitHub. A comment left on a line shows here, to tick and send.") : null,
          acts(r, githubLink(r, { class: "btn primary big", "data-key": "github-sheet" }, "Open on GitHub", icon("external")), hk("button", { type: "button", class: "btn big", "data-key": "review", onclick: () => openMsg("review") }, "Review")),
          st.msg || sentLine(r) ? null : hk("p", { class: "or-note" }, changes.length ? "Review starts a fresh Reviewer that reports to you. It posts nothing on GitHub." : "The hub never merges. Review starts a fresh Reviewer that reports to you; it posts nothing on GitHub."));
      }
      const w = waitsOf(r), head = w.for === "reviewer" ? "Nothing to do until a reviewer looks" : w.for === "checks" ? "Its checks are running" : w.for === "agent" ? "An agent is at work on it" : r.draft ? "It is a draft" : "Nothing waits for you";
      return hk("section", { class: "rv-sheet pr-sheet", "aria-labelledby": "pr-sheet-h" },
        hk("p", { class: "k" }, waitsText(r)), hk("h2", { id: "pr-sheet-h" }, head),
        acts(r, hk("button", { type: "button", class: "btn big", "data-key": "review", onclick: () => openMsg("review") }, "Review"), ghButton(r)),
        st.msg || sentLine(r) ? null : hk("p", { class: "or-note" }, "Review starts a fresh Reviewer that reports to you. It posts nothing on GitHub."));
    };
    const checkSquares = (checks) => hk("span", { class: "pr-dots", role: "img", "aria-label": `${checks.filter((c) => c.state === "passed").length} of ${plural(checks.length, "check")} passed` }, checks.slice(0, 12).map((c) => hk("i", { class: c.state === "failed" ? "bad" : c.state === "running" ? "run" : "" })));
    const saveWhy = async (skip) => {
      if (st.whyBusy) return;
      st.whyBusy = true;
      try {
        // The server takes a reason from its list (hub_prs.WHY); words go with a chip, so Save waits for one.
        await api.post(`${apiPath(id)}/why`, skip ? { reason: "skip", words: "" } : { reason: st.why.reason, words: st.why.words.trim() });
        st.whySaid = skip ? "You skipped saying why." : `You said why: ${lowerLead(whyWord(st.why.reason))}${st.why.words.trim() ? `. ${q(st.why.words.trim())}` : "."}`;
        await loadRec(id);
      } catch (e) { if (!e.off) toast(e.message); }
      st.whyBusy = false;
      repaint();
      const said = sheetBox.querySelector(".or-said");
      if (said) said.focus();
    };
    const setTracking = async (follow) => {
      try {
        await api.post(`${apiPath(id)}/${follow ? "follow" : "stop"}`, {});
        st.stopped = follow ? null : { at: Date.now() / 1000 };
        await loadRec(id);
      } catch (e) { if (!e.off) toast(e.message); }
      loadList("");
      repaint();
      const back = facts.querySelector(follow ? '[data-key="stop"]' : '[data-key="undo-stop"]');
      if (back) back.focus();
    };
    const followIt = async () => {
      st.followBusy = true; st.followErr = "";
      paint();
      const [host, owner, repo] = partsOf(id);
      try { await api.post("/api/prs", { url: `https://${host}/${owner}/${repo}/pull/${n}` }); await loadRec(id); } catch (e) { st.followErr = e.off ? "" : e.message; }
      st.followBusy = false;
      repaint();
    };

    const drawHead = (r, f) => {
      if (!r) {
        if (f.status === 404) { K.text(line, "That pull request isn't followed here."); fill(titleBox); fill(failBox); return; }
        if (f.err) { K.text(line, "This pull request didn't load."); fill(titleBox); fill(failBox, hk("div", { class: "fail-line", role: "alert" }, hk("span", {}, lowerLead(f.err)), hk("button", { type: "button", class: "btn", "data-key": "retry", onclick: () => loadRec(id, paint) }, "Try again"))); return; }
        fill(line, hk("span", { class: "skel", style: "--w:40%;height:28px;margin:0" }));
        fill(titleBox, hk("span", { class: "skel", style: "--w:62%;margin:0" }));
        return;
      }
      K.text(line, stateLine(r));
      const p = projectOf(r.project);
      fill(titleBox, hk("b", { dir: "auto" }, String(r.title || `Pull request #${n}`)), hk("span", { class: "pr-proj" }, p.name ? [mark(p, 15), p.display] : "No project here"), hk("span", { class: "pr-n" }, `${r.owner && r.repo ? `${r.owner}/${r.repo} ` : ""}#${numberOf(r)}`), r.draft ? hk("span", { class: "tag" }, "Draft") : null);
      const ghSaid = ["offline", "signed-out", "no-gh", "no-access"].includes(r.said) ? r.said : r.gh && ["signed-out", "no-gh"].includes(r.gh.said) ? r.gh.said : "";
      fill(failBox, r.state === "open" && !r.stopped && ghSaid ? ghLine({ said: ghSaid, at: r.answered_at }, { id, host: r.host || partsOf(id)[0] }) : null);
      failBox.hidden = !failBox.firstChild;
    };
    const drawSheet = (r, f) => {
      if (!r) {
        if (f.status === 404) {
          fill(sheetBox, hk("div", { class: "empty" }, hk("b", {}, whole ? `Nothing here follows #${n} of ${partsOf(id)[1]}/${partsOf(id)[2]}` : "That address names no pull request"),
            whole ? "Follow it, and the hub keeps it here until it is merged or closed. It asks GitHub about it from then on." : null,
            hk("div", { class: "hm-acts" }, whole ? hk("button", { type: "button", class: "btn primary", "data-key": "follow-it", "aria-busy": st.followBusy ? "true" : null, onclick: followIt }, "Follow it") : null, hk("a", { class: "btn", href: "#/prs", "data-key": "all-prs" }, "All pull requests")),
            st.followErr ? hk("p", { class: "or-warn", role: "alert" }, icon("warn"), hk("span", {}, st.followErr)) : null));
          return;
        }
        fill(sheetBox, f.err ? null : hk("div", { "aria-busy": "true" }, hk("span", { class: "sr-only" }, "Loading the pull request"), hk("span", { class: "skel", style: "--w:100%;height:180px;margin:24px 0 0" })));
        return;
      }
      const s = sheetOf(r);
      if (r.said === "not-found") { fill(sheetBox, hk("div", { class: "empty" }, hk("b", {}, "GitHub doesn't know this pull request any more"), "It may have been deleted, or the repository made private. Nothing is guessed: it stays in History as it was last seen.")); return; }
      // The message's field is one element for as long as the message is open, so a redraw never empties it.
      fill(sheetBox, s);
    };
    const drawChecks = (r) => {
      const checks = r ? [...(r.checks || [])].sort((a, b) => ({ failed: 0, running: 1, passed: 2 }[a.state] ?? 3) - ({ failed: 0, running: 1, passed: 2 }[b.state] ?? 3)) : [];
      checksSec.hidden = !r;
      K.text(checksN, checks.length ? String(checks.length) : "");
      fill(checksBox, checks.length ? checks.map((c) => checkEl(c, checks.filter((x) => x.name === c.name).length > 1)) : r ? hk("p", { class: "or-note", role: "listitem" }, r.state === "open" ? "No check has run on it yet." : "No check ran on it.") : null);
    };
    const drawTl = (r) => { tlSec.hidden = !r || !(r.events || []).length; fill(tlBox, r ? timeline(r) : null); };
    const drawFacts = (r) => {
      aside.hidden = !r;
      if (!r) { fill(facts); return; }
      const sessions = (r.sessions || []).filter((x) => typeof x === "string"), s = sessions.map((x) => session(x)).find(Boolean), sid = s ? s.id : sessions[0];
      const mb = r.made_by && typeof r.made_by === "object" ? r.made_by : {}, sTitle = s ? bareTitle(s) : String(mb.title || ""), sAlive = s ? s.alive : !!mb.alive;
      const madeBy = r.found === "link" ? [hk("span", {}, "You added it by its link")]
        : !r.role && sid && !(s || (mb.session === sid && !mb.gone)) ? [hk("span", {}, "A session the hub no longer has")]
        : [r.role ? roleMark(r.role, 15) : null, hk("span", {}, r.role ? `${roleName(r.role)}${r.role_version ? `, version ${r.role_version}` : ""}` : "A session"),
          sid && (s || (mb.session === sid && !mb.gone)) ? hk("small", {}, "in ", hk("a", { class: "rv-link", href: `#/s/${sid}`, "data-key": "made-in" }, sTitle || "its session"), sAlive ? "" : " · session closed")
            : sid ? hk("small", {}, "in a session the hub no longer has") : null];
      const tracking = r.state !== "open" ? [hk("span", {}, "Finished. Kept in History.")]
        : r.said === "not-found" ? [hk("span", {}, "Nothing is asked about it: GitHub doesn't know it."), hk("small", {}, "It stays in History as it was last seen.")]
        : r.stopped ? [hk("span", {}, `Stopped ${K.atClock(r.stopped)}.`), " ", hk("button", { type: "button", class: "rv-link", "data-key": "undo-stop", onclick: () => setTracking(true) }, "Undo"), hk("small", {}, "It asks GitHub nothing until you follow it again.")]
        : [hk("button", { type: "button", class: "rv-link", "data-key": "stop", onclick: () => setTracking(false) }, "Stop tracking"), hk("small", {}, "Asks nothing, and can be undone.")];
      const brief = r.brief ? (/^[a-f0-9]{12}$/.test(String(r.brief)) ? hk("a", { class: "rv-link", href: `#/brief/${r.brief}`, "data-key": "brief" }, "The brief it came from") : hk("span", {}, String(r.brief))) : null;
      fill(facts,
        hk("div", {}, hk("dt", {}, "Made by"), hk("dd", { class: "pr-made" }, madeBy)),
        brief ? hk("div", {}, hk("dt", {}, "From the brief"), hk("dd", {}, brief)) : null,
        r.branch ? hk("div", {}, hk("dt", {}, "Branch"), hk("dd", {}, hk("code", { class: "pr-branch" }, String(r.branch)), r.base ? hk("small", {}, "into ", hk("code", {}, String(r.base))) : null)) : null,
        hk("div", {}, hk("dt", {}, "GitHub last answered"), hk("dd", {}, hk("span", { class: "mono" }, r.answered_at ? K.clock(r.answered_at) : "Not yet"), r.state === "open" && !r.stopped && r.said !== "not-found" ? [" ", hk("button", { type: "button", class: "rv-link", "data-key": "check", onclick: (e) => checkNow(id, e.currentTarget) }, "Check now")] : null)),
        hk("div", {}, hk("dt", {}, "Tracking"), hk("dd", {}, tracking)),
        r.pings && typeof r.pings === "object" && r.state === "open" && !r.stopped && r.said !== "not-found" ? hk("div", {}, hk("dt", {}, "Pings"), hk("dd", { "data-said": "pings" }, r.pings.to ? `Through ${String(r.pings.to)}'s notify.sh` : String(r.pings.why || "None can be sent."))) : null);
    };
    const paintSheet = () => { K.forget("pr:sheet"); paint(); };
    const paint = () => {
      if (st.left || page !== mine) return;
      const f = F.rec[id] || { data: null, err: "", status: 0 }, r = f.data;
      top(r);
      const said = r && (inHand(r) || st.sent), known = !!(said && said.session && typeof session === "function" && session(said.session));
      const local = { lead: st.lead, msg: st.msg && [st.msg.kind, st.msg.busy, st.msg.err, !!st.msg.area, st.msg.sending, JSON.stringify(st.msg.to)], sent: st.sent, why: st.whySaid, follow: [st.followBusy, st.followErr], known };
      K.redrawIfChanged("pr:head", { r: r && [r.owner, r.repo, r.gh, r.not_yours, r.title, r.state, r.stopped, r.said, r.answered_at, waitsOf(r), r.checks, r.comments, r.reviews, r.conflict, r.requests, r.events, r.draft, r.project], err: f.err, status: f.status }, () => drawHead(r, f), failBox);
      // A redraw that replaces the focused line (the Sent line, a notice) puts the focus on its new copy, not the page.
      K.redrawIfChanged("pr:sheet", { r, err: f.err, status: f.status, local }, () => {
        const a = document.activeElement, said = a && sheetBox.contains(a) && a.dataset && a.dataset.said;
        drawSheet(r, f);
        if (said && !sheetBox.contains(document.activeElement)) { const n = sheetBox.querySelector(`[data-said="${said}"]`) || sheetBox.querySelector(".or-said, [data-said=failed], [data-said=unsure]"); if (n) n.focus(); }
      }, sheetBox);
      K.redrawIfChanged("pr:checks", r && r.checks, () => drawChecks(r), checksSec);
      K.redrawIfChanged("pr:tl", r && r.events, () => drawTl(r), tlSec);
      K.redrawIfChanged("pr:facts", { r: r && [r.pings, r.made_by, r.role, r.role_version, r.sessions, r.found, r.brief, r.branch, r.base, r.answered_at, r.state, r.stopped], s: r && (r.sessions || []).map((x) => { const s = session(x); return s ? [s.title, s.alive] : null; }) }, () => drawFacts(r), aside);
      const m = st.msg;
      if (m && m.area && !m.refreshing && !m.sending && r && r.state === "open" && m.sig !== undefined && msgSig(r) !== m.sig) { m.sig = msgSig(r); refreshMsg(false); }
      const want = K.own(wanted, id);
      if (r && want && r.state === "open" && !r.stopped) { delete wanted[id]; openMsg(want); }
    };
    bind([], {});
    paint();
    loadRec(id, paint);
    timer = setInterval(() => { if (!document.hidden && !(st.msg && st.msg.sending)) loadRec(id, paint); }, 4000);
    page.update = paint;
    page.leave = () => { st.left = true; clearInterval(timer); ["head", "sheet", "checks", "tl", "facts"].forEach((k) => K.forget(`pr:${k}`)); };
  };

  // ── A page of this feature: #/prs, #/prs/<project>, #/pr/… ──
  // Before the settings answer: a calm page that asks nothing, drawn again once when they do (app.js renders on
  // hub:settings; with the switch off its route() is Home's, as for any address it doesn't know).
  const pageOf = (r) => {
    if (!on()) {
      setTop([tail(r.name === "pr" ? "Pull request" : "Pull requests")]);
      view.append(hk("div", { class: "rv-page pr-wait", "aria-busy": "true" }, hk("span", { class: "sr-only" }, "Loading"), hk("span", { class: "skel", style: "--w:36%;height:28px;margin:0 0 24px" }), skeletons()));
      return;
    }
    if (r.name === "prs") return listPage(r.rest[0] || "");
    const id = idOf(r.rest);
    if (!id) {
      setTop([hk("a", { class: "crumb", href: "#/prs" }, hk("span", { class: "t" }, "Pull requests")), tail("Not found")]);
      view.append(hk("div", { class: "rv-page pr-page" }, hk("h2", { class: "rv-line" }, "That pull request isn't followed here."), hk("div", { class: "empty" }, hk("b", {}, "That address names no pull request"), hk("div", { class: "hm-acts" }, hk("a", { class: "btn", href: "#/prs", "data-key": "all-prs" }, "All pull requests")))));
      return;
    }
    return recPage(id, true);
  };
  // app.js's route(): the address of a page here, while the switch is on or not yet known; null otherwise.
  const routeOf = (parts) => (parts[0] === "prs" || parts[0] === "pr") && K.featureOn("prs") !== false ? { name: parts[0], rest: parts.slice(1) } : null;

  // ── The session panel's tab: its pull requests, the first that waits for you in full ──
  const panelLive = new Set();
  const panelBody = (s) => {
    const box = hk("div", { class: "pr-panel" });
    let left = false;
    const rowsOf = () => (session(s.id) || s).prs || [];
    const pick = () => { const rows = rowsOf(); return rows.find(youWait) || rows.find((r) => r.state === "open") || rows[0]; };
    const draw = () => {
      if (left) return;
      const rows = rowsOf(), one = pick();
      if (!one) { fill(box, hk("p", { class: "or-note" }, "This session has no pull request.")); return; }
      const f = F.rec[one.id], r = f && f.data;
      const kids = [];
      if (rows.length > 1) kids.push(hk("div", { class: "pr-panel-rows" }, rows.map((x) => prRow(x, {}))));
      kids.push(hk("p", { class: "pr-n" }, `#${numberOf(one)} · ${projectOf(one.project).display}`));
      kids.push(hk("h2", { class: "pr-panel-line" }, r ? stateLine(r) : waitsText(one)));
      if (r) {
        kids.push(hk("p", { class: "or-note", dir: "auto" }, String(r.title || ""), r.first_seen ? `. Opened ${r.role ? `by the ${roleName(r.role)} ` : ""}${K.atClock(r.first_seen)}.` : "."));
        const checks = [...(r.checks || [])].sort((a, b) => ({ failed: 0, running: 1, passed: 2 }[a.state] ?? 3) - ({ failed: 0, running: 1, passed: 2 }[b.state] ?? 3));
        kids.push(hk("section", { class: "rv-sec pr-panel-sec" }, hk("header", {}, hk("h2", {}, "Checks"), hk("span", { class: "n" }, checks.length ? String(checks.length) : "")), checks.length ? hk("div", { role: "list" }, checks.map((c) => checkEl(c, checks.filter((x) => x.name === c.name).length > 1))) : hk("p", { class: "or-note" }, "None yet.")));
        const cms = openComments(r);
        kids.push(hk("section", { class: "rv-sec pr-panel-sec" }, hk("header", {}, hk("h2", {}, "Comments"), hk("span", { class: "n" }, cms.length ? String(cms.length) : "")),
          cms.length ? cms.slice(0, 6).map((c) => hk("div", { class: "pr-panel-cm" }, hk("span", { class: "who" }, hk("b", {}, String(c.by || "")), c.can_write ? null : hk("span", { class: "tag warn" }, "No write access"), c.file ? hk("code", {}, `${c.file}${c.line ? `:${c.line}` : ""}`) : null), hk("span", { class: "words", dir: "auto" }, String(c.words || ""))))
            : hk("p", { class: "or-note" }, "None open. Open comments show here beside their code.")));
        const failed = failedChecks(r).length && r.state === "open" && !r.stopped;
        kids.push(hk("div", { class: "hm-acts pr-panel-acts" },
          failed ? hk("button", { type: "button", class: "btn primary", "data-key": "panel-fix", onclick: () => { wanted[one.id] = "fix"; go(addrOf(one)); } }, "Fix checks") : null,
          r.state === "open" && !r.stopped ? hk("button", { type: "button", class: "btn", "data-key": "panel-review", onclick: () => { wanted[one.id] = "review"; go(addrOf(one)); } }, "Review") : null,
          hk("a", { class: "btn", href: addrOf(one), "data-key": "panel-page" }, "Open its page")));
        if (r.state === "open" && !r.stopped) kids.push(hk("p", { class: "or-note" }, "Fix checks and Review show you the message first. Review starts a fresh Reviewer that reports to you. It posts nothing on GitHub."));
      } else if (f && f.err) kids.push(hk("p", { class: "or-note" }, lowerLead(f.err)));
      else kids.push(hk("div", { "aria-busy": "true" }, hk("span", { class: "skel", style: "--w:80%" }), hk("span", { class: "skel", style: "--w:60%" })));
      fill(box, kids);
    };
    const refresh = () => { const one = pick(); if (!one || !box.isConnected) return; loadRec(one.id, () => K.redrawIfChanged(`pr:panel:${s.id}`, [rowsOf(), F.rec[one.id] && F.rec[one.id].data], draw, box)); };
    const end = () => { left = true; clearInterval(timer); panelLive.delete(end); K.forget(`pr:panel:${s.id}`); };
    const timer = setInterval(() => { if (box.isConnected) refresh(); else if (seen) end(); }, 4000);
    let seen = false;
    requestAnimationFrame(() => { seen = true; });
    panelLive.add(end);
    draw();
    refresh();
    return box;
  };
  if (typeof addPanel === "function") addPanel({
    id: "pr", title: "Pull request", feature: "prs", order: 30,
    available: (s) => on() && !!s && Array.isArray(s.prs) && s.prs.length > 0,
    render: (s) => panelBody(s),
    leave: () => [...panelLive].forEach((end) => end()),
  });

  // ── The words of a session's sidebar line, from its /api/state row: "Done · PR #128 open" ──
  const line = (s) => {
    if (!on() || !s || !Array.isArray(s.prs) || !s.prs.length) return "";
    const r = s.prs.find(youWait) || s.prs.find((x) => x.state === "open" && !x.stopped) || s.prs[s.prs.length - 1], n = numberOf(r);
    if (youWait(r)) { const why = waitsOf(r).why; return why ? `Done · PR #${n}: ${lowerLead(why)}` : `Done · PR #${n} waits for you`; }
    if (r.state === "merged") return `Done · PR #${n} merged`;
    if (r.state === "closed") return `Done · PR #${n} closed`;
    return `Done · PR #${n} open`;
  };

  // ── Keys and Go to ──
  const palette = () => !on() ? [] : [{ text: "Pull requests", where: "Every project's", icon: "branch", keys: "g p", run: () => go("#/prs") },
    ...((allRows() || {}).open || []).filter((r) => !r.stopped).slice(0, 30).map((r) => ({ text: String(r.title || `#${numberOf(r)}`), where: `#${numberOf(r)} · ${projectOf(r.project).display}`, icon: "branch", run: () => go(addrOf(r)) }))];
  const keyGroup = () => ["Pull requests", [["g p", "Pull requests"], ["a", "On Pull requests: add one by its link"], ["⌘↵", "Send the message you read"], ["esc", "Cancel the message"]]];
  const chord = () => { if (on()) go("#/prs"); };

  // A switch turned off forgets what was asked; turned on, the list is asked for again by whatever shows it.
  window.addEventListener("hub:settings", () => { if (K.featureOn("prs") === false) { F.list = K.bag(); F.rec = K.bag(); stateSig = ""; } });

  // Whether Home shows its Pull requests section now (its key hint names 4 then).
  const homeShown = () => !!document.querySelector(".pr-home:not([hidden]) .pr-row");
  window.hubPrs = { routeOf, page: pageOf, needRows, needs, homePart, homeShown, line, palette, keyGroup, chord, on, addr, linkOf, idOf };
})();
