"""Configuración centralizada de logging estructurado (JSON) sin exposición de credenciales."""

from contextvars import ContextVar, Token
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re

from config.settings import BASE_DIR

LOGS_DIR = BASE_DIR / "logs"

_SENSITIVE_PATTERN = re.compile(
    r"(PWD|PASSWORD|SQL_SERVER_PASSWORD|X-API-KEY|SMARTFLOW_API_TOKEN|TOKEN)\s*[=:]\s*[^;\s,]+",
    re.IGNORECASE,
)

_EXECUTION_ID_CTX: ContextVar[str] = ContextVar("smartflow_execution_id", default="-")


def mask_sensitive_text(text: str) -> str:
    """Enmascara credenciales o tokens sensibles dentro de una cadena de texto."""
    return _SENSITIVE_PATTERN.sub(r"\1=***", text)


def set_execution_id(execution_id: int | str) -> Token[str]:
    """Asocia un ID de ejecución al contexto actual de logging."""
    return _EXECUTION_ID_CTX.set(str(execution_id))


def get_execution_id() -> str:
    """Obtiene el ID de ejecución del contexto actual de logging."""
    return _EXECUTION_ID_CTX.get()


def reset_execution_id(token: Token[str]) -> None:
    """Restaura el ID de ejecución previo en el contexto de logging."""
    _EXECUTION_ID_CTX.reset(token)


class SensitiveDataFilter(logging.Filter):
    """Oculta contraseñas o secretos si aparecen en mensajes de log."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_sensitive_text(record.msg)
        return True


class JsonFormatter(logging.Formatter):
    """Formatea cada registro de log como una línea JSON estructurada."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "execution_id": str(getattr(record, "execution_id", get_execution_id())),
            "error_category": getattr(record, "error_category", None),
            "message": mask_sensitive_text(record.getMessage()),
        }
        return json.dumps(payload, ensure_ascii=False)


def setup_logging(log_dir: Path = LOGS_DIR, level: int = logging.INFO) -> logging.Logger:
    """Configura el logger de SmartFlow ETL hacia consola y archivo en formato JSON."""
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("smartflow")
    logger.setLevel(level)

    if logger.handlers:
        return logger

    formatter = JsonFormatter()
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
