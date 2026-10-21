from fastapi import FastAPI

from app.routers.categories import router as categories_router
from app.routers.products import router as products_router
from app.routers.suppliers import router as suppliers_router
from app.routers.purchases import router as purchases_router
from app.routers.sales import router as sales_router
from app.routers.stock_adjustments import router as stock_adjustments_router
from app.routers.inventory import router as inventory_router
from app.routers.auth import router as auth_router

app = FastAPI(
    title="Inventory Management System",
    description="Production-oriented inventory management system API.",
    version="0.1.0",
)

app.include_router(categories_router)
app.include_router(products_router)
app.include_router(suppliers_router)
app.include_router(purchases_router)
app.include_router(sales_router)
app.include_router(stock_adjustments_router)
app.include_router(inventory_router)
app.include_router(auth_router)


@app.get("/health")
def health_check():
    return {"status": "ok"}
