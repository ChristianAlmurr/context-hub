"use strict";
// Brief (#/brief): say what you want, and get the best way to ask Claude for it, with the reasons beside it.
// #/brief is where you say it, #/brief/<id> the prompt that came back, #/brief/playbook every way of working with Claude
// this Mac has. The words come from Claude (hub_brief.py), so all of them are put in as text. What a technique is, and
// whether it can lead a message, comes from the playbook. Everything sits inside one function: app.js and the other pages
// reach it through window.hubBrief (the list is at the end).
(() => {
  const PARTS = { outcome: ["Outcome", ""], done: ["Done when", "Done when:"], limits: ["Limits", "Limits:"], report: ["Report", "Report:"] };
  const KIND = { start: "Leads the prompt", line: "Adds a passage", after: "Sent afterwards", stuck: "Only if you need it", setting: "You set it", mode: "Sets the mode", setup: "You set it up once" };
  const EFFORT = { low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max" };
  const LATER = ["after", "stuck"], ASIDE = ["setting", "mode", "setup"];
  const STOP = { goal: "Or stop after 20 turns and tell me what is left." };
  // A table's own entry for a name that came from data (a role, a mark, a technique, a project): never Object.prototype's.
  const ownOf = (table, key) => typeof key === "string" && Object.prototype.hasOwnProperty.call(table, key) ? table[key] : undefined;
  const BEGIN = [  // where to begin when you don't know how: what it is, what helps to say, the words that go in the box, its drawing
    ["Something is broken", "Say what you see and what you expected", "Something is broken. What I see: … What I expected: …", "redgreen"],
    ["The same change in many places", "A new name, a new library, a new look", "Change … to … everywhere in this project.", "fan"],
    ["Something that comes back every week", "A report, a check, a tidy-up", "Every Monday, tell me …", "timeline"],
    ["Something could be better", "Say what bothers you. How to fix it can stay open", "I want … to be better. What bothers me about it: …", "tidy"],
    ["An idea that isn’t clear yet", "Claude asks you questions before it builds", "I have an idea that isn’t clear yet: … Ask me questions before you build anything.", "talk"],
  ];
  const tidy = (text) => String(text || "").trim();

  // The prompt as the rows of one document. The page draws these rows, and Copy and Start send them: `head` and `text`
  // are sent, joined by `join`; `tag` is only a note for you. A row with no text isn't sent at all.
  // `use` is the places of the techniques that count. Later messages and settings are never part of the prompt.
  const rowsOf = (b, use) => {
    const picked = b.techniques.map((t, i) => ({ ...t, i })).filter((t) => use.includes(t.i)), lead = picked.find((t) => t.kind === "start");
    const part = (key, text) => ({ key, tag: "", head: PARTS[key][1], join: " ", text });
    return [
      { key: "outcome", tag: "Outcome", lead, head: lead ? `/${lead.command}` : "", join: " ", text: [lead && tidy(lead.text), tidy(b.outcome)].filter(Boolean).join(" ") },
      ...(b.blanks || []).map((ask, i) => ({ key: `blank${i}`, tag: i ? "" : "Only you know this", blank: i, head: ask, join: "\n", text: tidy((b.known || [])[i]) })),
      ...picked.filter((t) => t.kind === "line").map((t) => ({ key: `way${t.i}`, tag: t.name, way: t.i, head: "", join: "", text: tidy(t.text) })),
      part("done", [tidy(b.done), lead && !b.noStop && ownOf(STOP, lead.id)].filter(Boolean).join(" ")), part("limits", tidy(b.limits)), part("report", tidy(b.report)),
    ];
  };
  const sent = (row) => row.text ? [row.head, row.text].filter(Boolean).join(row.join) : row.lead ? row.head : "";
  const promptOf = (b, use) => rowsOf(b, use).map(sent).filter(Boolean).join("\n\n");
  // What was typed into a row goes back to where the words came from, so another technique still gets its own.
  const put = (b, row, value) => {
    const stop = row.lead && row.lead.text ? tidy(row.lead.text) : "", end = ownOf(STOP, (b.techniques.find((t) => t.on && t.kind === "start") || {}).id);
    if (row.blank !== undefined) { b.known = b.known || []; b.known[row.blank] = value; }
    else if (row.way !== undefined) b.techniques[row.way].text = value;
    else if (row.key === "outcome" && stop) {
      const lead = b.techniques[row.lead.i], was = tidy(b.outcome);
      if (value.startsWith(tidy(lead.text))) b.outcome = value.slice(tidy(lead.text).length).replace(/^ /, "");
      else if (was && value.endsWith(was)) lead.text = value.slice(0, value.length - was.length);
      else { lead.text = ""; b.outcome = value; }
    } else if (row.key === "done" && end && !b.noStop) {
      if (value.trimEnd().endsWith(end)) b.done = value.trimEnd().slice(0, -end.length);
      else { b.done = value; b.noStop = true; }  // you took the stop out, or changed it: it doesn't come back
    } else b[row.key] = value;
  };
  const usedIn = (b, away = []) => b.techniques.map((t, i) => t.on && !away.includes(t.id) ? i : -1).filter((i) => i >= 0);
  // With an orchestrator: techniques that would do its job (hub_brief.COMPETES) are left out of the prompt, and the page
  // says why. One session brings them back as they were.
  const COMPETES = ["subagents", "teams", "workflow", "batch", "code-review", "fresh-eyes"];
  const andList = (names) => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  // A role's mark, as Settings › Roles draws it (roles.js): the starters' own cells, else cells from its name.
  const GLYPH = { orchestrator: "2,0 2,1 0,2 1,2 2,2 3,2 4,2 2,3 2,4", designer: "0,0 1,0 2,0 3,0 4,0 0,2 1,2 3,2 4,2 0,3 1,3 3,3 4,3 0,4 1,4 3,4 4,4",
    coder: "1,1 3,1 0,2 4,2 1,3 3,3 2,0 2,4", researcher: "1,0 2,0 0,1 3,1 0,2 3,2 1,3 2,3 3,3 4,4", reviewer: "4,0 4,1 3,2 0,2 2,3 1,3 1,4" };
  // Pick one is a ring with a dot, pick many the hub's square checkbox. Drawn in SVG: corners stay square everywhere else.
  const radioMark = () => { const s = h("span", { class: "br-radio", "aria-hidden": "true" }); s.innerHTML = `<svg viewBox="0 0 16 16"><circle class="ring" cx="8" cy="8" r="7.25"/><circle class="dot" cx="8" cy="8" r="3.5"/></svg>`; return s; };
  const roleMark = (id, size) => {
    const cells = ownOf(GLYPH, id) ? GLYPH[id].split(" ").map((c) => c.split(",").map(Number)) : glyphCells(id || "role");
    const tile = h("span", { class: "mark role", style: `width:${size}px;height:${size}px` });
    tile.innerHTML = `<svg viewBox="0 0 5 5" fill="currentColor" shape-rendering="crispEdges" aria-hidden="true">${cells.map(([x, y]) => `<rect x="${x}" y="${y}" width="1" height="1"/>`).join("")}</svg>`;
    return tile;
  };
  const WARN = '<path d="M8 2.5 14 13H2Z"/><path d="M8 6.5v3M8 11.2v.1"/>';
  const money = (n) => typeof n !== "number" ? "" : n < 0.005 ? "under 1¢" : n < 1 ? `${Math.round(n * 100)}¢` : `$${n.toFixed(2)}`;
  const firstOf = (text) => { const all = tidy(text).split(/(?<=[.!?:])\s+/); let out = all.shift() || ""; while (out.length < 48 && all.length) out += ` ${all.shift()}`; return out.replace(/:$/, "."); };
  const docLink = (url) => /^https:\/\/(code\.claude\.com|claude\.dev)\//.test(url || "") ? h("a", { class: "rv-link", href: url, target: "_blank", rel: "noopener noreferrer", textContent: "Read the documentation" }) : null;

  // ── the drawings ──
  // One small line drawing per way of working. They share one alphabet, so they can be read without a key: an outlined
  // square is work, a filled one is the result, an arrow is what happens next, and the figure is you. playbook.json names
  // which drawing a technique has. Every line keeps its width at any size, so one set serves the list and the detail.
  const DRAW = (() => {
    const box = (x, y, w = 20, t = 16) => `<rect x="${x}" y="${y}" width="${w}" height="${t}"/>`, full = (x, y, w = 20, t = 16) => `<rect class="f" x="${x}" y="${y}" width="${w}" height="${t}"/>`;
    const line = (d) => `<path d="${d}"/>`, dash = (d) => `<path class="d" d="${d}"/>`, dot = (x, y, r = 3) => `<circle class="f" cx="${x}" cy="${y}" r="${r}"/>`, ring = (x, y, r) => `<circle cx="${x}" cy="${y}" r="${r}"/>`;
    const to = (x, y, way = "r") => line({ r: `M${x - 5} ${y - 5}l5 5-5 5`, l: `M${x + 5} ${y - 5}l-5 5 5 5`, u: `M${x - 5} ${y + 5}l5-5 5 5`, d: `M${x - 5} ${y - 5}l5 5 5-5` }[way]);
    const go_ = (x, y, w) => line(`M${x} ${y}h${w}`) + to(x + w, y);
    const you = (x, y) => `<g class="y"><circle cx="${x}" cy="${y - 6}" r="5"/><path d="M${x - 9} ${y + 12}c0-12 18-12 18 0"/></g>`;
    const yes = (x, y) => line(`M${x} ${y}l5 5 9-11`), no = (x, y) => `<path class="n" d="M${x} ${y}l10 10M${x + 10} ${y}l-10 10"/>`;
    const eye = (x, y) => line(`M${x} ${y}q14-15 28 0q-14 15-28 0z`) + dot(x + 14, y, 3.5), page = (x, y, w = 24, t = 32) => box(x, y, w, t) + line(`M${x + 5} ${y + 9}h${w - 10}M${x + 5} ${y + 16}h${w - 10}M${x + 5} ${y + 23}h${w - 15}`);
    const win = (x, y, w, t) => box(x, y, w, t) + line(`M${x} ${y + 9}h${w}`);
    return {
      gate: box(4, 21, 26, 22) + go_(32, 32, 14) + you(60, 31) + line("M60 4v10M60 48v12") + go_(74, 32, 12) + full(90, 21, 26, 22),
      talk: you(14, 32) + go_(30, 18, 46) + line("M82 32H36") + to(34, 32, "l") + go_(30, 46, 46) + box(88, 18, 26, 28),
      levels: full(22, 42, 12, 12) + full(40, 32, 12, 22) + full(58, 20, 12, 34) + box(76, 10, 12, 44) + line("M14 54h92"),
      swap: box(10, 22, 26, 20) + full(84, 22, 26, 20) + line("M42 24h34M78 40H44") + to(78, 24) + to(42, 40, "l"),
      spike: line("M8 54h104") + [16, 32, 72, 88].map((x) => box(x, 42, 10, 12)).join("") + full(50, 8, 14, 46),
      advisor: box(38, 6, 44, 16) + dash("M28 46V24M60 46V26M92 46V24") + line("M8 52h104") + to(112, 52) + dot(28, 52) + dot(60, 52) + dot(92, 52),
      picture: box(8, 12, 44, 40) + line("M8 44l13-14 11 10 7-7 13 13") + ring(40, 23, 4) + go_(58, 32, 18) + full(84, 20, 28, 24),
      copy: full(8, 22, 24, 20) + line("M36 32h16M52 12v40M52 12h16M52 32h16M52 52h16") + to(68, 12) + to(68, 32) + to(68, 52) + box(76, 4, 24, 15) + box(76, 24, 24, 15) + box(76, 45, 24, 15),
      redgreen: box(6, 20, 26, 24) + no(14, 27) + go_(38, 32, 10) + box(54, 24, 16, 16) + go_(75, 32, 9) + box(90, 20, 26, 24) + yes(96, 33),
      until: box(6, 14, 26, 18) + go_(32, 23, 16) + line("M66 9l15 14-15 14-15-14z") + go_(81, 23, 11) + full(95, 14, 20, 18) + line("M66 37v17H19V36") + to(19, 35, "u"),
      repeat: [10, 49, 88].map((x) => full(x, 14, 22, 18)).join("") + go_(34, 23, 12) + go_(73, 23, 12) + line("M99 34v18H21V36") + to(21, 35, "u"),
      timeline: line("M6 50h104") + to(112, 50) + [20, 54, 88].map((x) => line(`M${x} 45v10M${x} 40v-8`) + full(x - 8, 14, 16, 16)).join(""),
      behind: you(16, 20) + line("M32 20h76") + to(110, 20) + dash("M40 26v20h6") + full(50, 38, 58, 16),
      watch: eye(6, 32) + dash("M38 32h14") + box(60, 8, 16, 16) + yes(88, 17) + box(60, 40, 16, 16) + `<path class="n" d="M88 43l10 10M98 43l-10 10"/>` + line("M68 38V28") + to(68, 27, "u"),
      chain: [6, 34, 62].map((x) => box(x, 24, 16, 16) + go_(x + 16, 32, 10)).join("") + line("M96 54V10h18l-5 7 5 7H96"),
      helper: line("M6 16h106") + to(114, 16) + line("M30 16v28h8") + to(40, 44) + box(44, 32, 34, 24) + line("M50 40h22M50 47h22") + line("M82 44h12V20") + to(94, 18, "u") + dot(94, 44, 4),
      fan: box(4, 23, 22, 18) + line("M26 32h12M38 10v44M38 10h12M38 32h12M38 54h12") + to(52, 10) + to(52, 32) + to(52, 54) + [3, 25, 47].map((y) => full(58, y, 22, 14) + yes(90, y + 8)).join(""),
      stages: [4, 24, 44].map((y) => box(6, y, 18, 14) + line(`M24 ${y + 7}h10`)).join("") + line("M34 11v40M34 31h8") + to(44, 31) + box(48, 14, 18, 14) + box(48, 36, 18, 14) + line("M66 21h10v22H66M76 32h10") + to(88, 32) + full(94, 22, 20, 20),
      gather: [[6, 4], [6, 38], [34, 21]].map(([x, y]) => box(x, y, 18, 22) + line(`M${x + 4} ${y + 8}h10M${x + 4} ${y + 14}h7`)).join("") + line("M24 15h36l12 12M24 49h36l12-12M52 32h18") + to(74, 32) + page(82, 14, 30, 36),
      lanes: box(4, 24, 18, 16) + line("M22 32h8M30 16v32M30 16h18M30 48h18") + to(50, 16) + to(50, 48) + full(56, 8, 24, 16) + full(56, 40, 24, 16) + go_(80, 16, 28) + go_(80, 48, 28) + dash("M44 32h70"),
      mesh: box(48, 4, 24, 16) + box(12, 42, 24, 16) + box(84, 42, 24, 16) + line("M46 20L28 38M74 20l18 18M42 50h36") + to(79, 50) + to(41, 50, "l"),
      fork: line("M6 32h34l16-16h44M40 32l16 16h44") + to(102, 16) + to(102, 48) + dot(40, 32, 4) + dot(14, 32) + dot(27, 32),
      review: full(6, 18, 28, 28) + go_(38, 32, 10) + eye(54, 32) + go_(86, 32, 8) + yes(98, 33),
      window: win(20, 8, 80, 48) + box(30, 26, 22, 8) + box(30, 40, 22, 8) + yes(70, 38),
      play: win(20, 8, 80, 48) + `<path class="f" d="M52 26v22l18-11z"/>`,
      guard: line("M60 6l26 8v16c0 14-10 22-26 28-16-6-26-14-26-28V14z") + line("M51 32l7 7 12-14") + `<path class="n" d="M8 24h14M8 40h14"/>` + to(24, 24) + to(24, 40),
      tidy: line("M8 14c10-14 14 16 24 2s10 20 4 24-18-10-24 2 14 14 24 6") + go_(50, 32, 18) + line("M80 16h32M80 27h32M80 38h32M80 49h20"),
      proof: box(6, 20, 24, 24) + go_(34, 32, 12) + line("M54 6h52v46l-6.500 5-6.500-5-6.500 5-6.500-5-6.500 5-6.500-5-6.500 5-6.500-5z") + line("M62 18h24M62 28h16") + yes(84, 38),
      cold: full(6, 18, 28, 28) + dash("M50 6v52") + eye(64, 32) + dash("M38 32h22") + line("M78 8v6M66 11l4 5M90 11l-4 5"),
      changes: page(6, 10, 34, 44) + go_(46, 32, 12) + box(66, 10, 46, 44) + `<path class="n" d="M74 22h16"/><path class="g" d="M74 32h30M74 42h22"/>`,
      back: line("M6 44h60") + dash("M66 44h44") + dot(16, 44, 4) + dot(41, 44, 4) + dot(66, 44, 4) + ring(104, 44, 4) + line("M104 34C96 12 52 12 42 32") + to(41, 35, "d"),
      aside: line("M6 46h104") + to(112, 46) + dash("M40 46V28M74 28v18") + box(34, 6, 46, 20) + line("M42 16h4M55 16h4M68 16h4"),
      hook: line("M6 20h104") + to(112, 20) + [26, 58, 90].map((x) => dot(x, 20) + line(`M${x} 24v12`) + full(x - 8, 38, 16, 14)).join(""),
      frame: `<rect class="d" x="10" y="6" width="76" height="52"/>` + box(24, 22, 22, 20) + go_(50, 32, 26) + `<path class="n" d="M98 27l10 10M108 27l-10 10"/>`,
      open: line("M6 18h104") + `<path class="d" d="M30 6v24M54 6v24M78 6v24"/>` + to(112, 18) + [30, 54, 78].map((x) => yes(x - 7, 46)).join(""),
      phone: you(14, 32) + box(32, 14, 20, 36) + line("M39 44h6") + dash("M58 32h16") + to(78, 32) + box(84, 16, 30, 22) + line("M80 44h38"),
      note: page(6, 12, 28, 40) + line("M38 32h14M52 12v40M52 12h12M52 32h12M52 52h12") + to(66, 12) + to(66, 32) + to(66, 52) + [5, 25, 45].map((y) => box(74, y, 34, 14)).join(""),
      part: box(8, 6, 46, 52) + full(8, 40, 46, 18) + line("M8 23h46M8 40h46") + line("M78 49H60") + to(58, 49, "l") + page(84, 32, 26, 28),
      pack: [4, 20, 36].map((y) => line(`M6 ${y + 10}h28`)).join("") + go_(42, 30, 18) + full(70, 16, 42, 28) + `<path class="o" d="M86 38l8-16"/>`,
      voice: line("M8 8h46v30H28l-10 10V38H8z") + line("M16 18h30M16 27h24") + go_(58, 24, 12) + line("M78 14h34v20H96l-8 8v-8H78z"),
      gauge: line("M14 54V10M14 54h96") + full(26, 36, 14, 18) + full(50, 26, 14, 28) + full(74, 14, 14, 40) + dash("M14 10h92"),
      mend: box(12, 16, 32, 32) + `<path class="n" d="M28 16l-5 11 10 6-6 15"/>` + go_(50, 32, 18) + box(76, 16, 32, 32) + yes(85, 33),
      plug: full(6, 20, 28, 24) + line("M34 32h24M58 12v40M58 12h16M58 32h16M58 52h16") + ring(84, 12, 8) + box(76, 25, 16, 14) + line("M84 44l9 15H75z"),
      add: box(10, 14, 36, 36) + line("M62 25v14M55 32h14") + full(80, 8, 14, 14) + full(98, 8, 14, 14) + full(80, 26, 14, 14) + full(98, 26, 14, 14) + full(80, 44, 14, 14) + box(98, 44, 14, 14),
      browser: win(12, 8, 70, 48) + dot(18, 12.5, 1.5) + dot(24, 12.5, 1.5) + box(22, 28, 34, 8) + `<path class="f" d="M62 34l22 10-9 3-4 9z"/>` + you(102, 36),
      pointer: box(8, 10, 38, 28) + box(30, 24, 42, 30) + `<path class="f" d="M60 38l26 11-11 4-4 11z"/>`,
      mention: line("M10 8h62v34H36L24 54V42H10z") + `<text x="20" y="31">@</text>` + line("M38 20h26M38 30h18") + go_(78, 25, 12) + full(96, 14, 18, 22),
      script: page(8, 10, 34, 44) + go_(48, 32, 14) + box(68, 22, 20, 20) + go_(90, 32, 18),
      underline: line("M12 18h22M42 18h40M12 34h34M54 34h14M12 50h44") + `<path class="n" d="M42 25l5-4 5 4 5-4 5 4 5-4 5 4 5-4"/>` + yes(94, 34),
      fill: box(10, 20, 100, 24) + full(10, 20, 34, 24) + `<rect class="h" x="44" y="20" width="36" height="24"/>` + line("M44 12v8M80 12v8"),
      squeeze: line("M8 8h36M8 18h36M8 28h36M8 38h36M8 48h36M8 58h24") + go_(52, 32, 16) + full(78, 22, 34, 8) + full(78, 36, 24, 8),
      empty: full(8, 14, 34, 36) + go_(48, 32, 18) + `<rect class="d" x="76" y="14" width="34" height="36"/>`,
      line: page(8, 8, 36, 48) + go_(50, 32, 14) + full(72, 28, 40, 8),
      quick: line("M6 20h62") + to(70, 20) + box(84, 12, 28, 16) + line("M30 46h40M44 54h22M10 46h10") + to(72, 46) + full(84, 38, 28, 16),
      once: box(6, 22, 30, 20) + go_(40, 32, 36) + full(82, 22, 30, 20),  // one request: New session's "How to ask" (ui/newsession.js)
    };
  })();
  const drawing = (id) => { const s = document.createElement("span"); s.innerHTML = ownOf(DRAW, id) ? `<svg class="br-draw" aria-hidden="true" viewBox="0 0 120 64">${DRAW[id]}</svg>` : ""; return s.firstChild; };

  // ── finding a way by its problem ──
  const IDLE = new Set("a an the it is are was be to of for and or in on at with my me i you your we our they this that do does did not doesn don isn t s too so very just can could how what when why have has want need make something".split(" "));
  const stem = (w) => w.length > 4 ? w.replace(/(ing|ed|es|s|ly)$/, "") : w;
  const wordsOf = (text) => String(text || "").toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  const find = (all, typed) => {
    const every = wordsOf(typed), some = every.filter((w) => !IDLE.has(w)), ask = (some.length ? some : every).map(stem);
    if (!ask.length) return { hits: all, whole: true };
    const scored = all.map((t) => {
      const fields = [[6, [t.name, t.command].join(" ")], [4, t.words], [2, [t.what, t.when].join(" ")], [1, [t.use, t.group].join(" ")]].map(([worth, text]) => [worth, wordsOf(text).map(stem)]);
      const each = ask.map((a) => Math.max(0, ...fields.map(([worth, list]) => list.some((w) => w === a) ? worth : a.length > 2 && list.some((w) => w.startsWith(a)) ? worth * .8 : 0)));
      return { t, found: each.filter(Boolean).length, score: each.reduce((sum, n) => sum + n, 0) };
    }).filter((x) => x.found);
    const most = Math.max(0, ...scored.map((x) => x.found));
    return { hits: scored.filter((x) => x.found === most).sort((x, y) => y.score - x.score).map((x) => x.t), whole: most === ask.length };
  };

  let handed = null;  // what another page gave to hubBrief.carry(), until Brief takes it

  function page_() {
    const mine = page, here = () => page === mine;
    const root = h("div", { class: "rv-page brief" }), tabs = h("div", { class: "br-tabs", role: "tablist", "aria-label": "Brief" });
    const write = h("section", { id: "br-write", role: "tabpanel", "aria-labelledby": "br-t-write" }), book = h("section", { id: "br-book", role: "tabpanel", "aria-labelledby": "br-t-book", hidden: true });
    const why = h("aside", { class: "br-why", "aria-label": "Why this way" }), drawer = h("div", { class: "br-drawer", role: "dialog", "aria-label": "Why this way", hidden: true, onkeydown: (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); slide(false); } } });
    const shut = h("button", { type: "button", class: "icon br-shut", title: "Close", "aria-label": "Close", onclick: () => slide(false) }, uiIcon("close"));
    const docSide = h("div", { class: "br-side" }), bookSide = h("div", { class: "br-side" });
    root.append(tabs, write, book);
    view.append(root, drawer);

    let data = null, job = null, timer = 0, tab = "", opened = null, stage = "", lastFocus = null, slim = false;
    let wish = null, told = "", solo = -1;

    // Beside the text where there is room. In a narrow window, and on a phone, the same reasons wait in a sheet from below.
    const slide = (on) => {
      if (on === !drawer.hidden) return;
      if (on) lastFocus = document.activeElement;
      drawer.hidden = !on;
      if (on) { drawer.scrollTop = 0; shut.focus({ preventScroll: true }); }
      else if (lastFocus && lastFocus.isConnected && drawer.contains(document.activeElement) || !on && document.activeElement === document.body && lastFocus && lastFocus.isConnected) lastFocus.focus({ preventScroll: true });
    };
    const outside = (e) => { if (!drawer.hidden && !drawer.contains(e.target) && !e.target.closest(".popup")) slide(false); };
    document.addEventListener("pointerdown", outside, true);
    const place = () => {
      slim = root.clientWidth < 820;
      root.classList.toggle("slim", slim);
      const home = slim ? drawer : tab === "playbook" ? bookSide : docSide;
      why.classList.toggle("rv-sheet", !slim && tab === "playbook");
      if (why.parentNode !== home) { if (slim) drawer.replaceChildren(shut, why); else { slide(false); home.append(why); } }
      const at = view.getBoundingClientRect();
      drawer.style.left = `${Math.round(at.left)}px`; drawer.style.right = `${Math.max(0, Math.round(innerWidth - at.right))}px`;
    };
    const say_ = (key, kicker, title, ...kids) => { if (told === key) return; told = key; why.scrollTop = 0; fill(why, kicker ? h("p", { class: "br-k", textContent: kicker }) : null, h("h2", { dir: "auto", textContent: title }), kids); };
    const words = (text) => text ? h("p", { dir: "auto", textContent: text }) : null;
    const under = (title, ...kids) => clean(kids).length ? [h("h3", { textContent: title }), kids] : null;
    const copyBtn = (text, label = "Copy", attrs = {}) => {
      const el = h("button", { type: "button", class: "btn", textContent: label, ...attrs, onclick: async () => { await copyText(text()); if (!el.isConnected || toastEl.classList.contains("sticky")) return; el.style.minWidth = `${el.offsetWidth}px`; el.textContent = "Copied"; clearTimeout(el.back); el.back = setTimeout(() => { el.textContent = label; }, 1600); } });
      return el;
    };
    const link = (text, run, attrs = {}) => h("button", { type: "button", class: "rv-link br-link", textContent: text, onclick: run, ...attrs });
    // Pointing explains, once the pointer really moved and stayed a moment: a redraw under a resting mouse doesn't count.
    let rest = 0;
    const explains = (el, run) => {
      el.addEventListener("pointermove", (e) => { if (slim || e.pointerType === "touch" || !(e.movementX || e.movementY) || el.resting) return; el.resting = true; clearTimeout(rest); rest = setTimeout(() => { if (here() && el.isConnected && el.resting) run(); }, 140); });
      el.addEventListener("pointerleave", () => { el.resting = false; clearTimeout(rest); });
      el.addEventListener("focusin", () => run());
      return el;
    };

    // ── what you want ──
    const names = () => S.projects.map((p) => p.name);
    let name = saved.get("brief.project", ""), answered = null;
    const since = Date.now();
    // The project you chose stays chosen, even while the hub's list doesn't show it yet: one made a moment ago arrives a
    // few seconds later, and your words must not go to another project meanwhile. Only one that stays away is let go.
    const settleProject = () => { if (names().includes(name) || (name && Date.now() - since < 12000)) return false; name = S.projects.length ? projectForNew() : ""; return true; };
    settleProject();
    const label = (id) => (project(id) || {}).display || id;
    const box = h("textarea", { id: "br-task", rows: 3, maxLength: 6000, spellcheck: true, "aria-labelledby": "br-ask-h", placeholder: "The way you’d say it to a colleague",
      oninput: () => { saved.set("brief.task", box.value || null); grow(box, 360); drawAsk(); },
      onkeydown: (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && !e.isComposing) { e.preventDefault(); begin(); } } });
    box.value = saved.get("brief.task", "") || "";
    const grow = (el, most = 9999) => { if (!el.isConnected) return; el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, most)}px`; el.style.overflowY = el.scrollHeight > most ? "auto" : "hidden"; };
    const bar = h("div", { class: "br-bar" }), picked = h("div", { class: "br-wish" }), wrong = h("div", { class: "br-wrong", role: "alert" }), past = h("section", { class: "rv-sec br-past" });
    const writing = () => !!job && job.state === "writing";
    const drawAsk = () => {
      const p = project(name);
      if (!differs(bar, name, p && p.display, p && p.icon, !tidy(box.value), phone.matches)) return;
      fill(bar, h("button", { type: "button", class: "pill big", "data-key": "brief-project", title: "Project", "aria-haspopup": "menu", "aria-label": `Project: ${label(name) || "none"}`, onclick: (e) => popover(e.currentTarget, S.projects.map((q) => ({ name: q.display, project: q, on: q.name === name, run: () => { name = q.name; saved.set("brief.project", name); drawAsk(); loadBook(); } }))) }, p ? mark(p, 15) : null, h("span", { dir: "auto", textContent: label(name) || "Pick a project" }), svg(UI.updown)),
        h("span", { class: "grow" }), h("button", { type: "button", class: "btn primary big", "data-key": "brief-write", disabled: !tidy(box.value) || !name, onclick: () => begin(), onkeydown: (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && !e.isComposing) { e.preventDefault(); begin(); } } }, "Write my brief", phone.matches ? null : h("kbd", { textContent: "⌘↩" })));
    };
    const drawWish = () => fill(picked, wish ? [h("span", {}, "It will use ", h("b", { dir: "auto", textContent: wish.name }), "."), link("Leave it out", () => { wish = null; drawWish(); box.focus(); })] : null);
    const gap = () => { const at = box.value.indexOf("…"); box.focus({ preventScroll: true }); if (at >= 0) box.setSelectionRange(at, at + 1); };
    const ask = h("div", { class: "br-start" },
      h("h1", { class: "rv-line", id: "br-ask-h", textContent: "What do you want to do?" }), h("p", { class: "br-lead", textContent: "Say it in your own words. You get the best way to ask Claude for it, and the reasons why." }),
      wrong, h("div", { class: "rv-sheet br-ask" }, picked, box, bar), h("p", { class: "br-note", textContent: "Writing a brief is one request on your Claude plan, for a few cents’ worth. Nothing is sent before you press." }),
      h("section", { class: "rv-sec br-begin", "aria-labelledby": "br-begin-h" }, h("header", {}, h("h2", { id: "br-begin-h", textContent: "Not sure how to begin?" })),
        BEGIN.map(([title, help, text, draw]) => h("button", { type: "button", class: "rv-row", onclick: () => { const mineText = tidy(box.value) && !BEGIN.some((b) => b[2] === box.value); box.value = mineText ? `${box.value.trimEnd()}\n\n${text}` : text; box.dispatchEvent(new Event("input")); gap(); box.scrollIntoView({ block: "nearest" }); } }, drawing(draw), h("span", { class: "br-two" }, h("strong", { textContent: title }), h("span", { textContent: help }))))),
      past);

    const tpl = window.hubTemplates ? window.hubTemplates.inBrief({ box, sheet: ask.querySelector(".br-ask"), project: () => name, choose: (to) => { name = to; saved.set("brief.project", name); drawAsk(); loadBook(); }, write: () => begin() }) : null;  // ui/templates.js

    async function begin(more) {
      const task = tidy(box.value);
      if (writing() || begin.busy || !task || !name) return;
      if (tpl && tpl.stops()) return;  // a template's blank is empty: nothing is sent (ui/templates.js says which)
      if (BEGIN.some((b) => b[2] === task)) { gap(); say("Fill in the first gap, then press again."); return; }
      begin.busy = true;
      answered = more && more.answer ? more : null;
      try {
        const made = await api("/api/brief/write", { project: name, task, ...(answered || {}), ...(wish ? { technique: wish.id } : {}) });
        job = { id: made.id, state: "writing", at: Date.now() / 1000, project: name, task };
        saved.set("brief.now", made.id);
        if (here()) { if (route().tab) go("#/brief"); drawStage(); poll(); }
      } catch (error) { explain(error); } finally { begin.busy = false; }
    }
    const poll = async () => {
      clearTimeout(timer);
      if (!here() || !writing()) return;
      const id = job.id;
      try {
        const got = await api(`/api/brief/job/${id}`);
        if (!here() || !job || job.id !== id) return;
        if (got.state !== "writing") { job = { ...got }; landed(); return; }
      } catch (error) { if (error.known) { job = null; saved.set("brief.now", null); drawStage(); return; } }  // the hub restarted: the words are still in the box
      timer = setTimeout(poll, 900);
    };
    async function halt() { const id = job && job.id; job = null; saved.set("brief.now", null); drawStage(); box.focus(); if (id) await guard(() => api("/api/brief/stop", { id }))(); }
    const landed = () => {
      if (job.state === "done" && job.brief && !job.brief.question) {
        saved.set("brief.now", null); wish = null; drawWish();
        ready(); say("Your brief is ready.");
        loadRecent();
        if (tab === "write") go(`#/brief/${job.id}`);
      } else drawStage();
    };
    // Your own changes to the brief you had open last are kept in this browser.
    const ready = () => {
      const kept = saved.get("brief.edit", null);
      job.first = { ...job.brief };
      if (kept && kept.id === job.id && kept.brief && Array.isArray(kept.brief.techniques)) job.brief = kept.brief;
      job.brief.known = job.brief.known || (job.brief.blanks || []).map(() => "");
      solo = -1;
    };
    const keep = () => { clearTimeout(keep.timer); const was = { id: job.id, brief: job.brief }; keep.timer = setTimeout(() => saved.set("brief.edit", was), 250); };

    // ── while it writes ──
    const quote = (again) => h("p", { class: "br-said" }, h("span", { dir: "auto" }, "You wrote: “", h("q", { textContent: job.task.length > 220 ? `${job.task.slice(0, 220).trimEnd()}…` : job.task }), "”"), " ", link(again, () => { if (writing()) { halt(); return; } job = job.brief && !job.brief.question ? job : null; saved.set("brief.now", null); if (route().tab) go("#/brief"); else drawStage(); box.focus(); }));
    const AWAIT = [["Outcome", "What should be true at the end, and why you want it"], ["Done when", "Something that proves it: a test, a command, a page that was opened"], ["Limits", "One or two, each with its reason"], ["Report", "What to tell you, and what could not be checked"]];
    const drawWait = (el) => {
      const clock = h("span", { class: "br-clock", "aria-hidden": "true" }), tickOn = () => { if (!here() || !clock.isConnected || !writing()) return; const s = Math.max(0, Math.round(Date.now() / 1000 - job.at)); clock.textContent = s > 45 ? `${s}s, longer than usual` : `${s}s`; setTimeout(tickOn, 1000); };
      fill(el, quote("Change it"), h("div", { class: "br-doc" }, h("section", { class: "rv-sheet br-sheet br-waiting", "aria-label": "Your brief is being written" },
        h("header", { class: "br-wait" }, newOrb("working", 20), h("div", { role: "status" }, h("h1", { textContent: "Claude is writing your brief" }), h("p", { textContent: `It reads your words, what ${label(job.project)} says about itself, and the Playbook. Usually 10 to 30 seconds.` })), clock, h("button", { type: "button", class: "btn", "data-key": "brief-stop", textContent: "Stop", onclick: halt })),
        h("p", { class: "br-note", textContent: "A good request says four things:" }), AWAIT.map(([t, w]) => h("div", { class: "br-ghost" }, h("b", { textContent: t }), h("span", { textContent: w }))))));
      requestAnimationFrame(tickOn);
    };

    // ── one question first ──
    const drawQuestion = (el) => {
      const q = job.brief.question, answer = (text) => begin({ question: q.ask, answer: text });
      const own = h("input", { class: "br-in", "aria-label": "Your own answer", placeholder: "Or say it in your own words", onkeydown: (e) => { if (e.key === "Enter" && !e.isComposing && tidy(own.value)) { e.preventDefault(); answer(tidy(own.value)); } } });
      const title = h("h1", { class: "rv-line", id: "br-q", dir: "auto", tabindex: "-1", textContent: q.ask });
      fill(el, quote("Change it"), h("section", { class: "br-q", "aria-labelledby": "br-q" }, h("p", { class: "br-k", textContent: "One question first" }), title, q.why ? h("p", { class: "br-lead", dir: "auto", textContent: q.why }) : null,
        h("div", { class: "rv-sheet br-choices" }, q.answers.map((a) => h("button", { type: "button", class: "rv-row br-a", dir: "auto", onclick: () => answer(a) }, h("span", { textContent: a }), svg(UI.chev))),
          h("div", { class: "br-own" }, own, h("button", { type: "button", class: "btn", textContent: "Answer", onclick: () => tidy(own.value) ? answer(tidy(own.value)) : own.focus() }))),
        link("I don’t mind. Pick what fits best", () => answer("I don’t mind. Pick what fits best, and say in the brief what you picked."), { "data-key": "brief-any" })));
      if (document.activeElement === document.body || document.activeElement === view || root.contains(document.activeElement)) title.focus({ preventScroll: true });
    };

    // ── the brief: the prompt is the page ──
    const way = (t) => { const found = data && everything().find((x) => x.id === t.id); return { ...(found || {}), ...t, draw: (found || {}).draw }; };
    let sheet_ = null, doc = null, choose = null, sendNote = null, laterBox = null, leadNote = null, waysBox = null, fresh = "";
    // How to start (only with Settings › Features › Orchestrator on): one session or an orchestrator, the roles wished, and
    // what /api/orch/check said about them (the roles, and named skills that aren't installed), read only when needed.
    let orchOn = false, team = null, teamFor = "", startBox = null, teamBox = null, startLabel = null, warned = "";
    const lesson = (key) => {
      const l = (job.brief.lessons || {})[key] || {}, first = firstOf(job.first[key]), [title] = PARTS[key];
      say_(`part:${key}`, title, l.title || title, words(l.why), l.weaker ? h("div", { class: "br-cmp" }, h("div", {}, h("small", { textContent: "Stronger" }), h("p", { dir: "auto", textContent: first })), h("div", { class: "weak" }, h("small", { textContent: "Weaker" }), h("p", { dir: "auto", textContent: l.weaker }))) : null);
    };
    const lessonWay = (t0) => {
      const t = way(t0);
      say_(`way:${t.id}`, ownOf(KIND, t.kind) || "", t.name, drawing(t.draw), words(t.what), under("Why here", words(t.why)), under("Not when", words(t.never)), under("How to say it", t.use ? h("p", {}, h("code", { dir: "auto", textContent: t.use })) : null),
        h("p", { class: "br-links" }, (data && everything().some((x) => x.id === t.id)) ? link("See it in the Playbook", () => { shown = t.id; cat = "all"; filter = search.value = ""; go("#/brief/playbook"); }) : null, docLink(t.doc)));
    };
    const lessonBlank = (ask) => say_(`blank:${ask}`, "Only you know this", "A fact beats a guess", words("Claude couldn’t find this in your words or in the project’s notes. Answer it and it joins the prompt, right here."), words("Leave it empty and it isn’t sent. The brief still works without it."));
    const MODE_SAY = (id) => (MODES.find((m) => m.id === id) || {}).say || "";
    const SET = {
      model: { label: "Model", value: () => modelName(job.brief.model) || job.brief.model, list: () => MODELS },
      effort: { label: "Effort", value: () => ownOf(EFFORT, job.brief.effort), list: () => EFFORTS.map((id) => ({ id, name: EFFORT[id] })) },
      mode: { label: "Mode", value: () => modeName(job.brief.mode), list: () => MODES.filter((m) => m.id !== "bypassPermissions") },
    };
    const lessonSet = (key) => say_(`set:${key}:${job.brief[key]}`, SET[key].label, SET[key].value(), words(job.brief[`${key}_why`]), key === "mode" ? words(MODE_SAY(job.brief.mode)) : null);
    const lit = (el) => { root.querySelectorAll(".br-lit").forEach((x) => x !== el && x.classList.remove("br-lit")); if (el) el.classList.add("br-lit"); };
    // Settings › Features › Orchestrator, only once the hub's settings have arrived: before that it is off, never assumed on.
    const orchWanted = () => typeof settingsData !== "undefined" && !!settingsData && feature("orchestrator");
    const orchNow = () => orchOn && !!job && !!job.brief && !!job.brief.wayOpen && job.brief.way === "orch";
    const away = () => orchNow() ? COMPETES : [];
    const using = () => solo >= 0 ? [solo] : usedIn(job.brief, away());
    const shownPrompt = () => promptOf(job.brief, using());
    const setMode = (id, reason) => { const b = job.brief; if (b.mode === id) return; b.mode = id; b.mode_why = reason; b.techniques.forEach((t) => { if (t.id === "plan") t.on = id === "plan"; }); };

    const weigh = () => {  // after every change: what can be sent, and the copy this browser keeps
      const text = shownPrompt(), long = text.startsWith("/goal ") && text.length > 4000;
      sendNote.hidden = !long; startBtn().disabled = long || !text;
      keep();
    };
    const startBtn = () => root.querySelector("[data-key=brief-start]");
    const fit = () => { if (doc && doc.isConnected) doc.querySelectorAll(".br-p").forEach((p) => p.fit()); if (box.isConnected) grow(box, 360); if (laterBox && laterBox.isConnected) laterBox.querySelectorAll("textarea").forEach((x) => grow(x)); };
    const passage = (row) => {
      const locked = solo >= 0, name_ = row.blank !== undefined ? row.head : row.tag || PARTS[row.key][0];
      const reason = () => { lit(el); if (row.blank !== undefined) lessonBlank(row.head); else if (row.way !== undefined) lessonWay(job.brief.techniques[row.way]); else lesson(row.key); };
      const tell = (run) => () => { run(); slide(slim); };
      const head = row.lead ? h("button", { type: "button", class: "br-head cmd", title: `Why ${row.lead.name}`, textContent: row.head, onclick: tell(() => { lit(el); lessonWay(row.lead); }) })
        : row.head && row.blank === undefined ? h("button", { type: "button", class: "br-head", title: `Why: ${name_}`, textContent: row.head, onclick: tell(reason) }) : null;
      const field = h("textarea", { rows: 1, dir: "auto", spellcheck: !locked, readOnly: locked, "aria-label": name_, placeholder: row.blank !== undefined ? "Type the answer, or leave it out" : "Empty, so it isn’t sent",
        oninput: () => { put(job.brief, row, field.value); row.text = tidy(field.value); el.classList.toggle("idle", !sent(row)); el.fit(); weigh(); },
        onblur: () => { const now = locked ? null : rowsOf(job.brief, using()).find((r) => r.key === row.key); if (now && field.value !== now.text) { field.value = now.text; el.fit(); } } });  // what stands there is what is sent, to the last space
      field.value = row.text;
      const el = h("div", { class: `br-p${row.blank !== undefined ? " ask" : ""}${sent(row) ? "" : " idle"}${fresh === row.key ? " came" : ""}`, "data-row": row.key },
        row.tag ? h("button", { type: "button", class: "br-tag", title: `Why: ${name_}`, textContent: row.tag, onclick: tell(reason) }) : null,
        row.blank !== undefined ? h("p", { class: "br-askfor", dir: "auto", textContent: row.head }) : null,
        h("div", { class: "br-text" }, head, field));
      el.fit = () => { if (!el.isConnected) return; field.style.textIndent = head ? `${Math.ceil(head.getBoundingClientRect().width) + 5}px` : "0px"; grow(field); };
      let pointed = false;  // pressing the command explains the command, not the outcome it stands before
      el.addEventListener("pointerdown", (e) => { pointed = !!e.target.closest(".br-head.cmd"); });
      explains(el, () => { if (pointed || document.activeElement === head && row.lead) { pointed = false; return; } reason(); });
      if (head && row.lead) head.addEventListener("focus", () => { lit(el); lessonWay(row.lead); });
      return el;
    };
    const drawDoc = () => {
      const t = solo >= 0 ? job.brief.techniques[solo] : null;
      sheet_.classList.toggle("alone", !!t);
      fill(doc, t ? h("div", { class: "br-alone", role: "status" }, h("span", {}, "The prompt with only ", h("b", { dir: "auto", textContent: t.name }), ". Copy and Start use this one."), link("Back to mine", () => { const id = t.id; solo = -1; drawDoc(); drawWays(); const b = waysBox.querySelector(`[data-id="${CSS.escape(id)}"] .br-link`); if (b) b.focus({ preventScroll: true }); }, { "data-key": "brief-mine" })) : null,
        rowsOf(job.brief, using()).filter((r) => !t || sent(r)).map(passage));
      fresh = "";
      fit(); weigh();
    };
    // Every technique that fits: tick it and its words join the prompt where they'll be sent, or the messages after it.
    const drawWays = () => {
      const b = job.brief, out = b.techniques.filter((t) => t.on && away().includes(t.id));
      fill(waysBox, out.length ? h("p", { class: "quiet-line br-left", "data-key": "brief-left-out", dir: "auto" }, `Left out with an orchestrator: ${andList(out.map((t) => t.name))}. It plans its own helpers and its own review. One session brings ${out.length === 1 ? "it" : "them"} back.`) : null,
        b.techniques.map((t, i) => {
        if (away().includes(t.id)) return null;
        const el = h("div", { class: "rv-row br-way", "data-id": t.id }), full = way(t);
        const tick_ = h("input", { type: "checkbox", id: `br-way-${i}`, "data-key": `brief-way-${i}`, checked: t.on, "aria-describedby": `br-why-${i}`, onchange: () => {
          t.on = tick_.checked; leadNote.textContent = "";
          if (t.on && t.kind === "start") b.techniques.forEach((o, j) => { if (j !== i && o.kind === "start" && o.on) { o.on = false; leadNote.textContent = `${o.name} is off: only one command can lead a prompt.`; } });
          if (t.id === "plan") { setMode(t.on ? "plan" : "manual", t.on ? t.why : "You switched Plan mode off."); t.on = b.mode === "plan"; drawSet(); }
          solo = -1; fresh = t.on ? (t.kind === "line" ? `way${i}` : t.kind === "start" ? "outcome" : t.id) : "";
          drawDoc(); drawLater(); drawWays(); const now = waysBox.querySelector(`[data-id="${CSS.escape(t.id)}"]`); lit(now); lessonWay(t); } });
        el.append(...clean([tick_, h("label", { htmlFor: `br-way-${i}` }, drawing(full.draw), h("span", { class: "br-two" }, h("strong", { dir: "auto" }, t.name, h("small", { textContent: KIND[t.kind] })), h("span", { id: `br-why-${i}`, dir: "auto", textContent: t.why }))),
          LATER.includes(t.kind) || ASIDE.includes(t.kind) ? (slim ? link("Why", () => { lit(el); lessonWay(t); slide(true); }, { "aria-label": `Why ${t.name}` }) : null)
            : link(solo === i ? "Back to mine" : "See it alone", () => { solo = solo === i ? -1 : i; lit(el); lessonWay(t); drawDoc(); drawWays(); if (solo >= 0) sheet_.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); }, { "aria-label": solo === i ? "Back to mine: your own prompt" : `See it alone: the prompt with only ${t.name}` })]));
        return explains(el, () => { lit(el); lessonWay(t); });
      }));
    };
    // What to send afterwards, and what you set yourself.
    const drawLater = () => {
      const on = job.brief.techniques.filter((t) => t.on && !away().includes(t.id)), next = on.filter((t) => LATER.includes(t.kind)), set = on.filter((t) => ASIDE.includes(t.kind) && t.id !== "plan");
      fill(laterBox, next.length ? h("section", { class: "rv-sec", "aria-labelledby": "br-next-h" }, h("header", {}, h("h2", { id: "br-next-h", textContent: "Send afterwards" }), h("span", { class: "br-note", textContent: "Each is a message of its own" })),
        next.map((t) => { const field = h("textarea", { rows: 1, dir: "auto", spellcheck: false, "aria-label": `${t.name}, to send later`, oninput: () => { t.text = field.value; grow(field); keep(); } }); field.value = tidy(t.text);
          return explains(h("div", { class: `br-next${fresh === t.id ? " came" : ""}`, "data-id": t.id }, h("span", { textContent: t.kind === "after" ? "When it’s done" : "If you need it" }), field, copyBtn(() => tidy(t.text), "Copy", { "aria-label": `Copy the message: ${t.name}` })), () => lessonWay(t)); })) : null,
        set.length ? h("section", { class: "rv-sec" }, h("header", {}, h("h2", { textContent: "Set this yourself" })), set.map((t) => h("p", { class: "br-do", dir: "auto", textContent: t.text || t.use }))) : null);
      laterBox.querySelectorAll("textarea").forEach((x) => grow(x));
    };
    const drawSet = () => fill(choose, Object.entries(SET).map(([key, s]) => explains(h("button", { type: "button", class: "br-set", "data-key": `brief-${key}`, "aria-haspopup": "menu", "aria-label": `${s.label}: ${s.value()}`, onclick: (e) => {
      const b = job.brief, reason = tidy(b[`${key}_why`]);
      popover(e.currentTarget, [...(slim && reason ? [{ group: reason }] : []), ...s.list().map((o) => ({ ...o, on: b[key] === o.id, run: () => { if (b[key] === o.id) return; if (key === "mode") setMode(o.id, "You chose this yourself."); else { b[key] = o.id; b[`${key}_why`] = "You chose this yourself."; } drawSet(); drawWays(); drawLater(); weigh(); lessonSet(key); } }))]);
    } }, h("small", { textContent: s.label }), h("span", { textContent: s.value() }), svg(UI.updown)), () => { lit(null); lessonSet(key); })));
    // ── how to start: one session, or an orchestrator ──
    const loadTeam = async () => {
      const id = job.id, b = job.brief;
      try { const got = await api(`/api/orch/check?project=${P(job.project)}&mode=${P(b.mode || "")}`); if (job && job.id === id) { team = { roles: got.roles || [], missing: got.missing || [] }; teamFor = id; } }
      catch (error) { if (job && job.id === id) { team = { error: error.known ? error.message : NO_ANSWER }; teamFor = id; } }
      return team;
    };
    const wished = () => { const b = job.brief, known = team && team.roles ? new Set(team.roles.map((r) => r.id)) : null; return (b.wished || []).filter((id) => !known || known.has(id)); };
    const lessonGo = (id) => {
      const b = job.brief, said = id === "orch" ? b.start === "orchestrator" && b.why : b.start === "plain" && b.why;
      if (id === "orch") say_("go:orch", "Why an orchestrator", said || "It plans first, and shows you the plan", words("It reads the code first, then plans the smallest team that fits. Often that is nobody, and it does the work itself."),
        words("Your brief stays the source of truth: every role gets it word for word, and its Done when is what the Reviewer checks."), h("p", { class: "or-note", textContent: "You see the plan first. Nothing starts until you approve it, and one session is always a choice." }));
      else say_("go:plain", "Why one session", "One Claude, as today", said ? words(said) : null, words("You follow one conversation. Right for one small change, or for work whose parts can’t be judged apart."));
    };
    const setStart = () => { if (!startLabel) return; startLabel.textContent = orchNow() ? "Start with an orchestrator" : `Start in ${label(job.project)}`; if (startLabel.parentNode) startLabel.parentNode.classList.toggle("br-orch", orchNow()); };
    const afterWay = () => {
      if (solo >= 0 && away().includes(job.brief.techniques[solo].id)) solo = -1;
      drawDoc(); drawLater(); drawWays(); setStart();
      if (orchNow() && teamFor !== job.id) loadTeam().then(() => { if (here() && orchNow()) drawTeam(); });
    };
    const pick = (id) => {
      const b = job.brief;
      if (b.way !== id) { b.way = id; keep(); drawStart(); afterWay(); }
      const el = startBox.querySelector(`[data-way=${id}]`); if (el) el.focus({ preventScroll: true });
      lit(null); lessonGo(id);
    };
    const drawTeam = () => {
      if (!teamBox || !teamBox.isConnected) return;
      const b = job.brief;
      if (!team) { teamBox.setAttribute("aria-busy", "true"); fill(teamBox, h("span", { class: "sr-only", textContent: "Reading the roles" }), [56, 44, 50].map((w) => h("i", { class: "skel", style: `--w:${w}%` }))); return; }
      teamBox.removeAttribute("aria-busy");
      if (team.error) { fill(teamBox, h("div", { class: "fail-line", role: "alert" }, h("span", { dir: "auto", textContent: `The roles couldn’t be read: ${team.error}` }), h("button", { type: "button", class: "btn", textContent: "Try again", onclick: once("Reading…", async () => { team = null; teamFor = ""; drawTeam(); await loadTeam(); if (here()) drawTeam(); }) }))); return; }
      const names = new Map(team.roles.map((r) => [r.id, r.name || r.id])), suggested = new Set(b.roles || []), ticked = new Set(b.wished || []);
      warned = team.missing.map((m) => `${m.role}:${m.skill}`).join(",");
      // One line a role. The ticked and the suggested first, then others up to six; the rest wait behind "N more roles".
      const first = team.roles.filter((r) => ticked.has(r.id) || suggested.has(r.id)), others = team.roles.filter((r) => !ticked.has(r.id) && !suggested.has(r.id));
      const shown = b.allRoles ? [...first, ...others] : [...first, ...others.slice(0, Math.max(0, 6 - first.length))], hidden = team.roles.length - shown.length;
      const row = (r) => {
        const box_ = h("input", { type: "checkbox", "data-key": `brief-role-${r.id}`, checked: ticked.has(r.id), onchange: () => { b.wished = box_.checked ? [...new Set([...(b.wished || []), r.id])] : (b.wished || []).filter((x) => x !== r.id); keep(); } });
        return h("label", { class: "rv-row br-role", "data-role": r.id }, box_, roleMark(r.mark || r.id, 15),
          h("span", { class: "br-two" }, h("span", { class: "br-role-name" }, h("span", { dir: "auto", textContent: r.name || r.id }), suggested.has(r.id) ? h("span", { class: "tag", textContent: "Suggested" }) : null),
            r.use_when ? h("small", { dir: "auto", title: r.use_when, textContent: r.use_when }) : null));
      };
      const lacking = [...new Set(team.missing.map((m) => m.role))];
      const warn = !lacking.length ? null : lacking.length === 1
        ? h("span", { dir: "auto" }, `The ${names.get(lacking[0]) || lacking[0]} names the skill${team.missing.length > 1 ? "s " : " "}`, team.missing.map((m, i) => [i ? (i === team.missing.length - 1 ? " and " : ", ") : "", h("code", { textContent: m.skill })]),
          `, which ${team.missing.length > 1 ? "aren’t" : "isn’t"} installed on this Mac. It would start without ${team.missing.length > 1 ? "them" : "it"} and say nothing. `, h("a", { class: "rv-link", href: `#/settings/roles/${P(lacking[0])}`, textContent: "Open the role" }))
        : h("span", { dir: "auto" }, `${lacking.length} roles name skills that aren’t installed on this Mac: `, lacking.map((id, i) => [i ? ", " : "", `${names.get(id) || id} (`, team.missing.filter((m) => m.role === id).map((m, j) => [j ? ", " : "", h("code", { textContent: m.skill })]), ")"]),
          ". Each would start without them and say nothing. ", h("a", { class: "rv-link", href: "#/settings/roles", textContent: "Open Roles" }));
      fill(teamBox, h("h3", { id: "br-team-h", textContent: "Roles you’d like" }), h("p", { class: "quiet-line", textContent: team.roles.length ? "A wish, not a plan: the orchestrator follows it or says why not." : "No role is switched on, so the orchestrator would work alone." }),
        team.roles.length ? h("div", { class: "br-team", role: "group", "aria-labelledby": "br-team-h" }, shown.map(row)) : null,
        hidden > 0 ? h("button", { type: "button", class: "rv-link br-more", "data-key": "brief-more-roles", onclick: () => { b.allRoles = true; keep(); const at = shown.length; drawTeam(); const next = teamBox.querySelectorAll(".br-role input")[at]; if (next) next.focus({ preventScroll: true }); } }, `${hidden} more ${hidden === 1 ? "role" : "roles"}`) : null,
        warn ? h("div", { class: "or-warn", "data-key": "brief-missing" }, svg(WARN), warn) : null);
    };
    const drawStart = () => {
      const b = job.brief;
      if (!b.wayOpen) {
        teamBox = null;
        fill(startBox, h("p", { class: "quiet-line br-go-line" }, "Starts as one session. ", h("button", { type: "button", class: "rv-link", "data-key": "brief-go-open", onclick: () => { b.wayOpen = true; b.way = "orch"; keep(); drawStart(); afterWay(); pick("orch"); } }, "Use an orchestrator instead")));
        return;
      }
      const suggested = b.start === "orchestrator";
      const other = (id) => id === "orch" ? "plain" : "orch";
      const radio = (id, title, words_, tagged) => explains(h("button", { type: "button", class: "rv-row br-go", role: "radio", "aria-checked": b.way === id ? "true" : "false", tabIndex: b.way === id ? 0 : -1, "data-way": id, "data-key": `brief-go-${id}`,
        onclick: () => pick(id), onkeydown: (e) => { if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.key)) { e.preventDefault(); pick(other(id)); } } },
        radioMark(), h("span", { class: "br-two" }, h("strong", {}, h("span", { textContent: title }), tagged ? h("span", { class: "tag", textContent: "Suggested" }) : null), h("small", { dir: "auto", textContent: words_ }))), () => lessonGo(id));
      teamBox = b.way === "orch" ? h("div", { class: "br-team-box" }) : null;
      fill(startBox, h("section", { class: "rv-sec br-go-sec", "aria-labelledby": "br-go-h" }, h("header", {}, h("h2", { id: "br-go-h", textContent: "How to start" })),
        h("div", { role: "radiogroup", "aria-labelledby": "br-go-h" },
          radio("orch", "With an orchestrator", `${suggested && b.why ? `${b.why.replace(/\s*$/, "")} ` : ""}It plans a small team and shows you the plan before anyone starts.`, suggested),
          radio("plain", "One session", "Claude works alone, as today. Right for one small change.", false)),
        teamBox, b.way === "orch" ? h("p", { class: "quiet-line br-sets-note", "data-key": "brief-sets-note", textContent: "Mode, model and effort below are the orchestrator’s. Each role has its own." }) : null));
      if (teamBox) drawTeam();
    };

    const drawBrief = (el) => {
      const b = job.brief, out = b.left_out || [];
      orchOn = orchWanted();
      if (orchOn) {  // what this brief said, until the person changes it: kept with their edits in this browser
        if (b.way === undefined) b.way = b.start === "orchestrator" ? "orch" : "plain";
        if (b.wayOpen === undefined) b.wayOpen = b.start === "orchestrator";
        if (!Array.isArray(b.wished)) b.wished = [...(b.roles || [])];
        if (teamFor !== job.id) team = null;
      }
      startLabel = h("span", { dir: "auto", textContent: `Start in ${label(job.project)}` });
      const start = h("button", { type: "button", class: "btn primary big", "data-key": "brief-start", onclick: () => launch() }, startLabel, orchOn && !phone.matches ? h("kbd", { textContent: "⌘↩" }) : null);
      const launch = once("Starting…", async () => {
        const orch = orchNow();
        if (orch) {  // a missing skill is said before anything starts, never after
          const before = warned;
          await loadTeam(); drawTeam();
          if (team && team.missing && team.missing.length && warned !== before) { say("A role lacks a skill. It is said above Start. Press Start again to start anyway."); const w = startBox.querySelector(".or-warn"); if (w) w.scrollIntoView({ block: "nearest" }); return; }
        }
        const done = await api("/api/sessions", { project: job.project, tasks: [shownPrompt()], mode: b.mode, model: b.model, effort: b.effort, isolate: !!pref("default_worktree", false), ...(orch ? { orchestrator: true, roles: wished(), brief: job.id } : {}) });
        api("/api/brief/link", { id: job.id, session: done.ids[0], orchestrator: orch, roles: orch ? wished() : [] }).catch(() => {});  // what the brief led to
        await tick();
        go(`#/s/${done.ids[0]}`);
      }, start);
      write.onkeydown = orchOn ? (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && !e.isComposing && stage.startsWith("brief:") && !e.defaultPrevented) { e.preventDefault(); launch(); } } : null;
      startBox = orchOn ? h("div", { class: "br-go-box" }) : null;
      doc = h("div", { class: "br-rows" }); choose = h("div", { class: "br-sets" }); laterBox = h("div", {}); waysBox = h("div", {});
      sheet_ = h("section", { class: "rv-sheet br-sheet", "aria-label": "Your prompt" }, doc, h("p", { class: "br-note br-key", textContent: "Change anything. The small grey labels are notes for you and aren’t sent." }));
      leadNote = h("span", { class: "br-note", role: "status" });
      sendNote = h("p", { class: "br-long", role: "status", hidden: true, textContent: "A goal can be 4,000 characters at most. Shorten a passage, or untick a technique." });
      const m = job.memory || {}, read_ = m.lines || 0;
      fill(el, h("h1", { class: "sr-only", textContent: "Your brief" }), quote("Change it"),
        h("div", { class: "br-doc" }, h("div", {}, sheet_, startBox, laterBox,
          b.techniques.length ? h("section", { class: "rv-sec br-ways", "aria-labelledby": "br-ways-h" }, h("header", {}, h("h2", { id: "br-ways-h", textContent: "Make it stronger" }), leadNote), waysBox) : null,
          out.length ? h("details", { class: "rv-sec br-out" }, h("summary", {}, svg(UI.chev), h("h2", { textContent: "Left out on purpose" }), h("span", { class: "n", textContent: out.length })), h("ul", {}, out.map((x) => h("li", { dir: "auto" }, h("b", { textContent: x.what }), x.why ? h("span", { textContent: x.why }) : null)))) : null,
          read_ ? h("p", { class: "br-note br-mem", "data-key": "brief-memory", textContent: m.of > read_ ? `Read ${read_} of ${m.of} lines of project memory: the pinned and newest first.` : `Read ${read_} ${read_ === 1 ? "line" : "lines"} of project memory.` }) : null,
          h("p", { class: "br-note br-cost", title: "At API prices. On a Claude plan it counts towards your limits instead.", textContent: [money(job.cost) && `Writing this brief used ${money(job.cost)} of Claude`, job.seconds && `${Math.round(job.seconds)} seconds`].filter(Boolean).join(" and ") })), docSide),
        h("div", { class: "br-dock" }, sendNote, choose, h("span", { class: "grow" }), copyBtn(shownPrompt, "Copy prompt", { class: "btn big", "data-key": "brief-copy" }), start));
      if (startBox) { drawStart(); setStart(); if (orchNow() && !team) loadTeam().then(() => { if (here() && orchNow()) drawTeam(); }); }
      drawSet(); drawDoc(); drawLater(); drawWays(); place();
      told = ""; lit(doc.querySelector("[data-row=outcome]")); lesson("outcome");
    };

    // ── which of these the page shows ──
    const drawStage = () => {
      const at = route().tab || "", next = writing() ? "wait" : job && job.state === "done" && job.brief && job.brief.question ? "question" : job && job.state === "done" && job.brief && at === job.id ? "brief" : "ask";
      const key = next === "ask" ? "ask" : `${next}:${job.id}`;
      fill(wrong, next === "ask" && job && job.state === "failed" ? h("div", { class: "callout" }, h("p", { textContent: job.error }), h("button", { type: "button", class: "btn", textContent: "Try again", onclick: () => begin(answered) })) : null);
      if (key === stage) return;
      stage = key; queueMicrotask(drawStatus); slide(false); told = ""; sheet_ = doc = null;
      root.classList.toggle("docked", next === "brief" && tab === "write");
      if (next === "ask") { fill(write, ask); drawAsk(); drawWish(); drawRecent(); grow(box, 360); if (!phone.matches && tab === "write") box.focus({ preventScroll: true }); }
      else if (next === "wait") drawWait(write); else if (next === "question") drawQuestion(write); else drawBrief(write);
      if (tab === "write") view.scrollTop = 0;
    };

    // ── the last briefs ──
    let allPast = false;
    const drawRecent = () => {
      const rows = (data && data.recent) || [], most = allPast ? rows : rows.slice(0, 5);
      if (!differs(past, most.map((r) => [r.id, r.task, r.project, label(r.project), ago(r.at)]), rows.length)) return;
      past.hidden = !rows.length;
      fill(past, h("header", {}, h("h2", { textContent: "Earlier briefs" }), h("span", { class: "n", textContent: rows.length })),
        most.map((r) => { const p = project(r.project); return h("div", { class: "rv-row br-old" }, p ? mark(p, 18) : h("span", { class: "mark" }), h("a", { href: `#/brief/${r.id}`, "data-key": `brief-${r.id}` }, h("strong", { dir: "auto", textContent: r.task }), h("span", { textContent: label(r.project) })), h("time", { textContent: ago(r.at) }),
          h("button", { type: "button", class: "icon", title: "Delete this brief", "aria-label": `Delete the brief: ${r.task.slice(0, 60)}`, onclick: guard(async () => { await api("/api/brief/forget", { id: r.id }); if (job && job.id === r.id) job = null; await loadRecent(); say("Brief deleted."); }) }, uiIcon("close"))); }),
        rows.length > most.length ? link(`Show all ${rows.length}`, () => { allPast = true; drawRecent(); }) : null);
    };
    const loadRecent = async () => { try { data = await api(`/api/brief?project=${P(name)}`); if (here()) { drawRecent(); if (tab === "playbook") drawBook(); } } catch { /* the page still writes briefs without its history */ } };
    const openKept = async (id) => {
      try {
        const got = await api(`/api/brief/job/${id}`);
        if (!here() || route().tab !== id) return;
        job = got; box.value = got.task || ""; answered = null;
        if (got.state === "done" && got.brief && !got.brief.question) ready();
        drawStage();
        if (writing()) poll();
      } catch (error) { if (here() && route().tab === id) { explain(error); go("#/brief"); } }
    };

    // ── the playbook ──
    let filter = "", cat = "all", loadedFor = "", shown = route().way || "";
    const NEW = "New in Claude Code", OWN = "Your own skills", AGENTS = "Agents", TOOLS = "Connected tools", REST = "Other commands", all_ = { of: null, list: [] };
    let pressedAt = 0; // when this page last pressed Refresh: only then does it say what that found
    const everything = () => {
      if (!data) return [];
      if (all_.of !== data) { const b = data.book; all_.of = data; all_.list = [...b.techniques, ...b.more.map((m) => ({ ...m, group: REST })), ...b.skills.map((s) => ({ ...s, skill: true, group: OWN, use: `/${s.name}`, command: s.name, what: s.what || "A skill Claude Code has. It doesn’t say what it is for." })),
        ...(b.agents || []).map((a) => ({ ...a, skill: true, group: AGENTS, use: `Use the ${a.name} agent to …`, command: "", what: a.what || "An agent Claude Code has. It doesn’t say what it is for." })),
        ...(b.mcp || []).map((m) => ({ ...m, skill: true, group: TOOLS, use: `Use ${m.name} to …`, command: "", what: m.what || "A connected tool." }))]; }
      return all_.list;
    };
    const search = h("input", { class: "br-in", type: "search", placeholder: phone.matches ? "What’s the problem?" : "What’s the problem? Try “it stops too early”", "aria-label": "Search the playbook", oninput: () => { filter = search.value; drawBook(); } });
    const state_ = h("p", { class: "br-fresh" }), said_ = h("p", { id: "br-refreshed", class: "br-refreshed", role: "status" }), readWhen = h("p", { class: "br-note br-read" }), nav = h("nav", { "aria-label": "Situations" }), list = h("div", { class: "br-list" });
    book.append(h("h1", { class: "rv-line", textContent: "How can Claude work for you?" }), state_, said_, search, h("div", { class: "br-pb" }, nav, list, bookSide), readWhen);
    const loadBook = async () => {
      try { const got = await api(`/api/brief?project=${P(name)}`); if (here()) { data = got; loadedFor = name; drawBook(); drawRecent(); if (stage.startsWith("brief:")) drawWays(); } }
      catch (error) { if (here() && !data) fill(list, retryLine(error.known ? error.message : NO_ANSWER, loadBook)); }
    };
    const IN_BRIEF = ["start", "line", "after", "mode"];
    const explainWay = (t) => {
      const say1 = /^[“"]/.test(t.use || "") ? t.use.replace(/^[“"]|[”"]$/g, "") : t.use, usable = !t.gone && (t.skill || IN_BRIEF.includes(t.kind));
      say_(`book:${t.id}`, t.new ? "New in Claude Code" : "", t.name, drawing(t.draw), words(t.what), t.gone ? words("The Claude Code on this Mac no longer lists it.") : null, under("Good when", words(t.when)), under("Not when", words(t.never)),
        under("How to say it", t.use ? h("div", { class: "br-how" }, h("code", { dir: "auto", textContent: t.use }), t.use.length < 120 ? copyBtn(() => say1, "Copy", { class: "btn" }) : null) : null),
        t.used ? h("p", { class: "br-note", textContent: t.used === 1 ? "You typed it once on this Mac." : `You typed it ${t.used} times on this Mac.` }) : null,
        usable ? h("button", { type: "button", class: "btn primary big", "data-key": "book-use", textContent: "Use it in a brief", onclick: () => { wish = { id: t.id, name: t.name }; job = writing() ? job : null; stage = ""; go("#/brief"); } }) : null,
        h("p", { class: "br-links" }, docLink(t.doc)));
    };
    const light = () => list.querySelectorAll("[data-id]").forEach((el) => { const on = !slim && el.dataset.id === shown; el.classList.toggle("br-lit", on); if (on) el.setAttribute("aria-current", "true"); else el.removeAttribute("aria-current"); });
    const choose_ = (t) => { shown = t.id; light(); explainWay(t); slide(slim); };
    const entry = (t) => h("button", { type: "button", class: "rv-row br-entry", "data-id": t.id, "data-key": `way-${t.id}`, onclick: () => choose_(t) }, t.draw ? drawing(t.draw) : null,
      h("span", { class: "br-two" }, h("strong", { dir: "auto" }, t.name, t.new ? h("i", { class: "br-new", textContent: "New" }) : null), h("span", { dir: "auto", textContent: t.what })), t.used ? h("small", { class: "br-used", title: "From Claude Code’s own prompt history on this Mac", textContent: `Used ${t.used}×` }) : null);
    const drawBook = () => {
      if (!data) return;
      const { book: b } = data, all = everything(), groups_ = [...new Set(b.techniques.map((t) => t.group))], news = all.filter((t) => t.new);
      const inCat = (id) => id === "all" ? all : id === NEW ? news : all.filter((t) => t.group === id);
      const cats = [["all", "Everything"], ...(news.length ? [[NEW, NEW]] : []), ...[...groups_, ...(b.skills.length ? [OWN] : []), ...((b.agents || []).length ? [AGENTS] : []), ...((b.mcp || []).length ? [TOOLS] : []), ...(b.more.length ? [REST] : [])].map((g) => [g, g])];
      if (!cats.some(([id]) => id === cat)) cat = "all";
      const pick = (id) => { cat = id; filter = search.value = ""; drawBook(); if (book.getBoundingClientRect().top < -200) view.scrollTop = 0; };
      fill(nav, slim ? h("button", { type: "button", class: "pill big", "data-key": "book-cat", "aria-haspopup": "menu", title: "Situation", onclick: (e) => popover(e.currentTarget, cats.map(([id, text]) => ({ name: text, say: `${inCat(id).length}`, on: id === cat && !filter, run: () => pick(id) }))) }, h("span", { textContent: filter ? "Everything" : cats.find(([id]) => id === cat)[1] }), svg(UI.updown))
        : cats.map(([id, text]) => h("button", { type: "button", "data-key": `book-${id}`, "aria-pressed": id === cat && !filter ? "true" : "false", onclick: () => pick(id) }, h("span", { textContent: text }), h("b", { textContent: inCat(id).length }))));
      const sec = (title, note, rows, n) => h("section", { class: "rv-sec" }, h("header", {}, h("h2", { textContent: title }), n ? h("span", { class: "n", textContent: n }) : null, note ? h("span", { class: "br-note", textContent: note }) : null), rows);
      const got = tidy(filter) ? find(all, filter) : null;
      const worth = ((b.worth || {}).ids || []).map((id) => all.find((t) => t.id === id)).filter(Boolean);
      if (got) fill(list, got.hits.length ? sec(got.whole ? "What helps with that" : "Closest to that", "", got.hits.slice(0, 30).map(entry), got.hits.length) : h("p", { class: "empty-line", textContent: "Nothing matches. Try a simpler word, such as “check” or “repeat”." }));
      else if (cat !== "all") fill(list, sec(cat, cat === NEW ? "From the last 30 days" : cat === REST ? "In Anthropic’s own words" : "", inCat(cat).map(entry)));
      else fill(list, news.length ? sec(NEW, "From the last 30 days", news.slice(0, 5).map(entry), news.length) : null,
        worth.length ? sec("Worth trying next", b.worth.history ? "You haven’t typed these on this Mac yet" : "Good ones to start with", h("div", { class: "br-try" }, worth.map((t) => h("button", { type: "button", "data-id": t.id, "data-key": `try-${t.id}`, onclick: () => choose_(t) }, drawing(t.draw), h("strong", { textContent: t.name }), h("span", { textContent: t.when }))))) : null,
        groups_.map((g) => sec(g, "", inCat(g).map(entry))),
        h("section", { class: "rv-sec" }, h("header", {}, h("h2", { textContent: "And the rest" })), [[OWN, "Skills: yours, the project’s and plugins’"], [AGENTS, "Helpers a session can hand a part of the work to"], [TOOLS, "Apps and services Claude can reach, and what each can do"], [REST, "Every command without advice here, in Anthropic’s own words"]].filter(([g]) => inCat(g).length).map(([g, text]) => h("button", { type: "button", class: "rv-row", "data-key": `rest-${g}`, onclick: () => { pick(g); view.scrollTop = 0; } }, h("span", { class: "br-two" }, h("strong", { textContent: g }), h("span", { textContent: text })), h("small", { class: "br-used", textContent: inCat(g).length }), svg(UI.chev)))));
      const c = b.checked;
      // What the last Refresh of this page found: N new, nothing new, or that it failed. Only after a press here.
      const r = c.refresh || {}, mine = pressedAt && r.at && (r.started || r.at) >= pressedAt - 5;
      const told = c.looking ? { text: "Checking what is installed…" } : !mine ? null : r.failed ? { text: "Couldn’t ask Claude Code what is installed. Showing the last list.", bad: true }
        : r.new ? { text: `${r.new} new: ${r.names.join(", ")}${r.new > r.names.length ? ", …" : ""}.`, good: true } : { text: "Nothing new. Everything installed is here." };
      fill(state_, h("span", { textContent: c.version ? `${all.length} ways to work, for your version of Claude Code.` : `${all.length} ways to work.` }), " ",
        h("button", { type: "button", class: "rv-link br-link", "data-key": "book-refresh", textContent: c.looking ? "Checking…" : "Refresh", "aria-describedby": "br-refreshed", disabled: c.looking,
          title: "Look again at the skills, agents, commands and connected tools on this Mac", onclick: guard(async () => { pressedAt = Date.now() / 1000; await api("/api/brief/refresh", {}); c.looking = true; drawBook(); watch(); }) }));
      said_.className = `br-refreshed${told && told.bad ? " bad" : ""}${told && told.good ? " good" : ""}`;
      if (said_.textContent !== (told ? told.text : "")) said_.textContent = told ? told.text : "";
      readWhen.textContent = `${c.version ? `You have Claude Code ${c.version}.` : "Claude Code hasn’t said its version yet."} ${c.docs ? `Anthropic’s list of commands was read ${agoWords(c.docs)}.` : c.updates ? "Anthropic’s list of commands hasn’t been read yet." : "Anthropic’s list of commands is off with update checks."}`;
      if (!all.some((t) => t.id === shown)) shown = (worth[0] || all[0] || {}).id || "";
      light();
      if (tab === "playbook") { const t = all.find((x) => x.id === shown); if (t && (!slim || drawer.hidden)) explainWay(t); }
    };
    let looks = 0;
    const watch = () => { looks = 0; const again = async () => { if (!here() || looks++ > 40) return; await loadBook(); if (data && data.book.checked.looking) setTimeout(again, 1500); }; setTimeout(again, 1200); };

    // ── which tab, which brief ──
    const goTab = (id, focus) => { go(id === "playbook" ? "#/brief/playbook" : job && job.state === "done" && job.brief && !job.brief.question ? `#/brief/${job.id}` : "#/brief"); if (focus) requestAnimationFrame(() => { const el = document.getElementById(id === "playbook" ? "br-t-book" : "br-t-write"); if (el) el.focus(); }); };
    const third = () => (window.hubTemplates ? window.hubTemplates.tabFor(false) : null);  // Templates, while its switch is on (ui/templates.js)
    const drawTabs_ = () => fill(tabs, [["write", "br-t-write", "br-write", "Write a brief"], ["playbook", "br-t-book", "br-book", "Playbook"]].map(([id, at, panel, text]) => h("button", { type: "button", role: "tab", id: at, "aria-controls": panel, "aria-selected": tab === id ? "true" : "false", tabIndex: tab === id ? 0 : -1, textContent: id === "write" && matchMedia("(max-width: 359px)").matches ? "Write" : text, "aria-label": text, onclick: () => goTab(id),
      onkeydown: (e) => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); const t3 = tabs.querySelector("#br-t-tpl"); if (t3 && ((id === "write" && e.key === "ArrowLeft") || (id === "playbook" && e.key === "ArrowRight"))) { go("#/brief/templates"); requestAnimationFrame(() => { const el = document.getElementById("br-t-tpl"); if (el) el.focus(); }); } else goTab(id === "write" ? "playbook" : "write", true); } } })), third());
    const sync = () => {
      const at = route().tab || "", next = at === "playbook" ? "playbook" : "write", turned = next !== tab;
      if (turned) {
        tab = next; queueMicrotask(drawStatus); slide(false); drawTabs_(); told = ""; if (tabs.isConnected) inSight(tabs, tabs.querySelector("[aria-selected=true]"));
        write.hidden = tab !== "write"; book.hidden = tab !== "playbook";
        root.classList.toggle("docked", tab === "write" && stage.startsWith("brief:"));
        place(); view.scrollTop = 0;
      }
      if (tab === "playbook") { if (turned) drawBook(); }
      else if (/^[a-f0-9]{12}$/.test(at) && at !== opened && !(job && job.id === at)) openKept(at);
      else {
        drawStage();
        if (turned && stage.startsWith("brief:")) { fit(); lit(doc.querySelector("[data-row=outcome]")); lesson("outcome"); }
      }
      opened = at;
    };
    const take = () => {  // words another page handed over
      if (!handed) return;
      const got = handed; handed = null;
      if (writing()) api("/api/brief/stop", { id: job.id }).catch(() => {});
      job = null; stage = ""; answered = null; wish = null; saved.set("brief.now", null);
      if (got.project) { name = got.project; saved.set("brief.project", name); }
      if (got.task !== undefined) { box.value = got.task; saved.set("brief.task", got.task || null); }
      if (got.write && tidy(box.value)) requestAnimationFrame(() => { if (here()) begin(); });
    };
    const seen = new ResizeObserver(() => { if (!here()) return; const was = slim; place(); fit(); if (was !== slim) { if (data) drawBook(); if (stage.startsWith("brief:")) drawWays(); } });
    page.update = () => { if (stage.startsWith("brief:") && orchWanted() !== orchOn) { stage = ""; drawStage(); } take(); sync(); if (tpl) tpl.update(); if (!tabs.querySelector("#br-t-tpl") !== !third()) drawTabs_(); const moved = settleProject(); if (stage === "ask") { drawAsk(); drawRecent(); } if (moved || loadedFor !== name) { loadedFor = name; loadBook(); } };
    page.leave = () => { if (tpl) tpl.leave(); clearTimeout(timer); seen.disconnect(); document.removeEventListener("pointerdown", outside, true); };
    setTop([tail("Brief"), tabs], [], true);
    edgeCue(tabs)();
    bind(() => stage === "ask" && tab === "write" ? [["⌘↩", "write the brief"]] : orchOn && stage.startsWith("brief:") && tab === "write" ? [["⌘↩", "start"]] : []);
    const given = !!handed;
    take(); sync(); seen.observe(root);
    document.fonts.ready.then(() => { if (here()) fit(); });
    loadedFor = name;
    loadBook().then(() => { if (data && data.book.checked.looking) watch(); });
    const held_ = saved.get("brief.now", null);  // one that was still being written, or asked a question, when you left
    if (tab === "write" && !opened && !given && /^[a-f0-9]{12}$/.test(held_ || "")) api(`/api/brief/job/${held_}`).then((got) => { if (!here() || job || got.state === "stopped" || saved.get("brief.now", null) !== held_) return; job = { ...got }; if (writing()) { drawStage(); poll(); } else landed(); }, () => saved.set("brief.now", null));
  }

  // For the other pages:
  // - carry({ project, task, write }) opens Brief with these words and this project in its box. Nothing is sent: the
  //   person presses "Write my brief". With `write: true` it starts writing at once, which uses their Claude plan, so
  //   only a button that says so may pass it. Every field is optional; what is left out stays as it was.
  // - page draws #/brief for app.js, and promptOf(brief, places) is the prompt as it is sent.
  const carry = ({ project: to, task, write = false } = {}) => {
    handed = { project: to, task: task === undefined ? undefined : String(task).slice(0, 6000), write: !!write };
    if (route().name === "brief" && !route().tab) render(); else go("#/brief");
  };
  // - drawing(id), roleMark(id, px), BEGIN, usedIn(brief, away), COMPETES and STOP are the Brief's own drawings, role
  //   marks, starting rows and rules, for New session's suggested setup (ui/newsession.js): one table, never a copy.
  window.hubBrief = { page: page_, promptOf, carry, drawing, roleMark, BEGIN, usedIn, COMPETES, STOP };
})();
