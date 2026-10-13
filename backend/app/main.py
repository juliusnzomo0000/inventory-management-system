from fastapi import FastAPI

from app.routers.categories import router as categories_router

app = FastAPI(
    title="Inventory Management System",
    description="Production-oriented inventory management system API.",
    version="0.1.0",
)

app.include_router(categories_router)


@app.get("/health")
def health_check():
    return {"status": "ok"}
