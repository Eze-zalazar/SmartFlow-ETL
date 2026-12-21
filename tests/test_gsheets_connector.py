"""Pruebas unitarias y de flujo para el conector de Google Sheets (Etapa 6)."""

from pathlib import Path
from typing import Any

import gspread
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from automation.flows.etl_flow import run_gsheets_etl_flow
from automation.tasks.gsheets_connector import (
    GoogleSheetsConfigError,
    build_gspread_client_from_env,
    fetch_gsheets_records,
)
from database.connection import init_db
from database.models import VentaConsolidada


class _FakeWorksheet:
    def __init__(self, rows: list[list[str]]) -> None:
        self._rows = rows

    def get_all_values(self) -> list[list[str]]:
        return self._rows


class _FakeSpreadsheet:
    def __init__(self, rows: list[list[str]]) -> None:
        self._ws = _FakeWorksheet(rows)
        self.sheet1 = self._ws

    def worksheet(self, _name: str) -> _FakeWorksheet:
        return self._ws


class _FakeGspreadClient:
    def __init__(self, rows: list[list[str]]) -> None:
        self._sheet = _FakeSpreadsheet(rows)

    def open_by_key(self, _key: str) -> _FakeSpreadsheet:
        return self._sheet


def test_build_gspread_client_from_env_validates_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", "")
    with pytest.raises(GoogleSheetsConfigError):
        build_gspread_client_from_env()

    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", "{no-es-json")
    with pytest.raises(GoogleSheetsConfigError):
        build_gspread_client_from_env()

    captured: dict[str, Any] = {}

    def fake_from_dict(info: dict[str, Any]) -> str:
        captured.update(info)
        return "fake-client"

    monkeypatch.setattr(gspread, "service_account_from_dict", fake_from_dict)
    monkeypatch.setenv(
        "GOOGLE_SERVICE_ACCOUNT_JSON",
        '{"type":"service_account","client_email":"bot@example.iam.gserviceaccount.com"}',
    )

    client = build_gspread_client_from_env()
    assert client == "fake-client"
    assert captured["type"] == "service_account"


def test_fetch_gsheets_records_reads_worksheet_and_normalizes() -> None:
    fake_client = _FakeGspreadClient(
        [
            [" Codigo_Operacion ", "Fecha", "Sucursal", "Cliente", "Producto", "Cantidad", "Precio_Unitario"],
            ["GS-001", "2026-04-14", "Oeste", "Maria", "Monitor", "2", "150000"],
        ]
    )

    result = fetch_gsheets_records(
        spreadsheet_id="sheet-123",
        worksheet_name="Ventas",
        source_name="gsheets_oeste",
        client=fake_client,
    )

    assert result.processed_files == ["gsheets_oeste"]
    assert len(result.data) == 1
    assert result.data.iloc[0]["codigo_operacion"] == "GS-001"
    assert result.data.iloc[0]["archivo_origen"] == "gsheets_oeste"
    assert result.data.iloc[0]["fila_origen"] == 2


def test_fetch_gsheets_records_retries_on_oserror() -> None:
    attempts = 0
    delays: list[float] = []

    class _FlakyWorksheet:
        def get_all_values(self) -> list[list[str]]:
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise OSError("conexion interrumpida")
            return [
                ["codigo_operacion", "fecha", "sucursal", "cliente", "producto", "cantidad", "precio_unitario"],
                ["GS-002", "2026-04-14", "Oeste", "Juan", "Mouse", "1", "5000"],
            ]

    class _FlakySpreadsheet:
        sheet1 = _FlakyWorksheet()

    class _FlakyClient:
        def open_by_key(self, _key: str) -> _FlakySpreadsheet:
            return _FlakySpreadsheet()

    result = fetch_gsheets_records(
        spreadsheet_id="sheet-flaky",
        client=_FlakyClient(),
        max_retries=3,
        base_delay_seconds=0.5,
        sleep_fn=delays.append,
    )

    assert attempts == 3
    assert delays == [0.5, 1.0]
    assert len(result.data) == 1


def test_run_gsheets_etl_flow_validates_and_prevents_duplicates_on_rerun(tmp_path: Path) -> None:
    fake_client = _FakeGspreadClient(
        [
            ["codigo_operacion", "fecha", "sucursal", "cliente", "producto", "cantidad", "precio_unitario"],
            ["GS-100", "2026-04-14", "Norte", "Ana", "Teclado", "2", "1000"],
            ["GS-101", "2026-04-14", "Norte", "Luis", "Mouse", "0", "500"],
        ]
    )
    engine = init_db(create_engine("sqlite:///:memory:", future=True))

    first = run_gsheets_etl_flow(
        spreadsheet_id="sheet-ventas",
        source_name="gsheets_norte",
        reports_dir=tmp_path / "reports",
        errors_dir=tmp_path / "errors",
        failed_dir=tmp_path / "failed",
        lock_dir=tmp_path,
        engine=engine,
        notify_webhook=False,
        client=fake_client,
    )

    assert first["estado"] == "CON_ERRORES"
    assert first["registros_validos"] == 1
    assert first["registros_rechazados"] == 1
    assert first["insertados"] == 1

    second = run_gsheets_etl_flow(
        spreadsheet_id="sheet-ventas",
        source_name="gsheets_norte",
        reports_dir=tmp_path / "reports",
        errors_dir=tmp_path / "errors",
        failed_dir=tmp_path / "failed",
        lock_dir=tmp_path,
        engine=engine,
        notify_webhook=False,
        client=fake_client,
    )

    assert second["insertados"] == 0
    assert second["duplicados_omitidos"] == 1

    with Session(engine) as session:
        rows = session.scalars(select(VentaConsolidada)).all()
        assert len(rows) == 1
        assert rows[0].codigo_operacion == "GS-100"
