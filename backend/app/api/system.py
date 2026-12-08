from fastapi import APIRouter, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.crypto import decode_aes256_key
from app.integrations.providers import provider_configured


router = APIRouter(tags=["Health and system"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/api/v1/system/status")
def system_status(user: CurrentUser, db: DbSession):
    if user.role not in {"operator", "admin"}:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Operator permission required."})
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail={"code": "DATABASE_UNAVAILABLE", "message": "Database is unavailable."}) from exc
    encryption = "disabled"
    if settings.audio_encryption_key:
        try:
            decode_aes256_key(settings.audio_encryption_key.get_secret_value())
            encryption = "configured"
        except ValueError:
            encryption = "invalid"
    if encryption != "configured":
        raise HTTPException(
            status_code=503,
            detail={"code": "ENCRYPTION_UNAVAILABLE", "message": "Audio encryption is not configured."},
        )
    return {
        "status": "ready",
        "database": "ok",
        "notifications": {
            "sms": "configured" if provider_configured("sms") else "disabled",
            "push": "configured" if provider_configured("push") else "disabled",
            "email": "configured" if provider_configured("email") else "disabled",
        },
        "encryption": encryption,
        "version": settings.app_version,
    }
