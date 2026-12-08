"""Integration tests verifying Frontend service endpoints & schemas against Backend OpenAPI & Router."""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from fastapi.testclient import TestClient


def _collect_app_paths(router, prefix: str = "") -> set[str]:
    paths: set[str] = set()
    for route in getattr(router, "routes", []):
        route_path = getattr(route, "path", None)
        if route_path is not None:
            paths.add(prefix + route_path)
        sub_router = getattr(route, "original_router", None) or getattr(route, "router", None)
        if sub_router is not None:
            ctx = getattr(route, "include_context", None)
            sub_prefix = prefix + (getattr(ctx, "prefix", "") or getattr(route, "prefix", "") or "")
            paths.update(_collect_app_paths(sub_router, sub_prefix))
    return paths


def test_frontend_api_routes_against_backend_openapi(
    backend_app,
    backend_client: TestClient,
    component_paths: dict[str, Path],
) -> None:
    openapi = backend_client.get("/openapi.json").json()
    backend_paths = set(openapi["paths"].keys()) | _collect_app_paths(backend_app.router)

    services_dir = component_paths["frontend"] / "src" / "services"
    assert services_dir.exists()

    called_paths: set[str] = set()
    for ts_file in services_dir.glob("*.ts"):
        content = ts_file.read_text(encoding="utf-8")
        for match in re.findall(r"['\"`](/api/v1/[a-zA-Z0-9_/${}-]+)['\"`]", content):
            normalized = re.sub(r"\$\{[^}]+\}", "{param}", match).split("?")[0]
            called_paths.add(normalized)

    normalized_backend = {re.sub(r"\{[^}]+\}", "{param}", p) for p in backend_paths}

    known_provisional_gaps = {
        "/api/v1/auth/verify-email",
        "/api/v1/auth/resend-verification",
    }

    missing = sorted(
        p for p in called_paths if p not in normalized_backend and p not in known_provisional_gaps
    )
    assert missing == [], f"Unexpected frontend routes missing in backend: {missing}"


def test_documented_frontend_backend_contract_mismatches(backend_client: TestClient) -> None:
    """Explicitly verify and document real cross-component integration mismatches."""
    email = f"gap-{uuid.uuid4().hex[:8]}@example.com"
    reg = backend_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongIntegrationPassword!2026",
            "display_name": "Gap Check",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    user_id = reg.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Notifications WebSocket ticket requires resource_id=user_id in backend,
    #    whereas frontend wsService.ts omits resource_id when scope='notifications'
    missing_rid = backend_client.post(
        "/api/v1/auth/ws-ticket",
        headers=headers,
        json={"scope": "notifications"},
    )
    assert missing_rid.status_code == 422

    with_rid = backend_client.post(
        "/api/v1/auth/ws-ticket",
        headers=headers,
        json={"scope": "notifications", "resource_id": user_id},
    )
    assert with_rid.status_code == 201
    with backend_client.websocket_connect(
        "/api/v1/ws/notifications",
        subprotocols=["hushguard.v1", f"ticket.{with_rid.json()['ticket']}"],
    ) as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_system_health_and_redacted_status(backend_client: TestClient) -> None:
    health = backend_client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    reg = backend_client.post(
        "/api/v1/auth/register",
        json={
            "email": f"ord-{uuid.uuid4().hex[:8]}@example.com",
            "password": "StrongIntegrationPassword!2026",
            "display_name": "Ordinary User",
        },
    )
    assert reg.status_code == 201
    sys_resp = backend_client.get(
        "/api/v1/system/status",
        headers={"Authorization": f"Bearer {reg.json()['access_token']}"},
    )
    assert sys_resp.status_code == 403
