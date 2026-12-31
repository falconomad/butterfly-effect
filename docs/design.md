# The public page: audit and design

Redesigned on 31 December 2026. The engine, its scores and the format of `start.json` and `cards/` did not change.

## What was there, and what was done with it

| Part | Finding | Done |
| --- | --- | --- |
| Address, icon, name, `#` links | Known to people and in use | Kept. Every old address still opens |
| Stories with their developments, newest first | The best part of the old page | Kept, now with topic, region, status and who reports it |
| Two pages in white with a picture of falling lines | Pretty, but hard to compare or to check | Replaced by Overview, Events, Companies, Impact and Network |
| Company page | Score and causes, no evidence, no history | Extended: range, path, knowledge class, exposure, suppliers, customers, quotes, history |
| Planned measures | Only inside a company | Own status, own marks, filter, and "Not in force" in words |
| Sentiment | Shared colours with the score | Own colours and scale, with a notice that it is separate |
| Search | None | Companies, tickers, events, sectors, countries, materials, evidence. `/` or Ctrl+K |
| Files the engine makes but never published | Links, quotes, transmission steps, assumptions, studies, source health | Published as extra files, see below |

## Rules of the design

- Dark first, with a light theme. Colours, type, spacing and radius are variables at the top of `app.css`.
- Green is a gain, red is a cost, amber is doubt or not in force, blue is information. Colour is never alone: there is
  always a sign, a word or a shape. Both pairs were checked for colour blindness. Sentiment has blue and ochre.
- Rules and space divide the page, not boxes. IBM Plex Sans and Mono are served from our own address (licence:
  `plex-license.txt`). Figures have equal width.
- Size and support are shown apart. A weakly supported estimate has a hatched bar and an amber mark.
- Every link and figure has a kind of knowledge: fact, reported, inference, assumption or hypothesis, scenario.
- The age of the data is the real age of `start.json`. The page never says "live". It asks for newer data every five
  minutes and offers it. It does not change under the reader's hands.
- What is not known is said in words. A missing value is never a zero.
- A chart has a scale, a tooltip and a text or table with the same content.

## Source files, in `src/globalintel/network/`

No build step and no library. Each page is loaded when it is first opened.

| File | Holds |
| --- | --- |
| `index.html` | The frame |
| `app.css` | Variables, components, then one part for each page |
| `core.js` | Data, formats, names, shared components |
| `app.js` | Addresses, navigation, search, freshness, theme |
| `overview.js`, `events.js`, `companies.js`, `impact.js`, `graph.js`, `evidence.js` | The pages |
| `sentiment.js`, `tone.js` | The sentiment module and its frame |

Addresses: `#overview`, `#events`, `#e-ID`, `#companies`, `#companies-SECTOR`, `#c-TICKER`, `#impact`, `#network`,
`#network-ID` or `#network-TICKER`, `#evidence`, `#evidence-c-TICKER`, `#evidence-q-WORDS`, `#evidence-sources`,
`#place-XX`, `#good-NAME`, `#sentiment`, `#s-TICKER`. `#today`, `#news` and `#TICKER` still work.

## Pictures

Each story shows one picture if a fitting one exists. The person who owns the project wants freely licensed pictures only,
so the pictures of the publishers are not used. The library is `src/globalintel/network/pictures/`: about 150 pictures from
Wikimedia Commons (CC0, public domain, CC BY, CC BY-SA) in two sizes, with author, licence and source in `list.json`.

- A picture shows the country, company or topic, never the event. The caption says so, and names author and licence.
- `pictures.js` chooses by fixed rules: a word of the title, then the country, then the topic. `only` limits a picture to
  stories about one country, so that the US Supreme Court never stands beside a court elsewhere.
- No fit means no picture. The story stays as text.
- The page loads the pictures from its own address, so Wikimedia does not see the readers.
- To add one: put it into `study/pictures/picks.json`, run `python study/pictures/make.py build` (needs Pillow) and look
  at the result. A file without an author or a free licence is left out. All credits stand on the page `#pictures`.

## Data files

`start.json`, `explore.json` and one page file are read first. The rest is read when a page needs it.

| File | From | Made by |
| --- | --- | --- |
| `start.json`, `cards/N.json` | `scorecards.json`, `events.json`, `storylines.json` | `network_page.py`, every run |
| `explore.json` | `impacts.json`, `events.json`, `storylines.json` | `page_files.py`: all measures, stories and one row per company |
| `news.json` | `events.json` | sources of each event and what the reader took from them |
| `firms/N.json` | `companies.json`, `links.json`, `score_history.json` | exposure, links with quotes, earlier scores |
| `evidence.json`, `places.json` | `links.json`, `relations.json` | all statements, trade with each country |
| `measures/ID.json` | `channels.json`, `scenarios.json`, `shocks/` | steps, assumptions, studies, scenarios. Daily run only |
| `about.json` | `health.json` | state of the sources. Daily run only |

`page_files.py` only repeats results. If a source is missing, as in a news run, its file is not written and the
published one stays. Share prices are never read.

## Limits

- The history starts on 26 December 2026. There is nothing older.
- A network shows the largest steps. The number of smaller ones is written beside them.
- For news, the path to a company is known, but not the size of each step.
- Suppliers and customers are those that free documents name. Many are never named.
