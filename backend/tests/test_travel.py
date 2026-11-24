from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_travel_policy_violations_fare_compare_disruption_and_approval(
    client: AsyncClient,
) -> None:
    pol_res = await client.put(
        "/api/v1/travel/policy",
        json={
            "max_flight_usd": 1000.0,
            "max_hotel_nightly_usd": 300.0,
            "allowed_cabin_classes_json": ["economy", "premium_economy"],
            "advance_booking_days": 7,
            "require_approval_above_usd": 600.0,
        },
    )
    assert pol_res.status_code == 200

    dep = datetime.now(UTC) + timedelta(days=14)
    ret = dep + timedelta(days=3)

    # Fare comparison ranks policy-compliant Delta ahead of over-cap / business quotes
    cmp_res = await client.post(
        "/api/v1/travel/compare-fares",
        json={
            "origin": "JFK",
            "destination": "SFO",
            "departure_utc": dep.isoformat(),
            "options": [
                {
                    "carrier": "JetBlue",
                    "flight_number": "B6 115",
                    "cabin_class": "business",
                    "price_usd": 1450.0,
                    "stops": 0,
                    "refundable": True,
                },
                {
                    "carrier": "Delta",
                    "flight_number": "DL 402",
                    "cabin_class": "economy",
                    "price_usd": 490.0,
                    "stops": 0,
                    "refundable": False,
                },
            ],
        },
    )
    assert cmp_res.status_code == 200
    cmp_data = cmp_res.json()
    assert cmp_data["recommended_option"]["carrier"] == "Delta"
    assert cmp_data["recommended_option"]["savings_vs_highest_usd"] == 960.0

    # Create non-compliant itinerary (business class + hotel > $300/night)
    itin_res = await client.post(
        "/api/v1/travel/itineraries",
        json={
            "traveler_name": "Maya Lin",
            "trip_title": "Austin Executive Summit",
            "origin": "EWR",
            "destination": "AUS",
            "departure_utc": dep.isoformat(),
            "return_utc": ret.isoformat(),
            "segments": [
                {
                    "segment_type": "flight",
                    "carrier": "United",
                    "reference": "UA 88",
                    "origin": "EWR",
                    "destination": "AUS",
                    "depart_utc": dep.isoformat(),
                    "arrive_utc": (dep + timedelta(hours=4)).isoformat(),
                    "cabin_class": "business",
                    "cost_usd": 1250.0,
                },
                {
                    "segment_type": "hotel",
                    "carrier": "Austin Proper",
                    "reference": "HTL-1",
                    "origin": "Austin",
                    "destination": "Austin",
                    "depart_utc": (dep + timedelta(hours=5)).isoformat(),
                    "arrive_utc": ret.isoformat(),
                    "nightly_rate_usd": 420.0,
                    "nights": 2,
                    "cost_usd": 840.0,
                },
            ],
        },
    )
    assert itin_res.status_code == 201
    itin = itin_res.json()
    assert itin["policy_compliant"] is False
    assert len(itin["policy_violations_json"]) >= 3
    assert itin["total_estimated_usd"] == 2090.0

    # Report live disruption
    dis_res = await client.post(
        f"/api/v1/travel/itineraries/{itin['id']}/disruptions",
        json={
            "severity": "critical",
            "source": "United Ops",
            "message": "Thunderstorm ground stop at EWR (+2h delay).",
        },
    )
    assert dis_res.status_code == 200
    assert dis_res.json()["status"] == "disrupted"
    assert len(dis_res.json()["disruption_alerts_json"]) == 1
    assert "AI Contingency" in dis_res.json()["contingency_plan_json"][0]["title"]

    # Submit for approval -> approve -> booked
    sub_res = await client.post(f"/api/v1/travel/itineraries/{itin['id']}/submit-approval")
    assert sub_res.status_code == 200
    assert sub_res.json()["status"] == "pending_approval"
    approval_id = sub_res.json()["approval_id"]

    app_res = await client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={"decision": "approve", "reviewed_by": "CFO", "review_note": "Approved exception."},
    )
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "executed"

    all_trips = (await client.get("/api/v1/travel/itineraries")).json()
    booked = next(item for item in all_trips if item["id"] == itin["id"])
    assert booked["status"] == "booked"
