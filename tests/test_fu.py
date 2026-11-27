from datetime import date

import pytest

from sales_followups import FollowUpError, follow_up_list, log_outcome, quote_due, to_date, whatsapp_link

T = date(2026, 12, 10)


def test_quote_rules():
    assert quote_due({"sent_at": "2026-12-09"}, T)[0] == date(2026, 12, 11)
    due, reason, _ = quote_due({"sent_at": "2026-12-09", "valid_until": "2026-12-12"}, T)
    assert due == date(2026, 12, 9) and "expires" in reason
    assert quote_due({"sent_at": "2026-12-09", "follow_up": {"due": "2026-12-20"}}, T)[2] is False


def test_list_buckets():
    items = [{"kind": "lead", "id": 1, "created_at": "2026-12-08T10:00:00Z"},
             {"kind": "visit", "id": 2, "status": "booked", "date": "2026-12-10"},
             {"kind": "quote", "id": 3, "sent_at": "2026-12-12"}]
    out = follow_up_list(items, T)
    assert [x["id"] for x in out["overdue"]] == [1] and [x["id"] for x in out["today"]] == [2]
    assert [x["id"] for x in out["upcoming"]] == [3]


def test_log_outcome():
    d = log_outcome({"id": 1}, "call_back", "2026-12-15", today=T)
    assert d["follow_up"]["due"] == "2026-12-15" and len(d["follow_log"]) == 1
    with pytest.raises(FollowUpError):
        log_outcome({"id": 1}, "not_interested", None, today=T)
    assert log_outcome({"id": 1}, "not_interested", None, lost_reason="Budget too low", today=T)["status"] == "lost"
    with pytest.raises(FollowUpError):
        log_outcome({"id": 1}, "interested", "2026-12-01", today=T)


def test_helpers():
    assert to_date("2026-12-09T20:00:00Z") == date(2026, 12, 10)       # IST is next day
    assert whatsapp_link("00000 01234", "Hi") == "https://wa.me/910000001234?text=Hi"
