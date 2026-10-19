from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class StockOnHandResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: int
    sku: str
    name: str
    unit: str
    current_stock: Decimal
    reorder_level: Decimal


class StockValueResponse(StockOnHandResponse):
    cost_price: Decimal
    stock_value: Decimal
