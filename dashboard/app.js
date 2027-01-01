/* The shell: address to page, navigation, search, data freshness, light and dark. */
import { S, by, undo, $, x, icon, go, key, land, num, many, day, clock, ago, load, newer, lazy, drawer, hideTip, broken, wait, empty, words } from "./core.js";
import { pictures, give, credits } from "./pictures.js";

const main = $("main"), nav = $("nav"), fresh = $("fresh");
const TABS = [["overview", "Overview", "M4 13h6V4H4zM14 20h6V4h-6zM4 20h6v-3H4z"], ["events", "Events", "M5 6h14M5 12h14M5 18h9"], ["companies", "Companies", "M4 20V9l6-4v15M10 20h10v-9H10M14 14.5h2"], ["impact", "Impact", "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z", 1], ["network", "Network", "M6 8.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM18 14.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM6 20.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM8.3 7l7.4 4M8.3 17l7.4-4"], ["evidence", "Evidence", "M6 3h9l4 4v14H6zM9 11h7M9 15h7", 1], ["sentiment", "Sentiment", "M4 5h16v11H10l-5 4v-4H4z", 1]];
for (const [to, name, d, wide] of TABS) { const b = x("button" + (wide ? ".wide" : ""), { onclick: () => go(to) }, icon(d), name); b.dataset.to = to; nav.append(b); }
nav.append(x("button.more-tab", { onclick: more, "aria-haspopup": "dialog" }, icon("M5 12h.01M12 12h.01M19 12h.01"), "More"));

/* ---- addresses. Older ones keep working ---- */
const view = (file, name) => async (...a) => (await import(`./${file}.js`))[name](main, ...a);
const ROUTES = [
  [/^(overview|today|)$/, "overview", "Overview", view("overview", "overview")],
  [/^(events|news)$/, "events", "Events", view("events", "events")],
  [/^(?:e|event)-(.+)$/, "events", id => S.item[id]?.t || S.inside[id]?.t || S.events[id]?.t || "Event", view("events", "event")],
  [/^companies(?:-(.+))?$/, "companies", "Companies", view("companies", "companies")],
  [/^c-(.+)$/, "companies", t => by[t.replace("-", ".")]?.name || "Company", view("companies", "company")],
  [/^labels$/, "companies", "Buy and sell labels", view("labels", "labels")],
  [/^impact$/, "impact", "Impact", view("impact", "impact")],
  [/^network(?:-(.+))?$/, "network", "Network", view("graph", "network")],
  [/^pictures$/, "evidence", "Pictures", () => credits(main)],
  [/^evidence(?:-(.+))?$/, "evidence", "Evidence", view("evidence", "evidence")],
  [/^place-([A-Z]{2})$/, "evidence", land, view("evidence", "place")],
  [/^good-(.+)$/, "evidence", words, view("evidence", "good")],
  [/^((?:sentiment|s-).*)$/, "sentiment", at => (at.startsWith("s-") ? (by[at.slice(2).replace("-", ".")]?.name || "") + " " : "") + "Sentiment", view("tone", "tone")]];
let touched = false; for (const k of ["wheel", "touchstart", "keydown"]) addEventListener(k, () => { touched = true; }, { passive: true });
let entries = +sessionStorage.n || 0; const spots = {}; let here = null; history.scrollRestoration = "manual"; S.steps = 0;

async function show() {
  let at; try { at = decodeURIComponent(location.hash.slice(1)); } catch { at = ""; } if (at === "main") return main.focus();
  if (S.at && by[at.replace("-", ".")]) at = "c-" + at;                         // #AAPL
  if (here != null) spots[here] = scrollY; const old = history.state?.n; here = old ?? ++entries; if (old == null) { history.replaceState({ n: here }, ""); sessionStorage.n = entries; S.steps++; }
  S.turn = (S.turn || 0) + 1; const mine = S.turn; undo.splice(0).forEach(f => f()); hideTip(); for (const d of document.querySelectorAll("dialog[open]")) d.close();
  let hit; const r = ROUTES.find(r => (hit = at.match(r[0]))); const tab = r?.[1];
  for (const b of nav.children) b.dataset.to === tab ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"); if (["impact", "evidence", "sentiment"].includes(tab)) nav.lastChild.setAttribute("aria-current", "page");
  document.title = (!r ? "Not found · " : tab === "overview" ? "" : (typeof r[2] === "string" ? r[2] : r[2](hit[1])) + " · ") + "kaibo-intel";
  main.style.animation = "none"; void main.offsetWidth; main.style.animation = "";
  if (!r) return main.replaceChildren(x("h1.sr", "Not found"), empty("There is no such page", "The address may be old.", ["Go to the overview", () => go("overview")]));
  const slow = setTimeout(() => { if (mine === S.turn) main.replaceChildren(wait(6)); }, 150);
  try { await r[3](hit[1], () => mine === S.turn); } catch (e) { console.error(e); if (mine === S.turn) main.replaceChildren(broken("This page", show)); } clearTimeout(slow);
  if (mine !== S.turn) return; if (!main.querySelector("h1")) main.prepend(x("h1.sr", document.title)); const y = old == null ? 0 : spots[old] || 0; scrollTo(0, y); for (let n = 1; y && n < 8; n++) setTimeout(() => { if (mine === S.turn && scrollY < y - 2 && !touched) scrollTo(0, y); }, n * 60); touched = false; if (S.steps > 1 && old == null) main.focus({ preventScroll: true });
}
$("skip").onclick = e => { e.preventDefault(); main.focus(); };

/* ---- freshness: the true age of the data, never "live" ---- */
let waiting = false;
function age() {
  const h = (Date.now() - new Date(S.at)) / 36e5; fresh.className = "fresh" + (h > 26 ? " old" : h > 3 ? " late" : "");
  const t = waiting ? "Newer data. Load it" : `Updated ${ago(S.at)}`; fresh.replaceChildren(x("i"), x("span", t)); fresh.setAttribute("aria-label", t + ". Details about the data"); fresh.title = `${day(S.at)}, ${clock(S.at)} in Berlin`;
}
async function look() { if (document.hidden) return; age(); try { if (await newer()) { waiting = true; age(); } } catch { /* offline: the age says enough */ } }
fresh.onclick = () => waiting ? location.reload() : data();
function data() {
  const c = S.coverage || {}, list = x("div", wait(3));
  drawer("About the data", x("dl.kv", [["Last update", `${day(S.at)}, ${clock(S.at)} in Berlin (${ago(S.at)})`], ["Planned", "Every 30 minutes. Company figures and sources once a day"], ["Compared with", S.compared_with ? day(S.compared_with) : "No earlier day"], ["Companies", `${num(c.with_score)} of ${num(c.companies)} have a score`], ["News events read", num(c.news_read)], ["Reach a company", num(c.news_that_reach_a_company)], ["No rule fits", `${num(c.news_without_a_rule)}. These change no score`]].flatMap(([k, v]) => [x("dt", k), x("dd", v)])),
    x("p.small", { style: "margin-top:16px" }, x("button.a", { onclick: () => go("evidence-sources") }, "See every source and when it last answered")));
}
const paint = () => { const dark = document.documentElement.dataset.theme !== "light"; $("theme").textContent = dark ? "Use the light theme" : "Use the dark theme"; document.querySelector("[name=theme-color]").content = dark ? "#0e1013" : "#f6f7f9"; };
const turn = () => { const t = document.documentElement.dataset.theme === "light" ? "dark" : "light"; document.documentElement.dataset.theme = t; try { localStorage.theme = t; } catch { /* private window */ } paint(); };
$("theme").onclick = turn; paint();
function more() {
  drawer("More", x("ul.ls", [["impact", "Impact map", "Which event hits which sector"], ["evidence", "Evidence", "Quotes and sources behind the links"], ["sentiment", "Sentiment", "The tone of headlines, apart from the score"]].map(([to, t, d]) => x("li", x("button.r1", { onclick: () => go(to) }, x("b", t), x("span.faint", "›"), x("small", d))))),
    x("div", { style: "display:flex;flex-wrap:wrap;gap:8px;margin-top:18px" }, x("button.btn", { onclick: () => { $("drawer").close(); seek(); } }, "Search"), x("button.btn", { onclick: data }, "About the data"), x("button.btn", { onclick: turn }, "Light or dark")));
}
$("drawer").onclick = e => { if (e.target.id === "drawer" && e.clientX && (e.clientX < e.target.getBoundingClientRect().left || e.clientY < e.target.getBoundingClientRect().top)) e.target.close(); };

/* ---- search over what we hold ---- */
let all, spot = 0, goods, net = false; const find = $("find"), q = $("q"), hits = $("hits"), plain = t => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
function index() {
  const e = (group, name, to, note, also = "", rank = 0) => ({ group, name, to, note, rank, text: plain(name), also: plain(also) }), out = [];
  for (const f of S.firms) out.push({ ...e("Companies", f.name, "c-" + key(f.t), `${f.t} · ${f.score ?? "–"}`, f.t), tick: f.t.toLowerCase() });
  for (const i of S.items) out.push(e("Events", i.t, "e-" + i.id, i.cat, `${i.full || ""} ${i.at.map(land).join(" ")} ${i.sum || ""}`, i.size));
  for (const s of S.sectors) out.push(e("Sectors", s, "companies-" + s, many(S.firms.filter(f => f.sector === s).length, "company", "companies"), "industry"));
  const seen = new Set(S.items.flatMap(i => i.at)); for (const c of new Set([...seen, ...(goods?.places || [])])) out.push(e("Countries", land(c), "place-" + c, `${S.items.filter(i => i.at.includes(c)).length} events`, c));
  for (const [g, n] of goods?.goods || []) out.push(e("Materials", words(g), "good-" + g, many(n, "company", "companies")));
  return out;
}
async function wider() { if (goods) return; try { const [ev, pl] = await Promise.all([lazy("evidence.json"), lazy("places.json")]), n = {}; for (const r of ev) if (r[2].startsWith("commodity:")) (n[r[2].slice(10)] ??= new Set()).add(r[0]); goods = { goods: Object.entries(n).map(([g, v]) => [g, v.size]), places: Object.keys(pl) }; all = index(); if (find.open) search(); } catch { /* the rest of the search works */ } }
function seek(e) { net = e?.detail === "network"; q.placeholder = net ? "Company or event to put in the centre" : "Company, ticker, event, country, material"; all ||= index(); wider(); if (!find.open) find.showModal(); q.value = ""; search(); q.focus(); }
function search() {
  const t = plain(q.value.trim()); let l;
  if (!t) l = [...all.filter(i => i.group === "Events").sort((a, b) => b.rank - a.rank).slice(0, 5).map(i => ({ ...i, group: "Largest events" })), ...["overview", "events", "companies", "impact", "network", "evidence", "sentiment"].map(p => ({ group: "Pages", name: words(p), to: p, note: "" }))];
  else {
    const w = t.split(/\s+/), rate = i => i.tick === t ? 100 : i.text === t ? 90 : i.text.startsWith(t) ? 70 : i.tick?.startsWith(t) ? 60 : w.every(v => (" " + i.text).includes(" " + v)) ? 50 : w.every(v => i.text.includes(v)) ? 30 : w.every(v => (i.text + " " + i.also).includes(v)) ? 12 : 0, n = {};
    const found = all.map(i => [rate(i), i]).filter(r => r[0]).sort((a, b) => b[0] - a[0] || b[1].rank - a[1].rank || a[1].name.length - b[1].name.length), top = {}; for (const [r, i] of found) top[i.group] ??= r;
    l = found.map(r => r[1]).filter(i => (n[i.group] = (n[i.group] || 0) + 1) <= (i.group === "Companies" || i.group === "Events" ? 6 : 4)).sort((a, b) => top[b.group] - top[a.group] || a.group.localeCompare(b.group));
    if (t.length > 2 && !net) l.push({ group: "Evidence", name: `Search the evidence for “${q.value.trim()}”`, to: "evidence-q-" + q.value.trim(), note: "quotes and sources" });
  }
  if (net) l = (t ? l : l.concat(all.filter(i => i.group === "Companies").slice(0, 5))).filter(i => /^(e|c)-/.test(i.to)).map(i => ({ ...i, to: "network-" + i.to.slice(2) })); spot = 0; let g; const out = []; l.forEach((i, n) => { if (i.group !== g) out.push(x("h3", { role: "presentation" }, g = i.group)); const b = x("button", { role: "option", id: "hit" + n, tabIndex: -1, onclick: () => pick(i) }, x("span", i.name), x("small", i.note)); b.item = i; b.onpointermove = () => { if (spot !== n) point(n); }; out.push(b); });
  hits.replaceChildren(...out, ...(t && l.length < 2 && l[0]?.group === "Evidence" || !l.length ? [empty("Nothing found", "Try a shorter word, a ticker or a country.")] : [])); point(0); hits.scrollTop = 0;
}
const pick = i => { find.close(); go(i.to); };
function point(n) { const o = hits.querySelectorAll("[role=option]"); if (!o.length) return q.removeAttribute("aria-activedescendant"); spot = (n + o.length) % o.length; o.forEach((b, i) => b.setAttribute("aria-selected", i === spot)); o[spot].scrollIntoView({ block: "nearest" }); q.setAttribute("aria-activedescendant", "hit" + spot); }
q.oninput = search; q.onkeydown = e => { if (e.key === "Escape") { e.preventDefault(); find.close(); } else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); point(spot + (e.key === "ArrowDown" ? 1 : -1)); } else if (e.key === "Enter") { e.preventDefault(); hits.querySelectorAll("[role=option]")[spot]?.click(); } };
$("shut").onclick = () => find.close(); find.onclick = e => { if (e.target === find) find.close(); }; document.querySelector("[data-find]").onclick = seek; addEventListener("seek", seek);
addEventListener("keydown", e => { if (!S.at) return; const typing = /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName); if ((e.key === "/" && !typing && !e.metaKey && !e.ctrlKey) || (e.key.toLowerCase() === "k" && (e.metaKey || e.ctrlKey))) { e.preventDefault(); $("drawer").open && $("drawer").close(); seek(); } });

/* ---- start ---- */
async function start() {
  main.replaceChildren(wait(7));
  const pics = pictures(); try { await load(); await Promise.race([pics.then(give), new Promise(r => setTimeout(r, 1500))]); } catch (e) { console.error(e); return main.replaceChildren(broken("The data", start)); }
  $("foot").textContent = "The score is a size, from 0 to 100, where 50 is neutral. It is not a probability, a price forecast, a recommendation or a trading signal. Made by fixed rules from free public sources." + (S.signals ? " The buy and sell labels are apart from it: an unproven test, no better than chance so far, and no advice." : "");
  age(); addEventListener("hashchange", show); setInterval(look, 6e4 * 5); document.addEventListener("visibilitychange", look); addEventListener("online", look); show();
}
start();
