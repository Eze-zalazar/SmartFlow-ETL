"""Pruebas unitarias y de flujo para el conector de entrada desde API REST (Etapa 5)."""

from datetime import date
import json
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from automation.flows.etl_flow import run_rest_etl_flow
from automation.tasks.rest_connector import (
    InvalidApiResponseError,
    fetch_rest_records,
    map_public_product_to_sale,
)
from database.connection import init_db
from database.models import ErrorProcesamiento, VentaConsolidada


def test_fetch_rest_records_maps_smartflow_list() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {
                    "codigo_operacion": "REST-01",
                    "fecha": "2026-04-12",
                    "sucursal": "Central",
                    "cliente": "Ana",
                    "producto": "Teclado",
                    "cantidad": 2,
                    "precio_unitario": 500,
                }
            ],
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = fetch_rest_records("https://api.example.com/sales", source_name="api_sales", client=client)

    assert result.processed_files == ["api_sales"]
    assert len(result.data) == 1
    assert result.data.iloc[0]["codigo_operacion"] == "REST-01"
    assert result.data.iloc[0]["archivo_origen"] == "api_sales"
    assert result.data.iloc[0]["fila_origen"] == 1


def test_fetch_rest_records_maps_public_products_dict() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "products": [
                    {"id": 10, "title": "Mouse Gamer", "price": 199.5, "brand": "Logi"}
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = fetch_rest_records(
        "https://dummyjson.com/products",
        source_name="dummyjson",
        client=client,
        mapper=lambda item: map_public_product_to_sale(
            item, sucursal="API_DUMMY", fecha_venta=date(2026, 4, 12)
        ),
    )

    assert len(result.data) == 1
    row = result.data.iloc[0]
    assert row["codigo_operacion"] == "API-10"
    assert row["sucursal"] == "API_DUMMY"
    assert row["producto"] == "Mouse Gamer"
    assert row["precio_unitario"] == "199.5"


def test_fetch_rest_records_retries_on_timeout_and_succeeds() -> None:
    attempts = 0
    delays: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise httpx.ReadTimeout("timeout temporal", request=request)
        return httpx.Response(200, json=[])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = fetch_rest_records(
        "https://api.example.com/sales",
        client=client,
        max_retries=3,
        base_delay_seconds=0.25,
        sleep_fn=delays.append,
    )

    assert attempts == 3
    assert delays == [0.25, 0.5]
    assert result.data.empty


def test_fetch_rest_records_raises_on_http_error_and_invalid_json() -> None:
    client_500 = httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(500, text="Server error"))
    )
    with pytest.raises(httpx.HTTPStatusError):
        fetch_rest_records("https://api.example.com/fail", client=client_500, max_retries=0)

    client_bad_json = httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, text="no-es-json"))
    )
    with pytest.raises(InvalidApiResponseError):
        fetch_rest_records("https://api.example.com/bad", client=client_bad_json, max_retries=0)

    client_bad_shape = httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"unexpected": 123}))
    )
    with pytest.raises(InvalidApiResponseError):
        fetch_rest_records("https://api.example.com/shape", client=client_bad_shape, max_retries=0)


def test_run_rest_etl_flow_loads_without_duplicates_on_rerun(tmp_path: Path) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {
                    "codigo_operacion": "API-101",
                    "fecha": "2026-04-12",
                    "sucursal": "API_REST",
                    "cliente": "Ana",
                    "producto": "Teclado",
                    "cantidad": 2,
                    "precio_unitario": 1000,
                },
                {
                    "codigo_operacion": "API-102",
                    "fecha": "2026-04-12",
                    "sucursal": "API_REST",
                    "cliente": "Luis",
                    "producto": "Mouse",
                    "cantidad": 0,  # Inválida -> debe rechazarse
                    "precio_unitario": 500,
                },
            ],
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    engine = init_db(create_engine("sqlite:///:memory:", future=True))

    first = run_rest_etl_flow(
        api_url="https://api.example.com/sales",
        source_name="api_ventas",
        reports_dir=tmp_path / "reports",
        errors_dir=tmp_path / "errors",
        failed_dir=tmp_path / "failed",
        lock_dir=tmp_path,
        engine=engine,
        notify_webhook=False,
        client=client,
    )

    assert first["estado"] == "CON_ERRORES"
    assert first["registros_totales"] == 2
    assert first["registros_validos"] == 1
    assert first["registros_rechazados"] == 1
    assert first["insertados"] == 1

    # Re-ejecución idéntica: no debe duplicar API-101 en ventas_consolidadas
    second = run_rest_etl_flow(
        api_url="https://api.example.com/sales",
        source_name="api_ventas",
        reports_dir=tmp_path / "reports",
        errors_dir=tmp_path / "errors",
        failed_dir=tmp_path / "failed",
        lock_dir=tmp_path,
        engine=engine,
        notify_webhook=False,
        client=client,
    )

    assert second["insertados"] == 0
    assert second["duplicados_omitidos"] == 1

    with Session(engine) as session:
        ventas = session.scalars(select(VentaConsolidada)).all()
        errores = session.scalars(select(ErrorProcesamiento)).all()
        assert len(ventas) == 1
        assert ventas[0].codigo_operacion == "API-101"
        assert len(errores) >= 1


def test_run_rest_etl_flow_saves_dead_letter_on_api_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTFLOW_NETWORK_MAX_RETRIES", "0")
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(502, text="Bad Gateway"))
    )
    engine = init_db(create_engine("sqlite:///:memory:", future=True))
    failed_dir = tmp_path / "failed"

    with pytest.raises(httpx.HTTPStatusError):
        run_rest_etl_flow(
            api_url="https://api.example.com/down",
            source_name="api_down",
            reports_dir=tmp_path / "reports",
            errors_dir=tmp_path / "errors",
            failed_dir=failed_dir,
            lock_dir=tmp_path,
            engine=engine,
            notify_webhook=False,
            client=client,
        )

    dead_letters = list(failed_dir.glob("*.json"))
    assert len(dead_letters) == 1
    payload = json.loads(dead_letters[0].read_text(encoding="utf-8"))
    assert payload["source"] == "api_down"
    assert payload["error_category"] == "TECHNICAL_ERROR"
