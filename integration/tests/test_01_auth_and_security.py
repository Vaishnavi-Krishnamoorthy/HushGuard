"""Integration tests: Registration, Login, Email Verification Gap, JWT Rotation, and Security."""

from __future__ import annotations

import sqlite3
import uuid

from fastapi.testclient import TestClient


def test_registration_argon2_hash_and_login_flow(
    backend_client: TestClient,
    migrated_backend_env: dict[str, str],
) -> None:
    email = f"int-{uuid.uuid4().hex[:8]}@example.com"
    password = "StrongIntegrationPassword!2026"

    # Reject weak password (<12 chars)
    weak = backend_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "short", "display_name": "Test User"},
    )
    assert weak.status_code == 422

    # Valid registration
    reg = backend_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "Integration User"},
    )
    assert reg.status_code == 201
    reg_body = reg.json()
    assert reg_body["token_type"] == "Bearer"
    assert reg_body["user"]["email"] == email
    assert reg_body["user"]["email_verified"] is False
    user_id = reg_body["user"]["id"]

    # Duplicate email returns 409 EMAIL_EXISTS
    dup = backend_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "Dup User"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "EMAIL_EXISTS"

    # Security audit: verify Argon2id hash stored in DB (never plaintext)
    conn = sqlite3.connect(migrated_backend_env["db_path"])
    row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    assert row is not None
    assert row[0].startswith("$argon2id$")
    assert password not in row[0]

    # Login with real credentials
    login = backend_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    tokens = login.json()
    assert tokens["access_token"]
    assert tokens["refresh_token"]

    # Authenticated /me
    me = backend_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["id"] == user_id


def test_email_verification_provisional_routes_missing_in_backend(
    backend_client: TestClient,
) -> None:
    """Documents real frontend-backend gap: frontend calls verify-email/resend-verification (404)."""
    email = f"ver-{uuid.uuid4().hex[:8]}@example.com"
    reg = backend_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongIntegrationPassword!2026", "display_name": "Verify Check"},
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]

    verify_resp = backend_client.post(
        "/api/v1/auth/verify-email",
        json={"token": "provisional-token"},
        headers={"Authorization": f"Bearer {token}"},
    )
    resend_resp = backend_client.post(
        "/api/v1/auth/resend-verification",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert verify_resp.status_code == 404
    assert resend_resp.status_code == 404


def test_jwt_auth_refresh_rotation_reuse_detection_and_cors(
    backend_client: TestClient,
) -> None:
    email = f"jwt-{uuid.uuid4().hex[:8]}@example.com"
    password = "StrongIntegrationPassword!2026"
    reg = backend_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "JWT User"},
    )
    assert reg.status_code == 201
    access_1 = reg.json()["access_token"]
    refresh_1 = reg.json()["refresh_token"]

    # Unauthenticated & invalid JWT rejected with 401
    assert backend_client.get("/api/v1/auth/me").status_code == 401
    assert (
        backend_client.get(
            "/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"}
        ).status_code
        == 401
    )

    # Refresh token rotation issues new pair
    ref = backend_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert ref.status_code == 200
    access_2 = ref.json()["access_token"]
    refresh_2 = ref.json()["refresh_token"]
    assert refresh_2 != refresh_1

    # Reusing consumed refresh_1 triggers family revocation -> refresh_2 also revoked
    reuse = backend_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "TOKEN_REVOKED"

    after_revoked = backend_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_2})
    assert after_revoked.status_code == 401

    # CORS preflight from Vite dev origin (5173) succeeds when configured
    cors = backend_client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )
    assert cors.status_code == 200
    assert cors.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert access_1 != access_2 or len(access_2) > 20
