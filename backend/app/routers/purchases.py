from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.dependencies import require_roles
from app.db.database import get_db
from app.models.inventory_transaction import InventoryTransaction
from app.models.product import Product
from app.models.purchase import Purchase
from app.models.purchase_item import PurchaseItem
from app.models.supplier import Supplier
from app.schemas.purchase import (
    PurchaseCreate,
    PurchaseReceive,
    PurchaseResponse,
)

router = APIRouter(prefix="/purchases", tags=["Purchases"])


@router.post(
    "",
    response_model=PurchaseResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles("admin", "manager"))],
)
def create_purchase(
    purchase_data: PurchaseCreate,
    db: Session = Depends(get_db),
):
    supplier = db.get(Supplier, purchase_data.supplier_id)
    if supplier is None or not supplier.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Supplier does not exist or is inactive.",
        )

    product_ids = [item.product_id for item in purchase_data.items]
    if len(product_ids) != len(set(product_ids)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A product may appear only once in a purchase.",
        )

    products = db.scalars(
        select(Product).where(Product.id.in_(product_ids))
    ).all()
    products_by_id = {product.id: product for product in products}

    for product_id in product_ids:
        product = products_by_id.get(product_id)
        if product is None or not product.is_active:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Product {product_id} does not exist or is inactive.",
            )

    total_amount = sum(
        (item.quantity * item.unit_cost for item in purchase_data.items),
        Decimal("0.00"),
    )

    purchase = Purchase(
        supplier_id=purchase_data.supplier_id,
        reference_number=purchase_data.reference_number,
        purchase_date=purchase_data.purchase_date,
        notes=purchase_data.notes,
        status="draft",
        total_amount=total_amount,
    )

    for item_data in purchase_data.items:
        purchase.items.append(
            PurchaseItem(
                product_id=item_data.product_id,
                quantity=item_data.quantity,
                unit_cost=item_data.unit_cost,
            )
        )

    db.add(purchase)

    try:
        db.commit()
        db.refresh(purchase)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Purchase could not be saved because of a data conflict.",
        )

    return db.scalar(
        select(Purchase)
        .options(selectinload(Purchase.items))
        .where(Purchase.id == purchase.id)
    )


@router.get(
    "",
    response_model=list[PurchaseResponse],
    dependencies=[Depends(require_roles("admin", "manager", "staff"))],
)
def list_purchases(db: Session = Depends(get_db)):
    statement = (
        select(Purchase)
        .options(selectinload(Purchase.items))
        .order_by(Purchase.id.desc())
    )
    return list(db.scalars(statement).all())


@router.get(
    "/{purchase_id}",
    response_model=PurchaseResponse,
    dependencies=[Depends(require_roles("admin", "manager", "staff"))],
)
def get_purchase(
    purchase_id: int,
    db: Session = Depends(get_db),
):
    purchase = db.scalar(
        select(Purchase)
        .options(selectinload(Purchase.items))
        .where(Purchase.id == purchase_id)
    )

    if purchase is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Purchase not found.",
        )

    return purchase


@router.post(
    "/{purchase_id}/receive",
    response_model=PurchaseResponse,
    dependencies=[Depends(require_roles("admin", "manager"))],
)
def receive_purchase(
    purchase_id: int,
    receipt_data: PurchaseReceive,
    db: Session = Depends(get_db),
):
    purchase = db.scalar(
        select(Purchase)
        .where(Purchase.id == purchase_id)
        .with_for_update()
    )

    if purchase is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Purchase not found.",
        )

    if purchase.status in ("received", "cancelled"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot receive a purchase with status '{purchase.status}'.",
        )

    requested_items = receipt_data.items
    item_ids = [item.purchase_item_id for item in requested_items]

    if len(item_ids) != len(set(item_ids)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A purchase item may appear only once per receipt.",
        )

    purchase_items = db.scalars(
        select(PurchaseItem)
        .where(
            PurchaseItem.purchase_id == purchase_id,
            PurchaseItem.id.in_(item_ids),
        )
        .with_for_update()
    ).all()

    items_by_id = {item.id: item for item in purchase_items}

    if len(items_by_id) != len(item_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="One or more items do not belong to this purchase.",
        )

    for receipt_item in requested_items:
        purchase_item = items_by_id[receipt_item.purchase_item_id]
        remaining = purchase_item.quantity - purchase_item.received_quantity

        if receipt_item.quantity > remaining:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Receipt quantity exceeds the remaining quantity "
                    f"for purchase item {purchase_item.id}."
                ),
            )

    product_ids = sorted({item.product_id for item in purchase_items})
    locked_products = db.scalars(
        select(Product)
        .where(Product.id.in_(product_ids))
        .order_by(Product.id)
        .with_for_update()
    ).all()

    if len(locked_products) != len(product_ids):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A product linked to this purchase no longer exists.",
        )

    try:
        for receipt_item in requested_items:
            purchase_item = items_by_id[receipt_item.purchase_item_id]
            purchase_item.received_quantity += receipt_item.quantity

            db.add(
                InventoryTransaction(
                    product_id=purchase_item.product_id,
                    transaction_type="purchase_receipt",
                    quantity_change=receipt_item.quantity,
                    purchase_item_id=purchase_item.id,
                    notes=f"Receipt for purchase {purchase.id}",
                )
            )

        all_received = all(
            item.received_quantity == item.quantity
            for item in db.scalars(
                select(PurchaseItem)
                .where(PurchaseItem.purchase_id == purchase_id)
                .with_for_update()
            ).all()
        )

        purchase.status = "received" if all_received else "partially_received"

        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Receipt could not be saved because of a data conflict.",
        )

    return db.scalar(
        select(Purchase)
        .options(selectinload(Purchase.items))
        .where(Purchase.id == purchase_id)
    )
