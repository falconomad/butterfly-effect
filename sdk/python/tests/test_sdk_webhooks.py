"""Webhooks: only a real, recent and new message passes."""

import json

import pytest

from kaibo_intel_client.webhooks import DuplicateEvent, SeenIds, WebhookError, sign, verify

NOW, SECRET = 1_800_000_000, "test-secret"
BODY = json.dumps({"event_id": "evt-1", "type": "assessment.changed", "text": "é"},
                  ensure_ascii=False).encode()


def headers(body=BODY, secret=SECRET, at=NOW, delivery="dlv-1", **change):
    return {"X-Kaibo-Intel-Event-Id": "evt-1", "X-Kaibo-Intel-Delivery-Id": delivery, "X-Kaibo-Intel-Timestamp": str(at),
            "X-Kaibo-Intel-Schema-Version": "1", "X-Kaibo-Intel-Signature": sign(secret, at, delivery, body)
            } | {k.replace("_", "-"): v for k, v in change.items()}


def test_the_signature_is_the_documented_one():
    # Worked out apart from the code: printf '1800000000.dlv-1.{}' | openssl dgst -sha256 -hmac ...
    assert sign(SECRET, NOW, "dlv-1", b"{}") == (
        "v1=b0c420403618b23a21dcc4c1ea528ca5bb42132bdac535d7afbe3c67f6180a79")


def test_a_good_message_passes():
    event = verify(headers(), BODY, SECRET, NOW)
    assert (event.event_id, event.payload["text"]) == ("evt-1", "é")
    lower = {k.lower(): v for k, v in headers().items()}
    assert verify(lower, BODY, [SECRET], NOW + 300).delivery_id == "dlv-1"


def test_both_secrets_work_during_a_change():
    both = headers()["X-Kaibo-Intel-Signature"] + ", " + sign("new", NOW, "dlv-1", BODY)
    assert verify(headers(X_Kaibo_Intel_Signature=both), BODY, "new", NOW)
    assert verify(headers(), BODY, ["new", SECRET], NOW)


@pytest.mark.parametrize("change", [
    {"X_Kaibo_Intel_Signature": "v1=" + "0" * 64}, {"X_Kaibo_Intel_Signature": "é"}, {"X_Kaibo_Intel_Signature": ""},
    {"X_Kaibo_Intel_Signature": "v2=" + sign(SECRET, NOW, "dlv-1", BODY)[3:]},
    {"X_Kaibo_Intel_Timestamp": str(NOW + 1)}, {"X_Kaibo_Intel_Timestamp": "now"}, {"X_Kaibo_Intel_Timestamp": "-1"},
    {"X_Kaibo_Intel_Delivery_Id": "dlv-2"}, {"X_Kaibo_Intel_Delivery_Id": "a.b"}, {"X_Kaibo_Intel_Event_Id": ""},
    {"X_Kaibo_Intel_Event_Id": "evt-2"}, {"X_Kaibo_Intel_Event_Id": "a.b"}, {"X_Kaibo_Intel_Schema_Version": "2"}])
def test_a_changed_header_is_refused(change):
    with pytest.raises(WebhookError):
        verify(headers(**change), BODY, SECRET, NOW)


def test_a_changed_body_a_wrong_secret_and_an_old_message_are_refused():
    for args in ((headers(), BODY + b" ", SECRET, NOW), (headers(), BODY, "other", NOW),
                 (headers(), BODY, SECRET, NOW + 301), (headers(), BODY, SECRET, NOW - 301),
                 (headers(b"[]"), b"[]", SECRET, NOW), (headers(b"{"), b"{", SECRET, NOW)):
        with pytest.raises(WebhookError):
            verify(*args)
    with pytest.raises(ValueError, match="secret"):
        verify(headers(), BODY, [], NOW)
    with pytest.raises(ValueError, match="secret"):
        verify(headers(secret=""), BODY, "", NOW)
    with pytest.raises(TypeError):
        verify(headers(), BODY.decode(), SECRET, NOW)


@pytest.mark.parametrize("body", [b"{}", b'{"event_id": null}', b'{"event_id": ["evt-1"]}',
                                  b'{"event_id": "evt-2"}'])
def test_the_event_id_must_be_the_one_in_the_signed_body(body):
    seen = SeenIds()
    with pytest.raises(WebhookError, match="event id"):
        verify(headers(body), body, SECRET, NOW, seen)
    assert not seen("evt-1")


def test_the_same_event_is_accepted_once():
    seen = SeenIds()
    event = verify(headers(), BODY, SECRET, NOW, seen)
    with pytest.raises(DuplicateEvent):  # a new delivery of the same event
        verify(headers(delivery="dlv-2"), BODY, SECRET, NOW, seen)
    seen.forget(event)
    assert verify(headers(), BODY, SECRET, NOW, seen)


def test_a_wrong_message_does_not_mark_the_event_as_seen():
    seen = SeenIds()
    with pytest.raises(WebhookError):
        verify(headers(secret="other"), BODY, SECRET, NOW, seen)
    assert verify(headers(), BODY, SECRET, NOW, seen)


def test_the_memory_has_an_end():
    clock = {"t": 0.0}
    seen = SeenIds(days=1, most=3, clock=lambda: clock["t"])
    assert [seen(x) for x in "aab"] == [False, True, False]
    clock["t"] = 90_000
    assert not seen("a")
    for x in "bcdefg":
        seen(x)
    assert len(seen._ids) <= 3
