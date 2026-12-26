# Chains: what may follow an event

`src/globalintel/chains.py` writes `DATA/site/chains.json`.

    python -m globalintel.chains build --data DIR     # a few seconds, no network, no AI
    python study/chains/run.py --data DIR             # learns the links again, about a minute

There are two kinds of links.

- **Learned**: counted in history. There are **none** at the moment.
- **Rules**: 18 plain steps written by hand, each with a source that was opened.

## Learned links: none held

We asked two questions of the news from 2021 to 2024. After conflict news about one pair of countries
jumps, does another pair jump within 28 days? Does a fuel price, a ship count or a commodity price make
a clear move? That gave 7,922 tests. None was stronger than chance can explain, so the list is empty.
Numbers and limits: `study/chains/RESULTS.md`. The limits were not loosened.

This does not prove that events have no chains. Each pair has only a handful of jumps, so only very strong
links could be seen.

If links are found later, their numbers are counts of the past. They are not a forecast. They do not
show that one thing caused the other. The file says so too.

`build` does not learn. It reads `data/chains_learned.json`, which the study writes. Learning again every
day would look at the check years again and again, until something passes by luck.

## Rules

`data/chain_rules.csv`. Example: attack on ships, then dearer freight and insurance, then dearer imports.
Each rule is a `hypothesis`: it happened before and there is a clear reason, but it need not happen again.
Rules have no odds and no days, because nobody counted them. Six rules use a row of
`data/mechanisms.csv` through the column `mechanism`.

A rule starts when a headline fits its `pattern` and not its `exclude`. This is a word search in English
headlines. It misses other wordings, and it cannot tell a threat from an act. Rules do not check
countries: a tariff on one good by a small country starts the same rule as a large one. The source
often covers one case, such as Hormuz or China. The note says which.

## Format

| Field | Meaning |
| --- | --- |
| `note`, `limits`, `study` | What the numbers are, and what was tested |
| `learned_links` | How many learned links there are |
| `chains` | The links, see below |
| `recent_starts` | Pairs and countries whose conflict news began to jump in the last 28 days |

Each link: `from` and `to` (`id`, `name`), `kind` (`learned` or `rule`), `lag_days`, `times_seen`,
`times_followed`, `base_rate`, `lift`, `lift_in_check`, `q_value`, `evidence_class` (`statistical` or
`hypothesis`), `note`, `sources`. Rules have null in all number fields, and `trigger` with their words.
A rule without a trigger starts only as a later step of another one.

- `base_rate`: how often it happens anyway, in windows that are as busy for the rest of the world.
- `lift`: how often it followed, divided by the base rate.
- `lift_in_check`: the same in 2025 and 2026, which were not used for learning.
- `q_value`: the share of false links to expect among links this strong.

Ids: `pair:IR-US`, `country:IR`, `series:brent:up`, `event:new_tariff`, `effect:shipping_cost`.

## What is active now

`active(chains, events_json, relations_json)` returns a list of `{step, chain, because}`. `because` names
the live events or jumps that start the chain. Step 1 follows directly, step 2 follows from step 1. Events
marked dormant or reversed are left out. Each later step is less certain than the one before it, so show the step number.
Do not turn an active rule into a number for a company by itself.

`recent_starts` says that conflict news rose. It says nothing about what comes next.
