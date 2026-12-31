/* Kaibo Intel. One file, no library. Each view is a function that returns page parts.
   Everything that comes from a data file goes into the page as text, never as markup. */
'use strict';
{
const $ = id => document.getElementById(id);
const main = $('main');

/* ==================== making elements ==================== */

function put(e, props, kids) {
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'style') for (const [n, x] of Object.entries(v)) e.style.setProperty(n, x);
    else if (k === 'value') e.value = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat(3).filter(x => x !== null && x !== undefined && x !== false && x !== ''));
  return e;
}
const h = (tag, props, ...kids) => put(document.createElement(tag), props, kids);
const s = (tag, props, ...kids) => put(document.createElementNS('http://www.w3.org/2000/svg', tag), props, kids);
const p = (...kids) => h('p', null, ...kids);
const soft = (...kids) => h('p', { class: 'soft' }, ...kids);
const list = items => h('ul', null, (items || []).map(x => h('li', null, x)));
const section = (title, ...kids) => h('section', null, h('h2', null, title), ...kids);
/* A closed part. Its content is made when it is opened for the first time. */
const fold = (title, make, open) => {
  const d = h('details', { class: 'fold', open }, h('summary', null, title));
  const fill = () => { if (d.open && d.children.length === 1) d.append(h('div', null, make())); };
  d.addEventListener('toggle', fill);
  fill();
  return d;
};
const empty = (title, text) => h('div', { class: 'empty' }, h('b', null, title), text);
function link(url, ...kids) {
  let ok = false;
  try { ok = /^https?:$/.test(new URL(url).protocol); } catch { /* not a web address */ }
  return ok ? h('a', { href: url, rel: 'noreferrer noopener' }, ...kids) : h('span', null, ...kids);
}
/* rows: [[name, value]] */
const pairs = rows => h('table', null, h('tbody', null, rows.filter(r => r && r[1] !== undefined).map(r => h('tr', null, h('th', { scope: 'row' }, r[0]), h('td', null, r[1])))));
const head = names => h('thead', null, h('tr', null, names.map(t => h('th', { scope: 'col' }, t))));

/* ==================== numbers, dates and words ==================== */

const MINUS = '\u2212';
const known = v => typeof v === 'number' && Number.isFinite(v);
/* v is in millions of dollars */
function usd(v, sign = true) {
  if (!known(v)) return 'Not known';
  const a = Math.abs(v);
  if (!a) return '$0';
  const lead = sign ? (v < 0 ? MINUS : '+') : '';
  if (a < .05) return 'under $0.1m';
  if (a >= 999500) return `${lead}$${(a / 1e6).toFixed(a >= 9.995e6 ? 1 : 2)}tn`;
  if (a >= 999.5) return `${lead}$${(a / 1e3).toFixed(a >= 99950 ? 0 : 1)}bn`;
  return `${lead}$${a.toFixed(a >= 99.95 ? 0 : 1)}m`;
}
function pct(v, sign = true) {
  if (!known(v)) return 'Not known';
  const a = Math.abs(v);
  if (!a) return '0%';
  if (a < .005) return 'under 0.01%';
  return (sign ? (v < 0 ? MINUS : '+') : '') + a.toFixed(a >= 99.95 ? 0 : a >= 9.995 ? 1 : 2) + '%';
}
const share = v => !known(v) ? 'Not known' : v > 0 && v < .01 ? 'under 1%' : `${Math.round(v * 100)}%`;
const plainNumber = v => known(v) ? v.toLocaleString('en-GB', { maximumFractionDigits: Math.abs(v) < 10 ? 2 : Math.abs(v) < 1000 ? 1 : 0 }).replace('-', MINUS) : 'Not known';
const many = (n, one, more) => `${n.toLocaleString('en-GB')} ${n === 1 ? one : more || one + 's'}`;
const cap = t => t ? t[0].toUpperCase() + t.slice(1) : '';
const between = (three, f, sign) => three[0] === three[2] ? 'No range' : `Range ${f(three[0], sign)} to ${f(three[2], sign)}`;

const inBerlin = opts => new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Berlin', ...opts });
const DAY = inBerlin({ day: 'numeric', month: 'short', year: 'numeric' });
const MONTH = inBerlin({ month: 'long', year: 'numeric' });
const CLOCK = inBerlin({ hour: '2-digit', minute: '2-digit' });
const dateOnly = v => /^\d{4}-\d\d-\d\d$/.test(v);
function day(v) {
  if (!v) return 'Date not known';
  if (/^\d{4}$/.test(v)) return v;
  if (/^\d{4}-\d\d$/.test(v)) return MONTH.format(new Date(v + '-15T12:00Z'));
  const d = new Date(dateOnly(v) ? v + 'T12:00Z' : v);
  return isNaN(d) ? String(v) : DAY.format(d);
}
function time(v) {
  if (!v || dateOnly(v)) return day(v);
  const d = new Date(v);
  return isNaN(d) ? String(v) : `${DAY.format(d)}, ${CLOCK.format(d)} Berlin time`;
}
const hoursSince = v => (Date.now() - new Date(v)) / 36e5;
/* "Latest news" in lists: the clock on the day of our last check, else the date. */
function moment(v, from) {
  const d = new Date(v);
  return !v || isNaN(d) || dateOnly(v) ? day(v) : new Date(from) - d < 864e5 ? `${DAY.format(d).replace(/ \d{4}$/, '')}, ${CLOCK.format(d)}` : DAY.format(d);
}

const regions = new Intl.DisplayNames('en', { type: 'region' });
const tongues = new Intl.DisplayNames('en', { type: 'language' });
const naming = (names, code) => { try { return names.of(code) || code; } catch { return code; } };
const country = c => ({ EU: 'European Union', TR: 'Turkey', HK: 'Hong Kong', PS: 'Palestinian Territories' })[c] || naming(regions, c);

const EVIDENCE = {
  fact: ['Company or official document', 'A company or an authority says it itself.'],
  reported: ['Press', 'News media report it. We did not check it ourselves.'],
  inference: ['Our estimate', 'We worked it out from the data.'],
  hypothesis: ['Our idea, not proven', 'It could happen. We have no figure that shows it.'],
  scenario: ['What if', 'It holds only if the case comes true.'],
};
const proof = c => {
  const [word, why] = EVIDENCE[c] || ['Evidence not stated', ''];
  return h('span', { class: `ev ev-${EVIDENCE[c] ? c : 'none'}`, title: why }, word);
};
const LINKS = {
  confirmed_direct: 'The company or a named source states it',
  confirmed_indirect: 'Stated, but through a contractor, partner or dealer',
  industry_level: 'Average of the industry, not checked for the company',
  inferred: 'We joined two stated facts. No document states it',
  unverified: 'Named once and not checked',
};
const CATEGORY = {
  conflict: 'War and conflict', diplomacy: 'Diplomacy', sanctions: 'Sanctions', tariff: 'Import duties',
  export_control: 'Export limits', politics: 'Politics', election: 'Elections', trade_agreement: 'Trade deals',
  resource_disruption: 'Energy and raw materials', infrastructure_attack: 'Attacks on infrastructure',
  shipping: 'Shipping', regulation: 'Rules and regulation', central_bank: 'Central banks',
  economic_policy: 'Economic policy', macro_data: 'Economic data', disaster: 'Disasters', corporate: 'Companies',
  technology: 'Technology',
};
const STATUS = {
  new: 'New', developing: 'Going on', escalating: 'Getting worse', 'de-escalating': 'Calming down',
  reversed: 'Turned around', resolved: 'Over', dormant: 'Quiet for 4 days or more',
};
const CHECKED = {
  official: ['Officially confirmed', 'At least one official document is among the sources.'],
  corroborated: ['Several publishers', 'At least two publishers that do not copy each other report it. There is no official document yet.'],
  single_source: ['One source only', 'Only one publisher reports it. Treat it with care.'],
  disputed: ['Disputed', 'At least one source denies it.'],
};
const STEP = {
  new_event: 'First report', new_development: 'New development', repeat: 'Repeated', new_evidence: 'Another source',
  material_change: 'Clear change', official_confirmation: 'Official confirmation', contradiction: 'A source denies it',
  reversal: 'Turned around',
};
const DIMS = [
  ['Severity', 'How grave it is, by type of event, deaths and strong words.'],
  ['Newness', 'How much of the latest news is really new.'],
  ['Rising tension', 'Share of recent headlines that raise tension.'],
  ['Trust in the reports', 'Official documents and independent publishers raise it.'],
  ['Doubt', 'Single sources, denials and conflicting numbers raise it.'],
  ['Weight for the economy', 'Type of event, goods, sums and size of the countries.'],
];

/* ==================== data ==================== */

const cache = new Map();
/* Every file is loaded once. A failed load can be tried again. */
function load(path) {
  if (!cache.has(path)) {
    cache.set(path, fetch(path).then(r => {
      if (!r.ok) throw Error(`${path}: ${r.status}`);
      return r.json();
    }).catch(e => { cache.delete(path); throw e; }));
  }
  return cache.get(path);
}
/* A name with a slash is one small file inside a larger one. packs.json says which. */
const get = async name => {
  if (!name.includes('/')) return load(`data/${name}.json`);
  const pack = (await load('data/packs.json'))[name];
  if (pack === undefined) throw new Error(`${name} is missing`);
  return (await load(`data/pack-${pack}.json`))[name];
};
let T = null;          // today.json: the lists that every view needs
let N = null;          // names.json: ticker -> name, sector, sales $m, year end, profit flag, industry, file
const names = async () => N || (N = await get('names'));
const has = file => T.files[file]?.status === 'ok';
const slug = t => t.replace(/[^A-Za-z0-9]/g, '-');
const nameOf = t => N?.[t]?.[0] || t;
const stockLink = t => N?.[t] ? h('a', { href: '#stock-' + slug(t) }, `${nameOf(t)} (${t})`) : t;
const eventsNow = () => T.list ||= T.events.map(row => Object.fromEntries(T.event_fields.map((f, i) => [f, row[i]])));

/* What the reader chose. It is kept while the page is open and over a new version of the page. */
let S = { since: 'day', cat: '', land: '', status: '', order: 'latest', list: {}, shown: {}, node: {}, world: 'moving', group: 'energy', ask: null };

/* Hours until we say that a part is old. */
const FRESH = { events: 36, series: 48, relations: 72 };
const isOld = (file, f) => f.status === 'ok' && f.at && hoursSince(f.at) > (FRESH[file] || 24 * 14);
function asOf(file, what) {
  const f = T.files[file];
  if (!f || f.status !== 'ok') return h('p', { class: 'warn' }, `${what}: this part is ${f?.status === 'unreadable' ? 'damaged' : 'missing'} today.`);
  if (!f.at) return p(`${what}: we do not know the time.`);
  const old = isOld(file, f);
  return h('p', old ? { class: 'warn' } : null, `${what} as of ${time(f.at)}.`, old && ` This is ${many(Math.floor(hoursSince(f.at) / 24), 'day')} old.`);
}
const sorry = file => T.files[file]?.status === 'unreadable'
  ? empty('This part cannot be read right now', 'The file is damaged. The next daily run should repair it.')
  : empty('Nothing here yet', 'This part has not been collected yet. Come back after the next daily run.');

/* ==================== shared parts ==================== */

/* The teal head of every page. [address, text] of the way back is optional. */
const hero = (title, up, ...kids) => h('header', { class: 'hero' }, up && h('a', { class: 'back', href: up[0] }, up[1]),
  title instanceof Node ? title : h('h1', { tabindex: -1 }, title), ...kids);
const wrap = (...kids) => h('div', { class: 'wrap' }, ...kids);
const tag = t => h('span', { class: 'tag' }, t);
const legend = items => h('div', { class: 'meta' }, items.map(([k, t]) => h('span', null, h('span', { class: `key ${k}`, 'aria-hidden': 'true' }), t)));
const TODAY = ['#today', 'Today'], EVENTS = ['#impact', 'All events'], STOCKS = ['#stocks', 'All stocks'], WORLD = ['#world', 'World'];
const lost = (title, up, text) => [hero(title, up), wrap(empty('Not found', text))];

/* Long lists: some items at first, more when the end comes near. */
function chunks(items, make, { step = 40, key = '', box = h('ul', { class: 'list' }) } = {}) {
  const id = location.hash + key;
  const button = h('button', { class: 'more', type: 'button', onclick: () => grow(step) });
  let done = 0;
  const grow = n => {
    const next = items.slice(done, done + n);
    box.append(...next.map(make));
    S.shown[id] = done += next.length;
    button.hidden = done >= items.length;
    button.textContent = `Show more (${items.length - done} left)`;
  };
  grow(Math.max(step, S.shown[id] || 0));
  if (step >= 40) {
    const watch = new IntersectionObserver(seen => seen.some(x => x.isIntersecting) && !button.hidden && grow(step), { rootMargin: '600px' });
    watch.observe(button);
  }
  return h('div', null, box, button);
}

function segments(options, value, choose, label) {
  const box = h('div', { class: 'seg', role: 'group', 'aria-label': label });
  box.append(...options.map(([v, text]) => h('button', {
    type: 'button', 'aria-pressed': String(v === value),
    onclick: e => {
      for (const b of box.children) b.setAttribute('aria-pressed', String(b === e.currentTarget));
      choose(v);
    },
  }, text)));
  return box;
}
const tabs = (items, now, label) => h('nav', { class: 'seg', 'aria-label': label },
  items.map(([to, t]) => h('a', { href: '#' + to, 'aria-current': to === now ? 'page' : null }, t)));
const select = (id, label, options, value, choose, cls) => h('label', { class: cls }, label,
  h('select', { id, onchange: e => choose(e.target.value) },
    options.map(([v, text]) => h('option', { value: v, selected: v === value }, text))));
const search = (id, hint, value, type) => h('label', { class: 'wide' }, 'Search',
  h('input', { id, type: 'search', autocomplete: 'off', placeholder: hint, value, oninput: e => type(e.target.value) }));

/* Source: [address, publisher, title, published, official, language] */
const sourceList = items => !items?.length ? soft('No source is stored for this.') : h('ul', { class: 'src' }, items.map(x => h('li', null,
  link(x[0], x[1] || 'Source'),
  h('div', { class: 'meta' }, x[4] ? 'Official or company source' : 'Press or other source', x[3] && h('span', null, day(x[3])), x[5] && x[5] !== 'en' && h('span', null, naming(tongues, x[5]))),
  x[2] && h('div', { lang: x[5], dir: 'auto' }, x[2]))));

const shareBars = items => h('div', { class: 'bars one' }, items.map(([n, v, extra]) => h('div', null,
  h('div', { class: 'line' }, h('span', null, n), h('span', { class: 'num' }, share(v))),
  h('div', { class: 'scale', 'aria-hidden': 'true' }, h('i', { style: { width: Math.max(0, Math.min(1, v || 0)) * 100 + '%' } })),
  extra && h('div', { class: 'soft' }, extra))));

function niceStep(raw) {
  const base = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 2.5, 5, 10].map(x => x * base).find(x => x >= raw * .999);
}
/* Round values from below the lowest to above the highest. */
function axis(lo, hi, count) {
  const step = niceStep((hi - lo || Math.abs(hi) || 1) / count), out = [];
  const first = Math.floor(lo / step), last = Math.max(first + 1, Math.ceil(hi / step));
  for (let i = first; i <= last; i++) out.push(+(i * step).toFixed(6));
  return out;
}

/* A line over time with a reader that follows the finger. points: [[date, value]] */
function lineChart(points, { unit = '', name = '', zero = false, height = 180 } = {}) {
  const data = points.filter(x => known(x[1]));
  if (data.length < 2) return soft('Not enough values for a line.');
  const last = data.at(-1), values = data.map(x => x[1]);
  const svg = s('svg', { role: 'img', height, tabindex: 0, 'aria-label': `${name}, ${day(data[0][0])} to ${day(last[0])}. Latest ${plainNumber(last[1])} ${unit}. Arrow keys read single values.` });
  const tip = h('div', { class: 'tip', hidden: true });
  const ticks = axis(Math.min(...values, ...(zero ? [0] : [])), Math.max(...values, ...(zero ? [0] : [])), 3);
  let geo = null, at = data.length - 1;
  const draw = () => {
    const w = svg.clientWidth;
    if (!w) return;
    const left = 56, right = w - 10, top = 12, bottom = height - 26, lo = ticks[0], hi = ticks.at(-1);
    const x = i => left + (right - left) * i / (data.length - 1), y = v => bottom - (bottom - top) * (v - lo) / (hi - lo);
    svg.setAttribute('viewBox', `0 0 ${w} ${height}`);
    svg.replaceChildren(
      ...ticks.flatMap(v => [s('line', { class: v === 0 && zero ? 'zero' : 'grid', x1: left, x2: right, y1: y(v), y2: y(v) }),
        s('text', { x: left - 8, y: y(v) + 4, 'text-anchor': 'end' }, plainNumber(v))]),
      s('path', { class: 'stroke', d: 'M' + data.map((d, i) => `${x(i).toFixed(1)} ${y(d[1]).toFixed(1)}`).join('L') }),
      s('circle', { class: 'dot', cx: right, cy: y(last[1]), r: 5 }),
      s('text', { x: left, y: height - 6 }, day(data[0][0])),
      s('text', { x: right, y: height - 6, 'text-anchor': 'end' }, day(last[0])),
      s('line', { class: 'zero pointer', y1: top, y2: bottom, visibility: 'hidden' }));
    geo = { x, left, right, w };
  };
  const show = i => {
    at = Math.max(0, Math.min(data.length - 1, i));
    const px = geo.x(at), pointer = svg.querySelector('.pointer');
    put(pointer, { x1: px, x2: px, visibility: 'visible' }, []);
    tip.hidden = false;
    tip.textContent = `${day(data[at][0])}: ${plainNumber(data[at][1])}`;
    tip.style.left = Math.max(80, Math.min(geo.w - 80, px)) + 'px';
  };
  const hide = () => { tip.hidden = true; svg.querySelector('.pointer')?.setAttribute('visibility', 'hidden'); };
  svg.addEventListener('pointermove', e => geo && show(Math.round((e.clientX - svg.getBoundingClientRect().left - geo.left) / (geo.right - geo.left) * (data.length - 1))));
  svg.addEventListener('pointerleave', hide);
  svg.addEventListener('blur', hide);
  svg.addEventListener('keydown', e => {
    if (!geo || !/^Arrow(Left|Right)$/.test(e.key)) return;
    e.preventDefault();
    show(at + (e.key === 'ArrowLeft' ? -1 : 1));
  });
  new ResizeObserver(draw).observe(svg);
  return h('div', { class: 'chart' }, svg, tip);
}

/* The map. spots: { country: count }. pick(country) runs on a tap. */
const getWorld = async () => {
  const world = await load('world.json');
  world.points.EU ||= world.points.BE;
  return world;
};
function worldMap(world, spots, chosen, pick, unit) {
  const top = Math.max(1, ...Object.values(spots));
  const svg = s('svg', { class: 'map', viewBox: `0 20 ${world.width} ${world.height - 20}`, role: 'group', 'aria-label': `World map with ${unit}` });
  const all = Object.entries(spots).filter(([c]) => world.points[c]).sort((a, b) => b[1] - a[1]);
  const draw = () => {
    const w = svg.clientWidth || 390, k = world.width / w, taken = [];
    const size = n => (3.5 + 8 * Math.sqrt(n / top)) * k;
    const name = ([c, n], i) => {
      if (i >= (w > 700 ? 14 : 6) && c !== chosen) return null;
      const [x, y] = world.points[c], r = size(n) + 4 * k, text = `${({ US: 'US', GB: 'UK', EU: 'EU' })[c] || country(c)} ${n}`;
      const wide = text.length * 7.4 * k, left = x + r + wide > world.width, box = [left ? x - r - wide : x + r, y - 9 * k, wide, 18 * k];
      if (taken.some(b => box[0] < b[0] + b[2] && b[0] < box[0] + box[2] && box[1] < b[1] + b[3] && b[1] < box[1] + box[3])) return null;
      taken.push(box);
      return s('text', { x: x + (left ? -r : r), y: y + 4.5 * k, 'text-anchor': left ? 'end' : 'start', 'font-size': 13 * k }, text);
    };
    svg.replaceChildren(
      s('g', { 'aria-hidden': 'true' }, world.shapes.map(([c, d]) => s('path', { d, class: spots[c] ? 'on' : null }))),
      ...all.map(([c, n]) => {
        const [x, y] = world.points[c];
        return s('g', {
          class: chosen && chosen !== c ? 'spot off' : 'spot', role: 'button', tabindex: 0, 'aria-label': `${country(c)}: ${n} ${unit}`, onclick: () => pick(c),
          onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(c); } },
        }, s('title', null, `${country(c)}: ${n} ${unit}`), s('circle', { class: 'reach', cx: x, cy: y, r: 14 * k }), s('circle', { cx: x, cy: y, r: size(n) }));
      }), ...all.map(name).filter(Boolean));
  };
  new ResizeObserver(draw).observe(svg);
  return svg;
}

/* ==================== numbers for every stock ==================== */

/* A row: { t, proof: [word, text], notes: [text], profit, sales, change }
   profit: { usd: [low, middle, high] or null, rev: [..] % of sales, inc: [..] % of profit, split }
   sales (at risk) and change (of sales): { usd, rev } */
const MEASURES = {
  profit: ['Costs and gains', 'Effect on yearly profit'],
  change: ['Change in sales', 'Change in yearly sales'],
  sales: ['Sales at risk', 'Yearly sales that could be lost'],
};
const readRows = e => e.rows.map(r => ({
  t: r[0], proof: e.evidence[r[1]] || ['', ''], notes: r[2].map(i => e.notes[i]).filter(Boolean),
  profit: r[3] ? { usd: r[3][0] || null, rev: r[3][1], inc: r[3][2] || null, split: r[3][3] || null } : null,
  sales: r[4] ? { usd: r[4][0] || null, rev: r[4][1] } : null,
}));
/* The figure of a row, or null if it is below both limits. */
function figure(row, measure) {
  const f = row[measure];
  if (!f) return null;
  const small = (v, limit) => !v || Math.abs(v[1]) < limit;
  return small(f.usd, T.tiny[0]) && small(f.rev, T.tiny[1]) ? null : f;
}
const sideOf = f => (f.usd || f.rev)[1] < 0 ? 'cost' : 'gain';
const colour = (measure, f) => measure === 'sales' ? 'sales' : sideOf(f);
const word = (measure, f) => measure === 'sales' ? 'sales at risk'
  : measure === 'change' ? (sideOf(f) === 'cost' ? 'less sales' : 'more sales') : sideOf(f);

function sums(rows, measure) {
  const zero = () => ({ cost: [0, 0, 0], gain: [0, 0, 0] }), out = { ...zero(), sectors: new Map() };
  for (const row of rows) {
    const v = row[measure]?.usd, middle = v && (v[1] || v[2]);
    if (!middle) continue;
    const side = middle < 0 ? 'cost' : 'gain', sector = N[row.t]?.[1] || 'Sector not known';
    if (!out.sectors.has(sector)) out.sectors.set(sector, zero());
    for (let i = 0; i < 3; i++) {
      out[side][i] += v[i];
      out.sectors.get(sector)[side][i] += v[i];
    }
  }
  return out;
}

function totalsBox(rows) {
  const big = (label, v, kind, sign) => (v[1] || v[2]) && h('div', null,
    h('div', null, h('span', { class: `key ${kind}`, 'aria-hidden': 'true' }), label),
    h('p', { class: 'big num' }, usd(v[1], sign)), soft(`Low ${usd(v[0], sign)}. High ${usd(v[2], sign)}.`));
  const profit = sums(rows, 'profit'), risk = sums(rows, 'sales'), change = sums(rows, 'change');
  const out = [
    big('Costs for S&P 500 companies', profit.cost, 'cost'), big('Gains for S&P 500 companies', profit.gain, 'gain'),
    big('Less sales', change.cost, 'cost'), big('More sales', change.gain, 'gain'),
    big('Sales at risk for S&P 500 companies', risk.gain, 'sales', false)].filter(Boolean);
  return out.length ? h('div', { class: 'figures' }, out)
    : empty('No link found', 'Our data links no S&P 500 company to this. All figures are zero.');
}

function stockTable(f, measure) {
  const sign = measure !== 'sales', cols = [['In dollars', f.usd, usd], ['% of yearly sales', f.rev, pct]];
  if (measure === 'profit' && f.inc) cols.push(['% of operating profit', f.inc, pct]);
  return h('table', null, head([cap(word(measure, f)), ...cols.map(c => c[0])]),
    h('tbody', null, ['Low', 'Middle', 'High'].map((n, i) => h('tr', i === 1 ? { class: 'sum' } : null,
      h('th', { scope: 'row' }, n), cols.map(c => h('td', null, c[1] ? c[2](c[1][i], sign) : 'Not known'))))));
}

function stockDetail(row, ctx) {
  const c = N[row.t] || [row.t, 'Sector not known'], out = [], notes = [];
  out.push(soft(c[1], c[5] && `, ${c[5]}`, '. ', c[2] ? `Yearly sales ${usd(c[2], false)}${c[3] ? `, year to ${c[3]}` : ''}.` : 'We have no accounts for it.'));
  for (const measure of Object.keys(MEASURES)) {
    const f = figure(row, measure);
    if (!f) continue;
    out.push(h('h3', null, MEASURES[measure][1]), stockTable(f, measure));
    if (f.split?.some(Boolean)) {
      const show = f.usd ? usd : pct, [own, passed, gain] = f.split;
      const line = (n, v) => v ? h('tr', null, h('th', { scope: 'row' }, n), h('td', null, show(v))) : null;
      out.push(h('h3', null, 'What the middle figure is made of'), h('table', null, h('tbody', null,
        line(ctx.own || 'Own direct costs', -own), line('Costs passed on by suppliers', -passed), line('Gains', gain),
        h('tr', { class: 'sum' }, h('th', { scope: 'row' }, 'Together'), h('td', null, show((f.usd || f.rev)[1]))))));
    }
    if (measure !== 'profit') continue;
    if (f.inc?.[1] <= -100) notes.push('This cost is larger than its operating profit for the year. It is a figure before the company responds.');
    if (!f.inc && !ctx.live) notes.push(c[4] === 1 ? 'It had an operating loss, so there is no % of operating profit.' : 'We have no usable operating profit for it, so there is no % of it.');
  }
  if (out.length > 1) {
    notes.push(...row.notes);
    if (notes.length) out.push(h('h3', null, 'Notes'), list(notes));
    out.push(h('h3', null, 'How well we know this'), p(proof(ctx.evidence)));
    if (row.proof[0]) out.push(p(h('b', null, row.proof[0] + '. '), row.proof[1]));
  } else if (row.open) out.push(p('We did not work out a figure for this company. It may still be affected.'), list(row.notes));
  else out.push(p('No link found. The figure is zero or very small. This does not mean that the company is safe.'), list(row.notes));
  if (ctx.extra) out.push(ctx.extra(row));
  out.push(p(h('a', { class: 'btn', href: '#stock-' + slug(row.t) }, `All about ${c[0]}`)));
  return out;
}

/* The heart of the app: totals, sectors, and all stocks with search, filter and order.
   ctx: key (where choices are kept), own (name of direct costs), evidence, under, extra, live */
function stockNumbers(rows, ctx) {
  const st = S.list[ctx.key] ||= { q: '', sector: '', show: 'all', sort: 'usd', measure: '' };
  const totals = h('div'), sectors = h('div'), measureBox = h('div'), form = h('div', { class: 'fields' }), stocks = h('div');
  const count = h('p', { class: 'soft', role: 'status' });
  const box = h('div', null, totals, ctx.under, sectors, h('h3', null, 'All stocks'), measureBox, form, count, soft('Tap a stock to see how its figure is made up.'), stocks);
  let data = rows, had = '';

  const measures = () => Object.keys(MEASURES).filter(m => data.some(r => figure(r, m)));
  const measureNow = () => { const m = measures(); return m.includes(st.measure) ? st.measure : m[0] || 'profit'; };
  /* The three values that the chosen order looks at. */
  const sorted = f => f && (st.sort === 'inc' ? f.inc : st.sort === 'rev' || !f.usd ? f.rev : f.usd);

  function drawSectors() {
    const m = measureNow(), parts = v => ['cost', 'gain'].filter(k => v[k][1]);
    const lines = [...sums(data, m).sectors].map(([n, v]) => ({ n, v, big: Math.max(Math.abs(v.cost[1]), v.gain[1]) })).filter(x => x.big).sort((a, b) => b.big - a.big);
    sectors.replaceChildren(...(!lines.length ? [] : [h('h3', null, 'By sector'), soft('Middle figures. Tap a sector to see only its stocks.'),
      h('div', { class: 'bars' }, lines.map(x => h('button', {
        type: 'button', 'aria-pressed': String(st.sector === x.n),
        onclick: () => {
          st.sector = st.sector === x.n ? '' : x.n;
          form.querySelector('.f-sector select').value = st.sector;
          drawSectors(); drawList();
          if (st.sector) count.scrollIntoView({ block: 'center' });
        },
      }, h('span', { class: 'line' }, h('span', null, x.n), h('span', { class: 'num' }, parts(x.v).map(k => usd(x.v[k][1], m !== 'sales')).join(' and '))),
      parts(x.v).map(k => h('i', { class: m === 'sales' ? 'sales' : k, style: { width: Math.abs(x.v[k][1]) / lines[0].big * 100 + '%' } })))))]));
  }

  function drawList() {
    const m = measureNow(), q = st.q.trim().toLowerCase();
    const hit = data.map(r => ({ r, f: figure(r, m), c: N[r.t] || [r.t, ''] })).filter(({ r, f, c }) =>
      (!st.sector || c[1] === st.sector) && (!q || r.t.toLowerCase().startsWith(q) || c[0].toLowerCase().includes(q))
      && (st.show === 'all' || (st.show === 'none' ? !f : f && sideOf(f) === st.show)));
    for (const x of hit) x.size = !x.f ? -2 : sorted(x.f) ? Math.abs(sorted(x.f)[1]) : -1;
    hit.sort((a, b) => st.sort === 'name' ? a.c[0].localeCompare(b.c[0]) : b.size - a.size || (a.r.t < b.r.t ? -1 : 1));
    const open = hit.filter(x => !x.f && x.r.open).length, none = hit.filter(x => !x.f).length - open, top = Math.max(0, ...hit.map(x => x.size));
    count.textContent = `${many(hit.length, 'stock')} of ${data.length}.${none ? ` No link found for ${none} of them.` : ''}${open ? ` Not worked out for ${open}.` : ''}`;
    stocks.replaceChildren(hit.length ? chunks(hit, x => stockRow(x, m, top), { key: ctx.key, box: h('div', { class: 'list' }) })
      : empty('No stock matches', 'Try another name, or choose all sectors.'));
  }

  function stockRow({ r, f, c }, m, top) {
    const sign = m !== 'sales', v = sorted(f);
    const d = h('details', { class: 'row' }, h('summary', null,
      h('span', { class: 'name' }, h('b', null, r.t), ' ', c[0]),
      h('span', { class: 'num right' }, !f ? h('span', { class: 'sub' }, r.open ? 'Not worked out' : 'No link found') : h('b', null, f.usd ? usd(f.usd[1], sign) : 'Dollars not known')),
      f && h('span', { class: 'sub num' }, f.usd ? between(f.usd, usd, sign) : between(f.rev, pct, sign)),
      f && h('span', { class: 'sub num right' }, st.sort === 'inc' ? (f.inc ? `${pct(f.inc[1], sign)} of profit` : 'Profit not known') : f.rev ? `${pct(f.rev[1], sign)} of sales` : 'Sales not known'),
      f && h('span', { class: 'meter', 'aria-hidden': 'true' }, h('i', { class: colour(m, f), style: { width: v && top ? Math.abs(v[1]) / top * 100 + '%' : '0' } }))));
    d.addEventListener('toggle', () => { if (d.open && d.children.length === 1) d.append(h('div', { class: 'in' }, stockDetail(r, ctx))); });
    return d;
  }

  function drawForm() {
    const ms = measures(), m = measureNow(), all = [...new Set(Object.values(N).map(c => c[1]))].sort();
    measureBox.replaceChildren(...(ms.length < 2 ? [] : [
      segments(ms.map(x => [x, MEASURES[x][0]]), m, v => { st.measure = v; st.show = 'all'; drawForm(); drawSectors(); drawList(); }, 'What to show'),
      soft('Never add these to each other. Lost sales are not lost profit.')]));
    const shows = { profit: ['Costs only', 'Gains only'], change: ['Less sales', 'More sales'] }[m];
    form.replaceChildren(
      search(ctx.key + '-q', 'Ticker or name', st.q, v => { st.q = v; drawList(); }),
      select(ctx.key + '-sector', 'Sector', [['', 'All sectors'], ...all.map(x => [x, x])], st.sector, v => { st.sector = v; drawSectors(); drawList(); }, 'f-sector'),
      select(ctx.key + '-show', 'Show', [['all', 'All stocks'], ...(shows ? [['cost', shows[0]], ['gain', shows[1]]] : [['gain', 'Sales at risk']]), ['none', 'No link found']], st.show, v => { st.show = v; drawList(); }),
      select(ctx.key + '-sort', 'Order', [['usd', 'Most dollars first'], ['rev', 'Largest % of sales'], ...(m === 'profit' ? [['inc', 'Largest % of profit']] : []), ['name', 'Name, A to Z']], st.sort, v => { st.sort = v; drawList(); }, 'wide'));
  }

  box.update = fresh => {
    data = fresh;
    totals.replaceChildren(totalsBox(data));
    const now = measures().join();
    if (now !== had || !form.children.length) { had = now; drawForm(); }
    drawSectors();
    drawList();
  };
  box.update(rows);
  return box;
}

/* ==================== 1. today ==================== */

const WINDOWS = { day: ['Since yesterday', 24], week: ['Last 7 days', 168], all: ['All', 1e9] };

const eventLine = e => h('li', null, h('a', { href: '#event-' + e.id },
  h('b', { lang: e.language, dir: 'auto' }, e.title),
  h('div', { class: 'meta' }, h('span', null, CATEGORY[e.category] || cap(e.category)), h('span', null, STATUS[e.status] || cap(e.status)),
    e.countries.length > 0 && h('span', null, e.countries.slice(0, 4).map(country).join(', ')),
    h('span', null, `Latest: ${moment(e.latest, T.files.events.at)}`), proof(e.evidence_class),
    e.language && h('span', null, `Headline in ${naming(tongues, e.language)}`),
    e.impact_id && h('b', null, 'Has numbers per stock'))));
const eventList = (items, step, key) => chunks(items, eventLine, { step, key });

const impactSum = t => {
  const parts = [['cost', 'costs'], ['gain', 'gains'], ['sales', 'sales at risk']].filter(x => t?.[x[0]]?.[1]);
  return h('div', { class: 'meta num' }, !parts.length ? 'No link found to any stock' : parts.map(([k, w]) =>
    h('span', null, h('span', { class: `key ${k}`, 'aria-hidden': 'true' }), h('b', null, usd(t[k][1], k !== 'sales')), ` ${w}`)));
};
const impactItem = e => h('li', null, h('a', { href: '#impact-' + e.id }, h('b', null, e.title), impactSum(e.totals),
  h('div', { class: 'meta' }, e.status, h('span', null, `Since ${e.date}`), e.top.length > 0 && h('span', null, `Most: ${e.top.map(x => x[0]).join(', ')}`))));

async function viewToday() {
  const events = has('events') ? eventsNow() : [], from = T.files.events?.at || T.built_at;
  const within = (v, w = S.since) => w === 'all' || (v && (new Date(from) - new Date(v)) / 36e5 <= WINDOWS[w][1]);
  const isNew = (e, w) => within(e.first_public, w), isChanged = (e, w) => !isNew(e, w) && within(e.changed_at, w);
  const mapBox = h('div', { class: 'map-box' }), listBox = h('div'), kinds = h('div'), fields = h('div', { class: 'fields' }), since = h('div');

  const GROUPS = [
    ['', 'All', e => isNew(e) || isChanged(e)], ['new', 'New', e => S.since === 'all' ? e.status === 'new' : isNew(e)],
    ['changed', 'With news', e => S.since === 'all' ? !!e.changed_at : isChanged(e)],
    ['worse', 'Getting worse', e => e.status === 'escalating' && within(e.latest)],
    ['calmer', 'Calming down', e => ['de-escalating', 'resolved', 'reversed'].includes(e.status) && within(e.latest)],
  ];
  const ORDER = {
    latest: ['Latest news first', e => +new Date(e.latest)], weight: ['Weight for the economy', e => e.dims[5] ?? -1],
    severity: ['Severity', e => e.dims[0] ?? -1], tension: ['Rising tension', e => e.dims[2] ?? -1],
  };
  const QUIET = {
    worse: 'No event is marked as getting worse in this time. That needs clearly tenser headlines than before.',
    calmer: 'No event is marked as calming down in this time.',
  };
  function drawList() {
    const pool = events.filter(e => (!S.cat || e.category === S.cat) && (!S.land || e.countries.includes(S.land)));
    kinds.replaceChildren(segments(GROUPS.map(([k, n, f]) => [k, `${n} ${pool.filter(f).length}`]), S.status, v => { S.status = v; drawList(); }, 'Kind of change'));
    const hit = pool.filter((GROUPS.find(g => g[0] === S.status) || GROUPS[0])[2]), value = ORDER[S.order][1];
    hit.sort((a, b) => value(b) - value(a) || (a.latest < b.latest ? 1 : -1));
    listBox.replaceChildren(hit.length ? eventList(hit, 12, 'ev' + S.status) : empty('No events here', QUIET[S.status] || 'Choose a longer time, another subject or all countries.'));
  }
  async function drawSpots() {
    try {
      const world = await getWorld(), spots = {};
      for (const e of events) if (e.status !== 'dormant' && (!S.cat || e.category === S.cat)) for (const c of e.countries) spots[c] = (spots[c] || 0) + 1;
      mapBox.replaceChildren(worldMap(world, spots, S.land, c => {
        S.land = S.land === c ? '' : c;
        if (S.land) { S.since = 'all'; S.status = ''; }
        redraw();
        if (S.land) $('changes').scrollIntoView();
      }, 'active events'));
    } catch { mapBox.replaceChildren(p('The map did not load. The lists below still work.')); }
  }
  function redraw() {
    const byName = f => (a, b) => f(a).localeCompare(f(b)), subject = c => CATEGORY[c] || cap(c);
    since.replaceChildren(segments(Object.entries(WINDOWS).map(([k, v]) => [k, v[0]]), S.since, v => { S.since = v; drawList(); }, 'Time'));
    fields.replaceChildren(
      select('f-cat', 'Subject', [['', 'All subjects'], ...[...new Set(events.map(e => e.category))].sort(byName(subject)).map(c => [c, subject(c)])], S.cat, v => { S.cat = v; drawList(); drawSpots(); }, 'wide'),
      select('f-land', 'Country', [['', 'All countries'], ...[...new Set(events.flatMap(e => e.countries))].sort(byName(country)).map(c => [c, country(c)])], S.land, v => { S.land = v; drawList(); drawSpots(); }),
      select('f-order', 'Order', Object.entries(ORDER).map(([k, v]) => [k, v[0]]), S.order, v => { S.order = v; drawList(); }));
    drawList();
    drawSpots();
  }
  if (events.length) redraw();

  const fresh = events.filter(e => isNew(e, 'day')).length, moved = events.filter(e => isChanged(e, 'day')).length;
  const soon = T.calendar.filter(c => new Date(c.time_utc || c.date + 'T23:59Z') > Date.now());
  const top = hero(has('events') ? `${many(fresh, 'new event')} and ${moved} with news since yesterday` : 'The news did not arrive', null,
    h('p', { class: 'lead' }, 'See what happens in the world, and what it may cost or bring each S&P 500 company.'), asOf('events', 'News'));
  top.prepend(h('div', { class: 'brand-small' }, document.querySelector('.brand svg').cloneNode(true), 'Kaibo Intel'));
  if (events.length) top.append(mapBox, p('Each spot counts active events that name the country. Tap one to filter. Map: Natural Earth.'));
  return [top, wrap(h('div', { class: 'cols two' },
    h('div', { class: 'side' },
      section('Numbers for each stock', soft('Estimated effect in one year on all S&P 500 companies together. Open one to see every stock. ', proof('inference')),
        T.impacts.length ? h('ul', { class: 'list' }, T.impacts.slice(0, 4).map(impactItem)) : empty('No numbers yet', 'No event has been worked out yet.'),
        p(h('a', { class: 'btn main', href: '#impact' }, `See all ${T.impacts.length + T.scenarios.length} events and cases`))),
      put(section('What changed', events.length ? [since, fields, kinds, listBox] : sorry('events')), { id: 'changes' }, [])),
    h('div', { class: 'side' },
      section('Market and shipping alerts', !has('series') ? sorry('series') : [
        T.alerts.length ? h('ul', { class: 'list' }, T.alerts.map(a => h('li', null, h('a', { href: '#prices-of-' + slug(a.series_id) }, h('b', null, a.text),
          h('div', { class: 'meta' }, proof('fact'), h('span', null, `Data to ${day(a.as_of)}`)))))) : empty('No alerts', 'No price or shipping lane moved in an unusual way.'),
        soft('An alert says that something moved in an unusual way. It does not say why.')]),
      has('series') && section('Prices at a glance', h('ul', { class: 'list' }, T.strip.map(priceLine)), put(asOf('series', 'Prices'), { class: isOld('series', T.files.series) ? 'warn' : 'soft' }, []),
        p(h('a', { class: 'btn', href: '#markets' }, 'All prices, rates and ships'))),
      section('Coming up', !soon.length ? empty('No dates', 'We have no dates for the next months.') : [
        h('ul', { class: 'list' }, soon.slice(0, 6).map(c => h('li', { class: 'pad' }, link(c.url, h('b', null, c.title)),
          h('div', { class: 'meta' }, c.time_utc ? time(c.time_utc) : `${day(c.date)}, hour not known`, h('span', null, c.publisher))))),
        T.calendar_note && soft(T.calendar_note)]))))];
}

/* ==================== prices ==================== */

function changes(x) {
  const steps = x.change_steps === 'months' ? { 1: '1 month', 3: '3 months', 12: '12 months' } : { 1: '1 day', 5: '5 days', 20: '20 days' };
  return Object.entries(x.changes || {}).filter(([k, v]) => steps[k] && known(v)).slice(-2).map(([k, v]) =>
    h('span', { class: 'num' }, `${v > 0 ? '+' : v < 0 ? MINUS : ''}${Math.abs(v).toFixed(x.change_unit === 'points' ? 2 : 1)}${x.change_unit === 'points' ? ' points' : '%'} in ${steps[k]}`));
}
const priceLine = x => h('li', null, h('a', { href: '#prices-of-' + slug(x.series_id) },
  h('div', { class: 'line' }, h('b', null, x.name), h('b', { class: 'num' }, plainNumber(x.latest))),
  h('div', { class: 'meta' }, h('span', null, x.unit), changes(x), h('span', { class: x.stale ? 'warn' : null }, `${x.stale ? 'Old: ' : ''}${day(x.latest_date)}`))));

async function viewPrice(id) {
  const one = has('series') && (await get('series')).series.find(x => slug(x.series_id) === id);
  if (!one) return lost('We do not have this price', ['#markets', 'All prices'], 'It may have been removed.');
  const points = (await get('series/' + one.group))[one.series_id] || [];
  return [hero(one.name, ['#markets', 'All prices'], h('p', { class: 'lead' }, `${plainNumber(one.latest)} ${one.unit}`), h('p', { class: one.stale ? 'warn' : null }, `Latest value: ${day(one.latest_date)}.`, one.stale && ' This is older than it should be.')),
    wrap(lineChart(points, { name: one.name, unit: one.unit, height: 260 }), h('div', { class: 'meta' }, changes(one), proof(one.evidence_class || 'fact')),
      p('This is the past. It is not a forecast.'), one.note && p(one.note), p('Source: ', link(one.url, one.source), '. ', one.licence),
      fold('All values', () => pairs(points.slice().reverse().slice(0, 120).map(x => [day(x[0]), plainNumber(x[1])]))))];
}
async function viewMarkets() {
  const top = hero('Prices, rates and ships', TODAY, asOf('series', 'Prices'), p('Facts from official sources. Not a forecast.'));
  if (!has('series')) return [top, wrap(sorry('series'))];
  const all = (await get('series')).series, box = h('div');
  const GROUPS = { energy: 'Energy', commodity: 'Raw materials', shipping: 'Ships', currency: 'Currencies', rates: 'Interest rates', macro: 'US economy', other: 'Other' };
  const draw = () => box.replaceChildren(h('ul', { class: 'list' }, all.filter(x => x.group === S.group).map(priceLine)));
  draw();
  return [top, wrap(segments(Object.entries(GROUPS).filter(([k]) => all.some(x => x.group === k)), S.group, v => { S.group = v; draw(); }, 'Kind of price'), box)];
}

/* ==================== 2. impact ==================== */

async function viewImpact() {
  const worst = x => x.cases.find(c => c.id === 'escalates') || x.cases.at(-1);
  return [hero('What events cost or bring each stock', null, h('p', { class: 'lead' }, 'Pick an event. See a figure in dollars for all S&P 500 companies.'),
    p('This is not a forecast of share prices, and it is not advice.')),
  wrap(h('div', { class: 'cols even' },
    section('Happened or announced', soft('Middle figures for one year, all companies together. ', proof('inference')),
      T.impacts.length ? h('ul', { class: 'list' }, T.impacts.map(impactItem)) : empty('No numbers yet', 'No event has been worked out yet.')),
    section('What if', soft('Three cases for each question. We do not say how likely they are. ', proof('scenario')),
      T.scenarios.length ? h('ul', { class: 'list' }, T.scenarios.map(x => h('li', null, h('a', { href: '#cases-' + x.id }, h('b', null, x.title),
        worst(x) && [h('div', { class: 'soft' }, `${worst(x).title}:`), impactSum(worst(x).totals)])))) : sorry('scenarios'),
      p(h('a', { class: 'btn', href: '#try' }, 'Try your own question')))))];
}

const HOW = () => [
  h('h3', null, 'The method'), list(['We take the size of the event, such as a new duty and the goods it covers.',
    'US statistics show what each industry buys, and how much of it is imported. That gives a cost per dollar of sales.',
    'We scale this to each company with the yearly figures in its filings.', 'We add the costs that suppliers may pass on.',
    'For limits on sales abroad, we use the company\u2019s own sales figure for the country if it gives one. If not, we use the industry average.']),
  h('h3', null, 'How close the numbers are'), list(['We compared the August 2025 duties with the yearly costs that 30 companies stated. For 22 of them our figure was between half and double theirs.',
    'The largest misses were Howmet and Constellation Brands. Our figure was far too high.',
    ['In later tests we could not show that our cost figures predict company profits. See ', h('a', { href: '#ideas' }, 'the tests of our ideas'), '.']]),
  h('h3', null, 'What the numbers leave out'), list(['They are before companies raise prices, change suppliers or get refunds. The real cost can be much lower.',
    'Low, middle and high are our assumptions. The true figure can lie outside.', 'What industries buy is from 2017. Trade figures are from 2024.',
    'Most figures start from an industry average. Two companies in one industry can differ a lot.',
    'US makers may gain when foreign rivals pay a duty. This gain is not counted.', 'Do not add events together. Some cover the same duties.',
    'Some costs count twice: at a supplier, and at the customer it passes them on to.']),
  h('h3', null, 'Data behind it'), list(['US Bureau of Economic Analysis: what industries buy, 2017.', 'CEPII BACI: trade between countries, 2024.',
    'US Census Bureau: which product belongs to which industry.', 'US Securities and Exchange Commission: company filings.'])];

async function viewImpactEvent(part, id) {
  const brief = T.impacts.find(e => e.id === id);
  if (!brief) return lost('We do not have this event', EVENTS, 'It may have been removed or renamed.');
  await names();
  const top = hero(brief.title, EVENTS, h('div', { class: 'tags' }, tag(brief.status), h('span', null, `First public ${brief.date}`)));
  const body = await { impact: partNumbers, spread: partSpread, whatif: partWhatIf, prices: partPrices }[part](id, top);
  return [top, wrap(tabs([['impact', 'Numbers'], ['spread', 'How it spreads'], ['whatif', 'What if'], ['prices', 'What prices did']].map(([k, t]) => [`${k}-${id}`, t]), `${part}-${id}`, 'Parts of this event'), body)];
}

async function partNumbers(id, top) {
  const e = await get('impacts/' + id), news = eventsNow().filter(x => x.impact_id === id), t = e.totals;
  top.append(h('p', { class: 'lead' }, e.summary));
  const about = [e.meaning, t.cost[2] && 'Costs are before companies raise prices, change suppliers or get refunds.',
    t.sales[2] && 'Lost sales are not lost profit, so do not add them to costs.', e.no_dollars && `${e.no_dollars} companies without accounts are not in the totals.`];
  return [stockNumbers(readRows(e), { key: 'event', own: e.own, evidence: 'inference', under: h('div', null, soft(about.filter(Boolean).join(' ')), h('div', { class: 'tags' }, proof('inference'), h('span', { class: 'soft' }, `Checked ${e.checked}`))) }),
    h('div', { class: 'folds' }, fold('How this is worked out', HOW),
      e.assumptions.length > 0 && fold('Assumptions for this event', () => list(e.assumptions)),
      e.words.length > 0 && fold('Words used', () => list(e.words.map(w => [h('b', null, w[0] + ': '), w[1]]))),
      e.sources.length > 0 && fold(`Sources (${e.sources.length})`, () => h('ul', { class: 'src' }, e.sources.map(x => h('li', null, link(x[0], x[1]), h('div', null, x[2]))))),
      news.length > 0 && fold(`In the news (${news.length})`, () => eventList(news, 12, 'news')))];
}

/* How it spreads: steps from the event to companies. Tap a box to see its connections. */
const LAYERS = [['event', 'The event'], ['country', 'Countries'], ['goods', 'Goods'], ['channel', 'What changes'], ['industry', 'Industries'], ['company', 'Companies'], ['further', 'Further on']];
const EFFECT = {
  direct: 'Direct: the event hits it itself', indirect: 'Indirect: suppliers pass it on',
  downstream: 'Later: it may reach households', speculative: 'Possible side effect',
};
async function partSpread(id) {
  if (!has('channels')) return sorry('channels');
  const data = T.more.includes(id) && (await get('more/' + id)).spread;
  if (!data?.nodes?.length) return empty('Not drawn yet', 'We have no picture of how this event spreads.');
  return spreadPicture(id, data);
}
function spreadPicture(id, data) {
  const byId = new Map(data.nodes.map(n => [n.id, n])), size = x => x.usd_m || 0;
  const layerOf = n => n.kind === 'buyers' ? 'further' : LAYERS.some(l => l[0] === n.kind) ? n.kind : 'channel';
  const layers = LAYERS.map(([k, title]) => ({ k, title, nodes: data.nodes.filter(n => layerOf(n) === k).sort((a, b) => size(b) - size(a)) })).filter(l => l.nodes.length);
  const flow = h('div', { class: 'flow' }), panel = h('div', { class: 'panel' }), buttons = new Map(), wide = matchMedia('(min-width:1100px)');
  const edgesOf = n => data.edges.filter(e => e.from === n || e.to === n).sort((a, b) => size(b) - size(a));
  const amount = v => v ? usd(v, false) : 'No figure';
  const kindOf = e => /gain|orders/.test(e.measure) ? '--gain' : /sales|output/.test(e.measure) ? '--sales' : e.measure === 'not estimated' ? '--edge' : '--cost';
  for (const n of data.nodes) if (n.kind === 'country' && /^[A-Z]{2}$/.test(n.name)) n.name = country(n.name);
  const top = Math.max(1, ...data.edges.map(size));
  let chosen = byId.has(S.node[id]) ? S.node[id] : data.nodes[0].id, whole = false;

  function lines() {
    const frame = flow.getBoundingClientRect();
    if (!frame.width) return;
    const spot = n => { const b = buttons.get(n)?.getBoundingClientRect(); return b && { l: b.left - frame.left, r: b.right - frame.left, t: b.top - frame.top, b: b.bottom - frame.top }; };
    const paths = data.edges.map(e => ({ e, on: e.from === chosen || e.to === chosen, a: spot(e.from), b: spot(e.to) }))
      .filter(x => x.a && x.b && (x.on || wide.matches)).sort((x, y) => x.on - y.on);
    flow.querySelector('svg').replaceChildren(...paths.map(({ e, on, a, b }) => {
      const y1 = (a.t + a.b) / 2, y2 = (b.t + b.b) / 2, x1 = (a.l + a.r) / 2, x2 = (b.l + b.r) / 2, mid = (a.r + b.l) / 2;
      const d = !wide.matches ? `M${x1} ${a.b}C${x1} ${a.b + 30} ${x2} ${b.t - 30} ${x2} ${b.t}`
        : a.l === b.l ? `M${a.r} ${y1}C${a.r + 36} ${y1} ${a.r + 36} ${y2} ${b.r} ${y2}` : `M${a.r} ${y1}C${mid} ${y1} ${mid} ${y2} ${b.l} ${y2}`;
      return s('path', { d, 'stroke-width': on ? 1.5 + 6 * Math.sqrt(size(e) / top) : 1, 'stroke-dasharray': e.evidence_class === 'hypothesis' ? '3 7' : null, style: { stroke: `var(${on ? kindOf(e) : '--hair'})` } });
    }));
  }
  const edgeItem = (e, other) => h('li', { class: 'pad' }, h('div', { class: 'line' },
    h('button', { type: 'button', class: 'btn', onclick: () => { if (!buttons.has(other)) { whole = true; build(); } choose(other); buttons.get(other).scrollIntoView({ block: 'center' }); } }, byId.get(other)?.name || other),
    h('div', { class: 'num' }, h('b', null, amount(e.usd_m)), h('div', { class: 'soft' }, cap(e.measure)))),
  h('div', { class: 'meta' }, proof(e.evidence_class), h('span', null, EFFECT[e.effect] || cap(e.effect)), e.link && h('span', null, LINKS[e.link] || cap(e.link))));
  function choose(n) {
    const from = buttons.get(n)?.getBoundingClientRect().top;
    chosen = S.node[id] = n;
    const edges = edgesOf(n), near = new Set(edges.flatMap(e => [e.from, e.to])), node = byId.get(n);
    for (const [k, b] of buttons) { b.setAttribute('aria-pressed', String(k === n)); b.classList.toggle('near', k !== n && near.has(k)); }
    const part = (title, items, end) => items.length > 0 && h('div', null, h('h3', null, title), chunks(items, e => edgeItem(e, e[end]), { step: 6, key: end + n }));
    panel.replaceChildren(...[h('h3', null, node.name), soft(node.usd_m ? `${amount(node.usd_m)} a year` : 'No figure', node.kind === 'company' && [' ', h('a', { href: '#stock-' + slug(n.split(':')[1]) }, 'Open the company page')]),
      part('Comes from', edges.filter(e => e.to === n), 'from'), part('Goes on to', edges.filter(e => e.from === n), 'to')].filter(Boolean));
    place(from);
  }
  /* On a phone the panel opens under the row of the box. The box stays where the finger is. */
  function place(before) {
    const button = buttons.get(chosen);
    if (wide.matches || !button) flow.after(panel); else button.parentNode.after(panel);
    if (button?.isConnected && known(before)) scrollBy(0, button.getBoundingClientRect().top - before);
    lines();
  }
  function build() {
    const most = whole ? 99 : wide.matches ? 9 : 6;
    buttons.clear();
    flow.replaceChildren(s('svg', { 'aria-hidden': 'true' }), ...layers.map(l => {
      const rest = data.not_shown?.[l.k], hidden = l.nodes.length - most;
      return h('div', { class: 'layer' }, h('h3', null, l.title), l.nodes.slice(0, most).map(n => {
        const b = h('button', { type: 'button', class: 'node' + (l.nodes.length === 1 ? ' whole' : ''), onclick: () => choose(n.id) }, n.name, n.usd_m > 0 && l.k !== 'event' && h('span', { class: 'num' }, amount(n.usd_m)));
        buttons.set(n.id, b);
        return b;
      }), hidden > 0 && h('button', { type: 'button', class: 'btn whole', onclick: () => { whole = true; build(); choose(chosen); } }, `Show ${hidden} more`),
      rest?.count > 0 && h('p', null, `And ${rest.count} smaller ones, ${amount(rest.usd_m)} together.`));
    }));
  }
  const cols = h('div', { class: 'cols spread' }, flow);
  build();
  choose(chosen);
  wide.addEventListener('change', () => { if (flow.isConnected) place(); });
  const ro = new ResizeObserver(lines);
  ro.observe(flow);
  return h('div', null, h('h2', null, 'How it spreads'), p('Follow the money from the event to companies. Tap a box to see what leads to it and what follows.'),
    legend([['cost', 'Cost or duty'], ['gain', 'Gain or orders'], ['sales', 'Sales']]), soft('A dotted line is our idea, not proven.'),
    cols,
    soft('All dollars here are for one year, middle figure. ', proof('inference')),
    list(['The mark next to a line says how well the link itself is known. The dollars are always our estimate.', 'A box counts costs and gains together. The tab Numbers shows them apart for each stock.', 'Do not add the steps of a chain. It is the same money further along.']),
    data.conditions?.length > 0 && section('What could make a link weaker', data.conditions.map(c => fold(c.claim || c.mechanism, () => [p(c.finding), c.check && p(h('b', null, 'What to watch: '), c.check), sourceList(c.sources)]))));
}

/* Three cases with numbers per stock. */
async function partWhatIf(id) {
  const found = T.scenarios.find(x => x.impact_id === id);
  return found ? partCases(found.id) : has('scenarios') ? [empty('No what-if cases for this event', 'We have written cases for some events only.'), p(h('a', { class: 'btn', href: '#try' }, 'Try your own question'))] : sorry('scenarios');
}
async function partCases(id) {
  const about = (await get('scenarios')).scenarios.find(x => x.id === id), cases = about.cases, key = 'case-' + id;
  const files = await Promise.all(cases.map(c => c.file ? get('cases/' + c.file) : null)), rows = files.map(f => f && new Map(readRows(f).map(r => [r.t, r])));
  const kindOf = c => c.kind || cap(c.id), KINDS = ['cost', 'gain', 'sales'], sum = (c, k) => c.totals?.[k]?.[1] || 0;
  const top = Math.max(1, ...cases.flatMap(c => KINDS.map(k => Math.abs(sum(c, k)))));
  const body = h('div', { class: 'gap' });
  let now = Math.min(S.node[key] ?? Math.max(0, cases.findIndex(c => c.id === 'continues')), cases.length - 1);
  const others = row => [h('h3', null, 'All cases for this stock'), pairs(cases.map((c, i) => {
    const r = rows[i]?.get(row.t), parts = Object.keys(MEASURES).map(m => [m, r && figure(r, m)]).filter(x => x[1]);
    return [kindOf(c), parts.length ? parts.map(([m, f]) => h('div', null, f.usd ? usd(f.usd[1], m !== 'sales') : pct(f.rev[1]), ` ${word(m, f)}`)) : 'No link found'];
  }))];
  function draw() {
    const c = cases[now], e = files[now], texts = [['What must happen', c.needs], ['What speaks for it', c.evidence_for], ['What would prove it wrong', c.invalidated_by], ['What we assume', c.assumptions]];
    S.node[key] = now;
    body.replaceChildren(h('h2', null, c.title), h('div', { class: 'tags' }, proof('scenario'), c.horizon && h('span', { class: 'soft' }, `Time frame: ${c.horizon}`)),
      e ? stockNumbers([...rows[now].values()], { key: 'case', own: e.own, evidence: 'scenario', extra: others, under: fold('What this case means', () => h('div', { class: 'cols even tight' }, texts.filter(x => x[1]?.length).map(([t, x]) => h('div', null, h('h3', null, t), list(x))))) })
        : empty('No numbers for this case', 'The file is missing.'));
  }
  const compare = h('div', { class: 'bars one' }, cases.map((c, i) => h('button', {
    type: 'button', 'aria-pressed': String(i === now),
    onclick: ev => { now = i; for (const b of compare.children) b.setAttribute('aria-pressed', String(b === ev.currentTarget)); draw(); },
  }, h('span', { class: 'line' }, h('b', null, kindOf(c)), h('span', { class: 'num' }, KINDS.filter(k => sum(c, k)).map(k => usd(sum(c, k), k !== 'sales')).join(' and ') || 'Nothing changes')),
  KINDS.filter(k => sum(c, k)).map(k => h('i', { class: k, style: { width: Math.abs(sum(c, k)) / top * 100 + '%' } })))));
  draw();
  return h('div', null, p(about.summary), soft('We do not say how likely a case is. Tap a case to see its numbers for every stock.'),
    legend([['cost', 'Costs'], ['gain', 'Gains'], ['sales', 'Sales at risk']]), compare, body,
    h('div', { class: 'folds' }, about.alternative_explanations?.length > 0 && fold('Other explanations', () => list(about.alternative_explanations)),
      about.assumptions?.length > 0 && fold('Assumptions for all cases', () => list(about.assumptions)),
      fold(`Sources (${about.sources.length})`, () => sourceList(about.sources)), fold('How this is worked out', HOW)));
}
async function viewCases(id) {
  const brief = T.scenarios.find(x => x.id === id);
  if (!brief) return lost('We do not have this case', EVENTS, 'It may have been removed or renamed.');
  await names();
  const real = brief.impact_id && T.impacts.find(e => e.id === brief.impact_id);
  return [hero(brief.title, EVENTS, h('div', { class: 'tags' }, tag('What if'), h('span', null, `Checked ${day(brief.as_of)}`)), real && p(h('a', { href: '#impact-' + real.id }, 'See the numbers for the event so far'))), wrap(await partCases(id))];
}

/* What prices did after the event. */
async function partPrices(id) {
  if (!has('reactions')) return sorry('reactions');
  const d = T.more.includes(id) && (await get('more/' + id)).prices;
  if (!d) return empty('Not measured yet', 'We have not looked at prices around this event yet.');
  if (d.status !== 'ok') return empty('Kept closed on purpose', (d.reason || 'These prices are not shown.').replace(' in study/PLAN.md', ''));
  const wins = d.windows.filter(w => w.status === 'ok' && w.group);
  return h('div', null, h('h2', null, 'What prices did'), p(d.reading), h('div', { class: 'tags' }, tag('What prices did, not proof of cause'), proof(d.evidence_class)),
    d.already_moving_before === 'yes' && h('p', { class: 'warn' }, 'These stocks were already moving in the 20 days before.'),
    p(`We took the ${d.stocks_used} companies with the largest estimated effect. We took out what the whole market did. Above zero means: prices moved the way we expected.`),
    windowChart(wins), soft('The line through each dot shows how much is normal for this group. If it crosses zero, the move could be chance.'),
    h('table', null, head(['After', 'As we expected', 'Whole market', 'Trading']), h('tbody', null, wins.map(w => h('tr', null,
      h('th', { scope: 'row' }, many(w.days, 'day')), h('td', null, pct(w.group.percent)), h('td', null, pct(w.market_percent)), h('td', null, known(w.volume_ratio) ? `${w.volume_ratio.toFixed(1)}x` : 'Not known'))))),
    soft('Days are trading days. Trading is how many shares changed hands: 1x is normal.'),
    h('div', { class: 'folds' }, d.stocks?.length > 0 && fold(`The ${d.stocks.length} companies`, () => [soft('Price move in the first 5 days, after taking out the market. This is the past, not a forecast.'),
      h('table', null, head(['Company', 'We expected', '5 days']), h('tbody', null, d.stocks.map(x => h('tr', null, h('th', { scope: 'row' }, stockLink(x.ticker)), h('td', null, cap(x.expected)), h('td', null, pct(x.abnormal_percent?.[5]))))))]),
    d.commodities?.length > 0 && fold('Raw materials in the same weeks', () => h('table', null, head(['Price', 'After 5', 'After 20']), h('tbody', null, d.commodities.map(x => h('tr', null, h('th', { scope: 'row' }, `${x.name}, ${x.steps}`), h('td', null, pct(x.percent?.[5])), h('td', null, pct(x.percent?.[20]))))))),
    d.other_events_within_4_weeks?.length > 0 && fold('Other events in the same weeks', () => list(d.other_events_within_4_weeks.map(x => { const e = T.impacts.find(i => i.id === x); return e ? h('a', { href: '#prices-' + x }, e.title) : x; }))),
    d.limits?.length > 0 && fold('Limits', () => list(d.limits))), soft(`Prices until ${day(d.prices_until)}.`));
}
function windowChart(wins) {
  const height = 240, spread = w => 2 * (w.group.standard_error || 0), ends = [0, ...wins.flatMap(w => [w.group.percent - spread(w), w.group.percent + spread(w)])], ticks = axis(Math.min(...ends), Math.max(...ends), 4);
  const svg = s('svg', { role: 'img', height, 'aria-label': 'Price move of the group after 1 to 60 trading days. The table below has the values.' });
  const draw = () => {
    const w = svg.clientWidth, lo = ticks[0], hi = ticks.at(-1), y = v => 14 + (height - 62) * (hi - v) / (hi - lo), x = i => 56 + (w - 66) * (i + .5) / wins.length;
    if (!w) return;
    svg.setAttribute('viewBox', `0 0 ${w} ${height}`);
    svg.replaceChildren(...ticks.flatMap(v => [s('line', { class: v === 0 ? 'zero' : 'grid', x1: 52, x2: w, y1: y(v), y2: y(v) }), s('text', { x: 44, y: y(v) + 4, 'text-anchor': 'end' }, plainNumber(v) + '%')]),
      ...wins.map((d, i) => s('g', null, s('title', null, `${many(d.days, 'day')}: ${pct(d.group.percent)}. Normal is up to ${spread(d).toFixed(1)} points each way.`),
        s('line', { class: 'whisker', x1: x(i), x2: x(i), y1: y(d.group.percent - spread(d)), y2: y(d.group.percent + spread(d)) }),
        s('circle', { class: 'dot', cx: x(i), cy: y(d.group.percent), r: 6 }), s('text', { x: x(i), y: height - 26, 'text-anchor': 'middle' }, d.days))),
      s('text', { x: 56 + (w - 66) / 2, y: height - 6, 'text-anchor': 'middle' }, 'Trading days after the event'));
  };
  new ResizeObserver(draw).observe(svg);
  return h('div', { class: 'chart' }, svg);
}

/* ==================== world events ==================== */

async function viewEvent(id) {
  const brief = has('events') && eventsNow().find(e => e.id === id);
  if (!brief) return lost('We no longer show this event', TODAY, 'Older events leave the list when nothing new happens.');
  const e = (await get('events/' + brief.file))[id], number = T.impacts.find(x => x.id === brief.impact_id), named = [...(e.actors || []), ...(e.organisations || [])];
  const [verdict, why] = CHECKED[e.verification] || ['Not checked', ''], related = (e.related || []).map(x => eventsNow().find(y => y.id === x)).filter(Boolean);
  return [hero(h('h1', { tabindex: -1, lang: brief.language, dir: 'auto', class: 'news' }, e.title), TODAY,
    h('div', { class: 'tags' }, tag(STATUS[e.status] || cap(e.status)), tag(CATEGORY[e.category] || cap(e.category)), proof(e.evidence_class)),
    brief.language && p(`The headline is in ${naming(tongues, brief.language)}. We found no English one.`), p(`First public ${time(e.first_public)}. Latest news ${time(e.latest_development)}.`)),
  wrap(h('div', { class: 'cols two' }, h('div', { class: 'side' },
    section('What we know', h('p', { dir: 'auto' }, e.summary), e.location && soft(`Place named in the reports: ${e.location}. It can be wrong.`)),
    section('Numbers for each stock', number ? h('ul', { class: 'list' }, impactItem(number)) : [empty('No numbers yet', 'We have not worked out what this event means for companies in dollars.'), p(h('a', { class: 'btn', href: '#try' }, 'Try a similar question'))],
      e.companies?.length > 0 && p('Companies named in the reports: ', e.companies.map((t, i) => [i ? ', ' : '', h('a', { href: '#stock-' + slug(t) }, t)]), '.')),
    section('What happened when', h('ol', { class: 'time' }, (e.history || []).slice().reverse().map(x => h('li', null, h('b', null, STEP[x.kind] || cap(x.kind)), h('div', { class: 'soft' }, time(x.at)), h('div', { dir: 'auto' }, x.title),
      x.sources?.[0] && h('div', { class: 'meta' }, link(x.sources[0][0], x.sources[0][1]))))), e.repeats > 0 && soft(`${many(e.repeats, 'other report')} only repeated this. We do not count them as news.`)),
    section(`Sources (${(e.sources || []).length} shown)`, soft(`${many(e.documents || 0, 'report')} in total, from ${many(e.independent_sources || 0, 'publisher')} that do not copy each other, as far as we can tell.`), sourceList(e.sources))),
  h('div', { class: 'side' },
    section('How sure is it?', p(h('b', null, verdict + '. '), why)),
    section('Separate measures', soft('From 0 to 100. Each one stands alone. We never mix them into one score. They follow our own rules. They are not chances.'),
      DIMS.map(([n, text], i) => h('div', { class: 'dim' }, h('div', { class: 'line' }, h('b', null, n), h('span', { class: 'num' }, known(brief.dims[i]) ? Math.round(brief.dims[i] * 100) : 'Too little to say')),
        known(brief.dims[i]) && h('div', { class: 'scale', 'aria-hidden': 'true' }, h('i', { style: { width: brief.dims[i] * 100 + '%' } })), h('div', { class: 'soft' }, text)))),
    section('Countries', brief.countries.length ? h('div', { class: 'places' }, brief.countries.map(c => h('a', { href: '#country-' + c }, country(c)))) : soft('No country is named.')),
    named.length > 0 && section('People and bodies', soft('Read by machine from the reports. Names can be wrong.'), list(named.slice(0, 16))),
    related.length > 0 && section('Related events', eventList(related, 12, 'related')))))];
}

/* ==================== 3. stocks ==================== */

async function viewStocks() {
  await names();
  const st = S.list.all ||= { q: '', sector: '', sort: 'name' }, box = h('div'), count = h('p', { class: 'soft', role: 'status' });
  const all = Object.entries(N), sectors = [...new Set(all.map(x => x[1][1]))].sort();
  const draw = () => {
    const q = st.q.trim().toLowerCase(), exact = t => t.toLowerCase() === q;
    const hit = all.filter(([t, c]) => (!st.sector || c[1] === st.sector) && (!q || t.toLowerCase().startsWith(q) || c[0].toLowerCase().includes(q) || c[5].toLowerCase().includes(q)))
      .sort((a, b) => st.sort === 'size' ? (b[1][2] || 0) - (a[1][2] || 0) : exact(b[0]) - exact(a[0]) || a[1][0].localeCompare(b[1][0]));
    count.textContent = `${hit.length} of ${all.length} stocks.`;
    box.replaceChildren(!hit.length ? empty('No company matches', 'Try part of the name, or the ticker.') : chunks(hit, ([t, c]) => h('li', null, h('a', { href: '#stock-' + slug(t) },
      h('div', { class: 'line' }, h('span', null, h('b', null, t), ' ', c[0]), h('span', { class: 'num' }, c[2] ? usd(c[2], false) : '')), h('div', { class: 'meta' }, c[1], h('span', null, c[5])))), { key: 'stocks' }));
  };
  draw();
  return [hero('Every S&P 500 company', null, h('p', { class: 'lead' }, 'Look up one company. See every event that touches it, with numbers.'), asOf('companies', 'Company facts')),
    wrap(h('div', { class: 'fields' }, search('s-q', 'Name, ticker or industry', st.q, v => { st.q = v; draw(); }),
      select('s-sector', 'Sector', [['', 'All sectors'], ...sectors.map(x => [x, x])], st.sector, v => { st.sector = v; draw(); }),
      select('s-sort', 'Order', [['name', 'Name, A to Z'], ['size', 'Largest sales first']], st.sort, v => { st.sort = v; draw(); })), count, soft('The dollar figure is yearly sales, from company filings.'), box)];
}

/* One line per event with the low to high range and a dot for the middle figure. */
function rangeLines(items, mode) {
  const value = x => mode === 'usd' ? x.f.usd : x.f.rev, f = mode === 'usd' ? usd : pct, usable = items.filter(value);
  if (!usable.length) return soft('We have no accounts for this company, so choose % of yearly sales.');
  const lo = Math.min(0, ...usable.flatMap(value)), hi = Math.max(0, ...usable.flatMap(value)), at = v => (v - lo) / (hi - lo || 1) * 100;
  return h('ul', { class: 'list' }, usable.sort((a, b) => Math.abs(value(b)[1]) - Math.abs(value(a)[1])).map(x => {
    const v = value(x), a = Math.min(...v), b = Math.max(...v), c = colour(x.m, x.f), sign = x.m !== 'sales';
    return h('li', null, h('a', { href: x.href }, h('div', { class: 'line' }, h('b', null, x.title), h('b', { class: 'num' }, f(v[1], sign))),
      h('div', { class: 'meta num' }, cap(word(x.m, x.f)), h('span', null, between(v, f, sign)), h('span', null, x.status), x.how && h('span', null, x.how)),
      h('div', { class: 'track', 'aria-hidden': 'true' }, h('u', { style: { left: at(0) + '%' } }), h('i', { class: c, style: { left: at(a) + '%', width: at(b) - at(a) + '%' } }), h('s', { class: c, style: { left: `clamp(6px, ${at(v[1])}%, calc(100% - 6px))` } }))));
  }));
}
/* Dollars or percent, then one block for profit and one for sales at risk. */
function rangeBlock(rows, note) {
  const box = h('div'), first = rows.some(x => x.f.usd) ? 'usd' : 'rev', titles = { profit: 'Costs and gains in one year', sales: 'Yearly sales at risk' };
  const draw = mode => box.replaceChildren(...Object.keys(titles).filter(m => rows.some(x => x.m === m)).map(m => h('div', null, h('h3', null, titles[m]), rangeLines(rows.filter(x => x.m === m), mode))));
  draw(first);
  return [segments([['usd', 'In dollars'], ['rev', '% of yearly sales']], first, draw, 'Unit'), note, box];
}

/* Link: [other, kind, strength, confidence, as_of, share, quote, source, named again, checked] */
function linkItem(l, label) {
  const old = l[4] && hoursSince(/^\d{4}$/.test(l[4]) ? l[4] + '-12-31' : l[4]) > 24 * 365 * 1.5;
  return fold(h('span', null, label, l[5] && h('span', { class: 'soft' }, ` ${share(l[5])}`), h('span', { class: 'soft' }, ` ${String(l[4] || '').slice(0, 4)}`)), () => [
    l[6] && h('blockquote', null, l[6]),
    h('div', { class: 'meta' }, proof(l[7]?.[4] ? 'fact' : 'reported'), h('span', null, LINKS[l[2]] || l[2]), h('span', { class: old ? 'warn' : null }, `As of ${day(l[4])}${old ? '. It may have changed' : ''}`),
      l[3] && l[3] !== 'high' && h('span', null, `Confidence: ${l[3]}`), l[8] && h('span', null, `Named again in a filing of ${day(l[8])}`), l[9] && h('span', null, `Second source: ${day(l[9])}`)),
    l[7] && h('div', { class: 'meta' }, link(l[7][0], l[7][1]), h('span', null, l[7][2]))]);
}

async function viewStock(id) {
  await names();
  const t = Object.keys(N).find(x => slug(x) === id);
  if (!t) return lost('We do not know this ticker', STOCKS, 'It may have left the S&P 500.');
  const n = N[t], c = (await get('companies/' + n[6]))[t], a = c.accounts || {}, m = v => known(v) ? usd(v / 1e6, v < 0) : 'Not reported';
  const NONE = 'We found none in the documents we have. That is not proof that there is none.';
  const rowsOf = (group, about) => c[group].flatMap(([event, how, profit, risk]) => {
    const row = { profit: profit && { usd: profit[0] || null, rev: profit[1] }, sales: risk && { usd: risk[0] || null, rev: risk[1] } };
    return ['profit', 'sales'].map(k => ({ m: k, f: figure(row, k), how, ...about(event) })).filter(x => x.f);
  });
  const caseOf = new Map(T.scenarios.flatMap(x => x.cases.map(k => [k.file, { title: k.title, status: x.title, href: '#cases-' + x.id }])));
  const real = rowsOf('impacts', e => { const x = T.impacts.find(i => i.id === e); return { title: x?.title || e, status: x?.status || '', href: '#impact-' + e }; });
  const maybe = rowsOf('cases', e => caseOf.get(e) || { title: e, status: '', href: '#impact' });

  const L = kind => c.links.filter(l => l[1] === kind), OTHER = { supplier: 'customer', contract_manufacturer: 'customer', customer: 'supplier' };
  const namedAs = kind => c.named_by.filter(l => OTHER[l[1]] === kind && !c.links.some(x => x[0] === l[0] && x[1] === kind));
  const who = l => N[l[0]] ? `${nameOf(l[0])} (${l[0]})` : l[0], land = l => country(l[0].slice(8)), goods = l => cap(l[0].replace('commodity:', '').replace(/_/g, ' '));
  const group = (title, rows, label, none = NONE) => (rows.length > 0 || none) && h('div', null, h('h3', null, title), rows.length ? chunks(rows, l => linkItem(l, label(l)), { step: 10, key: title, box: h('div') }) : soft(none));
  const bars = (items, name, at) => [shareBars(items.map(x => [name(x), x.share])), soft(`As of ${day(at)}. `, proof('fact'))];

  const lands = new Set([...L('plant_in'), ...L('sells_in')].map(l => l[0].slice(8)).filter(x => x !== 'US')), names_it = e => e.companies.includes(t);
  const near = eventsNow().filter(e => e.status !== 'dormant' && (names_it(e) || e.countries.some(x => lands.has(x)))).sort((x, y) => names_it(y) - names_it(x) || (y.dims[5] || 0) - (x.dims[5] || 0)).slice(0, 6);
  const energy = Object.entries(c.energy?.share_of_output || {}).filter(x => x[1] >= .00005);

  return [hero(n[0], STOCKS, h('div', { class: 'tags' }, tag(t), h('span', null, `${n[1]}, ${n[5]}`)),
    h('p', { class: 'lead' }, real.length ? `${many(new Set(real.map(x => x.href)).size, 'event')} with a number for this company.` : 'No event has a number for this company.'), c.home && p(`Based in ${c.home}.`)),
  wrap(section('What events mean for it', real.length ? rangeBlock(real, soft('The dot is the middle figure. The bar runs from low to high. Do not add events together, some cover the same duties. ', proof('inference')))
    : empty('No link found', 'Our data links no event to this company. This does not mean that it is safe.')),
  maybe.length > 0 && section('What if', fold(`Numbers in ${many(new Set(maybe.map(x => x.title)).size, 'case')} that have not happened`, () => rangeBlock(maybe, soft('Each holds only if the case comes true. ', proof('scenario'))))),
  h('div', { class: 'cols even', style: { 'margin-top': '40px' } },
    section('What it does', h('h3', null, 'Industries'), c.industries?.length ? [shareBars(c.industries.map(x => [x.name, x.weight])), soft('The weights are our reading of its business. ', proof('inference'))] : soft('Not known.'),
      h('h3', null, 'Parts of the business, by sales'), c.segments?.length ? bars(c.segments, x => x.name, c.segments[0].as_of) : soft('We have no figures for its parts.')),
    section('Where it sells', known(c.us_share) ? bars([{ n: 'United States', share: c.us_share }, { n: 'Other countries together', share: 1 - c.us_share }], x => x.n, c.us_share_as_of) : soft('We do not know how much it sells in the US.'),
      c.us_government && p(known(c.us_government.share) ? `Sales to the US government: ${share(c.us_government.share)}, as of ${day(c.us_government.as_of)}.` : 'It names the US government as a customer.'), group('Countries it names', L('sells_in'), land)),
    section('Where it makes things', group('Countries with plants or makers', L('plant_in'), land), c.assets_in?.length > 0 && [h('h3', null, 'Buildings and machines by country'), bars(c.assets_in, x => country(x.country), c.assets_in[0].as_of)]),
    section('Suppliers and customers', group('Suppliers', L('supplier'), who), group('Makers that work for it', L('contract_manufacturer'), who, ''), group('Customers', L('customer'), who),
      group('Companies that name it as their customer', namedAs('supplier'), who, ''), group('Companies that name it as their supplier', namedAs('customer'), who, '')),
    section('Raw materials', group('Uses', L('uses_commodity'), goods), group('Makes or digs up', L('makes_commodity'), goods, ''),
      energy.length > 0 && [h('h3', null, 'Energy bought per $100 of sales'), pairs(energy.map(([k, v]) => [cap(k), '$' + (v * 100).toFixed(2)])), soft('Average of its industry in 2017, not of the company. ', proof('inference'))]),
    section('Accounts and debt', c.accounts ? [pairs([['Sales', m(a.revenue)], ['Cost of what it sold', m(a.cost_of_sales)], ['Operating profit', m(a.operating_income)], ['Net profit', m(a.net_income)], ['Spent on plant and machines', c.capital_spending && m(c.capital_spending.value)], ['Goods in stock', c.stocks_of_goods && m(c.stocks_of_goods.value)]]),
      soft(`Year to ${day(a.as_of)}. Goods in stock can be newer. `, proof('fact'))] : soft('We have no accounts for it.'),
    h('h3', null, 'Debt'), c.debt ? [pairs([['Total debt', m(c.debt.total_debt)], ['Due within a year', m(c.debt.debt_due_1y)], ['Interest paid in a year', m(c.debt.interest_expense)]]), soft(`As of ${day(c.debt.as_of)}. `, proof('fact'))] : soft('No debt figure reported.'),
    c.floating_rate_debt?.quote && [h('h3', null, 'In its own words, on interest rates'), h('blockquote', null, c.floating_rate_debt.quote), soft(`As of ${day(c.floating_rate_debt.as_of)}. A rule picked this sentence. Nobody checked it.`)])),
  put(section('News around it', near.length ? [soft('These events name the company, or a country where it has plants or sales. That is no proof that they affect it.'), h('ul', { class: 'list' }, near.map(eventLine))] : soft('No active event names it or a country where we know it works.')), { style: { 'margin-top': '40px' } }, []))];
}

/* ==================== 4. try it ==================== */

const PRESETS = [
  ['china-25', 'The US adds 25 points of duty on all goods from China', { duty: [['CN', '*', 25]] }],
  ['cars-eu', 'The US adds 25 points on cars and parts from the EU', { duty: [['EU', 'vehicles', 25]] }],
  ['oil-50', 'Oil gets 50% dearer', { dial: { oil: 50 } }],
  ['copper-30', 'Copper gets 30% dearer. Which stocks feel it most?', { dial: { copper: 30 }, sort: 'rev' }],
  ['defence-20', 'US defence spending rises by 20%', { dial: { defence: 20 } }],
  ['rates-1', 'US interest rates rise by 1 point', { dial: { rates: 1 } }],
  ['china-half', 'Companies lose half of their sales to China', { dial: { china_sales: 50 } }],
];
const tryTabs = now => tabs([['try', 'Your question'], ['ideas', 'Tests of our ideas'], ['record', 'Our record']], now, 'Parts of Try it');
/* Dial: name, lowest, highest, step, unit */
const DIALS = {
  oil: ['Oil price', -50, 100, 5, '%'], steel: ['Steel price', -50, 100, 5, '%'], aluminium: ['Aluminium price', -50, 100, 5, '%'],
  copper: ['Copper price', -50, 100, 5, '%'], rates: ['US interest rates', -3, 3, .25, ' points'], dollar: ['Value of the dollar', -30, 30, 1, '%'],
  defence: ['US defence spending', -30, 50, 5, '%'], china_sales: ['Part of sales to China that is lost', 0, 100, 5, '%'],
};

/* The effect of the question Q on every stock. W: whatif.json, duty: { country: [[$m per goods group]] per stock } */
function answerRows(Q, W, duty, codes) {
  const stepSize = x => Math.abs(parseFloat(x.step.replace(/[^\d.]/g, ''))) || 1, INTO = { profit: 'profit', sales_change: 'change', sales_at_risk: 'sales' };
  const used = W.steps.map((x, k) => ({ x, k, times: (Q.dial[x.id] ?? Q.dial[x.id.replace(/_sales$/, '')] ?? 0) / stepSize(x) })).filter(u => u.times);
  const lacking = Object.keys(N).filter(t => !W.tickers.includes(t)).map(t => ({ t, proof: ['', ''], open: true, notes: ['Its yearly sales are not in the accounts we have.'], profit: null, change: null, sales: null }));
  return W.tickers.map((t, i) => {
    const total = { profit: [0, 0, 0], change: [0, 0, 0], sales: [0, 0, 0] }, notes = [];
    for (const [land, good, points] of Q.duty) for (const c of points ? codes(land) : []) W.goods.forEach(([id], g) => {
      if (good !== '*' && good !== id) return;
      const v = duty[c][i][g] * points / 10;
      [v * W.range[i][0][g], v, v * W.range[i][1][g]].forEach((y, j) => { total.profit[j] += y; });
    });
    for (const { x, k, times } of used) {
      const e = W.effects[i][k];
      if (e === null) notes.push(`We make no estimate for this company: ${x.label.toLowerCase()}.`);
      else if (e && INTO[x.shows]) e.forEach((y, j) => { total[INTO[x.shows]][j] += y * times; });
    }
    const sales = N[t]?.[2], make = v => v.some(Boolean) ? { usd: v, rev: sales ? v.map(y => y / sales * 100) : null } : null;
    return { t, proof: ['', ''], open: notes.length > 0, notes, profit: make(total.profit), change: make(total.change), sales: make(total.sales) };
  }).concat(lacking);
}

async function viewTry(preset) {
  const top = hero('Try your own question', null, h('p', { class: 'lead' }, 'Change something in the world. See what it does to every stock.'), asOf('whatif', 'The table behind it'));
  if (!has('whatif')) return [top, wrap(tryTabs('try'), sorry('whatif'))];
  const [W] = await Promise.all([get('whatif'), names()]), found = PRESETS.find(x => x[0] === preset)?.[2];
  if (found && S.asked !== preset) {
    S.ask = { duty: structuredClone(found.duty || []), dial: { ...found.dial } };
    S.list.try = { q: '', sector: '', show: 'all', sort: found.sort || 'usd', measure: '' };
  }
  S.asked = preset;
  const Q = S.ask ||= { duty: [['CN', '*', 25]], dial: {} };
  const codes = c => c === '*' ? W.partners.map(x => x[0]) : W.groups?.[c] || [c];
  const result = h('div'), answer = h('div', { class: 'answer', role: 'status' }), duties = h('div'), dials = h('div'), under = h('div');
  let table = null, ticket = 0, waiting = 0;

  async function compute() {
    const mine = ++ticket, wanted = [...new Set(Q.duty.filter(d => d[2]).flatMap(d => codes(d[0])))];
    const duty = Object.fromEntries(await Promise.all(wanted.map(async c => [c, await get('whatif/' + c.replace('_', '-'))])));
    if (mine !== ticket) return;
    const rows = answerRows(Q, W, duty, codes), profit = sums(rows, 'profit'), risk = sums(rows, 'sales'), none = rows.filter(r => r.open).length;
    const bits = [['cost', profit.cost[1], 'costs'], ['gain', profit.gain[1], 'gains'], ['sales', risk.gain[1], 'sales at risk']].filter(x => x[1]);
    answer.replaceChildren(...(bits.length ? bits.map(([k, v, w]) => h('span', { class: 'num' }, h('span', { class: 'key ' + k }), `${usd(v, k !== 'sales')} ${w}`)) : [h('span', { class: 'soft' }, 'Nothing is changed yet. Pick a question or move a slider.')]));
    under.replaceChildren(h('div', { class: 'tags' }, proof('scenario'), proof('inference')), soft('One full year, before companies raise prices or change suppliers.', none > 0 && ` We could not work out all of it for ${none} companies. Their rows say why.`));
    if (!bits.length) { result.replaceChildren(empty('No change, no numbers', 'Add a duty or move a slider.')); table = null; }
    else if (table) table.update(rows);
    else { table = stockNumbers(rows, { key: 'try', evidence: 'scenario', live: true, under }); result.replaceChildren(h('h2', null, 'What it does to every stock'), table); }
  }
  const run = () => compute().catch(() => { table = null; result.replaceChildren(empty('The numbers did not load', 'Check your connection and move the slider again.')); });
  const later = () => { clearTimeout(waiting); waiting = setTimeout(run, 60); };

  function slider(id, label, min, max, step, unit, value, set) {
    const say = v => min < 0 ? `${v > 0 ? '+' : v < 0 ? MINUS : ''}${Math.abs(v)}${unit}` : v + unit, out = h('span', { class: 'num' }, say(value));
    return h('div', { class: 'dial' }, h('label', { for: id, class: 'line' }, h('span', null, label), out), h('input', {
      id, type: 'range', min, max, step, value: String(value), 'aria-valuetext': say(value),
      oninput: e => { const v = +e.target.value; out.textContent = say(v); e.target.setAttribute('aria-valuetext', say(v)); set(v); later(); },
    }));
  }
  const real = W.partners.filter(x => x[0].length === 2), rest = W.partners.filter(x => x[0].length !== 2);
  const lands = [['*', 'All countries'], ...(W.groups?.EU ? [['EU', 'European Union, all']] : []), ...real, ...rest];
  function draw() {
    duties.replaceChildren(...Q.duty.map((d, i) => h('div', { class: 'duty' }, h('div', { class: 'fields' },
      select(`d-land-${i}`, 'From', lands, d[0], v => { d[0] = v; later(); }), select(`d-good-${i}`, 'Goods', [['*', 'All goods'], ...W.goods], d[1], v => { d[1] = v; later(); })),
    slider(`d-rate-${i}`, 'Extra duty', -25, 100, 5, ' points', d[2], v => { d[2] = v; }),
    h('button', { type: 'button', class: 'btn', onclick: () => { Q.duty.splice(i, 1); draw(); later(); } }, 'Remove this duty'))),
    ...(Q.duty.length < 5 ? [p(h('button', { type: 'button', class: 'btn', onclick: () => { Q.duty.push(['MX', '*', 10]); draw(); later(); } }, Q.duty.length ? 'Add another duty' : 'Add a duty'))] : []));
    const own = W.steps.filter(x => !(x.id.endsWith('_sales') && W.steps.some(y => y.id === x.id.slice(0, -6))));
    dials.replaceChildren(...own.map(x => { const [label, ...rest] = DIALS[x.id] || [x.label, -50, 100, 5, '%']; return slider('q-' + x.id, label, ...rest, Q.dial[x.id] || 0, v => { Q.dial[x.id] = v; }); }));
  }
  draw();
  await run();
  const old = T.impacts.find(e => /2022/.test(e.id) && T.more.includes(e.id));
  return [top, wrap(tryTabs('try'),
    section('Start with a question', h('div', { class: 'chips' }, PRESETS.map(x => h('a', { class: 'btn', href: '#try-' + x[0], 'aria-current': x[0] === preset ? 'true' : null }, x[1]))),
      fold('More questions with ready answers', () => h('ul', { class: 'list' }, [...T.scenarios.map(x => ['#cases-' + x.id, x.title]), old && ['#prices-' + old.id, `What did prices do after a past event? ${old.title}`], ['#country-TW', 'Which companies have plants or sales in Taiwan?']].filter(Boolean).map(([a, t]) => h('li', null, h('a', { href: a }, t)))))),
    answer, h('div', { class: 'cols lab' }, h('div', null, h('h2', null, 'New US import duties'), soft('A duty is a tax on goods that enter the US.'), duties, h('h2', { class: 'gap' }, 'Prices, money and orders'), dials,
      p(h('button', { type: 'button', class: 'btn', onclick: () => { Q.duty = []; Q.dial = {}; draw(); later(); } }, 'Set all to zero'))),
    h('div', null, result, h('div', { class: 'folds' }, fold('Read this before you use the numbers', () => [list(['Large steps are less reliable. At high duties, buyers switch to other countries.', 'For steel makers and others that a duty protects, the table shows too much cost.', 'A step can also go down: a duty that ends, or an oil price that falls.', 'Low and high come from our assumptions. They are not a margin of error.', 'Steel and aluminium together give slightly too much, because each counts what suppliers pass on.']), HOW()])))))];
}

const VERDICT = { 'tested-supported': 'Held up', 'tested-rejected': 'Failed', inconclusive: 'Not shown', proposed: 'Not tested yet' };
async function viewIdeas() {
  const top = hero('Tests of our ideas', null, h('p', { class: 'lead' }, 'We write down what we expect, then test it. Failed ideas stay here.'), asOf('hypotheses', 'Results'));
  if (!has('hypotheses')) return [top, wrap(tryTabs('ideas'), sorry('hypotheses'))];
  const all = (await get('research')).hypotheses, order = Object.keys(VERDICT), count = k => all.filter(x => x.status === k).length;
  const TEST = { p: 'How often chance alone gives this', p_corrected: 'The same, corrected for many tests' };
  const part = (title, items) => items?.length > 0 && [h('h3', null, title), list(items)];
  const detail = x => [h('h3', null, 'What we expected'), p(x.claim), h('h3', null, 'What came out'), p(x.verdict),
    x.result?.sample && p(h('b', null, 'Looked at: '), x.result.sample), x.companies && p(h('b', null, 'Companies: '), x.companies), x.would_reject && p(h('b', null, 'What would prove us wrong: '), x.would_reject.replace(/ \(study\/[^)]*\)/, '')),
    part('Weak points', x.caveats), part('Cases used', x.examples), part('What we compared with', x.controls),
    x.result && known(x.result.effect) && [h('h3', null, 'Figures of the test'), pairs([[`Effect${x.result.unit ? `, ${x.result.unit}` : ''}`, plainNumber(x.result.effect)], ...Object.entries(TEST).filter(([k]) => known(x.result[k])).map(([k, t]) => [t, x.result[k] < .001 ? 'under 0.1%' : (x.result[k] * 100).toFixed(1) + '%'])])],
    h('h3', null, 'Sources'), sourceList(x.sources)];
  return [top, wrap(tryTabs('ideas'), p(h('b', null, `${count('tested-supported')} held up, ${count('tested-rejected')} failed, ${count('inconclusive')} could not be shown, ${count('proposed')} not tested yet.`)), p('"Not shown" means that the test could not tell our idea from chance.'),
    h('div', { class: 'list' }, all.slice().sort((a, b) => order.indexOf(a.status) - order.indexOf(b.status)).map(x => fold(h('span', null, x.question, h('span', { class: 'meta' }, tag(VERDICT[x.status] || cap(x.status)), x.about && h('span', null, `About: ${x.about}`))), () => detail(x)))))];
}

async function viewRecord() {
  const top = hero('Our record', null, h('p', { class: 'lead' }, 'We save every number with its date, before we know how it turns out.'), asOf('forecasts', 'Record'));
  if (!has('forecasts')) return [top, wrap(tryTabs('record'), sorry('forecasts'))];
  const f = (await get('research')).forecasts, c = f.calibration || {}, said = f.statements || [];
  const net = v => !v ? 'Only sales at risk' : `${usd(-v / 1e6)} net ${v > 0 ? 'cost' : 'gain'}`;
  const saved = x => {
    const v = x.versions?.at(-1) || {}, inside = [h('div', { class: 'line' }, h('b', null, x.title), h('b', { class: 'num' }, net(v.net_cost_central_usd))),
      h('div', { class: 'meta' }, `Saved ${time(v.said_at)}`, h('span', null, `${v.stocks_with_a_number ?? 0} stocks with a number`), h('span', null, `Results so far: ${x.outcomes || 0}`))];
    return T.impacts.some(e => e.id === x.event_id) ? h('li', null, h('a', { href: '#impact-' + x.event_id }, inside)) : h('li', { class: 'pad' }, inside);
  };
  const outcome = o => h('li', { class: 'pad' }, h('b', null, [o.ticker, o.period].filter(Boolean).join(', ') || 'Outcome'), h('div', { class: 'meta' },
    Object.entries(o).filter(([k, v]) => ['string', 'number', 'boolean'].includes(typeof v) && !/hash|sha|url|ticker|period|seq/.test(k)).slice(0, 8).map(([k, v]) => h('span', null, `${cap(k.replace(/_/g, ' '))}: ${v}`))));
  return [top, wrap(tryTabs('record'), h('div', { class: 'figures' },
    h('div', null, 'Checked against what companies said', h('p', { class: 'big num' }, String(c.checked ?? 0)), soft(c.checked ? `${c.inside_range} were inside our range.` : f.message || 'Nothing has come due yet.')),
    h('div', null, 'Events with saved numbers', h('p', { class: 'big num' }, String(said.length)), f.ledger && soft(f.ledger.chain_ok ? 'No entry was changed later.' : 'Warning: an entry was changed later.'))),
  !c.enough_to_judge && p('We need at least 20 checked numbers before we can say how good our range is.'), f.due?.waiting_for && p(h('b', null, 'What we wait for: '), f.due.waiting_for), f.reading && p(f.reading),
  f.outcomes?.length > 0 && section('How it turned out', h('ul', { class: 'list' }, f.outcomes.map(outcome))),
  section('What we said', soft('Net means gains minus costs for all companies together, middle figure. ', proof('inference')), said.length ? h('ul', { class: 'list' }, said.map(saved)) : empty('Nothing saved yet', 'The first numbers are saved in the next daily run.')))];
}

/* ==================== 5. world ==================== */

const TREND = { worsening: 'Getting worse', improving: 'Getting better', stable: 'No clear change' };
const LEVEL = { tense: 'News is tense', mixed: 'News is mixed', cooperative: 'News is mostly about talks and deals' };
const MAP_NOTE = 'Map: Natural Earth.';
const pairItem = x => h('li', null, h('a', { href: '#pair-' + x.id }, h('b', null, x.name),
  h('div', { class: 'meta' }, h('span', null, TREND[x.status] || 'Too few reports to say'), LEVEL[x.level] && h('span', null, LEVEL[x.level]), x.confidence && h('span', null, `Confidence: ${x.confidence}`), proof('reported')),
  x.reading?.text && h('div', null, x.reading.fits === false && h('b', null, 'Do not rely on it. '), x.reading.text)));

async function viewWorld() {
  const top = hero('How countries get along', null, h('p', { class: 'lead' }, 'What the news says about pairs of countries, and who depends on whom.'), asOf('relations', 'Relations'));
  if (!has('relations')) return [top, wrap(sorry('relations'))];
  const W = await get('world'), box = h('div'), mapBox = h('div', { class: 'map-box' }), st = S.list.pairs ||= { q: '' };
  const KIND = { moving: ['Changing', x => x.status && x.status !== 'stable'], tense: ['Tense', x => x.level === 'tense'], friendly: ['Talks and deals', x => x.level === 'cooperative'], all: ['All', () => true] };
  const draw = () => {
    const q = st.q.trim().toLowerCase(), hit = W.pairs.filter(x => q ? x.name.toLowerCase().includes(q) : KIND[S.world][1](x)).sort((a, b) => (b.confidence === 'medium') - (a.confidence === 'medium') || (b.stories_last_month || 0) - (a.stories_last_month || 0));
    box.replaceChildren(hit.length ? chunks(hit, pairItem, { step: 15, key: 'pairs' + S.world }) : empty('No pair matches', `We follow ${W.pairs.length} pairs. Try another country.`));
  };
  draw();
  const spots = {};
  for (const x of W.pairs) if (x.level === 'tense') for (const c of [x.a, x.b]) spots[c] = (spots[c] || 0) + 1;
  getWorld().then(world => mapBox.replaceChildren(worldMap(world, spots, '', c => { clicked = true; location.hash = 'country-' + c; }, 'tense pairs'))).catch(() => {});
  top.append(mapBox, p('Each spot counts the tense pairs of a country. Tap one to open its page. ', MAP_NOTE));
  return [top, wrap(h('div', { class: 'cols even' }, section('Pairs of countries', soft('A machine reads the news for this. It confuses things at times. Read the note under each pair first.'),
    h('div', { class: 'fields' }, search('p-q', 'Country', st.q, v => { st.q = v; draw(); })), segments(Object.entries(KIND).map(([k, v]) => [k, `${v[0]} ${W.pairs.filter(v[1]).length}`]), S.world, v => { S.world = v; draw(); }, 'Which pairs'), box,
    fold('How the status is worked out', () => [p(W.rule), W.gdelt?.balance && p(W.gdelt.balance), W.readings?.note && p(W.readings.note), p('In our test it found 22 of 34 known breaks between countries, and none of 3 improvements. It mostly misses import duties.')])),
  section('Countries', soft('Trade with the US, raw materials, sanctions and companies.'), h('div', { class: 'places' }, W.countries.slice().sort((a, b) => a[1].localeCompare(b[1])).map(c => h('a', { href: '#country-' + c[0] }, c[1]))))))];
}

async function viewPair(id) {
  const W = has('relations') && await get('world'), brief = W && W.pairs.find(x => x.id === id);
  if (!brief) return lost('We do not follow this pair', WORLD, 'Pick another pair from the list.');
  const x = (await get('pairs/' + brief.f))[id], t = x.trade, A = country(x.a), B = country(x.b), r = x.reading;
  return [hero(x.name, WORLD, h('div', { class: 'tags' }, tag(TREND[x.status] || 'Too few reports to say'), LEVEL[x.level] && tag(LEVEL[x.level]), proof('reported')), asOf('relations', 'Relations')),
    wrap(h('div', { class: 'cols two' }, h('div', { class: 'side' },
      section('What is behind it', r?.text ? [p(r.text), r.fits === false ? h('p', { class: 'warn' }, 'The stories do not support the status. Do not rely on it.') : soft(`We read some of the stories on ${day(W.readings?.read_at)}.`)] : p(x.status === 'stable' ? 'The tone of the news has not clearly changed in three months. A pair can also be stable in a war.' : 'Nobody has read the stories behind this yet.'),
        p(h('b', null, 'Confidence: '), x.confidence || 'not given, because nothing clearly changed', '.')),
      section('Tone of the news, month by month', lineChart((x.series?.balance || []).map((v, i) => [W.months[i], v]), { name: 'Tone of the news', zero: true, height: 220 }), soft('1 is all friendly, minus 1 is all conflict. It shows what is reported, not what is true.')),
      section('What is known', x.known?.length ? h('ol', { class: 'time' }, x.known.map(k => h('li', null, h('b', null, day(k.since)), h('div', null, k.text), h('div', { class: 'meta' }, proof(k.evidence_class), k.sources?.[0] && link(k.sources[0][0], k.sources[0][1]))))) : soft('We have no treaty, sanction or dispute on file. The list is kept by hand and is not complete.'))),
    h('div', { class: 'side' }, section('Trade in goods', t ? [pairs([[`${A} sells to ${B}`, usd(t.a_to_b_usd_m, false)], [`${B} sells to ${A}`, usd(t.b_to_a_usd_m, false)]]), shareBars([[`Part of all exports of ${A}`, t.a_exports_share], [`Part of all exports of ${B}`, t.b_exports_share]]), soft(`${t.year}, CEPII BACI, made from official customs figures. `, proof('fact'))] : soft('No trade figure.')),
      section('Open a country', h('div', { class: 'places' }, [x.a, x.b].map(c => h('a', { href: '#country-' + c }, country(c))))), x.shared_blocs?.length > 0 && section('Members of the same group', p(x.shared_blocs.join(', '))), section('Sources', sourceList(x.sources)))))];
}

async function viewCountry(code) {
  const [W] = await Promise.all([has('relations') ? get('world') : { countries: [], pairs: [] }, names()]), line = W.countries.find(c => c[0] === code);
  const news = eventsNow().filter(e => e.countries.includes(code)).sort((a, b) => a.latest < b.latest ? 1 : -1), top = hero(line?.[1] || country(code), WORLD, asOf('relations', 'Country facts'));
  const newsPart = section('In the news', news.length ? eventList(news, 6, 'news') : soft('No event on our list names it.'));
  if (!line) return [top, wrap(has('relations') ? empty('No facts about this country yet', `We follow ${W.countries.length} countries. This one is not among them.`) : sorry('relations'), put(newsPart, { class: 'gap' }, []))];
  const c = (await get('countries/' + line[2]))[code], u = c.us_trade, z = c.sanctions, related = W.pairs.filter(x => x.a === code || x.b === code);
  const goods = (title, d) => d?.top?.length > 0 && fold(title, () => shareBars(d.top.map(g => [g.good, g.share_of_us_total_of_this_good, `${usd(g.usd_m, false)}. The bar shows its part of all US trade in this good.`])));
  const firms = (kind, title, note) => {
    const rows = (c.companies?.[kind] || []).slice().sort((a, b) => (b[1] || 0) - (a[1] || 0));
    return h('div', null, h('h3', null, `${title} (${rows.length})`), !rows.length ? soft('None that we know of.') : chunks(rows, r => h('li', null, h('a', { href: '#stock-' + slug(r[0]) }, h('div', { class: 'line' }, h('b', null, nameOf(r[0])), h('span', { class: 'num' }, r[1] ? `${share(r[1])} of its ${note}` : '')), h('div', { class: 'meta' }, `As of ${day(r[2])}`))), { step: 8, key: kind }));
  };
  return [top, wrap(h('div', { class: 'cols even' },
    section('Trade with the US', code === 'US' ? soft('This is the US itself. Open another country to see its trade with the US.') : u ? [pairs([['The US buys from it', usd(u.imports?.usd_m, false)], ['The US sells to it', usd(u.exports?.usd_m, false)]]),
      shareBars([['Part of all US imports', u.imports?.share_of_us_total], ['Part of all US exports', u.exports?.share_of_us_total], ...(known(c.exports_to_us_share) ? [['Part of its own exports that go to the US', c.exports_to_us_share]] : [])]), goods('What the US buys most', u.imports), goods('What the US sells most', u.exports), soft(`Goods only, ${u.year}. CEPII BACI, made from official customs figures. `, proof('fact'))] : soft('No figure.')),
    section('Raw materials', c.resources?.length ? [soft('Its part of what the world makes, or exports for LNG.'), chunks(c.resources.slice().sort((a, b) => b.share - a.share), r => shareBars([[cap(r.resource) + (r.rank ? `, number ${r.rank} in the world` : ''), r.share, known(r.share_latest) && `${share(r.share_latest)} in ${day(r.latest_month)}`]]), { step: 8, key: 'res', box: h('div') }),
      soft(`${c.resources[0].year}. US Geological Survey and US Energy Information Administration. `, proof('fact'))] : soft('No large share of a raw material on our list.')),
    code !== 'US' && section('S&P 500 companies there', soft('Named in company documents. Many are from 2023. ', proof('fact')), firms('plant_in', 'Plants or makers', 'assets'), firms('sells_in', 'Sales', 'sales')),
    section('Its relations', related.length ? chunks(related, pairItem, { step: 6, key: 'cp' }) : soft('We follow no pair with it.')),
    section('Sanctions', z ? [pairs([['Names on US sanctions lists', plainNumber(z.ofac_names)], ['Names on the US export limit list', plainNumber(z.entity_list_names)], ['Added in 12 months', plainNumber(z.ofac_added_12m)], ['Removed in 12 months', plainNumber(z.ofac_removed_12m)]]), soft(W.sanctions_window && `12 months to ${day(W.sanctions_window.to)}. ${W.sanctions_window.note || ''} `, proof('fact'))] : soft('No figure.')),
    section('Who leads and where it belongs', c.leaders?.length ? list(c.leaders.map(l => [`${l.role}: ${l.name}. `, proof(l.evidence_class)])) : soft('No leader on file.'),
      c.blocs?.length > 0 && [h('h3', null, 'Groups'), list(c.blocs.map(b => `${b.name}${!b.since ? '' : /^\d/.test(b.since) ? `, since ${day(b.since)}` : `, ${b.since}`}`))], c.actors?.length > 0 && fold(`People and bodies to know (${c.actors.length})`, () => list(c.actors.map(a => [h('b', null, a.name), a.role && `: ${a.role} `, proof(a.evidence_class)])))),
    newsPart, section('Sources', sourceList(c.sources))))];
}

/* ==================== 6. data ==================== */

const FILES = {
  events: 'World news', series: 'Prices, rates and ships', relations: 'Country relations', companies: 'Company facts', links: 'Suppliers, plants and materials', channels: 'How events spread',
  scenarios: 'What-if cases', whatif: 'Table behind Try it', reactions: 'What prices did', hypotheses: 'Tests of our ideas', forecasts: 'Our record', health: 'Check of all sources',
};
const MARKETS = { eia: 'US Energy Information Administration', ecb: 'European Central Bank', fed: 'US Federal Reserve', worldbank: 'World Bank', portwatch: 'IMF PortWatch', bls: 'US Bureau of Labor Statistics' };
const WORKS = {
  ok: 'Works', quiet: 'Works, nothing new', running: 'Running', stale: 'Late', failing: 'Last try failed', never_run: 'Never run', missing: 'Missing', unreadable: 'Damaged', invalid: 'Wrong form',
  partial: 'Partly done', failed: 'Failed', 'timed out': 'Took too long', blocked: 'Could not start', 'not due': 'Not due yet', 'not installed': 'Not built yet',
};
const FIELDS = { us_share: 'Sales in the US', segments: 'Parts of the business', assets_in: 'Assets by country', plants_in: 'Plants', commodities_used: 'Raw materials', sales_in: 'Sales by country' };
const CREDITS = [
  ['https://www.gdeltproject.org', 'The GDELT Project', 'News headlines and reports about countries. Each headline belongs to its publisher.'],
  ['https://www.cepii.fr/CEPII/en/bdd_modele/bdd_modele_item.asp?id=37', 'CEPII, BACI', 'Trade between countries. Etalab Open Licence 2.0.'],
  ['https://www.bea.gov', 'US Bureau of Economic Analysis', 'What industries buy, and dates of releases. US government work.'],
  ['https://www.census.gov', 'US Census Bureau', 'Which product belongs to which industry. US government work.'],
  ['https://www.sec.gov/edgar', 'US Securities and Exchange Commission', 'Company filings. Part of the texts comes from archives on Zenodo (CC BY 4.0 and MIT).'],
  ['https://www.federalreserve.gov', 'US Federal Reserve', 'Interest rates and decisions. Public domain.'],
  ['https://www.ecb.europa.eu', 'European Central Bank', 'Exchange rates. Free at the ECB, with credit.'],
  ['https://www.eia.gov', 'US Energy Information Administration', 'Oil, gas and fuel prices. US government work.'],
  ['https://www.worldbank.org/en/research/commodity-markets', 'World Bank, Pink Sheet', 'Monthly prices of raw materials. Some prices come from third parties.'],
  ['https://portwatch.imf.org', 'IMF PortWatch', 'Ships through straits and canals. Free with credit.'],
  ['https://www.bls.gov', 'US Bureau of Labor Statistics', 'Prices and jobs. US government work.'],
  ['https://www.usgs.gov/centers/national-minerals-information-center', 'US Geological Survey', 'World output of minerals. Public domain.'],
  ['https://ofac.treasury.gov', 'US Treasury and other US authorities', 'Sanctions, orders and duties. US government work.'],
  ['https://news.un.org', 'United Nations', 'News and resolutions. UN copyright, linked with credit.'],
  ['https://www.gov.uk', 'UK government', 'Contains public sector information licensed under the Open Government Licence v3.0.'],
  ['https://european-union.europa.eu', 'European Union', 'News of the Commission and the Council. Reuse with credit.'],
  ['https://en.wikipedia.org/wiki/List_of_S%26P_500_companies', 'Wikipedia', 'List of members and leaders. CC BY-SA 4.0.'],
  ['https://www.naturalearthdata.com', 'Natural Earth', 'World map. Public domain.'],
];
async function viewData() {
  const D = await get('health'), H = D.health, files = Object.entries(D.files).map(([k, f]) => [k, isOld(k, f) ? 'stale' : f.status, f.at]);
  const markets = Object.entries(D.markets), fine = v => /^(ok|quiet|running|not due|partial)$/.test(v);
  const problems = files.filter(x => !fine(x[1])).length + markets.filter(x => x[1].error).length + (H?.sources || []).filter(x => !fine(x.status)).length;
  const row = (name, status, at, note) => h('li', { class: 'pad' }, h('div', { class: 'line' }, h('b', null, name), h('span', { class: fine(status) ? null : 'warn' }, WORKS[status] || cap(status))),
    h('div', { class: 'meta' }, at ? h('span', null, `Last good: ${time(at)}`) : 'No good run yet', note && h('span', null, note)));
  const rows = items => h('ul', { class: 'list' }, items);
  return [hero(problems ? `${many(problems, 'part')} of the data ${problems === 1 ? 'needs' : 'need'} care` : 'All data arrived', null, h('p', { class: 'lead' }, 'See how fresh and how good our data is, and where it comes from.'), p(`App built ${time(T.built_at)}.`)),
    wrap(h('div', { class: 'cols even' },
      section('The parts of this app', rows(files.map(([k, status, at]) => row(FILES[k] || cap(k), status, at)))),
      section('Sources', markets.length > 0 && rows(markets.map(([k, x]) => row(MARKETS[k] || k, x.error ? 'failing' : 'ok', x.last_success, x.error && 'We show the values from before.'))),
        H?.sources?.length ? rows(H.sources.map(x => row(x.name || x.job, x.status, x.last_success, x.reason))) : empty('The full check of all sources is missing', 'It is written at the end of the daily run. Then you see every source here.'),
        D.coverage.documents && soft(`${many(D.coverage.documents, 'news page')} in ${D.coverage.languages} languages read in 14 days. ${plainNumber(D.coverage.events_found)} stories found, ${D.coverage.events_shown} shown.`)),
      H?.problems?.length > 0 && section('What needs care', fold(many(H.problems.length, 'note'), () => list(H.problems))),
      H?.failures?.length > 0 && section('Failures', rows(H.failures.slice(0, 20).map(x => h('li', { class: 'pad' }, h('b', null, x.job), h('div', { class: 'meta' }, h('span', null, time(x.at)), h('span', null, x.error)))))),
      H?.steps?.length > 0 && section('Last daily run', fold(many(H.steps.length, 'step'), () => rows(H.steps.map(x => row(cap(x.step), x.status, x.last_success, x.note))))),
      section('What is missing', H?.missing?.length > 0 && pairs(H.missing.map(x => [x.what, `${x.count} of ${x.of}`])),
        D.graph?.companies && [p(`${D.graph.any_link} of ${D.graph.companies} companies have at least one supplier, customer, plant or material on file.`), D.graph.by_field && shareBars(Object.entries(FIELDS).filter(([k]) => D.graph.by_field[k]).map(([k, t]) => [t, D.graph.by_field[k] / D.graph.companies])), soft('Part of all companies for which we have the fact.')]),
      section('How good is it?', soft('"Not measured" means that nobody has checked it. It does not mean that it is fine.'), D.evaluation?.length ? [...new Set(D.evaluation.map(x => x.part))].map(part => fold(part, () => rows(D.evaluation.filter(x => x.part === part).map(x => h('li', { class: 'pad' }, h('b', null, x.measure), h('div', null, cap(x.now)), h('div', { class: 'soft' }, x.how)))))) : empty('No results', 'We have not written down any checks yet.')),
      section('Limits to keep in mind', list(['This is research. It is not advice, and it does not forecast share prices.', 'News comes from headlines only. A wrong headline gives a wrong event.', 'One long story can show up as several events.', 'Most quotes about suppliers and plants are from reports for 2023.', 'A missing link is not proof that there is none.', 'Costs are before companies react. Real costs are often lower.', 'We collect once a day. Nothing here is live.']),
        h('h3', null, 'Version'), p(H?.model_version ? `Engine ${H.model_version}.` : 'The version is written by the full check, which is missing.')),
      section('Where the data comes from', h('ul', { class: 'src' }, CREDITS.map(x => h('li', null, link(x[0], x[1]), h('div', { class: 'soft' }, x[2])))))))];
}

/* ==================== moving between views ==================== */

const ROUTES = [
  [/^today$/, 'today', viewToday], [/^event-(.+)$/, 'today', viewEvent], [/^markets$/, 'today', viewMarkets], [/^prices-of-(.+)$/, 'today', viewPrice],
  [/^impact$/, 'impact', viewImpact], [/^(impact|spread|whatif|prices)-(.+)$/, 'impact', viewImpactEvent], [/^cases-(.+)$/, 'impact', viewCases],
  [/^stocks$/, 'stocks', viewStocks], [/^stock-(.+)$/, 'stocks', viewStock],
  [/^try(?:-(.+))?$/, 'try', viewTry], [/^ideas$/, 'try', viewIdeas], [/^record$/, 'try', viewRecord],
  [/^world$/, 'world', viewWorld], [/^pair-(.+)$/, 'world', viewPair], [/^country-(.+)$/, 'world', viewCountry],
  [/^data$/, 'data', viewData],
];
/* Views about the same thing keep the place on the page when the reader changes the tab. */
const subject = hash => hash.replace(/^(impact|spread|whatif|prices)-(?!of-)/, 'one-').replace(/^try-.*/, 'try');
const places = {};
let turn = 0, current = null, clicked = false;

async function show() {
  const hash = location.hash.slice(1) || 'today', route = ROUTES.find(r => r[0].test(hash)) || ROUTES[0], mine = ++turn, before = current, forward = clicked;
  clicked = false;
  for (const a of document.querySelectorAll('.tab')) if (a.dataset.tab === route[1]) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  main.setAttribute('aria-busy', 'true');
  let parts;
  try {
    T ||= await get('today');
    parts = await route[2](...(hash.match(route[0]) || []).slice(1));
  } catch (error) {
    console.warn(error);
    parts = [hero('This did not load'), wrap(empty('Something is missing', 'Check your connection, then try again.'), p(h('button', { class: 'btn', type: 'button', onclick: show }, 'Try again')))];
  }
  if (mine !== turn) return;
  current = hash;
  main.replaceChildren(...parts.flat().filter(Boolean));
  main.removeAttribute('aria-busy');
  for (const on of main.querySelectorAll('.seg > [aria-current]')) on.parentNode.scrollLeft = on.offsetLeft - on.parentNode.clientWidth / 2;
  const title = main.querySelector('h1');
  document.title = hash === 'today' ? 'Kaibo Intel' : `${title.textContent} | Kaibo Intel`;
  if (before === null || before === hash) return;
  if (subject(before) === subject(hash)) {
    const bar = main.querySelector('nav.seg');
    if (bar && scrollY > bar.offsetTop) scrollTo(0, bar.offsetTop - 8);
    return;
  }
  scrollTo(0, forward ? 0 : places[hash] || 0);
  $('say').textContent = title.textContent;
  title.focus({ preventScroll: true });
}

history.scrollRestoration = 'manual';
addEventListener('scroll', () => { if ((location.hash.slice(1) || 'today') === current) places[current] = scrollY; }, { passive: true });
addEventListener('hashchange', show);
document.addEventListener('click', e => { if (e.target.closest('a[href^="#"]')) clicked = true; });
$('skip').addEventListener('click', e => { e.preventDefault(); clicked = false; main.focus(); });

/* A new version of the page keeps what the reader chose. */
const hot = window.claude?.hot;
hot?.snapshot?.(() => ({ S }));
const start = saved => { if (saved?.S) S = { ...S, ...saved.S }; show(); };
if (hot?.ready) hot.ready(start); else start(hot?.data);
}
