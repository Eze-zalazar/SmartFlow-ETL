"""Pruebas unitarias para el módulo de validación (Entregable 4)."""

import pandas as pd
import pytest

from automation.tasks.validate import validate_records


def _make_df(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def test_validate_valid_records() -> None:
    df = _make_df(
        [
            {
                "codigo_operacion": "001",
                "fecha": "2026-03-15",
                "sucursal": "Norte",
                "cliente": "Ana",
                "producto": "Teclado",
                "cantidad": "2",
                "precio_unitario": "1500.50",
                "archivo_origen": "norte.csv",
                "fila_origen": 2,
            },
            {
                "codigo_operacion": "002",
                "fecha": "16/03/2026",
                "sucursal": "Sur",
                "cliente": "",
                "producto": "Mouse",
                "cantidad": "1",
                "precio_unitario": "900,25",
                "archivo_origen": "sur.xlsx",
                "fila_origen": 2,
            },
        ]
    )

    result = validate_records(df)

    assert len(result.valid_data) == 2
    assert result.rejected_records == []


def test_validate_empty_required_fields() -> None:
    df = _make_df(
        [
            {
                "codigo_operacion": "",
                "fecha": "2026-03-15",
                "sucursal": "Norte",
                "producto": "   ",
                "cantidad": "2",
                "precio_unitario": "100",
                "archivo_origen": "norte.csv",
                "fila_origen": 2,
            }
        ]
    )

    result = validate_records(df)

    assert result.valid_data.empty
    assert len(result.rejected_records) == 1
    assert "codigo_operacion, producto" in result.rejected_records[0]["motivo_error"]
    assert result.rejected_records[0]["fila_origen"] == 2


def test_validate_invalid_types_and_formats() -> None:
    df = _make_df(
        [
            {
                "codigo_operacion": "003",
                "fecha": "fecha-mala",
                "sucursal": "Centro",
                "producto": "Monitor",
                "cantidad": "0",
                "precio_unitario": "-50",
                "archivo_origen": "centro.csv",
                "fila_origen": 4,
            }
        ]
    )

    result = validate_records(df)

    assert result.valid_data.empty
    assert len(result.rejected_records) == 1
    motivo = result.rejected_records[0]["motivo_error"]
    assert "Formato de fecha inválido" in motivo
    assert "Cantidad inválida" in motivo
    assert "Precio unitario inválido" in motivo


def test_validate_duplicates_in_batch() -> None:
    df = _make_df(
        [
            {
                "codigo_operacion": "001",
                "fecha": "2026-03-15",
                "sucursal": "Norte",
                "producto": "Teclado",
                "cantidad": "1",
                "precio_unitario": "100",
                "archivo_origen": "a.csv",
                "fila_origen": 2,
            },
            {
                "codigo_operacion": " 001 ",
                "fecha": "2026-03-15",
                "sucursal": "norte",
                "producto": "Teclado",
                "cantidad": "1",
                "precio_unitario": "100",
                "archivo_origen": "b.csv",
                "fila_origen": 3,
            },
            {
                "codigo_operacion": "001",
                "fecha": "2026-03-15",
                "sucursal": "Sur",
                "producto": "Teclado",
                "cantidad": "1",
                "precio_unitario": "100",
                "archivo_origen": "c.csv",
                "fila_origen": 2,
            },
        ]
    )

    result = validate_records(df)

    assert len(result.valid_data) == 2
    assert len(result.rejected_records) == 1
    assert "duplicado" in result.rejected_records[0]["motivo_error"].lower()
    assert result.rejected_records[0]["archivo_origen"] == "b.csv"


def test_validate_missing_required_column_raises() -> None:
    df = _make_df([{"codigo_operacion": "001", "sucursal": "Norte"}])

    with pytest.raises(ValueError, match="Faltan columnas obligatorias"):
        validate_records(df)


def test_validate_empty_dataframe() -> None:
    result = validate_records(pd.DataFrame())

    assert result.valid_data.empty
    assert result.rejected_records == []
