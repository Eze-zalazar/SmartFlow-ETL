"""Pruebas unitarias para el Gateway FastAPI de integración con n8n (Entregable F2-4)."""

from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from automation.api.gateway import create_app


def test_health_is_public() -> None:
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_api_docs_hidden_on_render(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("SMARTFLOW_ENABLE_DOCS", raising=False)
    client = TestClient(create_app())

    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/health").status_code == 200


def test_api_docs_can_be_forced_when_render_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("SMARTFLOW_ENABLE_DOCS", "true")
    client = TestClient(create_app())

    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    assert "/upload" in openapi.json()["paths"]


def test_upload_requires_valid_api_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTFLOW_API_TOKEN", "token-secreto")
    client = TestClient(create_app(input_dir=tmp_path))

    resp_missing = client.post("/upload?filename=norte.csv", content=b"a,b\n1,2\n")
    assert resp_missing.status_code == 401

    resp_wrong = client.post(
        "/upload?filename=norte.csv",
        headers={"X-API-Key": "incorrecto"},
        content=b"a,b\n1,2\n",
    )
    assert resp_wrong.status_code == 401

    resp_short = client.post(
        "/upload?filename=norte.csv",
        headers={"X-API-Key": "x"},
        content=b"a,b\n1,2\n",
    )
    assert resp_short.status_code == 401


def test_upload_writes_file_atomically_and_rejects_bad_extension(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTFLOW_API_TOKEN", "token-secreto")
    client = TestClient(create_app(input_dir=tmp_path))

    bad_ext = client.post(
        "/upload?filename=script.exe",
        headers={"X-API-Key": "token-secreto"},
        content=b"hola",
    )
    assert bad_ext.status_code == 400

    ok_resp = client.post(
        "/upload?filename=../../sucursal_norte.csv",
        headers={"X-API-Key": "token-secreto"},
        content=b"codigo_operacion,sucursal\n001,Norte\n",
    )
    assert ok_resp.status_code == 201
    assert ok_resp.json() == {"status": "uploaded", "filename": "sucursal_norte.csv"}
    assert (tmp_path / "sucursal_norte.csv").exists()
    assert not (tmp_path / "sucursal_norte.csv.tmp").exists()


def test_upload_rejects_oversized_payload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTFLOW_API_TOKEN", "token-secreto")
    monkeypatch.setattr("automation.api.gateway.MAX_UPLOAD_BYTES", 8)
    client = TestClient(create_app(input_dir=tmp_path))

    resp = client.post(
        "/upload?filename=norte.csv",
        headers={"X-API-Key": "token-secreto"},
        content=b"0123456789",
    )
    assert resp.status_code == 413
    assert not (tmp_path / "norte.csv").exists()


def test_run_etl_enqueues_prefect_flow_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTFLOW_API_TOKEN", "token-secreto")
    monkeypatch.setenv("SMARTFLOW_PREFECT_API_URL", "http://127.0.0.1:4200/api")
    monkeypatch.setenv("PREFECT_DEPLOYMENT_NAME", "smartflow-etl-flow/smartflow-etl-programado")

    def prefect_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.endswith(
            "/deployments/name/smartflow-etl-flow/smartflow-etl-programado"
        ):
            return httpx.Response(200, json={"id": "dep-123"})
        if request.method == "POST" and request.url.path.endswith(
            "/deployments/dep-123/create_flow_run"
        ):
            return httpx.Response(201, json={"id": "run-456"})
        return httpx.Response(404)

    transport = httpx.MockTransport(prefect_handler)
    client = TestClient(create_app(input_dir=tmp_path, prefect_transport=transport))

    resp = client.post("/run-etl", headers={"X-API-Key": "token-secreto"})
    assert resp.status_code == 202
    assert resp.json() == {
        "status": "enqueued",
        "deployment": "smartflow-etl-flow/smartflow-etl-programado",
        "flow_run_id": "run-456",
    }


def test_run_etl_hides_prefect_error_details(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTFLOW_API_TOKEN", "token-secreto")
    monkeypatch.setenv("SMARTFLOW_PREFECT_API_URL", "http://internal-prefect:4200/api")

    def prefect_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="connection refused to sqlserver.internal")

    transport = httpx.MockTransport(prefect_handler)
    client = TestClient(create_app(input_dir=tmp_path, prefect_transport=transport))

    resp = client.post("/run-etl", headers={"X-API-Key": "token-secreto"})
    assert resp.status_code == 502
    detail = resp.json()["detail"]
    assert detail == "No se pudo encolar la ejecución en Prefect Server."
    assert "internal-prefect" not in detail
    assert "sqlserver" not in detail


def test_webhook_trigger_requires_api_key_and_validates_payload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTFLOW_API_TOKEN", "token-secreto")
    client = TestClient(create_app(input_dir=tmp_path))

    unauth = client.post("/webhook/trigger", json={"event": "file.ready", "source": "n8n"})
    assert unauth.status_code == 401

    blank_fields = client.post(
        "/webhook/trigger",
        headers={"X-API-Key": "token-secreto"},
        json={"event": "   ", "source": "n8n"},
    )
    assert blank_fields.status_code == 422
    assert "detail" in blank_fields.json()


def test_webhook_trigger_enqueues_flow_and_is_documented_in_swagger(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTFLOW_API_TOKEN", "token-secreto")
    monkeypatch.setenv("SMARTFLOW_PREFECT_API_URL", "http://127.0.0.1:4200/api")
    monkeypatch.setenv("PREFECT_DEPLOYMENT_NAME", "smartflow-etl-flow/smartflow-etl-programado")

    def prefect_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.endswith(
            "/deployments/name/smartflow-etl-flow/smartflow-etl-programado"
        ):
            return httpx.Response(200, json={"id": "dep-999"})
        if request.method == "POST" and request.url.path.endswith(
            "/deployments/dep-999/create_flow_run"
        ):
            return httpx.Response(201, json={"id": "run-789"})
        return httpx.Response(404)

    transport = httpx.MockTransport(prefect_handler)
    client = TestClient(create_app(input_dir=tmp_path, prefect_transport=transport))

    resp = client.post(
        "/webhook/trigger",
        headers={"X-API-Key": "token-secreto"},
        json={
            "event": "sheets.updated",
            "source": "n8n",
            "execution_ref": "evt-001",
            "metadata": {"sucursal": "Norte"},
        },
    )
    assert resp.status_code == 202
    assert resp.json() == {
        "status": "enqueued",
        "event": "sheets.updated",
        "source": "n8n",
        "execution_ref": "evt-001",
        "deployment": "smartflow-etl-flow/smartflow-etl-programado",
        "flow_run_id": "run-789",
    }

    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/webhook/trigger" in paths
    assert "post" in paths["/webhook/trigger"]
