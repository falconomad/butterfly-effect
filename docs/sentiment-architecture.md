# Market sentiment: what was there, and what was built

## What was there

| Need | What Kaibo Intel already had | Used? |
| --- | --- | --- |
| News | The engine reads GDELT's 15-minute files, English and translated | The format readers in `sources/gdelt.py` are used. The engine keeps only about 4% of the headlines, those on world events, and drops nearly all company news. So the module reads the files itself |
| Cleaning titles, dropping old pages | `event_rules.clean`, `event_rules.strip_site`, `gdelt.stale` | Yes |
| Repeats of one text | `gdelt.text_sketch` | Yes, with rules of its own for joining |
| Downloads with limits and retries | `http.Client` | Yes |
| Company list | 503 share classes with sector and SEC number | A copy in `data/sentiment/full_names.csv`, with other names added |
| Which company is named | `event_rules` finds companies only in event news | No. `data/sentiment/names.csv` has about 800 names, brands and subsidiaries |
| A local model runner | ONNX Runtime and `tokenizers`, for the headline reader | Yes, no new package |
| API keys, limits, audit log | `webapi/auth.py` | Yes, with permissions of its own |
| Database | `engine.db` (SQLite), rows are only added | No. The module has `sentiment.db` |
| Page | One HTML file without a build step, JSON files, Vercel | Yes: one more script file and one more folder |
| Share prices | A private table without a licence for showing it | Only in the owner's private copy |

There is no Postgres or Supabase in Kaibo Intel. Kaibo has one, and it stays untouched.

## What was built

```
GDELT files -> collect.py -> names.py, mentions.py -> tone.py -> figures.py -> publish.py -> page
               title, site,   which company, and       the model   score,        JSON files
               time, language which words count                    changes    -> api.py
                         \________________ sentiment.db ________________/
```

One article is stored once. Each text is read once per model. Each company in a headline has a record of
its own, also when it does not count, with the reason.

317 of 503 share classes had a score on 28 December 2026: 152 over 7 days, 165 over 28. The other 186 had fewer than
5 headlines in 28 days. GDELT has little on many smaller companies, and nothing is filled in for them.

## Why it is apart, and how that is kept

- The engine imports nothing from `sentiment/`. `sentiment/` imports only the shared helpers above.
- It has its own folder, database, API address, API keys, contract file and page script.
- It runs as its own process with its own lock, before the engine's run. If it fails or takes over an hour, the
  engine's run goes on and its exit code does not change.
- It never reads or writes scores, events, evidence levels, exposures, prices for trading, or orders.
- `tests/test_sentiment_apart.py` checks this, and that the page's own data is byte for byte the same with
  and without the module.

## Choices, and what was not chosen

- **Titles only.** GDELT gives titles, not texts. Texts would mean copying other people's articles.
- **Files for the page, not a server.** The public page has no server today, so the last run writes files. The
  API reads the same files and the database.
- **7 days, or 28.** One day has too few headlines for most companies. A company with fewer than 5 in 7 days
  gets 28 days, and the page says so. With fewer than 5 in 28 days it gets no score.
- **No averages of confidence.** The model is far too sure of itself, so its sureness is shown but is no weight.
- **Wording against price before earnings** was asked for. It is not built: there is no free earnings calendar
  that a program may use.
