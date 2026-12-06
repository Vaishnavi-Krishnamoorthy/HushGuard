from datetime import datetime, timedelta
from typing import Annotated

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import CurrentUser, DbSession
from app.api.emergencies import _check_timestamp, _contact_claims
from app.api.serializers import location_json
from app.core.audit import audit
from app.core.config import settings
from app.core.security import decode_token
from app.core.time import as_utc, iso_utc, utc_now
from app.models import (
    EmergencyEvent,
    GPSLocation,
    LocationSessionContact,
    LocationSharingSession,
    PrivacySetting,
    TrustedContact,
    User,
)
from app.schemas import LocationCurrentMissingOut, LocationIn, LocationPointOut, LocationShareStartIn, LocationShareStopIn
from app.services.notifications import latest_consent, queue_location_share_notifications, deliver_notification_and_broadcast
from app.websocket.manager import manager


router = APIRouter(prefix="/location", tags=["GPS and location"])
optional_bearer = HTTPBearer(auto_error=False)


def _problem(code: str, message: str, status_code: int) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _require_location_consent(db, user_id: str) -> None:
    consent = latest_consent(db, user_id, "LIVE_LOCATION")
    if consent is None or not consent.granted:
        raise _problem("CONSENT_REQUIRED", "LIVE_LOCATION consent is required.", 403)


@router.post("", status_code=201)
async def store_location(payload: LocationIn, request: Request, db: DbSession, user: CurrentUser):
    _require_location_consent(db, user.id)
    _check_timestamp(payload.recorded_at)
    session = None
    event_id = str(payload.event_id) if payload.event_id else None
    if payload.sharing_session_id:
        session = db.get(LocationSharingSession, str(payload.sharing_session_id))
        if (
            session is None
            or session.owner_id != user.id
            or session.status != "ACTIVE"
            or as_utc(session.expires_at) <= utc_now()
        ):
            raise _problem("NOT_FOUND", "Active location-sharing session was not found.", 404)
        if event_id and event_id != session.event_id:
            raise _problem("VALIDATION_ERROR", "event_id does not match sharing session.", 422)
        event_id = session.event_id
    if event_id:
        event = db.get(EmergencyEvent, event_id)
        if event is None or event.owner_id != user.id:
            raise _problem("NOT_FOUND", "Emergency event was not found.", 404)
        if event.status in {"RESOLVED", "CANCELLED"}:
            raise _problem("INVALID_STATE_TRANSITION", "Location cannot be added to a terminal event.", 409)
    location = GPSLocation(
        owner_id=user.id,
        event_id=event_id,
        sharing_session_id=session.id if session else None,
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy_m=payload.accuracy_m,
        recorded_at=payload.recorded_at,
    )
    db.add(location)
    audit(db, "location.create", "gps_location", actor_user_id=user.id, ip_address=request.client.host if request.client else None, details={"event_id": event_id})
    db.commit()
    db.refresh(location)
    response = location_json(location)
    if session:
        await manager.publish(
            f"location:{session.id}",
            {
                "type": "location.updated",
                "event_id": session.event_id,
                "latitude": location.latitude,
                "longitude": location.longitude,
                "accuracy_m": location.accuracy_m,
                "recorded_at": iso_utc(location.recorded_at),
                "maps_url": response["maps_url"],
            },
        )
    return response


@router.get("/current", response_model=LocationPointOut | LocationCurrentMissingOut)
def current_location(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(optional_bearer)],
    event_id: str | None = None,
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
        query = db.query(GPSLocation).filter(GPSLocation.owner_id == user.id)
        privacy = db.query(PrivacySetting).filter(PrivacySetting.user_id == user.id).first()
        retention_days = privacy.location_history_retention_days if privacy else settings.location_retention_days_default
        if retention_days <= 0:
            return {"location": None}
        query = query.filter(GPSLocation.recorded_at >= utc_now() - timedelta(days=retention_days))
        if event_id:
            query = query.filter(GPSLocation.event_id == event_id)
        location = query.order_by(GPSLocation.recorded_at.desc()).first()
        return location_json(location) if location else {"location": None}
    if claims.get("typ") == "contact_action" and event_id:
        event = db.get(EmergencyEvent, event_id)
        if event is None:
            raise _problem("NOT_FOUND", "Emergency event was not found.", 404)
        contact = _contact_claims(db, credentials.credentials, event, "location:read")
        active_sessions = (
            db.query(LocationSharingSession)
            .join(LocationSessionContact, LocationSessionContact.session_id == LocationSharingSession.id)
            .filter(
                LocationSharingSession.event_id == event.id,
                LocationSharingSession.status == "ACTIVE",
                LocationSharingSession.expires_at > utc_now(),
                LocationSessionContact.contact_id == contact.id,
            )
            .all()
        )
        session_ids = [session.id for session in active_sessions]
        if not session_ids:
            raise _problem("NOT_FOUND", "No active location share was found.", 404)
        location = (
            db.query(GPSLocation)
            .join(LocationSharingSession, GPSLocation.sharing_session_id == LocationSharingSession.id)
            .filter(
                GPSLocation.event_id == event.id,
                GPSLocation.sharing_session_id.in_(session_ids),
                LocationSharingSession.status == "ACTIVE",
                LocationSharingSession.expires_at > utc_now(),
                GPSLocation.recorded_at >= LocationSharingSession.started_at,
            )
            .order_by(GPSLocation.recorded_at.desc())
            .first()
        )
        return location_json(location) if location else {"location": None}
    raise _problem("FORBIDDEN", "Credential cannot access this location.", 403)


@router.get("/history")
def location_history(
    user: CurrentUser,
    db: DbSession,
    from_time: datetime | None = Query(default=None, alias="from"),
    to_time: datetime | None = Query(default=None, alias="to"),
    event_id: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
):
    for name, value in (("from", from_time), ("to", to_time)):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise _problem("VALIDATION_ERROR", f"{name} must include a UTC offset.", 422)
    now = utc_now()
    history_floor = now - timedelta(days=30)
    if from_time and as_utc(from_time) < history_floor or to_time and as_utc(to_time) < history_floor:
        raise _problem("VALIDATION_ERROR", "Location history is limited to 30 days.", 422)
    if from_time and as_utc(from_time) > now + timedelta(minutes=10) or to_time and as_utc(to_time) > now + timedelta(minutes=10):
        raise _problem("VALIDATION_ERROR", "Location history timestamps cannot be more than 10 minutes in the future.", 422)
    if from_time and to_time and (as_utc(from_time) > as_utc(to_time) or as_utc(to_time) - as_utc(from_time) > timedelta(days=30)):
        raise _problem("VALIDATION_ERROR", "Invalid location history range.", 422)
    query = db.query(GPSLocation).filter(GPSLocation.owner_id == user.id)
    privacy = db.query(PrivacySetting).filter(PrivacySetting.user_id == user.id).first()
    retention_days = privacy.location_history_retention_days if privacy else settings.location_retention_days_default
    if retention_days <= 0:
        return {"items": [], "page": page, "page_size": page_size, "total": 0}
    retention_floor = now - timedelta(days=retention_days)
    query = query.filter(GPSLocation.recorded_at >= retention_floor)
    if event_id:
        event = db.get(EmergencyEvent, event_id)
        if event is None or event.owner_id != user.id:
            raise _problem("NOT_FOUND", "Emergency event was not found.", 404)
        query = query.filter(GPSLocation.event_id == event_id)
    if from_time:
        query = query.filter(GPSLocation.recorded_at >= as_utc(from_time))
    if to_time:
        query = query.filter(GPSLocation.recorded_at <= as_utc(to_time))
    query = query.order_by(GPSLocation.recorded_at.desc())
    total = query.count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [location_json(row) for row in rows], "page": page, "page_size": page_size, "total": total}


@router.post("/sharing/start", status_code=201)
def start_location_sharing(
    payload: LocationShareStartIn,
    request: Request,
    background_tasks: BackgroundTasks,
    db: DbSession,
    user: CurrentUser,
):
    _require_location_consent(db, user.id)
    event = db.get(EmergencyEvent, str(payload.event_id))
    if event is None or event.owner_id != user.id:
        raise _problem("NOT_FOUND", "Emergency event was not found.", 404)
    if event.status in {"RESOLVED", "CANCELLED"}:
        raise _problem("INVALID_STATE_TRANSITION", "Location cannot be shared for a terminal event.", 409)
    contacts = (
        db.query(TrustedContact)
        .filter(TrustedContact.owner_id == user.id, TrustedContact.id.in_([str(i) for i in payload.contact_ids]))
        .all()
    )
    if len(contacts) != len(payload.contact_ids):
        raise _problem("NOT_FOUND", "One or more trusted contacts were not found.", 404)
    if any(not contact.verified_channels for contact in contacts):
        raise _problem("FORBIDDEN", "Every selected contact must have a verified channel.", 403)
    now = utc_now()
    session = LocationSharingSession(
        owner_id=user.id,
        event_id=event.id,
        status="ACTIVE",
        started_at=now,
        expires_at=now + timedelta(seconds=payload.expires_in_seconds),
    )
    db.add(session)
    db.flush()
    for contact in contacts:
        db.add(LocationSessionContact(session_id=session.id, contact_id=contact.id))
    db.flush()
    notification_summary = queue_location_share_notifications(db, user, event, session)
    audit(
        db,
        "location_sharing.start",
        "location_sharing_session",
        session.id,
        user.id,
        request.client.host if request.client else None,
        {"event_id": event.id, "contact_count": len(contacts)},
    )
    db.commit()
    for notification_id in notification_summary["queued_ids"]:
        background_tasks.add_task(deliver_notification_and_broadcast, notification_id)
    db.refresh(session)
    return {
        "id": session.id,
        "event_id": session.event_id,
        "contact_ids": [contact.id for contact in contacts],
        "started_at": iso_utc(session.started_at),
        "expires_at": iso_utc(session.expires_at),
        "status": session.status,
        "notification_summary": {"queued": notification_summary["queued"], "disabled": notification_summary["disabled"], "failed": 0},
    }


@router.post("/sharing/stop")
def stop_location_sharing(
    payload: LocationShareStopIn,
    request: Request,
    background_tasks: BackgroundTasks,
    db: DbSession,
    user: CurrentUser,
):
    session = db.get(LocationSharingSession, str(payload.session_id))
    if session is None or session.owner_id != user.id:
        raise _problem("NOT_FOUND", "Location-sharing session was not found.", 404)
    now = utc_now()
    if session.status == "ACTIVE":
        session.status = "STOPPED"
        session.stopped_at = now
        audit(db, "location_sharing.stop", "location_sharing_session", session.id, user.id, request.client.host if request.client else None)
        db.commit()
        background_tasks.add_task(
            manager.publish,
            f"location:{session.id}",
            {"type": "location.sharing_stopped", "session_id": session.id},
        )
        background_tasks.add_task(manager.close_channel, f"location:{session.id}")
    return {"id": session.id, "status": session.status, "stopped_at": iso_utc(session.stopped_at)}
