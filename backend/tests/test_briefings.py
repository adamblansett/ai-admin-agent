import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_briefings_citation_retrieval_action_extraction_and_share_approval(
    client: AsyncClient,
) -> None:
    doc_res = await client.post(
        "/api/v1/briefings/documents",
        json={
            "title": "Helios Partnership Architecture Review",
            "doc_type": "memo",
            "source_uri": "drive://partnerships/helios-arch.md",
            "author": "VP Engineering",
            "attendee_emails": ["alex.rivera@helios.example"],
            "tags": ["helios", "architecture", "security"],
            "content": (
                "Helios requested regional EU data isolation before signing the $300k contract.\n"
                "ACTION: Maya Lin to verify Frankfurt VPC readiness by Thursday.\n"
                "Risk: Delayed penetration test report could slow legal sign-off."
            ),
        },
    )
    assert doc_res.status_code == 201
    doc_id = doc_res.json()["id"]

    gen_res = await client.post(
        "/api/v1/briefings/generate",
        json={
            "meeting_title": "Helios Architecture & Security Sync",
            "attendee_emails": ["alex.rivera@helios.example"],
            "topic_keywords": ["helios", "security"],
        },
    )
    assert gen_res.status_code == 201
    briefing = gen_res.json()
    assert briefing["llm_provider_used"] == "mock"
    assert len(briefing["citations_json"]) == 1
    assert briefing["citations_json"][0]["document_id"] == doc_id
    assert briefing["citations_json"][0]["source_uri"] == "drive://partnerships/helios-arch.md"
    assert len(briefing["open_action_items_json"]) == 1
    assert "Frankfurt VPC" in briefing["open_action_items_json"][0]["item"]
    assert any(
        "penetration test" in risk.lower() for risk in briefing["risks_and_sensitivities_json"]
    )

    # Queue sharing for HITL approval
    share_res = await client.post(f"/api/v1/briefings/{briefing['id']}/share")
    assert share_res.status_code == 200
    approval_id = share_res.json()["approval_id"]
    assert approval_id is not None

    dec_res = await client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={"decision": "approve", "reviewed_by": "Maya Lin"},
    )
    assert dec_res.status_code == 200

    fetched = (await client.get(f"/api/v1/briefings/{briefing['id']}")).json()
    assert fetched["status"] == "shared"
