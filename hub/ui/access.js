"use strict";
// Paired devices (spec, Phase 5): the section on Settings › Access (this browser, the switch "Changes only from paired
// devices", a pairing nobody finished, the list), the pairing block `.pd-pair` that opens in place wherever pairing is
// asked for, "Pair another device" (`.pd-give`), the line `.pd-need` that says a browser isn't paired (before the press
// where he goes to act, after it everywhere else), and Home's one row for a pairing nobody finished. Everything reads
// /api/access (hub_access.py). A code is never copied or selectable here, and nothing pressed before pairing is sent
// again after it.
//
// The one shared handler: every request the pages make goes through fetch, so this file watches fetch's answers, and a
// 403 that says `unpaired` shows the line under the control that was pressed (or at the top of the page when that has
// no row), with Pair this browser. app.js's own error toast stays quiet for it (error.unpaired). With nothing paired and
// the switch off, nothing here draws or asks anything outside Settings › Access.
(() => {
  const K = window.hubKit;
  const hk = K.h;  // only ever sets text
  const realFetch = window.fetch.bind(window);
  const NO_ANSWER_ = "The hub didn't answer. Check the connection and try again.";
  const A = { mine: null, data: null, err: "", at: 0, busy: false, asOf: 0, el: null, slots: null, pair: null, give: null, press: null, need: null, confirm: null, rename: null, removing: K.bag(), toastTimer: 0 };

  // ── Words and times ──
  const hhmm = (at) => new Date(at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const dayShort = (at) => new Date(at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const dayTime = (at) => `${dayShort(at)}, ${hhmm(at)}`;
  const sameDay = (at) => new Date(at * 1000).toDateString() === new Date().toDateString();
  const q = (name) => `\u201c${name}\u201d`;
  const spaced = (code) => `${code.slice(0, 3)} ${code.slice(3)}`;
  const spoken = (code) => `${code.slice(0, 3).split("").join(" ")}, ${code.slice(3).split("").join(" ")}`;
  const usedWords = (d) => {
    if (!d.used_at || d.used_at - d.paired_at < 2) return "Not used yet";
    const s = Date.now() / 1000 - d.used_at;
    if (s < 90) return "Last used just now";
    if (s < 3600) return `Last used ${Math.round(s / 60)} min ago`;
    if (s < 86400) return `Last used ${Math.round(s / 3600)} h ago`;
    if (s > 90 * 86400) return `Last used ${dayShort(d.used_at)}, ${Math.round(s / (30 * 86400))} months ago`;
    return `Last used ${dayShort(d.used_at)}`;
  };
  const still = () => (typeof stillMotion === "function" ? stillMotion() : matchMedia("(prefers-reduced-motion: reduce)").matches);

  // ── What this browser is: {on, paired, any}, from the settings answer at load and from every answer since ──
  const mine = () => A.mine || (typeof settingsData !== "undefined" && settingsData && settingsData.paired_devices) || null;
  const locked = () => { const m = mine(); return !!(m && m.on && !m.paired); };
  const setMine = (next) => {
    const before = JSON.stringify(mine());
    A.mine = next;
    if (JSON.stringify(next) !== before) {
      if (typeof settingsData !== "undefined" && settingsData) settingsData.paired_devices = next;
      if (!locked()) document.querySelectorAll(".pd-need-box").forEach((x) => x.remove());
      window.dispatchEvent(new Event("hub:access"));
      window.dispatchEvent(new Event("hub:settings"));  // every page that draws a before-press line draws again
      if (window.hubRoles && hubRoles.redraw) hubRoles.redraw();
    }
  };
  window.addEventListener("hub:settings", () => { if (!A.mine && typeof settingsData !== "undefined" && settingsData && settingsData.paired_devices) window.dispatchEvent(new Event("hub:access")); });

  // ── The server: this file's own calls never trip the shared handler ──
  const fail = (message, more) => Object.assign(new Error(message), { known: true }, more);
  const call = async (method, path, body) => {
    const options = method === "GET" ? {} : { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) };
    const response = await realFetch(path, options).catch(() => { throw fail(NO_ANSWER_, { offline: true, status: 0, data: {} }); });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw fail(typeof data.error === "string" && data.error ? data.error : NO_ANSWER_, { status: response.status, data });
    return data;
  };
  // take(d, now): the answer drawn. `now` for the answer to his own press: drawn at once, even with the focus in a field
  // of the section (the field is his and the press ended it); a look of its own waits for the field (hubKit's rule).
  const take = (d, now = true) => {
    A.data = d; A.err = ""; A.at = Date.now(); A.asOf = Date.now() / 1000;
    setMine({ on: !!d.on, paired: !!d.paired, any: (d.devices || []).length > 0 });
    drawSection(now);
  };
  const fresh = (force) => {
    if (A.busy || (!force && Date.now() - A.at < 4000)) return Promise.resolve();
    A.busy = true;
    return call("GET", "/api/access").then((d) => take(d, false), (e) => { A.err = e.message || NO_ANSWER_; drawSection(); }).finally(() => { A.busy = false; });
  };

  // ── The shared handler: a refusal for want of pairing, wherever it came from ──
  // The press it answers: the control pressed last (a click, Enter or Space), so the line goes under its row.
  // Its row is kept by what names it too (data-setting, data-key), so a page that drew the row again still finds it.
  const ROWS = ".pd-dev, .set-row, .rv-row, .ro-item, .tp-item, .tp-row, .dr-change, .dr-acts, .applybar, .qrow, .hm-wait, li";  // .dr-acts, .applybar: a memory change on Dreams
  const rowName = (row) => (row && row.dataset ? (row.dataset.setting ? `[data-setting="${CSS.escape(row.dataset.setting)}"]` : row.dataset.key ? `[data-key="${CSS.escape(row.dataset.key)}"]` : "") : "");
  const notePress = (e) => {
    const t = e.target && e.target.closest && e.target.closest("button, a, [role=switch], [role=button], input, select, textarea");
    if (!t || t.closest(".pd-pair, .pd-need-box")) return;
    const row = t.closest(ROWS);
    A.press = { el: t, at: Date.now(), row, rowName: rowName(row), key: t.dataset && t.dataset.key };
  };
  window.addEventListener("pointerdown", notePress, true);
  window.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") notePress(e); }, true);
  window.fetch = async (input, init) => {
    const response = await realFetch(input, init);
    try {
      const method = String((init && init.method) || (input && input.method) || "GET").toUpperCase();
      const url = new URL(typeof input === "string" ? input : input.url, location.href);
      if (response.status === 403 && method !== "GET" && url.origin === location.origin && url.pathname.startsWith("/api/") && !url.pathname.startsWith("/api/access/")) {
        response.clone().json().then((data) => { if (data && data.unpaired) refused(); }, () => {});
      }
    } catch { /* the answer is the caller's either way */ }
    return response;
  };
  const refused = () => {
    const m = mine() || {};
    setMine({ on: true, paired: false, any: true });
    if (m.on && !m.paired && A.need && A.need.isConnected && A.need.contains(document.activeElement)) return;
    const press = A.press && Date.now() - A.press.at < 20000 ? A.press : null;
    // A place that draws its own line before the press (a session's message box: data-pd-at) has it now: the focus goes
    // there, and nothing is put at the top of the page.
    const own = press && press.el.isConnected && press.el.closest("[data-pd-at]");
    const ownButton = own && own.querySelector(".pd-need [data-key=pd-need-pair]");
    if (ownButton) { ownButton.focus({ preventScroll: true }); return; }
    const view_ = document.getElementById("view");
    let row = press && press.row && press.row.isConnected ? press.row : press && press.rowName && view_ ? view_.querySelector(press.rowName) : null;
    if (row && (!view_ || !view_.contains(row))) row = null;
    let pressed = press && press.el.isConnected ? press.el : null;
    if (!pressed && row && press.key) pressed = row.querySelector(`[data-key="${CSS.escape(press.key)}"]`);
    if (!pressed && row) pressed = row.querySelector("button, [role=switch], input, select");
    if (A.need) A.need.remove();  // one line of this kind at a time: a new one replaces the old
    const line = needLine("after", { from: pressed, float: !row });
    A.need = line;
    if (row) row.after(line);
    else if (view_) view_.prepend(line);
    const button = line.querySelector("[data-key=pd-need-pair]");
    if (button) button.focus({ preventScroll: false });
  };

  // ── The line `.pd-need`: one sentence and Pair this browser ──
  const NEED = {
    answer: "This browser isn't paired, so it can read this and not answer it.",
    message: "This browser isn't paired, so it can't write to a session.",
    settings: "This browser isn't paired: settings can be read here, not changed.",
    home: "This browser isn't paired: it can read everything and change nothing.",
    after: "This browser isn't paired, so that wasn't done.",
  };
  // The line and, once Pair this browser is pressed, the pairing block under it: one box, so a page that draws its part
  // again keeps both (need(kind, holder) gives the same box back while this browser isn't paired).
  const needLine = (kind, opts = {}) => {
    const wrap = hk("div", { class: `pd-need-box${opts.float ? " pd-float" : ""}` });
    const box = hk("div", { class: "pd-need", role: kind === "after" ? "alert" : undefined, "data-key": `pd-need-${kind}` });
    const button = hk("button", { type: "button", class: "btn", "data-key": "pd-need-pair", "aria-expanded": "false" }, "Pair this browser");
    button.onclick = () => openPair({ from: opts.from && opts.from.isConnected ? opts.from : null, button, after: box });
    box.append(hk("span", { class: "pd-need-t", textContent: NEED[kind] || NEED.after }), button);
    wrap.append(box);
    return wrap;
  };
  // For a page: the line to show before the press, or null when this browser may change things.
  const need = (kind, holder) => {
    if (!locked()) { if (holder) holder.pdNeed = null; return null; }
    if (holder && holder.pdNeed && holder.pdNeed.kind === kind) return holder.pdNeed.el;
    const el = needLine(kind);
    if (holder) holder.pdNeed = { kind, el };
    return el;
  };
  // For a page's answer keys: true (and the focus moved to the line) when the key must answer nothing.
  const keyBlocked = (within) => {
    if (!locked()) return false;
    const box = (within && within.querySelector && within.querySelector(".pd-need [data-key=pd-need-pair]")) || document.querySelector("#view .pd-need [data-key=pd-need-pair]");
    if (box) box.focus();
    return true;
  };

  // ── The pairing block `.pd-pair` ──
  // One at a time in the whole page. It opens directly under `after`, the button that opened it says aria-expanded,
  // Esc is Cancel and the focus goes back to that button.
  const closePair = (how = "cancel", focusBack = true) => {
    const P = A.pair;
    if (!P) return;
    A.pair = null;
    clearInterval(P.poll);
    if (how === "cancel" && P.pairing && P.state === "waiting") call("POST", "/api/access/pair/cancel", { pairing: P.pairing }).catch(() => {});
    if (P.button) P.button.setAttribute("aria-expanded", "false");
    const gone = () => P.el.remove();
    if (still()) gone(); else { P.el.classList.add("pd-closing"); setTimeout(gone, 160); }
    if (focusBack && P.button && P.button.isConnected) P.button.focus();
  };
  const openPair = ({ from = null, button = null, after = null, place = null } = {}) => {
    if (A.pair && A.pair.button === button) { A.pair.field.focus(); return; }
    closePair("cancel", false);
    closeGive(false);
    const m = mine() || {};
    const id = `pd-pair-${Date.now()}`;
    const P = A.pair = { from, button, pairing: "", until: 0, state: "", poll: 0, mac: !m.any, busy: false };
    const title = hk("div", { class: "pd-title", id: `${id}-t` });
    const where = hk("p", { class: "pd-where" });
    const field = hk("input", { class: "inp pd-code", type: "text", inputmode: "numeric", autocomplete: "one-time-code", spellcheck: false, "aria-labelledby": `${id}-t`, "aria-describedby": `${id}-u ${id}-e`, maxLength: 7, "data-key": "pd-code" });
    const until = hk("p", { class: "pd-until", id: `${id}-u` });
    const err = hk("div", { class: "pd-err", id: `${id}-e` });
    const pair = hk("button", { type: "button", class: "btn primary", "data-key": "pd-pair-go", disabled: true }, "Pair");
    const cancel = hk("button", { type: "button", class: "btn quiet", "data-key": "pd-pair-cancel" }, "Cancel");
    const atMac = hk("div", { class: "pd-atmac" });
    const foot = hk("p", { class: "pd-foot" });
    P.el = hk("div", { class: "pd-pair", role: "group", "aria-labelledby": `${id}-t`, "data-key": "pd-pair" }, title, where, field, until, err, hk("div", { class: "pd-acts" }, pair, cancel), atMac, foot);
    Object.assign(P, { title, where, field, untilEl: until, err, pairBtn: pair, atMac, foot });
    if (button) button.setAttribute("aria-expanded", "true");
    if (place) place(P.el); else if (after) after.after(P.el); else (document.getElementById("view") || document.body).prepend(P.el);
    if (!still()) { P.el.classList.add("pd-opening"); requestAnimationFrame(() => requestAnimationFrame(() => P.el.classList.remove("pd-opening"))); }
    const digits = () => field.value.replace(/\D/g, "").slice(0, 6);
    let sent = "";
    field.addEventListener("input", () => {
      const d = digits();
      const shown_ = d.length > 3 ? spaced(d) : d;
      if (field.value !== shown_) field.value = shown_;
      field.removeAttribute("aria-invalid");
      pair.disabled = d.length !== 6 || field.readOnly;
      if (d.length === 6 && d !== sent) submit();
    });
    field.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); if (digits().length === 6) submit(); } });
    P.el.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closePair("cancel"); } });
    cancel.onclick = () => closePair("cancel");
    pair.onclick = () => submit();
    const submit = async () => {
      const d = digits();
      if (d.length !== 6 || P.busy || field.readOnly) return;
      sent = d;
      P.busy = true; field.readOnly = true; pair.setAttribute("aria-busy", "true");
      try {
        const done = await call("POST", "/api/access/pair/finish", { ...(P.mac && P.pairing ? { pairing: P.pairing } : {}), code: d });
        P.state = "paired";
        paired(done, P);
      } catch (e) {
        field.readOnly = false; pair.removeAttribute("aria-busy");
        showError(P, e);
      } finally { P.busy = false; }
    };
    P.submit = submit;
    if (P.mac) askMac(P); else codeFromDevice(P);
    return P;
  };
  const codeFromDevice = (P) => {
    P.mac = false;
    K.text(P.title, "Pair this browser");
    K.text(P.where, "Type the 6 digits from a paired device: there, open Settings › Access and press Pair another device.");
    K.text(P.untilEl, "");
    const show = hk("button", { type: "button", class: "btn quiet", "data-key": "pd-show-mac" }, "Show the code on its screen");
    show.onclick = () => askMac(P);
    P.atMac.replaceChildren(hk("span", { textContent: "At the Mac? " }), show);
    K.text(P.foot, "No paired device with you and not at the Mac? Then this browser can't be paired now. Everything stays readable; pair it when you're back at the Mac.");
    P.field.focus();
  };
  const askMac = async (P, focus = "field") => {
    P.mac = true;
    K.text(P.title, "Type the code on your Mac's screen");
    K.text(P.where, "Asking the Mac…");
    P.atMac.replaceChildren();
    K.text(P.foot, (mine() || {}).any ? "" : "Not at the Mac? The first device has to be paired there. Nothing is locked meanwhile: with no device paired the hub works as before.");
    P.err.replaceChildren(); P.field.value = ""; P.field.readOnly = false; P.pairBtn.disabled = true;
    try {
      const got = await call("POST", "/api/access/pair/start", {});
      if (A.pair !== P) { call("POST", "/api/access/pair/cancel", { pairing: got.pairing }).catch(() => {}); return; }
      Object.assign(P, { pairing: got.pairing, until: got.until, state: "waiting" });
      K.text(P.where, "The Mac is showing 6 digits. Type them here and nowhere else.");
      K.text(P.untilEl, `It works until ${hhmm(got.until)}.`);
      clearInterval(P.poll);
      P.poll = setInterval(() => pollMac(P), 2000);
      if (focus === "field") P.field.focus();
    } catch (e) {
      if (A.pair !== P) return;
      K.text(P.where, "");
      showError(P, e, true);
    }
  };
  const pollMac = async (P) => {
    if (A.pair !== P || !P.pairing || P.busy) return;
    try {
      const s = await call("GET", `/api/access/pair/poll/${encodeURIComponent(P.pairing)}`);
      if (A.pair !== P || s.state === "waiting" || s.state === "unknown") return;
      clearInterval(P.poll);
      P.state = s.state;
      if (s.state === "not-me") showError(P, fail("The request was refused at the Mac. Nothing was paired.", { data: { refused: true } }));
      else if (s.state === "ran-out") showError(P, fail(`That code ran out at ${hhmm(s.until)}. Nothing was paired.`, { data: { ran_out: true, until: s.until } }));
    } catch { /* the next poll asks again */ }
  };
  const errLine = (P, words, action, opts = {}) => {
    const box = hk("div", { class: "fail-line", role: "alert" }, hk("span", { textContent: words }), action);
    P.err.replaceChildren(box);
    if (opts.focus) opts.focus.focus();
  };
  const showError = (P, e, fromStart = false) => {
    const d = e.data || {};
    const again = (word, fn, key = "pd-again") => { const b = hk("button", { type: "button", class: "btn", "data-key": key }, word); b.onclick = fn; return b; };
    if (d.wrong) {
      P.field.setAttribute("aria-invalid", "true");
      errLine(P, P.mac ? e.message : "That isn't the code, or it ran out. Ask the paired device for a new one.");
      P.field.focus(); P.field.select();
      return;
    }
    clearInterval(P.poll);
    P.state = "ended";
    if (!e.offline) { K.text(P.where, ""); K.text(P.untilEl, ""); }  // a dead code: only what happened stays, with its button
    if ((d.cancelled || e.status === 429) && d.again_at && d.again_at * 1000 > Date.now()) {
      P.field.value = ""; P.field.readOnly = true; P.pairBtn.disabled = true;
      const b = again(e.status === 429 ? "Try again" : "Ask for a new code", () => { if (b.getAttribute("aria-disabled") !== "true") askMac(P); });
      b.setAttribute("aria-disabled", "true");
      errLine(P, e.message, b, { focus: b });
      const wait = Math.max(0, d.again_at * 1000 - Date.now());
      setTimeout(() => { if (A.pair !== P || !b.isConnected) return; b.removeAttribute("aria-disabled"); K.text(P.err.querySelector(".fail-line > span"), "You can ask for a new code now."); }, wait + 200);
      return;
    }
    if (d.ran_out) {
      if ((mine() || {}).any && !P.mac) { errLine(P, "That code ran out. Nothing was paired. Ask the paired device for a new one."); P.field.focus(); return; }
      const b = again("Show a new code", () => askMac(P));
      errLine(P, e.message, b, { focus: b });
      return;
    }
    if (d.refused) { const b = again("Ask again", () => askMac(P)); errLine(P, e.message, b, { focus: b }); return; }
    if (d.nodialog) { const b = again("Try again", () => askMac(P)); errLine(P, e.message, b, { focus: b }); return; }
    if (d.busy || e.status === 429) { const b = again("Try again", () => askMac(P)); errLine(P, e.message, b, { focus: b }); return; }
    if (e.offline) {
      P.state = P.pairing ? "waiting" : "";
      const words = P.until ? `The hub didn't answer, so nothing was paired. Your code may still work: try again before ${hhmm(P.until)}.` : "The hub didn't answer, so nothing was paired.";
      const b = again("Try again", () => (fromStart ? askMac(P) : P.submit()));
      errLine(P, words, b, { focus: b });
      return;
    }
    const b = P.mac ? again("Show a new code", () => askMac(P)) : null;
    errLine(P, e.message, b, { focus: b || P.field });
  };
  // Paired: the block closes, every line goes, the answers come alive; nothing pressed before is sent again.
  const paired = (done, P) => {
    const first = !!done.first, name = done.device && done.device.name;
    setMine({ on: !!done.on, paired: true, any: true });
    if (typeof settingsData !== "undefined" && settingsData && settingsData.values && first) { settingsData.values = { ...settingsData.values, access_paired_only: true }; if (typeof SETTINGS !== "undefined") SETTINGS.access_paired_only = true; }
    const onAccess = !P.from && P.button && A.el && A.el.contains(P.button);
    closePair("done", false);
    document.querySelectorAll(".pd-need-box").forEach((x) => x.remove());
    A.need = null;
    say(first ? `Paired as ${q(name)}. Changes now come only from paired devices.` : onAccess ? `Paired as ${q(name)}.` : "Paired. This browser can change things now.");
    if (P.from && P.from.isConnected) { const from = P.from; setTimeout(() => from.isConnected && from.focus(), 0); }
    else if (onAccess || (A.el && A.el.isConnected)) focusLater("pd-this");
    fresh(true);
  };

  // ── A notice with an Undo, for 8 seconds, in the hub's own toast place ──
  const say = (words, undo) => {
    const t = document.getElementById("toast");
    if (!t) return;
    clearTimeout(A.toastTimer);
    if (typeof toast === "function") clearTimeout(toast.timer);
    t.classList.remove("sticky");
    const kids = [hk("span", { textContent: words })];
    if (undo) { const b = hk("button", { type: "button", class: "pd-undo", "data-key": "pd-undo" }, "Undo"); b.onclick = undo; kids.push(" ", b); }
    t.replaceChildren(...kids);
    t.classList.toggle("pd-has-undo", !!undo);
    t.classList.add("show");
    A.toastTimer = setTimeout(() => { t.classList.remove("show", "pd-has-undo"); }, undo ? 8000 : 5000);
  };

  // ── Pair another device `.pd-give` ──
  const closeGive = (focusBack = true, cancel = true) => {
    const G = A.give;
    if (!G) return;
    A.give = null;
    clearInterval(G.poll);
    if (cancel && G.state === "waiting") call("POST", "/api/access/pair/cancel", { give: G.id }).catch(() => {});
    if (G.button) G.button.setAttribute("aria-expanded", "false");
    const gone = () => G.el.remove();
    if (still()) gone(); else { G.el.classList.add("pd-closing"); setTimeout(gone, 160); }
    if (focusBack && G.button && G.button.isConnected) G.button.focus();
  };
  // `qr`: "Pair an iPhone": the same code, and a QR of the hub's address with it that the Context Hub app opens.
  // `address`: this browser isn't paired, so it has no code to give: the address only, and the app asks the Mac.
  const openGive = async (button, after, how = {}) => {
    if (A.give) { const same = A.give.button === button; closeGive(true); if (same) return; }
    closePair("cancel", false);
    const id = `pd-give-${Date.now()}`;
    const G = A.give = { button, id: "", state: "", poll: 0, qr: !!how.qr, address: !!how.address };
    const title = hk("div", { class: "pd-title", id: `${id}-t` }, G.address ? "Scan this with the iPhone" : G.qr ? "Scan this with the iPhone, or type the code" : "Type this on the other device");
    const body = hk("div", { class: "pd-give-body" }, hk("p", { class: "pd-where", role: "status", textContent: "Asking the hub for a code…" }));
    G.el = hk("div", { class: "pd-pair pd-give", role: "group", "aria-labelledby": `${id}-t`, "data-key": "pd-give", tabindex: "-1" }, title, body);
    G.el.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeGive(true); } });
    G.el.addEventListener("copy", (e) => e.preventDefault());
    G.body = body; G.title = title;
    button.setAttribute("aria-expanded", "true");
    after.after(G.el);
    if (!still()) { G.el.classList.add("pd-opening"); requestAnimationFrame(() => requestAnimationFrame(() => G.el.classList.remove("pd-opening"))); }
    if (G.address) showAddress(G); else newCode(G);
  };
  // The block grows below its row; on a phone that is often below the screen, so it scrolls into view once drawn.
  // It waits for the block's opening (max-height from 0): measured while it opens, it seems to fit already.
  const inFrame = (G) => {
    const go = () => { if (A.give === G && G.el.isConnected) G.el.scrollIntoView({ block: "nearest", behavior: still() ? "auto" : "smooth" }); };
    if (still()) return go();
    G.el.classList.remove("pd-opening");
    setTimeout(go, 200);  // the opening takes 160 ms
  };
  const access = () => (typeof settingsData !== "undefined" && settingsData && settingsData.access) || {};
  const hubOrigin = () => access().origin || location.origin;
  // Settings › Features › iPhone app (off by default): off, Access draws no iPhone row. The app's own routes keep working.
  const iphoneOn = () => typeof pref === "function" && pref("feature_iphone", false) === true;
  // Four pixels a module (the SVG's viewBox counts modules), so every module is whole pixels at any version.
  const qrImage = (svg, words) => {
    const n = Number((/viewBox="0 0 (\d+) /.exec(svg) || [])[1]) || 49;
    return hk("img", { class: "pd-qr", src: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`, alt: words, width: String(n * 4), height: String(n * 4), "data-key": "pd-qr", draggable: "false" });
  };
  const showAddress = async (G) => {
    try {
      const got = await call("GET", "/api/access/qr");
      if (A.give !== G) return;
      const close = hk("button", { type: "button", class: "btn quiet", "data-key": "pd-give-cancel" }, "Close");
      close.onclick = () => closeGive(true);
      G.body.replaceChildren(
        qrImage(got.qr, "A QR code of this hub's address, for the Context Hub app"),
        hk("p", { class: "pd-where", textContent: "Scan it with the iPhone's camera to open this hub in the Context Hub app. The app then asks for a code, which this Mac shows." }),
        hk("div", { class: "pd-acts" }, close));
      G.el.focus({ preventScroll: true });
      inFrame(G);
    } catch (e) {
      if (A.give !== G) return;
      const b = hk("button", { type: "button", class: "btn", "data-key": "pd-again" }, "Try again");
      b.onclick = () => showAddress(G);
      G.body.replaceChildren(hk("div", { class: "fail-line", role: "alert" }, hk("span", { textContent: e.offline ? "The hub didn't answer, so there is no address to show yet." : e.message }), b));
      b.focus();
    }
  };
  const newCode = async (G) => {
    try {
      const got = await call("POST", "/api/access/pair/code", G.qr ? { qr: true } : {});
      if (A.give !== G) { call("POST", "/api/access/pair/cancel", { give: got.give }).catch(() => {}); return; }
      Object.assign(G, { id: got.give, state: "waiting" });
      K.text(G.title, G.qr ? "Scan this with the iPhone, or type the code" : "Type this on the other device");
      const cancel = hk("button", { type: "button", class: "btn quiet", "data-key": "pd-give-cancel" }, "Cancel this code");
      cancel.onclick = () => closeGive(true);
      G.body.replaceChildren(
        ...(G.qr && got.qr ? [qrImage(got.qr, `A QR code that pairs the Context Hub app, with the code ${spoken(got.code)}`)] : []),
        hk("div", { class: "pd-shown", role: "img", "aria-label": spoken(got.code), "data-key": "pd-shown" }, spaced(got.code)),
        G.qr ? hk("p", { class: "pd-where pd-address", "data-key": "pd-address", textContent: `This hub's address: ${hubOrigin()}` }) : null,
        hk("p", { class: "pd-where", textContent: G.qr ? `Scan it with the iPhone's camera, or open the Context Hub app, type this address and the code. It works once, until ${hhmm(got.until)}.`
          : `On the other device open this hub, press Pair this browser and type it. It works once, until ${hhmm(got.until)}.` }),
        hk("p", { class: "pd-foot", textContent: "Type it; copying is off, because programs on this Mac can read what you copy." }),
        hk("div", { class: "pd-acts" }, cancel));
      G.el.focus({ preventScroll: true });
      inFrame(G);
      clearInterval(G.poll);
      G.poll = setInterval(() => pollGive(G), 2000);
    } catch (e) {
      if (A.give !== G) return;
      const b = hk("button", { type: "button", class: "btn", "data-key": "pd-again" }, "Try again");
      b.onclick = () => newCode(G);
      G.body.replaceChildren(hk("div", { class: "fail-line", role: "alert" }, hk("span", { textContent: e.offline ? "The hub didn't answer, so there is no code yet." : e.message }), b));
      b.focus();
    }
  };
  const pollGive = async (G) => {
    if (A.give !== G || !G.id) return;
    try {
      const s = await call("GET", `/api/access/give/poll/${encodeURIComponent(G.id)}`);
      if (A.give !== G || s.state === "waiting") return;
      clearInterval(G.poll);
      G.state = s.state;
      if (s.state === "paired") {
        const had = G.el.contains(document.activeElement) || document.activeElement === document.body;
        G.body.replaceChildren(hk("p", { class: "pd-done", role: "status", tabindex: "-1", textContent: `Paired: ${q(s.name)}.` }));
        G.title.hidden = true;
        if (had) G.body.firstChild.focus({ preventScroll: true });  // the code it had is gone: the focus stays in the block
        fresh(true);
        setTimeout(() => { if (A.give === G && had && document.activeElement === document.body && G.body.firstChild) G.body.firstChild.focus({ preventScroll: true }); }, 400);  // the list's redraw is over
        setTimeout(() => { if (A.give !== G) return; const had = G.el.contains(document.activeElement) || document.activeElement === document.body; closeGive(false, false); if (had) setTimeout(() => focusLater("pd-this"), 170); }, 6000);
      } else {
        const b = hk("button", { type: "button", class: "btn", "data-key": "pd-again" }, "Show a new code");
        b.onclick = () => newCode(G);
        G.body.replaceChildren(hk("div", { class: "fail-line", role: "alert" }, hk("span", { textContent: s.state === "ran-out" ? "That code ran out. Nothing was paired." : "That code was cancelled. Nothing was paired." }), b));
        if (G.el.contains(document.activeElement) || document.activeElement === document.body) b.focus();
      }
    } catch { /* the next poll asks again */ }
  };

  // ── Settings › Access: the section ──
  const section = () => {
    if (!A.el) {
      const head = hk("h3", { class: "set-sub pd-head", id: "paired", tabindex: "-1", "data-key": "pd-head" }, "Paired devices");
      const slots = { warn: hk("div"), lead: hk("div"), this: hk("div"), phone: hk("div"), sw: hk("div"), odd: hk("div"), list: hk("div"), others: hk("div") };
      A.slots = slots;
      A.el = hk("div", { class: "pd-section", "data-key": "pd-section" }, head, slots.warn, slots.lead, slots.this, slots.phone, slots.sw, slots.odd, slots.list, slots.others);
      // The hub didn't answer: what is kept is shown, and nothing in it can be pressed until it answers again.
      A.el.addEventListener("click", (e) => { const b = e.target.closest && e.target.closest("button, [role=switch]"); if (b && A.err && A.data && b.getAttribute("aria-disabled") === "true" && b.dataset.key !== "pd-retry") { e.preventDefault(); e.stopImmediatePropagation(); } }, true);
    }
    if (!A.data && !A.err) fresh(true); else fresh(false);
    drawSection();
    setTimeout(arrive, 0);
    return A.el;
  };
  let arrived = "";
  const arrive = () => {
    if (!A.el || !A.el.isConnected) return;
    if (/^#\/settings\/access\/paired/.test(location.hash) && arrived !== location.hash + A.at) {
      arrived = location.hash + A.at;
      const head = A.el.querySelector("#paired");
      head.scrollIntoView({ block: "start" });
      head.focus({ preventScroll: true });
    }
    // Opening the section is seeing it: Home's row goes (a paired browser's word; an unpaired one can't write it).
    const sum = typeof S !== "undefined" && S && S.access;
    if (sum && sum.unseen && (mine() || {}).paired && !A.seenSent) {
      A.seenSent = true;
      call("POST", "/api/access/attempts/seen", { what: "home" }).then(take, () => {}).finally(() => { setTimeout(() => { A.seenSent = false; }, 5000); });
    }
  };
  const offlineLine = () => {
    const b = hk("button", { type: "button", class: "btn", "data-key": "pd-retry" }, "Try again");
    b.onclick = () => { fresh(true).then(() => { const again = A.el.querySelector("[data-key=pd-retry]") || A.el.querySelector("[data-key=pd-this]"); if (again) again.focus(); }); };
    return hk("div", { class: "fail-line", role: "alert", "data-key": "pd-offline" }, hk("span", { textContent: `The hub didn't answer, so this is the list as it was at ${hhmm(A.asOf)}. Nothing here can be changed until it answers.` }), b);
  };
  // The paired devices couldn't be read at start (or weren't the hub's own): the protection is off, said loudly here and
  // on Home until a browser is paired, or a paired browser puts it away.
  const damagedLine = (d, me) => {
    const x = d.damaged;
    if (!x) return "";
    const words = x.what === "records" ? `${x.n === 1 ? "A paired device" : `${x.n} paired devices`} couldn't be read when the hub started, so ${x.n === 1 ? "it was" : "they were"} left out. Pair ${x.n === 1 ? "it" : "them"} again.`
      : "The paired devices couldn't be read, so the protection is off. Pair this browser again.";
    const away = me ? hk("button", { type: "button", class: "btn quiet", "data-key": "pd-damaged-away" }, "Put this away") : null;
    if (away) away.onclick = () => call("POST", "/api/access/attempts/seen", { what: "damaged" }).then((r) => { focusLater("pd-this"); take(r); }, (e) => say(e.message));
    return hk("div", { class: "fail-line pd-damaged", role: "alert", "data-key": "pd-damaged" }, hk("span", { textContent: words }), away);
  };
  const row = (name, help, control, key) => hk("div", { class: "set-row pd-row", "data-key": key },
    hk("div", { class: "set-label" }, hk("span", { class: "set-name", textContent: name }), help ? hk("span", { class: "set-help", textContent: help }) : null),
    hk("div", { class: "set-control" }, control));
  const drawSection = (now = false) => {
    if (!A.el) return;
    const d = A.data, m = mine() || {};
    const key = JSON.stringify([d, A.err, m, A.confirm, A.rename && A.rename.id, iphoneOn(), access().way]);
    if (now) { K.forget("pd-section"); paint(); }
    K.redrawIfChanged("pd-section", key, now ? () => {} : () => paint(), () => A.el);
  };
  // Where the focus goes once the section has drawn again (a redraw replaces the buttons): a data-key. It holds for two
  // seconds, so the draw that follows an answer still places it; without one, a control that had the focus keeps it.
  const focusLater = (key) => { A.focusNext = { key, until: Date.now() + 2000 }; setTimeout(placeFocus, 0); };
  const placeFocus = () => {
    const f = A.focusNext;
    if (!f || !A.el || !A.el.isConnected) return;
    if (Date.now() > f.until) { A.focusNext = null; return; }
    const t = A.el.querySelector(`[data-key="${f.key}"]`);
    if (t && document.activeElement !== t) t.focus();
  };
  const paint = () => {
    const was = document.activeElement, wasKey = was && A.el.contains(was) && was.dataset && was.dataset.key;
    paintNow();
    if (A.err && A.data) A.el.querySelectorAll("button, [role=switch], input").forEach((b) => { if (b.dataset.key !== "pd-retry" && !b.closest(".pd-pair")) { b.setAttribute("aria-disabled", "true"); if (b.tagName === "INPUT") b.readOnly = true; } });
    if (A.focusNext && Date.now() <= A.focusNext.until) placeFocus();
    else if (wasKey) { const t = A.el.contains(was) ? was : A.el.querySelector(`[data-key="${wasKey}"]`); if (t && document.activeElement !== t) t.focus({ preventScroll: true }); }
  };
  const paintNow = () => {
    const s = A.slots, d = A.data, m = mine() || {};
    const keepPair = A.pair && A.pair.button && s.this.contains(A.pair.button) ? A.pair : null;
    const keepGive = A.give && A.give.button && s.this.contains(A.give.button) ? A.give : null;
    const keepPhone = A.give && A.give.button && s.phone.contains(A.give.button) ? A.give : null;
    if (!d && !A.err) {
      s.lead.replaceChildren();
      s.this.replaceChildren(row("This browser", "Checking…", null, "pd-this-row"));
      [s.phone, s.sw, s.odd, s.list, s.others].forEach((x) => x.replaceChildren());
      return;
    }
    if (A.err && !d) {
      const b = hk("button", { type: "button", class: "btn", "data-key": "pd-retry" }, "Try again");
      b.onclick = () => { fresh(true).then(() => { const again = A.el.querySelector("[data-key=pd-retry]"); if (again) again.focus(); }); };
      s.this.replaceChildren(hk("div", { class: "fail-line", role: "alert" }, hk("span", { textContent: "The hub didn't answer, so this can't show which devices are paired. Nothing was changed." }), b));
      [s.lead, s.phone, s.sw, s.odd, s.list, s.others].forEach((x) => x.replaceChildren());
      return;
    }
    const devices = d.devices || [], me = devices.find((x) => x.this), any = devices.length > 0;
    const offline = !!A.err;
    s.warn.replaceChildren(offline ? offlineLine() : "", damagedLine(d, me));
    s.lead.replaceChildren(any ? "" : hk("p", { class: "set-help pd-lead", textContent: "A program on this Mac that runs as you could answer a plan in your name; pair this browser and only paired browsers can change anything." }));
    // This browser
    let thisHelp, thisBtn;
    if (me) {
      thisHelp = `Paired ${dayShort(me.paired_at)} as ${q(me.name)}.`;
      thisBtn = hk("button", { type: "button", class: "btn", "data-key": "pd-this", "aria-expanded": keepGive ? "true" : "false" }, "Pair another device");
      thisBtn.onclick = () => openGive(thisBtn, thisRow);
    } else {
      thisHelp = d.on ? "Not paired. It can read everything here and change nothing." : "Not paired.";
      thisBtn = hk("button", { type: "button", class: "btn primary", "data-key": "pd-this", "aria-expanded": keepPair ? "true" : "false" }, "Pair this browser");
      thisBtn.onclick = () => openPair({ button: thisBtn, after: thisRow });
    }
    const thisRow = row("This browser", thisHelp, thisBtn, "pd-this-row");
    s.this.replaceChildren(thisRow);
    if (keepPair) { keepPair.button = thisBtn; thisRow.after(keepPair.el); }
    if (keepGive) { keepGive.button = thisBtn; thisRow.after(keepGive.el); }
    // An iPhone: the Context Hub app pairs with a code from a paired browser (and its QR), or asks the Mac for one. The
    // app reaches only an https://….ts.net hub (api.md §2.5), so a hub on this Mac only offers nothing to press.
    const reachable = access().way !== "key";
    if (!iphoneOn()) {
      if (keepPhone) closeGive(false);
      s.phone.replaceChildren();
    } else {
      const phoneBtn = reachable ? hk("button", { type: "button", class: "btn", "data-key": "pd-phone", "aria-expanded": keepPhone ? "true" : "false" }, me ? "Pair an iPhone" : "Show the hub's address") : null;
      const phoneRow = row("An iPhone", !reachable ? "An iPhone can't reach this hub: its way in is this Mac only. Run install.sh to open it over Tailscale."
        : me ? "The Context Hub app pairs with a code from here, or by scanning it." : "The Context Hub app pairs with a code this Mac shows. Its QR gives the app this hub's address.", phoneBtn, "pd-phone-row");
      if (phoneBtn) phoneBtn.onclick = () => openGive(phoneBtn, phoneRow, me ? { qr: true } : { address: true });
      s.phone.replaceChildren(phoneRow);
      if (keepPhone && phoneBtn) { keepPhone.button = phoneBtn; phoneRow.after(keepPhone.el); } else if (keepPhone) closeGive(false);
    }
    // The switch
    const canFlip = any && !!me;
    const swHelp = !any ? "Off until a device is paired. Pairing the first one turns it on." : !me && d.on ? "Only a paired browser can change this."
      : d.on ? "On. A browser that isn't paired can read everything and change nothing." : "Off. Anything that reaches the hub as you can change things, paired or not.";
    const sw = hk("button", { type: "button", class: `switch ${d.on ? "on" : ""}`, role: "switch", "aria-checked": d.on ? "true" : "false", "aria-labelledby": "pd-sw-name", "aria-describedby": "pd-sw-help", "data-key": "pd-switch",
      "aria-disabled": canFlip ? undefined : "true" });
    sw.onclick = () => { if (canFlip) flip(sw, !d.on); };
    s.sw.replaceChildren(hk("div", { class: "set-row pd-row", "data-key": "pd-switch-row" },
      hk("div", { class: "set-label" }, hk("span", { class: "set-name", id: "pd-sw-name", textContent: "Changes only from paired devices" }), hk("span", { class: "set-help", id: "pd-sw-help", textContent: swHelp })),
      hk("div", { class: "set-control" }, sw)));
    // A pairing nobody finished
    const open = (d.attempts || []).filter((a) => a.open);
    if (open.length) {
      const last = open[0], more = open.length - 1, since = open[open.length - 1].at;
      const when = hk("b", { textContent: dayTime(last.at) });
      const parts = last.how === "outside" ? [last.what === "switch" ? "The switch was changed outside the hub on " : "The paired devices were changed outside the hub on ", when, ", and put back."]
        : last.how === "not-me" ? ["Something asked to pair on ", when, ". You refused it at the Mac."]
        : ["Something asked to pair on ", when, ` and didn't finish. It called itself ${q(last.claim || "nothing")}. Nothing was paired.`];
      if (more) parts.push(` It happened ${more} more ${more === 1 ? "time" : "times"} since ${sameDay(since) ? hhmm(since) : dayShort(since)}.`);
      const me_ = me ? hk("button", { type: "button", class: "btn quiet", "data-key": "pd-was-me" }, "That was me") : null;
      if (me_) me_.onclick = () => call("POST", "/api/access/attempts/seen", { what: "line" }).then((x) => { focusLater("pd-this"); take(x); }, (e) => say(e.message));
      s.odd.replaceChildren(hk("div", { class: "pd-odd", "data-key": "pd-odd" }, hk("span", { class: "pd-odd-t" }, parts), me_));
    } else s.odd.replaceChildren();
    // The list
    if (!any) { s.list.replaceChildren(); s.others.replaceChildren(); return; }
    const box = hk("div", { class: `pd-list${offline ? " pd-stale" : ""}`, "data-key": "pd-list" }, devices.map((x) => device(x, !!me, devices.length)));
    s.list.replaceChildren(box);
    const others = devices.filter((x) => !x.this);
    if (me && others.length >= 2) {
      if (A.confirm === "others") {
        const yes = hk("button", { type: "button", class: "btn danger", "data-key": "pd-others-yes" }, `Remove ${others.length}`);
        const keep = hk("button", { type: "button", class: "btn", "data-key": "pd-others-keep" }, "Keep them");
        yes.onclick = () => removeOthers(others);
        keep.onclick = () => { A.confirm = null; focusLater("pd-others"); drawSection(); };
        s.others.replaceChildren(hk("div", { class: "pd-confirm", role: "group", "aria-label": "Remove all others", "data-key": "pd-confirm-others", onkeydown: escKeeps(keep) },
          hk("p", { textContent: `Remove ${others.length} devices? ${others.map((x) => x.name).join(", ")}. They can read and change nothing until you pair them again.` }), hk("div", { class: "pd-acts" }, yes, keep)));
        setTimeout(() => keep.isConnected && keep.focus(), 0);
      } else {
        const b = hk("button", { type: "button", class: "btn quiet", "data-key": "pd-others" }, "Remove all others");
        b.onclick = () => { A.confirm = "others"; drawSection(); };
        s.others.replaceChildren(b);
      }
    } else s.others.replaceChildren();
  };
  // Esc in a confirm is its Keep: the confirm closes, the focus goes back to the button, the page stays.
  const escKeeps = (keep) => (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); keep.click(); } };
  const device = (x, canEdit, count) => {
    // The iPhone app's token (hub_app.py) is a paired device too: its kind is said first, under its name.
    const facts = `${x.kind === "app" ? `${/iPad$/.test(x.claim || "") ? "iPad" : "iPhone"} app · ` : ""}Paired ${dayTime(x.paired_at)} · ${usedWords(x)}`;
    const el = hk("div", { class: "pd-dev", "data-key": `pd-dev:${x.id}` });
    if (A.rename && A.rename.id === x.id) {
      const field = hk("input", { class: "inp pd-name-field", type: "text", maxLength: 40, value: A.rename.value, "aria-label": `New name for ${x.name}`, "data-key": "pd-rename-field" });
      const save = hk("button", { type: "button", class: "btn primary", "data-key": "pd-rename-save" }, "Save");
      const cancel = hk("button", { type: "button", class: "btn quiet", "data-key": "pd-rename-cancel" }, "Cancel");
      const back = () => focusLater(`pd-rename:${x.id}`);
      const done = () => { A.rename = null; drawSection(); back(); };
      field.addEventListener("input", () => { A.rename.value = field.value; });
      field.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); save.click(); } if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(); } });
      cancel.onclick = done;
      save.onclick = () => call("POST", `/api/access/devices/${x.id}`, { name: field.value }).then((r) => { A.rename = null; take(r); back(); }, (e) => { say(e.message); });
      el.append(hk("div", { class: "pd-dev-main" }, field, hk("span", { class: "set-help", textContent: facts })), hk("div", { class: "pd-dev-acts" }, save, cancel));
      setTimeout(() => { if (field.isConnected && document.activeElement !== field) { field.focus(); field.select(); } }, 0);
      return el;
    }
    const name = hk("span", { class: "pd-dev-name" }, hk("span", { class: "pd-dev-t", dir: "auto", textContent: x.name }), x.this ? hk("span", { class: "tag", textContent: "This browser" }) : null);
    el.append(hk("div", { class: "pd-dev-main" }, name, hk("span", { class: "set-help pd-facts", textContent: facts })));
    if (canEdit) {
      if (A.confirm === `last:${x.id}`) {
        const yes = hk("button", { type: "button", class: "btn danger", "data-key": "pd-last-yes" }, "Remove and turn it off");
        const keep = hk("button", { type: "button", class: "btn", "data-key": "pd-last-keep" }, "Keep it");
        yes.onclick = () => remove(x, el);
        keep.onclick = () => { A.confirm = null; focusLater(`pd-remove:${x.id}`); drawSection(); };
        el.append(hk("div", { class: "pd-confirm", role: "group", "aria-label": `Remove ${x.name}`, "data-key": "pd-confirm-last", onkeydown: escKeeps(keep) },
          hk("p", { textContent: "This is the last paired device. Removing it turns \u201cChanges only from paired devices\u201d off: a program on this Mac that runs as you could change things again, until you pair a device." }), hk("div", { class: "pd-acts" }, yes, keep)));
        setTimeout(() => keep.isConnected && document.activeElement !== keep && keep.focus(), 0);
        return el;
      }
      const ren = hk("button", { type: "button", class: "btn quiet", "data-key": `pd-rename:${x.id}`, "aria-label": `Rename ${x.name}` }, "Rename");
      const rem = hk("button", { type: "button", class: "btn quiet", "data-key": `pd-remove:${x.id}`, "aria-label": `Remove ${x.name}` }, "Remove");
      ren.onclick = () => { A.rename = { id: x.id, value: x.name }; drawSection(); };
      rem.onclick = () => { if (count === 1) { A.confirm = `last:${x.id}`; drawSection(); } else remove(x, el); };
      el.append(hk("div", { class: "pd-dev-acts" }, ren, rem));
    }
    return el;
  };
  const undoWith = (token, then) => () => call("POST", "/api/access/devices/x/undo", { token }).then((r) => { take(r); say("Put back."); then && then(); }, (e) => say(e.message));
  const remove = async (x, el) => {
    const list = A.el.querySelectorAll(".pd-dev");
    const i = [...list].indexOf(el);
    try {
      const r = await call("DELETE", `/api/access/devices/${x.id}`, {});
      A.confirm = null;
      const after = () => {
        take(r);
        const rows = A.el.querySelectorAll(".pd-dev");
        const next = rows[Math.min(i, rows.length - 1)];
        const t = next ? next.querySelector("[data-key^='pd-remove:']") || next : A.el.querySelector("[data-key=pd-this]");
        if (t) t.focus();
      };
      if (still()) after(); else { el.classList.add("pd-leaving"); setTimeout(after, 160); }
      say(r.off ? "Removed this browser, the last paired device, so \u201cChanges only from paired devices\u201d is off now." : r.this ? "Removed this browser. It can't change anything here now." : `Removed ${q(x.name)}.`,
        undoWith(r.undo, () => focusLater(`pd-remove:${x.id}`)));
    } catch (e) { say(e.message); }
  };
  const removeOthers = async (others) => {
    try {
      const r = await call("POST", "/api/access/devices/others/remove", {});
      A.confirm = null;
      focusLater("pd-this");
      take(r);
      say(`Removed ${others.length} devices.`, undoWith(r.undo, () => focusLater("pd-others")));
    } catch (e) { say(e.message); }
  };
  const flip = async (sw, to) => {
    sw.classList.toggle("on", to); sw.setAttribute("aria-checked", to ? "true" : "false");
    try {
      const r = await putSettings({ access_paired_only: to });
      if (typeof takeSettings === "function") takeSettings(r);
      if (r.paired_devices) setMine(r.paired_devices);
      A.data = { ...A.data, on: to };
      focusLater("pd-switch");
      drawSection();
    } catch (e) {
      setTimeout(() => { sw.classList.toggle("on", !to); sw.setAttribute("aria-checked", to ? "false" : "true"); }, 0);  // back in 120 ms (the switch's own transition)
      say(e.message || NO_ANSWER_);
    }
  };

  // ── Home: one row for a pairing nobody finished; the unpaired line on top ──
  const needRows = () => {
    const sum = typeof S !== "undefined" && S && S.access;
    if (!sum) return [];
    const out = [];
    if (sum.damaged) {
      const x = sum.damaged;
      out.push({ nav: "access:damaged", kind: "access", go: true, href: "#/settings/access/paired", state: "needs", what: "Pairing", at: x.at,
        title: x.what === "records" ? `${x.n === 1 ? "A paired device" : `${x.n} paired devices`} couldn't be read` : "The paired devices couldn't be read, so the protection is off",
        say: x.what === "records" ? "left out · pair again" : "Pair this browser again" });
    }
    if (sum.unseen && sum.last) {
      const n = sum.unseen, outside = sum.outside || 0;
      const words = n > 1 ? `${n} times since ${hhmm(sum.since)} · ${outside === n ? "put back" : outside ? "see what happened" : "nothing was paired"}` : sum.last.how === "outside" ? `${dayTime(sum.last.at)} · put back` : `${dayTime(sum.last.at)} · nothing was paired`;
      const title = outside === n ? (n === 1 && sum.last.what === "switch" ? "The switch was changed outside the hub" : "The paired devices were changed outside the hub")
        : outside ? "Requests to pair, and a change outside the hub" : "Something asked to pair and didn't finish";
      out.push({ nav: "access:attempt", kind: "access", go: true, href: "#/settings/access/paired", state: "needs", title, what: "Pairing", say: words, at: sum.last.at });
    }
    return out;
  };
  const homeLine = () => need("home");

  // A reload or a closed tab withdraws a code this page asked for: at pagehide (a request the browser finishes after the
  // page has gone), and, if that never left, at the next load from the id kept for this tab.
  const KEEP = "hub.pd.pending";
  const keep = () => { try { const P = A.pair, G = A.give; const x = { pairing: P && P.state === "waiting" ? P.pairing : "", give: G && G.state === "waiting" ? G.id : "" }; if (x.pairing || x.give) sessionStorage.setItem(KEEP, JSON.stringify(x)); else sessionStorage.removeItem(KEEP); } catch { /* private mode */ } };
  setInterval(keep, 1000);
  const withdraw = (x) => ["pairing", "give"].forEach((k) => { if (x && x[k]) realFetch("/api/access/pair/cancel", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ [k]: x[k] }) }).catch(() => {}); });
  window.addEventListener("pagehide", () => { withdraw({ pairing: A.pair && A.pair.state === "waiting" ? A.pair.pairing : "", give: A.give && A.give.state === "waiting" ? A.give.id : "" }); keep(); });  // kept too: the next load sends it again if this one never left
  try { const left = JSON.parse(sessionStorage.getItem(KEEP) || "null"); sessionStorage.removeItem(KEEP); withdraw(left); } catch { /* nothing kept */ }

  window.addEventListener("hashchange", () => {
    if (A.pair && !A.pair.el.isConnected) closePair("cancel", false);
    if (A.give && !A.give.el.isConnected) closeGive(false);
    setTimeout(() => {
      if (A.pair && !A.pair.el.isConnected) closePair("cancel", false);
      if (A.give && !A.give.el.isConnected) closeGive(false);
      if (A.need && !A.need.isConnected) A.need = null;
    }, 300);
  });

  window.hubAccess = { mine, locked, need, keyBlocked, section, needRows, homeLine, refresh: () => fresh(true), sig: () => JSON.stringify([mine(), A.at]), openPair };
})();
