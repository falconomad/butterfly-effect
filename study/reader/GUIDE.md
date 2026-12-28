# How to label a headline

One JSON line per headline: `{"id", "kind", "state", "actor", "target", "place", "matters"}`.
Use only the headline and its date. Do not look anything up. Kinds and states: `src/globalintel/reader/frame.py`.

1. **Main point only.** A headline can tell two things. Label the one that it is mainly about. If a second one is
   as important, add `"also": {"kind", "state", "actor", "target", "place"}`.
2. **kind** is the thing itself, not the talk about it. "Israel threatens to strike Iran" is `attack` with the state
   `threatened`? No: use kind `threat`, state `happened`. Use `attack` only for force that is used, or was, or is
   denied. In the same way "US considers tariffs on India" is `tariff` with state `planned`: trade measures keep
   their kind, and the state tells how far they are.
3. **state**: see the list. "X says it struck Y" is `happened`. "X could strike Y" is kind `threat`, state `possible`.
   A law that passed and is not yet in force is `decided`. "Won't sign, but lets it become law" is `decided`.
   A ban that is lifted, a port that reopens, output that resumes: `ended`, with the kind of the thing that ends.
   Opinion pieces, analysis and history of a past act are `past`. Reactions to an act (condemns, mourns, vows)
   are `diplomacy`, `happened`.
4. **actor**: country of the side that does it. A president, army, company or armed group counts for its home:
   Trump US, IDF IL, Houthis YE, Hamas PS, Hezbollah LB, RSF SD, IRGC IR. Empty if it is not told.
5. **target**: the country it is done to, the partner of a deal, or the one that is condemned.
6. **place**: where it physically happens. Kyiv UA, Red Sea none (it is a route). For tariffs, sanctions, laws and
   talks leave it empty. For disasters and accidents it is the country where it happens.
7. **matters**: 2 if it can plainly touch companies or trade (supply, trade measures, routes, war that reaches
   energy or large economies), 1 if perhaps, 0 if not.
8. Lists of countries are sorted. Codes: ISO 3166 with two letters, `EU` for the European Union, `GB`, `PS`, `TW`, `XK`.
9. Unsure? Choose what a careful reader would say and add `"unsure": true`.
