from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SaleItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=3)
    unit_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class SaleCreate(BaseModel):
    sale_type: str = "sale"
    sale_date: date
    notes: str | None = Field(default=None, max_length=1000)
    items: list[SaleItemCreate] = Field(min_length=1)

    @field_validator("sale_type")
    @classmethod
    def validate_sale_type(cls, value: str) -> str:
        if value not in {"sale", "issue"}:
            raise ValueError("sale_type must be 'sale' or 'issue'.")
        return value

    @field_validator("notes")
    @classmethod
    def clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class SaleItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    quantity: Decimal
    unit_price: Decimal


class SaleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sale_type: str
    sale_date: date
    status: str
    notes: str | None
    total_amount: Decimal
    items: list[SaleItemResponse]
