import gzip
import json
from datetime import UTC, datetime

import httpx

from globalintel.events_collect import index
from globalintel.http import Client
from globalintel.readings import Stories
from globalintel.sources import article_text
from globalintel.store import Document, Store

URL = "https://example.org/cuba"
ROWS = [
    {"pre": "The United States military", "verb": "launched", "post": "strikes on Cuba overnight killing dozens",
     "urls": [{"url": URL, "title": "x"}, {"url": "https://example.org/other", "title": "y"}]},
    {"pre": "", "verb": "is", "post": "", "urls": [{"url": URL, "title": "x"}]},
]


def test_only_what_the_text_tells_is_stored(tmp_path):
    body = gzip.compress("\n".join([*map(json.dumps, ROWS), '{"urls" broken']).encode())

    def answer(request):
        return httpx.Response(200, content=body) if "0100.grg" in request.url.path else httpx.Response(404)

    store, db = Store(tmp_path / "engine.db"), index(tmp_path)
    at = datetime(2026, 12, 28, 12, tzinfo=UTC)
    store.run("t", [Document(source="gdelt", source_key=URL, url=URL, title="US strikes Cuba",
                             published_at=at.isoformat(), payload={"language": "en"})], backfilled=False)
    client = Client(spacing=0, transport=httpx.MockTransport(answer))
    told = article_text.collect(store, db, client, at, at)
    assert told == {"files_read": 1, "files_missing": 1, "pages": 1}
    assert article_text.told(db) == {URL: {("CU", "force")}}
    held = " ".join(str(v) for row in db.execute("SELECT * FROM article_text") for v in row)
    assert "dozens" not in held
    again = article_text.collect(store, db, client, at, at)
    assert again["files_read"] == 0


def test_text_confirms_and_never_adds():
    stories, title = Stories(), "Trump announces US military strike against Cuba's drone-building operation and threatens more"
    alone = stories.story([title])["touches"][0]
    stories.confirmed[title] = {("CU", "force"), ("MX", "force")}
    told = stories.story([title])["touches"]
    assert [t["country"] for t in told] == ["CU"]
    assert told[0]["sure"] >= max(0.9, alone["sure"]) and told[0]["text_confirms"] == 1
    assert alone["text_confirms"] == 0
