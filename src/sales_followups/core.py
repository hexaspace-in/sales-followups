"""Sales follow-up rules: when to chase each lead, quote, proposal and visit, and the Overdue / Today / Next 7 days list.

Automatic first dates (a person can always set their own):
* new lead or visit request: call the same day it came in
* quote or proposal sent: follow up 2 days after sending
* quote or proposal expiring within 3 days: call, unless a call was already logged in that window
* proposal where the client asked for changes: reply now
Marking a follow-up done needs an outcome and a next date; "not interested" closes it as lost with a reason.
Automatic reminders roll forward past Sundays and optional holidays after calculating the calendar date.
Dates are calendar days in the business's time zone (default Asia/Kolkata).
"""
from datetime import date, datetime, timedelta
from typing import AbstractSet, List, Optional, Tuple
from urllib.parse import quote as urlq
from zoneinfo import ZoneInfo

OUTCOMES = {"interested": "Spoke: interested", "no_answer": "No answer", "call_back": "Asked to call back",
            "visit_booked": "Visit or measurement booked", "not_interested": "Not interested (close as lost)"}
QUOTE_FIRST_DAYS = 2
EXPIRY_WINDOW = 3
MAX_AHEAD = 120
Due = Tuple[Optional[date], str, bool]   # (due date, reason, set automatically?)


class FollowUpError(ValueError):
    pass


def to_date(iso: Optional[str], tz: str = "Asia/Kolkata") -> Optional[date]:
    """ISO timestamp or YYYY-MM-DD -> the calendar date in tz."""
    if not iso:
        return None
    try:
        if len(iso) == 10:
            return date.fromisoformat(iso)
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return (dt if dt.tzinfo else dt.replace(tzinfo=ZoneInfo("UTC"))).astimezone(ZoneInfo(tz)).date()
    except ValueError:
        return None


def _last_log(doc: dict) -> Optional[date]:
    log = doc.get("follow_log") or []
    return to_date(log[-1]["at"]) if log else None


def _working_day(due: Optional[date], holidays: Optional[AbstractSet[date]], skip_sunday: bool) -> Optional[date]:
    while due is not None and ((skip_sunday and due.weekday() == 6) or (holidays and due in holidays)):
        due += timedelta(days=1)
    return due


def lead_due(lead: dict, *, holidays: Optional[AbstractSet[date]] = None, skip_sunday: bool = True) -> Due:
    fu = lead.get("follow_up") or {}
    if fu.get("due"):
        return to_date(fu["due"]), fu.get("reason") or "Follow up", False
    return _working_day(to_date(lead.get("created_at")), holidays, skip_sunday), "New lead: call today", True


def _sent_doc_due(doc: dict, what: str, today: date,
                  holidays: Optional[AbstractSet[date]], skip_sunday: bool) -> Due:
    fu = doc.get("follow_up") or {}
    if fu.get("due"):
        return to_date(fu["due"]), fu.get("reason") or f"Follow up on the {what}", False
    if doc.get("status") == "changes_requested":
        due = to_date(doc.get("updated_at")) or today
        return _working_day(due, holidays, skip_sunday), "Client asked for changes: reply", True
    sent = to_date(doc.get("sent_at")) or to_date(doc.get("updated_at"))
    due, reason = (sent + timedelta(days=QUOTE_FIRST_DAYS) if sent else today), f"{what.capitalize()} sent 2 days ago: follow up"
    exp = to_date(doc.get("valid_until"))
    if exp:
        window = exp - timedelta(days=EXPIRY_WINDOW)
        last = _last_log(doc)
        if (last is None or last < window) and window < due:
            due, reason = window, f"{what.capitalize()} expires on {exp.strftime('%d %b')}: call"
    return _working_day(due, holidays, skip_sunday), reason, True


def quote_due(q: dict, today: Optional[date] = None, *,
              holidays: Optional[AbstractSet[date]] = None, skip_sunday: bool = True) -> Due:
    return _sent_doc_due(q, "quote", today or date.today(), holidays, skip_sunday)


def proposal_due(p: dict, today: Optional[date] = None, *,
                 holidays: Optional[AbstractSet[date]] = None, skip_sunday: bool = True) -> Due:
    return _sent_doc_due(p, "proposal", today or date.today(), holidays, skip_sunday)


def visit_due(v: dict, *, holidays: Optional[AbstractSet[date]] = None, skip_sunday: bool = True) -> Due:
    if v["status"] == "requested":
        return _working_day(to_date(v.get("created_at")), holidays, skip_sunday), "Visit request: call to confirm", True
    return to_date(v.get("date")), f"Visit ({v.get('slot_label') or 'booked'})", True


def bucket(due: Optional[date], today: date) -> str:
    """overdue | today | upcoming (next 7 days) | later | none"""
    if due is None:
        return "none"
    if due < today:
        return "overdue"
    if due == today:
        return "today"
    return "upcoming" if due <= today + timedelta(days=7) else "later"


def follow_up_list(items: List[dict], today: Optional[date] = None, *,
                   holidays: Optional[AbstractSet[date]] = None, skip_sunday: bool = True) -> dict:
    """items: [{"kind": "lead"|"quote"|"proposal"|"visit", ...doc}]. Returns {"overdue": [...], "today": [...], "upcoming": [...]}."""
    t = today or date.today()
    calendar = {"holidays": holidays, "skip_sunday": skip_sunday}
    fn = {"lead": lambda d: lead_due(d, **calendar), "quote": lambda d: quote_due(d, t, **calendar),
          "proposal": lambda d: proposal_due(d, t, **calendar), "visit": lambda d: visit_due(d, **calendar)}
    out = {"overdue": [], "today": [], "upcoming": []}
    for it in items:
        due, reason, auto = fn[it["kind"]](it)
        b = bucket(due, t)
        if b in out:
            out[b].append({**it, "due": due.isoformat(), "reason": reason, "auto": auto})
    for k in out:
        out[k].sort(key=lambda x: x["due"])
    return out


def log_outcome(doc: dict, outcome: str, next_date: Optional[str], note: str = "", lost_reason: str = "",
                today: Optional[date] = None, by: str = "") -> dict:
    """Record a follow-up. Returns the updated doc (copy). 'not_interested' closes it as lost and needs a reason."""
    if outcome not in OUTCOMES:
        raise FollowUpError("Pick what happened")
    t = today or date.today()
    d = dict(doc)
    d["follow_log"] = list(doc.get("follow_log") or []) + [{"at": t.isoformat(), "outcome": outcome, "note": note, "by": by}]
    if outcome == "not_interested":
        if len(lost_reason.strip()) < 3:
            raise FollowUpError("Give a reason for closing it as lost")
        d.update(status="lost", lost_reason=lost_reason.strip(), follow_up=None)
        return d
    nd = to_date(next_date)
    if not nd or nd < t or nd > t + timedelta(days=MAX_AHEAD):
        raise FollowUpError(f"Pick a next follow-up date within {MAX_AHEAD} days")
    d["follow_up"] = {"due": nd.isoformat(), "reason": OUTCOMES[outcome]}
    return d


def whatsapp_link(phone: str, text: str, country_code: str = "91") -> str:
    """A wa.me click-to-chat link with the message filled in (10-digit numbers get the country code)."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) == 10:
        digits = country_code + digits
    return f"https://wa.me/{digits}?text={urlq(text)}" if digits else f"https://wa.me/?text={urlq(text)}"
