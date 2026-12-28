"""The sentiment module: names, copies, history, figures, page files and API. No network and no real model."""

import json
import math
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from globalintel.sentiment import RULES, api, collect, figures, health, intake, keep, publish
from globalintel.sentiment import __main__ as cli
from globalintel.sentiment import db as store
from globalintel.sentiment.collect import Article, language_of
from globalintel.sentiment.figures import Day, Text
from globalintel.sentiment.mentions import assign
from globalintel.sentiment.names import Names
from globalintel.sentiment.tone import Tone

NOW = datetime(2026, 12, 28, 21, tzinfo=UTC)
NAMES = Names()


class FakeModel:
    """Says by a word in the text what the tone is."""
    version = "fake@1/fp32"

    def __init__(self):
        self.asked = []

    def read(self, texts):
        self.asked += texts
        return [Tone(.05, .05, .9) if "rises" in t else Tone(.8, .1, .1) if "falls" in t else Tone(.1, .8, .1) for t in texts]


def article(number, title, *, at=NOW, site="site.com", language="eng", organisations=(), sketch=None):
    return Article(f"https://{site}/{number}", site, title, language, at.isoformat(), at.isoformat(), list(organisations),
                   sketch if sketch is not None else [number * 100 + k for k in range(8)])


def slot(at, stream="english"):
    return f"{at:%Y%m%d%H%M%S}/{stream}"


def fill(db, files, **more):
    return intake.take(db, [(name, articles, "") for name, articles in files], backfilled=False, **more)


def full_days(db, days, end=NOW):
    """All 192 files of each day, so that coverage is full."""
    with db:
        for n in range(days):
            day = end.replace(hour=0) - timedelta(days=n)
            db.executemany("INSERT OR IGNORE INTO slot VALUES (?,'read',0,?)", [
                (slot(day + timedelta(minutes=15 * k), s), "x") for k in range(96) for s in ("english", "translated")])


@pytest.fixture
def home(tmp_path):
    """45 days of news on Apple: falls at first, then rises. Two texts a day on Boeing, one a week on Hasbro."""
    db = store.connect(tmp_path)
    full_days(db, 60)
    files = []
    for n in range(45):
        at, word = NOW - timedelta(days=n, hours=3), "rises" if n < 10 else "falls"
        found = [article(1000 * n + k, f"Apple stock {word} on day {n} says paper {k}", at=at, site=f"paper{k}.com") for k in range(6)]
        found += [article(1000 * n + 50 + k, f"Boeing opens plant {n} number {k}", at=at, site=f"plane{k}.com") for k in range(2)]
        if n % 5 == 0:
            found.append(article(1000 * n + 90, f"Hasbro stock rises after result {n}", at=at))
        files.append((slot(at), found))
    fill(db, files)
    intake.read_tones(db, FakeModel())
    db.close()
    return tmp_path


# ---------------------------------------------------------------- which company


@pytest.mark.parametrize(("title", "organisations", "tickers"), [
    ("Nvidia faces new export rules", [], {"NVDA"}),
    ("Apple pie wins prize at county fair", [], set()),
    ("Apple shares fall after iPhone sales miss", [], {"AAPL"}),
    ("Apple harvest is late this year in Normandy", [], set()),
    ("Ford recalls 56,000 cars", ["ford"], {"F"}),
    ("Harrison Ford returns to film", ["ford"], set()),
    ("Google (NASDAQ: GOOG) wins appeal", [], {"GOOGL"}),
    ("US suspends student visas for two countries", ["visa"], set()),
    ("Knights beat Wild at Xcel Energy Center", [], set()),
    ("Microsoft Azure outage hits airlines", [], {"MSFT"}),
])
def test_names_find_firms_and_leave_out_look_alikes(title, organisations, tickers):
    assert {f.ticker for f in NAMES.find(title, "eng", organisations)} == tickers


def test_one_headline_about_two_firms_gives_each_its_own_words():
    title = "Intel shares plunge on weak outlook while AMD shares rise to a record high"
    got = {m.found.ticker: m for m in assign(title, NAMES.find(title, "eng", []))}
    assert got["INTC"].use == got["AMD"].use == "about"
    assert "plunge" in got["INTC"].text and "plunge" not in got["AMD"].text


def test_a_headline_that_cannot_be_split_is_unsure_and_not_guessed():
    title = "Is Nvidia a better buy than Intel?"
    assert {m.use for m in assign(title, NAMES.find(title, "eng", []))} == {"unsure"}


def test_a_firm_that_only_gives_an_opinion_is_left_out():
    title = "Goldman Sachs raises price target on Tesla"
    got = {m.found.ticker: m.use for m in assign(title, NAMES.find(title, "eng", []))}
    assert got["GS"] == "voice" and got["TSLA"] == "about"


def test_the_language_is_corrected_from_the_words():
    assert language_of("Die Aktie von Nvidia ist nach dem Urteil auf ein Hoch gestiegen", "eng") == "deu"


def test_no_name_in_the_table_is_twice():
    names = [r["name"] for r in NAMES.rows]
    assert len(names) == len(set(names))
    assert NAMES.tickers <= set(intake.company_ids()) | {"GOOG", "FOX", "NWS"}


# ---------------------------------------------------------------- database


def test_migrations_run_once_and_a_newer_database_is_refused(tmp_path):
    db = store.connect(tmp_path)
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(store.steps()) == store.migrate(db)
    db.execute("PRAGMA user_version=99")
    with pytest.raises(RuntimeError, match="step 99"):
        store.migrate(db)


def test_a_broken_step_leaves_nothing_behind(tmp_path, monkeypatch):
    (tmp_path / "steps").mkdir()
    (tmp_path / "steps" / "0001_x.sql").write_text("CREATE TABLE a (b); CREATE TABLE nonsense (;")
    monkeypatch.setattr(store, "STEPS", tmp_path / "steps")
    with closing(sqlite3.connect(":memory:")) as db:
        with pytest.raises(sqlite3.Error):
            store.migrate(db)
        assert db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] == 0


@pytest.mark.parametrize("change", ["UPDATE article SET title='x'", "DELETE FROM article", "UPDATE tone SET label='neutral'",
                                    "UPDATE mention SET use='x'", "UPDATE snapshot SET score=1", "DELETE FROM snapshot"])
def test_history_cannot_be_changed(home, change):
    with closing(store.connect(home)) as db:
        figures.snapshots(db, FakeModel.version, ["2026-12-20"], intake.company_ids())
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(change)


def test_a_text_on_many_sites_is_one_text(tmp_path):
    with closing(store.connect(tmp_path)) as db:
        same = [1, 2, 3, 4, 5, 6, 7, 8]
        fill(db, [(slot(NOW), [article(1, "Nvidia wins large order", sketch=same), article(2, "Nvidia gets big order from bank", sketch=[1, 2, 3, 4, 5, 9, 10, 11]),
                               article(3, "Nvidia: wins large order!", sketch=[]), article(4, "Nvidia sued over patents", sketch=[1, 2, 20, 21])])])
        texts = [r[0] for r in db.execute("SELECT text_id FROM article ORDER BY id")]
    assert texts[0] == texts[1] == texts[2] != texts[3]


def test_the_same_article_is_stored_once_and_each_text_is_read_once(tmp_path):
    with closing(store.connect(tmp_path)) as db:
        file = [article(1, "Nvidia wins large order"), article(2, "Nvidia wins large order", site="other.com")]
        fill(db, [(slot(NOW), file)])
        fill(db, [(slot(NOW + timedelta(minutes=15)), file)])
        assert db.execute("SELECT count(*) FROM article").fetchone()[0] == 2
        model = FakeModel()
        intake.read_tones(db, model)
        intake.read_tones(db, model)
        assert model.asked == ["Nvidia wins large order"]


def test_a_stopped_run_goes_on_where_it_was(tmp_path):
    with closing(store.connect(tmp_path)) as db:
        def files():
            yield slot(NOW), [article(1, "Nvidia wins large order")], ""
            raise KeyboardInterrupt
        with pytest.raises(KeyboardInterrupt):
            intake.take(db, files(), backfilled=True, name="backfill")
        assert db.execute("SELECT count(*) FROM article").fetchone()[0] == 1
        assert "KeyboardInterrupt" in db.execute("SELECT error FROM job").fetchone()[0]
        assert [n for (n,) in db.execute("SELECT name FROM slot")] == [slot(NOW)]


def test_tones_are_saved_piece_by_piece(tmp_path):
    class Breaks(FakeModel):
        def read(self, texts):
            if self.asked:
                raise RuntimeError("out of memory")
            return super().read(texts)
    with closing(store.connect(tmp_path)) as db:
        fill(db, [(slot(NOW), [article(n, f"Nvidia wins order number {n}") for n in range(4)])])
        with pytest.raises(RuntimeError):
            intake.read_tones(db, Breaks(), piece=2)
        assert db.execute("SELECT count(*) FROM tone").fetchone()[0] == 2


def test_a_missing_file_is_asked_again_for_a_day_and_all_missing_is_an_error(tmp_path):
    with closing(store.connect(tmp_path)) as db:
        young, old = slot(datetime.now(UTC)), slot(NOW - timedelta(days=9000))
        intake.take(db, [(young, None, "x"), (old, None, "x"), (slot(NOW), [], "")], backfilled=False)
        assert dict(db.execute("SELECT name, state FROM slot")) == {old: "missing", slot(NOW): "read"}
        with pytest.raises(RuntimeError, match="None of the 1"):
            intake.take(db, [(young, None, "x")], backfilled=False)


def test_new_rules_add_records_beside_the_old(home, monkeypatch):
    monkeypatch.setattr(intake, "RULES", "names-2")
    with closing(store.connect(home)) as db:
        before = db.execute("SELECT count(*) FROM mention").fetchone()[0]
        intake.assign_again(db)
        assert dict(db.execute("SELECT rules, count(*) FROM mention GROUP BY 1")) == {RULES: before, "names-2": before}


def test_a_flag_is_kept_and_changes_no_reading(home):
    with closing(store.connect(home)) as db:
        url = db.execute("SELECT url FROM article WHERE title LIKE 'Apple%'").fetchone()[0]
        intake.flag(db, url, "AAPL", "neutral", "owner", "only a rumour")
        assert tuple(db.execute("SELECT was, should_be FROM flag").fetchone())[1] == "neutral"
        assert db.execute("SELECT label FROM reading WHERE url=? AND ticker='AAPL'", (url,)).fetchone()[0] != "neutral"
        with pytest.raises(ValueError, match="no reading"):
            intake.flag(db, "https://nowhere.com", "AAPL", "neutral", "owner")


# ---------------------------------------------------------------- arithmetic


def text(number, positive=0.0, negative=0.0, site=None, sure=1.0, day="2026-12-28"):
    return Text(number, day, site or f"s{number}.com", negative, 1 - positive - negative, positive, sure, 1)


FULL = {figures.back("2026-12-28", n): 1.0 for n in range(200)}


def test_too_few_texts_give_no_score_and_never_zero():
    few = {"2026-12-28": Day([text(n, positive=1) for n in range(4)])}
    got = figures.figures(few, "2026-12-28", FULL)
    assert got["score"] is None and got["score_error"] is None and got["window"] is None
    assert all(got[f"move_{n}"] is None for n in figures.MOVES) and got["week_texts"] == 4


def test_no_score_when_the_news_files_were_not_read():
    many = {"2026-12-28": Day([text(n, positive=1) for n in range(50)])}
    assert figures.week(many, "2026-12-28", {"2026-12-28": 1.0}).score is None


def test_a_quiet_company_gets_28_days_and_no_short_change():
    quiet = {figures.back("2026-12-28", 4 * n): Day([text(n, positive=1)]) for n in range(20)}
    got = figures.figures(quiet, "2026-12-28", FULL)
    assert (got["window"], got["window_texts"], got["week_texts"]) == (28, 7, 2)
    assert got["score"] == 1 and got["move_1"] is None and got["move_7"] is None and got["speed"] is None
    assert got["move_30"] == 0


def test_one_publisher_has_one_voice_a_day():
    loud = Day([text(n, positive=1, site="loud.com") for n in range(20)] + [text(100 + n, negative=1) for n in range(5)])
    assert figures.mean(loud.weights()) == pytest.approx((1 - 5) / 6)


def test_score_change_and_speed_by_hand():
    old, new = figures.back("2026-12-28", 7), "2026-12-28"
    days = {old: Day([text(n, negative=.5, day=old) for n in range(9)]), new: Day([text(50 + n, positive=.5) for n in range(9)])}
    got = figures.figures(days, new, FULL)
    assert (got["score"], got["move_7"]) == (.5, 1.0)
    error = math.sqrt((0 * 9 + .35 * 3) / 12 / 9)
    assert got["score_error"] == pytest.approx(error, abs=1e-4)
    assert got["speed"] == pytest.approx(1 / math.hypot(error, error), abs=1e-3)


def test_more_texts_make_the_error_smaller():
    def error(n):
        return figures.error([(1.0, 1.0 if k % 2 else -1.0) for k in range(n)])
    assert error(5) > error(20) > error(100) > 0


@pytest.mark.parametrize(("domain", "name"), [("www.finance.yahoo.com", "yahoo.com"), ("news.bbc.co.uk", "bbc.co.uk"), ("lemonde.fr", "lemonde.fr")])
def test_publisher(domain, name):
    assert figures.publisher(domain) == name


def test_snapshots_are_the_same_again_and_a_change_adds_a_revision(home):
    with closing(store.connect(home)) as db:
        ask = (FakeModel.version, ["2026-12-26", "2026-12-27"], intake.company_ids())
        first = figures.snapshots(db, *ask)
        assert first["rows_new"] == 6 and figures.snapshots(db, *ask)["rows_new"] == 0
        late = NOW - timedelta(days=1)
        fill(db, [(slot(late), [article(999_001, "Apple stock falls after late report", at=late)])])
        intake.read_tones(db, FakeModel())
        assert figures.snapshots(db, *ask)["rows_new"] == 1
        rows = db.execute("SELECT revision, week_texts, score FROM snapshot WHERE ticker='AAPL' AND day='2026-12-27' ORDER BY revision").fetchall()
        assert [r["revision"] for r in rows] == [1, 2] and rows[1]["week_texts"] == rows[0]["week_texts"] + 1
        assert rows[1]["score"] < rows[0]["score"]


# ---------------------------------------------------------------- the page's files


@pytest.fixture
def built(home):
    dates = pd.bdate_range("2026-10-01", "2026-12-24")
    table = pd.DataFrame([{"date": d, "ticker": t, "adj_close": 777.25 - n if t == "AAPL" else 333.5}
                          for n, d in enumerate(dates) for t in ("AAPL", "BA", "HAS")])
    table.to_parquet(home / "prices.parquet")
    with closing(store.connect(home)) as db:
        figures.snapshots(db, FakeModel.version, [figures.back("2026-12-27", n) for n in range(30)], intake.company_ids())
        publish.build(db, home, FakeModel.version, now=NOW, prices=home / "prices.parquet")
        health.write(db, home, FakeModel.version, [])
    return home


def test_every_company_is_there_and_one_without_news_has_no_score(built):
    body = json.loads((built / "out" / "overview.json").read_text())
    rows = {r[0]: r for r in body["companies"]}
    assert len(rows) == 503
    assert rows["AAPL"][4] > .7 and rows["AAPL"][14] == 7 and rows["HAS"][14] == 28
    assert rows["MMM"][4:7] == [None, None, "too few"] and rows["MMM"][12] is None
    assert body["market"]["score"] is None      # three companies are not "all companies"
    part = json.loads((built / "out" / "companies" / f"{rows['AAPL'][3]}.json").read_text())["AAPL"]
    assert len(part["line"]) == publish.HISTORY and part["line"][0][0] is None
    assert part["articles"][0][1].startswith("https://")


def test_no_share_price_is_in_the_public_files(built):
    public = "".join(p.read_text() for p in (built / "out").rglob("*.json"))
    assert "777.25" not in public and "333.5" not in public and "price" not in public.replace("says paper", "")
    private = json.loads((built / "private" / "prices.json").read_text())
    assert private["companies"]["AAPL"]["line"][0] == 777.25
    assert private["companies"]["AAPL"]["change_30"] < 0


def test_wording_and_price_apart_needs_a_clear_change():
    now, before = figures.Week(20, 9, .4, .05, 7, 20), figures.Week(20, 9, -.1, .05, 7, 20)
    assert publish.apart(now, before, -.08) == "wording better, share weaker"
    assert publish.apart(now, before, .08) is None
    assert publish.apart(figures.Week(2, 2, None, None), before, -.5) is None


def test_the_private_page_is_a_copy_and_the_public_files_stay(built, tmp_path):
    page = tmp_path / "page"
    page.mkdir()
    (page / "index.html").write_text("x")
    publish.private_page(built, page, tmp_path / "mine")
    assert json.loads((tmp_path / "mine" / "sentiment" / "overview.json").read_text())["private"] is True
    assert "private" not in json.loads((built / "out" / "overview.json").read_text())


def test_health_names_what_is_wrong(built):
    with closing(store.connect(built)) as db:
        assert health.state(db, FakeModel.version, now=NOW)["state"] == "good"
        late = health.state(db, FakeModel.version, ["collect"], now=NOW + timedelta(days=3))
    assert late["state"] == "problems"
    assert any("30 hours" in p for p in late["problems"]) and "collect failed in this run" in late["problems"]


def test_the_daily_run_keeps_the_old_figures_when_news_and_model_fail(built, monkeypatch, capsys, tmp_path):
    def broken(*_, **__):
        raise OSError("no network")
    monkeypatch.setattr(collect, "fetch", broken)
    assert cli.main(["--home", str(built), "daily", "--model", str(tmp_path / "none")]) == 1
    said = json.loads(capsys.readouterr().out)
    assert said["failed"] == ["collect", "model"] and said["site"]["companies"] == 503
    assert json.loads((built / "health.json").read_text())["state"] == "problems"


def test_two_runs_at_once_are_refused(home):
    with cli.alone(home), pytest.raises(SystemExit) as stop:
        cli.main(["--home", str(home), "migrate"])
    assert stop.value.code == 3


# ---------------------------------------------------------------- saving


def test_save_and_load_and_a_damaged_copy(home, tmp_path, monkeypatch):
    monkeypatch.setattr(keep, "PART", 20_000)
    shared, other = tmp_path / "shared", tmp_path / "other"
    about = keep.save(home, shared)
    assert keep.load(other, shared)["articles"] == about["articles"]
    assert len(about["files"]) > 1
    (shared / list(about["files"])[1]).write_bytes(b"damaged")
    with pytest.raises(SystemExit, match="damaged"):
        keep.load(tmp_path / "third", shared)


def test_a_smaller_database_never_replaces_the_saved_one(home, tmp_path):
    keep.save(home, tmp_path / "shared")
    store.connect(tmp_path / "empty").close()
    with pytest.raises(SystemExit, match="Nothing was saved"):
        keep.save(tmp_path / "empty", tmp_path / "shared")


# ---------------------------------------------------------------- API


@pytest.fixture
def client(built, tmp_path):
    keys = api.SentimentKeys(tmp_path / "keys.db", "development")
    app = TestClient(api.create_app(built, keys, api.Audit(tmp_path / "audit.log")))
    app.reader = {"Authorization": f"Bearer {keys.create('page', [api.READ])[1]}"}
    app.owner = {"Authorization": f"Bearer {keys.create('owner', [api.READ, api.PRICES])[1]}"}
    app.slow = {"Authorization": f"Bearer {keys.create('slow', [api.READ], per_minute=1)[1]}"}
    return app


def test_api_needs_a_key_but_health_does_not(client):
    assert client.get(f"{api.BASE}/overview").status_code == 401
    assert client.get(f"{api.BASE}/health").status_code == 200
    assert client.post(f"{api.BASE}/overview", headers=client.reader).status_code == 405


def test_api_company_history_and_articles(client):
    got = client.get(f"{api.BASE}/companies/aapl", headers=client.reader).json()
    assert got["data"]["ticker"] == "AAPL" and got["data"]["score"] > .7 and got["meta"]["model"] == FakeModel.version
    empty = client.get(f"{api.BASE}/companies/MMM", headers=client.reader).json()["data"]
    assert empty["score"] is None and empty["level"] == "too few"
    line = client.get(f"{api.BASE}/companies/AAPL/history?since=2026-12-01&until=2026-12-27", headers=client.reader).json()["data"]
    assert [r["day"] for r in line] == [f"2026-12-{d:02}" for d in range(1, 28)]
    rows = client.get(f"{api.BASE}/articles?ticker=AAPL&label=positive&source=paper1.com&since=2026-12-25", headers=client.reader).json()["data"]
    assert len(rows) == 4 and {r["source"] for r in rows} == {"paper1.com"} and rows[0]["url"].startswith("https://")


def test_api_pages_give_every_article_once(client):
    seen, cursor = [], ""
    while cursor is not None:
        body = client.get(f"{api.BASE}/articles?limit=100{cursor and '&cursor=' + cursor}", headers=client.reader).json()
        seen += [(r["article_id"], r["ticker"]) for r in body["data"]]
        cursor = body["page"]["next_cursor"]
    assert len(seen) == len(set(seen)) == 45 * 8 + 9


def test_api_lists_companies_with_filters_and_nulls_last(client):
    body = client.get(f"{api.BASE}/companies?sort=-score&limit=5", headers=client.reader).json()
    scores = [c["score"] for c in body["data"]]
    assert scores[2] is not None and scores[3:] == [None, None]
    more = client.get(f"{api.BASE}/companies?sort=-score&limit=5&cursor={body['page']['next_cursor']}", headers=client.reader)
    assert more.status_code == 200 and more.json()["data"][0]["ticker"] != body["data"][0]["ticker"]
    assert client.get(f"{api.BASE}/companies?sort=ticker&cursor={body['page']['next_cursor']}", headers=client.reader).status_code == 400


@pytest.mark.parametrize(("path", "status"), [
    ("/companies/ZZZZ", 404), ("/articles?label=angry", 400), ("/articles?wrong=1", 400), ("/articles?cursor=abc", 400),
    ("/articles?since=yesterday", 400), ("/articles?min_sureness=2", 400), ("/companies?limit=0", 400), ("/nothing", 404)])
def test_api_refuses_what_is_wrong(client, path, status):
    got = client.get(api.BASE + path, headers=client.reader)
    assert got.status_code == status and got.json()["error"]["message"]


def test_api_prices_are_for_the_owner_only(client):
    assert client.get(f"{api.BASE}/companies/AAPL/prices", headers=client.reader).status_code == 403
    got = client.get(f"{api.BASE}/companies/AAPL/prices", headers=client.owner).json()["data"]
    assert got["prices"][0] == 777.25


def test_api_says_304_and_limits(client):
    first = client.get(f"{api.BASE}/overview", headers=client.reader)
    assert client.get(f"{api.BASE}/overview", headers=client.reader | {"If-None-Match": first.headers["etag"]}).status_code == 304
    assert client.get(f"{api.BASE}/overview", headers=client.slow).status_code == 200
    limited = client.get(f"{api.BASE}/overview", headers=client.slow)
    assert limited.status_code == 429 and int(limited.headers["retry-after"]) > 0


def test_api_without_data_says_so(tmp_path):
    keys = api.SentimentKeys(tmp_path / "keys.db", "development")
    client = TestClient(api.create_app(tmp_path, keys, api.Audit(tmp_path / "a.log")))
    head = {"Authorization": f"Bearer {keys.create('page', [api.READ])[1]}"}
    got = client.get(f"{api.BASE}/overview", headers=head)
    assert got.status_code == 503 and got.json()["error"]["code"] == "no_data"
    assert client.get(f"{api.BASE}/health").json()["state"] == "no data"


def test_the_contract_file_is_up_to_date():
    assert api.CONTRACT.read_text(encoding="utf-8") == api.described()
