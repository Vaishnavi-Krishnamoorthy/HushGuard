import hashlib
import hmac
import secrets
from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError

from app.api.auth import _validate_password
from app.api.deps import CurrentUser, DbSession
from app.api.serializers import contact_json, privacy_json, profile_json
from app.core.audit import audit
from app.core.config import settings
from app.core.security import verify_password
from app.core.time import as_utc, iso_utc, utc_now
from app.integrations.providers import provider_configured, send_verification_code
from app.models import (
    AccountDeletionRequest,
    ContactVerificationChallenge,
    LocationSessionContact,
    LocationSharingSession,
    Notification,
    NotificationDeliveryAttempt,
    PrivacySetting,
    RefreshToken,
    TrustedContact,
    UserProfile,
)
from app.schemas import (
    ContactIn,
    ContactVerifyIn,
    DeleteAccountIn,
    ProfileUpdateIn,
    VerificationChallengeIn,
)


router = APIRouter(tags=["Users and contacts"])


def _disable_pending_contact_notifications(db: DbSession, contact_id: str, error_code: str) -> None:
    rows = db.query(Notification).filter(
        Notification.contact_id == contact_id,
        Notification.status == "QUEUED",
    ).all()
    for row in rows:
        row.status = "DISABLED"
        db.add(NotificationDeliveryAttempt(
            notification_id=row.id,
            provider=row.channel,
            status="DISABLED",
            error_code=error_code,
        ))


@router.get("/users/me")
def get_profile(user: CurrentUser, db: DbSession):
    return profile_json(user, db.query(UserProfile).filter(UserProfile.user_id == user.id).first())


@router.put("/users/me")
def update_profile(payload: ProfileUpdateIn, user: CurrentUser, db: DbSession):
    profile = db.query(UserProfile).filter(UserProfile.user_id == user.id).first()
    if profile is None:
        profile = UserProfile(user_id=user.id)
        db.add(profile)
    values = payload.model_dump(exclude_unset=True)
    if "display_name" in values:
        if values["display_name"] is None:
            raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "display_name cannot be null."})
        user.display_name = values.pop("display_name")
    if "phone_number_e164" in values and values["phone_number_e164"]:
        phone = values["phone_number_e164"]
        if not phone.startswith("+") or not phone[1:].isdigit() or not 8 <= len(phone[1:]) <= 15:
            raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "phone_number_e164 must be E.164."})
    if "timezone" in values and values["timezone"]:
        try:
            ZoneInfo(values["timezone"])
        except ZoneInfoNotFoundError as exc:
            raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "timezone must be a recognized IANA zone."}) from exc
    for key, value in values.items():
        setattr(profile, key, value)
    db.commit()
    db.refresh(user)
    db.refresh(profile)
    return profile_json(user, profile)


@router.delete("/users/me", status_code=status.HTTP_202_ACCEPTED)
def delete_account(payload: DeleteAccountIn, request: Request, user: CurrentUser, db: DbSession):
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail={"code": "INVALID_CREDENTIALS", "message": "Re-authentication failed."})
    now = utc_now()
    purge_after = now + timedelta(days=30)
    user.disabled_at = now
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).update(
        {RefreshToken.revoked_at: now}, synchronize_session=False
    )
    db.query(LocationSharingSession).filter(
        LocationSharingSession.owner_id == user.id,
        LocationSharingSession.status == "ACTIVE",
    ).update({LocationSharingSession.status: "STOPPED", LocationSharingSession.stopped_at: now}, synchronize_session=False)
    db.add(AccountDeletionRequest(user_id=user.id, requested_at=now, purge_after=purge_after))
    audit(db, "user.deletion.requested", "user", user.id, user.id, request.client.host if request.client else None)
    db.commit()
    return {"status": "deletion_scheduled", "requested_at": iso_utc(now), "purge_after": iso_utc(purge_after)}


@router.get("/contacts")
def list_contacts(user: CurrentUser, db: DbSession, page: int = 1, page_size: int = 25):
    if page < 1 or not 1 <= page_size <= 100:
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "Invalid page or page_size."})
    query = db.query(TrustedContact).filter(TrustedContact.owner_id == user.id).order_by(TrustedContact.created_at.desc())
    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [contact_json(item) for item in items], "page": page, "page_size": page_size, "total": total}


@router.post("/contacts", status_code=status.HTTP_201_CREATED)
def create_contact(payload: ContactIn, request: Request, user: CurrentUser, db: DbSession):
    if db.query(TrustedContact).filter(TrustedContact.owner_id == user.id).count() >= 10:
        raise HTTPException(status_code=409, detail={"code": "CONTACT_LIMIT", "message": "A maximum of 10 trusted contacts is allowed."})
    contact = TrustedContact(
        owner_id=user.id,
        display_name=payload.display_name,
        phone_number_e164=payload.phone_number_e164,
        email=str(payload.email).lower() if payload.email else None,
        relationship_label=payload.relationship,
        notification_channels=payload.notification_channels,
        verified_channels=[],
    )
    db.add(contact)
    try:
        db.flush()
        audit(db, "contact.create", "trusted_contact", contact.id, user.id, request.client.host if request.client else None)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "DUPLICATE_CONTACT", "message": "A contact with this phone or email already exists."}) from exc
    return contact_json(contact)


@router.put("/contacts/{contact_id}")
def update_contact(contact_id: str, payload: ContactIn, request: Request, user: CurrentUser, db: DbSession):
    contact = db.query(TrustedContact).filter(TrustedContact.id == contact_id, TrustedContact.owner_id == user.id).first()
    if contact is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Contact was not found."})
    phone_changed = contact.phone_number_e164 != payload.phone_number_e164
    email_value = str(payload.email).lower() if payload.email else None
    email_changed = contact.email != email_value
    channels_changed = contact.notification_channels != payload.notification_channels
    contact.display_name = payload.display_name
    contact.phone_number_e164 = payload.phone_number_e164
    contact.email = email_value
    contact.relationship_label = payload.relationship
    contact.notification_channels = payload.notification_channels
    if phone_changed or email_changed or channels_changed:
        contact.verified_channels = []
        contact.auth_version += 1
        db.query(LocationSessionContact).filter(LocationSessionContact.contact_id == contact.id).delete(synchronize_session=False)
        _disable_pending_contact_notifications(db, contact.id, "CONTACT_UPDATED")
    try:
        audit(db, "contact.update", "trusted_contact", contact.id, user.id, request.client.host if request.client else None)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail={"code": "DUPLICATE_CONTACT", "message": "A contact with this phone or email already exists."}) from exc
    return contact_json(contact)


@router.delete("/contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(contact_id: str, request: Request, user: CurrentUser, db: DbSession):
    contact = db.query(TrustedContact).filter(TrustedContact.id == contact_id, TrustedContact.owner_id == user.id).first()
    if contact is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Contact was not found."})
    _disable_pending_contact_notifications(db, contact.id, "CONTACT_DELETED")
    audit(db, "contact.delete", "trusted_contact", contact.id, user.id, request.client.host if request.client else None)
    db.delete(contact)
    db.commit()
    return None


@router.post("/contacts/{contact_id}/verification-challenge", status_code=status.HTTP_202_ACCEPTED)
def start_contact_verification(
    contact_id: str,
    payload: VerificationChallengeIn,
    user: CurrentUser,
    db: DbSession,
):
    contact = db.query(TrustedContact).filter(TrustedContact.id == contact_id, TrustedContact.owner_id == user.id).first()
    if contact is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Contact was not found."})
    address = contact.phone_number_e164 if payload.channel == "sms" else contact.email
    if not address:
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "Contact does not have this channel."})
    if payload.channel not in (contact.notification_channels or []):
        raise HTTPException(status_code=422, detail={"code": "VALIDATION_ERROR", "message": "Channel is not enabled for this contact."})
    if not provider_configured(payload.channel):
        raise HTTPException(status_code=503, detail={"code": "PROVIDER_UNCONFIGURED", "message": f"{payload.channel} verification provider is not configured."})
    code = f"{secrets.randbelow(1_000_000):06d}"
    result = send_verification_code(payload.channel, address, code)
    if result.status != "SENT":
        raise HTTPException(status_code=503, detail={"code": result.error_code or "PROVIDER_UNAVAILABLE", "message": "Verification message could not be sent."})
    now = utc_now()
    challenge = ContactVerificationChallenge(
        contact_id=contact.id,
        channel=payload.channel,
        code_hash=hashlib.sha256(code.encode()).hexdigest(),
        expires_at=now + timedelta(minutes=10),
    )
    db.add(challenge)
    db.commit()
    return {"status": "sent", "channel": payload.channel, "expires_at": iso_utc(challenge.expires_at)}


@router.post("/contacts/{contact_id}/verify")
def verify_contact(contact_id: str, payload: ContactVerifyIn, user: CurrentUser, db: DbSession):
    contact = db.query(TrustedContact).filter(TrustedContact.id == contact_id, TrustedContact.owner_id == user.id).first()
    if contact is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Contact was not found."})
    challenge = (
        db.query(ContactVerificationChallenge)
        .filter(
            ContactVerificationChallenge.contact_id == contact.id,
            ContactVerificationChallenge.channel == payload.channel,
            ContactVerificationChallenge.consumed_at.is_(None),
        )
        .order_by(ContactVerificationChallenge.created_at.desc())
        .first()
    )
    now = utc_now()
    if challenge is None or as_utc(challenge.expires_at) <= now or challenge.attempts >= 5:
        raise HTTPException(status_code=400, detail={"code": "VERIFICATION_EXPIRED", "message": "A valid verification challenge is required."})
    challenge.attempts += 1
    expected = hashlib.sha256(payload.code.encode()).hexdigest()
    if not hmac.compare_digest(challenge.code_hash, expected):
        if challenge.attempts >= 5:
            challenge.consumed_at = now
        db.commit()
        raise HTTPException(status_code=400, detail={"code": "INVALID_VERIFICATION_CODE", "message": "Verification code is incorrect."})
    challenge.consumed_at = now
    contact.verified_channels = sorted(set(contact.verified_channels or []) | {payload.channel})
    audit(db, "contact.verified", "trusted_contact", contact.id, user.id)
    db.commit()
    return contact_json(contact)
