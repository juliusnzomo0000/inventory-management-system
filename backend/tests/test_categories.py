import os
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.dependencies import get_current_user
from app.db.database import get_db
from app.main import app


TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/inventory_test_db",
)

test_engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
TestingSessionLocal = sessionmaker(
    bind=test_engine,
    autoflush=False,
    autocommit=False,
)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_categories():
    with TestingSessionLocal() as db:
        from app.models.category import Category

        db.query(Category).delete()
        db.commit()
    yield


def test_create_category():
    response = client.post(
        "/categories",
        json={"name": "Electronics", "description": "Electronic items"},
    )

    assert response.status_code == 201
    assert response.json()["name"] == "Electronics"
    assert response.json()["description"] == "Electronic items"
    assert response.json()["is_active"] is True


def test_list_categories():
    client.post("/categories", json={"name": "Electronics"})
    client.post("/categories", json={"name": "Furniture"})

    response = client.get("/categories")

    assert response.status_code == 200
    assert [item["name"] for item in response.json()] == [
        "Electronics",
        "Furniture",
    ]


def test_duplicate_category_name_is_rejected():
    client.post("/categories", json={"name": "Electronics"})

    response = client.post("/categories", json={"name": "Electronics"})

    assert response.status_code == 409


def test_blank_category_name_is_rejected():
    response = client.post("/categories", json={"name": "   "})

    assert response.status_code == 422

@pytest.fixture(autouse=True)
def authorize_existing_route_tests():
    admin_user = SimpleNamespace(roles=[SimpleNamespace(name="admin")])
    app.dependency_overrides[get_current_user] = lambda: admin_user
    yield
    app.dependency_overrides.pop(get_current_user, None)

def test_list_categories_requires_authentication():
    app.dependency_overrides.pop(get_current_user, None)

    response = client.get("/categories")

    assert response.status_code == 401


def test_staff_cannot_create_categories():
    staff_user = SimpleNamespace(roles=[SimpleNamespace(name="staff")])
    app.dependency_overrides[get_current_user] = lambda: staff_user

    response = client.post(
        "/categories",
        json={"name": "Restricted Category"},
    )

    assert response.status_code == 403

