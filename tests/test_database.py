"""Pruebas unitarias para el módulo de almacenamiento (Entregable 6)."""

from datetime import date

import pandas as pd
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from database.connection import init_db
from database.models import VentaConsolidada
from database.repository import (
    finish_execution,
    get_execution_history,
    save_processing_errors,
    save_valid_sales,
    start_execution,
)


def _memory_engine():
    engine = create_engine("sqlite:///:memory:", future=True)
    return init_db(engine)


def test_save_valid_sales_and_prevent_duplicates_on_rerun() -> None:
    engine = _memory_engine()
    exec_1 = start_execution(engine, archivos_procesados=1, registros_totales=2)

    df = pd.DataFrame(
        [
            {
                "codigo_operacion": "OP-01",
                "sucursal": "NORTE",
                "fecha": date(2026, 3, 15),
                "cliente": "Juan Perez",
                "producto": "Teclado",
                "cantidad": 2,
                "precio_unitario": 500.0,
                "total": 1000.0,
                "archivo_origen": "norte.csv",
            },
            {
                "codigo_operacion": "OP-02",
                "sucursal": "SUR",
                "fecha": date(2026, 3, 16),
                "cliente": "Consumidor Final",
                "producto": "Mouse",
                "cantidad": 1,
                "precio_unitario": 800.0,
                "total": 800.0,
                "archivo_origen": "sur.xlsx",
            },
        ]
    )

    first_load = save_valid_sales(engine, exec_1, df)
    assert first_load.inserted_count == 2
    assert first_load.skipped_duplicates == 0

    # Re-ejecución con los mismos registros + 1 nuevo
    exec_2 = start_execution(engine, archivos_procesados=1, registros_totales=3)
    df_rerun = pd.concat(
        [
            df,
            pd.DataFrame(
                [
                    {
                        "codigo_operacion": "OP-03",
                        "sucursal": "NORTE",
                        "fecha": date(2026, 3, 17),
                        "cliente": "Ana",
                        "producto": "Monitor",
                        "cantidad": 1,
                        "precio_unitario": 15000.0,
                        "total": 15000.0,
                        "archivo_origen": "norte.csv",
                    }
                ]
            ),
        ],
        ignore_index=True,
    )

    second_load = save_valid_sales(engine, exec_2, df_rerun)
    assert second_load.inserted_count == 1
    assert second_load.skipped_duplicates == 2

    with Session(engine) as session:
        total_rows = session.scalars(select(VentaConsolidada)).all()
        assert len(total_rows) == 3


def test_save_errors_and_execution_history() -> None:
    engine = _memory_engine()
    exec_id = start_execution(engine, archivos_procesados=1, registros_totales=2)

    saved_errors = save_processing_errors(
        engine,
        exec_id,
        [
            {
                "archivo_origen": "norte.csv",
                "fila_origen": 3,
                "motivo_error": "Cantidad inválida",
                "datos_originales": '{"codigo_operacion": "OP-99"}',
            }
        ],
    )
    assert saved_errors == 1

    finish_execution(
        engine,
        id_ejecucion=exec_id,
        estado="CON_ERRORES",
        archivos_procesados=1,
        registros_totales=2,
        registros_validos=1,
        registros_rechazados=1,
        mensaje="Proceso completado con registros rechazados.",
    )

    history = get_execution_history(engine)
    assert len(history) == 1
    assert history[0].estado == "CON_ERRORES"
    assert history[0].registros_rechazados == 1
    assert history[0].fecha_fin is not None
