-- Market sentiment. Its own database, so that nothing here can touch the engine's tables.
-- Rows are only added. A new model, new rules or late news add rows beside the old ones.

CREATE TABLE slot (                     -- GDELT files that were read, or that never came
    name TEXT PRIMARY KEY, state TEXT NOT NULL CHECK (state IN ('read', 'missing')),
    kept INTEGER NOT NULL, read_at TEXT NOT NULL) WITHOUT ROWID;

CREATE TABLE article (
    id INTEGER PRIMARY KEY, url TEXT NOT NULL UNIQUE, domain TEXT NOT NULL, title TEXT NOT NULL,
    language TEXT NOT NULL,             -- two letters
    published_at TEXT NOT NULL, seen_at TEXT NOT NULL, received_at TEXT NOT NULL,
    backfilled INTEGER NOT NULL,        -- 1: loaded later from the archive
    day TEXT NOT NULL,                  -- UTC day of published_at
    text_id INTEGER NOT NULL,           -- the first article with the same text; its own id if it is the first
    title_key INTEGER NOT NULL, sketch TEXT NOT NULL, organisations TEXT NOT NULL);
CREATE INDEX article_day ON article (day, id);
CREATE INDEX article_seen ON article (seen_at);
CREATE INDEX article_text ON article (text_id);

CREATE TABLE mention (                  -- one row for each company in a headline
    article_id INTEGER NOT NULL REFERENCES article (id), ticker TEXT NOT NULL, rules TEXT NOT NULL,
    company_id TEXT NOT NULL,           -- CIK, the number of the company at the US SEC
    name TEXT NOT NULL, proof TEXT NOT NULL,
    use TEXT NOT NULL,                  -- about, unsure, or why it does not count
    said TEXT,                          -- the words whose tone counts for this company
    said_key INTEGER, sure REAL NOT NULL, why TEXT NOT NULL, decided_at TEXT NOT NULL,
    PRIMARY KEY (article_id, ticker, rules)) WITHOUT ROWID;
CREATE INDEX mention_firm ON mention (ticker, rules, article_id);
CREATE INDEX mention_said ON mention (said_key) WHERE said_key IS NOT NULL;

CREATE TABLE tone (                     -- one row for each text and model, so no text is read twice
    said_key INTEGER NOT NULL, model TEXT NOT NULL,
    negative REAL NOT NULL, neutral REAL NOT NULL, positive REAL NOT NULL,
    label TEXT NOT NULL CHECK (label IN ('negative', 'neutral', 'positive')), read_at TEXT NOT NULL,
    PRIMARY KEY (said_key, model), CHECK (abs(negative + neutral + positive - 1) < 0.001)) WITHOUT ROWID;

CREATE TABLE snapshot (                 -- one company on one finished day. A later count adds a revision
    ticker TEXT NOT NULL, day TEXT NOT NULL, model TEXT NOT NULL, rules TEXT NOT NULL,
    figures TEXT NOT NULL, revision INTEGER NOT NULL, made_at TEXT NOT NULL,
    company_id TEXT NOT NULL,
    positive INTEGER NOT NULL, negative INTEGER NOT NULL, neutral INTEGER NOT NULL,
    texts INTEGER NOT NULL, articles INTEGER NOT NULL, unsure INTEGER NOT NULL,
    average REAL, weighted REAL,        -- of this day. NULL when there was nothing to read
    week_texts INTEGER NOT NULL, week_publishers INTEGER NOT NULL,
    score REAL, score_error REAL,       -- NULL with too few texts
    window INTEGER, window_texts INTEGER NOT NULL,    -- days that the score covers, 7 or 28, and the texts in them
    move_1 REAL, move_7 REAL, move_30 REAL, move_90 REAL, speed REAL,
    publishers INTEGER NOT NULL, coverage REAL NOT NULL,
    PRIMARY KEY (ticker, day, model, rules, figures, revision)) WITHOUT ROWID;
CREATE INDEX snapshot_day ON snapshot (day, ticker);

CREATE TABLE flag (                     -- a person says that a reading is wrong. Never used to teach by itself
    id INTEGER PRIMARY KEY, article_id INTEGER NOT NULL REFERENCES article (id), ticker TEXT NOT NULL,
    model TEXT NOT NULL, was TEXT NOT NULL,
    should_be TEXT NOT NULL CHECK (should_be IN ('negative', 'neutral', 'positive', 'not about it')),
    note TEXT, said_by TEXT NOT NULL, said_at TEXT NOT NULL);

CREATE TABLE job (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, begun_at TEXT NOT NULL, ended_at TEXT,
    seen INTEGER, added INTEGER, error TEXT);

CREATE VIEW reading AS                  -- the record of an article for a company, as the brief lists it
    SELECT a.id AS article_id, a.url, m.ticker, m.company_id, a.title, a.language, a.domain, a.day,
           a.published_at, a.text_id, a.backfilled, m.use, m.said, m.sure, m.why, m.proof, m.rules,
           t.label, t.positive, t.negative, t.neutral, t.model, t.read_at
    FROM mention m JOIN article a ON a.id = m.article_id
    LEFT JOIN tone t ON t.said_key = m.said_key;

CREATE TRIGGER article_kept BEFORE DELETE ON article BEGIN SELECT RAISE(ABORT, 'articles are kept'); END;
CREATE TRIGGER article_fixed BEFORE UPDATE ON article BEGIN SELECT RAISE(ABORT, 'articles do not change'); END;
CREATE TRIGGER mention_fixed BEFORE UPDATE ON mention BEGIN SELECT RAISE(ABORT, 'mentions do not change'); END;
CREATE TRIGGER tone_fixed BEFORE UPDATE ON tone BEGIN SELECT RAISE(ABORT, 'readings do not change'); END;
CREATE TRIGGER snapshot_fixed BEFORE UPDATE ON snapshot BEGIN SELECT RAISE(ABORT, 'snapshots do not change'); END;
CREATE TRIGGER snapshot_kept BEFORE DELETE ON snapshot BEGIN SELECT RAISE(ABORT, 'snapshots are kept'); END;
