from datetime import datetime, timedelta
import hashlib
import json
import re
from typing import Annotated

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbSession, verify_ai_service
from app.api.serializers import emergency_json
from app.core.audit import audit
from app.core.security import decode_token
from app.core.time import as_utc, utc_now
from app.models import (
    EmergencyEvent,
    ConsentRecord,
    GPSLocation,
    LocationSharingSession,
    Notification,
    TrustedContact,
    User,
)
from app.schemas import AcknowledgeIn, EmergencyCreateIn, EmergencyStatusIn, ResolveIn
from app.services.notifications import latest_consent, queue_emergency_notifications
from app.websocket.manager import manager


router = APIRouter(prefix="/emergencies", tags=["Emergencies"])
optional_bearer = HTTPBearer(auto_error=False)


def _problem(code: str, message: str, status_code: int) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _check_timestamp(value, *, max_age: timedelta = timedelta(hours=24)) -> None:
    now = utc_now()
    point = as_utc(value)
    if point > now + timedelta(minutes=10):
        raise _problem("VALIDATION_ERROR", "Timestamp is too far in the future.", 422)
    if point < now - max_age:
        raise _problem("VALIDATION_ERROR", "Timestamp is too old.", 422)


def _check_filter_timestamp(value: datetime | None, name: str) -> None:
    if value is None:
        return
    if value.tzinfo is None or value.utcoffset() is None:
        raise _problem("VALIDATION_ERROR", f"{name} must include a UTC offset.", 422)
    point = as_utc(value)
    now = utc_now()
    if point > now + timedelta(minutes=10):
        raise _problem("VALIDATION_ERROR", f"{name} is too far in the future.", 422)
    if point < now - timedelta(days=90):
        raise _problem("VALIDATION_ERROR", "Event history is limited to 90 days.", 422)


def _contact_claims(db: Session, token: str, event: EmergencyEvent, required_scope: str) -> TrustedContact:
    try:
        claims = decode_token(token, "contact_action")
    except jwt.PyJWTError as exc:
        raise _problem("TOKEN_EXPIRED", "Contact action token is invalid or expired.", 401) from exc
    scopes = claims.get("scope", [])
    contact = db.get(TrustedContact, claims.get("sub", ""))
    if (
        contact is None
        or claims.get("event_id") != event.id
        or claims.get("owner_id") != event.owner_id
        or contact.owner_id != event.owner_id
        or not contact.verified_channels
        or claims.get("contact_version", 1) != contact.auth_version
        or event.status not in {"OPEN", "ACKNOWLEDGED"}
        or required_scope not in scopes
    ):
        raise _problem("FORBIDDEN", "This contact token is not authorized for the event.", 403)
    return contact


def _event_for_user(db: Session, event_id: str, user: User) -> EmergencyEvent:
    event = db.get(EmergencyEvent, event_id)
    if event is None or event.owner_id != user.id:
        raise _problem("NOT_FOUND", "Emergency event was not found.", 404)
    return event


def _authorize_event(
    db: Session,
    event_id: str,
    credentials: HTTPAuthorizationCredentials | None,
    contact_scope: str | None = None,
) -> tuple[EmergencyEvent, User | None, TrustedContact | None]:
    if credentials is None:
        raise _problem("UNAUTHORIZED", "Authentication required.", 401)
    event = db.get(EmergencyEvent, event_id)
    if event is None:
        raise _problem("NOT_FOUND", "Emergency event was not found.", 404)
    try:
        claims = decode_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise _problem("TOKEN_EXPIRED", "Credential is invalid or expired.", 401) from exc
    if claims.get("typ") == "access":
        user = db.get(User, claims.get("sub", ""))
        if user is None or user.disabled_at is not None:
            raise _problem("TOKEN_REVOKED", "Account is unavailable.", 401)
        if user.id != event.owner_id:
            raise _problem("NOT_FOUND", "Emergency event was not found.", 404)
        return event, user, None
    if claims.get("typ") == "contact_action" and contact_scope:
        contact = _contact_claims(db, credentials.credentials, event, contact_scope)
        return event, None, contact
    raise _problem("FORBIDDEN", "Credential cannot access this resource.", 403)


def _event_list_query(db: Session, owner_id: str):
    return db.query(EmergencyEvent).filter(EmergencyEvent.owner_id == owner_id).order_by(EmergencyEvent.created_at.desc())


@router.post("", status_code=201)
def create_emergency(
    payload: EmergencyCreateIn,
    request: Request,
    background_tasks: BackgroundTasks,
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(optional_bearer)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    if not idempotency_key or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", idempotency_key):
        raise _problem("VALIDATION_ERROR", "Idempotency-Key header is required (1–128 characters).", 422)
    canonical_request = json.dumps(payload.model_dump(mode="json", exclude_none=True), sort_keys=True, separators=(",", ":"))
    request_fingerprint = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
    _check_timestamp(payload.occurred_at)
    _check_timestamp(payload.detection.timestamp)
    if credentials is None:
        raise _problem("UNAUTHORIZED", "Authentication required.", 401)

    if payload.source == "ai_engine":
        if not verify_ai_service(credentials):
            raise _problem("FORBIDDEN", "AI service credential is invalid.", 403)
        if payload.subject_user_id is None:
            raise _problem("VALIDATION_ERROR", "AI service requests require subject_user_id.", 422)
        owner = db.get(User, str(payload.subject_user_id))
        if owner is None or owner.disabled_at is not None:
            raise _problem("NOT_FOUND", "Target account was not found.", 404)
    else:
        try:
            claims = decode_token(credentials.credentials, "access")
        except jwt.PyJWTError as exc:
            raise _problem("UNAUTHORIZED", "User access token is invalid or expired.", 401) from exc
        owner = db.get(User, claims.get("sub", ""))
        if owner is None or owner.disabled_at is not None:
            raise _problem("TOKEN_REVOKED", "Account is unavailable.", 401)
        if payload.subject_user_id is not None:
            raise _problem("VALIDATION_ERROR", "subject_user_id is allowed only for the AI service.", 422)

    duplicate = (
        db.query(EmergencyEvent)
        .filter(
            EmergencyEvent.owner_id == owner.id,
            EmergencyEvent.idempotency_key == idempotency_key,
        )
        .first()
    )
    if duplicate is None:
        duplicate = (
            db.query(EmergencyEvent)
            .filter(
                EmergencyEvent.owner_id == owner.id,
                EmergencyEvent.source == payload.source,
                EmergencyEvent.source_event_id == str(payload.source_event_id),
            )
            .first()
        )
    if duplicate:
        same = duplicate.idempotency_key == idempotency_key and duplicate.request_fingerprint == request_fingerprint
        if not same:
            raise _problem("DUPLICATE_EVENT", "source_event_id was already used for a different event.", 409)
        return JSONResponse(status_code=200, content=emergency_json(db, duplicate))

    if payload.location:
        consent = latest_consent(db, owner.id, "LIVE_LOCATION")
        if consent is None or not consent.granted:
            raise _problem("CONSENT_REQUIRED", "LIVE_LOCATION consent is required to store event coordinates.", 403)
        if payload.consent_record_id is not None:
            selected_consent = db.get(ConsentRecord, str(payload.consent_record_id))
            if (
                selected_consent is None
                or selected_consent.user_id != owner.id
                or selected_consent.consent_type != "LIVE_LOCATION"
                or not selected_consent.granted
                or selected_consent.id != consent.id
            ):
                raise _problem("CONSENT_REQUIRED", "consent_record_id must identify the current LIVE_LOCATION grant.", 403)
        _check_timestamp(payload.location.recorded_at)

    event = EmergencyEvent(
        owner_id=owner.id,
        source=payload.source,
        source_event_id=str(payload.source_event_id),
        idempotency_key=idempotency_key,
        request_fingerprint=request_fingerprint,
        occurred_at=payload.occurred_at,
        detection_timestamp=payload.detection.timestamp,
        classification=payload.detection.classification,
        confidence=payload.detection.confidence,
        risk_score=payload.detection.risk_score,
        risk_level=payload.detection.risk_level,
        detection_events=payload.detection.events,
        model_version=payload.detection.model_version,
        status="OPEN",
    )
    db.add(event)
    db.flush()
    location_json = None
    if payload.location:
        location = GPSLocation(
            owner_id=owner.id,
            event_id=event.id,
            latitude=payload.location.latitude,
            longitude=payload.location.longitude,
            accuracy_m=payload.location.accuracy_m,
            recorded_at=payload.location.recorded_at,
        )
        db.add(location)
        db.flush()
        location_json = {
            "latitude": location.latitude,
            "longitude": location.longitude,
            "accuracy_m": location.accuracy_m,
            "recorded_at": location.recorded_at.isoformat(),
        }
    summary = queue_emergency_notifications(db, owner, event, location_json)
    audit(
        db,
        "emergency.create",
        "emergency_event",
        event.id,
        owner.id,
        request.client.host if request.client else None,
        {"source": payload.source, "risk_level": payload.detection.risk_level},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _problem("DUPLICATE_EVENT", "This source event has already been submitted.", 409) from exc
    db.refresh(event)
    queued = db.query(Notification).filter_by(event_id=event.id, status="QUEUED").all()
    for notification in queued:
        from app.services.notifications import deliver_notification_and_broadcast

        background_tasks.add_task(deliver_notification_and_broadcast, notification.id)
    response = emergency_json(db, event)
    response["notification_summary"] = summary
    background_tasks.add_task(
        manager.publish,
        f"emergency:{event.id}",
        {"type": "emergency.updated", "event_id": event.id, "status": event.status},
    )
    return response


@router.get("")
def list_emergencies(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(optional_bearer)],
    status_value: str | None = Query(default=None, alias="status"),
    risk_level: str | None = None,
    from_time: datetime | None = Query(default=None, alias="from"),
    to_time: datetime | None = Query(default=None, alias="to"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
):
    if credentials is None:
        raise _problem("UNAUTHORIZED", "Authentication required.", 401)
    try:
        claims = decode_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise _problem("TOKEN_EXPIRED", "Credential is invalid or expired.", 401) from exc
    if claims.get("typ") == "access":
        user = db.get(User, claims.get("sub", ""))
        if user is None or user.disabled_at is not None:
            raise _problem("TOKEN_REVOKED", "Account is unavailable.", 401)
        contact_view = False
        query = _event_list_query(db, user.id)
    elif claims.get("typ") == "contact_action":
        event_id = claims.get("event_id")
        event = db.get(EmergencyEvent, event_id) if event_id else None
        if event is None:
            raise _problem("NOT_FOUND", "Emergency event was not found.", 404)
        _contact_claims(db, credentials.credentials, event, "emergency:acknowledge")
        contact_view = True
        query = db.query(EmergencyEvent).filter(EmergencyEvent.id == event.id)
    else:
        raise _problem("FORBIDDEN", "Credential cannot access emergency events.", 403)
    if status_value:
        if status_value not in {"OPEN", "ACKNOWLEDGED", "RESOLVED", "CANCELLED"}:
            raise _problem("VALIDATION_ERROR", "Invalid emergency status.", 422)
        query = query.filter(EmergencyEvent.status == status_value)
    if risk_level:
        if risk_level not in {"NORMAL", "LOW", "ELEVATED", "HIGH", "CRITICAL"}:
            raise _problem("VALIDATION_ERROR", "Invalid risk_level.", 422)
        query = query.filter(EmergencyEvent.risk_level == risk_level)
    _check_filter_timestamp(from_time, "from")
    _check_filter_timestamp(to_time, "to")
    if from_time and to_time and as_utc(from_time) > as_utc(to_time):
        raise _problem("VALIDATION_ERROR", "Invalid time range.", 422)
    if from_time and to_time and as_utc(to_time) - as_utc(from_time) > timedelta(days=90):
        raise _problem("VALIDATION_ERROR", "Invalid time range.", 422)
    if from_time:
        query = query.filter(EmergencyEvent.occurred_at >= as_utc(from_time))
    if to_time:
        query = query.filter(EmergencyEvent.occurred_at <= as_utc(to_time))
    total = query.count()
    events = query.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [emergency_json(db, event, contact_view=contact_view) for event in events],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.get("/{event_id}")
def get_emergency(
    event_id: str,
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(optional_bearer)],
):
    event, _, contact = _authorize_event(db, event_id, credentials, "emergency:acknowledge")
    return emergency_json(db, event, contact_view=contact is not None)


@router.patch("/{event_id}/status")
def cancel_emergency(
    event_id: str,
    payload: EmergencyStatusIn,
    request: Request,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    db: DbSession,
):
    event = _event_for_user(db, event_id, user)
    if event.status not in {"OPEN", "ACKNOWLEDGED"}:
        raise _problem("INVALID_STATE_TRANSITION", "A terminal event cannot be changed.", 409)
    event.status = "CANCELLED"
    event.status_reason = payload.reason
    event.resolved_at = utc_now()
    session_ids = [row.id for row in db.query(LocationSharingSession.id).filter(
        LocationSharingSession.event_id == event.id,
        LocationSharingSession.status == "ACTIVE",
    ).all()]
    db.query(LocationSharingSession).filter(LocationSharingSession.id.in_(session_ids)).update(
        {LocationSharingSession.status: "STOPPED", LocationSharingSession.stopped_at: utc_now()},
        synchronize_session=False,
    )
    audit(db, "emergency.cancel", "emergency_event", event.id, user.id, request.client.host if request.client else None)
    db.commit()
    db.refresh(event)
    background_tasks.add_task(
        manager.publish,
        f"emergency:{event.id}",
        {"type": "emergency.updated", "event_id": event.id, "status": event.status},
    )
    for session_id in session_ids:
        background_tasks.add_task(manager.publish, f"location:{session_id}", {"type": "location.sharing_stopped", "session_id": session_id})
        background_tasks.add_task(manager.close_channel, f"location:{session_id}")
    background_tasks.add_task(manager.close_channel, f"emergency:{event.id}")
    return emergency_json(db, event)


@router.post("/{event_id}/acknowledge")
def acknowledge_emergency(
    event_id: str,
    payload: AcknowledgeIn,
    request: Request,
    background_tasks: BackgroundTasks,
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(optional_bearer)],
):
    event, user, contact = _authorize_event(db, event_id, credentials, "emergency:acknowledge")
    if event.status not in {"OPEN", "ACKNOWLEDGED"}:
        raise _problem("INVALID_STATE_TRANSITION", "Only open events can be acknowledged.", 409)
    now = utc_now()
    event.status = "ACKNOWLEDGED"
    event.acknowledged_at = event.acknowledged_at or now
    audit(
        db,
        "emergency.acknowledge",
        "emergency_event",
        event.id,
        user.id if user else None,
        request.client.host if request.client else None,
        {"contact_id": contact.id if contact else None, "message_provided": bool(payload.message)},
    )
    db.commit()
    db.refresh(event)
    background_tasks.add_task(
        manager.publish,
        f"emergency:{event.id}",
        {"type": "emergency.updated", "event_id": event.id, "status": event.status},
    )
    return {
        "event_id": event.id,
        "status": event.status,
        "acknowledged_at": event.acknowledged_at.isoformat().replace("+00:00", "Z"),
        "acknowledged_by": {"type": "contact", "contact_id": contact.id} if contact else {"type": "user", "user_id": user.id},
    }


@router.post("/{event_id}/resolve")
def resolve_emergency(
    event_id: str,
    payload: ResolveIn,
    request: Request,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    db: DbSession,
):
    event = _event_for_user(db, event_id, user)
    if event.status not in {"OPEN", "ACKNOWLEDGED"}:
        raise _problem("INVALID_STATE_TRANSITION", "A terminal event cannot be changed.", 409)
    event.status = payload.resolution
    event.status_reason = payload.reason
    event.resolved_at = utc_now()
    session_ids = [row.id for row in db.query(LocationSharingSession.id).filter(
        LocationSharingSession.event_id == event.id,
        LocationSharingSession.status == "ACTIVE",
    ).all()]
    db.query(LocationSharingSession).filter(LocationSharingSession.id.in_(session_ids)).update(
        {LocationSharingSession.status: "STOPPED", LocationSharingSession.stopped_at: utc_now()},
        synchronize_session=False,
    )
    audit(db, "emergency.resolve", "emergency_event", event.id, user.id, request.client.host if request.client else None)
    db.commit()
    db.refresh(event)
    background_tasks.add_task(
        manager.publish,
        f"emergency:{event.id}",
        {"type": "emergency.updated", "event_id": event.id, "status": event.status},
    )
    for session_id in session_ids:
        background_tasks.add_task(manager.publish, f"location:{session_id}", {"type": "location.sharing_stopped", "session_id": session_id})
        background_tasks.add_task(manager.close_channel, f"location:{session_id}")
    background_tasks.add_task(manager.close_channel, f"emergency:{event.id}")
    return emergency_json(db, event)
