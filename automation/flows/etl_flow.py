"""Flow principal de Prefect que coordina todo el proceso SmartFlow ETL."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
from prefect import flow, get_run_logger, task
from prefect.cache_policies import NO_CACHE
from sqlalchemy import Engine

from automation.tasks.extract import ExtractionResult, compute_file_sha256, extract_files
from automation.tasks.gsheets_connector import GoogleSheetsConfigError, fetch_gsheets_records
from automation.tasks.load import (
    archive_processed_files,
    isolate_corrupt_files,
    load_etl_results,
)
from automation.tasks.lock import etl_execution_lock
from automation.tasks.network import save_dead_letter
from automation.tasks.notify import build_notification_payload, send_n8n_notification
from automation.tasks.report import generate_errors_report, generate_results_report
from automation.tasks.rest_connector import InvalidApiResponseError, fetch_rest_records
from automation.tasks.transform import transform_records
from automation.tasks.validate import ValidationResult, validate_records
from config.logging_config import reset_execution_id, set_execution_id, setup_logging
from config.settings import (
    ERRORS_DIR,
    FAILED_DIR,
    INPUT_DIR,
    PROCESSED_DIR,
    REPORTS_DIR,
    SUPPORTED_EXTENSIONS,
)
from database.connection import init_db
from database.repository import get_processed_hashes


@task(name="extraer-archivos", retries=2, retry_delay_seconds=5)
def extract_task(input_dir: Path, known_hashes: set[str] | None = None) -> ExtractionResult:
    """Task de Prefect para extraer archivos CSV y Excel."""
    return extract_files(input_dir, known_hashes=known_hashes)


@task(name="extraer-api-rest", cache_policy=NO_CACHE)
def extract_rest_task(
    api_url: str,
    source_name: str = "api_rest",
    timeout_seconds: float = 10.0,
    client: httpx.Client | None = None,
    mapper: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    records_key: str | None = None,
) -> ExtractionResult:
    """Task de Prefect para extraer y mapear registros desde una API REST."""
    return fetch_rest_records(
        api_url=api_url,
        source_name=source_name,
        timeout_seconds=timeout_seconds,
        client=client,
        mapper=mapper,
        records_key=records_key,
    )


@task(name="extraer-google-sheets", cache_policy=NO_CACHE)
def extract_gsheets_task(
    spreadsheet_id: str,
    worksheet_name: str | None = None,
    source_name: str = "google_sheets",
    client: Any | None = None,
) -> ExtractionResult:
    """Task de Prefect para extraer registros desde Google Sheets."""
    return fetch_gsheets_records(
        spreadsheet_id=spreadsheet_id,
        worksheet_name=worksheet_name,
        source_name=source_name,
        client=client,
    )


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


@task(name="notificar-n8n", retries=3, retry_delay_seconds=10, cache_policy=NO_CACHE)
def notify_task(summary: dict[str, Any]) -> bool:
    """Task de Prefect para enviar el resumen de ejecución a n8n."""
    return send_n8n_notification(summary)


def _execute_core_pipeline(
    active_engine: Engine,
    extraction: ExtractionResult,
    reports_dir: Path,
    errors_dir: Path,
    failed_dir: Path,
    notify_webhook: bool,
    logger: Any,
    file_logger: Any,
) -> dict[str, Any]:
    """Ejecuta el núcleo compartido: Validación -> Transformación -> Carga -> Reportes -> Notificación."""
    validation = validate_task(extraction.data)
    transformed_df = transform_task(validation.valid_data)
    summary = load_task(active_engine, extraction, validation, transformed_df)
    set_execution_id(summary["id_ejecucion"])

    if validation.rejected_records or extraction.file_errors:
        file_logger.warning(
            f"Errores de datos detectados: {len(validation.rejected_records)} filas rechazadas, "
            f"{len(extraction.file_errors)} archivos con error.",
            extra={"error_category": "DATA_ERROR"},
        )

    report_paths = report_task(
        transformed_df,
        summary,
        extraction,
        validation,
        reports_dir,
        errors_dir,
    )
    summary.update(report_paths)

    if notify_webhook:
        try:
            sent = notify_task(summary)
            summary["notificacion_n8n"] = sent
            if sent:
                logger.info("Notificación enviada a n8n correctamente.")
                file_logger.info("Notificación enviada a n8n correctamente.")
        except httpx.HTTPError as exc:
            summary["notificacion_n8n"] = False
            dead_letter_path = save_dead_letter(
                source="n8n_notify",
                payload=build_notification_payload(summary),
                error=exc,
                error_category="TECHNICAL_ERROR",
                failed_dir=failed_dir,
                execution_id=summary.get("id_ejecucion"),
            )
            summary["dead_letter_path"] = str(dead_letter_path)
            logger.warning(
                f"No se pudo notificar a n8n (datos guardados, dead-letter en {dead_letter_path}): {exc}"
            )
            file_logger.warning(
                f"No se pudo notificar a n8n (dead-letter en {dead_letter_path}): {exc}",
                extra={"error_category": "TECHNICAL_ERROR"},
            )

    return summary


@flow(name="smartflow-etl-flow", log_prints=True)
def run_etl_flow(
    input_dir: Path = INPUT_DIR,
    processed_dir: Path = PROCESSED_DIR,
    reports_dir: Path = REPORTS_DIR,
    errors_dir: Path = ERRORS_DIR,
    failed_dir: Path = FAILED_DIR,
    engine: Engine | None = None,
    archive_files: bool = True,
    notify_webhook: bool = True,
) -> dict[str, Any]:
    """Ejecuta el pipeline completo: Extracción -> Validación -> Transformación -> Carga -> Reportes."""
    logger = get_run_logger()
    file_logger = setup_logging()
    exec_token = set_execution_id("pending")
    msg_start = f"Iniciando SmartFlow ETL sobre la carpeta: {input_dir}"
    logger.info(msg_start)
    file_logger.info(msg_start)

    try:
        with etl_execution_lock(input_dir.parent / ".etl.lock"):
            active_engine = init_db(engine)

            known_hashes: set[str] = set()
            if input_dir.exists() and input_dir.is_dir():
                candidate_hashes = [
                    compute_file_sha256(p)
                    for p in input_dir.iterdir()
                    if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
                ]
                known_hashes = get_processed_hashes(active_engine, candidate_hashes)

            extraction = extract_task(input_dir, known_hashes=known_hashes)
            msg_extract = (
                f"Archivos leídos: {len(extraction.processed_files)} | "
                f"Omitidos por hash: {len(extraction.skipped_files)} | "
                f"Errores de archivo: {len(extraction.file_errors)} | "
                f"Filas totales: {len(extraction.data)}"
            )
            logger.info(msg_extract)
            file_logger.info(msg_extract)

            summary = _execute_core_pipeline(
                active_engine=active_engine,
                extraction=extraction,
                reports_dir=reports_dir,
                errors_dir=errors_dir,
                failed_dir=failed_dir,
                notify_webhook=notify_webhook,
                logger=logger,
                file_logger=file_logger,
            )

            if archive_files:
                if extraction.processed_files:
                    moved = archive_processed_files(
                        extraction.processed_files, input_dir, processed_dir
                    )
                    logger.info(f"Archivos archivados en processed/: {len(moved)}")
                    file_logger.info(f"Archivos archivados en processed/: {len(moved)}")
                if extraction.file_errors:
                    corrupt_names = [err["archivo"] for err in extraction.file_errors]
                    isolated = isolate_corrupt_files(corrupt_names, input_dir, errors_dir)
                    logger.info(f"Archivos corruptos aislados en errors/: {len(isolated)}")
                    file_logger.info(f"Archivos corruptos aislados en errors/: {len(isolated)}")

            msg_end = (
                f"Ejecución #{summary['id_ejecucion']} finalizada con estado: {summary['estado']}"
            )
            logger.info(msg_end)
            file_logger.info(msg_end)
            return summary
    except Exception as exc:
        file_logger.error(
            f"Fallo técnico en SmartFlow ETL: {exc}",
            extra={"error_category": "TECHNICAL_ERROR"},
        )
        raise
    finally:
        reset_execution_id(exec_token)


@flow(name="smartflow-rest-etl-flow", log_prints=True)
def run_rest_etl_flow(
    api_url: str,
    source_name: str = "api_rest",
    reports_dir: Path = REPORTS_DIR,
    errors_dir: Path = ERRORS_DIR,
    failed_dir: Path = FAILED_DIR,
    lock_dir: Path = INPUT_DIR.parent,
    engine: Engine | None = None,
    notify_webhook: bool = True,
    timeout_seconds: float = 10.0,
    client: httpx.Client | None = None,
    mapper: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    records_key: str | None = None,
) -> dict[str, Any]:
    """Ejecuta el pipeline SmartFlow ETL tomando datos desde una API REST."""
    logger = get_run_logger()
    file_logger = setup_logging()
    exec_token = set_execution_id("pending")
    msg_start = f"Iniciando SmartFlow REST ETL desde: {api_url}"
    logger.info(msg_start)
    file_logger.info(msg_start)

    try:
        with etl_execution_lock(lock_dir / ".etl.lock"):
            active_engine = init_db(engine)
            try:
                extraction = extract_rest_task(
                    api_url=api_url,
                    source_name=source_name,
                    timeout_seconds=timeout_seconds,
                    client=client,
                    mapper=mapper,
                    records_key=records_key,
                )
            except (httpx.HTTPError, InvalidApiResponseError) as exc:
                save_dead_letter(
                    source=source_name,
                    payload={"api_url": api_url},
                    error=exc,
                    error_category="TECHNICAL_ERROR",
                    failed_dir=failed_dir,
                    execution_id="pending",
                )
                raise

            summary = _execute_core_pipeline(
                active_engine=active_engine,
                extraction=extraction,
                reports_dir=reports_dir,
                errors_dir=errors_dir,
                failed_dir=failed_dir,
                notify_webhook=notify_webhook,
                logger=logger,
                file_logger=file_logger,
            )

            msg_end = (
                f"Ejecución REST #{summary['id_ejecucion']} finalizada con estado: {summary['estado']}"
            )
            logger.info(msg_end)
            file_logger.info(msg_end)
            return summary
    except Exception as exc:
        file_logger.error(
            f"Fallo técnico en SmartFlow REST ETL: {exc}",
            extra={"error_category": "TECHNICAL_ERROR"},
        )
        raise
    finally:
        reset_execution_id(exec_token)


@flow(name="smartflow-gsheets-etl-flow", log_prints=True)
def run_gsheets_etl_flow(
    spreadsheet_id: str,
    worksheet_name: str | None = None,
    source_name: str = "google_sheets",
    reports_dir: Path = REPORTS_DIR,
    errors_dir: Path = ERRORS_DIR,
    failed_dir: Path = FAILED_DIR,
    lock_dir: Path = INPUT_DIR.parent,
    engine: Engine | None = None,
    notify_webhook: bool = True,
    client: Any | None = None,
) -> dict[str, Any]:
    """Ejecuta el pipeline SmartFlow ETL leyendo registros desde Google Sheets."""
    logger = get_run_logger()
    file_logger = setup_logging()
    exec_token = set_execution_id("pending")
    msg_start = f"Iniciando SmartFlow Google Sheets ETL sobre: {spreadsheet_id}"
    logger.info(msg_start)
    file_logger.info(msg_start)

    try:
        with etl_execution_lock(lock_dir / ".etl.lock"):
            active_engine = init_db(engine)
            try:
                extraction = extract_gsheets_task(
                    spreadsheet_id=spreadsheet_id,
                    worksheet_name=worksheet_name,
                    source_name=source_name,
                    client=client,
                )
            except (GoogleSheetsConfigError, OSError) as exc:
                save_dead_letter(
                    source=source_name,
                    payload={"spreadsheet_id": spreadsheet_id, "worksheet_name": worksheet_name},
                    error=exc,
                    error_category="TECHNICAL_ERROR",
                    failed_dir=failed_dir,
                    execution_id="pending",
                )
                raise

            summary = _execute_core_pipeline(
                active_engine=active_engine,
                extraction=extraction,
                reports_dir=reports_dir,
                errors_dir=errors_dir,
                failed_dir=failed_dir,
                notify_webhook=notify_webhook,
                logger=logger,
                file_logger=file_logger,
            )

            msg_end = (
                f"Ejecución Google Sheets #{summary['id_ejecucion']} finalizada con estado: "
                f"{summary['estado']}"
            )
            logger.info(msg_end)
            file_logger.info(msg_end)
            return summary
    except Exception as exc:
        file_logger.error(
            f"Fallo técnico en SmartFlow Google Sheets ETL: {exc}",
            extra={"error_category": "TECHNICAL_ERROR"},
        )
        raise
    finally:
        reset_execution_id(exec_token)


if __name__ == "__main__":
    run_etl_flow()
