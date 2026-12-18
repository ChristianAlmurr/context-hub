"use strict";
// What every page phase 2 and later adds shares, so each of them gets the three things phase 1 fixed once per file
// right the first time: a page never assumes its switch is on before GET /api/settings has answered, and asks nothing
// while it is off; a poll redraws only what changed, and never under typed text or a press; and a name from data
// ("constructor", "__proto__", "toString") is never looked up on Object.prototype. Plus the little things those pages
// all need: an element helper that only ever sets text, links to the outside that can't be turned against the page,
// and times written the way the rest of the hub writes them.
// A page reaches it through window.hubKit. It uses app.js's own globals (settingsData, feature, isTyping, dayOf, ago)
// only when called, so it may load before or after app.js; it touches nothing until a page calls it.
(() => {
  // ── Settings: unknown until they answered ──
  // app.js's feature() reads true until GET /api/settings has answered. Here a switch is null (unknown) until then.
  const settled = () => typeof settingsData !== "undefined" && !!settingsData;
  // A hub whose settings don't name the switch at all (an older server under newer pages) has no such feature: off, so
  // a page asks nothing of routes that server doesn't have.
  const featureOn = (name) => !settled() ? null : !(settingsData.values && Object.prototype.hasOwnProperty.call(settingsData.values, `feature_${name}`)) ? false : feature(name);
  // fn() once the settings are there: now when they are, else when they arrive. Returns a way to stop waiting.
  const whenSettings = (fn) => {
    if (settled()) { fn(); return () => {}; }
    const then = () => { if (!settled()) return; window.removeEventListener("hub:settings", then); fn(); };
    window.addEventListener("hub:settings", then);
    return () => window.removeEventListener("hub:settings", then);
  };
  // The one redraw a page owes when the settings arrive: draw() after they did, once, and only if `still()` says the
  // page that asked is still the one on screen.
  const onSettings = (draw, still = () => true) => whenSettings(() => { if (still()) draw(); });

  // ── The server, for one feature: no request at all while it is off or not yet known ──
  // An answer that isn't ok throws an Error with .known (its words are the server's), .status and the answer's own
  // fields in .data; no answer at all throws with .offline. A call made while the feature is off or unknown throws
  // with .off and sends nothing.
  const NO_ANSWER_ = "The hub didn't answer. Check the connection and try again.";
  const fail = (message, more) => Object.assign(new Error(message), { known: true }, more);
  const client = (name) => {
    const call = async (method, path, body) => {
      if (featureOn(name) !== true) throw fail("Switched off.", { off: true, status: 0 });
      const options = method === "GET" ? {} : { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) };
      const response = await fetch(path, options).catch(() => { throw fail(NO_ANSWER_, { offline: true, status: 0 }); });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw fail(typeof data.error === "string" && data.error ? data.error : NO_ANSWER_, { status: response.status, data });
      return data;
    };
    return { get: (path) => call("GET", path), post: (path, body) => call("POST", path, body), on: () => featureOn(name) === true };
  };

  // ── The rule for a draw a poll asks for ──
  // redrawIfChanged(key, data, draw, region): draw(data) only when `data` differs from what was drawn last under `key`.
  // Never while a field in `region` (an element, or a function that gives one; the page by default) has the focus, nor
  // between a press and its release anywhere in it (so the release lands on what was pressed); the draw is held and
  // done, with the newest data, when the press ends or the focus leaves the region. Returns "drawn", "held" or "same".
  // forget(key) makes the next call draw (a page left and came back). draw(data) must not throw on stale data.
  const sigs = new Map(), heldDraws = new Map();
  let pressed = null;
  const regionOf = (region) => (typeof region === "function" ? region() : region) || document.getElementById("view") || document.body;
  const fieldIn = (box) => { const a = document.activeElement; return !!(a && a !== box && box.contains(a) && typeof isTyping === "function" && isTyping(a)); };
  const busy = (box) => fieldIn(box) || !!(pressed && box.contains(pressed));
  const flush = () => {
    heldDraws.forEach((d, key) => {
      const box = regionOf(d.region);
      if (!box.isConnected) { heldDraws.delete(key); return; }
      if (busy(box)) return;
      heldDraws.delete(key);
      sigs.set(key, d.sig);
      d.draw(d.data);
    });
  };
  const later = () => setTimeout(flush, 0);  // after the click the release makes, after the focus has moved
  window.addEventListener("pointerdown", (e) => { pressed = e.target; }, true);
  ["pointerup", "pointercancel"].forEach((name) => window.addEventListener(name, () => { if (pressed) { pressed = null; later(); } }, true));
  window.addEventListener("blur", () => { if (pressed) { pressed = null; later(); } });
  window.addEventListener("keydown", (e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat && e.target && e.target.closest && e.target.closest("button, a[href], [role=button], [role=radio], [role=checkbox], label")) pressed = e.target; }, true);
  window.addEventListener("keyup", (e) => { if ((e.key === " " || e.key === "Enter") && pressed) { pressed = null; later(); } }, true);
  document.addEventListener("focusout", () => { if (heldDraws.size) setTimeout(flush, 0); }, true);
  const redrawIfChanged = (key, data, draw, region) => {
    const sig = JSON.stringify(data === undefined ? null : data);
    if (sigs.get(key) === sig && !heldDraws.has(key)) return "same";
    if (busy(regionOf(region))) { heldDraws.set(key, { sig, data, draw, region }); return "held"; }
    heldDraws.delete(key);
    sigs.set(key, sig);
    draw(data);
    return "drawn";
  };
  const forget = (key) => { sigs.delete(key); heldDraws.delete(key); };
  const holding = (region) => busy(regionOf(region));

  // ── Names from data ──
  // bag(): a map with no prototype, so bag()["constructor"] is undefined until it is set. bag(from) copies the own
  // properties of `from`. own(o, k): o[k] only when it is o's own, never Object.prototype's.
  const bag = (from) => { const b = Object.create(null); if (from && typeof from === "object") Object.keys(from).forEach((k) => { b[k] = from[k]; }); return b; };
  const own = (o, k) => (o != null && (typeof k === "string" || typeof k === "number") && Object.prototype.hasOwnProperty.call(o, k) ? o[k] : undefined);

  // ── Elements: outside text is only ever text ──
  // h(tag, attrs, ...kids) as app.js has it (on<event> listens, class, style, a DOM property where the element has
  // one, else an attribute; strings among the kids are text nodes), except that it refuses innerHTML, outerHTML and
  // srcdoc, so nothing a page passes can become markup.
  const MARKUP = new Set(["innerHTML", "outerHTML", "srcdoc", "insertAdjacentHTML"]);
  const flat = (kids) => kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false && k !== "");
  const h_ = (tag, attrs = {}, ...kids) => {
    const el = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (MARKUP.has(key)) throw new Error(`hubKit.h sets no ${key}: outside text is text`);
      if (value === undefined || value === null || (value === false && key !== "spellcheck")) continue;
      if (key.startsWith("on") && typeof value === "function") el.addEventListener(key.slice(2), value);
      else if (key === "class") el.className = value;
      else if (key === "style") el.style.cssText = value;
      else if (key in el && key !== "list" && key !== "form") el[key] = value;
      else el.setAttribute(key, value === true ? "" : value);
    }
    el.append(...flat(kids).map((k) => (k instanceof Node ? k : document.createTextNode(String(k)))));
    if ((tag === "button" || tag === "a") && attrs && attrs.title && !attrs["aria-label"] && !el.textContent.trim()) el.setAttribute("aria-label", attrs.title);
    return el;
  };
  const text = (el, value) => { const t = value === null || value === undefined ? "" : String(value); if (el.textContent !== t) el.textContent = t; return el; };
  // A link to the outside: only an https address on `host` (github.com for a pull request), opened in a new tab that
  // can't reach back (rel noopener noreferrer). Anything else gives null: the caller shows the words without a link.
  const safeUrl = (url, host) => {
    try { const u = new URL(String(url || "")); return u.protocol === "https:" && (!host || u.hostname === host) && !u.username && !u.password ? u.href : null; } catch { return null; }
  };
  const outLink = (url, host, attrs = {}, ...kids) => {
    const href = safeUrl(url, host);
    return href ? h_("a", { ...attrs, href, target: "_blank", rel: "noopener noreferrer" }, ...kids) : null;
  };

  // ── Time, as the hub writes it ──
  // ago(at): "now", "5m", "3h", then "16 Dec" (app.js's). clock(at): "14:02", "yesterday 14:02", "16 Dec 14:02".
  // atClock(at): the same in a sentence, "at 14:02", "yesterday at 14:02", "on 16 Dec at 14:02". `at` is in seconds.
  const dayGap = (at) => { const d = new Date(at * 1000), n = new Date(), day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(); return Math.round((day(n) - day(d)) / 86400000); };
  const hhmm = (at) => new Date(at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const day_ = (at) => (typeof dayOf === "function" ? dayOf(at) : new Date(at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" }));
  const clock = (at) => { if (!at) return ""; const g = dayGap(at); return g === 0 ? hhmm(at) : g === 1 ? `yesterday ${hhmm(at)}` : `${day_(at)} ${hhmm(at)}`; };
  const atClock = (at) => { if (!at) return ""; const g = dayGap(at); return g === 0 ? `at ${hhmm(at)}` : g === 1 ? `yesterday at ${hhmm(at)}` : `on ${day_(at)} at ${hhmm(at)}`; };
  const ago_ = (at) => (!at ? "" : typeof ago === "function" ? ago(at) : clock(at));
  // "5 minutes", "3 hours", "2 days": for a screen reader, where "5m" reads badly.
  const agoWords_ = (at) => { if (!at) return ""; const s = Math.max(0, Date.now() / 1000 - at); if (s < 90) return "just now"; if (s < 3600) return plural(Math.round(s / 60), "minute"); if (s < 86400) return plural(Math.round(s / 3600), "hour"); return plural(Math.round(s / 86400), "day"); };
  const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

  window.hubKit = { settled, featureOn, whenSettings, onSettings, client, redrawIfChanged, forget, holding, bag, own, h: h_, text, safeUrl, outLink, clock, atClock, ago: ago_, agoWords: agoWords_, plural };
})();
