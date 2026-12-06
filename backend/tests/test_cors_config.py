import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings


def test_default_cors_and_preflight_support_vite_dev_origin(client):
    default_settings = Settings(_env_file=None)
    assert "http://localhost:5173" in default_settings.allowed_origins
    assert "http://127.0.0.1:5173" in default_settings.allowed_origins
    assert "*" not in default_settings.allowed_origins

    response = client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers["access-control-allow-credentials"] == "true"


def test_cors_rejects_wildcard_origin_with_credentials_policy():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_origins="*")
    assert "*" not in settings.allowed_origins


def test_production_cors_requires_explicit_https_origins():
    production = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key="production-secret-with-at-least-32-characters",
        cors_origins="https://app.hushguard.example",
        frontend_base_url="https://app.hushguard.example",
    )
    production.validate_deployment_secrets()

    insecure = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key="production-secret-with-at-least-32-characters",
        cors_origins="http://app.hushguard.example",
        frontend_base_url="http://app.hushguard.example",
    )
    with pytest.raises(RuntimeError, match="must use HTTPS"):
        insecure.validate_deployment_secrets()
