"""Pruebas unitarias para notificaciones salientes hacia n8n (Entregable F2-3)."""

import json
from pathlib import Path

import httpx
import pytest
from prefect import flow
from sqlalchemy import create_engine

from automation.flows.etl_flow import notify_task, run_etl_flow
from automation.tasks.notify import build_notification_payload, send_n8n_notification
from config.settings import BASE_DIR
from database.connection import init_db


def test_send_n8n_notification_skips_when_url_empty() -> None:
    sent = send_n8n_notification({"id_ejecucion": 1, "estado": "EXITOSO"}, webhook_url="")
    assert sent is False


def test_send_n8n_notification_posts_expected_payload() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    summary = {
        "id_ejecucion": 10,
        "estado": "EXITOSO",
        "archivos_procesados": 2,
        "archivos_omitidos_hash": 0,
        "registros_totales": 5,
        "registros_validos": 5,
        "registros_rechazados": 0,
        "insertados": 5,
        "duplicados_omitidos": 0,
        "reporte_resultados": "reports/res.xlsx",
        "reporte_errores": None,
    }

    sent = send_n8n_notification(
        summary,
        webhook_url="http://localhost:5678/webhook/smartflow-etl",
        client=client,
    )

    assert sent is True
    assert captured["url"] == "http://localhost:5678/webhook/smartflow-etl"
    assert captured["payload"]["event"] == "smartflow.etl.completed"
    assert captured["payload"]["id_ejecucion"] == 10
    assert captured["payload"]["insertados"] == 5


def test_send_n8n_notification_raises_on_http_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Error interno n8n")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(httpx.HTTPStatusError):
        send_n8n_notification(
            {"id_ejecucion": 1, "estado": "EXITOSO"},
            webhook_url="http://localhost:5678/webhook/test",
            client=client,
            max_retries=0,
        )


def test_run_etl_flow_does_not_fail_when_n8n_unreachable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    input_dir = tmp_path / "input"
    processed_dir = tmp_path / "processed"
    reports_dir = tmp_path / "reports"
    errors_dir = tmp_path / "errors"
    input_dir.mkdir()

    (input_dir / "norte.csv").write_text(
        "codigo_operacion,fecha,sucursal,cliente,producto,cantidad,precio_unitario\n"
        "OP-700,2026-03-25,Norte,Ana,Teclado,1,1000\n",
        encoding="utf-8",
    )

    def failing_notify(_summary: dict) -> bool:
        raise httpx.ConnectError("n8n apagado")

    monkeypatch.setattr("automation.flows.etl_flow.notify_task", failing_notify)
    engine = init_db(create_engine("sqlite:///:memory:", future=True))

    summary = run_etl_flow(
        input_dir=input_dir,
        processed_dir=processed_dir,
        reports_dir=reports_dir,
        errors_dir=errors_dir,
        engine=engine,
        failed_dir=tmp_path / "failed",
        notify_webhook=True,
    )

    assert summary["estado"] == "EXITOSO"
    assert summary["insertados"] == 1
    assert summary["notificacion_n8n"] is False


def test_notify_task_retries_on_network_error_with_mocked_delay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0

    def flaky_send(_summary: dict) -> bool:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise httpx.ConnectError("fallo temporal de red")
        return True

    monkeypatch.setattr("automation.flows.etl_flow.send_n8n_notification", flaky_send)

    fast_notify = notify_task.with_options(retry_delay_seconds=0)

    @flow(name="test-notify-retry-flow")
    def _retry_flow() -> bool:
        return fast_notify({"id_ejecucion": 99, "estado": "EXITOSO"})

    result = _retry_flow()
    assert result is True
    assert attempts == 3


def test_build_notification_payload_sanitizes_absolute_report_paths(tmp_path: Path) -> None:
    inside_project = BASE_DIR / "reports" / "resultado_ejecucion_3006.xlsx"
    outside_project = tmp_path / "errores_ejecucion_3006.xlsx"

    payload = build_notification_payload(
        {
            "id_ejecucion": 3006,
            "estado": "EXITOSO",
            "reporte_resultados": str(inside_project),
            "reporte_errores": str(outside_project),
        }
    )

    assert payload["reporte_resultados"] == "reports/resultado_ejecucion_3006.xlsx"
    assert payload["reporte_errores"] == "errores_ejecucion_3006.xlsx"
