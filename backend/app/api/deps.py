import hmac
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.security import decode_token
from app.models import User


bearer = HTTPBearer(auto_error=False)
DbSession = Annotated[Session, Depends(get_db)]


def unauthorized(code: str = "UNAUTHORIZED") -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail={"code": code, "message": "Authentication required."})


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: DbSession,
) -> User:
    if credentials is None:
        raise unauthorized()
    try:
        payload = decode_token(credentials.credentials, "access")
    except jwt.PyJWTError as exc:
        raise unauthorized("TOKEN_EXPIRED") from exc
    user = db.get(User, payload["sub"])
    if user is None or user.disabled_at is not None:
        raise unauthorized("TOKEN_REVOKED")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_operator(user: CurrentUser) -> User:
    if user.role not in {"operator", "admin"}:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Operator permission required."})
    return user


def verify_ai_service(credentials: HTTPAuthorizationCredentials | None) -> bool:
    configured = settings.ai_engine_token
    return bool(
        credentials
        and configured
        and hmac.compare_digest(credentials.credentials, configured.get_secret_value())
    )
