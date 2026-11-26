from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from app.integrations.travel_adapter import compute_webhook_signature


@pytest.mark.asyncio
async def test_hybrid_vector_embeddings_and_background_jobs(
    seeded_client: AsyncClient,
) -> None:
    # Ingest a document with an embedding and retrieve via semantic/lexical briefing synthesis
    doc_res = await seeded_client.post(
        "/api/v1/briefings/documents",
        json={
            "title": "Q4 Sovereign Cloud Cryptography Note",
            "doc_type": "memo",
            "source_uri": "vault://security/sovereign-crypto.md",
            "tags": ["cryptography", "sovereign", "cloud"],
            "content": "ACTION: Verify customer-managed KMS rotation schedule before Q4 close.",
        },
    )
    assert doc_res.status_code == 201

    gen_res = await seeded_client.post(
        "/api/v1/briefings/generate",
        json={
            "meeting_title": "Sovereign Cloud KMS Sync",
            "topic_keywords": ["cryptography", "kms"],
        },
    )
    assert gen_res.status_code == 201
    assert any(
        cite["source_uri"] == "vault://security/sovereign-crypto.md"
        for cite in gen_res.json()["citations_json"]
    )

    # Create an overdue P1 message with no draft yet, and an upcoming event within 24h
    overdue_time = (datetime.now(UTC) - timedelta(hours=5)).isoformat()
    msg_res = await seeded_client.post(
        "/api/v1/triage/messages",
        json={
            "sender_name": "Claire Vance",
            "sender_email": "claire@partner.example",
            "subject": "Scheduling Sync Request for Board Review",
            "body": "Please share calendar availability for tomorrow.",
            "received_utc": overdue_time,
        },
    )
    assert msg_res.status_code == 201
    msg_id = msg_res.json()["id"]
    assert msg_res.json()["draft_reply"] is None

    soon_start = (datetime.now(UTC) + timedelta(hours=6)).replace(minute=0, second=0, microsecond=0)
    soon_end = soon_start + timedelta(minutes=30)
    evt_res = await seeded_client.post(
        "/api/v1/scheduling/events",
        json={
            "title": "Upcoming Sovereign KMS Check",
            "start_utc": soon_start.isoformat(),
            "end_utc": soon_end.isoformat(),
            "override_protected": True,
        },
    )
    assert evt_res.status_code == 201
    evt_id = evt_res.json()["id"]

    # Execute all 3 automation jobs
    sla_job = await seeded_client.post("/api/v1/jobs/run/sla_escalation_sweep")
    assert sla_job.status_code == 200
    assert sla_job.json()["metrics_json"]["drafts_prepared"] >= 1

    brf_job = await seeded_client.post("/api/v1/jobs/run/auto_premeeting_briefings")
    assert brf_job.status_code == 200
    assert brf_job.json()["metrics_json"]["briefings_generated"] >= 1

    trv_job = await seeded_client.post("/api/v1/jobs/run/travel_disruption_poll")
    assert trv_job.status_code == 200
    assert trv_job.json()["metrics_json"]["checked_itineraries"] >= 2

    runs = (await seeded_client.get("/api/v1/jobs/runs")).json()
    assert len(runs) >= 3

    # Verify SLA sweep generated guarded draft (still unsent!) and briefing job created dossier
    messages = (await seeded_client.get("/api/v1/triage/messages")).json()
    updated_msg = next(m for m in messages if m["id"] == msg_id)
    assert updated_msg["draft_reply"] is not None
    assert updated_msg["triage_status"] == "triaged"

    briefings = (await seeded_client.get("/api/v1/briefings")).json()
    assert any(b["calendar_event_id"] == evt_id for b in briefings)


@pytest.mark.asyncio
async def test_integration_status_and_signed_travel_webhook(
    seeded_client: AsyncClient,
    anon_client: AsyncClient,
    seeded_app: object,
) -> None:
    status_res = await seeded_client.get("/api/v1/integrations/status")
    assert status_res.status_code == 200
    channels = {item["channel"]: item for item in status_res.json()}
    assert channels["calendar"]["provider"] == "mock"
    assert channels["email"]["provider"] == "mock"
    assert channels["travel"]["provider"] == "mock"

    trips = (await seeded_client.get("/api/v1/travel/itineraries")).json()
    trip_id = trips[0]["id"]

    payload_bytes = (
        f'{{"itinerary_id":"{trip_id}","severity":"critical",'
        '"source":"Live TMC Feed","message":"Airspace restriction delay (+3h)."}'
    ).encode()

    # Unsigned or forged webhook rejected with 401
    bad_sig = await anon_client.post(
        "/api/v1/integrations/webhooks/travel-disruption",
        headers={"Content-Type": "application/json", "X-Webhook-Signature": "sha256=deadbeef"},
        content=payload_bytes,
    )
    assert bad_sig.status_code == 401

    secret = seeded_app.state.settings.travel_webhook_secret  # type: ignore[attr-defined]
    valid_sig = compute_webhook_signature(payload_bytes, secret)
    good_res = await anon_client.post(
        "/api/v1/integrations/webhooks/travel-disruption",
        headers={
            "Content-Type": "application/json",
            "X-Webhook-Signature": f"sha256={valid_sig}",
        },
        content=payload_bytes,
    )
    assert good_res.status_code == 200
    assert good_res.json()["status"] == "disrupted"
    assert any(
        alert["source"] == "Live TMC Feed"
        for alert in good_res.json()["disruption_alerts_json"]
    )
