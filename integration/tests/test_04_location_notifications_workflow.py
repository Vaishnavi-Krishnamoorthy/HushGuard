"""Integration tests: Location, Notifications (Safe Disable), Resolution, History, and DB Integrity."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone

import httpx
from fastapi.testclient import TestClient

from integration.tests.conftest import AI_SERVICE_TOKEN


def test_complete_emergency_location_notification_and_resolution_workflow(
    backend_client: TestClient,
    backend_asgi_transport: httpx.BaseTransport,
    migrated_backend_env: dict[str, str],
) -> None:
    # Step 1: Register & login
    email = f"flow-{uuid.uuid4().hex[:8]}@example.com"
    password = "StrongIntegrationPassword!2026"
    reg = backend_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "Workflow User"},
    )
    assert reg.status_code == 201
    user_id = reg.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Step 2: Profile & trusted contact setup
    assert (
        backend_client.put(
            "/api/v1/users/me",
            headers=headers,
            json={"display_name": "Workflow User", "timezone": "Asia/Kolkata"},
        ).status_code
        == 200
    )

    c_resp = backend_client.post(
        "/api/v1/contacts",
        headers=headers,
        json={
            "display_name": "Trusted Sister",
            "phone_number_e164": "+14155550155",
            "email": "sister@example.com",
            "relationship": "family",
            "notification_channels": ["sms", "email"],
        },
    )
    assert c_resp.status_code == 201
    contact_id = c_resp.json()["id"]

    # Location write rejected before LIVE_LOCATION consent (403 CONSENT_REQUIRED)
    now_z = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    no_consent_loc = backend_client.post(
        "/api/v1/location",
        headers=headers,
        json={
            "latitude": 12.9716,
            "longitude": 77.5946,
            "accuracy_m": 15.0,
            "recorded_at": now_z,
        },
    )
    assert no_consent_loc.status_code == 403
    assert no_consent_loc.json()["error"]["code"] == "CONSENT_REQUIRED"

    # Grant LIVE_LOCATION and EMERGENCY_NOTIFICATIONS consents
    for ctype in ("LIVE_LOCATION", "EMERGENCY_NOTIFICATIONS"):
        assert (
            backend_client.post(
                "/api/v1/privacy/consent",
                headers=headers,
                json={
                    "consent_type": ctype,
                    "granted": True,
                    "policy_version": "1.0",
                    "source": "web",
                },
            ).status_code
            == 201
        )

    # Step 4-5: Emergency creation via AI service credential
    source_event_id = str(uuid.uuid4())
    em_resp = backend_client.post(
        "/api/v1/emergencies",
        headers={
            "Authorization": f"Bearer {AI_SERVICE_TOKEN}",
            "Idempotency-Key": f"ai-{source_event_id}",
        },
        json={
            "source": "ai_engine",
            "source_event_id": source_event_id,
            "subject_user_id": user_id,
            "occurred_at": now_z,
            "detection": {
                "timestamp": now_z,
                "classification": "screaming",
                "confidence": 0.91,
                "risk_score": 0.88,
                "risk_level": "CRITICAL",
                "events": ["screaming", "glass_breaking"],
                "model_version": "1.0.0",
            },
        },
    )
    assert em_resp.status_code == 201
    event = em_resp.json()
    event_id = event["id"]

    # Notification audit: without Twilio/SMTP credentials or contact verification, notifications are DISABLED (never fake SENT)
    assert event["notification_summary"]["queued"] == 0
    assert event["notification_summary"]["disabled"] == 2
    notifs = backend_client.get("/api/v1/notifications", headers=headers)
    assert notifs.status_code == 200
    ev_notifs = [n for n in notifs.json()["items"] if n["event_id"] == event_id]
    assert len(ev_notifs) == 2
    assert all(n["status"] == "DISABLED" for n in ev_notifs)

    # Step 6: Live location updates linked to active emergency
    loc_resp = backend_client.post(
        "/api/v1/location",
        headers=headers,
        json={
            "latitude": 12.9716,
            "longitude": 77.5946,
            "accuracy_m": 10.5,
            "recorded_at": now_z,
            "event_id": event_id,
        },
    )
    assert loc_resp.status_code == 201
    assert "google.com/maps" in loc_resp.json()["maps_url"]

    # WebSocket ticket & subprotocol ping/pong integration
    ws_ticket_resp = backend_client.post(
        "/api/v1/auth/ws-ticket",
        headers=headers,
        json={"scope": "emergency", "resource_id": event_id},
    )
    assert ws_ticket_resp.status_code == 201
    ws_ticket = ws_ticket_resp.json()["ticket"]
    with backend_client.websocket_connect(
        f"/api/v1/ws/emergencies/{event_id}",
        subprotocols=["hushguard.v1", f"ticket.{ws_ticket}"],
    ) as ws:
        ws.send_json({"type": "ping"})
        pong = ws.receive_json()
        assert pong["type"] == "pong"

    curr = backend_client.get("/api/v1/location/current", headers=headers)
    assert curr.status_code == 200
    # Note: backend wraps non-null response as {"location": {...}} (whereas api-contract.md specifies unwrapped LocationPoint)
    assert curr.json()["location"]["latitude"] == 12.9716

    hist_loc = backend_client.get(
        f"/api/v1/location/history?event_id={event_id}", headers=headers
    )
    assert hist_loc.status_code == 200
    assert hist_loc.json()["total"] == 1

    # Location sharing requires verified contact -> unverified contact rejected with 403
    unverified_share = backend_client.post(
        "/api/v1/location/sharing/start",
        headers=headers,
        json={"event_id": event_id, "contact_ids": [contact_id], "expires_in_seconds": 1800},
    )
    assert unverified_share.status_code == 403

    # Step 7: Acknowledge & Resolve emergency
    ack = backend_client.post(
        f"/api/v1/emergencies/{event_id}/acknowledge",
        headers=headers,
        json={"message": "Checking status"},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "ACKNOWLEDGED"

    res = backend_client.post(
        f"/api/v1/emergencies/{event_id}/resolve",
        headers=headers,
        json={"resolution": "RESOLVED", "reason": "Reached safety"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "RESOLVED"

    # Terminal event cannot receive new location updates or reopen
    late_loc = backend_client.post(
        "/api/v1/location",
        headers=headers,
        json={
            "latitude": 12.9720,
            "longitude": 77.5950,
            "accuracy_m": 12.0,
            "recorded_at": now_z,
            "event_id": event_id,
        },
    )
    assert late_loc.status_code == 409

    re_cancel = backend_client.patch(
        f"/api/v1/emergencies/{event_id}/status",
        headers=headers,
        json={"status": "CANCELLED", "reason": "Retry"},
    )
    assert re_cancel.status_code == 409

    # Emergency history lists the resolved event
    history = backend_client.get("/api/v1/emergencies", headers=headers)
    assert history.status_code == 200
    assert any(item["id"] == event_id and item["status"] == "RESOLVED" for item in history.json()["items"])

    # Database integrity check: FK relationships & audit logs persisted
    conn = sqlite3.connect(migrated_backend_env["db_path"])
    ev_row = conn.execute(
        "SELECT owner_id, status, risk_level FROM emergency_events WHERE id = ?", (event_id,)
    ).fetchone()
    audit_count = conn.execute(
        "SELECT COUNT(*) FROM audit_logs WHERE actor_user_id = ?", (user_id,)
    ).fetchone()[0]
    conn.close()
    assert ev_row == (user_id, "RESOLVED", "CRITICAL")
    assert audit_count >= 3
