import os
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.dependencies import get_current_user
from app.db.database import get_db
from app.main import app
from app.models.supplier import Supplier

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
def clean_suppliers():
    with TestingSessionLocal() as db:
        db.query(Supplier).delete()
        db.commit()
    yield


def supplier_payload(name="Test Supplier"):
    return {
        "name": name,
        "contact_person": "John Doe",
        "phone": "0712345678",
        "email": "john@example.com",
        "address": "Nairobi, Kenya",
    }


def test_create_supplier():
    response = client.post(
        "/suppliers",
        json=supplier_payload("Alpha Supplies"),
    )
    assert response.status_code == 201
    assert response.json()["name"] == "Alpha Supplies"
    assert response.json()["is_active"] is True


def test_list_suppliers():
    client.post("/suppliers", json=supplier_payload("Beta Supplies"))
    client.post("/suppliers", json=supplier_payload("Alpha Supplies"))

    response = client.get("/suppliers")

    assert response.status_code == 200
    assert [item["name"] for item in response.json()] == [
        "Alpha Supplies",
        "Beta Supplies",
    ]


def test_get_supplier_by_id():
    created = client.post("/suppliers", json=supplier_payload())
    supplier_id = created.json()["id"]

    response = client.get(f"/suppliers/{supplier_id}")

    assert response.status_code == 200
    assert response.json()["id"] == supplier_id


def test_get_missing_supplier_returns_404():
    response = client.get("/suppliers/999999999")
    assert response.status_code == 404


def test_update_supplier():
    created = client.post("/suppliers", json=supplier_payload())
    supplier_id = created.json()["id"]

    updated_payload = supplier_payload("Updated Supplier")
    updated_payload["phone"] = "0798765432"

    response = client.put(
        f"/suppliers/{supplier_id}",
        json=updated_payload,
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated Supplier"
    assert response.json()["phone"] == "0798765432"


def test_update_missing_supplier_returns_404():
    response = client.put(
        "/suppliers/999999999",
        json=supplier_payload(),
    )
    assert response.status_code == 404


def test_blank_supplier_name_is_rejected():
    response = client.post(
        "/suppliers",
        json=supplier_payload("   "),
    )
    assert response.status_code == 422


def test_optional_supplier_fields_can_be_omitted():
    response = client.post(
        "/suppliers",
        json={"name": "Minimal Supplier"},
    )

    assert response.status_code == 201
    assert response.json()["contact_person"] is None
    assert response.json()["phone"] is None
    assert response.json()["email"] is None
    assert response.json()["address"] is None

@pytest.fixture(autouse=True)
def authorize_existing_route_tests():
    admin_user = SimpleNamespace(roles=[SimpleNamespace(name="admin")])
    app.dependency_overrides[get_current_user] = lambda: admin_user
    yield
    app.dependency_overrides.pop(get_current_user, None)

