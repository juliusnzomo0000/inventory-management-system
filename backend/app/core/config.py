import os
from pathlib import Path

from dotenv import load_dotenv


# Load the backend/.env file.
# Existing system environment variables take precedence.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=ENV_FILE, override=False)


class Settings:
    APP_NAME: str = os.getenv(
        "APP_NAME",
        "Inventory Management System",
    )

    APP_VERSION: str = os.getenv("APP_VERSION", "0.1.0")

    DEBUG: bool = os.getenv(
        "DEBUG",
        "false",
    ).lower() == "true"

    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "")

    JWT_ALGORITHM: str = "HS256"

    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(
        os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30")
    )

    if ACCESS_TOKEN_EXPIRE_MINUTES <= 0:
        raise ValueError(
            "ACCESS_TOKEN_EXPIRE_MINUTES must be greater than zero"
        )


settings = Settings()
