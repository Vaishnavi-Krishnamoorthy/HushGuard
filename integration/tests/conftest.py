"""Shared fixtures wiring real Backend FastAPI, Alembic DB, AI Engine ONNX, and Frontend paths."""

from __future__ import annotations

import base64
import importlib
import os
import sys
import tempfile
from pathlib import Path
from typing import Iterator

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

INTEGRATION_REPO_ROOT = Path(__file__).resolve().parents[2]
SCRATCH_ROOT = INTEGRATION_REPO_ROOT.parent


def _resolve_component(env_var: str, candidates: list[Path]) -> Path:
    override = os.environ.get(env_var)
    if override:
        p = Path(override).resolve()
        if p.exists():
            return p
    for cand in candidates:
        if cand.exists():
            return cand.resolve()
    raise RuntimeError(f"Could not locate component directory for {env_var}. Checked: {candidates}")


BACKEND_DIR = _resolve_component(
    "HUSHGUARD_BACKEND_DIR",
    [
        INTEGRATION_REPO_ROOT / "backend",
        SCRATCH_ROOT / "backend" / "backend",
    ],
)
AI_ENGINE_DIR = _resolve_component(
    "HUSHGUARD_AI_ENGINE_DIR",
    [
        INTEGRATION_REPO_ROOT / "ai-engine",
        SCRATCH_ROOT.parent / "HushGuard" / "ai-engine",
    ],
)
FRONTEND_DIR = _resolve_component(
    "HUSHGUARD_FRONTEND_DIR",
    [
        INTEGRATION_REPO_ROOT / "frontend",
        SCRATCH_ROOT / "frontend" / "frontend",
    ],
)

AI_SERVICE_TOKEN = "integration-ai-service-secret-token-32bytes-min"
JWT_SECRET = "integration-jwt-secret-key-at-least-32-chars"
AUDIO_KEY_B64 = base64.b64encode(os.urandom(32)).decode("ascii")
DEVICE_KEY_B64 = base64.b64encode(os.urandom(32)).decode("ascii")

# Ensure imports resolve cleanly for both backend (`app.*`) and ai-engine (`hushguard_ai.*`)
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(AI_ENGINE_DIR / "src") not in sys.path:
    sys.path.insert(0, str(AI_ENGINE_DIR / "src"))


@pytest.fixture(scope="session")
def component_paths() -> dict[str, Path]:
    return {
        "backend": BACKEND_DIR,
        "ai_engine": AI_ENGINE_DIR,
        "frontend": FRONTEND_DIR,
    }


@pytest.fixture(scope="session")
def migrated_backend_env() -> Iterator[dict[str, str]]:
    """Run real Alembic 0001_initial_schema migration on a clean temporary SQLite DB."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="hushguard_int_"))
    db_path = tmp_dir / "integration_test.db"
    evidence_dir = tmp_dir / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite:///{db_path.as_posix()}"

    env_overrides = {
        "ENVIRONMENT": "development",
        "DATABASE_URL": db_url,
        "JWT_SECRET_KEY": JWT_SECRET,
        "AI_ENGINE_TOKEN": AI_SERVICE_TOKEN,
        "RATE_LIMIT_ENABLED": "false",
        "CORS_ORIGINS": "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000",
        "AUDIO_ENCRYPTION_KEY": AUDIO_KEY_B64,
        "DEVICE_TOKEN_ENCRYPTION_KEY": DEVICE_KEY_B64,
        "EVIDENCE_STORAGE_DIR": str(evidence_dir),
        "TWILIO_ACCOUNT_SID": "",
        "TWILIO_AUTH_TOKEN": "",
        "TWILIO_FROM_NUMBER": "",
        "FIREBASE_CREDENTIALS_PATH": "",
        "SMTP_HOST": "",
        "SMTP_FROM_ADDRESS": "",
    }
    for k, v in env_overrides.items():
        os.environ[k] = v

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(alembic_cfg, "head")

    yield {"db_url": db_url, "db_path": str(db_path), "evidence_dir": str(evidence_dir)}


@pytest.fixture(scope="session")
def backend_app(migrated_backend_env: dict[str, str]):
    """Load the actual backend FastAPI app configured against the migrated DB."""
    from app.core.config import get_settings

    get_settings.cache_clear()
    for mod_name in ("app.core.config", "app.core.db", "app.main"):
        if mod_name in sys.modules:
            importlib.reload(sys.modules[mod_name])
    from app.main import app  # noqa: E402

    return app


@pytest.fixture(scope="session")
def backend_client(backend_app) -> Iterator[TestClient]:
    with TestClient(backend_app) as client:
        yield client


@pytest.fixture(scope="session")
def ai_service():
    """Load the real ONNX HushGuardAIService using ai-engine/models/hushguard_cnn.onnx."""
    from hushguard_ai.config import EngineConfig
    from hushguard_ai.inference.classifier import AcousticClassifier
    from hushguard_ai.integration.api import HushGuardAIService

    cfg = EngineConfig.from_json(AI_ENGINE_DIR / "configs" / "engine_config.json")
    onnx_path = AI_ENGINE_DIR / "models" / "hushguard_cnn.onnx"
    assert onnx_path.exists(), f"Missing ONNX model at {onnx_path}"
    clf = AcousticClassifier(model_path=onnx_path, config=cfg, backend="onnx")
    return HushGuardAIService(classifier=clf, config=cfg)


@pytest.fixture(scope="session")
def ai_fastapi_client(ai_service) -> Iterator[TestClient]:
    from hushguard_ai.integration.api import create_app

    with TestClient(create_app(ai_service)) as client:
        yield client


@pytest.fixture()
def backend_asgi_transport(backend_app) -> httpx.BaseTransport:
    """In-process ASGI transport that routes httpx.Client directly to the real FastAPI backend."""

    class _ASGITransportBridge(httpx.BaseTransport):
        def __init__(self, app) -> None:
            self._tc = TestClient(app)

        def handle_request(self, request: httpx.Request) -> httpx.Response:
            resp = self._tc.request(
                method=request.method,
                url=str(request.url.raw_path.decode("ascii")),
                headers=dict(request.headers),
                content=request.content,
            )
            return httpx.Response(
                status_code=resp.status_code,
                headers=resp.headers,
                content=resp.content,
            )

    return _ASGITransportBridge(backend_app)
