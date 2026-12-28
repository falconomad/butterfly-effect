# Attention and evidence

`events.json` holds, for each story, how the press follows it (`attention`) and how well it is proven
(`evidence_level`). **Neither is part of a score.** Much attention does not mean much damage. The
code is `src/globalintel/attention.py`.

| Field | What it says | How it is counted |
|---|---|---|
| `speed` | is coverage growing? | publishers of the last 24 hours against the 24 hours before. 50 is steady, each doubling adds 20, each halving takes 20 away. Null with fewer than 5 publishers |
| `spread` | is it a local or a world story? | how evenly the reports come from different countries. 0 is one country, 20 equal countries are 100 |
| `countries_of_publishers` | | home countries of the news sites, not places in the story |
| `days_with_reports`, `longest_gap`, `alive` | does it last? | days with a report, longest silence, and the share of active days, halved for each 2 days of silence |
| `companies_together` (of the file) | which companies are named in the same story | **no proof of a business relation**, and never used as one. Often empty: political news seldom names two of our companies |

A publisher counts once, however many pages it prints. The home of a site comes from the public list of
GDELT (`data/publisher_countries.csv.gz`, May 2018) or from the end of its address. For newer .com
sites it is unknown, and `home_unknown` says how many.

## Evidence levels

1. confirmed by an official source
2. reported by several independent publishers
3. reported by one publisher
4. claimed or disputed, or known only from state media and aggregators
5. a possible step that our engine derives (`chains.py`), not a report

## Text of articles

`sources/article_text.py` reads the pieces of text that GDELT publishes for part of the English pages
(Global Relationship Graph, a pilot). It exists for about 3 in 10 of our pages. We keep only which
effects the text tells of, never the text.

On 203 labelled headlines the text alone was right in 42% of its effects (test half), so it never adds
an effect. Where headline and text agreed, 27 of 27 were right, so a headline that its text confirms
gets a sureness of at least 0.9. With 27 cases the true share may be as low as about 87%. Without the
data set everything works as before.

In a first test on 5 hours of files, the text confirmed 10 of 230 stories.
