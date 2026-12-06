"""Purge expired evidence, location history, and scheduled account deletions.

Run periodically, for example once daily from a deployment scheduler.
"""
from datetime import timedelta

from app.core.db import SessionLocal
from app.core.time import utc_now
from app.models import AccountDeletionRequest, AudioEvidence, GPSLocation, LocationSharingSession, PrivacySetting, User
from app.services.evidence import delete_evidence


def cleanup() -> dict[str, int]:
    db = SessionLocal()
    purged_evidence = 0
    purged_locations = 0
    deleted_accounts = 0
    try:
        now = utc_now()
        db.query(LocationSharingSession).filter(
            LocationSharingSession.status == "ACTIVE",
            LocationSharingSession.expires_at <= now,
        ).update(
            {LocationSharingSession.status: "STOPPED", LocationSharingSession.stopped_at: now},
            synchronize_session=False,
        )
        evidence = db.query(AudioEvidence).filter(AudioEvidence.expires_at <= now).all()
        for row in evidence:
            delete_evidence(row.storage_key)
            db.delete(row)
            purged_evidence += 1

        for setting in db.query(PrivacySetting).all():
            cutoff = now - timedelta(days=setting.location_history_retention_days)
            old_locations = (
                db.query(GPSLocation)
                .filter(GPSLocation.owner_id == setting.user_id, GPSLocation.recorded_at < cutoff)
                .all()
            )
            for location in old_locations:
                db.delete(location)
                purged_locations += 1

        deletions = db.query(AccountDeletionRequest).filter(
            AccountDeletionRequest.completed_at.is_(None),
            AccountDeletionRequest.purge_after <= now,
        ).all()
        for deletion in deletions:
            user = db.get(User, deletion.user_id) if deletion.user_id else None
            if user:
                for row in db.query(AudioEvidence).filter(AudioEvidence.owner_id == user.id).all():
                    delete_evidence(row.storage_key)
                deletion.user_id = None
                db.delete(user)
                db.flush()
            deletion.completed_at = now
            deleted_accounts += 1
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return {"evidence": purged_evidence, "locations": purged_locations, "accounts": deleted_accounts}


if __name__ == "__main__":
    print(cleanup())
