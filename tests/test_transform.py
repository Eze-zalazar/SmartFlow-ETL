"""Pruebas unitarias para el módulo de transformación (Entregable 5)."""

from datetime import date

import pandas as pd

from automation.tasks.transform import FINAL_COLUMNS, transform_records


def test_transform_cleans_normalizes_and_computes_total() -> None:
    df = pd.DataFrame(
        [
            {
                "codigo_operacion": "  op-02 ",
                "fecha": "16/03/2026",
                "sucursal": " sucursal   sur ",
                "cliente": "",
                "producto": "  mouse   inalambrico ",
                "cantidad": "3",
                "precio_unitario": "1200,50",
                "archivo_origen": "sur.xlsx",
                "fila_origen": 2,
            },
            {
                "codigo_operacion": "op-01",
                "fecha": "2026-03-15",
                "sucursal": "norte",
                "cliente": "  juan   perez ",
                "producto": "teclado mecanico",
                "cantidad": "2",
                "precio_unitario": "500.25",
                "archivo_origen": "norte.csv",
                "fila_origen": 2,
            },
        ]
    )

    result = transform_records(df)

    assert list(result.columns) == FINAL_COLUMNS
    # Debe quedar ordenado por fecha ascendente (2026-03-15 primero)
    assert result["codigo_operacion"].tolist() == ["OP-01", "OP-02"]
    assert result["sucursal"].tolist() == ["NORTE", "SUCURSAL SUR"]
    assert result["fecha"].tolist() == [date(2026, 3, 15), date(2026, 3, 16)]
    assert result["cliente"].tolist() == ["Juan Perez", "Consumidor Final"]
    assert result["producto"].tolist() == ["Teclado Mecanico", "Mouse Inalambrico"]
    assert result["cantidad"].tolist() == [2, 3]
    assert result["precio_unitario"].tolist() == [500.25, 1200.50]
    assert result["total"].tolist() == [1000.50, 3601.50]


def test_transform_empty_dataframe_returns_expected_columns() -> None:
    result = transform_records(pd.DataFrame())

    assert result.empty
    assert list(result.columns) == FINAL_COLUMNS
