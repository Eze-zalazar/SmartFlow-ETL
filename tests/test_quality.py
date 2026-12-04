"""Pruebas unitarias de logging, enmascaramiento de secretos y manejo de fallos."""

import logging
from pathlib import Path

import pytest
from sqlalchemy import create_engine

from automation.flows.etl_flow import run_etl_flow
from config.logging_config import SensitiveDataFilter, setup_logging
from database.connection import init_db


def test_sensitive_data_filter_masks_passwords() -> None:
    log_filter = SensitiveDataFilter()
    record = logging.LogRecord(
        name="smartflow",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Error conectando con PWD=MiClaveSecreta123;SERVER=localhost",
        args=(),
        exc_info=None,
    )

    assert log_filter.filter(record) is True
    assert "MiClaveSecreta123" not in record.msg
    assert "PWD=***" in record.msg


def test_setup_logging_creates_log_file(tmp_path: Path) -> None:
    logger = logging.getLogger("smartflow")
    logger.handlers.clear()

    configured = setup_logging(log_dir=tmp_path)
    configured.info("Mensaje de prueba sin PASSWORD=secreto")

    log_file = tmp_path / "smartflow.log"
    assert log_file.exists()
    content = log_file.read_text(encoding="utf-8")
    assert "Mensaje de prueba" in content
    assert "secreto" not in content
    logger.handlers.clear()


def test_run_etl_flow_missing_input_dir_raises(tmp_path: Path) -> None:
    engine = init_db(create_engine("sqlite:///:memory:", future=True))

    with pytest.raises(FileNotFoundError):
        run_etl_flow(
            input_dir=tmp_path / "no_existe",
            processed_dir=tmp_path / "processed",
            reports_dir=tmp_path / "reports",
            errors_dir=tmp_path / "errors",
            engine=engine,
        )
