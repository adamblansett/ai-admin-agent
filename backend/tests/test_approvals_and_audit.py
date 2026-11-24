import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db.models import AuditEvent


@pytest.mark.asyncio
async def test_approval_double_review_rejected_and_audit_chain_detects_tamper(
    seeded_app: FastAPI,
) -> None:
    transport = ASGITransport(app=seeded_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        approvals = (await client.get("/api/v1/approvals?status=pending")).json()
        assert len(approvals) >= 1
        target = approvals[0]

        first = await client.post(
            f"/api/v1/approvals/{target['id']}/decision",
            json={"decision": "approve", "reviewed_by": "Maya Lin"},
        )
        assert first.status_code == 200
        assert first.json()["status"] == "executed"

        second = await client.post(
            f"/api/v1/approvals/{target['id']}/decision",
            json={"decision": "reject", "reviewed_by": "Maya Lin"},
        )
        assert second.status_code == 409

        verify_ok = await client.get("/api/v1/audit/verify")
        assert verify_ok.status_code == 200
        assert verify_ok.json()["valid"] is True
        assert verify_ok.json()["total_events"] >= 3

        # Directly tamper with sequence #1 in SQLite and confirm hash verification fails
        async with seeded_app.state.db.session_factory() as session:
            evt = await session.scalar(select(AuditEvent).where(AuditEvent.sequence == 1))
            assert evt is not None
            evt.actor = "tampered-actor"
            await session.commit()

        verify_broken = await client.get("/api/v1/audit/verify")
        assert verify_broken.status_code == 200
        broken = verify_broken.json()
        assert broken["valid"] is False
        assert broken["broken_at_sequence"] == 1
