import re
import secrets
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
from app.integrations.providers import provider_configured, send_email
from app.models import (
    EmailVerificationToken,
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
from app.schemas import (
    EmailVerificationIn,
    EmailVerificationOut,
    LoginIn,
    LogoutIn,
    RefreshIn,
    RegisterIn,
    VerificationEmailSentOut,
    WebSocketTicketIn,
)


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


@router.post("/verify-email", response_model=EmailVerificationOut)
def verify_email(payload: EmailVerificationIn, request: Request, db: DbSession, user: CurrentUser):
    candidate = (
        db.query(EmailVerificationToken)
        .filter(EmailVerificationToken.token_hash == hash_token(payload.token))
        .first()
    )
    if candidate is None or candidate.user_id != user.id:
        raise HTTPException(status_code=400, detail={"code": "INVALID_VERIFICATION_TOKEN", "message": "Verification token is invalid."})
    locked_user = db.query(User).filter(User.id == user.id).with_for_update().first()
    if locked_user is None or locked_user.disabled_at is not None:
        raise unauthorized("TOKEN_REVOKED")
    now = utc_now()
    record = (
        db.query(EmailVerificationToken)
        .filter(EmailVerificationToken.token_hash == hash_token(payload.token))
        .with_for_update()
        .first()
    )
    if record is None or record.user_id != locked_user.id:
        raise HTTPException(status_code=400, detail={"code": "INVALID_VERIFICATION_TOKEN", "message": "Verification token is invalid."})
    if record.consumed_at is not None:
        raise HTTPException(status_code=409, detail={"code": "VERIFICATION_TOKEN_USED", "message": "Verification token has already been used."})
    if as_utc(record.expires_at) <= now:
        raise HTTPException(status_code=410, detail={"code": "EMAIL_VERIFICATION_EXPIRED", "message": "Verification token has expired."})

    if locked_user.email_verified:
        record.consumed_at = now
        audit(db, "auth.email_verification.already_verified", "user", locked_user.id, locked_user.id, request.client.host if request.client else None)
        db.commit()
        return {"verified": True, "message": "Email is already verified."}

    record.consumed_at = now
    locked_user.email_verified = True
    audit(db, "auth.email_verification.complete", "user", locked_user.id, locked_user.id, request.client.host if request.client else None)
    db.commit()
    return {"verified": True, "message": "Email verified."}


@router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED, response_model=VerificationEmailSentOut)
def resend_verification(request: Request, db: DbSession, user: CurrentUser):
    user = db.query(User).filter(User.id == user.id).with_for_update().first()
    if user is None or user.disabled_at is not None:
        raise unauthorized("TOKEN_REVOKED")
    if user.email_verified:
        raise HTTPException(status_code=409, detail={"code": "EMAIL_ALREADY_VERIFIED", "message": "Email is already verified."})
    if not provider_configured("email"):
        raise HTTPException(status_code=503, detail={"code": "PROVIDER_UNCONFIGURED", "message": "Email delivery is unavailable."})

    now = utc_now()
    latest = (
        db.query(EmailVerificationToken)
        .filter(EmailVerificationToken.user_id == user.id)
        .order_by(EmailVerificationToken.created_at.desc())
        .first()
    )
    if latest is not None:
        elapsed = now - as_utc(latest.created_at)
        if elapsed < timedelta(seconds=60):
            retry_after = max(1, int((timedelta(seconds=60) - elapsed).total_seconds()))
            raise HTTPException(
                status_code=429,
                headers={"Retry-After": str(retry_after)},
                detail={"code": "RATE_LIMITED", "message": "Please wait before requesting another verification email."},
            )

    token = secrets.token_urlsafe(32)
    token_record = latest
    if token_record is None:
        token_record = EmailVerificationToken(user_id=user.id)
        db.add(token_record)
    token_record.token_hash = hash_token(token)
    token_record.expires_at = now + timedelta(minutes=settings.email_verification_token_minutes)
    token_record.consumed_at = None
    token_record.created_at = now
    audit(db, "auth.email_verification.send_requested", "user", user.id, user.id, request.client.host if request.client else None)
    db.commit()

    verify_url = f"{settings.frontend_base_url}/verify-email?token={token}"
    try:
        result = send_email(
            user.email,
            "Verify your HushGuard email",
            f"Use this one-time link within {settings.email_verification_token_minutes} minutes to verify your email:\n\n{verify_url}\n",
        )
    except Exception as exc:
        token_record.consumed_at = utc_now()
        audit(
            db,
            "auth.email_verification.send_failed",
            "user",
            user.id,
            user.id,
            request.client.host if request.client else None,
            {"provider": "smtp", "error_code": type(exc).__name__[:80]},
        )
        db.commit()
        raise HTTPException(status_code=503, detail={"code": "EMAIL_DELIVERY_FAILED", "message": "Verification email could not be sent."}) from exc
    if not result.configured or result.status != "SENT":
        token_record.consumed_at = utc_now()
        audit(
            db,
            "auth.email_verification.send_failed",
            "user",
            user.id,
            user.id,
            request.client.host if request.client else None,
            {"provider": result.provider, "error_code": result.error_code or "EMAIL_DELIVERY_FAILED"},
        )
        db.commit()
        code = "PROVIDER_UNCONFIGURED" if not result.configured else "EMAIL_DELIVERY_FAILED"
        raise HTTPException(status_code=503, detail={"code": code, "message": "Verification email could not be sent."})

    audit(db, "auth.email_verification.send_accepted", "user", user.id, user.id, request.client.host if request.client else None)
    db.commit()
    return {"status": "sent", "message": "Verification email sent."}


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
    if payload.scope == "notifications":
        if contact is not None:
            raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Contact credentials cannot open notification streams."})
        if payload.resource_id is not None and str(payload.resource_id) != user.id:
            raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Notification tickets are limited to the authenticated user."})
        resource_id = user.id
        allowed = True
    elif payload.scope == "emergency":
        resource_id = str(payload.resource_id)
        resource = db.get(EmergencyEvent, str(payload.resource_id))
        allowed = bool(resource and resource.owner_id == user.id and resource.status in {"OPEN", "ACKNOWLEDGED"})
        if contact:
            allowed = allowed and claims.get("event_id") == resource.id and "emergency:acknowledge" in claims.get("scope", [])
    elif payload.scope == "location":
        resource_id = str(payload.resource_id)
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
    if not allowed:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "WebSocket resource was not found."})
    jti = uuid.uuid4().hex + uuid.uuid4().hex
    ticket = create_token(
        user.id,
        "ws",
        timedelta(seconds=60),
        {"jti": jti, "scope": payload.scope, "resource_id": resource_id},
    )
    db.add(
        WebSocketTicket(
            id=jti,
            user_id=user.id,
            contact_id=contact_id,
            contact_auth_version=contact.auth_version if contact else None,
            scope=payload.scope,
            resource_id=resource_id,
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
