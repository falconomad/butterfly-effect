/* The sentiment pages: #sentiment, #sentiment-companies, #sentiment-news, #s-AAPL.
   Apart from the rest of the page: it reads only the files in sentiment/, and nothing else uses them.
   A company or a day without enough news shows no score. It never shows 0 in its place. */
const FORM = 1, OLD_HOURS = 30, NAMES = { de: "German", en: "English", es: "Spanish", fr: "French", it: "Italian", ja: "Japanese", nl: "Dutch", pt: "Portuguese" };
const WHY = { show: "a film, show or sport", unsure: "unclear if it is about the company", product: "only a product", platform: "only the platform", offer: "a shopping offer", local: "a single shop or site", voice: "its people talk about others", notice: "a notice without news", howto: "a how-to", charity: "a donation", holding: "someone's shares in it", rival: "about a rival" };
const LABEL = { negative: "Negative", neutral: "Neutral", positive: "Positive" }, COLOUR = { negative: "cost", neutral: "rest", positive: "gain" };
const CSS = `
.sen-tabs { margin: 20px 0 26px; width: fit-content; max-width: 100% } .sen-warn { background: var(--fill); border-radius: 0; border-left: 3px solid var(--warn); padding: 12px 16px; margin: 0 0 20px; max-width: none }
.sen-dist { display: flex; gap: 2px; height: 10px; margin-top: 14px } .sen-dist i { min-width: 3px }
.sen-chart { position: relative; margin-top: 14px; touch-action: pan-y } .sen-chart svg { display: block; width: 100%; overflow: visible } .sen-chart text { font: 400 12px var(--f); fill: var(--soft) } .sen-chart .tip { top: 0; transform: translate(-50%, -100%) }
.sen-table { width: 100%; border-collapse: collapse; margin-top: 12px } .sen-table td:not(:first-child) { font-variant-numeric: tabular-nums } .sen-table th, .sen-table td { text-align: right; padding: 8px 0 8px 16px; border-bottom: 1px solid var(--hair); white-space: nowrap } .sen-table th { font-weight: 500; font-size: .8125rem; color: var(--soft) } .sen-table :is(th, td):first-child { text-align: left; padding-left: 0; white-space: normal } .sen-table td button b { font-weight: 500 } .sen-table td button:hover b { text-decoration: underline; text-underline-offset: 3px } .sen-table td button { min-height: 32px } .sen-table td small { display: block; color: var(--soft); font-size: .8125rem }
.sen-map { margin-top: 8px } .sen-map h3 { margin: 22px 0 8px } .sen-tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(62px, 1fr)); gap: 3px } .sen-tiles button { height: 46px; border-radius: 2px; text-align: center; font-size: .8125rem; font-weight: 500; line-height: 1.15 } .sen-tiles button span { display: block; font-weight: 400 } .sen-tiles .none { box-shadow: inset 0 0 0 1px var(--hair); color: var(--soft); font-weight: 500 } .sen-tiles button:hover { outline: 2px solid var(--ink) }
.sen-over { position: relative } .sen-filter { display: flex; flex-wrap: wrap; gap: 12px; margin: 18px 0 4px } .sen-filter label { display: grid; gap: 4px; font-size: .8125rem; color: var(--soft) } .sen-filter :is(select, input) { height: 34px; padding: 0 10px; border: 1px solid var(--line2); border-radius: 3px; background: var(--panel); color: var(--ink); font: inherit; font-size: .8125rem; max-width: 100% } .sen-filter input { width: 11em }
.sen-news a { display: inline-block; padding: 3px 0; font-weight: 500; line-height: 1.3; text-decoration: none } .sen-news a:hover { text-decoration: underline } .sen-news .row { grid-template-columns: 1fr auto } .sen-tone { display: inline-flex; align-items: center; gap: 7px; font-size: .8125rem; white-space: nowrap } .sen-tone i, .sen-key i { width: 11px; height: 11px; border-radius: 50%; display: inline-block; flex: none }
.sen-score { grid-template-columns: 1fr; gap: 14px }  .sen-pair h3 { margin-top: 20px } .sen-chart + h3 { margin-top: 24px }
.sen-key i { margin-right: 7px; vertical-align: -1px } .sen-link { font: inherit; text-decoration: underline; text-underline-offset: 3px }
@media (max-width: 860px) { .sen-filter :is(select, input) { height: 44px; font-size: 1rem } }
@media (max-width: 640px) { .sen-wide { display: none } .sen-table :is(th, td) { padding-left: 10px } .sen-filter label { flex: 1 1 42% } .sen-filter :is(select, input) { width: 100% } .sen-tiles { grid-template-columns: repeat(auto-fill, minmax(56px, 1fr)) } }`;

export function sentiment(tools) {
  const { make, tap, draw, wrap, h, p, get, many, rows, back, short, go, key, main, undo, brief } = tools;
  const style = make("style", "", CSS); document.head.append(style);
  let O, firms, read = 0; const parts = {}, days = {};
  const keep = { sector: "", sort: "score", least: 0, way: "", show: "map", paint: "score" }, ask = { firm: "", language: "", label: "", site: "", sure: 0, from: "", to: "" };
  const open = t => go("s-" + key(t)), num = v => v == null ? "–" : (v <= -.005 ? "−" : v >= .005 ? "+" : "") + Math.abs(v).toFixed(2);
  const tint = v => v == null ? "" : v <= -.05 ? "cost" : v >= .05 ? "gain" : "", figure = v => make("span", "num " + tint(v), num(v));
  const word = s => s == null ? "Too few headlines for a score" : s <= -.4 ? "Mostly negative" : s < -.12 ? "Rather negative" : s <= .12 ? "Balanced" : s < .4 ? "Rather positive" : "Mostly positive";
  const way = f => f.speed == null ? "no comparison" : Math.abs(f.speed) < 1 ? "steady" : f.speed > 0 ? "better" : "worse", level = { "too few": "too few headlines", low: "few headlines", medium: "enough headlines", high: "many headlines" };
  const date = d => new Date(d + "T12:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short" }), when = t => new Date(t + ":00Z").toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Berlin" });
  const ago = t => { if (!t) return "no news"; const n = (Date.now() - new Date(t + ":00Z")) / 36e5; return n < 1 ? "under 1 h" : n < 36 ? `${Math.round(n)} h` : `${Math.round(n / 24)} days`; };
  const back_ = (d, n) => { const x = new Date(d + "T12:00:00Z"); x.setUTCDate(x.getUTCDate() - n); return x.toISOString().slice(0, 10); };
  const dot = name => { const i = make("i"); i.style.background = `var(--${name})`; return i; };

  async function load() {   // again after 10 minutes, so that an open page follows the data
    if (O && Date.now() - read < 6e5) return;
    const got = await get("sentiment/overview.json"); if (got.form !== FORM) throw Error("form");
    if (O && O.at !== got.at) for (const held of [parts, days]) for (const k of Object.keys(held)) delete held[k];
    O = got; read = Date.now();
    firms = O.companies.map(r => ({ t: r[0], name: r[1], sector: r[2], part: r[3], score: r[4], error: r[5], level: r[6], texts: r[7], sites: r[8], m7: r[9], m30: r[10], speed: r[11], at: r[12], labels: r[13], window: r[14], used: r[15] }));
  }
  function warnings() {
    const out = [], n = O.news_until ? (Date.now() - new Date(O.news_until + ":00Z")) / 36e5 : Infinity, seen = O.coverage.slice(-8, -1).reduce((a, x) => a + x[1], 0) / 7;
    if (n > OLD_HOURS) out.push(O.news_until ? `This is old: the newest news is from ${when(O.news_until)}.` : "No news was read yet.");
    if (seen < .9) out.push(`Only ${Math.round(100 * seen)}% of the news files of the last 7 days were read, so counts are too low.`);
    return out.length ? p("sen-warn", make("b", "", "Please note. "), out.join(" ")) : "";
  }
  function tabs(at) {
    const seg = make("div", "seg sen-tabs"); seg.setAttribute("role", "group"); seg.setAttribute("aria-label", "Parts of Sentiment");
    for (const [to, name] of [["sentiment", "Overview"], ["sentiment-companies", "Companies"], ["sentiment-news", "Headlines"]]) { const b = tap("", () => go(to), name); b.setAttribute("aria-pressed", to === at); seg.append(b); }
    return seg;
  }

  /* ---- pieces ---- */
  function shares([up, flat, down]) {
    const all = up + flat + down, bar = make("div", "sen-dist"), text = make("div", "key sen-key"); if (!all) return p("soft", "No headline was about it.");
    for (const [name, n] of [["negative", down], ["neutral", flat], ["positive", up]]) { if (n) { const i = make("i"); i.style.cssText = `flex:${n} 0 0;background:var(--${COLOUR[name]})`; i.title = `${LABEL[name]}: ${n}`; bar.append(i); } text.append(make("span", "", dot(COLOUR[name]), `${LABEL[name]} ${n} (${Math.round(100 * n / all)}%)`)); }
    bar.setAttribute("role", "img"); bar.setAttribute("aria-label", text.textContent); return make("div", "", bar, text);
  }
  /* One line over the days. rows: [day, value or null, error or null, more text]. A day without a value leaves a gap. */
  function line(points, { label, tall = 200, zero = true, text = num, colour = "ink" }) {
    const box = make("div", "sen-chart"), svg = draw("svg", { role: "img", "aria-label": label }), tip = make("div", "tip"); tip.hidden = true; box.append(svg, tip);
    const held = points.filter(x => x[1] != null); if (held.length < 2) return p("soft", "Not enough days for a chart yet.");
    let lo = Math.min(...held.map(x => x[1] - (x[2] || 0))), hi = Math.max(...held.map(x => x[1] + (x[2] || 0))); if (zero) { const m = Math.max(.2, Math.abs(lo), Math.abs(hi)); lo = -m; hi = m; } else { const m = (hi - lo) * .06 || 1; lo -= m; hi += m; }
    const RIGHT = 52, UNDER = 22; let w = 0; const X = i => 1 + (w - RIGHT - 6) * i / (points.length - 1), Y = v => 6 + (tall - UNDER - 12) * (hi - v) / (hi - lo);
    const size = () => {
      w = box.clientWidth; if (!w) return; svg.replaceChildren(); svg.setAttribute("height", tall);
      for (const v of zero ? [hi, 0, lo] : [hi, (hi + lo) / 2, lo]) { svg.append(draw("line", { x1: 0, x2: w - RIGHT, y1: Y(v), y2: Y(v), stroke: zero && v === 0 ? "var(--soft)" : "var(--hair)" })); const t = draw("text", { x: w, y: Y(v) + 4, "text-anchor": "end" }); t.textContent = text(v); svg.append(t); }
      const runs = []; let run = []; points.forEach((x, i) => { if (x[1] == null) { if (run.length) runs.push(run); run = []; } else run.push(i); }); if (run.length) runs.push(run);
      for (const r of runs) {
        if (points[r[0]][2] != null) svg.append(draw("path", { d: "M" + r.map(i => `${X(i)} ${Y(points[i][1] + points[i][2])}`).join("L") + "L" + [...r].reverse().map(i => `${X(i)} ${Y(points[i][1] - points[i][2])}`).join("L") + "Z", fill: "var(--rest)", opacity: .45 }));
        svg.append(r.length > 1 ? draw("path", { d: "M" + r.map(i => `${X(i)} ${Y(points[i][1])}`).join("L"), fill: "none", stroke: `var(--${colour})`, "stroke-width": 2, "stroke-linejoin": "round" }) : draw("circle", { cx: X(r[0]), cy: Y(points[r[0]][1]), r: 3, fill: `var(--${colour})` }));
      }
      const steps = w < 480 ? 2 : 4; for (let k = 0; k <= steps; k++) { const i = Math.round((points.length - 1) * k / steps), t = draw("text", { x: X(i), y: tall - 3, "text-anchor": k === 0 ? "start" : k === steps ? "end" : "middle" }); t.textContent = date(points[i][0]); svg.append(t); }
    };
    const mark = draw("line", { y1: 6, y2: tall - UNDER, stroke: "var(--ink)" });
    box.onpointermove = e => { const o = box.getBoundingClientRect(), i = Math.max(0, Math.min(points.length - 1, Math.round((e.clientX - o.left - 1) / (w - RIGHT - 6) * (points.length - 1)))), x = points[i]; mark.setAttribute("x1", X(i)); mark.setAttribute("x2", X(i)); svg.append(mark); tip.replaceChildren(make("b", "", x[1] == null ? "No score" : text(x[1])), date(x[0]), x[3] ? `, ${x[3]}` : ""); tip.hidden = false; const half = tip.offsetWidth / 2; tip.style.left = Math.max(half, Math.min(w - half, X(i))) + "px"; };
    box.onpointerleave = () => { mark.remove(); tip.hidden = true; };
    const ro = new ResizeObserver(size); ro.observe(box); undo.push(() => ro.disconnect()); return box;
  }
  function columns(points, label) {   // headlines a day
    const box = make("div", "sen-chart"), svg = draw("svg", { role: "img", "aria-label": label, height: 64 }), tip = make("div", "tip"), most = Math.max(1, ...points.map(x => x[1])); tip.hidden = true; box.append(svg, tip); let w = 0;
    const size = () => { w = box.clientWidth - 52; if (w < 0) return; svg.replaceChildren(); const s = w / points.length; points.forEach(([, n], i) => { if (n) svg.append(draw("rect", { x: i * s, y: 60 - 54 * n / most, width: Math.max(1, s - (s > 5 ? 2 : .5)), height: 54 * n / most, rx: Math.min(3, s / 4), fill: "var(--soft)", opacity: .7 })); }); svg.append(draw("line", { x1: 0, x2: w, y1: 60.5, y2: 60.5, stroke: "var(--hair)" })); const t = draw("text", { x: w + 52, y: 12, "text-anchor": "end" }); t.textContent = most; svg.append(t); };
    box.onpointermove = e => { const i = Math.max(0, Math.min(points.length - 1, Math.floor((e.clientX - box.getBoundingClientRect().left) / w * points.length))); tip.replaceChildren(make("b", "", many(points[i][1], "headline")), date(points[i][0])); tip.hidden = false; tip.style.left = Math.max(60, Math.min(w - 10, (i + .5) * w / points.length)) + "px"; }; box.onpointerleave = () => { tip.hidden = true; };
    const ro = new ResizeObserver(size); ro.observe(box); undo.push(() => ro.disconnect()); return box;
  }
  function table(head, body, cls = "") { const t = make("table", "sen-table " + cls), tr = make("tr"); for (const [n, c] of head) { const x = make("th", c || "", n); x.scope = "col"; tr.append(x); } const b = make("tbody"); for (const r of body) b.append(make("tr", "", ...r.map((v, i) => make("td", head[i][1] || "", v)))); t.append(make("thead", "", tr), b); return t; }
  const hidden = (name, fill) => { const d = make("details", "more", make("summary", "", name)); d.style.cssText = "font-weight:400;text-decoration:none"; d.ontoggle = () => { if (d.open && d.children.length === 1) d.append(fill()); }; return d; };
  const article = (a, t) => { const [title, url, site, language, at, label, , sure, firm, copies, part] = a, link = make("a", "", title); if (/^https?:\/\//.test(url)) link.href = url; link.target = "_blank"; link.rel = "noopener nofollow"; if (language !== "en") link.lang = language;
    const tone = make("span", "sen-tone", dot(COLOUR[label]), LABEL[label]); tone.title = `The model gives this tone ${Math.round(100 * sure)}%`;
    const small = make("small", "", t ? make("b", "", t + ". ") : "", `${site}, ${NAMES[language] || language}, ${when(at)}. Tone ${Math.round(100 * sure)}% sure` + (firm < .8 ? ", company less sure" : "") + (copies > 1 ? `. ${copies} copies` : "")); if (part) small.append(make("br"), `Counted for it: “${part}”`);
    return make("div", "row", link, tone, small); };
  const how = () => { const d = make("div", "how"), last = p("soft small", `Sentiment made ${when(O.at.slice(0, 16))}, Berlin time, from news until ${O.news_until ? when(O.news_until) : "an unknown time"}. Model: multilingual-financial-sentiment-small, Apache-2.0. News: GDELT Project.`); last.style.marginTop = "28px"; last.style.maxWidth = "none"; for (const [t, x] of [["What the score says", "How headlines about a company are worded, over the last 7 days, or 28 when there are few: from −1, all negative, to +1, all positive. A publisher counts once a day. Copies of a text count once."], ["What it does not say", "It is no forecast of a share price and no advice. It is apart from the kaibo-intel score: neither changes the other."], ["How right it is", "A small open model reads the tone, on our own computer. In our test it read about two of three headlines right. So one headline means little, and many mean more."]]) d.append(make("div", "", h(3, t), p("", x))); return make("section", "", h(2, "How to read this"), d, last); };

  /* ---- overview ---- */
  function overview() {
    const m = O.market, by = Object.fromEntries(firms.map(f => [f.t, f])), big = make("div", "big"), fact = (v, t) => big.append(make("div", "", make("b", "", v), make("span", "", t)));
    fact(figure(m.score), "score of all companies"); fact(figure(m.move_7), "change in 7 days"); fact(figure(m.move_30), "change in 30 days");
    const lead = m.score == null ? "Too little news for a score of all companies" : `Company news is ${{ "Mostly negative": "mostly negative", "Rather negative": "rather negative", Balanced: "balanced", "Rather positive": "rather positive", "Mostly positive": "mostly positive" }[word(m.score)]}`;
    const list = (t, sub, l) => make("section", "", h(2, t), p("soft", sub), l.length ? rows(l.map(k => by[k]).filter(Boolean).map(f => tap("", () => open(f.t), make("b", "", f.name), make("span", "v", figure(f.m7)), make("small", "", `${f.t}, now ${num(f.score)}, ${many(f.texts, "headline")}`)))) : p("soft", "No change stands out from chance this week."));
    main.replaceChildren(wrap(make("div", "head", h(1, "Sentiment")), tabs("sentiment"), warnings(),
      make("div", "top", make("div", "", h(2, lead), p("sum", `${m.texts.toLocaleString("en-GB")} different headlines from ${m.publishers.toLocaleString("en-GB")} publishers in 7 days. ${m.companies} of ${firms.length} companies had enough of them for a score this week. ${firms.filter(f => f.window === 28).length} more have a score over 28 days.`), big, shares(m.labels)),
        make("div", "", h(3, "All companies together"), p("soft small", "Each company counts once. The scale is narrower than −1 to +1."), line(m.line.map(x => [x[0], x[1], null, many(x[2], "company", "companies")]), { label: "Score of all companies over the last 100 days", tall: 240 }),
          hidden("Show as a table", () => table([["Day"], ["Score"], ["Companies"]], [...m.line].reverse().map(x => [date(x[0]), num(x[1]), String(x[2])]))))),
      make("div", "two", list("Turning better", "The clearest rises in 7 days, given how many headlines there are.", O.movers.better), list("Turning worse", "The clearest falls in 7 days.", O.movers.worse)),
      make("section", "", h(2, "Fastest changes"), p("soft", "The change is more than twice what chance would explain. Strongest first."), O.movers.fast.length ? table([["Company"], ["7 days"], ["Now"], ["Times chance", "sen-wide"], ["Headlines", "sen-wide"]], O.movers.fast.map(k => by[k]).filter(Boolean).map(f => [tap("", () => open(f.t), make("b", "", f.name), make("small", "", f.t)), figure(f.m7), figure(f.score), Math.abs(f.speed).toFixed(1), String(f.texts)])) : p("soft", "None this week.")),
      how()));
  }

  /* ---- all companies: map and table ---- */
  const PAINT = { score: ["Score", f => f.score, .6], m7: ["7-day change", f => f.m7, .5], m30: ["30-day change", f => f.m30, .5] };
  function companies() {
    const box = make("div", "sen-over"), picks = make("div", "picks"), sub = p("soft"), segs = [];
    const seg = (field, options, label) => { const s = make("div", "seg"); s.setAttribute("role", "group"); s.setAttribute("aria-label", label); for (const [v, t] of options) { const b = tap("", () => { keep[field] = v; fill(); }, t); b.dataset.v = v; s.append(b); } segs.push([field, s]); return s; };
    const pick = (field, name, options) => { const s = make("select"); for (const [v, t] of options) { const o = make("option", "", t); o.value = v; s.append(o); } s.value = keep[field]; s.onchange = () => { keep[field] = typeof keep[field] === "number" ? +s.value : s.value; fill(); }; return make("label", "", name, s); };
    const ORDER = { score: f => -f.score, low: f => f.score, m7: f => -f.m7, m7low: f => f.m7, texts: f => -f.texts, new: f => -new Date(f.at + ":00Z") }, HAS = { score: "score", low: "score", m7: "m7", m7low: "m7", texts: "texts", new: "at" };
    const fill = () => {
      const l = firms.filter(f => (!keep.sector || f.sector === keep.sector) && f.texts >= keep.least && (!keep.way || way(f) === keep.way)), o = keep.sort;
      l.sort((a, b) => ORDER[o] ? (a[HAS[o]] == null) - (b[HAS[o]] == null) || (a[HAS[o]] == null ? 0 : ORDER[o](a) - ORDER[o](b)) || a.t.localeCompare(b.t) : a.name.localeCompare(b.name));
      sub.textContent = `${many(l.length, "company", "companies")}, ${l.filter(f => f.score != null).length} with a score. ${l.filter(f => f.window === 28).length} of these cover 28 days, because 7 days had too few headlines. The others had fewer than 5 in 28 days.`;
      for (const [field, s] of segs) for (const b of s.children) b.setAttribute("aria-pressed", b.dataset.v === keep[field]); for (const b of picks.children) b.setAttribute("aria-pressed", b.dataset.v === keep.sector);
      paint.hidden = keep.show !== "map"; box.replaceChildren(!l.length ? p("soft", "No company fits these filters.") : keep.show === "map" ? map(l) : list(l));
    };
    const map = l => {
      const [name, value, full] = PAINT[keep.paint], out = make("div", "sen-map"), tip = make("div", "tip"); tip.hidden = true; const groups = new Map(); for (const f of l) { if (!groups.has(f.sector)) groups.set(f.sector, []); groups.get(f.sector).push(f); }
      for (const [s, all] of [...groups].sort((a, b) => a[0].localeCompare(b[0]))) { const tiles = make("div", "sen-tiles"); for (const f of all) {
        const v = value(f), b = tap(v == null ? "none" : "", () => open(f.t), f.t, make("span", "", num(v))); if (v != null) b.style.background = `color-mix(in oklab, var(--${v < 0 ? "cost" : "gain"}) ${Math.round(8 + 52 * Math.min(1, Math.abs(v) / full))}%, var(--fill))`;
        b.setAttribute("aria-label", `${f.name}, ${name} ${v == null ? "not known" : num(v)}, ${way(f)}`); const show = () => { tip.replaceChildren(make("b", "", f.name), `Score ${num(f.score)}, ${way(f)}`, make("br"), `7 days ${num(f.m7)}, 30 days ${num(f.m30)}`, make("br"), `${many(f.used || f.texts, "headline")} in ${f.window || 7} days, newest: ${ago(f.at)}`); tip.hidden = false; const o = box.getBoundingClientRect(), r = b.getBoundingClientRect(), half = tip.offsetWidth / 2; tip.style.left = Math.max(half, Math.min(o.width - half, r.left - o.left + r.width / 2)) + "px"; tip.style.top = r.top - o.top + "px"; };
        b.onpointerenter = e => { if (e.pointerType === "mouse") show(); }; b.onfocus = () => { if (b.matches(":focus-visible")) show(); }; b.onpointerleave = b.onblur = () => { tip.hidden = true; }; tiles.append(b); } out.append(h(3, s), tiles); }
      out.append(tip); return out;
    };
    const list = l => { let n = 60; const inner = make("div"), more = () => { inner.replaceChildren(table([["Company"], ["Score"], ["7 days"], ["30 days", "sen-wide"], ["Direction", "sen-wide"], ["Headlines"], ["Newest", "sen-wide"]], l.slice(0, n).map(f => [tap("", () => open(f.t), make("b", "", f.name), make("small", "", keep.sector ? f.t : `${f.t}, ${brief[f.sector] || f.sector}`)), figure(f.score), figure(f.m7), figure(f.m30), way(f), f.window === 28 ? make("span", "", String(f.used), make("small", "", "28 days")) : String(f.texts), ago(f.at)]))); if (l.length > n) inner.append(tap("more", () => { n += 120; more(); }, `Show more of ${l.length}`)); }; more(); return inner; };
    for (const s of ["", ...new Set(firms.map(f => f.sector))].sort()) { const b = tap("", () => { keep.sector = s; fill(); }, s || "All"); b.dataset.v = s; picks.append(b); }
    const paint = seg("paint", Object.entries(PAINT).map(([k, v]) => [k, v[0]]), "Colour of the map");
    main.replaceChildren(wrap(make("div", "head", h(1, "Sentiment")), tabs("sentiment-companies"), warnings(), make("div", "tools", seg("show", [["map", "Map"], ["list", "Table"]], "View"), paint),
      make("div", "sen-filter", pick("sort", "Order", [["score", "Most positive"], ["low", "Most negative"], ["m7", "Most improved"], ["m7low", "Most worsened"], ["texts", "Most headlines"], ["new", "Newest news"], ["az", "A to Z"]]), pick("least", "Headlines in 7 days", [[0, "Any number"], [5, "5 or more"], [20, "20 or more"], [60, "60 or more"]]), pick("way", "Direction", [["", "Any"], ["better", "Better"], ["steady", "Steady"], ["worse", "Worse"], ["no comparison", "No comparison"]])), picks, sub,
      make("div", "key sen-key", make("span", "", dot("cost"), "Negative or worse"), make("span", "", dot("gain"), "Positive or better"), make("span", "", "An empty tile has too few headlines.")), box)); fill();
  }

  /* ---- headlines ---- */
  function news() {
    const dates = Object.keys(O.feed), box = make("div", "sen-news"), sub = p("soft"); if (!ask.to || !dates.includes(ask.to)) ask.to = dates[0]; if (!ask.from || !dates.includes(ask.from)) ask.from = dates.at(-1); let turn = 0;
    const languages = [...new Set(Object.keys(NAMES))].sort((a, b) => NAMES[a].localeCompare(NAMES[b]));
    const pick = (field, name, options) => { const s = make("select"); for (const [v, t] of options) { const o = make("option", "", t); o.value = v; s.append(o); } s.value = ask[field]; s.onchange = () => { ask[field] = s.value; fill(); }; return make("label", "", name, s); };
    const type = (field, name, hint) => { const i = make("input"); i.type = "search"; i.placeholder = hint; i.value = ask[field]; i.autocomplete = "off"; let wait; i.oninput = () => { clearTimeout(wait); wait = setTimeout(() => { ask[field] = i.value; fill(); }, 250); }; return make("label", "", name, i); };
    async function fill() {
      const mine = ++turn, who = ask.firm.trim().toLowerCase(), wanted = who && new Set(firms.filter(f => f.t.toLowerCase() === who || (who.length > 2 && f.name.toLowerCase().includes(who))).map(f => f.t === "GOOG" ? "GOOGL" : f.t === "FOX" ? "FOXA" : f.t === "NWS" ? "NWSA" : f.t)), site = ask.site.trim().toLowerCase(), found = [], list = make("ul", "rows"), more = make("div"); let i = 0, shown = 0;
      const [from, to] = [ask.from, ask.to].sort(), span = dates.filter(d => d >= from && d <= to); box.replaceChildren(list, more);
      const next = async () => {
        const want = shown + 40; more.replaceChildren(p("soft", "Loading."));
        while (found.length < want && i < span.length) { const d = span[i++]; days[d] ??= await get(`sentiment/feed/${d}.json`); if (mine !== turn) return;
          for (const a of days[d]) if ((!wanted || wanted.has(a[0])) && (!ask.language || a[4] === ask.language) && (!ask.label || a[6] === ask.label) && (!site || a[3].includes(site)) && a[8] >= +ask.sure) found.push(a); }
        for (const a of found.slice(shown, want)) list.append(make("li", "", article(a.slice(1), a[0]))); shown = Math.min(want, found.length); const rest = found.length > shown || i < span.length;
        sub.textContent = found.length ? `${shown} shown, newest first. A headline about two companies is listed twice.` : "No headline fits these filters."; more.replaceChildren(rest ? tap("more", () => next().catch(bad), "Show more") : "");
      }; const bad = () => { if (mine === turn) more.replaceChildren(p("", "The headlines could not be loaded. Please try again.")); }; await next().catch(bad);
    }
    main.replaceChildren(wrap(make("div", "head", h(1, "Sentiment")), tabs("sentiment-news"), warnings(), p("soft", `The headlines of the last ${dates.length} days that count for a company. Each one opens at its publisher.`),
      dates.length ? make("div", "sen-filter", type("firm", "Company", "Name or ticker"), pick("label", "Tone", [["", "Any"], ...Object.entries(LABEL)]), pick("language", "Language", [["", "Any"], ...languages.map(l => [l, NAMES[l]])]), type("site", "Publisher", "Site"), pick("from", "From", [...dates].reverse().map(d => [d, date(d)])), pick("to", "To", dates.map(d => [d, date(d)])), pick("sure", "Model at least", [[0, "Any"], [.6, "60% sure"], [.8, "80% sure"], [.9, "90% sure"], [.98, "98% sure"]])) : "", sub, box)); if (dates.length) fill(); else sub.textContent = "There are no headlines yet.";
  }

  /* ---- one company ---- */
  async function company(t, fresh) {
    const f = firms.find(x => key(x.t) === t); if (!f) return main.replaceChildren(wrap(back(), p("", "This company is not in the list.")));
    parts[f.part] ??= await get(`sentiment/companies/${f.part}.json`); const c = parts[f.part][f.t]; let prices = null; if (O.private) try { prices = await get("sentiment/prices.json"); } catch { /* the page works without it */ } if (!fresh()) return;
    const line_ = c.line.map((r, i) => ({ day: back_(O.day, c.line.length - 1 - i), score: r[0], error: r[1], texts: r[2], up: r[3], flat: r[4], down: r[5] })), big = make("div", "big"), fact = (v, x) => big.append(make("div", "", make("b", "", figure(v)), make("span", "", x)));
    for (const [v, x] of [[c.move_1, "in 1 day"], [f.m7, "in 7 days"], [f.m30, "in 30 days"], [c.move_90, "in 90 days"]]) fact(v, x);
    const pace = f.window === 28 ? "The last 7 days had too few headlines, so the score covers 28 days." : f.speed == null ? "There is no earlier week with enough headlines to compare." : Math.abs(f.speed) >= 2 ? `The wording got ${f.speed > 0 ? "better" : "worse"} fast this week: ${Math.abs(f.speed).toFixed(1)} times what chance would explain.` : Math.abs(f.speed) >= 1 ? `The wording got a little ${f.speed > 0 ? "better" : "worse"} this week. It could still be chance.` : "The change this week is within chance.";
    const head = make("div", "score sen-score", make("b", tint(f.score), f.score == null ? "–" : num(f.score)), make("div", "", h(2, word(f.score)), p("", f.score == null ? "A score needs at least 5 headlines in 28 days." : `Give or take ${f.error.toFixed(2)}, from ${many(f.used, "headline")} in ${f.window} days (${level[f.level]})`)));
    const left = make("div", "", h(1, f.name), p("meta", `${f.t}, ${f.sector}. Newest headline: ${f.at ? when(f.at) : "none in 90 days"}`), head, f.score == null ? "" : big, f.score == null ? "" : p("sum", pace), c.same_as ? p("soft", `The same company as ${c.same_as}, so the same news.`) : "", p("", tap("sen-link", () => go("c-" + t), "What world events do to it")));
    const chart = make("div", "", h(3, "Score over 100 days"), p("soft small", "Each point covers 7 days, or 28 days when those had too few headlines. The grey band is the likely range."), line(line_.map(x => [x.day, x.score, x.error, many(x.texts, "headline")]), { label: `Sentiment score of ${f.name} over 100 days`, tall: 240 }), h(3, "Headlines a day"), columns(line_.map(x => [x.day, x.up + x.flat + x.down]), `Headlines a day about ${f.name}`),
      hidden("Show as a table", () => table([["Day"], ["Score"], ["Range", "sen-wide"], ["Positive"], ["Neutral"], ["Negative"]], [...line_].reverse().filter(x => x.texts).map(x => [date(x.day), num(x.score), x.error == null ? "–" : "±" + x.error.toFixed(2), String(x.up), String(x.flat), String(x.down)]))));
    const left_out = Object.entries(c.left_out), sums = l => l.map(([n, k]) => `${NAMES[n] || n} ${k}`).join(", ");
    const facts = make("section", "", h(2, "What was read"), p("soft", `In the last ${f.window || 28} days.`), shares(f.labels), rows([c.sites.length ? make("div", "row", make("b", "", "Publishers"), make("span", "v num", ""), make("small", "", "Most: " + sums(c.sites))) : "", c.languages.length ? make("div", "row", make("b", "", "Languages"), make("span", "v num", String(c.languages.length)), make("small", "", sums(c.languages))) : "", c.sure != null ? make("div", "row", make("b", "", "How sure the model says it is"), make("span", "v num", Math.round(100 * c.sure) + "%"), make("small", "", "On average. It is too sure of itself: in our test about two of three were right.")) : "", make("div", "row", make("b", "", "Left out in 7 days"), make("span", "v num", String(left_out.reduce((a, x) => a + x[1], 0))), make("small", "", left_out.length ? left_out.map(([k, n]) => `${WHY[k] || k} ${n}`).join(", ") : "No other headline named it."))].filter(Boolean)));
    const list = make("section", "sen-news", h(2, "Newest headlines"), p("soft", c.articles.length ? "Tone as the model read it. It can be wrong." : "None that is about the company in the last 90 days."), c.articles.length ? short(c.articles.map(a => article(a)), 10) : "");
    main.replaceChildren(wrap(back(), warnings(), make("div", "top", left, chart), prices ? versus(prices, f, line_) : "", make("div", "two", facts, list), how()));
  }
  function versus(all, f, line_) {   // only in the owner's private copy
    const c = all.companies[f.t]; if (!c) return ""; const got = new Map(all.dates.map((d, i) => [d, c.line[i]])), first = line_.findIndex(x => got.has(x.day)), part = line_.slice(first, line_.findIndex(x => x.day === all.until) + 1);
    let last = null; const share = part.map(x => { last = got.get(x.day) ?? last; return [x.day, last, null, got.has(x.day) ? "" : "no trading"]; }), pc = v => (v < 0 ? "−" : "+") + Math.abs(100 * v).toFixed(1) + "%";
    return make("section", "", h(2, "Wording and share price"), p("soft", `Private copy: share prices may not be shown to others. Prices until ${date(all.until)}.`), make("div", "two sen-pair", make("div", "", h(3, "Score"), line(part.map(x => [x.day, x.score, x.error, many(x.texts, "headline")]), { label: "Sentiment score" })), make("div", "", h(3, "Share price, US dollars"), line(share, { label: "Share price", zero: false, text: v => v.toFixed(v < 10 ? 2 : 0), colour: "gain" }))),
      p("sum", `The share moved ${pc(c.change_30)} in 30 days, ${pc(c.against_middle)} against the middle company. ` + (c.apart ? `They went different ways: ${c.apart}. This is an observation, not a signal to trade.` : "Wording and share did not clearly go different ways.")));
  }

  return async (at, fresh) => {
    try { await load(); } catch (e) { if (fresh()) main.replaceChildren(wrap(make("div", "head", h(1, "Sentiment")), make("div", "tools"), p("sen-warn", e.message === "form" ? "This page is older than its data. Please load it again." : "The sentiment data is not here right now. The rest of the page works as usual."))); return; }
    if (!fresh()) return;
    if (at.startsWith("s-")) return company(at.slice(2), fresh).catch(() => { if (fresh()) main.replaceChildren(wrap(back(), p("", "This company could not be loaded. Please try again."))); });
    if (at === "sentiment-companies") companies(); else if (at === "sentiment-news") news(); else overview();
  };
}
