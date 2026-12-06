from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request

from app.api.deps import CurrentUser, DbSession
from app.api.serializers import consent_json, privacy_json
from app.core.audit import audit
from app.core.config import settings
from app.core.time import as_utc, iso_utc, utc_now
from app.models import AudioEvidence, ConsentRecord, GPSLocation, LocationSharingSession, PrivacySetting
from app.schemas import ConsentIn, PrivacySettingsIn
from app.services.evidence import delete_evidence
from app.services.notifications import latest_consent
from app.websocket.manager import manager


router = APIRouter(prefix="/privacy", tags=["Privacy and consent"])


def _problem(code: str, message: str, status_code: int) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


@router.get("/settings")
def get_privacy_settings(user: CurrentUser, db: DbSession):
    row = db.query(PrivacySetting).filter(PrivacySetting.user_id == user.id).first()
    if row is None:
        row = PrivacySetting(
            user_id=user.id,
            audio_retention_days=settings.audio_retention_days_default,
            location_history_retention_days=settings.location_retention_days_default,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return privacy_json(row)


@router.put("/settings")
def update_privacy_settings(payload: PrivacySettingsIn, request: Request, user: CurrentUser, db: DbSession):
    row = db.query(PrivacySetting).filter(PrivacySetting.user_id == user.id).first()
    if row is None:
        row = PrivacySetting(user_id=user.id)
        db.add(row)
    row.audio_retention_days = payload.audio_retention_days
    row.location_history_retention_days = payload.location_history_retention_days
    db.flush()
    now = utc_now()
    evidence_to_delete: list[str] = []
    for evidence in db.query(AudioEvidence).filter(AudioEvidence.owner_id == user.id).all():
        new_expiry = as_utc(evidence.captured_at) + timedelta(days=payload.audio_retention_days)
        evidence.expires_at = new_expiry
        if new_expiry <= now:
            evidence_to_delete.append(evidence.storage_key)
            db.delete(evidence)
    location_query = db.query(GPSLocation).filter(GPSLocation.owner_id == user.id)
    if payload.location_history_retention_days == 0:
        location_query.delete(synchronize_session=False)
    else:
        location_cutoff = now - timedelta(days=payload.location_history_retention_days)
        location_query.filter(GPSLocation.recorded_at < location_cutoff).delete(synchronize_session=False)
    audit(
        db,
        "privacy.settings.update",
        "privacy_setting",
        row.id,
        user.id,
        request.client.host if request.client else None,
        {
            "audio_retention_days": payload.audio_retention_days,
            "location_history_retention_days": payload.location_history_retention_days,
        },
    )
    db.commit()
    for storage_key in evidence_to_delete:
        delete_evidence(storage_key)
    db.refresh(row)
    return privacy_json(row)


@router.get("/consent")
def get_consent(user: CurrentUser, db: DbSession):
    latest_by_type: dict[str, ConsentRecord] = {}
    rows = (
        db.query(ConsentRecord)
        .filter(ConsentRecord.user_id == user.id)
        .order_by(ConsentRecord.recorded_at.desc())
        .all()
    )
    for row in rows:
        latest_by_type.setdefault(row.consent_type, row)
    return {"items": [consent_json(row) for row in latest_by_type.values()]}


@router.post("/consent", status_code=201)
def record_consent(payload: ConsentIn, request: Request, background_tasks: BackgroundTasks, user: CurrentUser, db: DbSession):
    record = ConsentRecord(
        user_id=user.id,
        consent_type=payload.consent_type,
        granted=payload.granted,
        policy_version=payload.policy_version,
        source=payload.source,
    )
    db.add(record)
    db.flush()
    revoked_evidence: list[str] = []
    stopped_session_ids: list[str] = []
    if not payload.granted and payload.consent_type == "LIVE_LOCATION":
        stopped_session_ids = [row.id for row in db.query(LocationSharingSession.id).filter(
            LocationSharingSession.owner_id == user.id,
            LocationSharingSession.status == "ACTIVE",
        ).all()]
        db.query(LocationSharingSession).filter(
            LocationSharingSession.owner_id == user.id,
            LocationSharingSession.status == "ACTIVE",
        ).update(
            {LocationSharingSession.status: "STOPPED", LocationSharingSession.stopped_at: utc_now()},
            synchronize_session=False,
        )
    if not payload.granted and payload.consent_type == "AUDIO_EVIDENCE":
        rows = db.query(AudioEvidence).filter(AudioEvidence.owner_id == user.id).all()
        revoked_evidence = [row.storage_key for row in rows]
        for row in rows:
            db.delete(row)
    audit(
        db,
        "privacy.consent",
        "consent_record",
        record.id,
        user.id,
        request.client.host if request.client else None,
        {"consent_type": payload.consent_type, "granted": payload.granted},
    )
    db.commit()
    for session_id in stopped_session_ids:
        background_tasks.add_task(manager.publish, f"location:{session_id}", {"type": "location.sharing_stopped", "session_id": session_id})
        background_tasks.add_task(manager.close_channel, f"location:{session_id}")
    for storage_key in revoked_evidence:
        delete_evidence(storage_key)
    db.refresh(record)
    return consent_json(record)
