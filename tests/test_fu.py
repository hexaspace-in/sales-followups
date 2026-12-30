from datetime import date

import pytest

from sales_followups import FollowUpError, follow_up_list, lead_due, log_outcome, proposal_due, quote_due, to_date, visit_due, whatsapp_link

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



def test_move_automatic_dates_across_sunday_and_consecutive_holidays():
    holidays = {date(2026, 12, 14), date(2026, 12, 15)}
    next_open = date(2026, 12, 16)
    assert quote_due({"sent_at": "2026-12-11"}, T, holidays=holidays)[0] == next_open
    assert proposal_due({"status": "changes_requested", "updated_at": "2026-12-13"},
                        T, holidays=holidays)[0] == next_open
    assert visit_due({"status": "requested", "created_at": "2026-12-13"}, holidays=holidays)[0] == next_open
    assert lead_due({"created_at": "2026-12-12T20:00:00Z"})[0] == date(2026, 12, 14)
    assert lead_due({})[0] is None


def test_calendar_options_leave_explicit_dates_alone():
    sunday = date(2026, 12, 13)
    assert lead_due({"created_at": "2026-12-13"}, skip_sunday=False)[0] == sunday
    assert lead_due({"created_at": "2026-12-12"}, skip_sunday=False,
                    holidays={date(2026, 12, 12)})[0] == sunday
    manual = {"follow_up": {"due": "2026-12-13", "reason": "Agreed"}}
    assert quote_due(manual, T, holidays={sunday}) == (sunday, "Agreed", False)
    assert lead_due(manual, holidays={sunday}) == (sunday, "Agreed", False)
    assert visit_due({"status": "booked", "date": "2026-12-13"}, holidays={sunday})[0] == sunday


def test_list_moves_expiry_reminder_before_bucketing():
    quote = {"kind": "quote", "sent_at": "2026-12-12", "valid_until": "2026-12-16"}
    result = follow_up_list([quote], date(2026, 12, 13), holidays={date(2026, 12, 14)})
    assert not result["today"]
    reminder, = result["upcoming"]
    assert reminder["due"] == "2026-12-15"
    assert reminder["auto"] and "expires" in reminder["reason"]
