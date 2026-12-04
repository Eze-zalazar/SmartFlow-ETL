"""Configuración centralizada de logging sin exposición de credenciales."""

import logging
from pathlib import Path
import re

from config.settings import BASE_DIR

LOGS_DIR = BASE_DIR / "logs"

_SENSITIVE_PATTERN = re.compile(
    r"(PWD|PASSWORD|SQL_SERVER_PASSWORD)\s*=\s*[^;\s]+",
    re.IGNORECASE,
)


class SensitiveDataFilter(logging.Filter):
    """Oculta contraseñas o secretos si aparecen en mensajes de log."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _SENSITIVE_PATTERN.sub(r"\1=***", record.msg)
        return True


def setup_logging(log_dir: Path = LOGS_DIR, level: int = logging.INFO) -> logging.Logger:
    """Configura el logger de SmartFlow ETL hacia consola y archivo."""
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("smartflow")
    logger.setLevel(level)

    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    sensitive_filter = SensitiveDataFilter()

    file_handler = logging.FileHandler(log_dir / "smartflow.log", encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler.addFilter(sensitive_filter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.addFilter(sensitive_filter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger
