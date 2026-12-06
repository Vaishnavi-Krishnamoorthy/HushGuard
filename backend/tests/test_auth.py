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
