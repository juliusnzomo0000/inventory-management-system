from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.db.database import get_db
from app.models.product import Product
from app.models.purchase import Purchase
from app.models.purchase_item import PurchaseItem
from app.models.supplier import Supplier
from app.schemas.purchase import PurchaseCreate, PurchaseResponse

router = APIRouter(prefix="/purchases", tags=["Purchases"])


@router.post(
    "",
    response_model=PurchaseResponse,
    status_code=status.HTTP_201_CREATED,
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


@router.get("", response_model=list[PurchaseResponse])
def list_purchases(db: Session = Depends(get_db)):
    statement = (
        select(Purchase)
        .options(selectinload(Purchase.items))
        .order_by(Purchase.id.desc())
    )
    return list(db.scalars(statement).all())


@router.get("/{purchase_id}", response_model=PurchaseResponse)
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
