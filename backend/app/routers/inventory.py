from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.db.database import get_db
from app.models.inventory_transaction import InventoryTransaction
from app.models.product import Product
from app.schemas.inventory import StockOnHandResponse, StockValueResponse

router = APIRouter(prefix="/inventory", tags=["Inventory Reports"])


def stock_query():
    stock_total = (
        select(
            InventoryTransaction.product_id.label("product_id"),
            func.sum(InventoryTransaction.quantity_change).label("current_stock"),
        )
        .group_by(InventoryTransaction.product_id)
        .subquery()
    )

    return (
        select(
            Product.id.label("product_id"),
            Product.sku,
            Product.name,
            Product.unit,
            func.coalesce(stock_total.c.current_stock, 0).label("current_stock"),
            Product.reorder_level,
        )
        .outerjoin(stock_total, stock_total.c.product_id == Product.id)
        .where(Product.is_active.is_(True))
    )


@router.get(
    "/stock-on-hand",
    response_model=list[StockOnHandResponse],
    dependencies=[Depends(require_roles("admin", "manager", "staff"))],
)
def get_stock_on_hand(db: Session = Depends(get_db)):
    statement = stock_query().order_by(Product.name)
    return db.execute(statement).mappings().all()


@router.get(
    "/low-stock",
    response_model=list[StockOnHandResponse],
    dependencies=[Depends(require_roles("admin", "manager", "staff"))],
)
def get_low_stock(db: Session = Depends(get_db)):
    statement = (
        stock_query()
        .where(
            func.coalesce(
                select(func.sum(InventoryTransaction.quantity_change))
                .where(InventoryTransaction.product_id == Product.id)
                .scalar_subquery(),
                0,
            )
            <= Product.reorder_level
        )
        .order_by(Product.name)
    )
    return db.execute(statement).mappings().all()


@router.get(
    "/stock-value",
    response_model=list[StockValueResponse],
    dependencies=[Depends(require_roles("admin", "manager"))],
)
def get_stock_value(db: Session = Depends(get_db)):
    statement = stock_query().add_columns(
        Product.cost_price.label("cost_price"),
        (
            func.coalesce(
                select(func.sum(InventoryTransaction.quantity_change))
                .where(InventoryTransaction.product_id == Product.id)
                .scalar_subquery(),
                0,
            )
            * Product.cost_price
        ).label("stock_value"),
    ).order_by(Product.name)

    return db.execute(statement).mappings().all()
