from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.db.database import get_db
from app.models.category import Category
from app.models.product import Product
from app.schemas.product import (
    ProductCreate,
    ProductResponse,
    ProductUpdate,
)

router = APIRouter(prefix="/products", tags=["Products"])


def validate_category(db: Session, category_id: int | None):
    if category_id is None:
        return

    category = db.get(Category, category_id)
    if category is None or not category.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The specified category does not exist or is inactive.",
        )


@router.post(
    "",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles("admin", "manager"))],
)
def create_product(
    product_data: ProductCreate,
    db: Session = Depends(get_db),
):
    sku = product_data.sku.strip()

    existing_product = db.scalar(
        select(Product).where(Product.sku == sku)
    )
    if existing_product:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A product with this SKU already exists.",
        )

    validate_category(db, product_data.category_id)

    product = Product(
        sku=sku,
        name=product_data.name.strip(),
        description=product_data.description,
        category_id=product_data.category_id,
        unit=product_data.unit.strip(),
        cost_price=product_data.cost_price,
        selling_price=product_data.selling_price,
        reorder_level=product_data.reorder_level,
    )

    db.add(product)

    try:
        db.commit()
        db.refresh(product)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The product could not be saved because of a data conflict.",
        )

    return product


@router.get(
    "",
    response_model=list[ProductResponse],
    dependencies=[Depends(require_roles("admin", "manager", "staff"))],
)
def list_products(db: Session = Depends(get_db)):
    statement = (
        select(Product)
        .where(Product.is_active.is_(True))
        .order_by(Product.name)
    )
    return list(db.scalars(statement).all())


@router.get(
    "/{product_id}",
    response_model=ProductResponse,
    dependencies=[Depends(require_roles("admin", "manager", "staff"))],
)
def get_product(
    product_id: int,
    db: Session = Depends(get_db),
):
    product = db.get(Product, product_id)

    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    return product


@router.put(
    "/{product_id}",
    response_model=ProductResponse,
    dependencies=[Depends(require_roles("admin", "manager"))],
)
def update_product(
    product_id: int,
    product_data: ProductUpdate,
    db: Session = Depends(get_db),
):
    product = db.get(Product, product_id)

    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )

    sku = product_data.sku.strip()

    existing_product = db.scalar(
        select(Product).where(
            Product.sku == sku,
            Product.id != product_id,
        )
    )
    if existing_product:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A product with this SKU already exists.",
        )

    validate_category(db, product_data.category_id)

    product.sku = sku
    product.name = product_data.name.strip()
    product.description = product_data.description
    product.category_id = product_data.category_id
    product.unit = product_data.unit.strip()
    product.cost_price = product_data.cost_price
    product.selling_price = product_data.selling_price
    product.reorder_level = product_data.reorder_level

    try:
        db.commit()
        db.refresh(product)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The product could not be updated because of a data conflict.",
        )

    return product
