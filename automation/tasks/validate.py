"""Tareas de validación de registros para SmartFlow ETL."""

from dataclasses import dataclass, field
from datetime import date, datetime
import json
from typing import Any

import pandas as pd

REQUIRED_COLUMNS: tuple[str, ...] = (
    "codigo_operacion",
    "fecha",
    "sucursal",
    "producto",
    "cantidad",
    "precio_unitario",
)

_DATE_FORMATS: tuple[str, ...] = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d")


@dataclass
class ValidationResult:
    """Resultado de validar un lote de registros extraídos."""

    valid_data: pd.DataFrame = field(default_factory=pd.DataFrame)
    rejected_records: list[dict[str, Any]] = field(default_factory=list)


def _is_empty(value: Any) -> bool:
    """Indica si un valor es nulo o cadena vacía tras quitar espacios."""
    if value is None or pd.isna(value):
        return True
    return str(value).strip() == ""


def _parse_date(value: str) -> date | None:
    """Intenta convertir un texto a fecha usando formatos soportados."""
    text = value.strip()
    # Si Excel/Pandas incluyó hora cero (ej. '2026-03-15 00:00:00'), tomamos la parte de fecha.
    if " " in text:
        text = text.split(" ", 1)[0]

    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _parse_positive_int(value: str) -> int | None:
    """Convierte un texto a entero positivo (> 0) o devuelve None si es inválido."""
    text = value.strip()
    try:
        number = int(text)
    except ValueError:
        return None
    return number if number > 0 else None


def _parse_positive_float(value: str) -> float | None:
    """Convierte un texto a decimal positivo (> 0) o devuelve None si es inválido."""
    text = value.strip()
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    try:
        number = float(text)
    except ValueError:
        return None
    return number if number > 0 else None


def _validate_row(row: dict[str, Any]) -> list[str]:
    """Evalúa las reglas de negocio de una fila y devuelve la lista de errores."""
    errors: list[str] = []

    missing = [col for col in REQUIRED_COLUMNS if _is_empty(row.get(col))]
    if missing:
        errors.append(f"Campos obligatorios vacíos: {', '.join(missing)}")

    if not _is_empty(row.get("fecha")) and _parse_date(str(row["fecha"])) is None:
        errors.append("Formato de fecha inválido (esperado YYYY-MM-DD o DD/MM/YYYY)")

    if not _is_empty(row.get("cantidad")) and _parse_positive_int(str(row["cantidad"])) is None:
        errors.append("Cantidad inválida (debe ser un entero mayor a 0)")

    if (
        not _is_empty(row.get("precio_unitario"))
        and _parse_positive_float(str(row["precio_unitario"])) is None
    ):
        errors.append("Precio unitario inválido (debe ser un número mayor a 0)")

    return errors


def _build_rejected_record(row: dict[str, Any], motivo: str) -> dict[str, Any]:
    """Construye el diccionario estandarizado de un registro rechazado."""
    raw_data = {
        key: value
        for key, value in row.items()
        if key not in {"archivo_origen", "fila_origen"}
    }
    return {
        "archivo_origen": str(row.get("archivo_origen", "")),
        "fila_origen": int(row.get("fila_origen", 0) or 0),
        "motivo_error": motivo,
        "datos_originales": json.dumps(raw_data, ensure_ascii=False),
    }


def validate_records(df: pd.DataFrame) -> ValidationResult:
    """Valida campos obligatorios, tipos y duplicados en el DataFrame extraído."""
    if df.empty:
        return ValidationResult()

    missing_columns = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing_columns:
        raise ValueError(
            f"Faltan columnas obligatorias en los datos de entrada: {', '.join(missing_columns)}"
        )

    result = ValidationResult()
    valid_rows: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    for row in df.to_dict(orient="records"):
        errors = _validate_row(row)
        if errors:
            result.rejected_records.append(_build_rejected_record(row, "; ".join(errors)))
            continue

        dedup_key = (
            str(row["codigo_operacion"]).strip().upper(),
            str(row["sucursal"]).strip().upper(),
        )
        if dedup_key in seen_keys:
            result.rejected_records.append(
                _build_rejected_record(
                    row,
                    "Registro duplicado en el lote (codigo_operacion + sucursal)",
                )
            )
            continue

        seen_keys.add(dedup_key)
        valid_rows.append(row)

    if valid_rows:
        result.valid_data = pd.DataFrame(valid_rows)

    return result
