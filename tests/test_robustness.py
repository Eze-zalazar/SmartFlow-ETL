"""Pruebas unitarias de robustez: backoff exponencial y dead-letter (Etapa 4)."""

import json
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from automation.flows.etl_flow import run_etl_flow
from automation.tasks.network import retry_with_backoff, save_dead_letter
from automation.tasks.notify import send_n8n_notification
from database.connection import init_db
from database.models import VentaConsolidada


def test_retry_with_backoff_uses_exponential_delays() -> None:
    attempts = 0
    delays: list[float] = []

    def flaky_call() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 4:
            raise httpx.ConnectError("error temporal")
        return "ok"

    result = retry_with_backoff(
        flaky_call,
        max_retries=3,
        base_delay_seconds=1.0,
        backoff_factor=2.0,
        sleep_fn=delays.append,
    )

    assert result == "ok"
    assert attempts == 4
    assert delays == [1.0, 2.0, 4.0]


def test_send_n8n_notification_retries_and_succeeds_with_backoff() -> None:
    attempts = 0
    delays: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503, text="n8n ocupado")
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    sent = send_n8n_notification(
        {"id_ejecucion": 7, "estado": "EXITOSO"},
        webhook_url="http://localhost:5678/webhook/test",
        client=client,
        max_retries=3,
        base_delay_seconds=0.5,
        sleep_fn=delays.append,
    )

    assert sent is True
    assert attempts == 3
    assert delays == [0.5, 1.0]


def test_save_dead_letter_masks_secrets_and_writes_json(tmp_path: Path) -> None:
    path = save_dead_letter(
        source="n8n_notify",
        payload={"id_ejecucion": 5},
        error=RuntimeError("Fallo con TOKEN=secreto123"),
        error_category="TECHNICAL_ERROR",
        failed_dir=tmp_path,
        execution_id=5,
    )

    assert path.exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["execution_id"] == 5
    assert data["source"] == "n8n_notify"
    assert data["error_category"] == "TECHNICAL_ERROR"
    assert "secreto123" not in data["error_message"]
    assert "TOKEN=***" in data["error_message"]


def test_run_etl_flow_isolates_failed_notification_to_dead_letter(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    input_dir = tmp_path / "input"
    processed_dir = tmp_path / "processed"
    reports_dir = tmp_path / "reports"
    errors_dir = tmp_path / "errors"
    failed_dir = tmp_path / "failed"
    input_dir.mkdir()

    (input_dir / "ventas.csv").write_text(
        "codigo_operacion,fecha,sucursal,cliente,producto,cantidad,precio_unitario\n"
        "OP-900,2026-04-10,Norte,Ana,Teclado,2,500\n",
        encoding="utf-8",
    )

    def always_fail(_summary: dict) -> bool:
        raise httpx.ConnectError("n8n caido")

    monkeypatch.setattr("automation.flows.etl_flow.notify_task", always_fail)
    engine = init_db(create_engine("sqlite:///:memory:", future=True))

    summary = run_etl_flow(
        input_dir=input_dir,
        processed_dir=processed_dir,
        reports_dir=reports_dir,
        errors_dir=errors_dir,
        failed_dir=failed_dir,
        engine=engine,
        notify_webhook=True,
    )

    assert summary["estado"] == "EXITOSO"
    assert summary["insertados"] == 1
    assert summary["notificacion_n8n"] is False
    assert "dead_letter_path" in summary

    dead_letters = list(failed_dir.glob("*.json"))
    assert len(dead_letters) == 1
    dl_payload = json.loads(dead_letters[0].read_text(encoding="utf-8"))
    assert dl_payload["execution_id"] == summary["id_ejecucion"]
    assert dl_payload["error_category"] == "TECHNICAL_ERROR"

    with Session(engine) as session:
        rows = session.scalars(select(VentaConsolidada)).all()
        assert len(rows) == 1
