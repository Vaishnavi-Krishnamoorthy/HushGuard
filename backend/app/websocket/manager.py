from collections import defaultdict
from typing import Any

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self._channels: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, websocket: WebSocket, channel: str) -> None:
        await websocket.accept(subprotocol="hushguard.v1")
        self._channels[channel].add(websocket)

    async def disconnect(self, websocket: WebSocket, channel: str) -> None:
        self._channels[channel].discard(websocket)
        if not self._channels[channel]:
            self._channels.pop(channel, None)

    async def publish(self, channel: str, message: dict[str, Any]) -> None:
        recipients = tuple(self._channels.get(channel, ()))
        stale: list[WebSocket] = []
        for websocket in recipients:
            try:
                await websocket.send_json(message)
            except Exception:
                stale.append(websocket)
        for websocket in stale:
            await self.disconnect(websocket, channel)

    async def close_channel(self, channel: str, code: int = 4408, reason: str = "Authorization was revoked.") -> None:
        recipients = tuple(self._channels.pop(channel, ()))
        for websocket in recipients:
            try:
                await websocket.close(code=code, reason=reason)
            except Exception:
                pass


manager = ConnectionManager()
