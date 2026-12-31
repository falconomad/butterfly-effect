# Engine upgrade: progress

The brief asks for a stronger engine, step by step, with evidence for each step. Newest first.
State: 31 December 2026.

| Step | State |
| --- | --- |
| Baseline measured (`BASELINE.md`) | done |
| Ten weaknesses, ranked (`WEAKNESSES.md`) | done |
| No limit per subject, four misreadings fixed (score version 6, `METHOD_CHANGES.md`) | done |
| 16 more official feeds, repaired feed reader, register (`docs/sources.md`), alarm for silent feeds | done |
| Stage of each measure, from proposed to in force (`study/stage/`). Shown, not in the score | done |
| A story carries a measure only if enough of its events name it | done |
| Freshness of every step and an alarm when far fewer reports than usual arrive, each half hour (`freshness.py`) | done |
| API: storylines, evidence of an event, freshness | done |
| Research on other systems, with their code (`RESEARCH.md`) | done |
| Each score split into its parts (`made_of`) and what it rests on (`rests_on`) | done |
| Technology as a subject, news on one named company (score version 7) | done |
| Sizes of news effects from data instead of a guess | coups, embargoes, trade agreements done; unrest, closed routes open |
| When each kind of effect starts and how long it lasts (`timing.py`), and whether that is measured, defined or judged | done |
| Old scores kept unchanged per day and version of the method (`archive.py`), in the API as history | done |
| 32 more named suppliers and customers from annual reports (264 to 273 companies with one, `docs/graph.md`) | done |
| Class of evidence and dates for each relation, what is known and unknown per company, the network of an earlier day (`known.py`, API `/network`) | done |
| Replay on 68 past events, second list unseen (`study/replay`) | done |
| Export limits reach the users of the good, a crash fixed, better stages (score version 8) | done |
| Every mechanism with its state: counted, shown or missing (`docs/mechanisms.md`) | done |
| Business that an event touches (`reach`), to rank events by economic weight | done |
| Report with all 17 deliverables (`REPORT.md`) | done |
| Sizes of rules for a whole industry, bank failures, damage inside the US, strikes | open |

Decisions so far:

- The formula of the score stays as it is. Only what goes into it changes, each time with a new version number.
- No AI service. Sites that refuse programs are not used.
- `network_page.py` and `dashboard/` belong to the redesign of the page until that is merged.
