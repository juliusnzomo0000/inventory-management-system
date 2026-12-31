from decimal import Decimal
import os
from types import SimpleNamespace
import pytest
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.dependencies import get_current_user
from app.db.database import get_db
from app.main import app
from app.models.inventory_transaction import InventoryTransaction
from app.models.purchase import Purchase
from app.models.purchase_item import PurchaseItem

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


def clean_purchase_records():
    with TestingSessionLocal() as db:
        item_ids = select(PurchaseItem.id)
        db.query(InventoryTransaction).filter(
            InventoryTransaction.purchase_item_id.in_(item_ids)
        ).delete(synchronize_session=False)
        db.query(PurchaseItem).delete(synchronize_session=False)
        db.query(Purchase).delete(synchronize_session=False)
        db.commit()


@pytest.fixture(autouse=True)
def clean_purchases():
    clean_purchase_records()
    yield
    clean_purchase_records()


def create_supplier():
    response = client.post(
        "/suppliers",
        json={"name": f"Purchase Test Supplier {uuid4().hex[:8]}"},
    )
    assert response.status_code == 201
    return response.json()["id"]


def create_product():
    response = client.post(
        "/products",
        json={
            "sku": f"PURCHASE-TEST-{uuid4().hex[:8]}",
            "name": "Purchase Test Product",
            "unit": "piece",
            "cost_price": "3.50",
            "selling_price": "5.00",
            "reorder_level": "2.000",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def purchase_payload(supplier_id, product_id):
    return {
        "supplier_id": supplier_id,
        "reference_number": "PO-TEST-001",
        "purchase_date": "2026-10-15",
        "notes": "Test purchase",
        "items": [
            {
                "product_id": product_id,
                "quantity": "2.000",
                "unit_cost": "3.50",
            }
        ],
    }


def test_create_purchase():
    supplier_id = create_supplier()
    product_id = create_product()

    response = client.post(
        "/purchases",
        json=purchase_payload(supplier_id, product_id),
    )

    assert response.status_code == 201
    data = response.json()
    assert data["supplier_id"] == supplier_id
    assert data["status"] == "draft"
    assert data["total_amount"] == "7.00"
    assert len(data["items"]) == 1
    assert data["items"][0]["product_id"] == product_id
    assert data["items"][0]["quantity"] == "2.000"
    assert data["items"][0]["received_quantity"] == "0.000"


def test_list_and_get_purchase():
    supplier_id = create_supplier()
    product_id = create_product()
    created = client.post(
        "/purchases",
        json=purchase_payload(supplier_id, product_id),
    )
    assert created.status_code == 201
    purchase_id = created.json()["id"]

    listing = client.get("/purchases")
    assert listing.status_code == 200
    assert any(item["id"] == purchase_id for item in listing.json())

    response = client.get(f"/purchases/{purchase_id}")
    assert response.status_code == 200
    assert response.json()["id"] == purchase_id
    assert len(response.json()["items"]) == 1


def test_get_missing_purchase_returns_404():
    response = client.get("/purchases/999999999")
    assert response.status_code == 404


def test_create_purchase_rejects_missing_supplier():
    product_id = create_product()
    payload = purchase_payload(999999999, product_id)

    response = client.post("/purchases", json=payload)

    assert response.status_code == 422


def test_create_purchase_rejects_missing_product():
    supplier_id = create_supplier()
    payload = purchase_payload(supplier_id, 999999999)

    response = client.post("/purchases", json=payload)

    assert response.status_code == 422


def test_create_purchase_rejects_duplicate_product_items():
    supplier_id = create_supplier()
    product_id = create_product()
    payload = purchase_payload(supplier_id, product_id)
    payload["items"].append(payload["items"][0])

    response = client.post("/purchases", json=payload)

    assert response.status_code == 422


def test_purchase_supports_partial_and_full_receiving():
    supplier_id = create_supplier()
    product_id = create_product()
    response = client.post(
        "/purchases",
        json=purchase_payload(supplier_id, product_id),
    )
    assert response.status_code == 201
    purchase = response.json()
    purchase_id = purchase["id"]
    item_id = purchase["items"][0]["id"]

    partial = client.post(
        f"/purchases/{purchase_id}/receive",
        json={
            "items": [
                {"purchase_item_id": item_id, "quantity": "1.000"}
            ]
        },
    )
    assert partial.status_code == 200
    assert partial.json()["status"] == "partially_received"
    assert partial.json()["items"][0]["received_quantity"] == "1.000"

    final = client.post(
        f"/purchases/{purchase_id}/receive",
        json={
            "items": [
                {"purchase_item_id": item_id, "quantity": "1.000"}
            ]
        },
    )
    assert final.status_code == 200
    assert final.json()["status"] == "received"
    assert final.json()["items"][0]["received_quantity"] == "2.000"


def test_purchase_receiving_rejects_quantity_above_ordered_amount():
    supplier_id = create_supplier()
    product_id = create_product()
    response = client.post(
        "/purchases",
        json=purchase_payload(supplier_id, product_id),
    )
    assert response.status_code == 201
    purchase = response.json()

    receipt = client.post(
        f"/purchases/{purchase['id']}/receive",
        json={
            "items": [
                {
                    "purchase_item_id": purchase["items"][0]["id"],
                    "quantity": "3.000",
                }
            ]
        },
    )
    assert receipt.status_code == 422

    unchanged = client.get(f"/purchases/{purchase['id']}")
    assert unchanged.status_code == 200
    assert unchanged.json()["status"] == "draft"
    assert unchanged.json()["items"][0]["received_quantity"] == "0.000"


def test_purchase_receipt_creates_inventory_ledger_entry():
    supplier_id = create_supplier()
    product_id = create_product()
    response = client.post(
        "/purchases",
        json=purchase_payload(supplier_id, product_id),
    )
    assert response.status_code == 201
    purchase = response.json()
    item_id = purchase["items"][0]["id"]

    receipt = client.post(
        f"/purchases/{purchase['id']}/receive",
        json={
            "items": [
                {"purchase_item_id": item_id, "quantity": "1.500"}
            ]
        },
    )
    assert receipt.status_code == 200

    with TestingSessionLocal() as db:
        transaction = db.scalar(
            select(InventoryTransaction).where(
                InventoryTransaction.purchase_item_id == item_id
            )
        )
        assert transaction is not None
        assert transaction.transaction_type == "purchase_receipt"
        assert transaction.quantity_change == Decimal("1.500")

@pytest.fixture(autouse=True)
def authorize_existing_route_tests():
    admin_user = SimpleNamespace(id=1, roles=[SimpleNamespace(name="admin")])
    app.dependency_overrides[get_current_user] = lambda: admin_user
    yield
    app.dependency_overrides.pop(get_current_user, None)

def test_staff_cannot_create_purchases():
    supplier_id = create_supplier()
    product_id = create_product()
    staff_user = SimpleNamespace(roles=[SimpleNamespace(name="staff")])
    app.dependency_overrides[get_current_user] = lambda: staff_user

    response = client.post(
        "/purchases",
        json=purchase_payload(supplier_id, product_id),
    )

    assert response.status_code == 403

