"""Utilidades de resiliencia de red: reintentos con backoff exponencial y dead-letter."""

from collections.abc import Callable
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any, TypeVar
from uuid import uuid4

import httpx

from config.logging_config import mask_sensitive_text
from config.settings import FAILED_DIR, get_network_backoff_seconds, get_network_max_retries

T = TypeVar("T")


def retry_with_backoff(
    operation: Callable[[], T],
    max_retries: int | None = None,
    base_delay_seconds: float | None = None,
    backoff_factor: float = 2.0,
    retry_exceptions: tuple[type[BaseException], ...] = (httpx.HTTPError,),
    sleep_fn: Callable[[float], None] = time.sleep,
) -> T:
    """Ejecuta una operación de red con reintentos y backoff exponencial."""
    retries = get_network_max_retries() if max_retries is None else max(0, max_retries)
    base_delay = (
        get_network_backoff_seconds() if base_delay_seconds is None else max(0.0, base_delay_seconds)
    )

    attempt = 0
    while True:
        try:
            return operation()
        except retry_exceptions:
            if attempt >= retries:
                raise
            delay = base_delay * (backoff_factor ** attempt)
            if delay > 0:
                sleep_fn(delay)
            attempt += 1


def save_dead_letter(
    source: str,
    payload: dict[str, Any],
    error: Exception | str,
    error_category: str = "TECHNICAL_ERROR",
    failed_dir: Path = FAILED_DIR,
    execution_id: int | str | None = None,
) -> Path:
    """Aísla en data/failed/ un evento o carga que falló definitivamente tras reintentos."""
    failed_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%d_%H%M%S")
    safe_source = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in source)
    filename = f"{stamp}_{safe_source}_{uuid4().hex[:6]}.json"

    record = {
        "timestamp": now.isoformat(),
        "execution_id": execution_id,
        "source": source,
        "error_category": error_category,
        "error_type": type(error).__name__ if isinstance(error, Exception) else "Error",
        "error_message": mask_sensitive_text(str(error)),
        "payload": payload,
    }

    tmp_path = failed_dir / f"{filename}.tmp"
    final_path = failed_dir / filename
    tmp_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(final_path)
    return final_path
