import re
import uuid
from datetime import timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbSession, unauthorized
from app.core.audit import audit
from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_token,
    decode_token,
    hash_password,
    hash_token,
    new_refresh_token,
    verify_password,
)
from app.core.time import as_utc, iso_utc, utc_now
from app.models import (
    EmergencyEvent,
    LocationSessionContact,
    LocationSharingSession,
    PrivacySetting,
    RefreshToken,
    TrustedContact,
    User,
    UserProfile,
    WebSocketTicket,
)
from app.schemas import LoginIn, LogoutIn, RefreshIn, RegisterIn, WebSocketTicketIn


router = APIRouter(prefix="/auth", tags=["Authentication"])
optional_bearer = HTTPBearer(auto_error=False)
_dummy_hash = hash_password("not-a-real-user-password")
_common_passwords = {"passwordpassword", "123456789012", "qwertyuiop12", "letmeinletmein"}


def _validate_password(password: str) -> None:
    if password.lower() in _common_passwords:
        raise HTTPException(status_code=422, detail={"code": "WEAK_PASSWORD", "message": "Choose a less common password."})
    classes = sum((bool(re.search(pattern, password)) for pattern in (r"[a-z]", r"[A-Z]", r"[0-9]", r"[^A-Za-z0-9]")))
    if classes < 3:
        raise HTTPException(status_code=422, detail={"code": "WEAK_PASSWORD", "message": "Password must use at least three character classes."})


def _token_pair(db: Session, user: User, family_id: str | None = None) -> dict:
    refresh = new_refresh_token()
    now = utc_now()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh),
            family_id=family_id or str(uuid.uuid4()),
            expires_at=now + timedelta(days=settings.refresh_token_days),
        )
    )
    return {
        "access_token": create_access_token(user.id, user.role),
        "refresh_token": refresh,
        "token_type": "Bearer",
        "expires_in": settings.access_token_minutes * 60,
    }


def _public_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "email_verified": user.email_verified,
        "display_name": user.display_name,
        "created_at": iso_utc(user.created_at),
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, request: Request, db: DbSession):
    _validate_password(payload.password)
    email = str(payload.email).lower()
    user = User(email=email, password_hash=hash_password(payload.password), display_name=payload.display_name)
    db.add(user)
    try:
        db.flush()
        db.add(UserProfile(user_id=user.id))
        db.add(
            PrivacySetting(
                user_id=user.id,
                audio_retention_days=settings.audio_retention_days_default,
                location_history_retention_days=settings.location_retention_days_default,
            )
        )
        tokens = _token_pair(db, user)
        audit(db, "auth.register", "user", user.id, user.id, request.client.host if request.client else None)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "EMAIL_EXISTS", "message": "An account with this email already exists."}) from exc
    return {**tokens, "user": _public_user(user)}


@router.post("/login")
def login(payload: LoginIn, request: Request, db: DbSession):
    user = db.query(User).filter(User.email == str(payload.email).lower()).first()
    valid = verify_password(payload.password, user.password_hash if user else _dummy_hash)
    if not user or not valid or user.disabled_at is not None:
        raise HTTPException(status_code=401, detail={"code": "INVALID_CREDENTIALS", "message": "Email or password is incorrect."})
    tokens = _token_pair(db, user)
    audit(db, "auth.login", "user", user.id, user.id, request.client.host if request.client else None)
    db.commit()
    return {**tokens, "user": _public_user(user)}


@router.post("/refresh")
def refresh(payload: RefreshIn, db: DbSession):
    token_hash = hash_token(payload.refresh_token)
    record = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).with_for_update().first()
    if record is None:
        raise unauthorized("TOKEN_REVOKED")
    if record.revoked_at is not None:
        db.query(RefreshToken).filter(RefreshToken.family_id == record.family_id, RefreshToken.revoked_at.is_(None)).update(
            {RefreshToken.revoked_at: utc_now()}, synchronize_session=False
        )
        db.commit()
        raise unauthorized("TOKEN_REVOKED")
    if as_utc(record.expires_at) <= utc_now():
        record.revoked_at = utc_now()
        db.commit()
        raise unauthorized("TOKEN_EXPIRED")
    user = db.get(User, record.user_id)
    if user is None or user.disabled_at is not None:
        raise unauthorized("TOKEN_REVOKED")
    family = record.family_id
    record.revoked_at = utc_now()
    tokens = _token_pair(db, user, family)
    db.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(payload: LogoutIn, user: CurrentUser, db: DbSession):
    record = db.query(RefreshToken).filter(RefreshToken.token_hash == hash_token(payload.refresh_token)).first()
    if record is None or record.user_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Session was not found."})
    if record.revoked_at is None:
        db.query(RefreshToken).filter(
            RefreshToken.family_id == record.family_id,
            RefreshToken.revoked_at.is_(None),
        ).update({RefreshToken.revoked_at: utc_now()}, synchronize_session=False)
        db.commit()
    return None


@router.get("/me")
def me(user: CurrentUser):
    return _public_user(user)


@router.post("/ws-ticket", status_code=status.HTTP_201_CREATED)
def issue_ws_ticket(
    payload: WebSocketTicketIn,
    request: Request,
    db: DbSession,
    credentials: HTTPAuthorizationCredentials | None = Depends(optional_bearer),
):
    if credentials is None:
        raise unauthorized()
    try:
        claims = decode_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise unauthorized("TOKEN_EXPIRED") from exc
    contact = None
    if claims.get("typ") == "access":
        user = db.get(User, claims.get("sub", ""))
        if user is None or user.disabled_at is not None:
            raise unauthorized("TOKEN_REVOKED")
        contact_id = None
    elif claims.get("typ") == "contact_action" and payload.scope in {"emergency", "location"}:
        contact = db.get(TrustedContact, claims.get("sub", ""))
        if contact is None or claims.get("contact_version", 1) != contact.auth_version:
            raise unauthorized("TOKEN_REVOKED")
        user = db.get(User, contact.owner_id)
        if user is None or user.disabled_at is not None:
            raise unauthorized("TOKEN_REVOKED")
        contact_id = contact.id
    else:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "This credential cannot open a WebSocket."})
    if payload.scope == "emergency":
        resource = db.get(EmergencyEvent, str(payload.resource_id))
        allowed = bool(resource and resource.owner_id == user.id and resource.status in {"OPEN", "ACKNOWLEDGED"})
        if contact:
            allowed = allowed and claims.get("event_id") == resource.id and "emergency:acknowledge" in claims.get("scope", [])
    elif payload.scope == "location":
        resource = db.get(LocationSharingSession, str(payload.resource_id))
        allowed = bool(
            resource
            and resource.owner_id == user.id
            and resource.status == "ACTIVE"
            and as_utc(resource.expires_at) > utc_now()
        )
        if contact and resource:
            allowed = (
                allowed
                and claims.get("event_id") == resource.event_id
                and "location:read" in claims.get("scope", [])
                and db.query(LocationSessionContact)
                .filter(
                    LocationSessionContact.session_id == resource.id,
                    LocationSessionContact.contact_id == contact.id,
                )
                .first()
                is not None
            )
    else:
        allowed = contact is None and str(payload.resource_id) == user.id
    if not allowed:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "WebSocket resource was not found."})
    jti = uuid.uuid4().hex + uuid.uuid4().hex
    ticket = create_token(
        user.id,
        "ws",
        timedelta(seconds=60),
        {"jti": jti, "scope": payload.scope, "resource_id": str(payload.resource_id)},
    )
    db.add(
        WebSocketTicket(
            id=jti,
            user_id=user.id,
            contact_id=contact_id,
            contact_auth_version=contact.auth_version if contact else None,
            scope=payload.scope,
            resource_id=str(payload.resource_id),
            expires_at=utc_now() + timedelta(seconds=60),
        )
    )
    audit(
        db,
        "websocket.ticket.issue",
        "websocket_ticket",
        actor_user_id=user.id,
        ip_address=request.client.host if request.client else None,
        details={"scope": payload.scope, "contact_id": contact_id},
    )
    db.commit()
    return {"ticket": ticket, "expires_at": iso_utc(utc_now() + timedelta(seconds=60))}
