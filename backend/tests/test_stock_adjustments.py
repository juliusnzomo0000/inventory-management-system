from decimal import Decimal
import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import sessionmaker

from app.core.dependencies import get_current_user
from app.db.database import get_db
from app.main import app
from app.models.inventory_transaction import InventoryTransaction
from app.models.product import Product
from app.models.stock_adjustment import StockAdjustment
from app.models.user import User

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
def setup_records():
    db = TestingSessionLocal()
    token = uuid4().hex
    user = User(
        username=f"adjust_{token[:12]}",
        email=f"{token}@example.com",
        password_hash="test-hash",
    )
    product = Product(
        sku=f"ADJ-{token[:12]}",
        name="Adjustment test product",
        unit="piece",
        cost_price=Decimal("2.00"),
        selling_price=Decimal("3.00"),
        reorder_level=Decimal("0.000"),
        is_active=True,
    )
    db.add_all([user, product])
    db.commit()
    db.refresh(user)
    db.refresh(product)

    db.add(
        InventoryTransaction(
            product_id=product.id,
            transaction_type="opening_balance",
            quantity_change=Decimal("10.000"),
            notes="Stock adjustment test opening balance",
        )
    )
    db.commit()

    yield product.id, user.id

    db.execute(
        delete(InventoryTransaction).where(
            InventoryTransaction.product_id == product.id
        )
    )
    db.execute(
        delete(StockAdjustment).where(
            StockAdjustment.product_id == product.id
        )
    )
    db.execute(delete(Product).where(Product.id == product.id))
    db.execute(delete(User).where(User.id == user.id))
    db.commit()
    db.close()


def get_stock(product_id):
    with TestingSessionLocal() as db:
        return db.scalar(
            select(func.coalesce(func.sum(InventoryTransaction.quantity_change), 0))
            .where(InventoryTransaction.product_id == product_id)
        )


def test_incoming_adjustment_increases_stock(setup_records):
    product_id, user_id = setup_records

    response = client.post(
        "/stock-adjustments",
        json={
            "product_id": product_id,
            "quantity": "2.000",
            "direction": "in",
            "reason": "Found extra stock",
            "created_by": user_id,
        },
    )

    assert response.status_code == 201, response.text
    assert response.json()["direction"] == "in"
    assert Decimal(str(get_stock(product_id))) == Decimal("12.000")

    with TestingSessionLocal() as db:
        transaction = db.scalar(
            select(InventoryTransaction).where(
                InventoryTransaction.stock_adjustment_id
                == response.json()["id"]
            )
        )
        assert transaction.transaction_type == "adjustment_in"
        assert transaction.quantity_change == Decimal("2.000")


def test_outgoing_adjustment_decreases_stock(setup_records):
    product_id, user_id = setup_records

    response = client.post(
        "/stock-adjustments",
        json={
            "product_id": product_id,
            "quantity": "3.000",
            "direction": "out",
            "reason": "Damaged stock",
            "created_by": user_id,
        },
    )

    assert response.status_code == 201, response.text
    assert Decimal(str(get_stock(product_id))) == Decimal("7.000")

    with TestingSessionLocal() as db:
        transaction = db.scalar(
            select(InventoryTransaction).where(
                InventoryTransaction.stock_adjustment_id
                == response.json()["id"]
            )
        )
        assert transaction.transaction_type == "adjustment_out"
        assert transaction.quantity_change == Decimal("-3.000")


def test_outgoing_adjustment_cannot_exceed_stock(setup_records):
    product_id, user_id = setup_records

    response = client.post(
        "/stock-adjustments",
        json={
            "product_id": product_id,
            "quantity": "11.000",
            "direction": "out",
            "reason": "Invalid reduction",
            "created_by": user_id,
        },
    )

    assert response.status_code == 409
    assert Decimal(str(get_stock(product_id))) == Decimal("10.000")

    with TestingSessionLocal() as db:
        assert db.scalar(
            select(func.count()).select_from(StockAdjustment).where(
                StockAdjustment.product_id == product_id
            )
        ) == 0


def test_adjustment_rejects_nonexistent_user(setup_records):
    product_id, _ = setup_records

    response = client.post(
        "/stock-adjustments",
        json={
            "product_id": product_id,
            "quantity": "1.000",
            "direction": "in",
            "reason": "Test invalid user",
            "created_by": 999999999,
        },
    )

    assert response.status_code == 422
    assert Decimal(str(get_stock(product_id))) == Decimal("10.000")

@pytest.fixture(autouse=True)
def authorize_existing_route_tests():
    admin_user = SimpleNamespace(id=1, roles=[SimpleNamespace(name="admin")])
    app.dependency_overrides[get_current_user] = lambda: admin_user
    yield
    app.dependency_overrides.pop(get_current_user, None)

def test_staff_cannot_create_stock_adjustments(setup_records):
    product_id, user_id = setup_records
    staff_user = SimpleNamespace(roles=[SimpleNamespace(name="staff")])
    app.dependency_overrides[get_current_user] = lambda: staff_user

    response = client.post(
        "/stock-adjustments",
        json={
            "product_id": product_id,
            "quantity": "1.000",
            "direction": "in",
            "reason": "Restricted staff adjustment",
            "created_by": user_id,
        },
    )

    assert response.status_code == 403

