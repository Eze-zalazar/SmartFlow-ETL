"""Tareas de carga en base de datos y archivado de archivos procesados."""

from datetime import datetime
from pathlib import Path
import shutil
from typing import Any

import pandas as pd
from sqlalchemy import Engine

from automation.tasks.extract import ExtractionResult
from automation.tasks.validate import ValidationResult
from database.repository import (
    LoadSummary,
    finish_execution,
    register_processed_files,
    save_processing_errors,
    save_valid_sales,
    start_execution,
)


def format_file_errors(file_errors: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Convierte errores de lectura de archivo al formato de errores_procesamiento."""
    return [
        {
            "archivo_origen": err["archivo"],
            "fila_origen": 0,
            "motivo_error": f"Error de lectura de archivo: {err['error']}",
            "datos_originales": "{}",
        }
        for err in file_errors
    ]


def load_etl_results(
    engine: Engine,
    extraction: ExtractionResult,
    validation: ValidationResult,
    transformed_df: pd.DataFrame,
) -> dict[str, Any]:
    """Persiste ventas válidas, errores y métricas de ejecución en una corrida."""
    all_errors = format_file_errors(extraction.file_errors) + validation.rejected_records
    total_records = len(extraction.data)
    valid_count = len(transformed_df)
    rejected_count = len(all_errors)

    id_ejecucion = start_execution(
        engine,
        archivos_procesados=len(extraction.processed_files),
        registros_totales=total_records,
    )

    try:
        load_summary: LoadSummary = save_valid_sales(engine, id_ejecucion, transformed_df)
        save_processing_errors(engine, id_ejecucion, all_errors)
        register_processed_files(engine, id_ejecucion, extraction.file_hashes)

        estado = "CON_ERRORES" if rejected_count > 0 else "EXITOSO"
        mensaje = (
            f"Insertados: {load_summary.inserted_count}, "
            f"Duplicados omitidos: {load_summary.skipped_duplicates}, "
            f"Rechazados: {rejected_count}."
        )
        finish_execution(
            engine=engine,
            id_ejecucion=id_ejecucion,
            estado=estado,
            archivos_procesados=len(extraction.processed_files),
            registros_totales=total_records,
            registros_validos=valid_count,
            registros_rechazados=rejected_count,
            mensaje=mensaje,
        )
    except Exception as exc:
        finish_execution(
            engine=engine,
            id_ejecucion=id_ejecucion,
            estado="FALLIDO",
            archivos_procesados=len(extraction.processed_files),
            registros_totales=total_records,
            registros_validos=0,
            registros_rechazados=rejected_count,
            mensaje=f"Error técnico durante la carga: {exc}",
        )
        raise

    return {
        "id_ejecucion": id_ejecucion,
        "estado": estado,
        "archivos_procesados": len(extraction.processed_files),
        "archivos_omitidos_hash": len(extraction.skipped_files),
        "registros_totales": total_records,
        "registros_validos": valid_count,
        "registros_rechazados": rejected_count,
        "insertados": load_summary.inserted_count,
        "duplicados_omitidos": load_summary.skipped_duplicates,
    }


def _move_files_with_timestamp(
    file_names: list[str],
    source_dir: Path,
    target_dir: Path,
) -> list[str]:
    """Mueve archivos entre carpetas agregando marca de tiempo para evitar colisiones."""
    if not file_names:
        return []

    target_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    moved: list[str] = []

    for name in file_names:
        source = source_dir / name
        if not source.exists():
            continue
        target_name = f"{source.stem}_{timestamp}{source.suffix}"
        shutil.move(str(source), str(target_dir / target_name))
        moved.append(target_name)

    return moved


def archive_processed_files(
    file_names: list[str],
    input_dir: Path,
    processed_dir: Path,
) -> list[str]:
    """Mueve los archivos ya procesados desde input hacia processed con marca de tiempo."""
    return _move_files_with_timestamp(file_names, input_dir, processed_dir)


def isolate_corrupt_files(
    file_names: list[str],
    input_dir: Path,
    errors_dir: Path,
) -> list[str]:
    """Mueve archivos dañados desde input hacia errors para que no bloqueen futuras corridas."""
    return _move_files_with_timestamp(file_names, input_dir, errors_dir)
