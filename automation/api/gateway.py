"""Gateway HTTP con FastAPI para recibir archivos y disparar corridas en Prefect."""

import hmac
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from config.settings import (
    INPUT_DIR,
    MAX_UPLOAD_BYTES,
    SUPPORTED_EXTENSIONS,
    get_api_token,
    get_prefect_api_url,
    get_prefect_deployment_name,
    is_api_docs_enabled,
)


class WebhookTriggerRequest(BaseModel):
    """Payload validado para el webhook entrante que dispara el flujo ETL."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "event": "file.ready",
                "source": "n8n",
                "execution_ref": "evt-20260414-01",
                "metadata": {"sucursal": "Norte"},
            }
        }
    )

    event: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Nombre del evento que dispara el flujo (ej. 'file.ready', 'sheets.updated').",
    )
    source: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Sistema u origen que emite el evento (ej. 'n8n', 'drive', 'erp').",
    )
    execution_ref: str | None = Field(
        default=None,
        max_length=120,
        description="Identificador externo opcional para trazabilidad.",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Metadatos opcionales asociados al evento.",
    )

    @field_validator("event", "source")
    @classmethod
    def _strip_and_require_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("El campo no puede estar vacío ni contener solo espacios.")
        return cleaned


class WebhookTriggerResponse(BaseModel):
    """Respuesta estándar al encolar un flujo ETL desde el webhook entrante."""

    status: str
    event: str
    source: str
    execution_ref: str | None = None
    deployment: str
    flow_run_id: str | None = None


def _digest_api_key(value: str) -> bytes:
    """Normaliza la longitud del token para comparar sin filtrar tamaños ni secretos."""
    return hmac.new(b"smartflow-api-key", value.encode("utf-8"), "sha256").digest()


def verify_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """Valida el token enviado en la cabecera X-API-Key."""
    expected = get_api_token()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Autenticación del Gateway no configurada.",
        )
    provided = x_api_key or ""
    if not hmac.compare_digest(_digest_api_key(provided), _digest_api_key(expected)):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token X-API-Key inválido o ausente.",
        )


def _write_atomic_file(target_dir: Path, filename: str, content: bytes) -> Path:
    """Escribe un archivo de forma atómica (.tmp -> nombre final) en target_dir."""
    safe_name = Path(filename).name
    if not safe_name or safe_name in {".", ".."}:
        raise HTTPException(status_code=400, detail="Nombre de archivo inválido.")

    if Path(safe_name).suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Extensión no soportada. Permitidas: {', '.join(sorted(SUPPORTED_EXTENSIONS))}",
        )

    if not content:
        raise HTTPException(status_code=400, detail="El archivo recibido está vacío.")

    target_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = target_dir / f"{safe_name}.tmp"
    final_path = target_dir / safe_name

    tmp_path.write_bytes(content)
    tmp_path.replace(final_path)
    return final_path


async def _trigger_prefect_deployment(
    prefect_api_url: str,
    deployment_name: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Solicita a la API REST de Prefect Server crear una nueva corrida del deployment."""
    if "/" not in deployment_name:
        raise HTTPException(
            status_code=500,
            detail="El nombre del deployment de Prefect tiene un formato inválido.",
        )

    async with httpx.AsyncClient(timeout=10.0, transport=transport) as client:
        try:
            dep_resp = await client.get(f"{prefect_api_url}/deployments/name/{deployment_name}")
            dep_resp.raise_for_status()
            deployment_id = dep_resp.json()["id"]

            run_resp = await client.post(
                f"{prefect_api_url}/deployments/{deployment_id}/create_flow_run",
                json={"state": {"type": "SCHEDULED"}},
            )
            run_resp.raise_for_status()
            return run_resp.json()
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="No se pudo encolar la ejecución en Prefect Server.",
            ) from exc


def create_app(
    input_dir: Path = INPUT_DIR,
    prefect_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Construye la aplicación FastAPI del Gateway SmartFlow."""
    docs_enabled = is_api_docs_enabled()
    app = FastAPI(
        title="SmartFlow ETL Gateway",
        description=(
            "Gateway HTTP autenticado con `X-API-Key` para recibir archivos, "
            "atender webhooks entrantes y encolar ejecuciones en Prefect Server."
        ),
        version="1.1.0",
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )

    @app.get("/health", summary="Healthcheck del Gateway", tags=["Sistema"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post(
        "/upload",
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(verify_api_key)],
        summary="Subir archivo CSV o Excel de forma atómica",
        tags=["Ingesta"],
    )
    async def upload_file(
        request: Request,
        filename: str = Query(..., description="Nombre del archivo .csv o .xlsx"),
    ) -> dict[str, str]:
        body = await request.body()
        if len(body) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="El archivo supera el tamaño máximo permitido (10 MB).",
            )
        saved_path = _write_atomic_file(input_dir, filename, body)
        return {"status": "uploaded", "filename": saved_path.name}

    @app.post(
        "/run-etl",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(verify_api_key)],
        summary="Encolar ejecución del flujo ETL en Prefect",
        tags=["Orquestación"],
    )
    async def run_etl() -> dict[str, Any]:
        deployment_name = get_prefect_deployment_name()
        flow_run = await _trigger_prefect_deployment(
            prefect_api_url=get_prefect_api_url(),
            deployment_name=deployment_name,
            transport=prefect_transport,
        )
        return {
            "status": "enqueued",
            "deployment": deployment_name,
            "flow_run_id": flow_run.get("id"),
        }

    @app.post(
        "/webhook/trigger",
        status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(verify_api_key)],
        response_model=WebhookTriggerResponse,
        summary="Webhook entrante para disparar el flujo ETL",
        description=(
            "Recibe un evento externo validado (JSON), exige autenticación mediante `X-API-Key` "
            "y encola una corrida del deployment configurado en Prefect Server."
        ),
        responses={
            401: {"description": "Token X-API-Key inválido o ausente."},
            422: {"description": "Payload JSON inválido o con campos obligatorios vacíos."},
            502: {"description": "No se pudo encolar la ejecución en Prefect Server."},
        },
        tags=["Webhooks"],
    )
    async def webhook_trigger(payload: WebhookTriggerRequest) -> WebhookTriggerResponse:
        deployment_name = get_prefect_deployment_name()
        flow_run = await _trigger_prefect_deployment(
            prefect_api_url=get_prefect_api_url(),
            deployment_name=deployment_name,
            transport=prefect_transport,
        )
        return WebhookTriggerResponse(
            status="enqueued",
            event=payload.event,
            source=payload.source,
            execution_ref=payload.execution_ref,
            deployment=deployment_name,
            flow_run_id=flow_run.get("id"),
        )

    return app


app = create_app()
