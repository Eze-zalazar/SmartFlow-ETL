"""Tareas de generación de reportes Excel y resúmenes de ejecución."""

from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils.dataframe import dataframe_to_rows
from openpyxl.worksheet.worksheet import Worksheet
import pandas as pd

from automation.tasks.load import format_file_errors


def _style_worksheet(ws: Worksheet) -> None:
    """Aplica negrita a la fila de encabezado y ajusta el ancho de las columnas."""
    bold_font = Font(bold=True)
    for cell in ws[1]:
        cell.font = bold_font

    for column_cells in ws.columns:
        max_length = max(
            (len(str(cell.value)) if cell.value is not None else 0)
            for cell in column_cells
        )
        column_letter = column_cells[0].column_letter
        ws.column_dimensions[column_letter].width = min(max(max_length + 4, 12), 60)


def _write_dataframe_sheet(ws: Worksheet, df: pd.DataFrame) -> None:
    """Escribe un DataFrame en una hoja de OpenPyXL y aplica formato básico."""
    for row in dataframe_to_rows(df, index=False, header=True):
        ws.append(row)
    _style_worksheet(ws)


def generate_results_report(
    transformed_df: pd.DataFrame,
    summary: dict[str, Any],
    reports_dir: Path,
) -> Path:
    """Genera el Excel de resultados y resumen de ejecución en reports/."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    id_ejecucion = summary.get("id_ejecucion", 0)
    output_path = reports_dir / f"resultado_ejecucion_{id_ejecucion}_{timestamp}.xlsx"

    wb = Workbook()
    ws_sales = wb.active
    ws_sales.title = "Ventas_Consolidadas"
    _write_dataframe_sheet(ws_sales, transformed_df)

    ws_summary = wb.create_sheet(title="Resumen_Ejecucion")
    summary_rows = [
        {"metrica": key, "valor": value}
        for key, value in summary.items()
    ]
    summary_rows.append({"metrica": "fecha_reporte", "valor": datetime.now().isoformat(timespec="seconds")})
    _write_dataframe_sheet(ws_summary, pd.DataFrame(summary_rows))

    wb.save(output_path)
    return output_path


def generate_errors_report(
    rejected_records: list[dict[str, Any]],
    file_errors: list[dict[str, str]],
    id_ejecucion: int,
    errors_dir: Path,
) -> Path | None:
    """Genera un Excel con los registros y archivos rechazados si existieron errores."""
    all_errors = format_file_errors(file_errors) + rejected_records
    if not all_errors:
        return None

    errors_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = errors_dir / f"errores_ejecucion_{id_ejecucion}_{timestamp}.xlsx"

    wb = Workbook()
    ws = wb.active
    ws.title = "Errores_Procesamiento"
    _write_dataframe_sheet(ws, pd.DataFrame(all_errors))

    wb.save(output_path)
    return output_path
