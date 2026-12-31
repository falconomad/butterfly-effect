/* Which event hits which sector, and through what. */
import { S, by, x, go, num, many, firms, pct, side, sec, head, seg, eff, tip, legend, chart, drawer, payers, active, state, MECH, BRIEF } from "./core.js";
import { sectorRows, spread } from "./overview.js";
let mode = "now", all = false;

export function impact(main) {
  const box = x("div"), fill = () => box.replaceChildren(matrix(fill));
  main.replaceChildren(head("Impact map", "Every event against every sector. Each figure is the effect on the average company of the sector, as a share of one year’s sales.", seg("Which events", [["now", "In force"], ["next", "Planned or on hold"]], mode, v => { mode = v; all = false; fill(); })), box, table(),
    x("div.cols.over", { style: "margin-top:34px" }, x("div", mechanisms()), x("div", spread())),
    sec("How to read this page", "", x("div.txt.soft", x("p", "Each company of a sector counts the same, whatever its size. So the map says how a typical company is touched, not how much money the sector pays."), x("p", "Costs are what a company pays before it raises its own prices. How much it can pass on is not known, so a cost is not the same as a lost profit."), x("p", "Most estimates rest on industry averages. Open a company to see how well its own figure is supported."))));
  fill();
}
function matrix(again) {
  const count = Object.fromEntries(S.sectors.map(n => [n, S.firms.filter(f => f.sector === n).length]));
  const news = Object.values(S.events).filter(e => e.k === "news"), list = mode === "now" ? [...active().filter(i => i.hit.length), ...news.map(e => ({ ...e, news: true })).sort((a, b) => b.size - a.size)] : S.items.filter(i => i.type === "measure" && ["planned", "suspended"].includes(i.state)).sort((a, b) => b.size - a.size);
  const rows = list.map(i => { const v = {}; for (const [t, p] of i.hit) if (by[t]) v[by[t].sector] = (v[by[t].sector] || 0) + p / count[by[t].sector]; return { i, v }; }), shown = all ? rows : rows.slice(0, 14), sectors = sectorRows().map(r => r.n), top = Math.max(...rows.flatMap(r => Object.values(r.v).map(Math.abs)), .01);
  const cell = (r, n) => { const v = r.v[n]; if (!v || Math.abs(v) < .0005) return x("td", x("div", { style: "height:30px;background:var(--panel)" })); const b = x("button", { onclick: () => drawer(`${r.i.t}: ${n}`, x("p.soft", `${pct(v)} of a year’s sales for the average company of the sector.`), x("div", { style: "margin-top:14px" }, payers(r.i.hit.filter(h => by[h[0]]?.sector === n)))), "aria-label": `${r.i.t}, ${n}: ${pct(v)}` }, pct(v).replace("%", "")); b.style.background = `color-mix(in oklab, var(--${v < 0 ? "neg" : "pos"}) ${Math.round(10 + 45 * Math.sqrt(Math.min(1, Math.abs(v) / Math.min(top, 2))))}%, var(--panel))`; tip(b, () => [x("b", `${pct(v)} of sales`), `${r.i.t}, ${n}. Open for the companies`]); return x("td", b); };
  return x("div", x("div.tw", x("table.mx", x("thead", x("tr", x("th", { scope: "col", style: "writing-mode:initial;vertical-align:bottom" }, "Percent of sales"), sectors.map(n => x("th", { scope: "col", title: n }, x("div", BRIEF[n] || n))))), x("tbody", shown.map(r => x("tr", x("th", { scope: "row" }, x("button", { onclick: () => go("e-" + r.i.id), title: r.i.full || r.i.t }, r.i.t)), sectors.map(n => cell(r, n))))))),
    legend(["var(--neg)", "Costs"], ["var(--pos)", "Gains"]), mode === "next" ? x("p.note", { style: "margin-top:14px" }, x("b", "None of this counts in a score. "), "It says what would happen if the measure applied in full.") : "", rows.length > shown.length ? x("button.btn", { style: "margin-top:14px", onclick: () => { all = true; again(); } }, `Show all ${num(rows.length)} events`) : "");
}
function table() {
  const l = sectorRows(), a = Math.max(...l.map(r => r.bad)), b = Math.max(...l.map(r => r.good)), zero = 100 * a / (a + b || 1);
  return sec("Sectors", "The average company of each sector, over all events in force.", x("table.rec", x("thead", x("tr", [["Sector"], ["Companies", "r.w1"], ["Costs", "r"], ["Gains", "r"], ["", ""], ["Net", "r"], ["Median score", "r"], ["Weakly supported", "r"]].map(([t, c]) => x("th" + (c ? "." + c : ""), { scope: "col" }, t || x("span.sr", "Costs and gains as a bar"))))), x("tbody", l.map(r => { const bar = eff(-r.bad, a, 0, zero); bar.append(eff(r.good, b, 0, zero).firstChild); return x("tr.go", { onclick: () => go("companies-" + r.n) }, x("td.k1", x("a.t", { href: "#companies-" + r.n }, r.n)), x("td.r.w1", String(r.l.length)), x("td.r", pct(r.bad, true)), x("td.r", pct(r.good, true)), x("td", { style: "width:30%" }, bar), x("td.r.k2", x("span." + side(r.v), pct(r.v))), x("td.r", String(r.score)), x("td.r", `${Math.round(100 * r.low / (r.l.length || 1))}%`), x("td.k3.faint", `Costs ${pct(r.bad, true)}, gains ${pct(r.good, true)}, median score ${r.score}`)); }))));
}
function mechanisms() {
  const m = {}; for (const e of Object.values(S.events)) { const k = MECH[e.k] || "Other", r = m[k] ??= { bad: 0, good: 0, n: 0 }; r.bad += e.bad; r.good += e.good; r.n++; }
  const l = Object.entries(m).sort((a, b) => a[1].bad + a[1].good - b[1].bad - b[1].good), a = Math.max(...l.map(r => -r[1].bad)), b = Math.max(...l.map(r => r[1].good)), zero = 100 * a / (a + b || 1);
  return sec("How events act", "The average over all companies, by the way an event reaches them.", x("div.sectors", l.map(([k, r]) => { const bar = eff(r.bad, a, 0, zero); bar.append(eff(r.good, b, 0, zero).firstChild); return tip(x("div.row", x("span", k), bar, x("span.n." + side(r.bad + r.good), pct(r.bad + r.good)), x("span.n.o.faint", many(r.n, "event"))), () => [x("b", k), `Costs ${pct(-r.bad, true)}, gains ${pct(r.good, true)} of sales`]); })));
}
