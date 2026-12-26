"""Tareas de notificación saliente hacia n8n mediante Webhook HTTP."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from automation.tasks.network import retry_with_backoff
from config.settings import BASE_DIR, get_n8n_webhook_url


def _sanitize_report_path(path_value: Any) -> str | None:
    """Convierte rutas locales absolutas en rutas relativas al proyecto o nombre de archivo."""
    if not path_value:
        return None

    path = Path(str(path_value))
    if not path.is_absolute():
        return path.as_posix()

    try:
        return path.resolve().relative_to(BASE_DIR.resolve()).as_posix()
    except ValueError:
        return path.name


def build_notification_payload(summary: dict[str, Any]) -> dict[str, Any]:
    """Construye el payload JSON estandarizado con el resumen de ejecución."""
    return {
        "event": "smartflow.etl.completed",
        "id_ejecucion": summary.get("id_ejecucion"),
        "estado": summary.get("estado"),
        "archivos_procesados": summary.get("archivos_procesados", 0),
        "archivos_omitidos_hash": summary.get("archivos_omitidos_hash", 0),
        "registros_totales": summary.get("registros_totales", 0),
        "registros_validos": summary.get("registros_validos", 0),
        "registros_rechazados": summary.get("registros_rechazados", 0),
        "insertados": summary.get("insertados", 0),
        "duplicados_omitidos": summary.get("duplicados_omitidos", 0),
        "reporte_resultados": _sanitize_report_path(summary.get("reporte_resultados")),
        "reporte_errores": _sanitize_report_path(summary.get("reporte_errores")),
    }


def send_n8n_notification(
    summary: dict[str, Any],
    webhook_url: str | None = None,
    timeout_seconds: float = 10.0,
    client: httpx.Client | None = None,
    max_retries: int | None = None,
    base_delay_seconds: float | None = None,
    sleep_fn: Callable[[float], None] | None = None,
) -> bool:
    """Envía el resumen de ejecución al Webhook de n8n con reintentos y backoff.

    Devuelve True si se envió correctamente, o False si no hay URL configurada.
    """
    target_url = (webhook_url if webhook_url is not None else get_n8n_webhook_url()).strip()
    if not target_url:
        return False

    payload = build_notification_payload(summary)

    def _post() -> bool:
        if client is not None:
            response = client.post(target_url, json=payload, timeout=timeout_seconds)
            response.raise_for_status()
            return True

        with httpx.Client(timeout=timeout_seconds) as http_client:
            response = http_client.post(target_url, json=payload)
            response.raise_for_status()
        return True

    retry_kwargs: dict[str, Any] = {
        "max_retries": max_retries,
        "base_delay_seconds": base_delay_seconds,
    }
    if sleep_fn is not None:
        retry_kwargs["sleep_fn"] = sleep_fn

    return retry_with_backoff(_post, **retry_kwargs)
