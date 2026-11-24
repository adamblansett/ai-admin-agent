from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_triage_classification_sla_draft_and_guarded_send(client: AsyncClient) -> None:
    past_received = (datetime.now(UTC) - timedelta(hours=3)).isoformat()
    urgent_res = await client.post(
        "/api/v1/triage/messages",
        json={
            "sender_name": "Jordan Lee",
            "sender_email": "jordan.lee@enterprise.example",
            "subject": "URGENT: Enterprise Renewal Legal Escalation",
            "body": "Legal team needs SOC2 attestation ASAP today to prevent contract blocking.",
            "received_utc": past_received,
        },
    )
    assert urgent_res.status_code == 201
    urgent = urgent_res.json()
    assert urgent["priority"] == "p0_critical"
    assert urgent["category"] == "client_escalation"
    assert urgent["sla_breached"] is True
    assert urgent["triage_status"] == "triaged"

    news_res = await client.post(
        "/api/v1/triage/messages",
        json={
            "sender_name": "Ops Digest",
            "sender_email": "digest@newsletter.example",
            "subject": "Weekly Digest: AI Benchmarks",
            "body": "Read our latest weekly digest. Unsubscribe anytime.",
        },
    )
    assert news_res.status_code == 201
    assert news_res.json()["priority"] == "p3_low"
    assert news_res.json()["category"] == "newsletter"

    # Draft reply must NOT auto-send
    draft_res = await client.post(
        f"/api/v1/triage/messages/{urgent['id']}/draft",
        json={"tone": "formal_escalation", "additional_guidance": "Attach SOC2 PDF."},
    )
    assert draft_res.status_code == 200
    drafted = draft_res.json()
    assert drafted["triage_status"] == "triaged"
    assert drafted["draft_reply"] is not None
    assert "Attach SOC2 PDF." in drafted["draft_reply"]

    # Queue send approval, then reject first to confirm message remains unsent
    req_res = await client.post(
        f"/api/v1/triage/messages/{urgent['id']}/request-send",
        json={"draft_reply": "Edited reply ready for approval."},
    )
    assert req_res.status_code == 200
    assert req_res.json()["triage_status"] == "draft_pending_approval"
    first_approval_id = req_res.json()["approval_id"]

    rej_res = await client.post(
        f"/api/v1/approvals/{first_approval_id}/decision",
        json={"decision": "reject", "reviewed_by": "Maya Lin", "review_note": "Add phone number"},
    )
    assert rej_res.status_code == 200
    assert rej_res.json()["status"] == "rejected"

    after_reject = (await client.get("/api/v1/triage/messages")).json()
    reverted = next(m for m in after_reject if m["id"] == urgent["id"])
    assert reverted["triage_status"] == "triaged"

    # Re-submit and approve -> transitions to sent
    req2_res = await client.post(
        f"/api/v1/triage/messages/{urgent['id']}/request-send",
        json={"draft_reply": "Final approved reply with SOC2 PDF."},
    )
    assert req2_res.status_code == 200
    second_approval_id = req2_res.json()["approval_id"]

    app_res = await client.post(
        f"/api/v1/approvals/{second_approval_id}/decision",
        json={"decision": "approve", "reviewed_by": "Maya Lin"},
    )
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "executed"

    after_send = (await client.get("/api/v1/triage/messages")).json()
    sent_msg = next(m for m in after_send if m["id"] == urgent["id"])
    assert sent_msg["triage_status"] == "sent"
    assert sent_msg["sla_breached"] is False
    assert sent_msg["draft_reply"] == "Final approved reply with SOC2 PDF."
