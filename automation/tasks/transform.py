"""Tareas de limpieza, normalización y consolidación de datos para SmartFlow ETL."""

from typing import Any

import pandas as pd

from automation.tasks.validate import (
    parse_date,
    parse_positive_float,
    parse_positive_int,
)

FINAL_COLUMNS: list[str] = [
    "codigo_operacion",
    "sucursal",
    "fecha",
    "cliente",
    "producto",
    "cantidad",
    "precio_unitario",
    "total",
    "archivo_origen",
]


def _clean_text(value: Any) -> str:
    """Elimina espacios sobrantes al inicio, al final y entre palabras."""
    if value is None or pd.isna(value):
        return ""
    return " ".join(str(value).split())


def _transform_row(row: dict[str, Any]) -> dict[str, Any]:
    """Normaliza una fila validada y calcula su importe total."""
    cantidad = parse_positive_int(str(row["cantidad"]))
    precio_unitario = parse_positive_float(str(row["precio_unitario"]))
    fecha = parse_date(str(row["fecha"]))

    if cantidad is None or precio_unitario is None or fecha is None:
        raise ValueError("La fila contiene valores no válidos; debe validarse antes de transformar.")

    precio_redondeado = round(precio_unitario, 2)
    cliente_limpio = _clean_text(row.get("cliente"))

    return {
        "codigo_operacion": _clean_text(row["codigo_operacion"]).upper(),
        "sucursal": _clean_text(row["sucursal"]).upper(),
        "fecha": fecha,
        "cliente": cliente_limpio.title() if cliente_limpio else "Consumidor Final",
        "producto": _clean_text(row["producto"]).title(),
        "cantidad": cantidad,
        "precio_unitario": precio_redondeado,
        "total": round(cantidad * precio_redondeado, 2),
        "archivo_origen": _clean_text(row.get("archivo_origen")),
    }


def transform_records(df: pd.DataFrame) -> pd.DataFrame:
    """Limpia, normaliza y consolida los registros validados."""
    if df.empty:
        return pd.DataFrame(columns=FINAL_COLUMNS)

    transformed_rows = [_transform_row(row) for row in df.to_dict(orient="records")]
    consolidated = pd.DataFrame(transformed_rows, columns=FINAL_COLUMNS)
    return consolidated.sort_values(
        by=["fecha", "sucursal", "codigo_operacion"],
        ignore_index=True,
    )
