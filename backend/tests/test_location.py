from datetime import UTC, datetime

from app.core.security import create_contact_action_token
from app.models import GPSLocation, LocationSessionContact, TrustedContact
from tests.conftest import authorize, register_user
from tests.test_emergencies import emergency_payload


def grant_live_location(client):
    response = client.post(
        "/api/v1/privacy/consent",
        json={"consent_type": "LIVE_LOCATION", "granted": True, "policy_version": "1.0", "source": "mobile_app"},
    )
    assert response.status_code == 201


def test_gps_storage_history_and_auth(client):
    account = register_user(client)
    authorize(client, account["access_token"])
    grant_live_location(client)
    assert client.get("/api/v1/location/current").json() == {"location": None}
    now = datetime.now(UTC).isoformat()
    location = client.post(
        "/api/v1/location",
        json={"latitude": 37.7749, "longitude": -122.4194, "accuracy_m": 12, "recorded_at": now},
    )
    assert location.status_code == 201
    assert "google.com/maps" in location.json()["maps_url"]
    current = client.get("/api/v1/location/current")
    assert current.json()["latitude"] == 37.7749
    assert "location" not in current.json()
    assert client.get("/api/v1/location/history").json()["total"] == 1

    client.headers.pop("Authorization")
    assert client.get("/api/v1/location/current").status_code == 401


def test_contact_location_requires_active_share(client, db_session):
    account = register_user(client)
    authorize(client, account["access_token"])
    grant_live_location(client)
    event_response = client.post(
        "/api/v1/emergencies",
        json=emergency_payload(),
        headers={"Idempotency-Key": "location-event"},
    )
    event = event_response.json()
    contact_response = client.post(
        "/api/v1/contacts",
        json={
            "display_name": "Alex",
            "phone_number_e164": "+14155550124",
            "notification_channels": ["sms"],
        },
    )
    contact_id = contact_response.json()["id"]

    # Verification is set here to isolate the location authorization boundary.
    contact = db_session.get(TrustedContact, contact_id)
    contact.verified_channels = ["sms"]
    db_session.commit()

    share = client.post(
        "/api/v1/location/sharing/start",
        json={"event_id": event["id"], "contact_ids": [contact_id], "expires_in_seconds": 3600},
    )
    assert share.status_code == 201
    assert share.json()["notification_summary"] == {"queued": 0, "disabled": 1, "failed": 0}
    now = datetime.now(UTC).isoformat()
    point = client.post(
        "/api/v1/location",
        json={
            "latitude": 37.7,
            "longitude": -122.4,
            "accuracy_m": 10,
            "recorded_at": now,
            "event_id": event["id"],
            "sharing_session_id": share.json()["id"],
        },
    )
    assert point.status_code == 201

    action = create_contact_action_token(account["user"]["id"], contact_id, event["id"])
    client.headers.update({"Authorization": f"Bearer {action}"})
    response = client.get(f"/api/v1/location/current?event_id={event['id']}")
    assert response.status_code == 200
    assert response.json()["latitude"] == 37.7
    assert "location" not in response.json()


def test_location_history_requires_offset(client):
    account = register_user(client)
    authorize(client, account["access_token"])
    response = client.get("/api/v1/location/history?from=2026-12-01T10:00:00")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_zero_location_retention_deletes_existing_history(client, db_session):
    account = register_user(client)
    authorize(client, account["access_token"])
    grant_live_location(client)
    client.post(
        "/api/v1/location",
        json={"latitude": 37.7, "longitude": -122.4, "accuracy_m": 10, "recorded_at": datetime.now(UTC).isoformat()},
    )
    settings_response = client.put(
        "/api/v1/privacy/settings",
        json={"audio_retention_days": 7, "location_history_retention_days": 0},
    )
    assert settings_response.status_code == 200
    assert client.get("/api/v1/location/history").json()["total"] == 0
    assert client.get("/api/v1/location/current").json()["location"] is None
    assert db_session.query(GPSLocation).filter(GPSLocation.owner_id == account["user"]["id"]).count() == 0
