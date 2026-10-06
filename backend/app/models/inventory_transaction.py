from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
    )

    product_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    transaction_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        index=True,
    )

    quantity_change: Mapped[Decimal] = mapped_column(
        Numeric(18, 3),
        nullable=False,
    )

    purchase_item_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("purchase_items.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    sale_item_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("sale_items.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    stock_adjustment_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("stock_adjustments.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    notes: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            """
            (
                purchase_item_id IS NOT NULL
                AND sale_item_id IS NULL
                AND stock_adjustment_id IS NULL
            )
            OR
            (
                purchase_item_id IS NULL
                AND sale_item_id IS NOT NULL
                AND stock_adjustment_id IS NULL
            )
            OR
            (
                purchase_item_id IS NULL
                AND sale_item_id IS NULL
                AND stock_adjustment_id IS NOT NULL
            )
            OR
            (
                purchase_item_id IS NULL
                AND sale_item_id IS NULL
                AND stock_adjustment_id IS NULL
            )
            """,
            name="ck_inventory_transaction_single_source",
        ),
    )
