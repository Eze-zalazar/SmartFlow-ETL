"""Pruebas unitarias para el módulo de reportes Excel (Entregable 8)."""

from datetime import date
from pathlib import Path

from openpyxl import load_workbook
import pandas as pd

from automation.tasks.report import generate_errors_report, generate_results_report


def test_generate_results_report_creates_sheets(tmp_path: Path) -> None:
    df = pd.DataFrame(
        [
            {
                "codigo_operacion": "OP-01",
                "sucursal": "NORTE",
                "fecha": date(2026, 3, 15),
                "cliente": "Ana",
                "producto": "Teclado",
                "cantidad": 2,
                "precio_unitario": 500.0,
                "total": 1000.0,
                "archivo_origen": "norte.csv",
            }
        ]
    )
    summary = {
        "id_ejecucion": 7,
        "estado": "EXITOSO",
        "archivos_procesados": 1,
        "registros_totales": 1,
        "registros_validos": 1,
        "registros_rechazados": 0,
        "insertados": 1,
        "duplicados_omitidos": 0,
    }

    report_path = generate_results_report(df, summary, tmp_path)

    assert report_path.exists()
    wb = load_workbook(report_path)
    assert wb.sheetnames == ["Ventas_Consolidadas", "Resumen_Ejecucion"]
    assert wb["Ventas_Consolidadas"]["A2"].value == "OP-01"
    assert wb["Resumen_Ejecucion"]["A2"].value == "id_ejecucion"
    assert wb["Resumen_Ejecucion"]["B2"].value == 7


def test_generate_errors_report_none_when_no_errors(tmp_path: Path) -> None:
    result = generate_errors_report(
        rejected_records=[],
        file_errors=[],
        id_ejecucion=1,
        errors_dir=tmp_path,
    )
    assert result is None


def test_generate_errors_report_writes_rejected_and_file_errors(tmp_path: Path) -> None:
    result = generate_errors_report(
        rejected_records=[
            {
                "archivo_origen": "norte.csv",
                "fila_origen": 3,
                "motivo_error": "Cantidad inválida",
                "datos_originales": '{"codigo_operacion": "OP-02"}',
            }
        ],
        file_errors=[{"archivo": "corrupto.xlsx", "error": "Archivo dañado"}],
        id_ejecucion=2,
        errors_dir=tmp_path,
    )

    assert result is not None
    assert result.exists()
    wb = load_workbook(result)
    assert wb.sheetnames == ["Errores_Procesamiento"]
    assert wb["Errores_Procesamiento"].max_row == 3
