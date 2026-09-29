"""Addresses and passwords of the three stores, read from `.env` at the repository root.

Values already set in the environment win over `.env`, so a shell can override one setting.
Nothing secret is written in code; `.env.example` lists every name.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def load_env_file() -> None:
    """Load `.env` into os.environ (without overriding values that are already set)."""
    try:
        from dotenv import load_dotenv
    except ImportError:          # python-dotenv missing: rely on the environment only
        return
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=False)


def _need(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not set. Add it to {ENV_FILE} (see .env.example).")
    return value


@dataclass(frozen=True)
class StoreSettings:
    postgres_dsn: str
    redis_host: str
    redis_port: int
    redis_password: str
    minio_endpoint: str
    minio_user: str
    minio_password: str
    minio_bucket: str


@lru_cache(maxsize=1)
def store_settings() -> StoreSettings:
    load_env_file()
    dsn = (f"host={_need('POSTGRES_HOST')} port={_need('POSTGRES_PORT')} dbname={_need('POSTGRES_DB')} "
           f"user={_need('DATA_COLLECTION_DB_USER')} password={_need('DATA_COLLECTION_DB_PASSWORD')}")
    return StoreSettings(
        postgres_dsn=dsn,
        redis_host=_need("REDIS_HOST"),
        redis_port=int(_need("REDIS_PORT")),
        redis_password=_need("REDIS_PASSWORD"),
        minio_endpoint=f"{_need('MINIO_HOST')}:{_need('MINIO_API_PORT')}",
        minio_user=_need("MINIO_ROOT_USER"),
        minio_password=_need("MINIO_ROOT_PASSWORD"),
        minio_bucket=_need("MINIO_BUCKET"),
    )


def sqlalchemy_url() -> str:
    """The same PostgreSQL login as a SQLAlchemy URL (Alembic uses it)."""
    load_env_file()
    from urllib.parse import quote
    return (f"postgresql+psycopg://{quote(_need('DATA_COLLECTION_DB_USER'))}:"
            f"{quote(_need('DATA_COLLECTION_DB_PASSWORD'))}@{_need('POSTGRES_HOST')}:"
            f"{_need('POSTGRES_PORT')}/{_need('POSTGRES_DB')}")
