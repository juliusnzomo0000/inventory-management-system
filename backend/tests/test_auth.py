from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import sessionmaker

from app.db.database import get_db
from app.main import app
from app.models.user import User

TEST_DATABASE_URL = (
    "postgresql+psycopg://postgres:postgres@localhost:5432/inventory_test_db"
)
engine = create_engine(TEST_DATABASE_URL)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


@pytest.fixture
def credentials():
    token = uuid4().hex[:12]
    username = f"auth_{token}"
    email = f"{token}@example.com"
    password = "SafeTestPassword123!"
    yield {"username": username, "email": email, "password": password}

    with TestingSessionLocal() as db:
        db.execute(delete(User).where(User.username == username))
        db.commit()


def test_register_creates_user_without_exposing_password_hash(credentials):
    response = client.post("/auth/register", json=credentials)

    assert response.status_code == 201, response.text
    data = response.json()
    assert data["username"] == credentials["username"]
    assert data["email"] == credentials["email"]
    assert "password_hash" not in data

    with TestingSessionLocal() as db:
        user = db.query(User).filter_by(username=credentials["username"]).one()
        assert user.password_hash != credentials["password"]


def test_register_rejects_duplicate_username(credentials):
    first = client.post("/auth/register", json=credentials)
    assert first.status_code == 201, first.text

    duplicate = {
        **credentials,
        "email": f"other-{credentials['email']}",
    }
    response = client.post("/auth/register", json=duplicate)

    assert response.status_code == 409


def test_login_returns_bearer_token(credentials, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(
        settings, "JWT_SECRET_KEY", "test-only-secret-key-at-least-32-chars"
    )
    registered = client.post("/auth/register", json=credentials)
    assert registered.status_code == 201, registered.text

    response = client.post(
        "/auth/login",
        json={
            "username": credentials["username"],
            "password": credentials["password"],
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["token_type"] == "bearer"
    assert response.json()["access_token"]


def test_login_rejects_wrong_password(credentials):
    registered = client.post("/auth/register", json=credentials)
    assert registered.status_code == 201, registered.text

    response = client.post(
        "/auth/login",
        json={
            "username": credentials["username"],
            "password": "IncorrectPassword123!",
        },
    )

    assert response.status_code == 401


def test_me_requires_authentication():
    response = client.get("/auth/me")
    assert response.status_code == 401


def test_me_returns_authenticated_user(credentials, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(
        settings, "JWT_SECRET_KEY", "test-only-secret-key-at-least-32-chars"
    )
    registered = client.post("/auth/register", json=credentials)
    assert registered.status_code == 201, registered.text

    login = client.post(
        "/auth/login",
        json={
            "username": credentials["username"],
            "password": credentials["password"],
        },
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]

    response = client.get(
        "/auth/me", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200, response.text
    assert response.json()["username"] == credentials["username"]
