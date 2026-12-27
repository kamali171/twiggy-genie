"""SQLAlchemy database engine, session management, and declarative base."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import DATABASE_URL


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


_is_sqlite = DATABASE_URL.startswith("sqlite")
_connect_args = {"check_same_thread": False} if _is_sqlite else {"connect_timeout": 10}
_engine_kwargs = {"pool_pre_ping": True} if not _is_sqlite else {}
if not _is_sqlite:
    _engine_kwargs["pool_recycle"] = 300

engine = create_engine(
    DATABASE_URL,
    connect_args=_connect_args,
    future=True,
    echo=False,
    **_engine_kwargs,
)


if _is_sqlite:
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    future=True,
)


def init_db() -> None:
    """Create all tables if they do not already exist and apply safe column upgrades.

    Compatible with both SQLite and PostgreSQL using SQLAlchemy inspection.
    """
    from sqlalchemy import inspect, text
    from backend import models  # noqa: F401
    Base.metadata.create_all(bind=engine)

    is_sqlite = DATABASE_URL.startswith("sqlite")
    ts_type = "DATETIME" if is_sqlite else "TIMESTAMPTZ"
    float_type = "FLOAT" if is_sqlite else "DOUBLE PRECISION"
    bool_true = "1" if is_sqlite else "TRUE"
    bool_false = "0" if is_sqlite else "FALSE"

    upgrades: dict[str, list[tuple[str, str]]] = {
        "confirmation_records": [
            ("expires_at", ts_type),
        ],
        "user_repeat_foods": [
            ("saved_price", f"{float_type} DEFAULT 0.0"),
            ("is_favourite", f"BOOLEAN DEFAULT {bool_false}"),
        ],
        "dishes": [
            ("description", "TEXT"),
            ("description_source", "VARCHAR(40)"),
            ("description_updated_at", ts_type),
            ("ingredients_json", "TEXT"),
            ("serving_size", "VARCHAR(80)"),
            ("category", "VARCHAR(80)"),
            ("portion_variant", "VARCHAR(80)"),
        ],
        "users": [
            ("phone", "VARCHAR(24)"),
            ("email_verified", f"BOOLEAN DEFAULT {bool_true}"),
            ("phone_verified", f"BOOLEAN DEFAULT {bool_false}"),
            ("profile_photo_url", "TEXT"),
            ("diet_is_strict", f"BOOLEAN DEFAULT {bool_false}"),
            ("pending_email", "VARCHAR(255)"),
            ("pending_phone", "VARCHAR(24)"),
        ],
        "orders": [
            ("discount_amount", f"{float_type} DEFAULT 0.0"),
            ("refund_amount", f"{float_type} DEFAULT 0.0"),
            ("payment_status", "VARCHAR(32) DEFAULT 'COMPLETED'"),
        ],
    }

    insp = inspect(engine)
    existing_tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for table, cols_to_add in upgrades.items():
            if table not in existing_tables:
                continue
            existing_cols = {c["name"] for c in insp.get_columns(table)}
            for col_name, col_def in cols_to_add:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}"))


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    """Context manager for scripts, MCP tools, and AI agent operations."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
