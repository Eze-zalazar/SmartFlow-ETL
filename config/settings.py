"""Configuración general de rutas y parámetros de SmartFlow ETL."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = BASE_DIR / "data"
INPUT_DIR = DATA_DIR / "input"
PROCESSED_DIR = DATA_DIR / "processed"
ERRORS_DIR = DATA_DIR / "errors"
REPORTS_DIR = BASE_DIR / "reports"

SUPPORTED_EXTENSIONS = {".csv", ".xlsx"}
