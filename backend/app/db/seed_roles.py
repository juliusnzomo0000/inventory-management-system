"""Idempotently seed the application's built-in roles.

Run from the backend directory with:
    python -m app.db.seed_roles
"""

from sqlalchemy.dialects.postgresql import insert

from app.db.database import SessionLocal
from app.models.role import Role


DEFAULT_ROLES = (
    {
        "name": "admin",
        "description": "Full system administration and access control.",
    },
    {
        "name": "manager",
        "description": "Inventory and operational management.",
    },
    {
        "name": "staff",
        "description": "Restricted day-to-day operational access.",
    },
)


def seed_roles() -> None:
    statement = insert(Role).values(DEFAULT_ROLES).on_conflict_do_nothing(
        index_elements=[Role.name]
    )

    with SessionLocal.begin() as db:
        db.execute(statement)


if __name__ == "__main__":
    seed_roles()
    print("Default roles seeded successfully.")
