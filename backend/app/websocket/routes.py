import json
import asyncio

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.security import decode_token
from app.core.time import as_utc, utc_now
from app.models import (
    EmergencyEvent,
    LocationSessionContact,
    LocationSharingSession,
    TrustedContact,
    User,
    WebSocketTicket,
)
from app.websocket.manager import manager


router = APIRouter()


def _ticket_protocol(websocket: WebSocket) -> str | None:
    for protocol in websocket.scope.get("subprotocols", []):
        if protocol.startswith("ticket."):
            return protocol[len("ticket."):]
    return None


async def _close(websocket: WebSocket, code: int, reason: str) -> None:
    if not websocket.client_state.value == 1:
        await websocket.accept()
    await websocket.close(code=code, reason=reason)


def _consume_ticket(db: Session, token: str | None, scope: str, resource_id: str) -> tuple[User, str | None, int | None] | None:
    if not token:
        return None
    try:
        claims = decode_token(token, "ws")
    except jwt.PyJWTError:
        return None
    row = db.query(WebSocketTicket).filter(WebSocketTicket.id == claims.get("jti")).with_for_update().first()
    user = db.get(User, row.user_id) if row else None
    if (
        row is None
        or row.consumed_at is not None
        or as_utc(row.expires_at) <= utc_now()
        or claims.get("scope") != scope
        or claims.get("resource_id") != resource_id
        or row.scope != scope
        or row.resource_id != resource_id
        or user is None
        or user.disabled_at is not None
    ):
        return None
    row.consumed_at = utc_now()
    db.commit()
    return user, row.contact_id, row.contact_auth_version


def _authorized_now(
    db: Session,
    scope: str,
    resource_id: str,
    user: User,
    contact_id: str | None,
    contact_auth_version: int | None,
) -> bool:
    db.expire_all()
    if user.disabled_at is not None:
        return False
    if scope == "emergency":
        event = db.get(EmergencyEvent, resource_id)
        if not event or event.owner_id != user.id or event.status not in {"OPEN", "ACKNOWLEDGED"}:
            return False
        if contact_id:
            contact = db.get(TrustedContact, contact_id)
            return bool(
                contact
                and contact.owner_id == user.id
                and contact.auth_version == contact_auth_version
                and contact.verified_channels
            )
        return True
    if scope == "location":
        session = db.get(LocationSharingSession, resource_id)
        if not session or session.owner_id != user.id or session.status != "ACTIVE" or as_utc(session.expires_at) <= utc_now():
            return False
        if contact_id:
            contact = db.get(TrustedContact, contact_id)
            return bool(
                contact
                and contact.owner_id == user.id
                and contact.auth_version == contact_auth_version
                and contact.verified_channels
                and db.query(LocationSessionContact)
                .filter(
                    LocationSessionContact.session_id == resource_id,
                    LocationSessionContact.contact_id == contact_id,
                )
                .first()
            )
        return True
    return scope == "notifications" and resource_id == user.id and user.disabled_at is None and contact_id is None


async def _serve(websocket: WebSocket, scope: str, resource_id: str) -> None:
    db = SessionLocal()
    channel = f"{scope}:{resource_id}"
    principal: tuple[User, str | None, int | None] | None = None
    try:
        principal = _consume_ticket(db, _ticket_protocol(websocket), scope, resource_id)
        if principal is None:
            await _close(websocket, 4401, "Invalid or expired WebSocket ticket.")
            return
        user, contact_id, contact_auth_version = principal
        authorized = _authorized_now(db, scope, resource_id, user, contact_id, contact_auth_version)
        if not authorized:
            await _close(websocket, 4403, "WebSocket resource is not authorized.")
            return

        await manager.connect(websocket, channel)
        while True:
            try:
                message = await asyncio.wait_for(websocket.receive_text(), timeout=30)
            except WebSocketDisconnect:
                break
            except asyncio.TimeoutError:
                if not _authorized_now(db, scope, resource_id, user, contact_id, contact_auth_version):
                    await websocket.close(code=4403, reason="WebSocket access was revoked.")
                    break
                continue
            try:
                parsed = json.loads(message)
            except json.JSONDecodeError:
                await websocket.close(code=4400, reason="Messages must be JSON.")
                break
            if parsed != {"type": "ping"}:
                await websocket.close(code=4400, reason="Unsupported client message.")
                break
            if not _authorized_now(db, scope, resource_id, user, contact_id, contact_auth_version):
                await websocket.close(code=4403, reason="WebSocket access was revoked.")
                break
            await websocket.send_json({"type": "pong"})
    finally:
        if principal is not None:
            await manager.disconnect(websocket, channel)
        db.close()


@router.websocket("/api/v1/ws/emergencies/{event_id}")
async def emergency_socket(websocket: WebSocket, event_id: str):
    await _serve(websocket, "emergency", event_id)


@router.websocket("/api/v1/ws/location/{session_id}")
async def location_socket(websocket: WebSocket, session_id: str):
    await _serve(websocket, "location", session_id)


@router.websocket("/api/v1/ws/notifications")
async def notification_socket(websocket: WebSocket):
    token = _ticket_protocol(websocket)
    if not token:
        await _close(websocket, 4401, "WebSocket ticket required.")
        return
    try:
        claims = decode_token(token, "ws")
    except jwt.PyJWTError:
        await _close(websocket, 4401, "WebSocket ticket invalid.")
        return
    await _serve(websocket, "notifications", claims.get("resource_id", ""))
