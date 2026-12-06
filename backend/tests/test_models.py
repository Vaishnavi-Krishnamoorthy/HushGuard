from app.core.security import hash_password
from app.models import TrustedContact, User, UserProfile


def test_user_relationships_and_database_cascades(db_session):
    db = db_session
    user = User(email="relations@example.com", password_hash=hash_password("HushGuard!Secure9"), display_name="Relations")
    db.add(user)
    db.flush()
    profile = UserProfile(user_id=user.id, locale="en", timezone="UTC")
    contact = TrustedContact(
        owner_id=user.id,
        display_name="Contact",
        phone_number_e164="+14155550124",
        notification_channels=["sms"],
        verified_channels=[],
    )
    db.add_all([profile, contact])
    db.commit()
    user_id = user.id
    db.delete(user)
    db.commit()
    assert db.query(UserProfile).filter_by(user_id=user_id).count() == 0
    assert db.query(TrustedContact).filter_by(owner_id=user_id).count() == 0
