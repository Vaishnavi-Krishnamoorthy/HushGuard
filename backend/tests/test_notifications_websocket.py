import base64
from uuid import UUID

import pytest
from uuid import uuid4

from app.core.config import settings
from app.integrations.providers import provider_configured
from app.models import DeviceRegistration
from tests.conftest import authorize, register_user
from tests.test_emergencies import emergency_payload


def test_notification_provider_disabled_is_explicit(client, monkeypatch):
    monkeypatch.setattr(settings, "firebase_credentials_path", None)
    account = register_user(client)
    authorize(client, account["access_token"])
    response = client.post("/api/v1/notifications/test", json={"device_registration_id": str(UUID(int=0))})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "PROVIDER_UNCONFIGURED"
    assert provider_configured("push") is False


def test_emergency_push_is_recorded_as_disabled_without_fcm(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "firebase_credentials_path", None)
    account = register_user(client)
    authorize(client, account["access_token"])
    consent = client.post(
        "/api/v1/privacy/consent",
        json={"consent_type": "EMERGENCY_NOTIFICATIONS", "granted": True, "policy_version": "1.0", "source": "mobile_app"},
    )
    assert consent.status_code == 201
    db_session.add(DeviceRegistration(
        user_id=account["user"]["id"],
        platform="ios",
        device_id=str(uuid4()),
        token_ciphertext="protected-test-token",
        active=True,
    ))
    db_session.commit()

    response = client.post(
        "/api/v1/emergencies",
        json=emergency_payload(),
        headers={"Idempotency-Key": "push-disabled-event"},
    )
    assert response.status_code == 201
    assert response.json()["notification_summary"] == {"queued": 0, "disabled": 1, "failed": 0}
    notifications = client.get("/api/v1/notifications").json()["items"]
    assert len(notifications) == 1
    detail = client.get(f"/api/v1/notifications/{notifications[0]['id']}").json()
    assert detail["status"] == "DISABLED"
    assert detail["attempts"][0]["error_code"] == "PROVIDER_UNCONFIGURED"


def test_websocket_ticket_is_one_use_and_authorized(client):
    account = register_user(client)
    authorize(client, account["access_token"])
    ticket_response = client.post(
        "/api/v1/auth/ws-ticket",
        json={"scope": "notifications", "resource_id": account["user"]["id"]},
    )
    assert ticket_response.status_code == 201
    ticket = ticket_response.json()["ticket"]

    protocols = ["hushguard.v1", f"ticket.{ticket}"]
    with client.websocket_connect("/api/v1/ws/notifications", subprotocols=protocols) as websocket:
        websocket.send_json({"type": "ping"})
        assert websocket.receive_json() == {"type": "pong"}

    # The same single-use ticket cannot open a second connection.
    with pytest.raises(Exception):
        with client.websocket_connect("/api/v1/ws/notifications", subprotocols=protocols):
            websocket.receive_json()
