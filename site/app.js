// Thai Lotto Lab front end. Reads the static JSON the scheduled job writes; never calls any API.
import { t, lang, setLang } from "./i18n.js?v=58";

const PAGE = document.body.dataset.page;
const KEYS = ["random", "hot", "cold", "overdue", "weighted"];
const name = (n) => t("names")[n];
const label = (k) => t("labels")[k];

function el(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else n.setAttribute(k, v);
  }
  for (const c of children.flat()) n.append(c instanceof Node ? c : document.createTextNode(String(c ?? "")));
  return n;
}

const locale = () => (lang === "th" ? "th-TH" : "en-GB");
const fmtDate = (iso) => new Intl.DateTimeFormat(locale(), { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(iso + "T00:00:00Z"));
const fmtTime = (iso) => new Intl.DateTimeFormat(locale(), { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Bangkok" }).format(new Date(iso));
const pct = (x, d = 2) => (x == null ? "–" : (x * 100).toFixed(d) + "%");
const fmtP = (p) => (p == null ? "–" : p < 0.001 ? "<0.001" : p.toFixed(3));

async function load(file) {
  const r = await fetch(`data/${file}.json`, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${file}.json: ${r.status}`);
  return r.json();
}

// Static text in the page: data-i18n (text) and data-i18n-html (our own markup from i18n.js).
function applyStatic() {
  document.documentElement.lang = lang;
  document.title = t(`title.${PAGE}`);
  for (const n of document.querySelectorAll("[data-i18n]")) n.textContent = t(n.dataset.i18n);
  for (const n of document.querySelectorAll("[data-i18n-html]")) n.innerHTML = t(n.dataset.i18nHtml);
  for (const n of document.querySelectorAll("[data-i18n-aria]")) n.setAttribute("aria-label", t(n.dataset.i18nAria));
  for (const a of document.querySelectorAll("[data-nav]")) a.classList.toggle("active", a.dataset.nav === PAGE);
  for (const o of document.querySelectorAll("#lang-list [role=option]")) {
    o.setAttribute("aria-selected", String(o.dataset.lang === lang));
    if (o.dataset.lang === lang) document.getElementById("lang-current").textContent = o.textContent;
  }
  const steps = document.getElementById("how-steps");
  if (steps) {
    steps.replaceChildren();
    for (const html of t("how.steps")) { const li = document.createElement("li"); li.innerHTML = html; steps.append(li); }
  }
}

const ORDER = ["two", "three", "digits"]; // back -> front

function setOrder(front) {
  const order = ORDER.filter((k) => k !== front).concat(front);
  for (const tk of document.querySelectorAll(".ticket")) tk.dataset.pos = order.indexOf(tk.dataset.kind);
}

let front = null; // ticket the visitor brought forward (kept across re-renders)

// ---- Envelope: drag the tear strip across to reveal the tickets ----
let openEnvelope = () => {};

function bindEnvelope() {
  const env = document.getElementById("envelope");
  if (!env) return;
  const stack = document.getElementById("stack");
  const tab = document.getElementById("env-tab");
  const zone = env.querySelector(".env-zone");
  const hint = document.getElementById("env-hint");
  const tickets = [...stack.querySelectorAll(".ticket")];
  stack.classList.add("sealed");
  tickets.forEach((tk) => (tk.inert = true));
  let x = 0, dragging = false, startX = 0, startPos = 0, opened = false;
  const width = () => zone.getBoundingClientRect().width;
  const set = (v, snap = false) => {
    x = Math.max(0, Math.min(width(), v));
    env.classList.toggle("snap", snap);
    env.classList.toggle("pulled", x > 4);
    env.style.setProperty("--x", `${x}px`);
    tab.setAttribute("aria-valuenow", String(Math.round((x / width()) * 100)));
  };
  openEnvelope = (instant = false) => {
    if (opened) return;
    opened = true;
    dragging = false;
    set(width(), true);
    env.classList.add("open");
    stack.classList.add("revealing");
    stack.classList.remove("sealed");
    tickets.forEach((tk) => (tk.inert = false));
    hint.hidden = true;
    document.getElementById("stack-hint").hidden = false;
    const done = () => { env.remove(); stack.classList.remove("revealing"); };
    if (instant) done(); else setTimeout(done, 1300);
  };
  const start = (e) => {
    if (opened) return;
    dragging = true;
    startX = e.clientX;
    startPos = x;
    env.classList.add("dragging");
    tab.setPointerCapture(e.pointerId);
    e.preventDefault();
  };
  const move = (e) => {
    if (!dragging) return;
    set(Math.max(x, startPos + e.clientX - startX)); // a torn strip can't be un-torn
    if (x >= width() * 0.97) openEnvelope();
  };
  const end = () => {
    if (!dragging) return;
    dragging = false;
    env.classList.remove("dragging");
    if (x > width() * 0.8) openEnvelope(); // otherwise it stays torn where you let go
  };
  tab.addEventListener("pointerdown", start);
  tab.addEventListener("pointermove", move);
  tab.addEventListener("pointerup", end);
  tab.addEventListener("pointercancel", end);
  tab.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight") { e.preventDefault(); set(x + width() * 0.12, true); if (x >= width() * 0.97) openEnvelope(); }
    else if (e.key === "Enter" || e.key === " " || e.key === "End") { e.preventDefault(); openEnvelope(); }
  });
  document.getElementById("env-open").addEventListener("click", () => openEnvelope());
  window.addEventListener("resize", () => { if (!opened && x > 0) set(0); });
}

function bindTickets() {
  for (const tk of document.querySelectorAll(".ticket")) {
    const go = () => { front = tk.dataset.kind; setOrder(front); };
    tk.addEventListener("click", go);
    tk.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
  }
  setOrder("digits");
}

// Big lucky digits, each with how many times it appeared underneath.
const bigDigits = (digits, counts) => el("div", { class: "t-big" }, digits.map((d, i) =>
  el("span", { class: "dg" }, el("b", {}, d), counts[i] != null ? el("small", {}, t("t.times", counts[i])) : "")));

function fill(kind, mini, ...body) {
  const tk = document.querySelector(`.ticket[data-kind="${kind}"]`);
  tk.setAttribute("aria-label", t(`t.${kind}`));
  tk.querySelector(".t-mini").textContent = mini;
  tk.querySelector(".t-body").replaceChildren(...body);
}

// Average score of the same tickets over every past round (summary from meta.json).
function renderAvgScore(S) {
  const box = document.getElementById("avg-score");
  if (!S) { box.replaceChildren(); return; }
  box.replaceChildren(el("div", { class: "score avg" },
    el("div", { class: "score-num" }, el("b", {}, S.mean.toFixed(1)), el("span", {}, "/100")),
    el("div", { class: "score-info" },
      el("div", { class: "score-h" }, t("avg.h", S.months ?? 3)),
      el("div", { class: "score-bar" }, el("i", { style: `width:${S.mean}%` })),
      el("p", { class: "score-beats" }, t("avg.beats", Math.round(S.beats_mean * 100))),
      el("p", { class: "fineprint" }, t("avg.sub", S.rounds, fmtDate(S.from), fmtDate(S.to))),
      el("details", { class: "score-how" }, el("summary", {}, t("score.how")), el("p", {}, t("score.rule"))))));
}

function renderShowcase({ lucky, guesses, meta: siteMeta }) {
  const past = view.mode === "past" && hist;
  document.getElementById("past").hidden = !past;
  document.getElementById("describe").hidden = !!past;
  document.getElementById("back-btn").hidden = !past;
  document.getElementById("history-btn").textContent = t(past ? "hist.other" : "hist.cta");
  if (past) { openEnvelope(true); return renderPast(hist.rounds[view.idx]); }
  const L = lucky.at(-1);
  if (!L) return;
  setOrder(front || "digits");
  renderAvgScore(siteMeta?.lucky_score);
  const next = guesses.find((g) => g.based_on_draw === L.based_on_draw);
  // meta.next_draw is rebuilt each run from data/schedule.json, so it reflects postponements
  // announced after the guess was published; fall back to the published estimate.
  const nextDate = next && (siteMeta?.latest_draw?.date === L.based_on_draw && siteMeta?.next_draw
    || next.target_draw_estimate);
  document.getElementById("hero-date").textContent = next
    ? t("hero.draw", fmtDate(nextDate)) : t("hero.after", fmtDate(L.based_on_draw));
  const envDate = document.getElementById("env-date");
  if (envDate) envDate.textContent = fmtDate(next ? nextDate : L.based_on_draw);
  const digits = L.digits.map((d) => d.digit).join("");
  const three = L.three.map((x) => x.number);
  const two = L.two.map((x) => x.number);
  fill("digits", digits, bigDigits(L.digits.map((d) => d.digit), L.digits.map((d) => d.count)),
    el("div", { class: "t-note" }, t("t.digitsNote", L.window_draws, Math.round(L.digits_expected_count))));
  fill("three", three.join("  "), el("div", { class: "t-row" }, three.map((n) => el("span", {}, n))), el("div", { class: "t-note" }, t("t.threeChance")));
  fill("two", two.join("  "), el("div", { class: "t-row" }, two.map((n) => el("span", {}, n))), el("div", { class: "t-note" }, t("t.twoChance")));
  document.getElementById("desc-text").textContent = t("desc.text", L.window_draws, fmtDate(L.window_from));
  document.getElementById("desc-list").replaceChildren(
    ...L.two.map((x) => el("li", {}, el("b", {}, x.number),
      el("span", {}, t("desc.two", x.count, L.window_draws, L.two_expected_count.toFixed(1), fmtDate(x.last_seen))))),
    ...L.three.slice(0, 2).map((x) => el("li", {}, el("b", {}, x.number),
      el("span", {}, t("desc.three", x.count, L.three_expected_count.toFixed(2), fmtDate(x.last_seen))))));
  const meta = [t("meta.based", fmtDate(L.based_on_draw))];
  if (next) meta.push(t("meta.published", fmtTime(next.published_at)));
  document.getElementById("desc-meta").textContent = meta.join(" ");
}


// ---- Past rounds -------------------------------------------------------------
let view = { mode: "next", idx: null };
let hist = null;

const numSpan = (n, mark, kind) =>
  el("span", { class: mark ? `num hit-${mark}` : "num" }, n, mark ? el("small", {}, t(`mark.${kind}.${mark}`)) : "");

function renderPast(r) {
  document.getElementById("hero-date").textContent = t("hist.eyebrow", fmtDate(r.date));
  document.getElementById("hero-h1").textContent = t("hist.h1");
  document.getElementById("hero-sub").textContent = r.published_at ? t("hist.subPub") : t("hist.subBack", fmtDate(r.based_on_draw));
  const k = r.digit_hits.filter(Boolean).length;
  fill("digits", r.digits, bigDigits([...r.digits], r.digit_counts || []), el("div", { class: "t-note" }, t("hist.digitsNote", k)));
  fill("three", r.three.join("  "), el("div", { class: "t-row" }, r.three.map((n) => numSpan(n, r.three_marks[n], "three"))), el("div", { class: "t-note" }, t("t.threeChance")));
  fill("two", r.two.join("  "), el("div", { class: "t-row" }, r.two.map((n) => numSpan(n, r.two_marks[n], "two"))), el("div", { class: "t-note" }, t("t.twoChance")));
  setOrder(r.two_any ? "two" : r.three_any ? "three" : "digits");

  // The main prizes: lucky-ticket digits are highlighted in every number here (not in
  // the "see all prizes" list); a number that matches a 2- or 3-digit ticket gets an outline.
  const res = r.result;
  const lucky = new Set(r.digits);
  const sk = (n) => [...n].sort().join("");
  const picked3 = new Set(r.three.map(sk));
  const num = (n, matched) => el("span", { class: matched ? "rnum match" : "rnum" }, digitSpans(n, lucky));
  const row = (lab, ...v) => el("div", { class: "r-row" }, el("span", { class: "r-lab" }, lab), el("span", { class: "r-val" }, ...v));
  const rows = [
    row(label("first"), num(res.first, false)),
    res.near1?.length ? row(t("prz.near1Short"), res.near1.map((n) => num(n, false))) : null,
    res.front3.length ? row(label("front3"), res.front3.map((n) => num(n, picked3.has(sk(n))))) : null,
    row(label("back3"), res.back3.map((n) => num(n, picked3.has(sk(n))))),
    row(label("last2"), num(res.last2, r.two_any)),
  ].filter(Boolean);
  const more = el("button", { type: "button", class: "more-btn", "aria-expanded": String(prizesOpen === r.date) },
    t(prizesOpen === r.date ? "prz.less" : "prz.more"), el("i", { "aria-hidden": "true" }));
  const panel = el("div", { class: "all-prizes", id: "all-prizes" });
  more.setAttribute("aria-controls", "all-prizes");
  more.addEventListener("click", () => {
    prizesOpen = prizesOpen === r.date ? null : r.date;
    const isOpen = prizesOpen === r.date;
    more.setAttribute("aria-expanded", String(isOpen));
    more.firstChild.textContent = t(isOpen ? "prz.less" : "prz.more");
    if (isOpen) fillPrizes(panel, r.date); else panel.replaceChildren();
  });
  document.getElementById("result-card").replaceChildren(el("h2", {}, t("hist.result")), scoreBlock(r), ...rows, more, panel);
  if (prizesOpen === r.date) fillPrizes(panel, r.date);

  const parts = [];
  for (const kind of ["two", "three"]) {
    const marks = Object.values(r[`${kind}_marks`]);
    if (marks.includes("exact")) parts.push(t(`hist.part.${kind}.exact`));
    else if (marks.includes("any")) parts.push(t(`hist.part.${kind}.any`));
  }
  document.getElementById("past-verdict").textContent = parts.length ? t("hist.hit", parts) : t("hist.miss");

  const S = hist.summary;
  const th = t("rec.th");
  document.getElementById("past-record").replaceChildren(
    el("h3", {}, t("rec.h", hist.draws, fmtDate(hist.from))),
    el("div", { class: "table-scroll" }, el("table", { class: "data" },
      el("thead", {}, el("tr", {}, th.map((x) => el("th", {}, x)))),
      el("tbody", {}, Object.entries(t("rec.rows")).map(([key, lab]) =>
        el("tr", {}, el("td", {}, lab), el("td", {}, S[key].hits), el("td", {}, S[key].expected.toFixed(1)), el("td", {}, fmtP(S[key].p_value))))))),
    S.score ? el("p", { class: "rec-score" }, t("rec.score", S.score.mean.toFixed(1), Math.round(S.score.beats_mean * 100), S.score.beat_half, hist.draws)) : "",
    el("p", { class: "fineprint" }, t("rec.digits", S.digits.mean.toFixed(2), S.digits.expected.toFixed(1)), " ", t("rec.note")));
}

// Score out of 100 for one round, with its parts and how it compares with random tickets.
function scoreBlock(r) {
  const P = r.points;
  if (!P) return "";
  const k = r.digit_hits.filter(Boolean).length;
  const chip = (text, on) => el("span", { class: on ? "chip on" : "chip" }, text);
  const bar = el("div", { class: "score-bar" }, el("i", { style: `width:${P.total}%` }));
  return el("div", { class: "score" },
    el("div", { class: "score-num" }, el("b", {}, P.total), el("span", {}, "/100")),
    el("div", { class: "score-info" },
      el("div", { class: "score-h" }, t("score.h")),
      bar,
      el("div", { class: "chips" },
        chip(t("score.digits", k, `+${P.digits}`), P.digits > 0),
        chip(t("score.two", `+${P.two}`), P.two > 0),
        chip(t("score.three", `+${P.three}`), P.three > 0)),
      el("p", { class: "score-beats" }, t("score.beats", Math.round(r.beats * 100))),
      el("details", { class: "score-how" }, el("summary", {}, t("score.how")), el("p", {}, t("score.rule")))));
}

// A number split into digits, each marked when it is one of the lucky digits.
const digitSpans = (n, lucky) => [...n].map((ch) => el("span", { class: lucky.has(ch) ? "rdig hit" : "rdig" }, ch));

// Every lower prize of a draw, loaded on demand from data/prizes/<date>.json.
let prizesOpen = null;
const prizeCache = new Map();
const NUM = new Intl.NumberFormat("en-US");

async function fillPrizes(panel, iso) {
  panel.replaceChildren(el("p", { class: "fineprint" }, t("prz.loading")));
  if (!prizeCache.has(iso)) {
    try { prizeCache.set(iso, await load(`prizes/${iso}`)); } catch { prizeCache.set(iso, null); }
  }
  if (prizesOpen !== iso) return;
  const p = prizeCache.get(iso);
  if (!p?.second) { panel.replaceChildren(el("p", { class: "fineprint" }, t("prz.none"))); return; }
  const names = t("prz.names");
  panel.replaceChildren(
    ...Object.keys(names).filter((k) => k !== "near1").map((k) => el("section", { class: "prize-group" },
      el("div", { class: "pg-head" }, el("h4", {}, names[k]),
        el("span", {}, t("prz.each", p.price?.[k] ? NUM.format(p.price[k]) : null, p[k].length))),
      el("div", { class: `pg-nums${p[k].length > 10 ? " dense" : ""}` }, p[k].map((n) => el("span", { class: "pnum" }, n))))),
    el("p", { class: "fineprint" }, t("prz.source", p.source)));
}

// iOS-style wheel picker in a bottom sheet. Newest round first.
const ITEM = 44;
let sel = 0;

function bindHistory() {
  const sheet = document.getElementById("sheet");
  const wheel = document.getElementById("wheel");
  const list = document.getElementById("wheel-list");
  const btn = document.getElementById("history-btn");
  const rounds = () => hist.rounds.slice().reverse();
  const mark = () => list.querySelectorAll("li").forEach((li, i) => li.classList.toggle("sel", i === sel));
  const goTo = (i, smooth = true) => {
    sel = Math.max(0, Math.min(list.children.length - 1, i));
    wheel.scrollTo({ top: sel * ITEM, behavior: smooth ? "smooth" : "instant" });
    mark();
  };
  let timer;
  wheel.addEventListener("scroll", () => {
    clearTimeout(timer);
    timer = setTimeout(() => { sel = Math.round(wheel.scrollTop / ITEM); mark(); }, 60);
  });
  const close = () => { sheet.hidden = true; document.body.style.overflow = ""; btn.focus(); };
  const done = () => {
    view = { mode: "past", idx: hist.rounds.length - 1 - sel };
    close();
    render();
    document.querySelector(".hero").scrollIntoView({ behavior: "smooth" });
  };
  const open = async () => {
    btn.disabled = true;
    try { hist ??= await load("lucky_history"); } finally { btn.disabled = false; }
    list.replaceChildren(...rounds().map((r, i) => {
      const hit = r.two_any || r.three_any;
      const li = el("li", { role: "option", "aria-label": `${fmtDate(r.date)} · ${t("score.h")} ${r.points?.total ?? "–"}/100` },
        el("span", { class: "w-date" }, fmtDate(r.date)),
        el("span", { class: hit ? "w-score hit" : "w-score", "aria-hidden": "true" }, r.points?.total ?? "–"));
      li.addEventListener("click", () => (i === sel ? done() : goTo(i)));
      return li;
    }));
    sheet.hidden = false;
    document.body.style.overflow = "hidden";
    const start = view.mode === "past" ? hist.rounds.length - 1 - view.idx : 0;
    requestAnimationFrame(() => { goTo(start, false); wheel.focus(); });
  };
  btn.addEventListener("click", open);
  document.getElementById("back-btn").addEventListener("click", () => { view = { mode: "next", idx: null }; render(); });
  document.getElementById("sheet-cancel").addEventListener("click", close);
  document.getElementById("sheet-done").addEventListener("click", done);
  sheet.addEventListener("pointerdown", (e) => { if (e.target === sheet) close(); });
  sheet.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); goTo(sel + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); goTo(sel - 1); }
    else if (e.key === "Enter" && e.target === wheel) { e.preventDefault(); done(); }
  });
}

// ---- Ticket checker: six OTP-style digit boxes + a draw menu (newest draw first) ----
let roundDates = null;
let refreshCheck = () => {};
const PRICE_KEY = { front3: "last3f", back3: "last3b" };

async function roundFile(iso) {
  if (!prizeCache.has(iso)) {
    try { prizeCache.set(iso, await load(`prizes/${iso}`)); } catch { prizeCache.set(iso, null); }
  }
  return prizeCache.get(iso);
}

// Every prize a 6-digit number wins in one draw (a number can win more than one).
function winsFor(n, p) {
  const wins = [];
  if (p.first === n) wins.push("first");
  for (const k of ["near1", "second", "third", "fourth", "fifth"]) if (p[k]?.includes(n)) wins.push(k);
  for (const x of p.front3 || []) if (x === n.slice(0, 3)) wins.push("front3");
  for (const x of p.back3 || []) if (x === n.slice(3)) wins.push("back3");
  if (p.last2 === n.slice(4)) wins.push("last2");
  return wins;
}

function bindCheck() {
  const card = document.getElementById("check");
  const btn = document.getElementById("check-btn");
  const menu = document.getElementById("round-menu");
  const trigger = document.getElementById("round-trigger");
  const list = document.getElementById("round-list");
  const out = document.getElementById("check-result");
  let pick = 0, active = 0, token = 0;

  const boxes = Array.from({ length: 6 }, () =>
    el("input", { class: "otp-box", type: "text", inputmode: "numeric", pattern: "[0-9]*", autocomplete: "off" }));
  document.getElementById("otp-boxes").replaceChildren(...boxes);
  const value = () => boxes.map((b) => b.value).join("");
  const focusBox = (i) => { const b = boxes[Math.max(0, Math.min(5, i))]; b.focus(); b.select(); };

  const run = async () => {
    const n = value();
    boxes.forEach((b) => b.classList.remove("won", "lost"));
    if (n.length < 6 || !roundDates) { out.replaceChildren(el("p", { class: "chk-prompt" }, t("chk.prompt"))); return; }
    const mine = ++token;
    out.replaceChildren(el("p", { class: "chk-prompt" }, t("chk.loading")));
    const p = await roundFile(roundDates[pick]);
    if (mine !== token) return;
    if (!p) { out.replaceChildren(el("p", { class: "chk-prompt" }, t("chk.noData"))); return; }
    const wins = winsFor(n, p);
    const names = t("chk.names");
    boxes.forEach((b) => b.classList.add(wins.length ? "won" : "lost"));
    if (!wins.length) {
      out.replaceChildren(el("div", { class: "chk-lose" },
        el("strong", {}, t("chk.lose")), el("span", {}, t("chk.loseSub", p.first, p.last2))));
      return;
    }
    const amt = (k) => p.price?.[PRICE_KEY[k] || k];
    const known = wins.every((k) => amt(k));
    out.replaceChildren(el("div", { class: "chk-win" },
      el("strong", {}, t("chk.win")),
      el("ul", {}, wins.map((k) => el("li", {}, el("span", {}, names[k]), amt(k) ? el("b", {}, t("chk.baht", NUM.format(amt(k)))) : ""))),
      known ? el("p", { class: "chk-total" }, t("chk.total", NUM.format(wins.reduce((s, k) => s + amt(k), 0)))) : ""));
  };

  boxes.forEach((b, i) => {
    let prev = "";
    b.addEventListener("input", () => {
      const digits = b.value.replace(/\D/g, "");
      if (digits.length > 2 || (digits.length === 2 && !prev)) {
        // several digits at once (fast typing, autofill): spread them across the boxes
        [...digits.slice(0, 6 - i)].forEach((d, k) => (boxes[i + k].value = d));
        focusBox(i + Math.min(digits.length, 6 - i));
      } else {
        b.value = digits.slice(-1);
        if (b.value && i < 5) focusBox(i + 1);
      }
      prev = b.value;
      run();
    });
    b.addEventListener("keydown", (e) => {
      if (e.key === "Backspace" && !b.value && i > 0) { e.preventDefault(); boxes[i - 1].value = ""; focusBox(i - 1); run(); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); focusBox(i - 1); }
      else if (e.key === "ArrowRight") { e.preventDefault(); focusBox(i + 1); }
    });
    b.addEventListener("focus", () => b.select());
    b.addEventListener("paste", (e) => {
      const digits = (e.clipboardData?.getData("text") || "").replace(/\D/g, "").slice(0, 6 - i);
      if (!digits) return;
      e.preventDefault();
      [...digits].forEach((d, k) => (boxes[i + k].value = d));
      focusBox(i + digits.length);
      run();
    });
  });

  // Draw menu, styled like the language menu.
  const opts = () => [...list.children];
  const highlight = (i) => {
    const o = opts();
    active = Math.max(0, Math.min(o.length - 1, i));
    o.forEach((li, k) => li.classList.toggle("active", k === active));
    o[active]?.scrollIntoView({ block: "nearest" });
  };
  const fillList = () => {
    list.replaceChildren(...roundDates.map((iso, i) => {
      const li = el("li", { role: "option", "aria-selected": String(i === pick) }, fmtDate(iso));
      if (i === 0) li.append(el("span", { class: "round-tag" }, t("chk.latest")));
      li.addEventListener("click", () => choose(i));
      li.addEventListener("pointermove", () => highlight(i));
      return li;
    }));
  };
  const label = () => { if (roundDates) document.getElementById("round-current").textContent = fmtDate(roundDates[pick]); };
  const openList = () => { list.hidden = false; trigger.setAttribute("aria-expanded", "true"); highlight(pick); list.focus(); };
  const closeList = (focusBtn = true) => { list.hidden = true; trigger.setAttribute("aria-expanded", "false"); if (focusBtn) trigger.focus(); };
  const choose = (i) => {
    pick = i;
    opts().forEach((li, k) => li.setAttribute("aria-selected", String(k === pick)));
    label(); closeList(); run();
  };
  trigger.addEventListener("click", () => (list.hidden ? openList() : closeList()));
  trigger.addEventListener("keydown", (e) => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); openList(); } });
  list.addEventListener("keydown", (e) => {
    const page = 8;
    if (e.key === "ArrowDown") { e.preventDefault(); highlight(active + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); highlight(active - 1); }
    else if (e.key === "PageDown") { e.preventDefault(); highlight(active + page); }
    else if (e.key === "PageUp") { e.preventDefault(); highlight(active - page); }
    else if (e.key === "Home") { e.preventDefault(); highlight(0); }
    else if (e.key === "End") { e.preventDefault(); highlight(roundDates.length - 1); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(active); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeList(); }
    else if (e.key === "Tab") closeList(false);
  });
  document.addEventListener("pointerdown", (e) => { if (!list.hidden && !menu.contains(e.target)) closeList(false); });

  const closeDialog = () => card.close();
  document.getElementById("check-close").addEventListener("click", closeDialog);
  // click on the dimmed backdrop (outside the inner panel) closes it
  card.addEventListener("click", (e) => { if (e.target === card) closeDialog(); });
  card.addEventListener("close", () => { document.body.style.overflow = ""; closeList(false); });
  btn.addEventListener("click", async () => {
    card.showModal();
    document.body.style.overflow = "hidden";
    focusBox(value().length);
    if (!roundDates) {
      out.replaceChildren(el("p", { class: "chk-prompt" }, t("chk.loading")));
      try { roundDates = await load("rounds"); } catch { out.replaceChildren(el("p", { class: "chk-prompt" }, t("chk.noData"))); return; }
      fillList();
    }
    // default to the round on screen: the past round being viewed, else the latest draw
    const onScreen = view.mode === "past" && hist ? roundDates.indexOf(hist.rounds[view.idx].date) : 0;
    pick = Math.max(0, onScreen);
    opts().forEach((li, k) => li.setAttribute("aria-selected", String(k === pick)));
    label();
    run();
  });

  refreshCheck = () => {
    boxes.forEach((b, i) => b.setAttribute("aria-label", t("chk.digit", i + 1)));
    if (roundDates) { fillList(); label(); }
    if (card.open) run();
  };
  refreshCheck();
}

function renderLive({ guesses, meta }) {
  const box = document.getElementById("live-body");
  box.replaceChildren();
  const scored = guesses.filter((g) => g.evaluation).reverse();
  if (!scored.length) {
    box.append(el("p", { class: "card muted" }, t("live.none")));
    return;
  }
  const live = meta.live.strategies;
  box.append(el("div", { class: "table-scroll" }, el("table", { class: "data" },
    el("thead", {}, el("tr", {}, ["th.strategy", "th.draws", "th.last2Hits", "th.expected", "th.back3Hits", "th.expected", "th.avgDigits"].map((k) => el("th", {}, t(k))))),
    el("tbody", {}, KEYS.map((n) => {
      const s = live[n].summary;
      return el("tr", {}, el("td", {}, name(n)), el("td", {}, s.draws),
        el("td", {}, s.last2.hits), el("td", {}, s.last2.expected_hits.toFixed(2)),
        el("td", {}, s.back3.hits), el("td", {}, s.back3.expected_hits.toFixed(2)),
        el("td", {}, `${s.digits.mean_matches ?? "–"} ${t("chance06")}`));
    })))));
  box.append(el("h3", {}, t("live.each")));
  box.append(el("div", { class: "table-scroll" }, el("table", { class: "data" },
    el("thead", {}, el("tr", {}, el("th", {}, t("th.draw")), el("th", {}, t("th.result")), KEYS.map((n) => el("th", {}, name(n))))),
    el("tbody", {}, scored.map((g) => {
      const r = g.evaluation.result;
      return el("tr", {},
        el("td", {}, fmtDate(g.result_draw), g.evaluation.published_before_draw ? "" : el("span", { class: "sub" }, t("live.late"))),
        el("td", { class: "mono" }, `${r.first} · ${r.last2}`),
        KEYS.map((n) => {
          const s = g.evaluation.strategies[n];
          const hits = ["last2", "back3", "front3", "first"].filter((k) => s[k]?.hit).map(label);
          return el("td", {}, hits.length ? el("span", { class: "hit" }, "✓ " + hits.join(", ")) : t("live.noHit"),
            el("span", { class: "sub" }, t("live.digits", s.digits.matches)));
        }));
    })))));
}

function renderBacktest({ backtest: bt }) {
  const S = bt.strategies;
  document.getElementById("bt-intro").textContent = t("bt.intro", S.random.summary.draws, fmtDate(bt.from), fmtDate(bt.to));
  const tiers = ["last2", "back3", "front3"];
  const descs = t("descs");
  const head = el("thead", {},
    el("tr", {}, el("th", {}, t("th.strategy")), tiers.map((k) => el("th", {}, t("bt.hitRate", label(k)))), el("th", {}, t("th.avgDigits"))));
  const body = el("tbody", {}, KEYS.map((n) => {
    const s = S[n].summary;
    return el("tr", {},
      el("td", {}, name(n), el("span", { class: "sub" }, descs ? descs[n] : S[n].description)),
      tiers.map((k) => el("td", {},
        `${pct(s[k].hit_rate)} (${s[k].hits}/${s[k].n})`,
        el("span", { class: "sub" }, t("bt.chanceP", pct(s[k].chance_rate), fmtP(s[k].p_value))))),
      el("td", {}, s.digits.mean_matches.toFixed(3), el("span", { class: "sub" }, t("bt.digitsChance", (1.96 * s.digits.chance_sd_of_mean).toFixed(3)))));
  }));
  document.getElementById("bt-table").replaceChildren(head, body);
  const smallest = Math.min(...Object.values(S).flatMap((x) => tiers.map((k) => x.summary[k].p_value ?? 1)));
  document.getElementById("bt-note").textContent =
    t("bt.note", bt.tests, fmtP(smallest), smallest < 0.05 / bt.tests, (0.05 / bt.tests).toFixed(4));
  document.getElementById("bt-charts").replaceChildren(...KEYS.map((n) => chart(name(n), S[n].cumulative.last2)));
}

// Small-multiple line chart: observed cumulative hits vs expected, with a 95% chance band.
function chart(title, series) {
  const W = 320, H = 180, m = { t: 8, r: 34, b: 22, l: 30 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const ymax = Math.max(...series.map((d) => Math.max(d.hits, d.hi))) * 1.05 || 1;
  const x = (i) => m.l + (i / Math.max(1, series.length - 1)) * iw;
  const y = (v) => m.t + ih - (v / ymax) * ih;
  const NS = "http://www.w3.org/2000/svg";
  const s = (tag, attrs = {}) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    return n;
  };
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": t("chart.aria", title) });
  const grid = s("g", { class: "grid" }), axis = s("g", { class: "axis" });
  const step = ymax > 8 ? Math.ceil(ymax / 4 / 5) * 5 : 2;
  for (let v = 0; v <= ymax; v += step) {
    grid.append(s("line", { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) }));
    const tx = s("text", { x: m.l - 6, y: y(v) + 3, "text-anchor": "end" });
    tx.textContent = v;
    axis.append(tx);
  }
  [0, series.length - 1].forEach((i, k) => {
    const tx = s("text", { x: x(i), y: H - 6, "text-anchor": k ? "end" : "start" });
    tx.textContent = series[i].date.slice(0, 4);
    axis.append(tx);
  });
  const line = (key) => series.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d[key]).toFixed(1)}`).join("");
  const band = series.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d.hi).toFixed(1)}`).join("") +
    series.slice().reverse().map((d, j) => `L${x(series.length - 1 - j).toFixed(1)},${y(d.lo).toFixed(1)}`).join("") + "Z";
  const last = series.at(-1);
  svg.append(grid, s("path", { class: "band", d: band }), s("path", { class: "expected", d: line("expected") }),
    s("path", { class: "observed", d: line("hits") }), s("circle", { class: "end", cx: x(series.length - 1), cy: y(last.hits), r: 4 }), axis);
  const lbl = s("text", { x: W - m.r + 6, y: y(last.hits) + 3 });
  lbl.setAttribute("style", "fill: var(--text-primary); font-size: 11px; font-weight: 600");
  lbl.textContent = last.hits;
  svg.append(lbl);
  const cross = s("line", { class: "cross", y1: m.t, y2: m.t + ih, visibility: "hidden" });
  svg.append(cross);

  const tip = document.getElementById("tooltip");
  const move = (ev) => {
    const r = svg.getBoundingClientRect();
    const px = ((ev.clientX - r.left) / r.width) * W;
    const i = Math.max(0, Math.min(series.length - 1, Math.round(((px - m.l) / iw) * (series.length - 1))));
    const d = series[i];
    cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
    const row = (cls, value, label) => el("div", { class: "row" }, el("span", { class: `key ${cls}`, style: `border-color: var(${cls === "dash" ? "--chance" : "--series-1"})` }), el("strong", {}, value), label);
    tip.replaceChildren(el("div", {}, fmtDate(d.date)), row("", d.hits, t("tip.hits")), row("dash", d.expected.toFixed(1), t("tip.expected", d.lo.toFixed(1), d.hi.toFixed(1))));
    tip.hidden = false;
    tip.style.left = Math.min(window.innerWidth - 240, ev.clientX + 14) + "px";
    tip.style.top = ev.clientY + 14 + "px";
  };
  svg.addEventListener("pointermove", move);
  svg.addEventListener("pointerleave", () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); });

  const inside = last.hits >= last.lo && last.hits <= last.hi;
  return el("figure", { class: "chart" },
    el("h4", {}, title),
    el("p", { class: "verdict" }, t("chart.verdict", last.hits, last.expected.toFixed(1), inside)),
    svg);
}

function renderResults({ meta }) {
  const head = el("thead", {}, el("tr", {}, el("th", {}, t("th.draw")), ["first", "front3", "back3", "last2"].map((k) => el("th", {}, label(k)))));
  const body = el("tbody", {}, meta.recent_draws.map((d) =>
    el("tr", {}, el("td", {}, fmtDate(d.date)), el("td", { class: "mono" }, d.first), el("td", { class: "mono" }, d.front3.join(" ") || "–"),
      el("td", { class: "mono" }, d.back3.join(" ")), el("td", { class: "mono" }, d.last2))));
  document.getElementById("res-table").replaceChildren(head, body);
  document.getElementById("res-source").textContent = t("res.source", meta.draws, fmtDate(meta.first_draw), meta.sources.archive);
}

// Language menu: a button that opens a styled listbox (no native <select>).
function bindLangMenu() {
  const menu = document.getElementById("lang-menu");
  const btn = document.getElementById("lang-trigger");
  const list = document.getElementById("lang-list");
  const opts = [...list.querySelectorAll("[role=option]")];
  let active = 0;
  const highlight = (i) => {
    active = (i + opts.length) % opts.length;
    opts.forEach((o, k) => o.classList.toggle("active", k === active));
  };
  const open = () => {
    list.hidden = false; btn.setAttribute("aria-expanded", "true");
    highlight(Math.max(0, opts.findIndex((o) => o.dataset.lang === lang)));
    list.focus();
  };
  const close = (focusBtn = true) => {
    list.hidden = true; btn.setAttribute("aria-expanded", "false");
    if (focusBtn) btn.focus();
  };
  const choose = (o) => {
    if (o.dataset.lang !== lang) { setLang(o.dataset.lang); render(); }
    close();
  };
  btn.addEventListener("click", () => (list.hidden ? open() : close()));
  btn.addEventListener("keydown", (e) => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); open(); } });
  opts.forEach((o, i) => {
    o.addEventListener("click", () => choose(o));
    o.addEventListener("pointermove", () => highlight(i));
  });
  list.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); highlight(active + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); highlight(active - 1); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(opts[active]); }
    else if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "Tab") close(false);
  });
  document.addEventListener("pointerdown", (e) => { if (!list.hidden && !menu.contains(e.target)) close(false); });
}

const NEEDS = { index: ["guesses", "lucky", "meta"], track: ["guesses", "backtest", "meta"], how: ["meta"] };
const RENDER = { index: [renderShowcase, () => refreshCheck()], track: [renderLive, renderBacktest, renderResults], how: [] };
let data = null;

function render() {
  applyStatic();
  if (!data) return;
  for (const f of RENDER[PAGE]) f(data);
  document.getElementById("built").textContent = t("footer.built", fmtTime(data.meta.built_at));
}

async function main() {
  applyStatic();
  if (PAGE === "index") { bindTickets(); bindEnvelope(); bindHistory(); bindCheck(); }
  bindLangMenu();
  try {
    const names = NEEDS[PAGE];
    const values = await Promise.all(names.map(load));
    data = Object.fromEntries(names.map((n, i) => [n, values[i]]));
    render();
  } catch (e) {
    document.getElementById("built").textContent = t("err.load", e.message);
  }
}
main();
