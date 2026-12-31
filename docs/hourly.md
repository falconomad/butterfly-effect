# The hourly news run

`.github/workflows/hourly.yml` runs on GitHub, without Claude and without any AI service. Standard
machines are free there for public repositories.

| | Hourly | Daily (`docs/daily-job.md`) |
| --- | --- | --- |
| News, events, scores, public page | yes | yes |
| Official lists, measures, company figures, trade and rate data | no, it takes those of the last daily run | yes |
| Share prices and what is made from them | no | yes, kept private |
| Private pages | no | yes |

## How it works

1. After the daily run `scripts/publish_seed.sh` writes the branch `engine-state`: about 30 MB, one commit,
   replaced each day. `src/globalintel/seed.py` lists what goes in. Share prices and lists of persons do not.
2. Each hour the run takes that state, or the state of the hour before if it began from the same daily run.
   That one is in the cache of GitHub.
3. `scripts/hourly.sh` collects the news since then, builds events and scores and makes the page.
4. `scripts/publish_dashboard.sh` commits the folder `dashboard/`, and Vercel shows it. One commit is some
   10 to 60 KB.

The model of meaning (`docs/reader.md`) is made in the first run and then kept in the cache.

`src/globalintel/freshness.py` then compares the reports of the last day with the seven days before, in all, per
language and per subject. Less than a third of the usual number is an alarm. It is in `freshness.json`, in the API at
`/freshness` and in `about.json` of the page. The check was added after technology news had been lost without any error.

## Good to know

- GitHub may start a planned run late or leave one out. The next one fetches what was missed.
- GitHub switches planned runs off after 60 days without a commit in the repo. The page commits prevent that.
- To stop it: Actions, "Hourly news", the menu with three dots, "Disable workflow".
- If it fails, the page stays as it was.
