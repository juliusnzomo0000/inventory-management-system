from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PurchaseItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=3)
    unit_cost: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class PurchaseCreate(BaseModel):
    supplier_id: int = Field(gt=0)
    reference_number: str | None = Field(default=None, max_length=100)
    purchase_date: date
    notes: str | None = Field(default=None, max_length=1000)
    items: list[PurchaseItemCreate] = Field(min_length=1)

    @field_validator("reference_number", "notes")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class PurchaseItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    quantity: Decimal
    unit_cost: Decimal
    received_quantity: Decimal


class PurchaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    supplier_id: int
    reference_number: str | None
    purchase_date: date
    status: str
    notes: str | None
    total_amount: Decimal
    items: list[PurchaseItemResponse]


class PurchaseReceiveItem(BaseModel):
    purchase_item_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=3)


class PurchaseReceive(BaseModel):
    items: list[PurchaseReceiveItem] = Field(min_length=1)
