# Kaibo and this engine: design for a read-only link

Status: design only. Nothing is connected, and nothing in kaibo was changed. Written 26 December 2026 against kaibo commit `4f413cb`. The API that section 3 needs now exists as a preview. It is not validated and not hosted anywhere. How to use it is in `docs/api/kaibo.md`. Every file name below was checked in that commit.

**Recommendation: do not connect yet.** The first study did not show an effect on prices (`study/RESULTS.md`), later tests did not show that our cost figure predicts margins (`docs/validation.md`), and most measures in `docs/evaluation.md` have no value. Section 6 says what must be shown first.

## 1. What kaibo does today

| Part | Files in kaibo | What matters here |
| --- | --- | --- |
| Live decision | `engine/live_daily.py`, `engine/daily.py` (`decide_after_close`, `plan_session`), `strategies/momentum.py` | Decides after the close from daily bars. Sends orders from 15:50 to 15:57 New York time |
| Limits | `risk/gate.py`, `risk/portfolio.py` | Pure functions. Size comes from here only |
| News | `ingest/news_poll.py`, `news/desk.py`, `news/feed.py`, `news/triage.py` | Benzinga through Alpaca, for held and planned stocks. Every row keeps the time kaibo received it |
| AI review of buys | `agents/preopen.py`, `agents/preopen_shadow.py` | Off by default. It may only lower or stop an increase. In shadow mode it writes down an opinion that nothing reads |
| Extra data, not for trading | `scripts/collect_alt.py`, `ingest/alt/*.py`, `features/alt.py` | A nightly job, apart from the engine. `tests/unit/test_alt_isolation.py` fails if trading code imports it |
| Test of extra data | `evaluation/ablation.py`, `config/ablation.yaml` | Rules written down first. Passing only leads to a proposal |

Paths are under `src/kaibot/`, except `scripts/`, `config/` and `tests/`.

Rules that bind any link: no AI output sets a price, a size, a stop or an exit (`CLAUDE.md`); no inbound address that leads to an order (`docs/decisions/26_will_not_build.md`, rows 1 and 7; that record is marked as proposed); every rule needs a file in `docs/prereg/` before its first run.

## 2. Where a reader fits

Kaibo already has a place for this: the nightly collector of extra data. A reader would be one more source there.

| Step | File in kaibo | Change |
| --- | --- | --- |
| Fetch | new `src/kaibot/ingest/alt/kaibo_intel.py`, next to `gdelt.py` | GET, check, store. Either with the client in `sdk/python` or with `common/http.py`. Both have time and size limits and want HTTPS |
| Start | `scripts/collect_alt.py`, one more entry in `RUNNERS` | Runs at night, in its own process. The installed nightly job passes `--source listings` only (`docs/ops/alt_data.md`), so its arguments change too |
| Limit and licence | `config/sources.yaml`, one entry with `engine: no` | At most 20 requests a day |
| Store | `data/alt/kaibo-intel/date=.../`, through `ingest/alt/store.py` | Append-only, with `available_ts` = the time kaibo received it |
| Read for research | `features/alt.py`, one more function using `read_pit` | The only door. Trading code may not import it |
| Test | `config/ablation.yaml`, as an amendment | See section 6 |

Not touched: everything in `engine/`, `risk/`, `strategies/`, `broker/` and `agents/`. The existing isolation test then already proves the separation. No test needs an exception.

Places that were considered and rejected for the first stage:

- `news/desk.py`: its evidence reaches the AI review, which can be switched on to hold back buys.
- `news/feed.py`: display only, but it runs inside the engine process and writes to kaibo's database.
- `engine/live_daily.py`, the way `features/filing_flag.py` is handed in: it is an observer, but in the engine. It is an option for stage 3, with the owner's approval.

## 3. The contract

Kaibo pulls. This engine never calls kaibo, holds no kaibo key and does not know what kaibo owns.

| Request | Use |
| --- | --- |
| `GET /api/v1/health` | First. Stop if `status` is `unavailable` |
| `GET /api/v1/scorecards` | The scores of all companies, in 3 pages of 200 |
| `GET /api/v1/companies/{ticker}/scorecard` | One score with the events behind it |
| `GET /api/v1/events?since=...` | New and changed events |
| `GET /api/v1/events/{event_id}/companies` | Which companies an event touches, with figures |

- Shapes are in `openapi/v1.json`. The client in `sdk/python` checks every answer against its own copy of them.
- `v1` may gain fields and words. A field is never removed or given a new meaning (`docs/api/versioning.md`). That would be `v2`, and `v1` stays for at least 90 days.
- Every answer with data has `meta` with `generated_at`, `data_version`, `model_version`, `freshness` and `gaps`. `If-None-Match` with the last `ETag` avoids loading the same data twice.
- No answer has a field for an order, a size, a price target or a buy or sell signal. The score is a size of pressure, not a signal and not a probability (`docs/scorecard.md`). Kaibo must keep only the fields that it names.
- All text is foreign text. Kaibo must never put it into an AI prompt as instructions or into a page as markup.
- The API listens only on its own machine by default, and refuses to start on another address without TLS. Read-only keys exist (`docs/api/authentication.md`). A host with a certificate is still needed. There is none.

## 4. Freshness

| Data | Called old after |
| --- | --- |
| Events, paths, scorecards | 36 hours since news was last collected |
| Figures per company and event | 36 hours |
| Company profiles and links | 8 days |

The age of news counts from the last collection that worked, not from the time a file was written. A file made today from last week's news is old. After the limit the API still answers, and says `stale` in `meta.freshness`. With `require_fresh=true` it answers 503 with the code `stale_data` and no data. A kaibo reader must send it, or use `ContextReader`, which gives no figures from old data.

Kaibo checks again on its side with its own clock: it drops a record if `fresh_until` has passed, or if `generated_at` is more than 5 minutes in the future.

## 5. When something fails

**Kaibo must trade exactly as before when this engine is down, slow, wrong or gone.** That holds in stage 1 because no trading code can read the data.

| Failure | Kaibo does |
| --- | --- |
| No answer in 10 seconds, or 5xx | Two more tries, then nothing until the next night. Logs one line |
| 401 or 403 | No more tries. A note for the owner |
| `stale_data`, `part_unavailable`, or `gaps` that name what it needs | Stores no values. Notes the gap |
| Answer does not fit the agreed shape | Drops the whole answer |
| Unknown `v1` field | Ignores it |
| Gap in the data | The value is unknown. Unknown never removes or changes a trade, as in `evaluation/ablation.py` |
| Several nights fail | A note for the owner. No stop of trading |

`integration/kaibo_client` tests these cases with a stand-in for kaibo and invented data. Kaibo itself has not been tested.

Test before stage 1: replay the same sessions in kaibo with the reader on, off, and returning damaged answers. The journals must be the same byte for byte.

## 6. What must be shown first

All five groups are needed. The numbers are fixed here, before the data exists. They are our proposal. The owner may make them stricter before the count starts, and nobody may loosen them afterwards.

**A. Events are right.** 200 events drawn at random after the start date, read by two readers apart from each other, at least one of them a person.

| Measure | Pass |
| --- | --- |
| Real events, correctly described | at least 90% (with 200 events the true value is then above about 85%) |
| Official actions found, from a separate list of at least 100 | at least 80% |
| Same event listed twice | at most 5% |
| `verification` label correct | at least 95% |

**B. Company links are right.** 200 links drawn at random, compared with the quoted document.

| Measure | Pass |
| --- | --- |
| `confirmed_direct` links correct | at least 95% |
| Any link with a wrong company or a missing source | at most 2% |

**C. The numbers say something about prices, on events that came after the freeze.** Only forecasts that `ledger.py` stored before the outcome count.

| Measure | Pass |
| --- | --- |
| Separate events, first sessions at least 5 sessions apart | at least 40 (about 200 sessions, so 10 months or more) |
| Rank correlation of the estimate with the 5-session abnormal return, average over events | above 0, one-sided p below 0.05, from calendar shifts that keep overlaps |
| Same, after taking out sector, size and kaibo's 90-session momentum score | above 0, p below 0.05 |
| Better than a plain baseline: country sales share or sector average alone | yes, on the same events |
| Result in each half of the period, and without the three largest events | same sign |
| Second implementation, written apart | same reading |

If C fails, the engine can still be useful for reading. It then never goes past stage 1.

**D. It runs.** 60 days in a row: at least 57 daily runs finish without a failed building step, no old data is served as fresh, no file breaks its schema, and 95% of answers take less than 300 ms.

**E. It adds something inside kaibo.** One hypothesis, written in `docs/prereg/` before the first look. Marks as in kaibo's own news test (`docs/prereg/preopen_negative_news_veto.md`): looks at 25 and 50 affected buys only to stop early, a final look at 100 affected buys or 24 months, an effect of at least 0.5% over 5 sessions, p below 0.05. If the test uses `config/ablation.yaml`, its own marks also apply: 63 trading days, 100 trades, 95th percentile, corrected for the number of rules. That tool was built for single trades with a stop. Check first that it suits the multi-day rule.

Kaibo keeps sessions from 1 January 2025 closed for research (`config/holdout.yaml`). Our own final test period from 2025 is closed too (`study/PLAN.md`). A test here must open neither by the back door.

## 7. Stages

| Stage | What | Who says yes | Way back |
| --- | --- | --- | --- |
| 0, now | Runs alone. Daily records, forecasts stored | nobody needed | - |
| 1 | Kaibo stores the data at night. Research only | the owner, after A, B and D | remove the source entry |
| 2 | Pre-registered test on kaibo's own past buys | the owner, after C | stop the test |
| 3 | Shadow: an opinion per buy is written down, nothing reads it | the owner, by a decision record in `docs/decisions/` | one switch, off by default |
| 4 | Only if E passes: a fixed rule that may lower or stop a buy | the owner, by a new decision record, a pull request and kaibo's own gate | the same switch |

At every stage: one pull request, the full test suite, a change outside 09:30 to 16:00 New York time, and no automatic step to the next stage. Four weeks in a row without passing D sends the link back one stage.

Stage 4 is not planned. It may never come. If it does, the rule is plain code with fixed numbers. It can lower or stop a buy. It cannot start a buy, make one larger, sell, or change a stop. Kaibo's limits run after it as they do today.

## 8. Record keeping

- This engine keeps every version of a document, every forecast with its time, and one line per run (`runs.jsonl`).
- Kaibo keeps each answer it stored: time received, `ETag`, `generated_at`, `model_version`, and the raw record.
- With these a person can answer later: what did kaibo know at that minute, from which version, and from which source?
- A correction is a new version. Old ones stay.

## 9. Why this engine has no trading authority

- Its usefulness for prices is not shown. The one finished price test missed its mark.
- It reads news that others write. Someone could plant a story. A path from a headline to an order would let them move the account.
- News is read by word rules from headlines. They misread some (`docs/scorecard.md`). Parts of the link tables were made with an AI reader (`docs/evaluation.md`), and kaibo's first rule is that such output never sets an order.
- Estimates are gross yearly amounts for a company, not price forecasts (`docs/impact.md`).
- Kaibo's results stay comparable only while its rule stays the same.
