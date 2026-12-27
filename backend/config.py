import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)

def normalize_database_url(database_url):
    if not database_url:
        return database_url

    if database_url.startswith("postgres://"):
        database_url = "postgresql://" + database_url[len("postgres://"):]
    if database_url.startswith("postgresql+psycopg://"):
        return (
            "postgresql+psycopg2://"
            + database_url[len("postgresql+psycopg://"):]
        )
    if database_url.startswith("postgresql://"):
        return (
            "postgresql+psycopg2://"
            + database_url[len("postgresql://"):]
        )
    return database_url


# Use PostgreSQL online and SQLite locally.
database_url = normalize_database_url(os.getenv("DATABASE_URL"))


def env_flag(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


class Config:
    SECRET_KEY = os.getenv(
        "SECRET_KEY",
        "development-secret-key"
    )

    JWT_SECRET_KEY = os.getenv(
        "JWT_SECRET_KEY",
        "development-jwt-secret-key"
    )
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=2)
    SQLALCHEMY_DATABASE_URI = database_url or (
        "sqlite:///" + os.path.join(
            INSTANCE_DIR,
            "surplus_food.db"
        )
    )

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    MAX_CONTENT_LENGTH = 5 * 1024 * 1024
    INITIALIZE_DATABASE = env_flag("INITIALIZE_DATABASE")
    SEED_DEMO_USERS = env_flag("SEED_DEMO_USERS")
    ADMIN_BOOTSTRAP_KEY = os.getenv("ADMIN_BOOTSTRAP_KEY", "")
    CORS_ORIGINS = tuple(
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://127.0.0.1:8000,http://localhost:8000",
        ).split(",")
        if origin.strip()
    )