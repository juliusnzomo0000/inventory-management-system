from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.db.database import get_db
from app.models.category import Category
from app.schemas.category import CategoryCreate, CategoryResponse

router = APIRouter(prefix="/categories", tags=["Categories"])


@router.post(
    "",
    response_model=CategoryResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles("admin", "manager"))],
)
def create_category(
    category_data: CategoryCreate,
    db: Session = Depends(get_db),
):
    name = category_data.name.strip()

    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Category name cannot be blank.",
        )

    existing_category = db.scalar(
        select(Category).where(Category.name == name)
    )

    if existing_category:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A category with this name already exists.",
        )

    category = Category(
        name=name,
        description=category_data.description,
    )

    db.add(category)

    try:
        db.commit()
        db.refresh(category)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A category with this name already exists.",
        )

    return category


@router.get(
    "",
    response_model=list[CategoryResponse],
    dependencies=[Depends(require_roles("admin", "manager", "staff"))],
)
def list_categories(db: Session = Depends(get_db)):
    statement = (
        select(Category)
        .where(Category.is_active.is_(True))
        .order_by(Category.name)
    )

    return list(db.scalars(statement).all())
