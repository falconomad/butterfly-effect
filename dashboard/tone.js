/* The frame of the sentiment module. It shares only looks with the rest: no figure passes in either direction. */
import { x, s, undo, get, go, key, many, back, BRIEF } from "./core.js";
import { sentiment } from "./sentiment.js";
let page; const say = (cls, ...k) => x("p" + (cls ? "." + cls.trim().split(/\s+/).join(".") : ""), ...k);
const box = x("div.tone"), make = (tag, cls = "", ...k) => x(tag + (cls ? "." + cls.trim().split(/\s+/).join(".") : ""), ...k.filter(v => v != null));
export async function tone(main, at, fresh) {
  page ??= sentiment({ make, tap: (cls, act, ...k) => { const b = make("button", cls, ...k); b.onclick = act; return b; }, draw: s, wrap: (...k) => make("div", "", ...k), h: (n, t) => x("h" + n, t), p: (cls, ...k) => say(cls, ...k), get, many, rows: l => x("ul.rows", l.map(e => x("li", e))), back, short: t => t, go, key, main: box, undo, brief: BRIEF });
  main.replaceChildren(x("p.note.calm", { style: "margin-bottom:20px;border-color:var(--tone-good)" }, x("b", "A separate module. "), "Sentiment is the tone of headlines about a company. It has its own scale and its own colours. It never changes the impact score, and the impact score never changes it."), box); await page(at, fresh);
}
