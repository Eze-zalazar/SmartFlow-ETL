"""Conector de entrada desde API REST pública para SmartFlow ETL."""

from collections.abc import Callable
from datetime import date
from typing import Any

import httpx
import pandas as pd

from automation.tasks.extract import ExtractionResult
from automation.tasks.network import retry_with_backoff

_SMARTFLOW_COLUMNS: tuple[str, ...] = (
    "codigo_operacion",
    "fecha",
    "sucursal",
    "cliente",
    "producto",
    "cantidad",
    "precio_unitario",
)


class InvalidApiResponseError(ValueError):
    """Se lanza cuando la respuesta de la API REST no tiene un formato JSON tabular válido."""


def map_smartflow_record(item: dict[str, Any]) -> dict[str, str]:
    """Convierte un objeto JSON con claves SmartFlow a valores de texto."""
    normalized = {str(k).strip().lower(): v for k, v in item.items()}
    return {
        col: "" if normalized.get(col) is None else str(normalized.get(col))
        for col in _SMARTFLOW_COLUMNS
    }


def map_public_product_to_sale(
    item: dict[str, Any],
    sucursal: str = "API_PUBLICA",
    fecha_venta: date | None = None,
) -> dict[str, str]:
    """Adapta un producto de API pública (ej. DummyJSON/FakeStore) al esquema SmartFlow."""
    target_date = (fecha_venta or date.today()).isoformat()
    product_id = item.get("id", "")
    title = item.get("title", "")
    price = item.get("price", "")
    brand = item.get("brand") or item.get("category") or "General"
    return {
        "codigo_operacion": f"API-{product_id}" if product_id != "" else "",
        "fecha": target_date,
        "sucursal": sucursal,
        "cliente": str(brand),
        "producto": str(title),
        "cantidad": "1",
        "precio_unitario": "" if price is None else str(price),
    }


def _extract_records_list(payload: Any, records_key: str | None = None) -> list[dict[str, Any]]:
    """Extrae la lista de objetos JSON desde una respuesta tipo lista o diccionario."""
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        if records_key is not None:
            if records_key not in payload or not isinstance(payload[records_key], list):
                raise InvalidApiResponseError(
                    f"La clave '{records_key}' no existe o no es una lista en la respuesta JSON."
                )
            items = payload[records_key]
        else:
            items = None
            for candidate in ("items", "data", "results", "products", "records"):
                if isinstance(payload.get(candidate), list):
                    items = payload[candidate]
                    break
            if items is None:
                raise InvalidApiResponseError(
                    "La respuesta JSON es un objeto sin lista de registros reconocible."
                )
    else:
        raise InvalidApiResponseError("La respuesta JSON debe ser una lista u objeto con registros.")

    if not all(isinstance(row, dict) for row in items):
        raise InvalidApiResponseError("Todos los elementos de la lista JSON deben ser objetos.")

    return items


def fetch_rest_records(
    api_url: str,
    source_name: str = "api_rest",
    timeout_seconds: float = 10.0,
    client: httpx.Client | None = None,
    mapper: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    records_key: str | None = None,
    max_retries: int | None = None,
    base_delay_seconds: float | None = None,
    sleep_fn: Callable[[float], None] | None = None,
) -> ExtractionResult:
    """Consulta una API REST, convierte los registros al esquema SmartFlow y retorna ExtractionResult."""
    target_url = api_url.strip()
    if not target_url:
        raise ValueError("La URL de la API REST no puede estar vacía.")

    def _get_json() -> Any:
        if client is not None:
            response = client.get(target_url, timeout=timeout_seconds)
            response.raise_for_status()
            return response.json()

        with httpx.Client(timeout=timeout_seconds) as http_client:
            response = http_client.get(target_url)
            response.raise_for_status()
            return response.json()

    retry_kwargs: dict[str, Any] = {
        "max_retries": max_retries,
        "base_delay_seconds": base_delay_seconds,
    }
    if sleep_fn is not None:
        retry_kwargs["sleep_fn"] = sleep_fn

    try:
        payload = retry_with_backoff(_get_json, **retry_kwargs)
    except ValueError as exc:
        raise InvalidApiResponseError(f"La API devolvió un cuerpo no JSON válido: {exc}") from exc

    raw_items = _extract_records_list(payload, records_key=records_key)
    row_mapper = mapper or map_smartflow_record
    mapped_rows = [
        {k: ("" if v is None else str(v)) for k, v in row_mapper(item).items()}
        for item in raw_items
    ]

    if not mapped_rows:
        return ExtractionResult(data=pd.DataFrame(), processed_files=[source_name])

    df = pd.DataFrame(mapped_rows, dtype=str).fillna("")
    df.columns = [str(col).strip().lower() for col in df.columns]
    df["archivo_origen"] = source_name
    df["fila_origen"] = range(1, len(df) + 1)
    return ExtractionResult(data=df, processed_files=[source_name])
