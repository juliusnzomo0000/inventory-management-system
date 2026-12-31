from decimal import Decimal
import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import sessionmaker

from app.core.dependencies import get_current_user
from app.db.database import get_db
from app.main import app
from app.models.inventory_transaction import InventoryTransaction
from app.models.product import Product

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
def report_products():
    db = TestingSessionLocal()
    token = uuid4().hex[:12]
    products = [
        Product(
            sku=f"RPT-{token}-A",
            name=f"Report product A {token}",
            unit="piece",
            cost_price=Decimal("2.50"),
            selling_price=Decimal("4.00"),
            reorder_level=Decimal("3.000"),
            is_active=True,
        ),
        Product(
            sku=f"RPT-{token}-B",
            name=f"Report product B {token}",
            unit="piece",
            cost_price=Decimal("5.00"),
            selling_price=Decimal("7.00"),
            reorder_level=Decimal("2.000"),
            is_active=True,
        ),
    ]
    db.add_all(products)
    db.commit()
    for product in products:
        db.refresh(product)

    db.add_all(
        [
            InventoryTransaction(
                product_id=products[0].id,
                transaction_type="opening_balance",
                quantity_change=Decimal("2.000"),
                notes="Inventory report test",
            ),
            InventoryTransaction(
                product_id=products[1].id,
                transaction_type="opening_balance",
                quantity_change=Decimal("10.000"),
                notes="Inventory report test",
            ),
        ]
    )
    db.commit()

    result = [(p.id, p.sku) for p in products]
    yield result

    ids = [p.id for p in products]
    db.execute(
        delete(InventoryTransaction).where(
            InventoryTransaction.product_id.in_(ids)
        )
    )
    db.execute(delete(Product).where(Product.id.in_(ids)))
    db.commit()
    db.close()


def test_stock_on_hand_reports_ledger_totals(report_products):
    ids = {sku: product_id for product_id, sku in report_products}

    response = client.get("/inventory/stock-on-hand")

    assert response.status_code == 200, response.text
    rows = {row["sku"]: row for row in response.json()}
    assert Decimal(rows[next(s for s in ids if s.endswith("-A"))]["current_stock"]) == Decimal("2.000")
    assert Decimal(rows[next(s for s in ids if s.endswith("-B"))]["current_stock"]) == Decimal("10.000")


def test_low_stock_only_returns_products_at_or_below_reorder_level(report_products):
    response = client.get("/inventory/low-stock")

    assert response.status_code == 200, response.text
    rows = response.json()
    product_a_id, _ = report_products[0]
    product_b_id, _ = report_products[1]
    returned_ids = {row["product_id"] for row in rows}

    assert product_a_id in returned_ids
    assert product_b_id not in returned_ids
    for row in rows:
        assert Decimal(row["current_stock"]) <= Decimal(row["reorder_level"])


def test_stock_value_uses_cost_price(report_products):
    response = client.get("/inventory/stock-value")

    assert response.status_code == 200, response.text
    rows = {row["product_id"]: row for row in response.json()}

    for product_id, sku in report_products:
        row = rows[product_id]
        assert Decimal(row["stock_value"]) == (
            Decimal(row["current_stock"]) * Decimal(row["cost_price"])
        )

@pytest.fixture(autouse=True)
def authorize_existing_route_tests():
    admin_user = SimpleNamespace(id=1, roles=[SimpleNamespace(name="admin")])
    app.dependency_overrides[get_current_user] = lambda: admin_user
    yield
    app.dependency_overrides.pop(get_current_user, None)

def test_staff_can_read_stock_but_not_stock_value(report_products):
    staff_user = SimpleNamespace(roles=[SimpleNamespace(name="staff")])
    app.dependency_overrides[get_current_user] = lambda: staff_user

    stock_response = client.get("/inventory/stock-on-hand")
    value_response = client.get("/inventory/stock-value")

    assert stock_response.status_code == 200, stock_response.text
    assert value_response.status_code == 403


def test_inventory_reports_require_authentication():
    app.dependency_overrides.pop(get_current_user, None)

    response = client.get("/inventory/stock-on-hand")

    assert response.status_code == 401

