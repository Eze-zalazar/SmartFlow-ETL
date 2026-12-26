# SmartFlow ETL

[![CI](https://github.com/Eze-zalazar/SmartFlow-ETL/actions/workflows/ci.yml/badge.svg)](https://github.com/Eze-zalazar/SmartFlow-ETL/actions/workflows/ci.yml)

> **Resumen:** SmartFlow ETL es una plataforma de automatización modular en Python orientada a procesos empresariales. Consolida datos de múltiples sucursales (CSV, Excel, API REST y Google Sheets), valida reglas de negocio de forma determinística, carga registros de manera idempotente en SQL Server y dispara alertas automáticas con n8n.

---

## Problema de negocio y solución

Muchas empresas consolidan planillas de distintas sucursales de forma manual: abren archivos CSV y Excel, buscan filas incompletas o duplicadas, corrigen formatos y cargan bases de datos a mano, generando retrasos operativos y errores silenciosos.

**SmartFlow ETL** automatiza ese ciclo de punta a punta con foco en confiabilidad y trazabilidad:
- **Consolidación automatizada de sucursales:** ingesta unificada desde archivos `.csv`/`.xlsx`, conectores API REST / Google Sheets o eventos externos vía FastAPI y n8n.
- **Eliminación de duplicados por hash SHA-256:** doble capa de idempotencia mediante hash SHA-256 por archivo (`archivos_ingestados`) y restricción `UNIQUE(codigo_operacion, sucursal)` en `ventas_consolidadas`.
- **Validación determinística:** separa registros válidos de filas rechazadas (registradas en `errores_procesamiento` y Excel de errores) sin depender de reglas opacas ni IA en la transformación.
- **Alertas ante errores:** notificaciones automáticas por correo electrónico vía n8n con el resumen de cada ejecución, registros procesados, rechazados y archivo de reporte generado.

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

## Arquitectura (4 capas)

```mermaid
flowchart LR
    subgraph L1["1. Ingesta"]
        IN["CSV / Excel<br/>API REST / Google Sheets<br/>n8n + FastAPI Gateway"]
    end
    subgraph L2["2. Orquestación"]
        PREF["Prefect (run_etl_flow)<br/>lock + global_limit=1<br/>Extract → Validate → Transform"]
    end
    subgraph L3["3. Base de datos"]
        SQL[("SQL Server 2022<br/>ventas_consolidadas<br/>archivos_ingestados<br/>errores_procesamiento<br/>ejecuciones_etl")]
    end
    subgraph L4["4. Salidas"]
        OUT["Reportes Excel (reports/)<br/>Vistas Power BI<br/>Alertas n8n (Email)"]
    end

    L1 --> L2
    L2 --> L3
    L3 --> L4
```

Para ver el diagrama detallado (incluyendo Gateway FastAPI, Prefect Server y el modelo entidad-relación de las 4 tablas), consultá [docs/arquitectura.md](docs/arquitectura.md).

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

## Cómo ejecutarlo en 1 minuto (Docker)

Levantá toda la plataforma (SQL Server 2022, Prefect Server, Gateway FastAPI, Worker ETL y n8n) con un solo comando:

```bash
cp .env.example .env   # En PowerShell: Copy-Item .env.example .env
docker compose up -d --build
```

> Recordá definir `SQL_SERVER_PASSWORD` en `.env` cumpliendo la política de complejidad de SQL Server (mayúsculas, minúsculas, números y símbolo) y `SMARTFLOW_API_TOKEN` / `N8N_ENCRYPTION_KEY`.

Servicios disponibles:
- **Gateway FastAPI (Swagger local):** `http://127.0.0.1:8000/docs` (en Render `/docs` y `/openapi.json` están desactivados; `/health` sigue público)
- **Prefect Server UI:** `http://127.0.0.1:4200`
- **n8n UI:** `http://localhost:5678`
- **SQL Server 2022:** `localhost,1433`

Para procesar un archivo de `sample_data/` contra el stack en Docker sin usar la UI:
- Copiá un archivo a `data/input/` y dispará `POST http://127.0.0.1:8000/run-etl` con cabecera `X-API-Key: <SMARTFLOW_API_TOKEN>`, o subilo directamente con `POST /upload`.

### Importar los workflows en n8n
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
4. Seleccioná las tablas `ventas_consolidadas`, `ejecuciones_etl`, `errores_procesamiento` y `archivos_ingestados`, o las vistas analíticas de [database/views.sql](database/views.sql).

Para ver las medidas DAX y el diseño recomendado del tablero operativo, consultá [docs/powerbi.md](docs/powerbi.md).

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
├── Dockerfile                   # Imagen Python 3.12 + ODBC Driver 18
├── .dockerignore                # Exclusiones de build Docker
├── docker-compose.yml           # Stack completo (SQL Server, Prefect, Gateway, Worker, n8n)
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

## Rendimiento medido (dataset sintético)

Ejecutando `python -m scripts.benchmark_etl --rows 2000 --sqlserver` sobre un **dataset sintético** de 2.000 filas (1.900 válidas y 100 rechazadas para ejercitar validación y errores) contra **SQL Server 2022 en Docker**, incluyendo arranque de Prefect, extracción, validación, transformación, carga SQL, generación de reportes Excel y archivado:

- **Tiempo total end-to-end:** `10.27 s`
- **Rendimiento medido:** `194.75 filas/s`

> *Nota:* los valores corresponden a un dataset sintético generado localmente con `scripts/benchmark_etl.py` y sirven como referencia reproducible del flujo completo.

---

## Evidencia visual

Capturas de referencia de la plataforma en funcionamiento (ubicadas en `docs/assets/`):

- **Orquestación en Prefect Server:** ![Prefect UI](docs/assets/prefect_ui.png)
- **Workflows de automatización en n8n:** ![n8n Workflows](docs/assets/n8n_workflows.png)
- **Gateway FastAPI (Swagger):** ![Swagger Gateway](docs/assets/swagger_gateway.png)
- **Tablero operativo en Power BI:** ![Power BI Dashboard](docs/assets/powerbi_dashboard.png)

---

## Limitaciones y próximos pasos

- **Observabilidad y conectores adicionales:** el proyecto cuenta con logs JSON estructurados, backoff exponencial, dead-letter en `data/failed/`, conectores para API REST y Google Sheets, webhook entrante `/webhook/trigger`, notificaciones por correo electrónico vía n8n y vistas analíticas para Power BI. Como evolución natural quedan el reprocesamiento automático desde `data/failed/` y la ejecución de tests de integración en GitHub Actions con SQL Server como service container.
- **Documentación y material de portfolio:**
  - Arquitectura y modelo de datos: [docs/arquitectura.md](docs/arquitectura.md)
  - Guía y medidas DAX para Power BI: [docs/powerbi.md](docs/powerbi.md)
  - Guion de video demo, checklist de seguridad y resumen para CV: [docs/portfolio_demo.md](docs/portfolio_demo.md)
