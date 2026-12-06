from datetime import timedelta

from app.core.security import create_token
from app.models import WebSocketTicket
from tests.conftest import authorize, register_user
from tests.test_emergencies import emergency_payload


def test_notification_ticket_derives_resource_from_authenticated_user(client, db_session):
    account = register_user(client)
    authorize(client, account["access_token"])

    response = client.post("/api/v1/auth/ws-ticket", json={"scope": "notifications"})
    assert response.status_code == 201, response.text
    ticket = db_session.query(WebSocketTicket).filter_by(user_id=account["user"]["id"]).one()
    assert ticket.scope == "notifications"
    assert ticket.resource_id == account["user"]["id"]


def test_ws_ticket_requires_resource_for_other_scopes_and_rejects_invalid_scope(client):
    account = register_user(client)
    authorize(client, account["access_token"])

    for scope in ("emergency", "location"):
        missing = client.post("/api/v1/auth/ws-ticket", json={"scope": scope})
        assert missing.status_code == 422

    invalid = client.post("/api/v1/auth/ws-ticket", json={"scope": "admin"})
    assert invalid.status_code == 422


def test_ws_ticket_rejects_unauthorized_resource_and_client_supplied_notification_id(client):
    owner = register_user(client, "owner@example.com")
    authorize(client, owner["access_token"])
    event_response = client.post(
        "/api/v1/emergencies",
        json=emergency_payload(),
        headers={"Idempotency-Key": "ticket-owner-event"},
    )
    assert event_response.status_code == 201

    other = register_user(client, "other@example.com")
    authorize(client, other["access_token"])
    forbidden_event = client.post(
        "/api/v1/auth/ws-ticket",
        json={"scope": "emergency", "resource_id": event_response.json()["id"]},
    )
    assert forbidden_event.status_code == 404

    forbidden_notifications = client.post(
        "/api/v1/auth/ws-ticket",
        json={"scope": "notifications", "resource_id": owner["user"]["id"]},
    )
    assert forbidden_notifications.status_code == 403


def test_ws_ticket_rejects_missing_and_expired_authentication(client):
    account = register_user(client)
    unauthenticated = client.post("/api/v1/auth/ws-ticket", json={"scope": "notifications"})
    assert unauthenticated.status_code == 401

    expired = create_token(account["user"]["id"], "access", timedelta(seconds=-1), {"role": "user"})
    client.headers.update({"Authorization": f"Bearer {expired}"})
    expired_response = client.post("/api/v1/auth/ws-ticket", json={"scope": "notifications"})
    assert expired_response.status_code == 401
    assert expired_response.json()["error"]["code"] == "TOKEN_EXPIRED"
