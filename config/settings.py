"""Configuración general de rutas y parámetros de SmartFlow ETL."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
INPUT_DIR = DATA_DIR / "input"
PROCESSED_DIR = DATA_DIR / "processed"
ERRORS_DIR = DATA_DIR / "errors"
REPORTS_DIR = BASE_DIR / "reports"

SUPPORTED_EXTENSIONS = {".csv", ".xlsx"}


def get_database_name() -> str:
    """Devuelve el nombre de la base de datos configurada en el entorno."""
    return os.getenv("SQL_SERVER_DATABASE", "SmartFlowETL").strip()


def get_n8n_webhook_url() -> str:
    """Devuelve la URL del webhook saliente de n8n (vacía si no está configurada)."""
    return os.getenv("N8N_WEBHOOK_URL", "").strip()


def get_database_url(database_override: str | None = None) -> URL:
    """Construye la URL de conexión SQLAlchemy para SQL Server sin exponer credenciales."""
    host = os.getenv("SQL_SERVER_HOST", "localhost").strip()
    port = int(os.getenv("SQL_SERVER_PORT", "1433").strip())
    user = os.getenv("SQL_SERVER_USER", "sa").strip()
    password = os.getenv("SQL_SERVER_PASSWORD", "")
    driver = os.getenv("SQL_SERVER_DRIVER", "ODBC Driver 18 for SQL Server").strip()
    database = database_override or get_database_name()

    if not password:
        raise ValueError("Falta definir SQL_SERVER_PASSWORD en las variables de entorno o en .env")

    return URL.create(
        "mssql+pyodbc",
        username=user,
        password=password,
        host=host,
        port=port,
        database=database,
        query={
            "driver": driver,
            "TrustServerCertificate": "yes",
        },
    )
