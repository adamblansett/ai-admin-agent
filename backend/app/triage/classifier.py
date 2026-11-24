from datetime import datetime, timedelta
from typing import Any

from app.core.time_utils import ensure_utc, utc_now
from app.db.models import InboxMessage

_PRIORITY_SLA_HOURS: dict[str, int] = {
    "p0_critical": 1,
    "p1_high": 4,
    "p2_normal": 24,
    "p3_low": 72,
}


def classify_message(
    *,
    subject: str,
    body: str,
    sender_email: str,
    received_utc: datetime,
) -> dict[str, Any]:
    """Deterministically classify inbound correspondence category, priority, and SLA."""
    text = f"{subject} {body} {sender_email}".lower()
    received = ensure_utc(received_utc)

    newsletter_hits = any(
        kw in text for kw in ("unsubscribe", "newsletter", "weekly digest", "digest@", "promo")
    )
    urgent_hits = any(
        kw in text
        for kw in ("urgent", "asap", "outage", "blocking", "immediately", "end of day", "eod")
    )
    escalation_hits = any(
        kw in text
        for kw in (
            "escalation",
            "attestation",
            "renewal",
            "soc2",
            "breach",
            "legal team",
            "security",
        )
    )
    travel_hits = any(
        kw in text
        for kw in ("flight", "airline", "weather advisory", "rebook", "itinerary", "delay", "hotel")
    )
    scheduling_hits = any(
        kw in text
        for kw in (
            "schedule",
            "reschedule",
            "calendar",
            "meeting",
            "availability",
            "timezone",
            "slot",
        )
    )
    billing_hits = any(
        kw in text for kw in ("invoice", "retainer", "billing", "purchase order", "po #", "payment")
    )

    if newsletter_hits:
        category = "newsletter"
        priority = "p3_low"
        rationale = "Classified P3 Low: Informational digest or bulk newsletter mailing."
        actions = ["Archive after skimming or batch-read weekly."]
    elif escalation_hits or urgent_hits:
        category = "client_escalation" if escalation_hits else "executive_urgent"
        priority = "p0_critical" if urgent_hits else "p1_high"
        rationale = (
            f"Classified {priority.upper()}: High-urgency escalation or deadline-sensitive "
            "compliance/executive request."
        )
        actions = [
            "Generate AI draft reply for human review.",
            "Confirm stakeholder attachment or escalation owner before dispatch.",
        ]
    elif travel_hits:
        category = "travel_update"
        priority = "p1_high"
        rationale = "Classified P1 High: Travel schedule or disruption notification."
        actions = ["Cross-check active Travel Logistics itinerary and contingency holds."]
    elif scheduling_hits:
        category = "scheduling_request"
        priority = "p1_high"
        rationale = "Classified P1 High: Cross-party calendar coordination request."
        actions = [
            "Run Multi-Party Timezone Slot Solver.",
            "Draft reply with proposed windows for approval.",
        ]
    elif billing_hits:
        category = "vendor_billing"
        priority = "p2_normal"
        rationale = "Classified P2 Normal: Vendor billing or purchase order verification."
        actions = ["Verify PO details and route confirmation to Finance Ops."]
    else:
        category = "internal_fyi"
        priority = "p2_normal"
        rationale = "Classified P2 Normal: Standard correspondence without urgent SLA triggers."
        actions = ["Draft concise acknowledgment or archive if informational."]

    sla_hours = _PRIORITY_SLA_HOURS[priority]
    sla_due_utc = received + timedelta(hours=sla_hours)
    sla_breached = utc_now() > sla_due_utc

    return {
        "category": category,
        "priority": priority,
        "sla_due_utc": sla_due_utc,
        "sla_breached": sla_breached,
        "ai_rationale": rationale,
        "suggested_actions_json": actions,
    }


def refresh_sla_status(message: InboxMessage) -> bool:
    """Recompute dynamic SLA breach state for unresolved inbox messages."""
    if message.triage_status in {"sent", "archived"}:
        message.sla_breached = False
    else:
        message.sla_breached = utc_now() > ensure_utc(message.sla_due_utc)
    return message.sla_breached
