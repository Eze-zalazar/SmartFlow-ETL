# Guía de Demo y Cierre de Portfolio — SmartFlow ETL

## 1. Guion de Video Demo (90 segundos)

**Objetivo:** mostrar en menos de 2 minutos el recorrido completo: **archivo entra → base de datos → reporte Excel → notificación Slack**.

1. **0:00 – 0:15 | Problema y arquitectura (README + Docker):**
   - Mostrar `docker compose ps` con los 5 servicios activos (`sqlserver`, `prefect-server`, `gateway`, `etl-worker`, `n8n`).
   - Explicar en una frase: *"SmartFlow ETL automatiza la consolidación de planillas multi-sucursal sin duplicados y con trazabilidad completa."*
2. **0:15 – 0:35 | El archivo entra (Gateway FastAPI o n8n):**
   - Abrir Swagger (`http://127.0.0.1:8000/docs`) o enviar `sample_data/sucursal_norte.csv` vía `POST /upload` + `POST /run-etl` con `X-API-Key`.
   - Mostrar el log JSON estructurado con `execution_id` en `etl-worker`.
3. **0:35 – 0:55 | Base de datos (SQL Server + idempotencia):**
   - Consultar `ventas_consolidadas` (filas válidas cargadas) y `errores_procesamiento` (fila rechazada con `cantidad = 0`).
   - Re-ejecutar el flujo sobre el mismo archivo y mostrar `archivos_omitidos_hash = 1` (cero duplicados).
4. **0:55 – 1:15 | Reportes y Power BI:**
   - Abrir el archivo generado en `reports/resultado_ejecucion_*.xlsx` (hojas `Ventas_Consolidadas` y `Resumen_Ejecucion`) y `data/errors/`.
   - Mostrar brevemente el tablero de Power BI conectado a `vw_resumen_ejecuciones` y `vw_errores_por_tipo`.
5. **1:15 – 1:30 | Notificación en Slack y cierre:**
   - Mostrar el mensaje recibido en Slack desde el workflow de n8n con totales, rechazados y ruta del reporte.
   - Cerrar mostrando el badge de GitHub Actions en verde (`53` tests automatizados).

---

## 2. Auditoría de seguridad y checklist de repositorio público

- [x] `.env` excluido en `.gitignore` y `.dockerignore`; nunca commiteado en el historial de Git (`git log --all --stat -- .env` vacío).
- [x] Sin secretos, tokens, contraseñas ni claves privadas en el historial (`git grep` y `git log -S` limpios).
- [x] Credenciales externas (`SQL_SERVER_PASSWORD`, `SMARTFLOW_API_TOKEN`, `GOOGLE_SERVICE_ACCOUNT_JSON`, `SLACK_WEBHOOK_URL`) cargadas únicamente por variables de entorno.
- [x] Logs JSON con filtro `SensitiveDataFilter` para enmascarar contraseñas y tokens.
- [x] Swagger/OpenAPI desactivado en Render (`RENDER=true`); `/health` público y el resto protegido con `X-API-Key`.
- [x] `README.md` sin rutas absolutas locales (`file:///...` o `C:\Users\...`), con resumen en inglés, Quick Start y `sample_data/`.
- [x] Suite de CI en verde (`pytest -v -m "not integration"`) y tests de integración verificados contra SQL Server 2022 en Docker.

---

## 3. Texto para CV (3 líneas, con métricas reales)

> **SmartFlow ETL — Plataforma de Automatización de Datos (Python, Prefect, FastAPI, SQL Server, n8n, Docker)**  
> Diseñé y containericé un pipeline ETL idempotente con deduplicación SHA-256, conectores para CSV/Excel, API REST y Google Sheets, gateway FastAPI (`X-API-Key`), logs JSON con dead-letter y alertas en Slack vía n8n. Validado con **53 tests automatizados en Pytest + GitHub Actions** y un rendimiento medido de **194,75 filas/s** (2.000 filas sintéticas en 10,27 s end-to-end contra SQL Server 2022 en Docker).
