import os
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import sessionmaker

from app.db.database import get_db
from app.main import app
from app.models.role import Role
from app.models.user import User
from app.core.security import decode_access_token

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/inventory_test_db",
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

    # Registration requires the built-in staff role in the test database.
    with TestingSessionLocal() as db:
        staff_role = db.scalar(select(Role).where(Role.name == "staff"))
        if staff_role is None:
            db.add(
                Role(
                    name="staff",
                    description="Restricted day-to-day operational access.",
                )
            )
            db.commit()

    yield {"username": username, "email": email, "password": password}

    with TestingSessionLocal() as db:
        db.execute(delete(User).where(User.username == username))
        db.commit()


def test_register_creates_user_with_staff_role_without_exposing_password_hash(
    credentials,
):
    response = client.post("/auth/register", json=credentials)

    assert response.status_code == 201, response.text
    data = response.json()
    assert data["username"] == credentials["username"]
    assert data["email"] == credentials["email"]
    assert "password_hash" not in data

    with TestingSessionLocal() as db:
        user = db.scalar(
            select(User).where(User.username == credentials["username"])
        )
        assert user is not None
        assert user.password_hash != credentials["password"]
        assert [role.name for role in user.roles] == ["staff"]


def test_register_cannot_assign_privileged_role(credentials):
    response = client.post(
        "/auth/register",
        json={**credentials, "roles": ["admin", "manager"]},
    )

    assert response.status_code == 201, response.text

    with TestingSessionLocal() as db:
        user = db.scalar(
            select(User).where(User.username == credentials["username"])
        )
        assert user is not None
        assert [role.name for role in user.roles] == ["staff"]


def test_register_rejects_whitespace_only_password(credentials):
    response = client.post(
        "/auth/register",
        json={**credentials, "password": " " * 20},
    )

    assert response.status_code == 422


@pytest.mark.parametrize("missing_claim", ["sub", "iat", "exp"])
def test_decode_access_token_rejects_missing_required_claims(
    missing_claim, monkeypatch
):
    from app.core.config import settings

    monkeypatch.setattr(
        settings, "JWT_SECRET_KEY", "test-only-secret-key-at-least-32-chars"
    )
    claims = {
        "sub": "123",
        "iat": 1_893_456_000,
        "exp": 1_893_456_300,
    }
    del claims[missing_claim]
    token = jwt.encode(
        claims,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )

    with pytest.raises(Exception) as exc_info:
        decode_access_token(token)

    assert getattr(exc_info.value, "status_code", None) == 401


@pytest.mark.parametrize("subject", ["", "0", "-1", "abc", "1 2", 123])
def test_decode_access_token_rejects_invalid_subject(subject, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(
        settings, "JWT_SECRET_KEY", "test-only-secret-key-at-least-32-chars"
    )
    token = jwt.encode(
        {
            "sub": subject,
            "iat": 1_893_456_000,
            "exp": 1_893_456_300,
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )

    with pytest.raises(Exception) as exc_info:
        decode_access_token(token)

    assert getattr(exc_info.value, "status_code", None) == 401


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

def test_require_roles_allows_a_user_with_an_allowed_role():
    from types import SimpleNamespace

    from app.core.dependencies import require_roles

    user = SimpleNamespace(roles=[SimpleNamespace(name="manager")])
    checker = require_roles("admin", "manager")

    assert checker(current_user=user) is user


def test_require_roles_rejects_a_user_without_an_allowed_role():
    from types import SimpleNamespace

    from fastapi import HTTPException

    from app.core.dependencies import require_roles

    user = SimpleNamespace(roles=[SimpleNamespace(name="staff")])
    checker = require_roles("admin", "manager")

    with pytest.raises(HTTPException) as exc_info:
        checker(current_user=user)

    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Insufficient permissions"


@pytest.mark.parametrize("roles", [(), ("owner",), ("admin", "unknown")])
def test_require_roles_rejects_empty_or_unknown_role_names(roles):
    from app.core.dependencies import require_roles

    with pytest.raises(ValueError):
        require_roles(*roles)

