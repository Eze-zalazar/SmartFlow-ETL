"""Pruebas unitarias de lock de ejecución, hash SHA-256 e isolation de errores (F2-2)."""

from pathlib import Path

import pytest
from sqlalchemy import create_engine

from automation.flows.etl_flow import run_etl_flow
from automation.tasks.extract import extract_files
from automation.tasks.lock import ExecutionLockError, etl_execution_lock
from database.connection import init_db


def test_execution_lock_prevents_concurrent_runs(tmp_path: Path) -> None:
    lock_path = tmp_path / ".etl.lock"

    with etl_execution_lock(lock_path):
        assert lock_path.exists()
        with pytest.raises(ExecutionLockError):
            with etl_execution_lock(lock_path):
                pass

    assert not lock_path.exists()


def test_extract_ignores_tmp_files(tmp_path: Path) -> None:
    (tmp_path / "transferencia.csv.tmp").write_text("codigo_operacion\n001\n", encoding="utf-8")
    (tmp_path / "listo.csv").write_text("codigo_operacion\n002\n", encoding="utf-8")

    result = extract_files(tmp_path)

    assert result.processed_files == ["listo.csv"]
    assert len(result.data) == 1


def test_hash_dedup_skips_identical_file_on_rerun(tmp_path: Path) -> None:
    input_dir = tmp_path / "input"
    processed_dir = tmp_path / "processed"
    reports_dir = tmp_path / "reports"
    errors_dir = tmp_path / "errors"
    input_dir.mkdir()

    (input_dir / "ventas.csv").write_text(
        "codigo_operacion,fecha,sucursal,cliente,producto,cantidad,precio_unitario\n"
        "OP-500,2026-03-22,Norte,Ana,Teclado,1,1000\n",
        encoding="utf-8",
    )

    engine = init_db(create_engine("sqlite:///:memory:", future=True))

    first = run_etl_flow(
        input_dir=input_dir,
        processed_dir=processed_dir,
        reports_dir=reports_dir,
        errors_dir=errors_dir,
        engine=engine,
        archive_files=False,
        notify_webhook=False,
    )
    assert first["archivos_procesados"] == 1
    assert first["archivos_omitidos_hash"] == 0
    assert first["insertados"] == 1

    second = run_etl_flow(
        input_dir=input_dir,
        processed_dir=processed_dir,
        reports_dir=reports_dir,
        errors_dir=errors_dir,
        engine=engine,
        archive_files=False,
        notify_webhook=False,
    )
    assert second["archivos_procesados"] == 0
    assert second["archivos_omitidos_hash"] == 1
    assert second["insertados"] == 0


def test_corrupt_file_is_isolated_to_errors_dir(tmp_path: Path) -> None:
    input_dir = tmp_path / "input"
    processed_dir = tmp_path / "processed"
    reports_dir = tmp_path / "reports"
    errors_dir = tmp_path / "errors"
    input_dir.mkdir()

    (input_dir / "corrupto.xlsx").write_text("contenido roto", encoding="utf-8")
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
    assert list(input_dir.iterdir()) == []
    isolated_files = [p.name for p in errors_dir.iterdir() if p.suffix == ".xlsx"]
    assert any(name.startswith("corrupto_") for name in isolated_files)
