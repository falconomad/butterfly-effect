# Drafts: from an official document to an event

`src/globalintel/drafts.py` reads new official documents, writes a draft event with the numbers it finds, and lets a draft through only if it passes a gate. `drafts_extract.py` holds the reading rules. There is no language model in it.

## Every day

```
export PYTHONPATH=src
.venv/bin/python -m globalintel.drafts find --db /home/user/kgi-data/events.db --data /home/user/kgi-data/live --since 2026-12-12
.venv/bin/python -m globalintel.drafts check --data /home/user/kgi-data/live
.venv/bin/python -m globalintel.drafts auto --data /home/user/kgi-data/live
.venv/bin/python -m globalintel.drafts list --data /home/user/kgi-data/live
.venv/bin/python -m globalintel.drafts accept ID --name NAME --reason "Why" --data /home/user/kgi-data/live
.venv/bin/python -m globalintel.drafts reject ID --name NAME --reason "Why" --data /home/user/kgi-data/live
```

The daily job runs `find`, `check` and `auto`. `accept` and `reject` are for a person and are optional.

Without `--since`, `find` looks at the last 14 days. `check --id ID` checks one draft. `find --offline` uses only texts that are already kept. `find --shocks DIR` names the folder with hand-written events, which a new order may change. Run the commands from the repository folder. A check takes about two seconds per draft. A list that is a picture takes about a second per page the first time.

## Files in DATA/drafts/

| Path | Content |
|---|---|
| `ID.json` | the draft, with `evidence`, `needs_check`, `exemptions`, `changes` and `lifted` |
| `found.json` | every document looked at, what was decided and why; sanctions changes per day |
| `text/` | the full text and annexes as fetched |
| `checks/ID.json` | the result of the gate: status, reasons, duty, largest losses |
| `published/ID.json` | accepted events. `review` is `"automatic rules"`, or the name, time and reason of a person |
| `waiting.json` | what `auto` accepted, and every other draft with the reasons |
| `log.jsonl` | every publication and decision. Lines are only added. Each holds the hash of the line before |

A draft that a person has edited or decided on is never overwritten.

## What is found

- White House orders are judged by their operative part, not by their reasoning.
- Federal Register notices are judged by the same rules as the timeline.
- `draft`: it sets, changes, ends or proposes a measure. `watch`: investigations, procedures, lists of companies.
- A Federal Register print of a White House order joins that order.
- Sanctions and export limits get a draft without numbers, because the rules read duty rates only.

## Where the text comes from

| Document | Text | Lists of goods |
|---|---|---|
| White House order | whitehouse.gov | its annex PDFs; if there are none, the Federal Register print on govinfo.gov |
| Federal Register notice | www.govinfo.gov, text edition | text edition, or the PDF where the list is a picture |

- One request every two seconds. A site that refuses is not asked again in that run.
- `www.federalregister.gov` is not asked for text, because it turns programs away.
- Many lists are pictures. They are read with `tesseract`, if it is installed (`apt-get install tesseract-ocr`), up to 150 pages per document. Single codes can be wrong, so `needs_check` says so and a person must look. Without `tesseract` the pages are reported as not read.

## What is read

Rates, countries, tariff codes, start dates, exemptions, and which earlier order is changed. Each rate keeps its passage and address. If a rate, a country or a list of goods is missing, there is no channel, and `needs_check` says what is missing.

- "Total of 15% including the normal duty" is counted as 15%, and this is noted.
- Rates that hold only under a condition are listed and not counted.
- Exemptions by use (such as aircraft parts) or for single countries are noted and not counted.
- Codes are cut to six digits, like the trade data.
- A proposed rate is read and marked `proposed`. "Up to 18%" is counted as 18%. The alternative rate of a proposal is listed and not counted.
- Several notices of one measure on one day make one draft.

## Orders that change an earlier order

Each entry in `changes` names the earlier order, its title and address, and the known events that rest on it. If a rate is replaced, `replaced` holds the old and the new rate, and the summary states it: "25% becomes 35% for Canada in Executive Order 14193". If an event with the old rate is known, the draft takes its countries and goods from there. A person must confirm that, so such a draft never passes by itself.

## The gate

A draft passes only if all of this holds:

1. The form is valid and there is at least one channel. The fields that each kind needs are in the table below.
2. Every rate stands in its passage, and the passage stands in the kept source.
3. The number is inside the range of its kind.
4. Countries and codes are known in the 2024 trade data.
5. The duty on 2024 trade is between $1 million and $500 billion a year.
6. No existing event uses the same source, or has the same law and covers half of the same trade.
7. It says what the rates are compared with.
8. No company loses more than 5% of its revenue. A reviewer can add `"explained": {"TICKER": "why"}`.
9. `needs_check` is empty. The note on totals including the normal duty is allowed if it affects at most 10% of the duty.
10. At most a quarter of the codes are finer than six digits.
11. The document is at most 60 days old. An older measure may have been changed since.

| Kind | Number | Range | Also needed |
|---|---|---|---|
| `import_duty` | `rate` | 0 to 200% | countries, goods |
| `freight` | `rate` | 0 to 100% | countries (no goods named: all goods by sea) |
| `export_limit`, `foreign_sales_limit` | `share` | 0 to 100% | countries, goods |
| `supply_loss` | `share` | 0 to 100% | countries, goods, users, months with a passage |
| `input_price` | `change` | -90 to +200% | goods (`bea`) |
| `interest_rate` | `change` | -5 to +5 points | |
| `currency` | `change` | -50 to +50% | countries |
| `demand` | `change` | -100 to +100% | a known buyer |

The rules only find duties. The other kinds are for drafts that a person fills in. "25 basis points" and "1/4 percentage point" count as passages for 0.0025. A fall is compared by its size.

The gate alone publishes nothing. The result is `passed` or `needs review`. `accept` works only on the exact version that was checked, and never on a draft with a fault of form. An AI can not decide: the name of one is refused, and its old decisions in the log do not count.

## Acceptance by fixed rules

`drafts auto` (`drafts_auto.py`) accepts a draft that passed the gate, if nothing in the official text is left over. It reads the text again and compares:

1. Every source is an official site. All texts and annexes are kept, and none is a picture.
2. It is a duty, in force or signed. It changes no earlier order, takes no goods off a duty and bans nothing.
3. Every percent figure in the binding part and in the lists is a rate of the draft, and the other way round.
4. A sentence that gives one rate to a country agrees with the draft. Every country of the draft stands in a sentence with a rate. No country pays two rates for one good.
5. Every product code in the text is in the draft, and the other way round. A range of codes stops it.
6. The start date is in the text, at most 120 days after the order, and no later date is named.
7. Rates are between 1% and 150%. At most 5% of the codes are finer than six digits. The order is at most 30 days old.
8. The text has no quota, USMCA goods, duty per unit, duty on a part of the value, end date, later rate, court decision or process for exclusions.
9. A sentence that frees goods must be in the draft. Two small exemptions with fixed words are allowed: goods already on their way, and books, films and gifts. The event then says that they are counted as paying.
10. It repeats no other event, and no later document changes it. If a later one does, the event is taken back and waits.

Everything else waits and is listed. Waiting drafts have no effect on any figure.

| Test, 26 December 2026 (`study/drafts/auto.py`) | Drafts with rates | Pass the gate | Accepted by rule | Wrong |
|---|---|---|---|---|
| Orders since January 2025, as if on the day, without hand files | 39 | 2 | 2 | 0 |
| 12 orders of 2018 and 2019 that the rules had never seen | 5 | 1 | 0 | 0 |
| Accepted drafts with one planted fault (rate, country, code, start day) | 105 | not counted | 0 | 0 |

- **Coverage is very low: 2 of 39, or 5%.** They are the first China duty of February 2025 and the coal duty of December 2026. The coal duty has a hand file, so in the real run it waits as a repeat.
- The gate alone would have shown the steel order of March 2018 with a wrong list and without its exemption for Canada and Mexico. The new tests stop it for three reasons.
- The tests were tuned while looking at the two accepted orders and at some of the others. The 2018 orders were run after the tests were written, and one test (a range of codes) was added after that. It was not needed to stop the steel order.
- Two right acceptances prove little. A new kind of order can still hold a trap that no test knows.

## How good it is

Measured on 26 December 2026. Files are in `study/drafts/`. The rules were written while reading many of these orders, so this is not a test on unseen orders. Expect worse on a new kind of order.

The first version could not read the Federal Register. The second reads it on govinfo.gov. Both ran on the same 1,461 documents since 20 January 2025.

| Question | First version | Now |
|---|---|---|
| Documents behind our first 8 duty files that are found | 20 of 20 | 20 of 20 |
| Of these, drafts with numbers | 13 | 18 |
| Country rates equal to the hand file, in three large orders | 204 of 265 | 204 of 265 |
| Drafts whose text could not be read | 48 of 113 | 0 of 113 |
| Drafts with numbers | 26 of 113 | 39 of 113 |
| Drafts tied to an earlier event | not done | 55 of 113 |
| Car and parts codes of the hand file covered | no list read | all 74 |
| Metal codes of the hand file covered (April 2026 order) | 173 of 291 | 376 of 487, same draft, longer hand list |
| Random sample of 60 other documents | 3 drafted, all real; 1 real one missed | the same |
| Gate, as if on the day and without hand files | 2 of 26 pass, both right | 2 of 39 pass, both right |

- The 61 country rates that differ are adjusted by hand: normal duty 58, USMCA 2, a second order 1.
- The two documents without numbers are the orders for the United Kingdom and Japan. They give a rate but no list.
- Five later hand files (copper, wood, polysilicon, drones, Brazil) are all found with numbers (3 of 5 before). The drafts cover all product codes of the first four and 3,625 of 3,694 for Brazil. The same author wrote these files and the rules, and one rule was written on the Brazil notice.

Too much trade is often counted. The April 2025 plan gives $554 billion of duty against $417 billion by hand, forced labor $221 billion against $110 billion, cars $126 billion against $53 billion. The reasons are goods under Section 232, whose codes are not in these texts, the normal duty, and parts that pay only when they are for cars. The gate stops all of these. More text gave more numbers, but no more drafts that can go out without a person.

## Limits

- Text recognition can misread a digit. A wrong code that exists is not noticed.
- An exemption list that frees goods only for one use (medicines, aircraft) is cut to the goods that are always free.
- Four orders name an annex that was not found, in the post or in its print.
- When a site refuses or says to slow down, it is not asked again in that run.
- A replaced rate gets no goods if no event with the old rate is known.
- Two rates on overlapping lists, as in the April 2026 metals order, are flagged and not solved.
- Import bans have no channel in the engine.
- Rates are compared with no duty at all, not with the day before.
- The page shows the status "signed, not in force yet" as written, at the end of its list.
