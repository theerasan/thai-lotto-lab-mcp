// Thai Lotto Lab front end. Reads the static JSON the scheduled job writes; never calls any API.
import { numbers, zodiac, WEEKDAYS } from "./numerology.js";
const REPO = document.getElementById("repo-link").href.replace(/\/$/, "");
const NAMES = { random: "Random", hot: "Hot", cold: "Cold", overdue: "Overdue", weighted: "Weighted" };
const ODDS = { last2: "1 in 100", back3: "≈ 2 in 1,000", front3: "≈ 2 in 1,000", first: "1 in 1,000,000" };
const LABELS = { first: "1st prize", front3: "Front 3", back3: "Back 3", last2: "Last 2" };

function el(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else n.setAttribute(k, v);
  }
  for (const c of children.flat()) n.append(c instanceof Node ? c : document.createTextNode(String(c ?? "")));
  return n;
}

const bkk = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Bangkok" });
const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const fmtDate = (iso) => day.format(new Date(iso + "T00:00:00Z"));
const pct = (x, d = 2) => (x == null ? "–" : (x * 100).toFixed(d) + "%");
const fmtP = (p) => (p == null ? "–" : p < 0.001 ? "<0.001" : p.toFixed(3));

async function load(name) {
  const r = await fetch(`data/${name}.json`, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${name}.json: ${r.status}`);
  return r.json();
}

function renderNext(guesses, meta) {
  const box = document.getElementById("next-body");
  box.replaceChildren();
  const g = guesses.at(-1);
  if (!g) {
    box.append(el("p", { class: "muted" }, "No guess published yet."));
    return;
  }
  const head = g.strategies[g.headline_strategy];
  const pending = !g.evaluation;
  box.append(
    el("p", { class: "muted" },
      pending
        ? `Guess for the draw expected on ${fmtDate(g.target_draw_estimate)}, using results up to ${fmtDate(g.based_on_draw)}. Headline strategy: ${NAMES[g.headline_strategy]}.`
        : `Latest guess has been scored against the ${fmtDate(g.result_draw)} draw; the next guess appears after the next result.`),
    el("div", { class: "next-grid" },
      ["first", "front3", "back3", "last2"].map((k) =>
        el("div", { class: "prize" },
          el("div", { class: "label" }, LABELS[k]),
          el("div", { class: "num" }, head[k]),
          el("div", { class: "odds" }, `chance: ${ODDS[k]}`)))),
  );
  const t = el("table", { class: "data" },
    el("thead", {}, el("tr", {}, el("th", {}, "Strategy"), ["first", "front3", "back3", "last2"].map((k) => el("th", {}, LABELS[k])))),
    el("tbody", {}, Object.entries(g.strategies).map(([name, p]) =>
      el("tr", {}, el("td", {}, NAMES[name], el("span", { class: "sub" }, meta.strategies[name] || "")),
        ["first", "front3", "back3", "last2"].map((k) => el("td", { class: "mono" }, p[k]))))));
  box.append(el("div", { class: "table-scroll" }, t));
  box.append(el("div", { class: "meta" },
    el("span", {}, "Published ", el("strong", {}, bkk.format(new Date(g.published_at)) + " (Bangkok)")),
    el("span", {}, "SHA-256 ", el("code", {}, g.sha256.slice(0, 16) + "…")),
    el("a", { href: `${REPO}/commits/main/data/guesses.json` }, "verify in git history")));
  if (g.explanation) {
    box.append(el("div", { class: "explain" },
      g.explanation.text.split(/\n+/).map((p) => el("p", {}, p)),
      el("p", { class: "fineprint" }, `Explanation written once by Claude (${g.explanation.model}) when the guess was published.`)));
  }
}

function renderLive(guesses, meta) {
  const box = document.getElementById("live-body");
  box.replaceChildren();
  const scored = guesses.filter((g) => g.evaluation).reverse();
  if (!scored.length) {
    box.append(el("p", { class: "card muted" }, "No published guess has been scored yet. The first result arrives after the next draw; the full-history backtest below shows what to expect."));
    return;
  }
  const live = meta.live.strategies;
  box.append(el("div", { class: "table-scroll" }, el("table", { class: "data" },
    el("thead", {}, el("tr", {}, el("th", {}, "Strategy"), el("th", {}, "Draws"), el("th", {}, "Last 2 hits"), el("th", {}, "Expected"), el("th", {}, "Back 3 hits"), el("th", {}, "Expected"), el("th", {}, "Avg digit matches"))),
    el("tbody", {}, Object.keys(NAMES).map((n) => {
      const s = live[n].summary;
      return el("tr", {}, el("td", {}, NAMES[n]), el("td", {}, s.draws),
        el("td", {}, s.last2.hits), el("td", {}, s.last2.expected_hits.toFixed(2)),
        el("td", {}, s.back3.hits), el("td", {}, s.back3.expected_hits.toFixed(2)),
        el("td", {}, `${s.digits.mean_matches ?? "–"} (chance 0.6)`));
    })))));
  box.append(el("h3", {}, "Each published guess"));
  box.append(el("div", { class: "table-scroll" }, el("table", { class: "data" },
    el("thead", {}, el("tr", {}, el("th", {}, "Draw"), el("th", {}, "Result"), Object.keys(NAMES).map((n) => el("th", {}, NAMES[n])))),
    el("tbody", {}, scored.map((g) => {
      const r = g.evaluation.result;
      return el("tr", {},
        el("td", {}, fmtDate(g.result_draw), g.evaluation.published_before_draw ? "" : el("span", { class: "sub" }, "late, not counted")),
        el("td", { class: "mono" }, `${r.first} · ${r.last2}`),
        Object.keys(NAMES).map((n) => {
          const s = g.evaluation.strategies[n];
          const hits = ["last2", "back3", "front3", "first"].filter((k) => s[k]?.hit).map((k) => LABELS[k]);
          return el("td", {}, hits.length ? el("span", { class: "hit" }, "✓ " + hits.join(", ")) : "no hit",
            el("span", { class: "sub" }, `${s.digits.matches}/6 digits`));
        }));
    })))));
}

function renderBacktest(bt) {
  const S = bt.strategies;
  document.getElementById("bt-intro").textContent =
    `Walk-forward backtest over ${S.random.summary.draws} draws (${fmtDate(bt.from)} – ${fmtDate(bt.to)}): for every past draw, each strategy guesses using only earlier results, then is scored. These guesses were not published in advance; the live record above is.`;
  const tiers = ["last2", "back3", "front3"];
  const head = el("thead", {},
    el("tr", {}, el("th", {}, "Strategy"), tiers.map((t) => el("th", {}, `${LABELS[t]} hit rate`)), el("th", {}, "Avg digit matches")));
  const body = el("tbody", {}, Object.keys(NAMES).map((n) => {
    const s = S[n].summary;
    return el("tr", {},
      el("td", {}, NAMES[n], el("span", { class: "sub" }, S[n].description)),
      tiers.map((t) => el("td", {},
        `${pct(s[t].hit_rate)} (${s[t].hits}/${s[t].n})`,
        el("span", { class: "sub" }, `chance ${pct(s[t].chance_rate)} · p = ${fmtP(s[t].p_value)}`))),
      el("td", {}, s.digits.mean_matches.toFixed(3), el("span", { class: "sub" }, `chance 0.600 ± ${(1.96 * s.digits.chance_sd_of_mean).toFixed(3)}`)));
  }));
  document.getElementById("bt-table").replaceChildren(head, body);
  const smallest = Math.min(...Object.values(S).flatMap((x) => tiers.map((t) => x.summary[t].p_value ?? 1)));
  document.getElementById("bt-note").textContent =
    `p is the chance that random guessing lands at least this far from the expected rate. ${bt.tests} tests are run here, so a smallest p of ${fmtP(smallest)} is ${smallest < 0.05 / bt.tests ? "below" : "well within"} what luck alone produces (Bonferroni threshold ${(0.05 / bt.tests).toFixed(4)}). No 1st prize was ever guessed.`;

  const wrap = document.getElementById("bt-charts");
  wrap.replaceChildren(...Object.keys(NAMES).map((n) => chart(NAMES[n], S[n].cumulative.last2)));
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
  const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${title}: cumulative last-2 hits versus chance` });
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
    tip.replaceChildren(el("div", {}, fmtDate(d.date)), row("", d.hits, "hits"), row("dash", d.expected.toFixed(1), `expected (95%: ${d.lo.toFixed(1)}–${d.hi.toFixed(1)})`));
    tip.hidden = false;
    tip.style.left = Math.min(window.innerWidth - 240, ev.clientX + 14) + "px";
    tip.style.top = ev.clientY + 14 + "px";
  };
  svg.addEventListener("pointermove", move);
  svg.addEventListener("pointerleave", () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); });

  const inside = last.hits >= last.lo && last.hits <= last.hi;
  return el("figure", { class: "chart" },
    el("h4", {}, title),
    el("p", { class: "verdict" }, `${last.hits} hits vs ${last.expected.toFixed(1)} expected: ${inside ? "inside" : "outside"} the 95% chance band`),
    svg);
}

function renderResults(meta) {
  const head = el("thead", {}, el("tr", {}, el("th", {}, "Draw"), ["first", "front3", "back3", "last2"].map((k) => el("th", {}, LABELS[k]))));
  const body = el("tbody", {}, meta.recent_draws.map((d) =>
    el("tr", {}, el("td", {}, fmtDate(d.date)), el("td", { class: "mono" }, d.first), el("td", { class: "mono" }, d.front3.join(" ") || "–"),
      el("td", { class: "mono" }, d.back3.join(" ")), el("td", { class: "mono" }, d.last2))));
  document.getElementById("res-table").replaceChildren(head, body);
  document.getElementById("res-source").textContent =
    `${meta.draws} draws stored since ${fmtDate(meta.first_draw)}. Source: Government Lottery Office results API${meta.sources.archive ? `, plus ${meta.sources.archive} draws from the community archive vicha-w/thai-lotto-archive where GLO had no record` : ""}.`;
  document.getElementById("built").textContent = `data updated ${bkk.format(new Date(meta.built_at))}`;
}

function nextDrawEstimate(lastIso) {
  const [y, m, d] = lastIso.split("-").map(Number);
  if (d < 16) return `${y}-${String(m).padStart(2, "0")}-16`;
  return m === 12 ? `${y + 1}-01-01` : `${y}-${String(m + 1).padStart(2, "0")}-01`;
}

function setupNumerology(guesses, meta, tested) {
  const g = guesses.at(-1);
  const drawIso = g && !g.evaluation ? g.target_draw_estimate : nextDrawEstimate(meta.latest_draw.date);
  const form = document.getElementById("num-form");
  const card = document.getElementById("num-card");
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const birth = form.birth.value;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(birth)) return;
    const n = numbers(birth, drawIso);
    const z = zodiac(birth);
    const day = Number(birth.slice(8, 10));
    const why = {
      life: `Life Path: the digits of your birth date reduce to ${n.lifePath}.`,
      weekday: `You were born on a ${WEEKDAYS[n.weekday - 1]}, Thai weekday number ${n.weekday}.`,
      day: `Your birth day (${day}) reduces to ${n.birthDay}.`,
      draw: `The draw date (${fmtDate(drawIso)}) reduces to ${n.drawNumber}.`,
      "life+draw": `Life Path ${n.lifePath} + draw number ${n.drawNumber}, last digit.`,
      "weekday×day": `Weekday ${n.weekday} × birth day ${n.birthDay}, last digit.`,
      "life×draw+weekday": `Life Path × draw number + weekday, last digit.`,
      sequence: "Filled in by the rule's number sequence, to get five different digits.",
    };
    const t = tested?.last2;
    card.replaceChildren(
      el("p", { class: "round" }, `Draw of ${fmtDate(drawIso)}`),
      el("div", { class: "box" },
        el("div", { class: "lbl" }, "Your five digits"),
        el("div", { class: "big" }, n.core.map((c) => c.d).join("")),
        el("div", { class: "lbl" }, "6 digits"),
        el("div", { class: "six" }, n.six),
        el("div", { class: "lbl" }, "3-digit numbers"),
        el("div", { class: "row" }, n.three.map((x) => el("span", {}, x))),
        el("div", { class: "lbl" }, "2-digit numbers"),
        el("div", { class: "row" }, n.two.map((x) => el("span", {}, x)))),
      el("p", { class: "reading" },
        `${z.sign} · ${z.element} sign, born on a ${WEEKDAYS[n.weekday - 1]}, Life Path ${n.lifePath}. ` +
        `Your five digits come from your birth date and the draw date; the 3- and 2-digit numbers pair them up in order.`),
      el("h3", {}, "Why these numbers"),
      el("div", { class: "why" }, n.core.flatMap((c) => [el("span", { class: "chip" }, c.d), el("p", {}, why[c.why])])),
      el("div", { class: "odds" },
        el("strong", {}, "Same odds as any other numbers. "),
        "Your five 2-digit numbers have a 5 in 100 chance of matching the 2-digit prize, the same as any five different numbers. ",
        t ? `Tested: if everyone born on each day of 1990 had used their numbers in all ${t.draws} draws since ${fmtDate(tested.from).slice(-4)}, ` +
            `they'd have hit the 2-digit prize ${pct(t.hit_rate)} of the time, against ${pct(t.chance_rate)} by chance (p = ${fmtP(t.p_value)}).` : ""));
    card.hidden = false;
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });
  });
}

async function main() {
  try {
    const [guesses, backtest, meta] = await Promise.all([load("guesses"), load("backtest"), load("meta")]);
    const tested = await load("numerology").catch(() => null);
    setupNumerology(guesses, meta, tested);
    renderNext(guesses, meta);
    renderLive(guesses, meta);
    renderBacktest(backtest);
    renderResults(meta);
  } catch (e) {
    document.getElementById("next-body").replaceChildren(el("p", { class: "muted" }, `Could not load data (${e.message}).`));
  }
}
main();
