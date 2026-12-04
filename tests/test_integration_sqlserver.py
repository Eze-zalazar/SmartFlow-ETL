"""Prueba de integración real contra SQL Server 2022 en Docker."""

from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from automation.flows.etl_flow import run_etl_flow
from database.connection import init_db
from database.models import ArchivoIngestado, EjecucionETL, VentaConsolidada


@pytest.mark.integration
def test_full_etl_flow_against_docker_sql_server(tmp_path: Path) -> None:
    try:
        engine = init_db()
    except (OperationalError, ValueError) as exc:
        pytest.skip(f"SQL Server en Docker no disponible: {exc}")

    unique_code = f"IT-{uuid4().hex[:8].upper()}"
    input_dir = tmp_path / "input"
    processed_dir = tmp_path / "processed"
    reports_dir = tmp_path / "reports"
    errors_dir = tmp_path / "errors"
    input_dir.mkdir()

    (input_dir / "integracion.csv").write_text(
        "codigo_operacion,fecha,sucursal,cliente,producto,cantidad,precio_unitario\n"
        f"{unique_code},2026-03-20,TEST_IT,Cliente Prueba,Producto IT,2,250\n",
        encoding="utf-8",
    )

    id_ejecucion = None
    rerun_id = None
    diff_file_id = None
    try:
        summary = run_etl_flow(
            input_dir=input_dir,
            processed_dir=processed_dir,
            reports_dir=reports_dir,
            errors_dir=errors_dir,
            engine=engine,
            archive_files=False,
        )
        id_ejecucion = summary["id_ejecucion"]
        assert summary["estado"] == "EXITOSO"
        assert summary["insertados"] == 1

        # Re-ejecución sobre el archivo idéntico: omitido por hash SHA-256
        summary_rerun = run_etl_flow(
            input_dir=input_dir,
            processed_dir=processed_dir,
            reports_dir=reports_dir,
            errors_dir=errors_dir,
            engine=engine,
            archive_files=False,
        )
        rerun_id = summary_rerun["id_ejecucion"]
        assert summary_rerun["insertados"] == 0
        assert summary_rerun["archivos_omitidos_hash"] == 1

        # Archivo distinto (otro hash) con la misma operación: omitido por duplicado en BD
        (input_dir / "integracion_extra.csv").write_text(
            "codigo_operacion,fecha,sucursal,cliente,producto,cantidad,precio_unitario\n"
            f"{unique_code},2026-03-20,TEST_IT,Cliente Prueba,Producto IT,2,250\n"
            "# comentario para cambiar hash\n",
            encoding="utf-8",
        )
        # Limpiamos comentario usando una columna extra o cliente distinto para cambiar el hash
        (input_dir / "integracion_extra.csv").write_text(
            "codigo_operacion,fecha,sucursal,cliente,producto,cantidad,precio_unitario\n"
            f"{unique_code},2026-03-20,TEST_IT,Cliente Modificado,Producto IT,2,250\n",
            encoding="utf-8",
        )
        summary_diff = run_etl_flow(
            input_dir=input_dir,
            processed_dir=processed_dir,
            reports_dir=reports_dir,
            errors_dir=errors_dir,
            engine=engine,
            archive_files=False,
        )
        diff_file_id = summary_diff["id_ejecucion"]
        assert summary_diff["insertados"] == 0
        assert summary_diff["duplicados_omitidos"] == 1
    finally:
        with Session(engine) as session:
            with session.begin():
                session.execute(
                    delete(VentaConsolidada).where(
                        VentaConsolidada.codigo_operacion == unique_code
                    )
                )
                ids_to_clean = [i for i in (id_ejecucion, rerun_id, diff_file_id) if i]
                if ids_to_clean:
                    session.execute(
                        delete(ArchivoIngestado).where(
                            ArchivoIngestado.id_ejecucion.in_(ids_to_clean)
                        )
                    )
                    session.execute(
                        delete(EjecucionETL).where(EjecucionETL.id_ejecucion.in_(ids_to_clean))
                    )
