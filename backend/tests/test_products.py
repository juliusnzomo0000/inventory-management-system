import os
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.dependencies import get_current_user
from app.db.database import get_db
from app.main import app
from app.models.category import Category
from app.models.product import Product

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
def clean_products_and_categories():
    with TestingSessionLocal() as db:
        db.query(Product).delete()
        db.query(Category).delete()
        db.commit()
    yield


def product_payload(sku="ITEM-001", name="Item"):
    return {
        "sku": sku,
        "name": name,
        "description": "Test product",
        "unit": "piece",
        "cost_price": "100.00",
        "selling_price": "150.00",
        "reorder_level": "2.000",
    }


def test_create_product():
    response = client.post(
        "/products",
        json=product_payload("LAPTOP-001", "Laptop"),
    )

    assert response.status_code == 201
    assert response.json()["sku"] == "LAPTOP-001"
    assert response.json()["name"] == "Laptop"
    assert response.json()["is_active"] is True


def test_list_products():
    client.post("/products", json=product_payload("MOUSE-001", "Mouse"))
    client.post(
        "/products",
        json=product_payload("KEYBOARD-001", "Keyboard"),
    )

    response = client.get("/products")

    assert response.status_code == 200
    assert [item["name"] for item in response.json()] == [
        "Keyboard",
        "Mouse",
    ]


def test_duplicate_product_sku_is_rejected():
    payload = product_payload()

    assert client.post("/products", json=payload).status_code == 201
    assert client.post("/products", json=payload).status_code == 409


def test_negative_product_price_is_rejected():
    payload = product_payload()
    payload["cost_price"] = "-100.00"

    response = client.post("/products", json=payload)

    assert response.status_code == 422


def test_blank_product_name_is_rejected():
    payload = product_payload()
    payload["name"] = "   "

    response = client.post("/products", json=payload)

    assert response.status_code == 422


def test_get_product_by_id():
    created = client.post(
        "/products",
        json=product_payload(),
    )
    product_id = created.json()["id"]

    response = client.get(f"/products/{product_id}")

    assert response.status_code == 200
    assert response.json()["id"] == product_id
    assert response.json()["sku"] == "ITEM-001"


def test_get_missing_product_returns_404():
    response = client.get("/products/999999999")

    assert response.status_code == 404


def test_update_product():
    created = client.post(
        "/products",
        json=product_payload(),
    )
    product_id = created.json()["id"]

    updated_payload = product_payload("ITEM-001-UPDATED", "Updated Item")
    updated_payload["selling_price"] = "200.00"

    response = client.put(
        f"/products/{product_id}",
        json=updated_payload,
    )

    assert response.status_code == 200
    assert response.json()["sku"] == "ITEM-001-UPDATED"
    assert response.json()["name"] == "Updated Item"
    assert response.json()["selling_price"] == "200.00"


def test_update_missing_product_returns_404():
    response = client.put(
        "/products/999999999",
        json=product_payload(),
    )

    assert response.status_code == 404


def test_update_product_with_duplicate_sku_is_rejected():
    first = client.post(
        "/products",
        json=product_payload("ITEM-001", "First"),
    )
    client.post(
        "/products",
        json=product_payload("ITEM-002", "Second"),
    )

    first_id = first.json()["id"]
    updated_payload = product_payload("ITEM-002", "Updated First")

    response = client.put(
        f"/products/{first_id}",
        json=updated_payload,
    )

    assert response.status_code == 409

@pytest.fixture(autouse=True)
def authorize_existing_route_tests():
    admin_user = SimpleNamespace(roles=[SimpleNamespace(name="admin")])
    app.dependency_overrides[get_current_user] = lambda: admin_user
    yield
    app.dependency_overrides.pop(get_current_user, None)

