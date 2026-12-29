# The app

One page for a phone and a desk. It joins all modules in six views: Today, Impact, Stocks, Try it,
World and Data.

    python -m globalintel.app_build --data DATA --results RESULTS --out OUT

`src/globalintel/app/` holds the page itself: `index.html`, `app.css`, `app.js` and `world.json`.
There is no bundler and no library. The font comes from Google Fonts, with a system font behind it.
The builder copies these files and cuts the site files into small ones. Each view loads only what
it shows.

| Output in `OUT/data` | Holds | Made from |
| --- | --- | --- |
| `today.json` | light list of events, alerts, dates, totals per event, state of each file | all |
| `names.json` | name, sector and yearly sales of the 503 stocks | members, accounts |
| `impacts/ID.json` | numbers per stock for one event | RESULTS |
| `more/ID.json` | how the event spreads, what prices did | channels, reactions |
| `scenarios.json`, `cases/` | what-if cases, and their numbers per stock | scenarios |
| `events/N.json` | full events, 20 files | events |
| `companies/N.json` | one record per stock with links and all its numbers, 40 files | companies, links |
| `pairs/`, `countries/` | country pairs and country facts | relations |
| `series.json`, `series/` | prices, rates and ships, latest values and history | series |
| `whatif.json`, `whatif/CODE.json` | the table behind Try it, one file per country | whatif |
| `research.json` | tests of ideas, the record of saved numbers | hypotheses, forecasts |
| `health.json` | sources, versions, measured quality | health, `docs/evaluation.md` |

The files in folders are joined into some 40 packs, `pack-N.json`. `packs.json` says which name is in
which pack.

A missing or damaged site file does not stop the build. `today.json` marks it, and the app says so
in its place. The build stops with an error at 250 files or 20 MB. It warns when the first load is
over 250 kB.

Addresses are plain: `#today`, `#event-ID`, `#impact-ID`, `#spread-ID`, `#whatif-ID`, `#prices-ID`,
`#cases-ID`, `#stock-NVDA`, `#try`, `#ideas`, `#record`, `#pair-CN-US`, `#country-TW`,
`#markets`, `#data`.

## Rules of the page

- Every figure says what it rests on: company or official document, press, our estimate, or what if.
- It never says what a share price will do. "What prices did" shows measured moves of past days.
- All data goes into the page as text, never as HTML. Links must start with https or http.
- Times are Berlin time.

## Map

`world.json` is made by `src/globalintel/app_map.py` from Natural Earth 1:110m countries,
simplified, in the Equal Earth projection. Natural Earth is in the public domain
(naturalearthdata.com). Outlines follow Natural Earth and take no position on borders.

## The network page

`python -m globalintel.network_page --data DATA` writes `DATA/out/network`, the public dashboard. It has two
main pages. **Today** shows a cascade: events at the top, and lines that fall to one dot per company, in one column per
sector. It shows all events together or one event. Beside it, and first on a phone, is
the news, one row per story (`stories` in `start.json`), with the latest report on top and its two newest developments that
more than one site reports. A story has its own page with all developments by day and the events that reach companies.
Under the news are the events ranked by effect; news that belongs to a story is not repeated there.
**Companies** lists all of them by score, with a filter by sector. Every event and every company has its own
page. Links: `#today`, `#companies`, `#companies-SECTOR`, `#e-EVENT` or `#e-STORY`, `#c-TICKER` (a dot in a ticker becomes
`-`). The place of a dot depends on the score, so it is the same for all events of a day. The icon files are
in `network/icons/` and are copied next to the page.

It reads `site/scorecards.json`, the same file that the API serves, `site/events.json` for headlines and
sources, and `shocks/` for the summary of a measure. Short names of measures are in `network/names.json`;
without one, the full title is shown. "Clear" means at least 0.1% of a year's sales. Lines are orange for
bad and blue for good, and thicker for larger effects.
