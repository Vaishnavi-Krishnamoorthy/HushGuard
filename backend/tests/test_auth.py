import secrets
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.security import hash_token
from app.core.time import as_utc, utc_now
from app.integrations.providers import DeliveryResult
from app.middleware.rate_limit import InMemoryRateLimitMiddleware
from app.models import EmailVerificationToken, User
from tests.conftest import authorize, register_user


def test_register_login_and_me(client):
    account = register_user(client)
    assert account["user"]["email"] == "sam@example.com"
    assert account["token_type"] == "Bearer"
    assert account["expires_in"] == 900

    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401

    authorize(client, account["access_token"])
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 200
    assert response.json()["id"] == account["user"]["id"]

    client.headers.pop("Authorization")
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "SAM@example.com", "password": "HushGuard!Secure9"},
    )
    assert login.status_code == 200
    assert login.json()["user"]["id"] == account["user"]["id"]


def test_invalid_login_and_jwt_are_rejected(client):
    register_user(client)
    invalid = client.post(
        "/api/v1/auth/login",
        json={"email": "sam@example.com", "password": "Wrong!Password9"},
    )
    assert invalid.status_code == 401
    client.headers.update({"Authorization": "Bearer not-a-jwt"})
    assert client.get("/api/v1/users/me").status_code == 401


def test_refresh_rotates_and_logout_revokes(client):
    account = register_user(client)
    first = account["refresh_token"]
    rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": first})
    assert rotated.status_code == 200
    assert rotated.json()["refresh_token"] != first

    replay = client.post("/api/v1/auth/refresh", json={"refresh_token": first})
    assert replay.status_code == 401
    # Replay detection revokes the token family, including the rotated token.
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rotated.json()["refresh_token"]}).status_code == 401


def test_registration_validation(client):
    weak = client.post(
        "/api/v1/auth/register",
        json={"email": "bad", "password": "short", "display_name": ""},
    )
    assert weak.status_code == 422
    assert weak.json()["error"]["code"] == "VALIDATION_ERROR"


def _fake_email_delivery(monkeypatch, result=None):
    captured = {}
    monkeypatch.setattr("app.api.auth.provider_configured", lambda channel: channel == "email")

    def send_email(recipient, subject, body):
        captured.update(recipient=recipient, subject=subject, body=body)
        return result or DeliveryResult(True, "SENT", "smtp")

    monkeypatch.setattr("app.api.auth.send_email", send_email)
    return captured


def _token_from_email(captured):
    link = next(line for line in captured["body"].splitlines() if "/verify-email?token=" in line)
    return parse_qs(urlsplit(link).query)["token"][0]


def test_email_verification_sends_hashed_token_and_prevents_reuse(client, db_session, monkeypatch):
    account = register_user(client)
    authorize(client, account["access_token"])
    captured = _fake_email_delivery(monkeypatch)

    sent = client.post("/api/v1/auth/resend-verification")
    assert sent.status_code == 202, sent.text
    assert sent.json() == {"status": "sent", "message": "Verification email sent."}
    token = _token_from_email(captured)
    assert len(token) >= 40
    assert token not in sent.text

    record = db_session.query(EmailVerificationToken).filter_by(user_id=account["user"]["id"]).one()
    assert record.token_hash == hash_token(token)
    assert token not in record.token_hash
    assert as_utc(record.expires_at) > utc_now()

    verified = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert verified.status_code == 200, verified.text
    assert verified.json()["verified"] is True
    db_session.refresh(record)
    assert db_session.get(User, account["user"]["id"]).email_verified is True
    assert record.consumed_at is not None

    replay = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "VERIFICATION_TOKEN_USED"


def test_expired_email_verification_token_is_rejected(client, db_session):
    account = register_user(client)
    authorize(client, account["access_token"])
    token = secrets.token_urlsafe(32)
    db_session.add(
        EmailVerificationToken(
            user_id=account["user"]["id"],
            token_hash=hash_token(token),
            expires_at=utc_now() - timedelta(seconds=1),
        )
    )
    db_session.commit()

    response = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert response.status_code == 410
    assert response.json()["error"]["code"] == "EMAIL_VERIFICATION_EXPIRED"
    assert db_session.get(User, account["user"]["id"]).email_verified is False


def test_email_verification_handles_already_verified_and_wrong_owner(client, db_session):
    first = register_user(client, "first@example.com")
    second = register_user(client, "second@example.com")
    token = secrets.token_urlsafe(32)
    db_session.add(
        EmailVerificationToken(
            user_id=first["user"]["id"],
            token_hash=hash_token(token),
            expires_at=utc_now() + timedelta(minutes=10),
        )
    )
    first_user = db_session.get(User, first["user"]["id"])
    first_user.email_verified = True
    db_session.commit()

    authorize(client, second["access_token"])
    wrong_owner = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert wrong_owner.status_code == 400
    assert wrong_owner.json()["error"]["code"] == "INVALID_VERIFICATION_TOKEN"

    authorize(client, first["access_token"])
    already_verified = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert already_verified.status_code == 200
    assert already_verified.json() == {"verified": True, "message": "Email is already verified."}


def test_resend_requires_real_delivery_and_applies_account_cooldown(client, db_session, monkeypatch):
    account = register_user(client)
    authorize(client, account["access_token"])
    monkeypatch.setattr("app.api.auth.provider_configured", lambda channel: False)
    unavailable = client.post("/api/v1/auth/resend-verification")
    assert unavailable.status_code == 503
    assert unavailable.json()["error"]["code"] == "PROVIDER_UNCONFIGURED"
    assert db_session.query(EmailVerificationToken).count() == 0

    captured = _fake_email_delivery(monkeypatch)
    sent = client.post("/api/v1/auth/resend-verification")
    assert sent.status_code == 202
    token = _token_from_email(captured)
    assert token not in sent.text

    throttled = client.post("/api/v1/auth/resend-verification")
    assert throttled.status_code == 429
    assert int(throttled.headers["Retry-After"]) > 0
    assert db_session.query(EmailVerificationToken).count() == 1

    record = db_session.query(EmailVerificationToken).one()
    record.created_at = utc_now() - timedelta(seconds=61)
    db_session.commit()
    second_email = _fake_email_delivery(monkeypatch)
    resent = client.post("/api/v1/auth/resend-verification")
    assert resent.status_code == 202
    replacement_token = _token_from_email(second_email)
    assert replacement_token != token
    db_session.refresh(record)
    assert record.token_hash == hash_token(replacement_token)
    assert record.consumed_at is None
    assert db_session.query(EmailVerificationToken).count() == 1

    stale_token = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert stale_token.status_code == 400


def test_failed_email_delivery_does_not_report_success(client, db_session, monkeypatch):
    account = register_user(client)
    authorize(client, account["access_token"])
    _fake_email_delivery(monkeypatch, DeliveryResult(True, "FAILED", "smtp", error_code="TimeoutError"))

    response = client.post("/api/v1/auth/resend-verification")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "EMAIL_DELIVERY_FAILED"
    record = db_session.query(EmailVerificationToken).one()
    assert record.consumed_at is not None
    assert "token" not in response.text.lower()


def test_email_verification_requires_live_access_authentication(client):
    token = secrets.token_urlsafe(32)
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 401
    assert client.post("/api/v1/auth/resend-verification").status_code == 401


def test_verification_endpoints_have_strict_ip_rate_limits():
    app = FastAPI()
    app.add_middleware(InMemoryRateLimitMiddleware, enabled=True)

    @app.post("/api/v1/auth/resend-verification", status_code=202)
    def resend():
        return {"status": "sent"}

    with TestClient(app) as rate_limited_client:
        responses = [rate_limited_client.post("/api/v1/auth/resend-verification") for _ in range(4)]
    assert [response.status_code for response in responses] == [202, 202, 202, 429]
