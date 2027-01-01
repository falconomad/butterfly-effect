/* Shared by all pages: elements, formats, data, and the small components of the design system. Text from the data
   always goes in as text, never as markup. */
export const S = {}, by = {}, undo = [];
export const CLEAR = .1;    // percent of a year's sales from which an effect is called clear
export const $ = id => document.getElementById(id);

/* x("b.t", { onclick }, "text", child) */
export function x(what, ...kids) {
  const [tag, ...cls] = what.split("."), e = document.createElement(tag || "div"), set = kids[0]; if (cls.length) e.className = cls.join(" ");
  if (set && typeof set === "object" && !set.nodeType && !Array.isArray(set)) { kids.shift(); for (const [k, v] of Object.entries(set)) if (v != null && v !== false) k in e && !/^(aria|role|style|list)/.test(k) ? e[k] = v : e.setAttribute(k, v === true ? "" : v); }
  e.append(...kids.flat(9).filter(k => k != null && k !== "" && k !== false)); if (tag === "button" && !e.getAttribute("type")) e.type = "button"; return e;
}
export function s(tag, set = {}, ...kids) { const e = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const [k, v] of Object.entries(set)) if (v != null) e.setAttribute(k, v); e.append(...kids.flat().filter(k => k != null && k !== "")); return e; }
export const icon = d => s("svg", { class: "i", viewBox: "0 0 24 24", "aria-hidden": "true" }, s("path", { d }));
export const go = to => { if (location.hash.slice(1) === to) dispatchEvent(new Event("hashchange")); else location.hash = to; };
export const link = (cls, to, ...kids) => x("a" + cls, { href: "#" + to }, ...kids);
export const key = t => t.replace(".", "-");

/* ---- formats ---- */
const MINUS = "−", trim = v => v >= 10 ? v.toFixed(0) : v >= 1 ? v.toFixed(1) : v >= .01 ? v.toFixed(2) : v.toFixed(3);
export const pct = (v, plain) => { const a = Math.abs(v || 0); return !v ? "0%" : a < .0005 ? "<0.001%" : (plain ? "" : v < 0 ? MINUS : "+") + trim(a) + "%"; };
export const side = v => v < 0 ? "down" : v > 0 ? "up" : "faint", mark = v => v < 0 ? "▼" : v > 0 ? "▲" : "–";
export const amount = v => x("span.n." + side(v), pct(v));
export function band(r) { const [a, b] = [Math.min(...r), Math.max(...r)].map(v => v), f = v => usd(Math.abs(v)); return a < 0 && b > 0 ? `from ${usd(a)} to ${usd(b)}` : `from ${f(Math.abs(a) < Math.abs(b) ? a : b)} to ${f(Math.abs(a) < Math.abs(b) ? b : a)}`; }
export const num = v => Number(v).toLocaleString("en-GB"), many = (n, one, more) => `${num(n)} ${n === 1 ? one : more || one + "s"}`;
export const firms = n => many(n, "company", "companies");
export const usd = m => { const a = Math.abs(m), t = a >= 1e6 ? (a / 1e6).toFixed(2) + " trillion" : a >= 1e3 ? (a / 1e3).toFixed(a >= 1e4 ? 0 : 1) + " billion" : a >= 1 ? a.toFixed(0) + " million" : a ? "under 1 million" : "0"; return t[0] === "u" ? "under $1 million" : (m < 0 ? MINUS : "") + "$" + t; };
const ZONE = "Europe/Berlin", year = () => (S.at || "").slice(0, 4);
export const day = d => !d ? "date unknown" : new Date(d.length > 10 ? d : d + "T12:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: d.slice(0, 4) === year() ? undefined : "numeric", timeZone: ZONE });
export const clock = d => new Date(d).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: ZONE });
export const ago = t => { const m = Math.max(0, Math.round((Date.now() - new Date(t)) / 6e4)); return m < 2 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : m < 2880 ? "yesterday" : day(t); };
const lands = (() => { try { return new Intl.DisplayNames("en", { type: "region" }); } catch { return null; } })();
export const land = c => { try { return S.countries[c] || (c === "EU" ? "European Union" : lands.of(c)); } catch { return c; } };
export const words = t => { t = String(t).replace(/_/g, " "); return t[0].toUpperCase() + t.slice(1); };

/* ---- names ---- */
export const MECH = { import_duty: "Tariff", input_price: "Commodity price", freight: "Freight", currency: "Currency", interest_rate: "Interest rate", export_limit: "Export limit", foreign_sales_limit: "Sales limit", news: "News", chain: "Supply chain" };
export const HOW = { import_duty: "Duties on imported goods", input_price: "Prices of raw materials", freight: "Cost of sea freight", currency: "Exchange rates", interest_rate: "Interest on debt and cash", export_limit: "Limits on exports", foreign_sales_limit: "Limits on sales abroad", news: "News read by rules", chain: "Supplier or customer" };
export const CAT = { conflict: "Conflict", trade_agreement: "Trade agreement", infrastructure_attack: "Infrastructure attack", economic_policy: "Economic policy", resource_disruption: "Resource disruption", shipping: "Shipping", central_bank: "Central bank", sanctions: "Sanctions", tariff: "Tariff", macro_data: "Economic data", diplomacy: "Diplomacy", politics: "Politics", disaster: "Disaster", regulation: "Regulation", election: "Election", export_control: "Export control", corporate: "Companies", technology: "Technology" };
export const STATE = { active: "In force", planned: "Planned", suspended: "On hold", ended: "Ended", new: "New", escalating: "Escalating", developing: "Developing", "de-escalating": "Easing", dormant: "Quiet" };
const STATE_SAYS = { active: "Counts in the scores", planned: "Not in force. Not in any score", suspended: "On hold. Not in any score", ended: "Withdrawn or over. Not in any score", new: "First reported in the last days", escalating: "Reports say it is getting worse", developing: "Reports continue", "de-escalating": "Reports say it is easing", dormant: "No new report lately" };
export const LEVEL = { 1: ["Official source", "Confirmed by an official source"], 2: ["Several publishers", "Reported by several independent publishers"], 3: ["One publisher", "Reported by one publisher only"], 4: ["Disputed", "Claimed or disputed, not confirmed"] };
export const BRIEF = { "Consumer Discretionary": "Discretionary", "Consumer Staples": "Staples", "Communication Services": "Communication", "Information Technology": "Technology" };
export const LINK = { confirmed_direct: ["Stated", "fact", "A company document or a named source states the link"], confirmed_indirect: ["Stated, indirect", "", "A document states it, but through a contractor, joint venture or dealer"], industry_level: ["Industry average", "model", "True for the industry on average, not checked for the company"], inferred: ["Inferred", "model", "We join two or more stated links. No document states the whole path"], unverified: ["Unverified", "case", "Named by one automatic source, not checked"] };
const AREA = { Americas: "US CA MX BR AR CL CO PE VE CU EC BO PY UY PA CR GT HN NI SV DO HT JM TT BS GY", Europe: "EU GB DE FR IT ES NL BE PL SE NO DK FI IE PT AT CH CZ HU RO BG GR SK SI HR EE LV LT LU MT CY UA BY MD RS BA ME MK AL XK IS RU GE AM AZ GL", "Middle East": "IL PS IR IQ SY LB JO SA AE QA KW BH OM YE TR EG", Africa: "ZA NG KE ET SD SS SO CD CG RW UG TZ GH CI SN ML NE BF TD CM AO MZ ZM ZW MA DZ TN LY MG NA BW", "Asia and Pacific": "CN HK MO TW JP KR KP IN PK BD LK NP AF MM TH VN KH LA MY SG ID PH AU NZ PG FJ KZ UZ TM KG TJ MN" };
export const REGIONS = Object.keys(AREA), region = c => REGIONS.find(r => AREA[r].includes(c)) || "";

/* ---- data ---- */
const held = {};
async function fetched(file, fresh) { const r = await fetch(file, fresh ? { cache: "no-cache" } : {}); if (!r.ok) throw new Error(`${file}: ${r.status}`); return r.json(); }
export const get = file => fetched(file), lazy = file => held[file] ??= fetched(file).catch(e => { delete held[file]; throw e; });
export const newer = async () => (await fetched("start.json", true)).at !== S.at;
export const card = async t => { const c = by[t], all = await lazy(`cards/${c.part}.json`); if (!all[t]) throw new Error("no card"); return all[t]; };
export const profile = async t => (await lazy(`firms/${by[t].part}.json`))[t];

export async function load() {
  const [a, b] = await Promise.all([fetched("start.json"), fetched("explore.json").catch(() => null)]); Object.assign(S, a); S.more = b; S.signals = a.labels ? await fetched("signals.json").catch(() => null) : null;
  const table = b?.table || {};
  S.firms = a.companies.map(([t, name, sector, score, part, most]) => { const r = table[t] || []; return by[t] = { t, name, sector, score, part, most, change: r[0], sure: r[1], low: r[2], high: r[3], good: r[4], bad: r[5], up: r[6], down: r[7], n: r[8], v: r[4] == null ? null : r[4] - r[5] }; });
  S.sectors = [...new Set(S.firms.map(f => f.sector))].sort();
  for (const [id, e] of Object.entries(S.events)) { e.id = id; e.hit.sort((p, q) => p[1] - q[1]); Object.assign(e, tally(e.hit)); }
  S.items = items(); S.item = Object.fromEntries(S.items.map(i => [i.id, i]));
  S.inside = {}; for (const i of S.items) for (const id of i.ids || []) S.inside[id] ??= i;
}
/* How many companies an effect reaches, how many clearly, and its size over all companies */
export function tally(hit) { let hurt = 0, help = 0, bad = 0, good = 0; for (const [, v] of hit) { if (v <= -CLEAR) hurt++; else if (v >= CLEAR) help++; if (v < 0) bad += v; else good += v; } const n = S.companies?.length || 503; return { hurt, help, bad: bad / n, good: good / n, size: (good - bad) / n }; }
export function join(ids) { if (ids.length === 1) return S.events[ids[0]].hit; const sum = new Map(); for (const id of ids) for (const [t, v] of S.events[id].hit) sum.set(t, (sum.get(t) || 0) + v); return [...sum].sort((p, q) => p[1] - q[1]); }

/* One list for the event pages: measures and storylines, each once, also those that reach no company */
function items() {
  const out = [], told = Object.fromEntries((S.stories || []).map(l => [l.id, l])), m = S.more;
  const measures = m?.measures || Object.values(S.events).filter(e => e.k !== "news").map(e => ({ id: e.id, t: e.t, full: e.full, k: e.k, state: "active", status: "In force", since: e.since, sum: e.sum, at: [] }));
  for (const q of measures) { const e = S.events[q.id], hit = e ? e.hit : (q.hit || []).map(r => [r[0], r[1]]).sort((p, r) => p[1] - r[1]); out.push({ ...q, type: "measure", cat: MECH[q.k] || "Measure", last: e?.last || null, pub: e?.pub, lvl: e?.lvl || q.lvl, press: e?.press, head: e?.head, src: e?.src || [], effect: e ? [q.id] : [], hit, counts: q.state === "active", ...tally(hit) }); }
  const lines = m?.lines || (S.stories || []).map(l => ({ ...l, cat: "politics", state: "developing", to: [] }));
  for (const q of lines) { const l = told[q.id], effect = l ? l.effect.filter(i => S.events[i]) : [...new Set([...q.ids, ...(q.to || [])])].filter(i => S.events[i]), hit = effect.length ? join(effect) : []; out.push({ ...q, type: "story", catId: q.cat, cat: CAT[q.cat] || words(q.cat), effect, hit, counts: true, dev: l?.dev, why: l?.why, press: l?.press, texts: l?.texts, ...tally(hit) }); }
  for (const l of S.stories || []) if (m && !out.some(i => i.id === l.id)) out.push({ ...l, type: "story", cat: "News", state: "developing", effect: l.effect, hit: join(l.effect.length ? l.effect : []) || [], counts: true, ...tally(l.effect.length ? join(l.effect) : []) });
  return out;
}
export const latest = () => S.items.filter(i => i.type === "story" && i.dev).sort((a, b) => b.last > a.last ? 1 : -1);
export const active = () => S.items.filter(i => i.type === "measure" && i.counts).sort((a, b) => b.size - a.size);
export const where = i => i.all ? "All countries" : i.at.length > 3 ? `${land(i.at[0])} and ${i.at.length - 1} more` : i.at.map(land).join(", ");

/* ---- components ---- */
export const state = i => x("span.st." + i.state, { title: STATE_SAYS[i.state] || "" }, x("i"), i.type === "measure" && i.status !== STATE[i.state] && i.state !== "ended" ? i.status.replace("Becomes law on ", "Law from ").replace(" without signature", "") : STATE[i.state] || i.state);
export const proof = lvl => { const on = lvl ? 5 - lvl : 0; return x("span.pips" + (lvl >= 3 ? ".low" : ""), { title: LEVEL[lvl]?.[1] || "Not rated" }, x("span", { "aria-hidden": "true" }, [1, 2, 3, 4].map(n => x("i" + (n <= on ? ".on" : "")))), LEVEL[lvl]?.[0] || "Not rated"); };
export const sure = level => { const on = { low: 1, medium: 2, high: 3 }[level] || 0; return x("span.pips" + (on < 2 ? ".low" : ""), { title: "How well the estimate is supported. It says nothing about its size" }, x("span", { "aria-hidden": "true" }, [1, 2, 3].map(n => x("i" + (n <= on ? ".on" : "")))), level ? words(level) : "Not rated"); };
export const reach = i => !i.hit.length ? x("span.faint", "No company effect found") : !i.hurt && !i.help ? x("span.soft", `${i.counts ? "Tiny effect" : "Would have a tiny effect"} on ${firms(i.hit.length)}`) : x("span.n", i.hurt ? x("span.down", { title: "Companies that pay at least 0.1% of a year's sales" }, `▼ ${i.hurt} pay`) : "", i.hurt && i.help ? "  " : "", i.help ? x("span.up", { title: "Companies that gain at least 0.1% of a year's sales" }, `▲ ${i.help} gain`) : "", i.counts ? "" : x("span.warn", " if it applied"));
/* a bar from zero. most is the length of the longer side, low marks an uncertain value */
export function eff(v, most, low, zero = 50) { const i = x("i" + (low ? ".low" : "")), w = Math.min(1, Math.abs(v) / (most || 1)) * (v < 0 ? zero : 100 - zero), e = x("span.eff", i); e.style.setProperty("--z", zero + "%"); i.style.cssText = `--c:var(--${v < 0 ? "neg" : "pos"});left:${v < 0 ? zero - w : zero}%;width:${v ? `max(2px,${w}%)` : 0}`; return e; }
export const kind = (t, cls = "", title) => x("span.kind" + (cls ? "." + cls : ""), { title }, t);
export function sec(title, sub, ...body) { const side = title?.side, e = x("section.sec", x("header", x("h2", title?.t || title), side || ""), sub ? x("p", sub) : "", x("div.body", ...body)); return e; }
export const head = (title, sub, ...right) => x("div.head", x("div", x("h1", title), sub ? x("p", sub) : ""), ...right);
export const back = () => x("button.back", { onclick: () => S.steps > 1 ? history.back() : go("overview") }, icon("M15 5l-7 7 7 7"), "Back");
export const legend = (...l) => x("div.lg", l.map(([c, t, hatch]) => { const i = x("i" + (hatch ? ".hatch" : "")); i.style.cssText = hatch ? `--c:${c}` : `background:${c}`; return x("span", i, t); }));
export const out = (url, ...kids) => /^https?:\/\//.test(url || "") ? x("a.a", { href: url, target: "_blank", rel: "noopener nofollow" }, ...kids) : x("span", ...kids);
export function seg(label, options, now, pick) { const e = x("div.seg", { role: "group", "aria-label": label }), set = v => { for (const b of e.children) b.setAttribute("aria-pressed", b.dataset.v === String(v)); }; for (const [v, t] of options) { const b = x("button", { onclick: () => { set(v); pick(v); } }, t); b.dataset.v = v; e.append(b); } set(now); return e; }
export function choose(label, options, now, pick) { const e = x("select", { onchange: () => { e.classList.toggle("set", e.selectedIndex > 0); pick(e.value); } }); for (const o of options) if (o.group) e.append(x("optgroup", { label: o.group }, o.list.map(([v, t]) => x("option", { value: v }, t)))); else e.append(x("option", { value: o[0] }, o[1])); e.value = now; if (e.selectedIndex < 0) e.selectedIndex = 0; e.classList.toggle("set", e.selectedIndex > 0); return x("label.fld", label, e); }
export function typed(label, hint, now, pick) { let wait; const e = x("input", { type: "search", placeholder: hint, value: now, autocomplete: "off", spellcheck: false, oninput: () => { clearTimeout(wait); wait = setTimeout(() => pick(e.value.trim().toLowerCase()), 120); } }); return x("label.fld", label, e); }
export const empty = (title, text, act) => x("div.empty", x("b", title), text, act ? x("div", x("button.btn", { onclick: act[1] }, act[0])) : "");
export const broken = (what, again) => empty(`${what} could not be loaded`, "The rest of the page works. Please check your connection.", ["Try again", again]);
export const wait = (lines = 4) => x("div", { "aria-busy": "true", "aria-label": "Loading" }, Array.from({ length: lines }, (_, i) => { const e = x("div.sk"); e.style.cssText = `height:${i ? 34 : 60}px;margin-bottom:8px`; return e; }));
/* a part that needs its own file: a skeleton, then the content, or a way to try again */
export function part(what, load, fill, lines) { const box = x("div", wait(lines)), mine = S.turn, run = () => { box.replaceChildren(wait(lines)); load().then(d => { if (mine === S.turn) box.replaceChildren(...[fill(d)].flat().filter(Boolean)); }).catch(e => { console.warn(e); if (mine === S.turn) box.replaceChildren(broken(what, run)); }); }; run(); return box; }
export function short(list, n, wrap) { const box = x("div"), fill = all => { box.replaceChildren(wrap(all ? list : list.slice(0, n))); if (!all && list.length > n) { const b = x("button.a", { onclick: () => fill(true) }, `Show all ${num(list.length)}`); b.style.cssText = "min-height:36px;margin-top:4px"; box.append(b); } }; fill(false); return box; }

/* one tooltip for everything: by mouse, by focus, by touch on charts */
const box = x("div.tip", { role: "tooltip", hidden: true });
export const hideTip = () => { box.hidden = true; };
export function showTip(at, ...kids) { if (!box.isConnected) document.body.append(box); box.replaceChildren(...kids.flat().filter(k => k != null && k !== "")); box.hidden = false; const w = box.offsetWidth, h = box.offsetHeight; box.style.left = Math.max(8, Math.min(innerWidth - w - 8, at.x - w / 2)) + "px"; box.style.top = (at.y - h - 12 < 8 ? at.y + 18 : at.y - h - 12) + "px"; }
export function tip(e, text) { e.addEventListener("pointermove", v => { const t = text(v); t ? showTip({ x: v.clientX, y: v.clientY }, t) : hideTip(); }); e.addEventListener("pointerleave", hideTip); e.addEventListener("focus", () => { if (!e.matches(":focus-visible")) return; const r = e.getBoundingClientRect(), t = text(); if (t) showTip({ x: r.left + r.width / 2, y: r.top }, t); }); e.addEventListener("blur", hideTip); return e; }
/* draws again when its width changes */
export function chart(label, draw) { const e = x("div.ch"); let last = 0; const ro = new ResizeObserver(() => { const w = e.clientWidth; if (!w || w === last) return; last = w; e.replaceChildren(...[draw(w)].flat()); const g = e.querySelector("svg"); if (g && label) { g.setAttribute("role", "group"); g.setAttribute("aria-label", label); } }); ro.observe(e); undo.push(() => ro.disconnect()); return e; }

/* the panel at the side */
export function drawer(title, ...kids) { const d = $("drawer"); hideTip(); d.replaceChildren(x("header", x("h2", title), x("button.ib", { onclick: () => d.close(), "aria-label": "Close" }, icon("M6 6l12 12M18 6L6 18"))), ...kids.flat().filter(Boolean)); if (!d.open) d.showModal(); d.scrollTop = 0; }

/* rows that lead somewhere */
export const firmRow = (t, v, note) => { const f = by[t]; return x("li", x("button.r1", { onclick: () => go("c-" + key(t)) }, x("span", x("b", f.name), " ", x("small.mono", t)), v == null ? x("span.score", f.score == null ? "–" : String(f.score)) : amount(v), note ? x("small", note) : "")); };
/* set by pictures.js, so that this file does not need it */
export const extra = { thumb: () => "" };
export function storyRow(i) {
  const pic = extra.thumb(i);
  const dev = (i.dev || []).filter(d => d.t !== i.t), wide = dev.filter(d => d.pub > 1), two = (wide.length < 2 ? dev : wide).slice(0, 2);
  return x("li.ev" + (pic ? ".has-pic" : ""), x("button", { onclick: () => go("e-" + i.id) }, pic, x("span.t", i.t), i.last ? x("time", { dateTime: i.last }, ago(i.last)) : x("time", `since ${day(i.since)}`),
    x("span.m", [i.type === "story" ? where(i) : "", i.cat, i.pub ? many(i.pub, "publisher") : ""].filter(Boolean).join(" · ")), two.length ? x("span.d", two.map(d => x("span", d.t))) : "",
    x("span.x", reach(i), state(i), proof(i.lvl))));
}

/* who pays and who gains, from [[ticker, percent of sales]] */
export function payers(hit, notes) {
  const l = hit.filter(r => by[r[0]]), most = Math.max(...l.map(r => Math.abs(r[1])), .0001), bad = l.filter(r => r[1] < 0), good = l.filter(r => r[1] > 0).reverse();
  const col = (t, r) => r.length ? x("div", x("h3", `${t} (${num(r.length)})`), short(r, 8, q => x("ul.ls", q.map(([k, v]) => { const b = eff(Math.abs(v), most, 0, 0); if (v < 0) b.firstChild.style.setProperty("--c", "var(--neg)"); b.style.gridColumn = "1/-1"; b.style.height = "5px"; return x("li", x("button.r1", { onclick: () => go("c-" + key(k)) }, x("span", x("b", by[k].name), " ", x("small.mono", k)), amount(v), b, notes?.[k] ? x("small", notes[k]) : "")); })))) : "";
  return x("div.pairs", col("They pay", bad), col("They gain", good));
}
export function sectorsOf(hit) {
  const g = {}; for (const [t, v] of hit) if (by[t]) (g[by[t].sector] ??= []).push(v); const all = Object.fromEntries(S.sectors.map(n => [n, S.firms.filter(f => f.sector === n).length]));
  const l = Object.entries(g).map(([n, v]) => ({ n, c: v.length, bad: v.reduce((a, b) => a + Math.min(b, 0), 0) / all[n], good: v.reduce((a, b) => a + Math.max(b, 0), 0) / all[n] })).sort((a, b) => a.bad + a.good - b.bad - b.good), a = Math.max(...l.map(r => -r.bad), 0), b = Math.max(...l.map(r => r.good), 0), zero = a + b ? 100 * a / (a + b) : 50;
  return x("div.sectors", l.map(r => { const bar = eff(r.bad, a, 0, zero); bar.append(eff(r.good, b, 0, zero).firstChild); return tip(x("button", { onclick: () => go("companies-" + r.n) }, x("span", r.n), bar, x("span.n." + side(r.bad + r.good), pct(r.bad + r.good)), x("span.n.o.faint", many(r.c, "company", "companies"))), () => [x("b", r.n), `Costs ${pct(r.bad, true)}, gains ${pct(r.good, true)} of sales for the average company of the sector`]); }));
}
