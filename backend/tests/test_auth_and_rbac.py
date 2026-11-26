import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_unauthenticated_requests_rejected_on_protected_routes(
    anon_client: AsyncClient,
) -> None:
    for path in (
        "/api/v1/overview",
        "/api/v1/scheduling/events",
        "/api/v1/travel/itineraries",
        "/api/v1/briefings",
        "/api/v1/triage/messages",
        "/api/v1/approvals",
        "/api/v1/audit",
        "/api/v1/jobs/runs",
        "/api/v1/integrations/status",
    ):
        res = await anon_client.get(path)
        assert res.status_code == 401


@pytest.mark.asyncio
async def test_registration_login_and_rbac_enforcement(
    seeded_client: AsyncClient,
    assistant_client: AsyncClient,
    anon_client: AsyncClient,
) -> None:
    # Self-registration assigns least-privilege 'assistant' role when users already exist
    reg = await anon_client.post(
        "/api/v1/auth/register",
        json={
            "name": "Jordan Helper",
            "email": "jordan.helper@acme-exec.example",
            "password": "StrongPassword123!",
        },
    )
    assert reg.status_code == 201
    assert reg.json()["user"]["role"] == "assistant"

    me = await assistant_client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["role"] == "assistant"

    # Assistant cannot update travel policy, scheduling profile, list users, or run jobs
    assert (
        await assistant_client.put("/api/v1/travel/policy", json={"max_flight_usd": 9999})
    ).status_code == 403
    assert (
        await assistant_client.put("/api/v1/scheduling/profile", json={"buffer_minutes": 0})
    ).status_code == 403
    assert (await assistant_client.get("/api/v1/auth/users")).status_code == 403
    assert (
        await assistant_client.post("/api/v1/jobs/run/sla_escalation_sweep")
    ).status_code == 403

    # Assistant cannot approve or reject HITL queue items
    approvals = (await assistant_client.get("/api/v1/approvals?status=pending")).json()
    assert len(approvals) >= 1
    target_id = approvals[0]["id"]
    forbidden = await assistant_client.post(
        f"/api/v1/approvals/{target_id}/decision",
        json={"decision": "approve", "reviewed_by": "Spoofed Executive"},
    )
    assert forbidden.status_code == 403

    # Executive approves — verified identity overrides any client-supplied reviewed_by
    approved = await seeded_client.post(
        f"/api/v1/approvals/{target_id}/decision",
        json={"decision": "approve", "reviewed_by": "Spoofed Executive"},
    )
    assert approved.status_code == 200
    data = approved.json()
    assert data["status"] == "executed"
    assert data["reviewed_by"] == "Maya Lin <maya.lin@acme-exec.example>"
