# Drafts: from an official document to an event

`src/globalintel/drafts.py` reads new official documents, writes a draft event with the numbers it finds, and lets a draft through only if it passes a gate. `drafts_extract.py` holds the reading rules. There is no language model in it.

## Every day

```
export PYTHONPATH=src
.venv/bin/python -m globalintel.drafts find --db /home/user/kgi-data/events.db --data /home/user/kgi-data/live --since 2026-12-12
.venv/bin/python -m globalintel.drafts check --data /home/user/kgi-data/live
.venv/bin/python -m globalintel.drafts list --data /home/user/kgi-data/live
.venv/bin/python -m globalintel.drafts accept ID --name NAME --reason "Why" --data /home/user/kgi-data/live
.venv/bin/python -m globalintel.drafts reject ID --name NAME --reason "Why" --data /home/user/kgi-data/live
```

Without `--since`, `find` looks at the last 14 days. `check --id ID` checks one draft. `find --offline` uses only texts that are already kept. Run the commands from the repository folder. A check takes about two seconds per draft.

## Files in DATA/drafts/

| Path | Content |
|---|---|
| `ID.json` | the draft, with `evidence`, `needs_check`, `exemptions`, `changes` and `lifted` |
| `found.json` | every document looked at, what was decided and why; sanctions changes per day |
| `text/` | the full text and annexes as fetched |
| `checks/ID.json` | the result of the gate: status, reasons, duty, largest losses |
| `published/ID.json` | events that may be shown. The page builder must read this folder |
| `log.jsonl` | every publication and decision. Lines are only added. Each holds the hash of the line before |

A draft that a person has edited or decided on is never overwritten.

## What is found

- White House orders are judged by their operative part, not by their reasoning.
- Federal Register notices are judged by the same rules as the timeline.
- `draft`: it sets, changes, ends or proposes a measure. `watch`: investigations, procedures, lists of companies.
- A Federal Register print of a White House order joins that order.
- Sanctions and export limits get a draft without numbers, because the rules read duty rates only.

## What is read

Rates, countries, tariff codes, start dates, exemptions, and which earlier order is changed. Each rate keeps its passage and address. If a rate, a country or a list of goods is missing, there is no channel, and `needs_check` says what is missing.

- "Total of 15% including the normal duty" is counted as 15%, and this is noted.
- Rates that hold only under a condition are listed and not counted.
- Exemptions by use (such as aircraft parts) or for single countries are noted and not counted.
- Codes are cut to six digits, like the trade data.

## The gate

A draft passes only if all of this holds:

1. The form is valid and there is at least one channel.
2. Every rate stands in its passage, and the passage stands in the kept source.
3. Rates are between 0 and 200%.
4. Countries and codes are known in the 2024 trade data.
5. The duty on 2024 trade is between $1 million and $500 billion a year.
6. No existing event uses the same source, or has the same law and covers half of the same trade.
7. It says what the rates are compared with.
8. No company loses more than 5% of its revenue. A reviewer can add `"explained": {"TICKER": "why"}`.
9. `needs_check` is empty. The note on totals including the normal duty is allowed if it affects at most 10% of the duty.
10. At most a quarter of the codes are finer than six digits.
11. The document is at most 60 days old. An older measure may have been changed since.

`passed` publishes with the label "Automatic, not yet reviewed". Everything else is `needs review`. `accept` works only on the exact version that was checked, and never on a draft with a fault of form.

## How good it is

Measured on 26 December 2026. Files are in `study/drafts/`. The rules were written while reading many of these orders, so this is not a test on unseen orders. Expect worse on a new kind of order.

| Question | Result |
|---|---|
| Documents behind our 8 hand-written duty files that are found | 20 of 20 |
| Of these, drafts with numbers | 13 of 20 |
| Country rates equal to the hand file, in three large orders | 204 of 265 |
| The other 61 | the hand file adjusts the stated rate: normal duty 58, USMCA 2, a second order 1 |
| Product codes of the hand file covered: April 2025, trucks | all |
| Product codes of the hand file covered: metals | 173 of 291 |
| Random sample of 60 other documents | 3 drafted, all real measures; 1 real one missed; none published |
| Gate on the 26 drafts with numbers, as if on the day and without hand files | 2 pass, both right |

Too much trade is often counted: $554 billion of duty against $417 billion by hand for April 2025, $221 billion against $111 billion for forced labor. The main reasons are goods under Section 232, whose codes are not in these texts, and the normal duty. The gate stops all of these.

## Limits

- **Federal Register full text could not be read here.** The site sends programs to a check for human visitors, and we do not go around it. So USTR, BIS and CBP notices give only title and abstract, and no numbers. 48 of 113 drafts are affected. The 2025 lists for cars, steel, aluminium and copper are also only there. The official copy at www.govinfo.gov was not reachable from this environment. Using it needs network access and a small addition to `Reader`.
- When a site refuses or says to slow down, it is not asked again in that run.
- Orders that replace a rate in an earlier order give a note, not a channel.
- Two rates on overlapping lists, as in the April 2026 metals order, are flagged and not solved.
- Import bans have no channel in the engine.
- Rates are compared with no duty at all, not with the day before.
- The page shows the status "signed, not in force yet" as written, at the end of its list.
