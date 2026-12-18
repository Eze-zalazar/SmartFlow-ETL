"""Pruebas de integración del flujo Prefect SmartFlow ETL (Entregable 7)."""

from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from automation.flows.etl_flow import run_etl_flow
from database.connection import init_db
from database.models import ErrorProcesamiento, VentaConsolidada


def test_run_etl_flow_end_to_end(tmp_path: Path) -> None:
    input_dir = tmp_path / "input"
    processed_dir = tmp_path / "processed"
    reports_dir = tmp_path / "reports"
    errors_dir = tmp_path / "errors"
    input_dir.mkdir()

    # Archivo CSV con 1 fila válida y 1 fila inválida (cantidad 0)
    (input_dir / "norte.csv").write_text(
        "codigo_operacion,fecha,sucursal,cliente,producto,cantidad,precio_unitario\n"
        "OP-01,2026-03-15,Norte,Ana,Teclado,2,500\n"
        "OP-02,2026-03-15,Norte,Luis,Mouse,0,300\n",
        encoding="utf-8",
    )

    # Archivo Excel con 1 fila válida
    pd.DataFrame(
        [
            {
                "codigo_operacion": "OP-03",
                "fecha": "16/03/2026",
                "sucursal": "Sur",
                "cliente": "",
                "producto": "Monitor",
                "cantidad": "1",
                "precio_unitario": "10000",
            }
        ]
    ).to_excel(input_dir / "sur.xlsx", index=False, engine="openpyxl")

    engine = init_db(create_engine("sqlite:///:memory:", future=True))

    summary = run_etl_flow(
        input_dir=input_dir,
        processed_dir=processed_dir,
        reports_dir=reports_dir,
        errors_dir=errors_dir,
        engine=engine,
        archive_files=True,
        notify_webhook=False,
    )

    assert summary["estado"] == "CON_ERRORES"
    assert summary["archivos_procesados"] == 2
    assert summary["registros_totales"] == 3
    assert summary["registros_validos"] == 2
    assert summary["registros_rechazados"] == 1
    assert summary["insertados"] == 2
    assert summary["duplicados_omitidos"] == 0

    with Session(engine) as session:
        sales = session.scalars(select(VentaConsolidada)).all()
        errors = session.scalars(select(ErrorProcesamiento)).all()
        assert len(sales) == 2
        assert len(errors) == 1

    # Los archivos de entrada se movieron a processed/
    assert list(input_dir.iterdir()) == []
    assert len(list(processed_dir.iterdir())) == 2

    # Se generaron ambos reportes Excel
    assert Path(summary["reporte_resultados"]).exists()
    assert Path(summary["reporte_errores"]).exists()
