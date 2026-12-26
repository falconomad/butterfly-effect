import sqlite3
from datetime import date

import httpx
import pytest

from globalintel.http import Client
from globalintel.sources import federal_register as fr
from globalintel.store import Document, Store


def doc(title="A", key="1"):
    return Document("s", key, "https://x", title, "2020-01-02", {"title": title})


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.db")


def test_same_document_is_stored_once_and_a_change_adds_a_version(store):
    assert store.add(doc(), backfilled=False)
    assert not store.add(doc(), backfilled=False)
    assert store.add(doc("B"), backfilled=False)
    assert [r["version"] for r in store.db.execute("SELECT version FROM document")] == [1, 2]
    assert [r["title"] for r in store.latest()] == ["B"]


@pytest.mark.parametrize("sql", ["UPDATE document SET title='x'", "DELETE FROM document"])
def test_documents_cannot_be_changed_or_deleted(store, sql):
    store.add(doc(), backfilled=False)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        store.db.execute(sql)


def test_a_failed_run_is_logged(store):
    def docs():
        yield doc()
        raise ValueError("source broke")

    with pytest.raises(ValueError):
        store.run("job", docs(), backfilled=False)
    row = store.db.execute("SELECT * FROM job_run").fetchone()
    assert (row["seen"], row["added"], row["error"]) == (1, 1, "ValueError: source broke")


def server(per_day, lie=0):
    """A stand-in for the API with per_day documents on each day, 1,000 to a page."""
    def handle(request):
        q = request.url.params
        lo = date.fromisoformat(q["conditions[publication_date][gte]"])
        hi = date.fromisoformat(q["conditions[publication_date][lte]"])
        rows = [
            {"document_number": f"{o}-{i}", "html_url": "u", "title": "t",
             "publication_date": date.fromordinal(o).isoformat()}
            for o in range(lo.toordinal(), hi.toordinal() + 1) for i in range(per_day)
        ]
        page = int(q.get("page", 1))
        body = {"count": len(rows) + lie, "results": rows[(page - 1) * 1000: page * 1000]}
        if page * 1000 < len(rows):
            body["next_page_url"] = str(request.url.copy_set_param("page", page + 1))
        return httpx.Response(200, json=body)
    return Client(spacing=0, transport=httpx.MockTransport(handle))


def test_ranges_over_the_limit_are_split_without_loss_or_repeats():
    keys = [d.source_key for d in fr.fetch(server(700), date(2020, 1, 1), date(2020, 1, 10), [])]
    assert len(keys) == len(set(keys)) == 7000


def test_a_day_over_the_limit_and_a_short_answer_are_errors():
    with pytest.raises(RuntimeError, match="cannot list"):
        list(fr.fetch(server(2500), date(2020, 1, 1), date(2020, 1, 1), []))
    with pytest.raises(RuntimeError, match="returned"):
        list(fr.fetch(server(3, lie=1), date(2020, 1, 1), date(2020, 1, 1), []))
