"""Gestión de la conexión y creación de la base de datos en SQL Server."""

import re

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL

from config.settings import get_database_name, get_database_url
from database.models import Base

_VALID_DB_NAME = re.compile(r"^[A-Za-z0-9_]+$")


def ensure_database_exists() -> None:
    """Crea la base de datos en SQL Server si todavía no existe."""
    db_name = get_database_name()
    if not _VALID_DB_NAME.match(db_name):
        raise ValueError(
            "El nombre de la base de datos solo puede contener letras, números y guion bajo."
        )

    master_engine = create_engine(
        get_database_url(database_override="master"),
        isolation_level="AUTOCOMMIT",
    )
    try:
        with master_engine.connect() as conn:
            exists = conn.execute(
                text("SELECT DB_ID(:db_name)"),
                {"db_name": db_name},
            ).scalar()
            if exists is None:
                conn.execute(text(f"CREATE DATABASE [{db_name}]"))
    finally:
        master_engine.dispose()


def get_engine(database_url: str | URL | None = None) -> Engine:
    """Crea y devuelve un Engine de SQLAlchemy."""
    url = database_url or get_database_url()
    return create_engine(url, future=True)


def init_db(engine: Engine | None = None) -> Engine:
    """Asegura que la base de datos y sus tablas existan."""
    if engine is None:
        ensure_database_exists()
        engine = get_engine()

    Base.metadata.create_all(bind=engine)
    return engine
