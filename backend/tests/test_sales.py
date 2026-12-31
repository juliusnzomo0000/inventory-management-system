from decimal import Decimal
import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.core.dependencies import get_current_user
from app.db.database import get_db
from app.main import app
from app.models.inventory_transaction import InventoryTransaction
from app.models.sale import Sale
from app.models.sale_item import SaleItem

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/inventory_test_db",
)
test_engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
TestingSessionLocal = sessionmaker(
    bind=test_engine, autoflush=False, autocommit=False
)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


def clean_sales():
    with TestingSessionLocal() as db:
        item_ids = select(SaleItem.id).where(SaleItem.sale_id == Sale.id)
        db.query(InventoryTransaction).filter(
            InventoryTransaction.sale_item_id.in_(
                select(SaleItem.id)
            )
        ).delete(synchronize_session=False)
        db.query(SaleItem).delete(synchronize_session=False)
        db.query(Sale).delete(synchronize_session=False)
        db.query(InventoryTransaction).filter(
            InventoryTransaction.notes == "Sales test opening stock"
        ).delete(synchronize_session=False)
        db.commit()


@pytest.fixture(autouse=True)
def cleanup_sales():
    clean_sales()
    yield
    clean_sales()


def create_product(stock="10.000"):
    suffix = uuid4().hex[:10]
    response = client.post(
        "/products",
        json={
            "sku": f"SALE-{suffix}",
            "name": f"Sales test product {suffix}",
            "unit": "piece",
            "cost_price": "2.00",
            "selling_price": "5.00",
            "reorder_level": "0.000",
        },
    )
    assert response.status_code == 201, response.text
    product_id = response.json()["id"]

    with TestingSessionLocal() as db:
        db.add(
            InventoryTransaction(
                product_id=product_id,
                transaction_type="opening_balance",
                quantity_change=Decimal(stock),
                notes="Sales test opening stock",
            )
        )
        db.commit()

    return product_id


def create_sale(product_id, quantity):
    return client.post(
        "/sales",
        json={
            "sale_type": "sale",
            "sale_date": "2026-10-18",
            "items": [
                {
                    "product_id": product_id,
                    "quantity": quantity,
                    "unit_price": "5.00",
                }
            ],
        },
    )


def get_stock(product_id):
    with TestingSessionLocal() as db:
        value = db.scalar(
            select(
                func.coalesce(
                    func.sum(InventoryTransaction.quantity_change), 0
                )
            ).where(InventoryTransaction.product_id == product_id)
        )
        return Decimal(str(value))


def test_completing_sale_deducts_stock():
    product_id = create_product("10.000")
    response = create_sale(product_id, "3.000")
    assert response.status_code == 201, response.text

    sale_id = response.json()["id"]
    assert get_stock(product_id) == Decimal("10.000")

    completed = client.post(f"/sales/{sale_id}/complete")
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    assert get_stock(product_id) == Decimal("7.000")

    with TestingSessionLocal() as db:
        entries = db.scalars(
            select(InventoryTransaction).where(
                InventoryTransaction.sale_item_id == response.json()["items"][0]["id"]
            )
        ).all()
        assert len(entries) == 1
        assert entries[0].transaction_type == "sale"
        assert entries[0].quantity_change == Decimal("-3.000")


def test_sale_with_insufficient_stock_is_rejected():
    product_id = create_product("2.000")
    response = create_sale(product_id, "3.000")
    assert response.status_code == 201, response.text

    sale_id = response.json()["id"]
    completed = client.post(f"/sales/{sale_id}/complete")

    assert completed.status_code == 409, completed.text
    assert get_stock(product_id) == Decimal("2.000")

    with TestingSessionLocal() as db:
        sale = db.get(Sale, sale_id)
        assert sale.status == "draft"
        ledger_count = db.scalar(
            select(func.count())
            .select_from(InventoryTransaction)
            .where(InventoryTransaction.sale_item_id.is_not(None))
        )
        assert ledger_count == 0

@pytest.fixture(autouse=True)
def authorize_existing_route_tests():
    admin_user = SimpleNamespace(id=1, roles=[SimpleNamespace(name="admin")])
    app.dependency_overrides[get_current_user] = lambda: admin_user
    yield
    app.dependency_overrides.pop(get_current_user, None)

def test_staff_can_create_and_complete_sales():
    product_id = create_product("5.000")
    staff_user = SimpleNamespace(roles=[SimpleNamespace(name="staff")])
    app.dependency_overrides[get_current_user] = lambda: staff_user

    created = create_sale(product_id, "2.000")
    assert created.status_code == 201, created.text

    completed = client.post(f"/sales/{created.json()['id']}/complete")
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    assert get_stock(product_id) == Decimal("3.000")

