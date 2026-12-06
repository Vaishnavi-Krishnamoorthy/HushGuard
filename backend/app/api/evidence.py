import io
import uuid
import wave
from datetime import datetime, timedelta

import jwt
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from mutagen import File as MutagenFile
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbSession
from app.api.serializers import evidence_json
from app.core.audit import audit
from app.core.time import as_utc, utc_now
from app.models import AudioEvidence, EmergencyEvent
from app.services.evidence import (
    EvidenceEncryptionUnavailable,
    decrypt_evidence,
    delete_evidence,
    encrypt_evidence,
)
from app.services.notifications import latest_consent


router = APIRouter(prefix="/evidence", tags=["Audio evidence"])
MAX_AUDIO_BYTES = 15 * 1024 * 1024
ALLOWED_TYPES = {"audio/wav", "audio/mpeg", "audio/mp4", "audio/webm"}


def _problem(code: str, message: str, status_code: int) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _matches_signature(payload: bytes, content_type: str) -> bool:
    if content_type == "audio/wav":
        return len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WAVE"
    if content_type == "audio/mpeg":
        return payload.startswith(b"ID3") or (len(payload) > 1 and payload[0] == 0xFF and (payload[1] & 0xE0) == 0xE0)
    if content_type == "audio/mp4":
        return len(payload) >= 12 and payload[4:8] == b"ftyp"
    if content_type == "audio/webm":
        return payload.startswith(b"\x1a\x45\xdf\xa3")
    return False


def _measured_duration(payload: bytes, content_type: str) -> float:
    try:
        if content_type == "audio/wav":
            with wave.open(io.BytesIO(payload), "rb") as audio:
                return audio.getnframes() / audio.getframerate()
        audio = MutagenFile(io.BytesIO(payload))
        if audio is None or not audio.info or not audio.info.length:
            raise ValueError("Duration metadata is not available.")
        return float(audio.info.length)
    except Exception as exc:
        raise _problem("VALIDATION_ERROR", "Audio file is malformed or duration cannot be verified.", 422) from exc


@router.post("/upload", status_code=201)
async def upload_evidence(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    event_id: str = Form(...),
    consent_record_id: str = Form(...),
    captured_at: datetime = Form(...),
    duration_seconds: float = Form(...),
    file: UploadFile = File(...),
):
    try:
        event_uuid = str(uuid.UUID(event_id))
        consent_uuid = str(uuid.UUID(consent_record_id))
    except ValueError as exc:
        raise _problem("VALIDATION_ERROR", "event_id and consent_record_id must be UUIDs.", 422) from exc
    if captured_at.tzinfo is None or captured_at.utcoffset() is None:
        raise _problem("VALIDATION_ERROR", "captured_at must include a UTC offset.", 422)
    if captured_at > utc_now() + timedelta(minutes=10) or captured_at < utc_now() - timedelta(hours=24):
        raise _problem("VALIDATION_ERROR", "captured_at is outside the accepted time range.", 422)
    if not 1 <= duration_seconds <= 30:
        raise _problem("VALIDATION_ERROR", "duration_seconds must be 1–30.", 422)
    event = db.get(EmergencyEvent, event_uuid)
    if event is None or event.owner_id != user.id:
        raise _problem("NOT_FOUND", "Emergency event was not found.", 404)
    consent = latest_consent(db, user.id, "AUDIO_EVIDENCE")
    if consent is None or not consent.granted or consent.id != consent_uuid:
        raise _problem("CONSENT_REQUIRED", "A current AUDIO_EVIDENCE consent record is required.", 403)
    if file.content_type not in ALLOWED_TYPES:
        raise _problem("UNSUPPORTED_MEDIA_TYPE", "Supported audio types are WAV, MPEG, MP4, and WebM.", 415)
    payload = await file.read(MAX_AUDIO_BYTES + 1)
    if not payload:
        raise _problem("VALIDATION_ERROR", "Audio file must not be empty.", 422)
    if len(payload) > MAX_AUDIO_BYTES:
        raise _problem("UPLOAD_TOO_LARGE", "Audio file exceeds 15 MiB.", 413)
    if not _matches_signature(payload, file.content_type):
        raise _problem("UNSUPPORTED_MEDIA_TYPE", "File bytes do not match the declared audio type.", 415)
    actual_duration = _measured_duration(payload, file.content_type)
    if actual_duration < 1 or actual_duration > 30 or abs(actual_duration - duration_seconds) > 1:
        raise _problem("VALIDATION_ERROR", "Verified audio duration must be 1–30 seconds and match duration_seconds within one second.", 422)

    evidence_id = str(uuid.uuid4())
    try:
        storage_key, encrypted_size = encrypt_evidence(payload, evidence_id)
    except EvidenceEncryptionUnavailable as exc:
        raise _problem("ENCRYPTION_UNAVAILABLE", str(exc), 503) from exc
    privacy = user.privacy_setting
    retention = privacy.audio_retention_days if privacy else 7
    row = AudioEvidence(
        id=evidence_id,
        owner_id=user.id,
        event_id=event.id,
        consent_record_id=consent.id,
        storage_key=storage_key,
        content_type=file.content_type,
        size_bytes=len(payload),
        duration_seconds=actual_duration,
        captured_at=captured_at,
        expires_at=utc_now() + timedelta(days=retention),
    )
    db.add(row)
    audit(db, "evidence.upload", "audio_evidence", evidence_id, user.id, request.client.host if request.client else None, {"size_bytes": len(payload)})
    try:
        db.commit()
    except Exception:
        db.rollback()
        delete_evidence(storage_key)
        raise
    db.refresh(row)
    return evidence_json(row)


@router.get("/{evidence_id}")
def get_evidence(
    evidence_id: str,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    download: bool = False,
):
    row = db.query(AudioEvidence).filter(AudioEvidence.id == evidence_id, AudioEvidence.owner_id == user.id).first()
    if row is None:
        raise _problem("NOT_FOUND", "Evidence was not found.", 404)
    if as_utc(row.expires_at) <= utc_now():
        raise _problem("GONE", "Evidence has expired.", 410)
    audit(db, "evidence.download" if download else "evidence.read", "audio_evidence", row.id, user.id, request.client.host if request.client else None)
    db.commit()
    if not download:
        return evidence_json(row)
    try:
        plaintext = decrypt_evidence(row.storage_key, row.id)
    except EvidenceEncryptionUnavailable as exc:
        raise _problem("ENCRYPTION_UNAVAILABLE", str(exc), 503) from exc
    except Exception as exc:
        raise _problem("DECRYPTION_FAILED", "Evidence could not be decrypted.", 503) from exc
    return Response(
        content=plaintext,
        media_type=row.content_type,
        headers={"Content-Disposition": f'attachment; filename="{row.id}.audio"', "Cache-Control": "no-store"},
    )


@router.delete("/{evidence_id}", status_code=204)
def remove_evidence(evidence_id: str, request: Request, user: CurrentUser, db: DbSession):
    row = db.query(AudioEvidence).filter(AudioEvidence.id == evidence_id, AudioEvidence.owner_id == user.id).first()
    if row is None:
        raise _problem("NOT_FOUND", "Evidence was not found.", 404)
    storage_key = row.storage_key
    audit(db, "evidence.delete", "audio_evidence", row.id, user.id, request.client.host if request.client else None)
    db.delete(row)
    db.commit()
    delete_evidence(storage_key)
    return None
