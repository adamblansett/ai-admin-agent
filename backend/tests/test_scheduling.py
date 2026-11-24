from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient


def _next_tuesday_utc(hour: int, minute: int = 0) -> datetime:
    base = datetime(2026, 12, 1, hour, minute, tzinfo=UTC)  # Tuesday
    return base


@pytest.mark.asyncio
async def test_scheduling_protected_blocks_and_conflict_detection(client: AsyncClient) -> None:
    prof_res = await client.get("/api/v1/scheduling/profile")
    assert prof_res.status_code == 200
    assert prof_res.json()["timezone"] == "America/New_York"

    # Update profile timezone & buffer
    upd = await client.put(
        "/api/v1/scheduling/profile",
        json={"buffer_minutes": 20, "workday_start_hour": 9, "workday_end_hour": 17},
    )
    assert upd.status_code == 200
    assert upd.json()["buffer_minutes"] == 20

    # Recurring Tuesday block is 09:00-11:00 EST (14:00-16:00 UTC in December)
    intruding = await client.post(
        "/api/v1/scheduling/events",
        json={
            "title": "Unplanned Vendor Call",
            "start_utc": _next_tuesday_utc(14, 30).isoformat(),
            "end_utc": _next_tuesday_utc(15, 15).isoformat(),
            "override_protected": False,
        },
    )
    assert intruding.status_code == 409
    assert "protected block" in intruding.json()["detail"].lower()

    # Forcing override creates event and surfaces conflict in /conflicts
    forced = await client.post(
        "/api/v1/scheduling/events",
        json={
            "title": "Urgent Vendor Call",
            "start_utc": _next_tuesday_utc(14, 30).isoformat(),
            "end_utc": _next_tuesday_utc(15, 15).isoformat(),
            "override_protected": True,
        },
    )
    assert forced.status_code == 201
    created_id = forced.json()["id"]

    conflicts = await client.get("/api/v1/scheduling/conflicts")
    assert conflicts.status_code == 200
    assert any(c["conflict_type"] == "protected_block_intrusion" for c in conflicts.json())

    del_res = await client.delete(f"/api/v1/scheduling/events/{created_id}")
    assert del_res.status_code == 204


@pytest.mark.asyncio
async def test_multi_party_timezone_slot_solver_and_hitl_invite_gate(client: AsyncClient) -> None:
    # Wednesday 2026-12-02: no recurring Tue/Thu block; NY (UTC-5) 9-17 = 14-22 UTC,
    # London (UTC+0) 9-17 = 09-17 UTC, Tokyo (UTC+9) 9-24 = 00-15 UTC -> 14:00-15:00 UTC works!
    wed_start = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
    wed_end = datetime(2026, 12, 2, 21, 0, tzinfo=UTC)

    solve_res = await client.post(
        "/api/v1/scheduling/solve",
        json={
            "title": "Global Sync",
            "duration_minutes": 45,
            "search_start_utc": wed_start.isoformat(),
            "search_end_utc": wed_end.isoformat(),
            "attendees": [
                {
                    "name": "Oliver Grant",
                    "email": "oliver@uk.example",
                    "timezone": "Europe/London",
                    "workday_start_hour": 9,
                    "workday_end_hour": 17,
                },
                {
                    "name": "Kenji Sato",
                    "email": "kenji@jp.example",
                    "timezone": "Asia/Tokyo",
                    "workday_start_hour": 9,
                    "workday_end_hour": 24,
                },
            ],
            "max_suggestions": 3,
        },
    )
    assert solve_res.status_code == 200
    data = solve_res.json()
    assert len(data["suggestions"]) >= 1
    top = data["suggestions"][0]
    assert len(top["localized_views"]) == 3
    timezones = {view["timezone"] for view in top["localized_views"]}
    assert timezones == {"America/New_York", "Europe/London", "Asia/Tokyo"}

    # Book top slot with send_external_invites=True -> enters proposed state + pending approval
    book_res = await client.post(
        "/api/v1/scheduling/events",
        json={
            "title": "Global Sync",
            "start_utc": top["start_utc"],
            "end_utc": top["end_utc"],
            "attendees": [
                {"name": "Oliver Grant", "email": "oliver@uk.example", "timezone": "Europe/London"}
            ],
            "send_external_invites": True,
        },
    )
    assert book_res.status_code == 201
    event = book_res.json()
    assert event["status"] == "proposed"
    assert event["external_invite_sent"] is False
    approval_id = event["approval_id"]
    assert approval_id is not None

    # Approve -> transitions event to confirmed & external_invite_sent=True
    dec_res = await client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={"decision": "approve", "reviewed_by": "Maya Lin", "review_note": "Approved slot."},
    )
    assert dec_res.status_code == 200
    assert dec_res.json()["status"] == "executed"

    events = (await client.get("/api/v1/scheduling/events")).json()
    updated = next(item for item in events if item["id"] == event["id"])
    assert updated["status"] == "confirmed"
    assert updated["external_invite_sent"] is True
    delta = datetime.fromisoformat(updated["end_utc"]) - datetime.fromisoformat(
        updated["start_utc"]
    )
    assert delta == timedelta(minutes=45)
