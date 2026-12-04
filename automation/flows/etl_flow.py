"""Flow principal de Prefect que coordina todo el proceso SmartFlow ETL."""

from pathlib import Path
from typing import Any

import pandas as pd
from prefect import flow, get_run_logger, task
from prefect.cache_policies import NO_CACHE
from sqlalchemy import Engine

from automation.tasks.extract import ExtractionResult, extract_files
from automation.tasks.load import archive_processed_files, load_etl_results
from automation.tasks.report import generate_errors_report, generate_results_report
from automation.tasks.transform import transform_records
from automation.tasks.validate import ValidationResult, validate_records
from config.logging_config import setup_logging
from config.settings import ERRORS_DIR, INPUT_DIR, PROCESSED_DIR, REPORTS_DIR
from database.connection import init_db


@task(name="extraer-archivos", retries=2, retry_delay_seconds=5)
def extract_task(input_dir: Path) -> ExtractionResult:
    """Task de Prefect para extraer archivos CSV y Excel."""
    return extract_files(input_dir)


@task(name="validar-registros")
def validate_task(df: pd.DataFrame) -> ValidationResult:
    """Task de Prefect para validar reglas de negocio y duplicados en el lote."""
    return validate_records(df)


@task(name="transformar-registros")
def transform_task(df: pd.DataFrame) -> pd.DataFrame:
    """Task de Prefect para limpiar, normalizar y consolidar registros válidos."""
    return transform_records(df)


@task(name="cargar-sql-server", retries=2, retry_delay_seconds=5, cache_policy=NO_CACHE)
def load_task(
    engine: Engine,
    extraction: ExtractionResult,
    validation: ValidationResult,
    transformed_df: pd.DataFrame,
) -> dict[str, Any]:
    """Task de Prefect para persistir resultados en SQL Server."""
    return load_etl_results(engine, extraction, validation, transformed_df)


@task(name="generar-reportes")
def report_task(
    transformed_df: pd.DataFrame,
    summary: dict[str, Any],
    extraction: ExtractionResult,
    validation: ValidationResult,
    reports_dir: Path,
    errors_dir: Path,
) -> dict[str, str | None]:
    """Task de Prefect para generar reportes Excel de resultados y errores."""
    results_path = generate_results_report(transformed_df, summary, reports_dir)
    errors_path = generate_errors_report(
        rejected_records=validation.rejected_records,
        file_errors=extraction.file_errors,
        id_ejecucion=summary["id_ejecucion"],
        errors_dir=errors_dir,
    )
    return {
        "reporte_resultados": str(results_path),
        "reporte_errores": str(errors_path) if errors_path else None,
    }


@flow(name="smartflow-etl-flow", log_prints=True)
def run_etl_flow(
    input_dir: Path = INPUT_DIR,
    processed_dir: Path = PROCESSED_DIR,
    reports_dir: Path = REPORTS_DIR,
    errors_dir: Path = ERRORS_DIR,
    engine: Engine | None = None,
    archive_files: bool = True,
) -> dict[str, Any]:
    """Ejecuta el pipeline completo: Extracción -> Validación -> Transformación -> Carga -> Reportes."""
    logger = get_run_logger()
    file_logger = setup_logging()
    msg_start = f"Iniciando SmartFlow ETL sobre la carpeta: {input_dir}"
    logger.info(msg_start)
    file_logger.info(msg_start)

    try:
        active_engine = init_db(engine)

        extraction = extract_task(input_dir)
        msg_extract = (
            f"Archivos leídos: {len(extraction.processed_files)} | "
            f"Errores de archivo: {len(extraction.file_errors)} | "
            f"Filas totales: {len(extraction.data)}"
        )
        logger.info(msg_extract)
        file_logger.info(msg_extract)

        validation = validate_task(extraction.data)
        transformed_df = transform_task(validation.valid_data)
        summary = load_task(active_engine, extraction, validation, transformed_df)

        report_paths = report_task(
            transformed_df,
            summary,
            extraction,
            validation,
            reports_dir,
            errors_dir,
        )
        summary.update(report_paths)

        if archive_files and extraction.processed_files:
            moved = archive_processed_files(extraction.processed_files, input_dir, processed_dir)
            logger.info(f"Archivos archivados en processed/: {len(moved)}")
            file_logger.info(f"Archivos archivados en processed/: {len(moved)}")

        msg_end = f"Ejecución #{summary['id_ejecucion']} finalizada con estado: {summary['estado']}"
        logger.info(msg_end)
        file_logger.info(msg_end)
        return summary
    except Exception as exc:
        file_logger.error(f"Fallo técnico en SmartFlow ETL: {exc}")
        raise


if __name__ == "__main__":
    run_etl_flow()
