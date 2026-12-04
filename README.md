# SmartFlow ETL

Plataforma modular de automatización ETL en Python para recibir archivos **CSV** y **Excel (`.xlsx`)** de distintas sucursales, validar reglas de negocio, transformar y consolidar datos, almacenarlos en **SQL Server** sin duplicados ante re-ejecuciones y generar reportes automáticos listos para análisis y **Power BI**.

---

## Problema que resuelve

Muchas empresas procesan manualmente archivos de distintas sucursales abriendo planillas, buscando filas vacías o duplicadas, corrigiendo formatos y cargando bases de datos a mano. **SmartFlow ETL** automatiza todo ese ciclo de forma determinística, trazable y programable.

---

## Stack tecnológico

- **Python 3.12**: lenguaje principal.
- **Prefect**: orquestación de flows, tasks, reintentos y programaciones.
- **Pandas & OpenPyXL**: lectura, limpieza, transformación y generación de reportes Excel.
- **SQL Server 2022 (Docker & Docker Compose)**: base de datos relacional.
- **SQLAlchemy & pyodbc**: conexión, modelos ORM y transacciones seguras.
- **Pytest**: pruebas unitarias y de integración.
- **Power BI**: visualización de resultados e historial.

---

## Arquitectura del flujo ETL

```mermaid
flowchart LR
    A["Archivos CSV y Excel<br/>(data/input/)"] --> B["Extracción<br/>(Pandas + OpenPyXL)"]
    B --> C["Validación<br/>(Obligatorios, Tipos, Duplicados)"]
    C -->|Válidos| D["Transformación<br/>(Limpieza, Normalización, Total)"]
    C -->|Rechazados| E["Tabla errores_procesamiento<br/>+ Excel en data/errors/"]
    D --> F["Carga en SQL Server<br/>(ventas_consolidadas sin duplicar)"]
    F --> G["Historial en ejecuciones_etl<br/>+ Excel en reports/"]
    E --> G
```

---

## Modelo de datos (SQL Server)

```mermaid
erDiagram
    ejecuciones_etl ||--o{ ventas_consolidadas : "registra"
    ejecuciones_etl ||--o{ errores_procesamiento : "audita"

    ejecuciones_etl {
        int id_ejecucion PK
        datetime fecha_inicio
        datetime fecha_fin
        string estado
        int archivos_procesados
        int registros_totales
        int registros_validos
        int registros_rechazados
        text mensaje
    }

    ventas_consolidadas {
        int id PK
        int id_ejecucion FK
        string codigo_operacion
        string sucursal
        date fecha
        string cliente
        string producto
        int cantidad
        decimal precio_unitario
        decimal total
        string archivo_origen
        datetime fecha_carga
    }

    errores_procesamiento {
        int id_error PK
        int id_ejecucion FK
        string archivo_origen
        int fila_origen
        text motivo_error
        text datos_originales
        datetime fecha_registro
    }
```

> **Control de duplicados (Idempotencia):** La tabla `ventas_consolidadas` define la restricción única `UNIQUE(codigo_operacion, sucursal)` y `database/repository.py` filtra previamente los registros existentes antes de insertar.

---

## Estructura del proyecto

```text
SmartFlow ETL/
├── automation/
│   ├── api/
│   │   └── gateway.py           # Gateway FastAPI (/health, /upload, /run-etl)
│   ├── flows/
│   │   └── etl_flow.py          # Flow principal de Prefect
│   ├── tasks/
│   │   ├── extract.py           # Lectura de CSV/Excel y hash SHA-256
│   │   ├── validate.py          # Reglas de negocio y duplicados
│   │   ├── transform.py         # Limpieza, normalización y cálculo de total
│   │   ├── load.py              # Carga en SQL Server, archivado y aislamiento
│   │   ├── lock.py              # Lock atómico de concurrencia
│   │   ├── notify.py            # Notificaciones salientes hacia n8n
│   │   └── report.py            # Reportes Excel de resultados y errores
│   └── schedules/
│       └── etl_schedule.py      # Programación automática (cron + global_limit=1)
├── integrations/
│   └── n8n/                     # Plantillas JSON importables para n8n
├── config/
│   ├── settings.py              # Rutas y configuración de entorno
│   └── logging_config.py        # Logging con filtro de secretos
├── database/
│   ├── connection.py            # Conexión y creación automática de BD/tablas
│   ├── models.py                # Modelos ORM SQLAlchemy
│   └── repository.py            # Operaciones transaccionales e historial
├── data/
│   ├── input/                   # Archivos entrantes (.csv / .xlsx)
│   ├── processed/               # Archivos ya procesados
│   └── errors/                  # Reportes Excel de errores
├── reports/                     # Reportes Excel de resultados y resumen
├── tests/                       # Suite de pruebas unitarias e integración
├── docker-compose.yml           # Contenedor SQL Server 2022
├── requirements.txt             # Dependencias Python
├── pytest.ini                   # Configuración de Pytest
└── .env.example                 # Plantilla de variables de entorno
```

---

## Instalación y ejecución (Windows / PowerShell)

### 1. Clonar e iniciar entorno virtual

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configurar variables de entorno

Copiá `.env.example` como `.env` y completá tu contraseña local:

```powershell
Copy-Item .env.example .env
```

### 3. Levantar SQL Server en Docker

Asegurate de tener **Docker Desktop** encendido y ejecutá:

```powershell
docker compose up -d
```

### 4. Ejecutar el pipeline ETL manualmente

Colocá archivos `.csv` o `.xlsx` en `data/input/` (con columnas `codigo_operacion`, `fecha`, `sucursal`, `cliente`, `producto`, `cantidad`, `precio_unitario`) y ejecutá:

```powershell
python -m automation.flows.etl_flow
```

Al finalizar:
- Los registros válidos se guardan en `ventas_consolidadas` (SQL Server).
- Los rechazos se registran en `errores_procesamiento` y en `data/errors/errores_ejecucion_*.xlsx`.
- El resumen y resultados se exportan a `reports/resultado_ejecucion_*.xlsx`.
- Los archivos leídos se archivan en `data/processed/`.

### 5. Ejecutar con programación automática (Prefect)

```powershell
python -m automation.schedules.etl_schedule
```

*(Por defecto programa la ejecución de lunes a viernes a las 08:00 AM).*

---

## Pruebas automatizadas

Para ejecutar toda la suite (pruebas unitarias + prueba de integración contra SQL Server en Docker):

```powershell
pytest -v
```

Para ejecutar únicamente las pruebas unitarias sin Docker:

```powershell
pytest -v -m "not integration"
```

---

## Conexión con Power BI

1. Abrí **Power BI Desktop**.
2. Seleccioná **Obtener datos > SQL Server**.
3. En Servidor ingresá `localhost,1433` y en Base de datos `SmartFlowETL`.
4. Seleccioná las tablas `ventas_consolidadas`, `ejecuciones_etl` y `errores_procesamiento` para construir tus tableros.

---

## Demostración recomendada para Portfolio

Para presentar este proyecto en tu portfolio o GitHub, podés sumar capturas de:
1. Terminal ejecutando `pytest -v` con todas las pruebas en verde.
2. Logs de ejecución de `python -m automation.flows.etl_flow`.
3. Reporte Excel generado en `reports/` (`Ventas_Consolidadas` y `Resumen_Ejecucion`).
4. Tablero de Power BI conectado a `SmartFlowETL`.

---

## Fase 2: Integración con n8n

**SmartFlow ETL** mantiene a **Prefect** como único orquestador ETL e incorpora **n8n** para integrar eventos externos (correos, Drive, webhooks) y enviar notificaciones.

### Arquitectura de integración

```mermaid
flowchart LR
    EXT["Eventos Externos<br/>(Email, Drive, Webhook)"] --> N8N["n8n (Docker :5678)"]
    N8N -->|X-API-Key + /upload| GW["Gateway FastAPI (:8000)"]
    N8N -->|X-API-Key + /run-etl| GW
    GW -->|API REST| PREF["Prefect Server (:4200)<br/>global_limit=1"]
    PREF --> ETL["run_etl_flow()<br/>(Lock + Hash SHA-256)"]
    ETL --> SQL["SQL Server (:1433)"]
    ETL -->|httpx Webhook| WH["n8n Webhook<br/>(Alertas)"]
```

### Cómo levantar la integración completa

1. **Docker (SQL Server + n8n):**
   ```powershell
   docker compose up -d
   ```
   Accedé a n8n en `http://localhost:5678`.
2. **Prefect Server (Terminal 1):**
   ```powershell
   prefect server start
   ```
3. **Deployment de Prefect con `global_limit=1` (Terminal 2):**
   ```powershell
   $env:PREFECT_API_URL="http://127.0.0.1:4200/api"
   python -m automation.schedules.etl_schedule
   ```
4. **Gateway FastAPI (Terminal 3):**
   ```powershell
   uvicorn automation.api.gateway:app --host 127.0.0.1 --port 8000
   ```
5. **Importar workflows en n8n:**
   - En la interfaz de n8n, importá los archivos de `integrations/n8n/`:
     - `workflow_ingesta_y_disparo.json` *(sube archivos a `http://host.docker.internal:8000/upload` y dispara `/run-etl`)*.
     - `workflow_notificacion_resultado.json` *(recibe el resumen de `N8N_WEBHOOK_URL` y bifurca entre éxito y errores)*.

## FASE 2: INTEGRACIÓN DE N8N

Una vez finalizados y verificados los entregables 1 al 10, comenzará una segunda fase del proyecto: integrar n8n con SmartFlow ETL.

### Objetivo
Incorporar n8n como herramienta de automatización e integración de aplicaciones externas, complementando el motor ETL existente.

### Responsabilidades de cada tecnología
- Python: procesamiento de datos y lógica ETL.
- Pandas: limpieza y transformación de datos.
- SQL Server: almacenamiento.
- Prefect: ejecución, orquestación, reintentos y seguimiento de los flujos ETL.
- n8n: recepción de eventos, integración con aplicaciones externas, disparo de procesos y envío de notificaciones.

### Funcionalidades futuras
1. Detectar la llegada de archivos Excel o CSV.
2. Recibir archivos desde correo electrónico o servicios de almacenamiento.
3. Iniciar automáticamente un flujo de Prefect.
4. Consultar el resultado de la ejecución.
5. Enviar notificaciones con registros procesados, rechazados y errores.
6. Gestionar fallos de integración y reintentos.

### Reglas obligatorias
- No reemplazar Prefect por n8n.
- No reescribir el motor ETL existente.
- No modificar funcionalidades que ya funcionan sin justificación y autorización.
- Mantener n8n como una capa independiente de integración.
- Reutilizar los flujos y servicios existentes.
- No incorporar nuevas tecnologías sin explicar su necesidad.
- Implementar y verificar cada integración por separado.
- No avanzar al siguiente paso sin comprobar el anterior.

### Metodología
Antes de comenzar la integración:
1. Revisar el estado real del proyecto.
2. Comprobar que los entregables 1 al 10 estén terminados.
3. Revisar la arquitectura y los flujos existentes.
4. Diseñar cómo se comunicarán n8n y Prefect.
5. Proponer un plan de implementación.
6. Esperar aprobación antes de modificar código.

La integración de n8n constituye una segunda fase y no debe alterar el funcionamiento de la primera versión de SmartFlow ETL.
