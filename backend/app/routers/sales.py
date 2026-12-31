from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.dependencies import require_roles
from app.db.database import get_db
from app.models.inventory_transaction import InventoryTransaction
from app.models.product import Product
from app.models.sale import Sale
from app.models.sale_item import SaleItem
from app.schemas.sale import SaleCreate, SaleResponse

router = APIRouter(prefix="/sales", tags=["Sales"])


@router.post(
    "",
    response_model=SaleResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles("admin", "manager", "staff"))],
)
def create_sale(sale_data: SaleCreate, db: Session = Depends(get_db)):
    product_ids = [item.product_id for item in sale_data.items]

    if len(product_ids) != len(set(product_ids)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A product may appear only once in a sale.",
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
        (item.quantity * item.unit_price for item in sale_data.items),
        Decimal("0.00"),
    )

    sale = Sale(
        sale_type=sale_data.sale_type,
        sale_date=sale_data.sale_date,
        notes=sale_data.notes,
        status="draft",
        total_amount=total_amount,
    )

    for item_data in sale_data.items:
        sale.items.append(
            SaleItem(
                product_id=item_data.product_id,
                quantity=item_data.quantity,
                unit_price=item_data.unit_price,
            )
        )

    db.add(sale)
    try:
        db.commit()
        db.refresh(sale)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Sale could not be saved because of a data conflict.",
        )

    return db.scalar(
        select(Sale)
        .options(selectinload(Sale.items))
        .where(Sale.id == sale.id)
    )


@router.get(
    "",
    response_model=list[SaleResponse],
    dependencies=[Depends(require_roles("admin", "manager", "staff"))],
)
def list_sales(db: Session = Depends(get_db)):
    statement = (
        select(Sale)
        .options(selectinload(Sale.items))
        .order_by(Sale.id.desc())
    )
    return list(db.scalars(statement).all())


@router.get(
    "/{sale_id}",
    response_model=SaleResponse,
    dependencies=[Depends(require_roles("admin", "manager", "staff"))],
)
def get_sale(sale_id: int, db: Session = Depends(get_db)):
    sale = db.scalar(
        select(Sale)
        .options(selectinload(Sale.items))
        .where(Sale.id == sale_id)
    )

    if sale is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Sale not found.",
        )

    return sale



@router.post(
    "/{sale_id}/complete",
    response_model=SaleResponse,
    dependencies=[Depends(require_roles("admin", "manager", "staff"))],
)
def complete_sale(sale_id: int, db: Session = Depends(get_db)):
    sale = db.scalar(
        select(Sale).where(Sale.id == sale_id).with_for_update()
    )

    if sale is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Sale not found.",
        )

    if sale.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only draft sales can be completed.",
        )

    items = list(sale.items)
    product_ids = sorted({item.product_id for item in items})

    products = db.scalars(
        select(Product)
        .where(Product.id.in_(product_ids))
        .order_by(Product.id)
        .with_for_update()
    ).all()

    if len(products) != len(product_ids):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A product in this sale no longer exists.",
        )

    stock_by_product = {}
    for product_id in product_ids:
        stock = db.scalar(
            select(func.coalesce(func.sum(InventoryTransaction.quantity_change), 0))
            .where(InventoryTransaction.product_id == product_id)
        )
        stock_by_product[product_id] = Decimal(str(stock))

    for item in items:
        available = stock_by_product[item.product_id]
        if available < item.quantity:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Insufficient stock for product {item.product_id}. "
                    f"Available: {available}; requested: {item.quantity}."
                ),
            )
        stock_by_product[item.product_id] -= item.quantity

    for item in items:
        db.add(
            InventoryTransaction(
                product_id=item.product_id,
                transaction_type=sale.sale_type,
                quantity_change=-item.quantity,
                sale_item_id=item.id,
                notes=f"Completed {sale.sale_type} #{sale.id}",
            )
        )

    sale.status = "completed"

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Sale could not be completed because of a data conflict.",
        )

    return db.scalar(
        select(Sale)
        .options(selectinload(Sale.items))
        .where(Sale.id == sale_id)
    )
