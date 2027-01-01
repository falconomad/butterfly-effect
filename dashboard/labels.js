/* Buy, hold and sell labels: an unproven test, apart from the score. Without signals.json nothing of it shows. */
import { S, by, x, link, go, key, many, num, day, clock, head, back, sec, kind, short, empty } from "./core.js";
import { kv } from "./events.js";
export const LABEL = { buy: ["▲ Buy", "up"], hold: ["– Hold", "soft"], sell: ["▼ Sell", "down"] }, ORDER = { sell: 0, hold: 1, buy: 2 };
const WHY = { value: ["Cheap for its profit and cash flow", "Expensive for its profit and cash flow"], quality: ["Earns much on what it owns", "Earns little on what it owns"], momentum: ["Its price rose more than most in the last year", "Its price rose less than most in the last year"], results: ["Good last results, and a good reaction to them", "Weak last results, or a weak reaction to them"], spending: ["Grows its assets and shares slowly", "Grows its assets or shares fast"], calm: ["Its price is calm", "Its price swings a lot"], short_reversal: ["Its price fell in the last month", "Its price rose in the last month"] };
const rate = v => (100 * v).toFixed(1) + "%", month = m => new Date(m + "-15").toLocaleDateString("en-GB", { month: "long", year: "numeric" });
export const labelOf = t => S.signals?.labels[t];
export const badge = t => { const l = labelOf(t); return l ? x("span.nowrap." + LABEL[l[0]][1], LABEL[l[0]][0]) : x("span.faint", "No label"); };
const unproven = () => kind("Unproven", "case", "It did no better than chance in our tests");
const record = d => `In our test on ${month(d.tested.from)} to ${month(d.tested.to)}, ${rate(d.tested.buy_beat_average)} of “buy” companies did better than the average one in the next month. Of all companies it was ${rate(d.tested.all_beat_average)}. After trading costs, following the labels lost money.`;
const who = d => [d.by.name, d.by.role].filter(Boolean).join(", ");

/* on the page of one company */
export function labelPart(t) {
  const d = S.signals; if (!d) return ""; const l = d.labels[t];
  if (!l) return sec("Buy or sell label", "", x("p.soft", "No label: it joined the index lately, or we have too few prices."));
  const why = d.groups.map((g, i) => [WHY[g], l[1][i]]).filter(r => r[0] && Math.abs(r[1]) >= .33).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).slice(0, 4), old = Object.entries(d.before).map(([at, all]) => [at, all[t]]).filter(r => r[1]).reverse();
  return sec({ t: "Buy or sell label", side: link(".a", "labels", "How it is made") }, "", x("div.txt", x("p", { style: "display:flex;gap:12px;align-items:center" }, x("b.score", badge(t)), unproven()),
    x("p.note.small", x("b", "No better than chance so far. "), record(d)),
    why.length ? x("div.small", why.map(([w, v]) => x("p", { style: "margin-top:4px" }, x("span." + (v > 0 ? "up" : "down"), v > 0 ? "▲ " : "▼ "), w[v > 0 ? 0 : 1]))) : x("p.small.soft", "No single sign stands out."),
    x("p.small.faint", `Made on ${day(d.written)}, ${clock(d.written)}, with prices of ${day(d.day)}. It compares the company with the average of the S&P 500 over the next month. World events are not part of it. By ${who(d)}. ${d.by.holdings}`),
    old.length ? x("details", x("summary", "Earlier labels"), kv(old.map(([at, v]) => [day(at), x("span." + LABEL[v][1], LABEL[v][0])]))) : ""));
}

/* the page that explains them */
export function labels(main) {
  const d = S.signals; if (!d) return main.replaceChildren(back(), empty("There are no labels now", "", ["All companies", () => go("companies")]));
  const list = way => Object.entries(d.labels).filter(([t, l]) => l[0] === way && by[t]).map(([t, l]) => [t, l[1].reduce((a, b) => a + b, 0)]).sort((a, b) => way === "buy" ? b[1] - a[1] : a[1] - b[1]);
  const col = way => { const l = list(way); return x("div", x("h3", `${LABEL[way][0]} (${num(l.length)})`), short(l, 10, r => x("ul.ls", r.map(([t]) => x("li", x("button.r1", { onclick: () => go("c-" + key(t)) }, x("span", x("b", by[t].name), " ", x("small.mono", t)), x("span.faint", by[t].sector))))))); };
  main.replaceChildren(back(), head("Buy and sell labels", "An open test. The labels have not shown that they work.", unproven()),
    x("p.note", { style: "margin-bottom:28px" }, x("b", "Do not trade on these labels. "), record(d)),
    x("div.cols.one", x("div", sec("The labels now", `Made on ${day(d.written)}, ${clock(d.written)}, with prices of ${day(d.day)}. Strongest first. All others are “hold”.`, x("div.pairs", col("buy"), col("sell")))),
      x("div", sec("What a label says", "", x("div.txt", x("p", "“Buy”: among the best fifth of the S&P 500 by our seven signs. “Sell”: among the worst fifth. Both compare a company with the average one over the next month. They do not say whether the market or the share will rise."), x("p.soft", "The signs count equally: value, quality, momentum, last results, spending, calm and the last month. They use share prices and company filings. World events and the score are not part of it, because their price effects did not help in the test."))),
        sec("The test", "", kv([["Months", num(d.tested.months)], ["“Buy” above average", rate(d.tested.buy_beat_average)], ["All above average", rate(d.tested.all_beat_average)], ["“Sell” below average", rate(d.tested.sell_below_average)], ["All below average", rate(d.tested.all_below_average)], ["“Buy” less “sell”", `${d.tested.after_costs_pct}% a month after costs`.replace("-", "−")]])),
        sec("Who makes them", "", x("div.txt", x("p", `${who(d)}. A program makes them by fixed rules.`), x("p.soft", d.by.holdings), x("p.soft", "They are renewed once a month. Labels of the last twelve months stay visible on the page of each company."), x("p.soft", "This is general information for everybody, not personal advice. Shares can lose all their value."))))));
}
