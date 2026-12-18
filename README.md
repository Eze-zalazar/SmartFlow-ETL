# SmartFlow ETL

[![CI](https://github.com/Eze-zalazar/SmartFlow-ETL/actions/workflows/ci.yml/badge.svg)](https://github.com/Eze-zalazar/SmartFlow-ETL/actions/workflows/ci.yml)

> **English summary:** SmartFlow ETL is a modular Python automation platform that ingests multi-branch CSV and Excel files, validates business rules, normalizes records, and loads them idempotently into SQL Server. It is orchestrated with Prefect, exposes a FastAPI ingestion gateway, and integrates with n8n for external event triggers and notifications. Automated Excel reports and execution audit tables provide end-to-end traceability and Power BI readiness.

---

## Problema y solución

Muchas empresas consolidan planillas de distintas sucursales de forma manual: abren archivos CSV y Excel, buscan filas incompletas o duplicadas, corrigen formatos y cargan bases de datos a mano.

**SmartFlow ETL** automatiza ese ciclo de punta a punta de forma **determinística, idempotente y trazable**:
- Recibe archivos `.csv` y `.xlsx` (manualmente o vía eventos externos con n8n).
- Valida campos obligatorios, tipos de datos y duplicados antes de cargar.
- Separa registros válidos (almacenados en `ventas_consolidadas`) de filas rechazadas (registradas en `errores_procesamiento` y Excel de errores).
- Evita reprocesos ante re-ejecuciones mediante hash SHA-256 por archivo y clave única en SQL Server.

---

## Stack tecnológico

- **Python 3.12**: lenguaje principal del motor ETL.
- **Prefect & Prefect Server**: orquestación de flows, tasks, reintentos, límites de concurrencia y programación.
- **Pandas & OpenPyXL**: extracción, limpieza, transformación y generación de reportes Excel.
- **SQL Server 2022**: base de datos relacional destino (Docker).
- **SQLAlchemy & pyodbc**: modelos ORM, consultas parametrizadas y transacciones.
- **FastAPI & Uvicorn**: gateway HTTP autenticado con `X-API-Key` (`/health`, `/upload`, `/run-etl`).
- **httpx**: cliente HTTP para comunicación con Prefect Server y webhooks salientes hacia n8n.
- **n8n**: capa de integración externa (ingesta desde servicios externos y notificaciones).
- **Docker & Docker Compose**: infraestructura reproducible para SQL Server y n8n.
- **Pytest**: suite de pruebas unitarias y de integración.
- **Power BI**: visualización de métricas operativas y ventas consolidadas.

---

## Arquitectura

```mermaid
flowchart LR
    IN["CSV / Excel<br/>(data/input/ o n8n + FastAPI)"] --> PREF["Prefect<br/>(run_etl_flow)"]
    PREF --> ETL["Extract → Validate → Transform"]
    ETL -->|Válidos| SQL[("SQL Server 2022<br/>ventas_consolidadas")]
    ETL -->|Rechazados| ERR["errores_procesamiento<br/>+ data/errors/"]
    SQL --> REP["reports/*.xlsx + Power BI"]
    PREF -->|httpx Webhook| N8N["n8n (Alertas)"]
```

Para ver el diagrama completo (incluyendo Gateway FastAPI, Prefect Server y el modelo entidad-relación de las 4 tablas), consultá [docs/arquitectura.md](docs/arquitectura.md).

---

## Prerrequisitos

- **Python 3.12+**
- **Docker Desktop** (Windows/Mac) o **Docker Engine + Compose** (Linux)
- **ODBC Driver 18 for SQL Server** instalado en el sistema operativo para que `pyodbc` pueda conectarse a SQL Server:
  - **Windows:** [Descargar Microsoft ODBC Driver 18 for SQL Server](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server).
  - **Linux (Ubuntu/Debian):** seguir la guía oficial de Microsoft para instalar `msodbcsql18` y `unixodbc-dev`.
  - **macOS:** instalar vía Homebrew (`brew tap microsoft/mssql-release https://github.com/Microsoft/homebrew-mssql-release && brew install msodbcsql18 mssql-tools18`).

---

## Quick Start (5 minutos con `sample_data/`)

### 1. Clonar y crear entorno virtual

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configurar variables de entorno

Copiá `.env.example` a `.env` y definí `SQL_SERVER_PASSWORD` (cumpliendo la política de complejidad de SQL Server: mayúsculas, minúsculas, números y símbolo):

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

**Linux / macOS:**
```bash
cp .env.example .env
```

### 3. Levantar SQL Server en Docker

```bash
docker compose up -d sqlserver
```

### 4. Copiar datos de ejemplo y ejecutar el pipeline ETL

**Windows (PowerShell):**
```powershell
Copy-Item sample_data\* data\input\
python -m automation.flows.etl_flow
```

**Linux / macOS:**
```bash
cp sample_data/* data/input/
python -m automation.flows.etl_flow
```

Al finalizar:
- Los registros válidos de `sucursal_norte.csv` y `sucursal_sur.xlsx` quedan en `ventas_consolidadas`.
- La fila inválida de ejemplo (`cantidad = 0` en `sucursal_norte.csv`) se registra en `errores_procesamiento` y en `data/errors/errores_ejecucion_*.xlsx`.
- El resumen consolidado se exporta a `reports/resultado_ejecucion_*.xlsx`.
- Los archivos procesados se archivan en `data/processed/`.

---

## Modo avanzado: Integración con n8n, Gateway y Prefect Server

Este modo mantiene a **Prefect** como único orquestador ETL y suma **n8n** + **FastAPI Gateway** para recibir archivos externos y enviar notificaciones.

1. **Levantar SQL Server y n8n en Docker:**
   ```bash
   docker compose up -d
   ```
   n8n queda disponible en `http://localhost:5678`.

2. **Iniciar Prefect Server (Terminal 1):**
   ```bash
   prefect server start
   ```

3. **Registrar y servir el deployment con `global_limit=1` (Terminal 2):**

   **Windows (PowerShell):**
   ```powershell
   $env:PREFECT_API_URL="http://127.0.0.1:4200/api"
   python -m automation.schedules.etl_schedule
   ```

   **Linux / macOS:**
   ```bash
   export PREFECT_API_URL="http://127.0.0.1:4200/api"
   python -m automation.schedules.etl_schedule
   ```

4. **Iniciar el Gateway FastAPI (Terminal 3):**
   ```bash
   uvicorn automation.api.gateway:app --host 127.0.0.1 --port 8000
   ```
   Documentación interactiva (Swagger) en `http://127.0.0.1:8000/docs`.

5. **Importar los workflows en n8n:**
   Desde la interfaz de n8n (`http://localhost:5678`), importá los archivos de `integrations/n8n/`:
   - `workflow_ingesta_y_disparo.json`: recibe archivos vía webhook, los sube a `POST /upload` con `X-API-Key` y dispara `POST /run-etl`.
   - `workflow_notificacion_resultado.json`: recibe el resumen publicado en `N8N_WEBHOOK_URL` y bifurca entre ejecución exitosa y ejecución con errores.

---

## Pruebas automatizadas

**Solo pruebas unitarias (sin requerir Docker ni SQL Server):**
```bash
pytest -v -m "not integration"
```

**Suite completa (unitarias + prueba de integración contra SQL Server en Docker):**
```bash
pytest -v
```

---

## Conexión con Power BI

1. Abrí **Power BI Desktop**.
2. Seleccioná **Obtener datos > SQL Server**.
3. En Servidor ingresá `localhost,1433` y en Base de datos `SmartFlowETL`.
4. Seleccioná las tablas `ventas_consolidadas`, `ejecuciones_etl`, `errores_procesamiento` y `archivos_ingestados`.

---

## Estructura del proyecto

```text
SmartFlow ETL/
├── automation/
│   ├── api/gateway.py           # Gateway FastAPI (/health, /upload, /run-etl)
│   ├── flows/etl_flow.py        # Flow principal de Prefect
│   ├── schedules/etl_schedule.py# Programación cron + global_limit=1
│   └── tasks/                   # extract, validate, transform, load, lock, notify, report
├── config/
│   ├── settings.py              # Rutas y variables de entorno
│   └── logging_config.py        # Logging con filtro de secretos
├── database/
│   ├── connection.py            # Conexión e inicialización de esquema
│   ├── models.py                # Modelos ORM SQLAlchemy
│   └── repository.py            # Persistencia transaccional e idempotente
├── docs/
│   └── arquitectura.md          # Diagramas de arquitectura y modelo de datos
├── integrations/n8n/            # Workflows JSON importables para n8n
├── sample_data/                 # Archivos ficticios CSV y Excel para Quick Start
├── data/                        # input/, processed/, errors/
├── reports/                     # Reportes Excel generados
├── tests/                       # Suite Pytest (unitarias + integración)
├── docker-compose.yml           # Contenedores SQL Server 2022 y n8n
├── pytest.ini                   # Configuración de markers de Pytest
├── requirements.txt             # Dependencias Python
└── .env.example                 # Plantilla de variables de entorno
```

---

## Decisiones técnicas

- **Prefect como orquestador único:** n8n se limita a ingesta externa y notificaciones; toda la lógica de negocio, reintentos y control de concurrencia (`global_limit=1` + lock atómico en disco) vive en Python/Prefect.
- **Doble capa de idempotencia:** deduplicación temprana por hash SHA-256 en `archivos_ingestados` (evita releer archivos idénticos) y restricción `UNIQUE(codigo_operacion, sucursal)` en `ventas_consolidadas` (evita duplicados entre archivos distintos).
- **Gateway HTTP desacoplado:** FastAPI recibe archivos de forma atómica (`.tmp` → archivo final) para evitar lecturas parciales mientras Prefect ejecuta el pipeline.
- **Reglas determinísticas sin IA en el ETL:** toda validación y transformación es auditable, reproducible y testeable.

---

## Limitaciones y próximos pasos

- **Despliegue parcial en Docker:** actualmente `docker-compose.yml` levanta SQL Server y n8n; Prefect Server y el Gateway FastAPI aún se inician localmente (próximo paso en Fase 3: containerizar ambos servicios).
- **Dependencias implícitas en `requirements.txt`:** `fastapi`, `uvicorn` y `httpx` funcionan hoy como dependencias transitivas de Prefect; conviene fijarlas explícitamente antes de configurar CI.
- **Observabilidad y conectores:** pendiente incorporar logs JSON estructurados con `id_ejecucion`, dead-letter para fallos de red y conectores adicionales (API REST, Google Sheets y notificaciones reales en Slack/Teams).
