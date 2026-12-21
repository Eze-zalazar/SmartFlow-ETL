"""Conector de entrada desde Google Sheets usando gspread y credenciales por entorno."""

from collections.abc import Callable
import json
from typing import Any

import gspread
import pandas as pd

from automation.tasks.extract import ExtractionResult
from automation.tasks.network import retry_with_backoff
from config.settings import get_google_service_account_json


class GoogleSheetsConfigError(ValueError):
    """Se lanza cuando falta o es inválida la configuración de credenciales de Google Sheets."""


def build_gspread_client_from_env() -> gspread.Client:
    """Construye un cliente gspread usando el JSON de Service Account en GOOGLE_SERVICE_ACCOUNT_JSON."""
    raw_json = get_google_service_account_json()
    if not raw_json:
        raise GoogleSheetsConfigError(
            "Falta definir GOOGLE_SERVICE_ACCOUNT_JSON en las variables de entorno."
        )
    try:
        creds_info = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise GoogleSheetsConfigError(
            "GOOGLE_SERVICE_ACCOUNT_JSON no contiene un JSON válido."
        ) from exc

    if not isinstance(creds_info, dict):
        raise GoogleSheetsConfigError("GOOGLE_SERVICE_ACCOUNT_JSON debe ser un objeto JSON.")

    return gspread.service_account_from_dict(creds_info)


def fetch_gsheets_records(
    spreadsheet_id: str,
    worksheet_name: str | None = None,
    source_name: str = "google_sheets",
    client: Any | None = None,
    max_retries: int | None = None,
    base_delay_seconds: float | None = None,
    sleep_fn: Callable[[float], None] | None = None,
) -> ExtractionResult:
    """Lee una hoja de cálculo de Google Sheets y devuelve un ExtractionResult estándar."""
    sheet_id = spreadsheet_id.strip()
    if not sheet_id:
        raise ValueError("El spreadsheet_id de Google Sheets no puede estar vacío.")

    gs_client = client if client is not None else build_gspread_client_from_env()

    def _read_rows() -> list[list[str]]:
        spreadsheet = gs_client.open_by_key(sheet_id)
        worksheet = (
            spreadsheet.worksheet(worksheet_name) if worksheet_name else spreadsheet.sheet1
        )
        return worksheet.get_all_values()

    retry_kwargs: dict[str, Any] = {
        "max_retries": max_retries,
        "base_delay_seconds": base_delay_seconds,
        "retry_exceptions": (gspread.exceptions.APIError, OSError),
    }
    if sleep_fn is not None:
        retry_kwargs["sleep_fn"] = sleep_fn

    rows = retry_with_backoff(_read_rows, **retry_kwargs)
    if len(rows) <= 1:
        return ExtractionResult(data=pd.DataFrame(), processed_files=[source_name])

    headers = [str(col).strip().lower() for col in rows[0]]
    body = []
    for raw_row in rows[1:]:
        padded = list(raw_row[: len(headers)]) + [""] * max(0, len(headers) - len(raw_row))
        body.append(["" if val is None else str(val) for val in padded])

    df = pd.DataFrame(body, columns=headers, dtype=str).fillna("")
    df["archivo_origen"] = source_name
    df["fila_origen"] = range(2, len(df) + 2)
    return ExtractionResult(data=df, processed_files=[source_name])
