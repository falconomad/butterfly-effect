/* One freely licensed picture per story, from our own small library. It shows the topic, never the event, and says so.
   pictures/list.json: { id: { f, what, by, lic, lurl, src, words, at, cat, only } }. Without the file, or without a fitting picture, the text stays alone. */
import { S, extra, x, out, head, back, many, empty } from "./core.js";
const REAL = /^[\w-]+\.webp$/; let lib = {}, mine = {};

/* Which pictures fit a story, the most specific group first: a word of the title, a place, a topic */
export function fits(i, all = lib) {
  const l = Object.keys(all).filter(k => !all[k].only || i.at.includes(all[k].only)), text = ` ${i.t} `.toLowerCase(), at = i.at.length > 1 ? i.at.filter(c => c !== "US") : i.at, topic = i.catId || "";
  const word = l.map(k => [k, Math.min(...(all[k].words || []).map(w => text.search(new RegExp(`\\b${w}`))).filter(n => n >= 0))]).filter(r => r[1] < Infinity).sort((a, b) => a[1] - b[1]);
  const first = word.length ? word.filter(r => r[1] === word[0][1]).map(r => r[0]) : [], place = at.slice(0, 2).map(c => l.filter(k => all[k].at?.includes(c))), sort = l.filter(k => all[k].cat?.includes(topic));
  return [first, ...(at.length < 3 || i.kind === "dispute" ? place.concat([sort]) : [sort, ...place])].filter(g => g.length);
}
/* Oldest story first, so that a new story does not change the pictures of the others. No picture twice while another fits */
export function assign(stories, all) {
  const used = new Set(), to = {};
  for (const i of [...stories].sort((a, b) => (a.since || "") + a.id < (b.since || "") + b.id ? -1 : 1)) { const g = fits(i, all), k = g.flat().find(k => !used.has(k)) || g[0]?.[0]; if (k) { to[i.id] = k; used.add(k); } }
  return to;
}
export async function pictures() { try { const r = await fetch("pictures/list.json"); if (r.ok) lib = Object.fromEntries(Object.entries(await r.json()).filter(([, p]) => REAL.test(p.f) && p.by && p.lic)); } catch (e) { console.warn(e); } }
/* A fault here must never keep the page from opening */
export const give = () => { try { mine = assign(S.items.filter(i => i.type === "story" && i.dev), lib); } catch (e) { console.warn(e); lib = {}; } };
const of = i => lib[mine[i.id] || (i.type === "story" && fits(i)[0]?.[0])];

const img = (p, size, set) => { const e = x("img", { src: `pictures/${size}/${p.f}`, alt: "", decoding: "async", ...set }); return e; };
extra.thumb = thumb;
export function thumb(i) { const p = of(i); if (!p) return ""; const e = x("span.pic", { title: `Topic picture: ${p.what}` }, img(p, "s", { loading: "lazy", width: 288, height: 192 })); e.firstChild.onerror = () => { e.closest(".has-pic")?.classList.remove("has-pic"); e.remove(); }; return e; }
const credit = p => [out(p.src, "Photo"), `: ${p.by}, `, p.lurl ? out(p.lurl, p.lic) : p.lic, ", cropped"];
export function figure(i) { const p = of(i); if (!p) return ""; const e = x("figure.photo", img(p, "l", { alt: p.what, width: 960, height: 540 }), x("figcaption", x("b", "Topic picture, not of the event. "), `${p.what}. `, credit(p))); e.firstChild.onerror = () => e.remove(); return e; }

/* All pictures with author and licence */
export function credits(main) {
  const l = Object.values(lib).sort((a, b) => a.what < b.what ? -1 : 1);
  main.replaceChildren(back(), head("Pictures", "The pictures beside the news show the country, company or topic of a story. None of them shows the event. All are free to reuse, and we cropped and resized them."), l.length ? x("ul.credits", l.map(p => x("li", img(p, "s", { loading: "lazy", width: 288, height: 192 }), x("div", x("b", p.what), x("small", credit(p)))))) : empty("No pictures", "The stories are shown as text."));
}
