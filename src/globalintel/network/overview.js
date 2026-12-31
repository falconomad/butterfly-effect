/* The first page: what is happening, whom it reaches, how sure we are, what changed. */
import { S, by, x, s, go, key, num, many, firms, day, pct, side, mark, sec, chart, tip, legend, eff, latest, active, storyRow, firmRow, short, choose, empty, MECH, BRIEF, REGIONS, region } from "./core.js";
const keep = { where: "", cat: "", way: "", lvl: "" };

export function overview(main) {
  const v = S.firms.filter(f => f.v != null), hurt = v.filter(f => f.v < 0).length, low = S.firms.filter(f => f.score < 45), high = S.firms.filter(f => f.score > 55), moved = S.firms.filter(f => f.change), firm = S.firms.filter(f => f.sure && f.sure !== "low").length, c = S.coverage || {};
  const strip = [[num(c.news_read ?? 0), "News events read", "7 days", "events"], [num(c.news_that_reach_a_company ?? 0), "of them reach a company", "", "events"], [num(active().length), "Measures and prices in force", "", "events"], [num(low.length), "Companies under pressure", "score under 45", "companies"], [num(high.length), "Companies supported", "score over 55", "companies"], [num(S.firms.length - low.length - high.length), "Near neutral", "45 to 55", "companies"], [num(firm), "Better supported estimates", `of ${S.firms.length}`, "companies"], [num(moved.length), "Scores changed", S.compared_with ? `since ${day(S.compared_with)}` : "", ""]];
  main.replaceChildren(x("div.head", x("div", x("h1", v.length ? `World events cost ${num(hurt)} of ${num(v.length)} companies more than they bring` : "World events and the S&P 500"), x("p", "Every estimate is a share of one year’s sales. Tariffs, prices, currencies and news, traced to each S&P 500 company."))),
    x("dl.strip.eight", strip.map(([n, t, sub, to]) => x("div", x("dt", to ? x("button", { onclick: () => go(to) }, t) : t), x("dd", n, sub ? x("small", sub) : "")))),
    x("div.cols.over", x("div", feed()), x("div", flow(), sectors(), spread())),
    x("div.cols.over", { style: "margin-top:34px" }, x("div", changed(moved)), x("div", exposed())));
}

function feed() {
  const list = x("ul.feed"), bar = x("div.filters.four.shut"), all = latest(), said = x("p.sr", { role: "status" }), cats = [...new Set(all.map(i => i.cat))].sort();
  const fill = () => { const l = all.filter(i => (!keep.where || i.at.some(c => region(c) === keep.where)) && (!keep.cat || i.cat === keep.cat) && (!keep.way || (keep.way === "bad" ? i.hurt : i.help)) && (!keep.lvl || i.lvl <= +keep.lvl)); said.textContent = many(l.length, "event"); list.replaceChildren(...l.slice(0, 7).map(storyRow)); if (!l.length) list.replaceChildren(x("li", empty("No event fits", "Try other filters.", ["Clear the filters", () => { for (const k in keep) keep[k] = ""; make(); }]))); };
  const make = () => { bar.replaceChildren(choose("Region", [["", "All regions"], ...REGIONS.map(r => [r, r])], keep.where, v => { keep.where = v; fill(); }), choose("Topic", [["", "All topics"], ...cats.map(c => [c, c])], keep.cat, v => { keep.cat = v; fill(); }), choose("Effect", [["", "Any effect"], ["bad", "Costs companies"], ["good", "Helps companies"]], keep.way, v => { keep.way = v; fill(); }), choose("Reported by", [["", "Anyone"], ["1", "Official source"], ["2", "Several publishers"]], keep.lvl, v => { keep.lvl = v; fill(); }), x("button.btn.tog", { onclick: e => { const o = bar.classList.toggle("shut"); e.target.textContent = o ? "Filter" : "Hide the filters"; } }, "Filter")); fill(); };
  make(); return sec({ t: "Latest events", side: x("button.a", { onclick: () => go("events") }, `All ${num(S.items.length)}`) }, "Newest first. Reports on one matter are one entry.", bar, said, list);
}

/* Event to mechanism to sector. The width is the sum of effects over all companies, each company counting once. */
function flow() {
  const l = active().filter(i => i.size), news = S.items.filter(i => i.type === "story" && i.effect.some(id => S.events[id]?.k === "news")), rows = [];
  const add = (id, name, mech, hit, to) => { for (const [t, v] of hit) if (by[t] && v) rows.push([id, name, mech, by[t].sector, v, to]); };
  const top = l.slice(0, 7); for (const i of l) add(top.includes(i) ? i.id : "rest", top.includes(i) ? i.t : `${l.length - top.length} other measures`, MECH[i.k], i.hit, top.includes(i) ? "e-" + i.id : "events");
  const once = new Set(news.flatMap(i => i.effect).filter(id => S.events[id]?.k === "news")); for (const id in S.events) if (S.events[id].k === "news") once.add(id); for (const id of once) add("news", `News, ${many(once.size, "event")}`, MECH.news, S.events[id].hit, "events");
  const total = [0, 0]; for (const r of rows) total[r[4] < 0 ? 0 : 1] += Math.abs(r[4]) / S.firms.length;
  const draw = w => {
    const phone = w < 620, H = phone ? 430 : 400, T = 26, cols = phone ? [2, 3] : [0, 2, 3], gap = phone ? 7 : 8, L = phone ? 98 : Math.min(250, w * .3), R = phone ? 104 : 118, NW = 9;
    const X = phone ? [L, w - R - NW] : [L, L + (w - L - R) * .5, w - R - NW], sum = (k, col) => rows.reduce((a, r) => a + (r[col] === k ? Math.abs(r[4]) : 0), 0), all = rows.reduce((a, r) => a + Math.abs(r[4]), 0), g = s("svg", { height: H, viewBox: `0 0 ${w} ${H}` }), node = [];
    cols.forEach((col, ci) => { const ks = [...new Set(rows.map(r => r[col]))].map(k => [k, sum(k, col)]).sort((a, b) => (a[0] === "rest") - (b[0] === "rest") || b[1] - a[1]), min = 13, free = H - T - gap * (ks.length - 1), big = ks.filter(k => k[1] / all * free > min), rest = free - (ks.length - big.length) * min, bs = big.reduce((a, k) => a + k[1], 0); let y = T; node[ci] = {}; for (const [k, v] of ks) { const h = big.some(b => b[0] === k) ? v / bs * rest : min; node[ci][k] = { y, h, v, a: y, b: y, k: h / v }; y += h + gap; } });
    const links = {}, bands = s("g"), marks = s("g"); cols.slice(1).forEach((col, ci) => { for (const r of rows) { const id = [ci, r[cols[ci]], r[col], r[4] < 0 ? 0 : 1].join("|"); (links[id] ??= { ci, a: r[cols[ci]], b: r[col], bad: r[4] < 0, v: 0 }).v += Math.abs(r[4]); } });
    const name = (ci, k) => cols[ci] === 0 ? rows.find(r => r[0] === k)[1] : k, lit = [], glow = (ci, k) => { for (const [e, z] of lit) e.style.opacity = !k ? "" : (z.ci === ci && z.a === k) || (z.ci === ci - 1 && z.b === k) ? .85 : .1; };
    for (const z of Object.values(links).sort((p, q) => p.ci - q.ci || node[p.ci][p.a].y - node[q.ci][q.a].y || q.bad - p.bad || node[p.ci + 1][p.b].y - node[q.ci + 1][q.b].y)) { const a = node[z.ci][z.a], b = node[z.ci + 1][z.b]; z.y0 = a.b; z.h0 = z.v * a.k; a.b += z.h0; z.h1 = z.v * b.k; }
    for (const z of Object.values(links).sort((p, q) => p.ci - q.ci || node[p.ci + 1][p.b].y - node[q.ci + 1][q.b].y || q.bad - p.bad || node[p.ci][p.a].y - node[q.ci][q.a].y)) { const b = node[z.ci + 1][z.b], x0 = X[z.ci] + NW, x1 = X[z.ci + 1], m = (x0 + x1) / 2, y1 = b.a; b.a += z.h1; const e = s("path", { d: `M${x0} ${z.y0}C${m} ${z.y0} ${m} ${y1} ${x1} ${y1}V${y1 + z.h1}C${m} ${y1 + z.h1} ${m} ${z.y0 + z.h0} ${x0} ${z.y0 + z.h0}Z`, fill: `var(--${z.bad ? "neg" : "pos"})`, opacity: .42, stroke: "var(--bg)", "stroke-width": .5 }); tip(e, () => [x("b", `${name(z.ci, z.a)} → ${z.b}`), `${z.bad ? "Costs" : "Gains"} worth ${pct(z.v / S.firms.length, true)} of sales, on average over all companies`]); lit.push([e, z]); bands.append(e); }
    cols.forEach((col, ci) => { g.append(s("text", { x: ci ? ci === cols.length - 1 ? X[ci] + NW : X[ci] + NW / 2 : col === 0 ? 0 : X[ci] + NW, y: 12, "text-anchor": ci === 0 && col === 0 ? "start" : ci === cols.length - 1 ? "end" : ci ? "middle" : "end" }, { 0: "Event", 2: "How it acts", 3: "Sector" }[col]));
      for (const [k, n] of Object.entries(node[ci])) { const t = name(ci, k), left = ci === 0, last = ci === cols.length - 1, room = left ? L - 10 : last ? R - 8 : 200, cut = Math.floor(room / 6.1), text = last ? BRIEF[k] || k : t, to = col === 0 ? rows.find(r => r[0] === k)[5] : col === 3 ? "companies-" + k : null;
        const e = s("g", { class: to ? "hit" : null, tabindex: to ? 0 : null, role: to ? "link" : null, "aria-label": to ? `${t}, ${pct(n.v / S.firms.length, true)} of sales` : null }, s("rect", { x: X[ci], y: n.y, width: NW, height: n.h, fill: "var(--ink)" }), s("rect", { x: left ? 0 : X[ci], y: n.y - 3, width: left ? L + NW : last ? R + NW : NW, height: n.h + 6, fill: "transparent" }), s("text", { class: "b", x: left ? L - 9 : last ? X[ci] + NW + 7 : X[ci] + NW + 6, y: n.y + n.h / 2 + 4, "text-anchor": left ? "end" : null, stroke: left || last ? null : "var(--bg)", "stroke-width": left || last ? null : 4, "paint-order": "stroke" }, text.length > cut ? text.slice(0, cut - 1) + "…" : text));
        tip(e, () => [x("b", t), `${pct(n.v / S.firms.length, true)} of sales moved, on average over all companies`]); e.addEventListener("pointerenter", () => glow(ci, k)); e.addEventListener("pointerleave", () => glow()); if (to) { e.onclick = () => go(to); e.onkeydown = v => { if (v.key === "Enter") go(to); }; } marks.append(e); } });
    g.append(bands, marks); return g;
  };
  return sec({ t: "From event to sector", side: x("button.a", { onclick: () => go("impact") }, "Impact map") }, `The average company pays ${pct(total[0], true)} of a year’s sales and gains ${pct(total[1], true)}. Wider bands move more.`, chart("Flow from events through mechanisms to sectors", draw), legend(["var(--neg)", "Costs"], ["var(--pos)", "Gains"]));
}

export function sectorRows() {
  return S.sectors.map(n => { const l = S.firms.filter(f => f.sector === n && f.v != null), avg = k => l.reduce((a, f) => a + f[k], 0) / (l.length || 1), sc = l.map(f => f.score).sort((a, b) => a - b); return { n, l, bad: avg("bad"), good: avg("good"), v: avg("v"), score: sc[sc.length >> 1], low: l.filter(f => f.sure === "low").length }; }).sort((a, b) => a.v - b.v);
}
function sectors() {
  const l = sectorRows(), a = Math.max(...l.map(r => r.bad)), b = Math.max(...l.map(r => r.good)), zero = 100 * a / (a + b || 1);
  return sec("Sectors", "The average company of each sector. Costs to the left, gains to the right. The largest net cost is first.", x("div.sectors", x("div.hd", { "aria-hidden": "true" }, x("span", "Sector"), x("span"), x("span", "Net"), x("span.o", "Median score")), l.map(r => {
    const bar = eff(-r.bad, a, 0, zero), up = eff(r.good, b, 0, zero).firstChild; bar.append(up); return tip(x("button", { onclick: () => go("companies-" + r.n), "aria-label": `${r.n}: costs ${pct(r.bad, true)}, gains ${pct(r.good, true)}, median score ${r.score}` }, x("span", r.n), bar, x("span.n." + side(r.v), pct(r.v)), x("span.n.o", String(r.score))), () => [x("b", r.n), `Costs ${pct(r.bad, true)}, gains ${pct(r.good, true)} of sales`, x("br"), `${firms(r.l.length)}, ${r.low} with weakly supported estimates`]); })));
}

export function spread() {
  const bins = Array.from({ length: 20 }, () => []); for (const f of S.firms) if (f.score != null) bins[Math.min(19, Math.floor(f.score / 5))].push(f); const most = Math.max(...bins.map(b => b.length));
  return sec("How the scores are spread", "Companies in each step of 5 points. 50 is neutral.", chart("Number of companies by score", w => {
    const H = 150, B = 20, T = 14, s1 = w / 20, g = s("svg", { height: H }); g.append(s("line", { x1: 0, x2: w, y1: H - B, y2: H - B, stroke: "var(--line2)" }));
    bins.forEach((b, i) => { if (b.length) { const h = Math.max(2, (H - B - T) * b.length / most); g.append(s("rect", { x: i * s1 + 1, y: H - B - h, width: s1 - 2, height: h, fill: `var(--${i < 10 ? "neg" : "pos"})` }), s("text", { x: (i + .5) * s1, y: H - B - h - 4, "text-anchor": "middle" }, String(b.length))); } });
    for (const n of [0, 25, 50, 75, 100]) g.append(s("text", { x: n / 100 * w, y: H - 4, "text-anchor": n === 0 ? "start" : n === 100 ? "end" : "middle", class: n === 50 ? "b" : null }, String(n))); g.append(s("line", { x1: w / 2, x2: w / 2, y1: 0, y2: H - B + 4, stroke: "var(--ink)" })); return g;
  }));
}
function changed(moved) {
  const l = [...moved].sort((a, b) => Math.abs(b.change) - Math.abs(a.change));
  return sec("What changed", S.compared_with ? `Scores now, compared with ${day(S.compared_with)}, in points.` : "", l.length ? short(l, 8, r => x("ul.ls", r.map(f => x("li", x("button.r1", { onclick: () => go("c-" + key(f.t)) }, x("span", x("b", f.name), " ", x("small.mono", f.t)), x("span.n." + side(f.change), `${mark(f.change)} ${Math.abs(f.change)}`), x("small", S.events[f.most]?.t || f.sector), x("small.n", `${f.score - f.change} → ${f.score}`)))))) : empty("No score changed", "The scores are the same as on the day before."));
}
function exposed() {
  const l = S.firms.filter(f => f.score != null).sort((a, b) => a.score - b.score || a.v - b.v), col = (t, r) => x("div", x("h3", t), x("ul.ls", r.map(f => firmRow(f.t, null, S.events[f.most]?.t))));
  return sec({ t: "Most exposed companies", side: x("button.a", { onclick: () => go("companies") }, "All companies") }, "The lowest and the highest scores, with the event that weighs most.", x("div.pairs", col("Under most pressure", l.slice(0, 7)), col("Most supported", l.slice(-7).reverse())));
}
