"""sales-followups: follow-up rules for leads, quotes, proposals and visits."""
from .core import (OUTCOMES, FollowUpError, bucket, follow_up_list, lead_due, log_outcome, proposal_due, quote_due,
                   to_date, visit_due, whatsapp_link)

__version__ = "0.1.0"
__all__ = ["OUTCOMES", "FollowUpError", "bucket", "follow_up_list", "lead_due", "log_outcome", "proposal_due", "quote_due",
           "to_date", "visit_due", "whatsapp_link"]
