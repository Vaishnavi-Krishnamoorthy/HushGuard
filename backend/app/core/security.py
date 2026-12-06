import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHash, VerifyMismatchError

from app.core.config import settings


password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return password_hasher.verify(encoded, password)
    except (VerifyMismatchError, InvalidHash):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def create_token(
    subject: str,
    token_type: str,
    expires_delta: timedelta,
    extra: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "typ": token_type,
        "iat": now,
        "exp": now + expires_delta,
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.jwt_secret_key.get_secret_value(), algorithm=settings.jwt_algorithm)


def create_access_token(user_id: str, role: str = "user") -> str:
    return create_token(
        user_id,
        "access",
        timedelta(minutes=settings.access_token_minutes),
        {"role": role},
    )


def create_contact_action_token(owner_id: str, contact_id: str, event_id: str, contact_version: int = 1) -> str:
    return create_token(
        contact_id,
        "contact_action",
        timedelta(hours=24),
        {
            "owner_id": owner_id,
            "event_id": event_id,
            "scope": ["emergency:acknowledge", "location:read"],
            "contact_version": contact_version,
        },
    )


def create_ws_ticket(user_id: str, scope: str, resource_id: str) -> tuple[str, str]:
    ticket_id = secrets.token_urlsafe(32)
    token = create_token(
        user_id,
        "ws",
        timedelta(seconds=60),
        {"jti": ticket_id, "scope": scope, "resource_id": resource_id},
    )
    return ticket_id, token


def decode_token(token: str, expected_type: str | None = None) -> dict[str, Any]:
    payload = jwt.decode(
        token,
        settings.jwt_secret_key.get_secret_value(),
        algorithms=[settings.jwt_algorithm],
        options={"require": ["exp", "sub", "typ"]},
    )
    if expected_type and payload.get("typ") != expected_type:
        raise jwt.InvalidTokenError("Unexpected token type.")
    return payload
