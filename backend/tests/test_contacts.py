from app.core.security import create_contact_action_token
from app.models import TrustedContact
from tests.conftest import authorize, register_user
from tests.test_emergencies import emergency_payload


def test_contact_crud_and_user_scoping(client):
    account = register_user(client)
    authorize(client, account["access_token"])
    payload = {
        "display_name": "Alex",
        "phone_number_e164": "+14155550124",
        "email": "alex@example.com",
        "relationship": "friend",
        "notification_channels": ["sms", "email"],
    }
    created = client.post("/api/v1/contacts", json=payload)
    assert created.status_code == 201
    contact_id = created.json()["id"]

    listed = client.get("/api/v1/contacts")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    payload["display_name"] = "Alex Updated"
    updated = client.put(f"/api/v1/contacts/{contact_id}", json=payload)
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "Alex Updated"

    other = register_user(client, "other@example.com")
    authorize(client, other["access_token"])
    assert client.get("/api/v1/contacts").json()["total"] == 0
    assert client.delete(f"/api/v1/contacts/{contact_id}").status_code == 404


def test_contact_verification_requires_configured_provider(client):
    account = register_user(client)
    authorize(client, account["access_token"])
    contact = client.post(
        "/api/v1/contacts",
        json={
            "display_name": "Alex",
            "phone_number_e164": "+14155550124",
            "notification_channels": ["sms"],
        },
    ).json()
    response = client.post(
        f"/api/v1/contacts/{contact['id']}/verification-challenge",
        json={"channel": "sms"},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "PROVIDER_UNCONFIGURED"


def test_contact_update_revokes_existing_action_link(client, db_session):
    account = register_user(client)
    authorize(client, account["access_token"])
    event = client.post(
        "/api/v1/emergencies",
        json=emergency_payload(),
        headers={"Idempotency-Key": "contact-revoke-event"},
    ).json()
    contact = client.post(
        "/api/v1/contacts",
        json={"display_name": "Alex", "phone_number_e164": "+14155550124", "notification_channels": ["sms"]},
    ).json()
    row = db_session.get(TrustedContact, contact["id"])
    row.verified_channels = ["sms"]
    db_session.commit()
    action = create_contact_action_token(account["user"]["id"], contact["id"], event["id"])
    client.headers.update({"Authorization": f"Bearer {action}"})
    limited = client.get("/api/v1/emergencies")
    assert limited.status_code == 200
    assert "owner_id" not in limited.json()["items"][0]
    assert "source_event_id" not in limited.json()["items"][0]
    authorize(client, account["access_token"])

    updated = client.put(
        f"/api/v1/contacts/{contact['id']}",
        json={"display_name": "Alex", "phone_number_e164": "+14155550125", "notification_channels": ["sms"]},
    )
    assert updated.status_code == 200
    client.headers.update({"Authorization": f"Bearer {action}"})
    response = client.get(f"/api/v1/emergencies/{event['id']}")
    assert response.status_code == 403
