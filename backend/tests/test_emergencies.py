from datetime import UTC, datetime
from uuid import uuid4

from tests.conftest import authorize, register_user


def emergency_payload():
    now = datetime.now(UTC).isoformat()
    return {
        "source": "mobile_app",
        "source_event_id": str(uuid4()),
        "occurred_at": now,
        "detection": {
            "timestamp": now,
            "classification": "screaming",
            "confidence": 0.91,
            "risk_score": 0.87,
            "risk_level": "HIGH",
            "events": ["screaming", "agitated_speech"],
            "model_version": "1.0.0",
        },
    }


def test_emergency_create_duplicate_protection_and_status(client):
    account = register_user(client)
    authorize(client, account["access_token"])
    body = emergency_payload()
    headers = {"Idempotency-Key": "detection-123"}
    created = client.post("/api/v1/emergencies", json=body, headers=headers)
    assert created.status_code == 200 or created.status_code == 201
    event = created.json()
    assert event["detection"]["classification"] == "screaming"
    assert event["detection"]["risk_level"] == "HIGH"

    duplicate = client.post("/api/v1/emergencies", json=body, headers=headers)
    assert duplicate.status_code == 200
    assert duplicate.json()["id"] == event["id"]

    changed = emergency_payload()
    changed["source_event_id"] = body["source_event_id"]
    changed["detection"]["classification"] = "different payload"
    assert client.post("/api/v1/emergencies", json=changed, headers=headers).status_code == 409
    assert client.post(
        "/api/v1/emergencies",
        json=body,
        headers={"Idempotency-Key": "different-idempotency-key"},
    ).status_code == 409

    listing = client.get("/api/v1/emergencies")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1

    cancelled = client.patch(
        f"/api/v1/emergencies/{event['id']}/status",
        json={"status": "CANCELLED", "reason": "False alarm"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    invalid_transition = client.post(
        f"/api/v1/emergencies/{event['id']}/resolve",
        json={"resolution": "RESOLVED", "reason": "Done"},
    )
    assert invalid_transition.status_code == 409


def test_emergency_rejects_invalid_detection_and_missing_idempotency(client):
    account = register_user(client)
    authorize(client, account["access_token"])
    body = emergency_payload()
    body["detection"]["risk_level"] = "EXTREME"
    invalid = client.post("/api/v1/emergencies", json=body, headers={"Idempotency-Key": "bad"})
    assert invalid.status_code == 422

    body["detection"]["risk_level"] = "HIGH"
    missing_key = client.post("/api/v1/emergencies", json=body)
    assert missing_key.status_code == 422


def test_ai_engine_requires_service_credential(client):
    body = emergency_payload()
    body["source"] = "ai_engine"
    body["subject_user_id"] = str(uuid4())
    denied = client.post("/api/v1/emergencies", json=body, headers={"Idempotency-Key": "ai-1"})
    assert denied.status_code in {401, 403}


def test_emergency_accepts_owned_live_location_consent_id_and_rejects_unknown_fields(client):
    account = register_user(client)
    authorize(client, account["access_token"])
    consent = client.post(
        "/api/v1/privacy/consent",
        json={"consent_type": "LIVE_LOCATION", "granted": True, "policy_version": "1.0", "source": "mobile_app"},
    )
    assert consent.status_code == 201

    now = datetime.now(UTC).isoformat()
    body = emergency_payload()
    body["location"] = {"latitude": 37.7, "longitude": -122.4, "accuracy_m": 10, "recorded_at": now}
    body["consent_record_id"] = consent.json()["id"]
    accepted = client.post("/api/v1/emergencies", json=body, headers={"Idempotency-Key": "consent-id-valid"})
    assert accepted.status_code == 201, accepted.text

    body = emergency_payload()
    body["unexpected"] = "rejected"
    rejected = client.post("/api/v1/emergencies", json=body, headers={"Idempotency-Key": "unknown-field"})
    assert rejected.status_code == 422

    body = emergency_payload()
    body["consent_record_id"] = "not-a-uuid"
    invalid_id = client.post("/api/v1/emergencies", json=body, headers={"Idempotency-Key": "invalid-consent-id"})
    assert invalid_id.status_code == 422
