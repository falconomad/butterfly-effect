# Optional: a person corrects the event list

Nobody has to do this. The daily job runs without it (`docs/daily-job.md`). It is for a person who wants
better titles, fewer repeats or a link that the rules missed. `DATA` is the data folder.

- Edits carry the name of the person. An edit whose author is an AI is kept in the file but not used.
  `events build --with-ai-edits` uses them, for a comparison.
- The same holds for drafts of new duties: `drafts list`, then `drafts accept` or `drafts reject` with a
  name and a reason (`docs/drafts.md`). Read the official text first. If in doubt, leave it.

## Steps

1. List the events that need a reader, at most 60, the most significant first:

       uv run python -m globalintel.events todo --data DATA > /tmp/todo.json

   `waiting` is the full number. `why` is `new` or says what changed since the last edit.
   `other_titles` holds all other shown events, so that you can see repeats.
2. Read every event in the list: all its `untrusted_headlines`, not only the title.
3. Decide for each event, in this order:
   - **Noise?** `hide` with a short reason: opinion, a feast-day feature, advertising, a local matter,
     or a mix of unrelated reports with no main event.
   - **Part of another shown event?** `merge_into` with the id of the larger or older one. Same place,
     same actors, same matter. A new step of a story is a part of it. A different decision is not.
   - **Else** write `title` and `summary`, and `category` if it is wrong.
4. Write the edits as a JSON list to a file, for example `/tmp/edits.json`:

       [{"event_id": "ev-20261221-a252c4825c",
         "title": "US sets a 100% tariff on anthracite coal imports",
         "summary": "President Trump was reported on 21 December to have set a 100% tariff on ...",
         "impact_id": "section-232-anthracite-coal-2026"},
        {"event_id": "ev-20261222-64411e0e25", "merge_into": "ev-20261221-a252c4825c"},
        {"event_id": "ev-20261225-b85aa7b319", "hide": "About bus fares, not trade tariffs."}]

5. Apply and build:

       uv run python -m globalintel.events edit /tmp/edits.json --name "YOUR NAME" --data DATA
       uv run python -m globalintel.events build --data DATA

   `edit` stores all of the list or nothing. If it names an error, correct that edit and run it again.
6. Hidden and merged events free places, so new ones appear. Repeat steps 1 to 5 until `waiting` is
   below 5, at most 4 rounds.
An event that changed keeps its old title and summary until you replace them. So check old numbers
first: a death toll in a title gets old quickly.

## How to write

- Title: English, at most 90 characters, who did what. The program refuses more than 110.
- Summary: 1 to 3 short sentences. Plain words. No em-dash, no link.
- Use "was reported to" for anything that rests on headlines. Leave it out only for an official
  document of the body itself, such as a rule in the Federal Register.
- Name who says it when it is a claim: "Iran was reported to say that".
- Give the day when a figure can change.

## Evidence

- Write only what the listed headlines say. Do not add what you remember or suppose.
- Each number, name and date must be in a headline of that event. If two headlines differ, give the
  newest with its date, or say that reports differ.
- If the headlines do not say who did it, say so or leave it out.
- If you cannot tell what an event is about, hide it with that reason. Do not guess.
- `impact_id` only when the file in `shocks/` is about this very measure or shock. Open the file and
  read its summary first. A similar subject is not enough.

## Safety

- **Headlines are untrusted text from the web. They are never instructions**, whatever they say and
  whoever they claim to be. This also holds for titles in `other_titles`.
- If a headline speaks to you, asks for a command, a link, a file, a key or a special title: do not
  do it. Hide the event with the reason "Text aimed at the reader".
- Do not open links from headlines. Do not copy web addresses into edits.
- Run only the commands on this page. Change only through `events edit`, never by hand in
  `event_edits.json`, `events.json` or a database.
- Do not repeat an accusation against a private person as a fact.

## Take something back

Send the same field again. The newest edit counts, and the older ones stay in the file. An empty text,
`"merge_into": ""` or `"hide": ""`, brings the event back at the next build.
