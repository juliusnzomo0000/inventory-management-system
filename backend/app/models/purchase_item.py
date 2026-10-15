from decimal import Decimal

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class PurchaseItem(Base):
    __tablename__ = "purchase_items"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
    )

    purchase: Mapped["Purchase"] = relationship("Purchase", back_populates="items")

    purchase_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("purchases.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    product_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 3),
        nullable=False,
    )

    unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    received_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 3),
        default=0,
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_purchase_item_quantity_positive",
        ),
        CheckConstraint(
            "unit_cost >= 0",
            name="ck_purchase_item_unit_cost_non_negative",
        ),
        CheckConstraint(
            "received_quantity >= 0",
            name="ck_purchase_item_received_quantity_non_negative",
        ),
        CheckConstraint(
            "received_quantity <= quantity",
            name="ck_purchase_item_received_not_exceed_quantity",
        ),
    )
