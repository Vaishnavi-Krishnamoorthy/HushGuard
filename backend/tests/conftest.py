import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base, get_db
from app.main import app
from app.middleware.rate_limit import InMemoryRateLimitMiddleware


@pytest.fixture()
def database():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    yield TestingSession
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def db_session(database):
    db = database()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def client(database, monkeypatch):
    monkeypatch.setattr("app.websocket.routes.SessionLocal", database)
    def override_get_db():
        db = database()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    stack = app.middleware_stack
    while stack is not None:
        if isinstance(stack, InMemoryRateLimitMiddleware):
            stack.enabled = False
            stack._requests.clear()
            break
        stack = getattr(stack, "app", None)
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def register_user(client: TestClient, email: str = "sam@example.com") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "HushGuard!Secure9", "display_name": "Sam"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def authorize(client: TestClient, token: str):
    client.headers.update({"Authorization": f"Bearer {token}"})
