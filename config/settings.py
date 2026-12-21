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
FAILED_DIR = DATA_DIR / "failed"
REPORTS_DIR = BASE_DIR / "reports"

SUPPORTED_EXTENSIONS = {".csv", ".xlsx"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def get_database_name() -> str:
    """Devuelve el nombre de la base de datos configurada en el entorno."""
    return os.getenv("SQL_SERVER_DATABASE", "SmartFlowETL").strip()


def get_n8n_webhook_url() -> str:
    """Devuelve la URL del webhook saliente de n8n (vacía si no está configurada)."""
    return os.getenv("N8N_WEBHOOK_URL", "").strip()


def get_api_token() -> str:
    """Devuelve el token de autenticación para el Gateway HTTP."""
    return os.getenv("SMARTFLOW_API_TOKEN", "").strip()


def is_api_docs_enabled() -> bool:
    """Indica si Swagger y OpenAPI deben publicarse.

    Por defecto están activos en desarrollo local. En Render (`RENDER=true`)
    se ocultan para no documentar la superficie de ataque. Se puede forzar
    con SMARTFLOW_ENABLE_DOCS=true|false.
    """
    raw = os.getenv("SMARTFLOW_ENABLE_DOCS", "").strip().lower()
    if raw in {"1", "true", "yes"}:
        return True
    if raw in {"0", "false", "no"}:
        return False
    return os.getenv("RENDER", "").strip().lower() != "true"


def get_prefect_api_url() -> str:
    """Devuelve la URL base de la API REST de Prefect Server."""
    return os.getenv("SMARTFLOW_PREFECT_API_URL", "http://127.0.0.1:4200/api").strip().rstrip("/")


def get_prefect_deployment_name() -> str:
    """Devuelve el nombre completo del deployment (flow_name/deployment_name)."""
    return os.getenv(
        "PREFECT_DEPLOYMENT_NAME",
        "smartflow-etl-flow/smartflow-etl-programado",
    ).strip()


def get_network_max_retries() -> int:
    """Devuelve la cantidad máxima de reintentos para tareas de red."""
    raw = os.getenv("SMARTFLOW_NETWORK_MAX_RETRIES", "3").strip()
    return max(0, int(raw))


def get_network_backoff_seconds() -> float:
    """Devuelve el delay base (en segundos) para backoff exponencial de red."""
    raw = os.getenv("SMARTFLOW_NETWORK_BACKOFF_SECONDS", "1.0").strip()
    return max(0.0, float(raw))


def get_google_service_account_json() -> str:
    """Devuelve el JSON de credenciales de Service Account para Google Sheets desde el entorno."""
    return os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()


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
