from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request

from app.api.deps import CurrentUser, DbSession
from app.api.serializers import notification_json
from app.core.audit import audit
from app.core.time import as_utc, iso_utc
from app.integrations.providers import provider_configured
from app.models import DeviceRegistration, Notification
from app.schemas import DeviceRegistrationIn, NotificationTestIn
from app.services.evidence import EvidenceEncryptionUnavailable, encrypt_device_token
from app.services.notifications import deliver_notification_and_broadcast, run_notification_test


router = APIRouter(prefix="/notifications", tags=["Notifications"])


def _problem(code: str, message: str, status_code: int) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


@router.post("/register-device", status_code=201)
def register_device(payload: DeviceRegistrationIn, request: Request, user: CurrentUser, db: DbSession):
    try:
        ciphertext = encrypt_device_token(payload.device_token)
    except (EvidenceEncryptionUnavailable, ValueError) as exc:
        raise _problem("ENCRYPTION_UNAVAILABLE", "Device-token encryption is not configured.", 503) from exc
    row = (
        db.query(DeviceRegistration)
        .filter(DeviceRegistration.user_id == user.id, DeviceRegistration.device_id == str(payload.device_id))
        .first()
    )
    if row:
        row.platform = payload.platform
        row.token_ciphertext = ciphertext
        row.active = True
    else:
        row = DeviceRegistration(
            user_id=user.id,
            platform=payload.platform,
            device_id=str(payload.device_id),
            token_ciphertext=ciphertext,
            active=True,
        )
        db.add(row)
    db.flush()
    audit(db, "device.register", "device_registration", row.id, user.id, request.client.host if request.client else None)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "platform": row.platform, "active": row.active, "created_at": iso_utc(row.created_at)}


@router.get("")
def list_notifications(
    user: CurrentUser,
    db: DbSession,
    status_value: str | None = Query(default=None, alias="status"),
    since: datetime | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
):
    allowed_statuses = {"QUEUED", "SENT", "DELIVERED", "FAILED", "DISABLED"}
    if status_value and status_value not in allowed_statuses:
        raise _problem("VALIDATION_ERROR", "Invalid notification status.", 422)
    if since and (since.tzinfo is None or since.utcoffset() is None):
        raise _problem("VALIDATION_ERROR", "since must include a UTC offset.", 422)
    query = db.query(Notification).filter(Notification.owner_id == user.id)
    if status_value:
        query = query.filter(Notification.status == status_value)
    if since:
        query = query.filter(Notification.created_at >= as_utc(since))
    query = query.order_by(Notification.created_at.desc())
    total = query.count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return {
        "items": [notification_json(row) for row in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.get("/{notification_id}")
def get_notification(notification_id: str, user: CurrentUser, db: DbSession):
    row = db.query(Notification).filter(Notification.id == notification_id, Notification.owner_id == user.id).first()
    if row is None:
        raise _problem("NOT_FOUND", "Notification was not found.", 404)
    return notification_json(row, db)


@router.post("/test", status_code=202)
def test_notification(
    payload: NotificationTestIn,
    request: Request,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    db: DbSession,
):
    if not provider_configured("push"):
        raise _problem("PROVIDER_UNCONFIGURED", "Firebase Cloud Messaging is not configured.", 503)
    registration = (
        db.query(DeviceRegistration)
        .filter(
            DeviceRegistration.id == str(payload.device_registration_id),
            DeviceRegistration.user_id == user.id,
            DeviceRegistration.active.is_(True),
        )
        .first()
    )
    if registration is None:
        raise _problem("NOT_FOUND", "Active device registration was not found.", 404)
    notification = run_notification_test(db, user, registration)
    audit(db, "notification.test", "notification", notification.id, user.id, request.client.host if request.client else None)
    db.commit()
    background_tasks.add_task(deliver_notification_and_broadcast, notification.id)
    return {"status": notification.status, "notification_id": notification.id}
