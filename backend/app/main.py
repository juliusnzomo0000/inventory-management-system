from fastapi import FastAPI

app = FastAPI(
    title="Inventory Management System",
    description="Production-oriented inventory management system API.",
    version="0.1.0",
)


@app.get("/health")
def health_check():
    return {"status": "ok"}
