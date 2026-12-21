# Arquitectura y Modelo de Datos — SmartFlow ETL

## Arquitectura general del sistema

El flujo separa la **capa de integración externa** (`n8n` + `Gateway FastAPI`) del **motor de orquestación y procesamiento** (`Prefect` + `Python/Pandas`), garantizando idempotencia mediante hash SHA-256 por archivo y clave única en SQL Server.

```mermaid
flowchart LR
    subgraph Ingesta["1. Ingesta"]
        MANUAL["Archivos locales<br/>(data/input/)"]
        EXT["Eventos externos<br/>(Email, Drive, Webhook)"] --> N8N_IN["n8n (:5678)<br/>workflow_ingesta_y_disparo"]
        N8N_IN -->|POST /upload + X-API-Key| GW["Gateway FastAPI (:8000)"]
        GW -->|Escritura atómica .tmp| MANUAL
    end

    subgraph Orquestacion["2. Orquestación (Prefect)"]
        N8N_IN -->|POST /run-etl + X-API-Key| GW
        GW -->|API REST| PREF["Prefect Server (:4200)<br/>global_limit=1"]
        PREF --> FLOW["run_etl_flow()<br/>Lock de concurrencia"]
    end

    subgraph MotorETL["3. Motor ETL (Python + Pandas)"]
        FLOW --> EXT_TASK["Extracción<br/>CSV / Excel + SHA-256"]
        EXT_TASK --> VAL_TASK["Validación<br/>Obligatorios, tipos, duplicados"]
        VAL_TASK -->|Válidos| TR_TASK["Transformación<br/>Limpieza, normalización, total"]
        VAL_TASK -->|Rechazados / Corruptos| ERR_OUT["errores_procesamiento<br/>+ data/errors/"]
        TR_TASK --> LOAD_TASK["Carga idempotente<br/>SQLAlchemy + pyodbc"]
    end

    subgraph Persistencia["4. Salida y Notificación"]
        LOAD_TASK --> SQL[("SQL Server 2022 (:1433)<br/>SmartFlowETL")]
        SQL --> PBI["Power BI Desktop"]
        LOAD_TASK --> REP["Reportes Excel<br/>(reports/)"]
        FLOW -->|httpx POST| N8N_OUT["n8n Webhook<br/>workflow_notificacion_resultado"]
    end
```

---

## Modelo de datos (SQL Server)

```mermaid
erDiagram
    ejecuciones_etl ||--o{ ventas_consolidadas : "registra"
    ejecuciones_etl ||--o{ errores_procesamiento : "audita"
    ejecuciones_etl ||--o{ archivos_ingestados : "controla"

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

    archivos_ingestados {
        int id_archivo PK
        int id_ejecucion FK
        string nombre_archivo
        string hash_sha256 UK
        datetime fecha_proceso
    }
```

### Reglas de integridad e idempotencia

1. **Deduplicación por archivo (`archivos_ingestados`):** cada archivo entrante se hashea con SHA-256 antes de procesarse. Si el hash ya existe, se omite la lectura completa.
2. **Deduplicación por registro (`ventas_consolidadas`):** restricción única `UNIQUE(codigo_operacion, sucursal)` (`uq_venta_operacion_sucursal`) acompañada de filtrado previo en `database/repository.py`.
3. **Trazabilidad (`ejecuciones_etl` y `errores_procesamiento`):** cada corrida queda registrada con sus métricas (`EXITOSO`, `CON_ERRORES` o `FALLIDO`) y cada fila rechazada conserva su `motivo_error` y `datos_originales` en JSON.
