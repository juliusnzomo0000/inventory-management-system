from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.db.database import get_db
from app.models.inventory_transaction import InventoryTransaction
from app.models.product import Product
from app.models.stock_adjustment import StockAdjustment
from app.models.user import User
from app.schemas.stock_adjustment import (
    StockAdjustmentCreate,
    StockAdjustmentResponse,
)

router = APIRouter(prefix="/stock-adjustments", tags=["Stock Adjustments"])


@router.post(
    "",
    response_model=StockAdjustmentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles("admin", "manager"))],
)
def create_stock_adjustment(
    adjustment_data: StockAdjustmentCreate,
    db: Session = Depends(get_db),
):
    product = db.scalar(
        select(Product)
        .where(Product.id == adjustment_data.product_id)
        .with_for_update()
    )

    if product is None or not product.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active product not found.",
        )

    user = db.get(User, adjustment_data.created_by)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="An existing active user is required.",
        )

    current_stock = db.scalar(
        select(func.coalesce(func.sum(InventoryTransaction.quantity_change), 0))
        .where(InventoryTransaction.product_id == product.id)
    )
    current_stock = Decimal(current_stock or 0)
    quantity = adjustment_data.quantity

    if adjustment_data.direction == "out" and quantity > current_stock:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Adjustment exceeds available stock.",
        )

    adjustment = StockAdjustment(
        product_id=product.id,
        quantity=quantity,
        direction=adjustment_data.direction,
        reason=adjustment_data.reason,
        created_by=user.id,
    )
    db.add(adjustment)

    try:
        db.flush()

        transaction = InventoryTransaction(
            product_id=product.id,
            transaction_type=(
                "adjustment_in"
                if adjustment_data.direction == "in"
                else "adjustment_out"
            ),
            quantity_change=(
                quantity
                if adjustment_data.direction == "in"
                else -quantity
            ),
            stock_adjustment_id=adjustment.id,
            notes=adjustment_data.reason,
        )
        db.add(transaction)
        db.commit()
        db.refresh(adjustment)
        return adjustment
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The stock adjustment could not be saved.",
        )
